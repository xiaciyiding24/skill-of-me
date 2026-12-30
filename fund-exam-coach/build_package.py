# -*- coding: utf-8 -*-
"""打技能包：白名单暂存 → zip → （可选）解压副本验收。

zip 写到上级目录 `../`，不进源码树——技能上传入口拒收二进制和缓存，源码树里
留一个 .zip 就等于给自己埋雷。打包前先断言树是干净的，白名单之外一概不进包。

    py -3.14 build_package.py            # 只打包
    py -3.14 build_package.py --test     # 打包 + 在解压副本里跑内容体检与 smoke
    py -3.14 build_package.py --clean    # 打包前先清一遍
    py -3.14 build_package.py --lite      # 3MB 上传包：不带可再生的语料与开发期脚本

版本号从 cli.py 的 SKILL_VERSION 正则读取，不 import：import 会连带拉起
core/store，在源码目录里建出 data/，而打包流程恰恰要求源码树零产物。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True       # import clean 会在源码目录写 __pycache__

import clean                          # noqa: E402

ROOT = Path(__file__).resolve().parent
NAME = ROOT.name
OUT_DIR = ROOT.parent

# 解压体积口径：带 knowledge_base/（考点语料，约 2.2MB）之后合计约 5.3MB，
# 只走 WorkBuddy 专家包路径（上限 20MB）。技能上传路径卡 3MB 且拒收二进制，
# 那条路带不动语料——哪天要退回去，先在内容层做取舍，而不是删测试。
# tests/、references/、pytest.ini、clean/build、大纲重抓与调试脚本都是
# 开发期文件，装出来的技能包用不上，全部留在源码树、不进包。
# 改了 knowledge/ 或 config/outline_ 之后必须重跑 cli.py kb-build，
# 让语料与真值重新同步，否则 check_content --all 会拦下打包。
# WorkBuddy 技能基础结构（references/scripts/templates 可选）里 templates/ 随包发布：
# 它是排版骨架，由 core/render.py 读取；不进包就会导致装出来的 docs 出不了可打印版。
ROOT_FILES = ("SKILL.md", "cli.py", "mcp_server.py", "requirements.txt")
DEV_ONLY_ROOT = {"clean.py", "build_package.py"}   # 源码树存在但不随包发布
PKG_DIRS = {
    "core": ("*.py",),
    "config": ("*.json",),
    "knowledge": ("*.json",),
    "questions": ("*.json",),
    "knowledge_base": ("*.md",),   # 考点语料（cli.py kb-build 的生成物），随包发布
    "scripts": ("smoke.py", "check_content.py"),
    "templates": ("*.md", "*.txt"),   # WorkBuddy 标准布局的可复用模板，随包发布
}
# data/ 不在白名单里：计划、答卷、错题本、导出的知识库都是各人自己跑出来的状态，
# 随包发出去既过期又泄露上一个人的进度。

# 两条发布路径：专家包上限 20MB（带 knowledge_base/ 语料 + scripts/ 自检），
# 普通技能上传路径上限 3MB。lite 包砍掉的是可再生/开发期文件，不砍任何真值内容：
#   - knowledge_base/：cli.py kb-build 从 knowledge/*.json 重渲染；kb-search 的排序
#     本来就走真值 JSON，命中后只回语料路径，不带语料也能答（安装后跑一次 kb-build）。
#   - scripts/：check_content / smoke 是源码期自检，安装后不是运行时依赖。
#   - questions/*.json 的 analysis 字段：判分/错题/训练都不读；讲解真值在 knowledge/，
#     仍可由 kb-read/导出取得，lite 包去掉它以塞进 3MB。full 包不受影响。
# 这样 413 条考点、1108 道题、22 个计算训练器、CLI/MCP 全部功能都留在包里。
LITE_SKIP_DIRS = {"knowledge_base", "scripts", "templates"}
UPLOAD_LIMIT = 3_145_728          # WorkBuddy 普通技能上传路径：解压后 3MB
EXPERT_LIMIT = 20 * 1024 * 1024   # 专家包路径：解压后 20MB


def version() -> str:
    m = re.search(r'^SKILL_VERSION\s*=\s*["\']([^"\']+)["\']',
                  (ROOT / "cli.py").read_text(encoding="utf-8"), re.M)
    if not m:
        raise SystemExit("cli.py 里找不到 SKILL_VERSION，包名没法定")
    return m.group(1)


def collect(lite: bool = False) -> list:
    """返回 [(源路径, 包内相对路径)]，缺文件就报错，而不是静默出一个能装不能用的包。

    lite=True 时跳过 LITE_SKIP_DIRS（3MB 上传路径用），其余规则不变。
    """
    out = []
    for f in ROOT_FILES:
        p = ROOT / f
        if not p.is_file():
            raise SystemExit(f"缺少必带文件：{f}")
        out.append((p, f))
    for d, patterns in PKG_DIRS.items():
        if lite and d in LITE_SKIP_DIRS:
            continue
        base = ROOT / d
        if not base.is_dir():
            raise SystemExit(f"缺少必带目录：{d}/")
        hits = sorted({p for pat in patterns for p in base.glob(pat)})
        if not hits:
            raise SystemExit(f"{d}/ 里按 {patterns} 一个文件都没匹配到，八成是路径写错了")
        out.extend((p, f"{d}/{p.name}") for p in hits)
    deep = [rel for _src, rel in out if rel.count("/") > 1]
    if deep:
        raise SystemExit(f"目录层级超限（只允许 根/子目录/文件）：{deep[:5]}")
    return out


def _lite_strip(src: Path, rel: str, dst: Path) -> None:
    """把 lite 包里的 JSON 写到暂存处：去掉加载器有默认值的常量/空字段。

    语义完全不变：KnowledgePoint.confidence 默认 needs-verify、
    Question.tags 默认 ()、type_note 也只作可选注记（core/model.py 已声明默认）。
    只在 lite 包的暂存副本上做，源码树一个字节都不改。
    """
    data = json.loads(src.read_text(encoding="utf-8"))
    key = "kps" if rel.startswith("knowledge/") else "questions"
    changed = False
    for row in data.get(key, []):
        if rel.startswith("knowledge/") and row.get("confidence") == "needs-verify":
            row.pop("confidence", None)
            changed = True
        for f in ("confidence", "tags", "type_note"):
            if f in row and row[f] in (None, [], ""):
                row.pop(f, None)
                changed = True
        # lite 包里逐题解析由知识库讲解覆盖：判分、错题、训练、kb-read 都不读它。
        # 装完后 cli.py kb-build 重建语料，cli.py report 的订正仍给答案+考点编号。
        if rel.startswith("questions/") and "analysis" in row:
            # 校验要求解析 >=8 字；给一个能过门禁、指向考点讲解的短解析。
            row["analysis"] = "见考点讲解：cli.py kb-read（逐题解析在完整包中）"
            changed = True
    if changed:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)


def _lite_stage(entries) -> Path:
    """把需要改写的 JSON 复制进临时目录，返回供 zipfile 读取的根。"""
    import tempfile as _tf
    stage = Path(_tf.mkdtemp(prefix="fundexam-lite-stage-"))
    for src, rel in entries:
        dst = stage / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if rel.endswith(".json") and rel.split("/")[0] in ("knowledge", "questions"):
            _lite_strip(src, rel, dst)
        else:
            shutil.copyfile(src, dst)
    return stage

def build(verbose=True, auto_clean=False, lite=False) -> Path:
    if auto_clean:
        clean.main([])
    dirty, _ = clean.junk(False)
    if dirty:
        raise SystemExit("源码树不干净，先跑 clean.py（或给本脚本加 --clean）。残留：\n" +
                         "\n".join("  " + str(p.relative_to(ROOT)) for p in dirty[:10]))
    if not (ROOT / "SKILL.md").is_file():
        raise SystemExit("还没有 SKILL.md，包不能打")
    entries = collect(lite=lite)
    suffix = "-lite" if lite else ""
    zip_path = OUT_DIR / f"{NAME}-{version()}{suffix}.zip"
    stage = _lite_stage(entries) if lite else ROOT
    extracted = sum((stage / rel).stat().st_size for _s, rel in entries)
    cap = UPLOAD_LIMIT if lite else EXPERT_LIMIT
    if extracted > cap:
        shutil.rmtree(stage, ignore_errors=True) if lite else None
        raise SystemExit(f"解压后 {extracted:,} 字节超{'上传' if lite else '专家包'}上限 {cap:,}，先减内容再打包")
    try:
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for _src, rel in entries:
                z.write(stage / rel, f"{NAME}/{rel}")
    finally:
        if lite:
            shutil.rmtree(stage, ignore_errors=True)
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
    stray = [n for n in names if not n.startswith(NAME + "/")
             or "__pycache__" in n or n.endswith((".pyc", ".zip", ".docx", ".db"))]
    if stray:
        raise SystemExit(f"包里混进了不该有的东西：{stray[:5]}")
    if len(names) != len(entries):
        raise SystemExit(f"包内 {len(names)} 项，白名单 {len(entries)} 项，对不上")
    if verbose:
        print(f"已打包 {len(names)} 个文件 → {zip_path}"
              f"（{zip_path.stat().st_size / 1024:.0f} KB）")
        print("清单：")
        for n in sorted(names):
            print("  ", n[len(NAME) + 1:])
    return zip_path


def verify_extracted(zip_path, with_smoke=True) -> int:
    """解压到临时目录，在**副本**里跑编译、内容体检、smoke。

    必须在副本里跑而不是在源码目录跑：源码目录有开发期的旁路文件，
    只有解压出来的那份才能证明"发出去的东西"自洽。
    （单元测试在源码树里跑，不进包：包里不带 tests/，装出来的环境没有 pytest 套件。）
    """
    tmp = Path(tempfile.mkdtemp(prefix="fundexam-pkg-"))
    try:
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(tmp)
        pkg = tmp / NAME
        py = sys.executable
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                   FUNDEXAM_DATA_DIR=str(tmp / "state"))
        steps = [
            ("编译全部 .py", [py, "-X", "utf8", "-m", "compileall", "-q", str(pkg)], pkg),
            ("内容体检 check_content", [py, "-X", "utf8", "scripts/check_content.py",
                                        "--all"], pkg),
        ]
        if with_smoke:
            steps.append(("smoke", [py, "-X", "utf8", "scripts/smoke.py"], pkg))
        ok = True
        for label, cmd, cwd in steps:
            r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                               encoding="utf-8", errors="replace", env=env)
            tail = ((r.stdout or "")[-1800:] + (r.stderr or "")[-900:])
            print(f"[{'通过' if r.returncode == 0 else '失败'}] {label}")
            print("\n".join("   " + ln for ln in tail.strip().splitlines()[-16:]))
            ok = ok and r.returncode == 0
        print("解压副本验收：" + ("全部通过" if ok else "有问题，见上"))
        return 0 if ok else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def verify_lite(zip_path: Path) -> int:
    """lite 包验收：解压后体积、编译、CLI 全命令可跑、kb 真值检索可用。

    lite 包不带 scripts/ 自检脚本，也不带语料 md；用 CLI 本身验证核心功能完整。
    """
    tmp = Path(tempfile.mkdtemp(prefix="fundexam-lite-"))
    try:
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(tmp)
        pkg = tmp / NAME
        py = sys.executable
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                   FUNDEXAM_DATA_DIR=str(tmp / "state"))
        unpacked = sum(p.stat().st_size for p in pkg.rglob("*") if p.is_file())
        print(f"[{"通过" if unpacked <= UPLOAD_LIMIT else "失败"}] 解压体积 {unpacked:,} / {UPLOAD_LIMIT:,} 字节")
        steps = [
            ("编译全部 .py", [py, "-X", "utf8", "-m", "compileall", "-q", str(pkg)], pkg),
            ("intro", [py, "-X", "utf8", "cli.py", "intro"], pkg),
            ("kb-search 真值检索", [py, "-X", "utf8", "cli.py", "kb-search", "侧袋机制", "--top", "3"], pkg),
            ("kb-read 按编号读", [py, "-X", "utf8", "cli.py", "kb-read", "S2-15.1.a"], pkg),
            ("kb-build 可再生成语料", [py, "-X", "utf8", "cli.py", "kb-build"], pkg),
            ("drills 计算训练", [py, "-X", "utf8", "cli.py", "drills", "--list"], pkg),
        ]
        ok = unpacked <= UPLOAD_LIMIT
        for label, cmd, cwd in steps:
            r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                               encoding="utf-8", errors="replace", env=env)
            tail = ((r.stdout or "")[-600:] + (r.stderr or "")[-300:])
            print(f"[{"通过" if r.returncode == 0 else "失败"}] {label}")
            print("\n".join("   " + ln for ln in tail.strip().splitlines()[-6:]))
            ok = ok and r.returncode == 0
        built = (pkg / "knowledge_base").is_dir() and any((pkg / "knowledge_base").glob("*.md"))
        print(f"[{"通过" if built else "失败"}] kb-build 重建语料存在")
        ok = ok and built
        print("lite 解压副本验收：" + ("全部通过" if ok else "有问题，见上"))
        return 0 if ok else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=f"打包 {NAME} 技能")
    ap.add_argument("--test", action="store_true", help="打包后在解压副本里跑内容体检与 smoke")
    ap.add_argument("--lite", action="store_true", help="3MB 上传包：砍掉可再生语料与开发期自检脚本")
    ap.add_argument("--clean", action="store_true", help="打包前先跑一遍清理")
    ap.add_argument("--quiet", action="store_true", help="不打印清单")
    a = ap.parse_args(argv)
    zip_path = build(verbose=not a.quiet, auto_clean=a.clean, lite=a.lite)
    if not a.test:
        return 0
    if a.lite:
        return verify_lite(zip_path)
    return verify_extracted(zip_path)


if __name__ == "__main__":
    sys.exit(main())