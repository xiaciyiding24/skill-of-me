# -*- coding: utf-8 -*-
"""打技能包：白名单暂存 → zip → （可选）解压副本验收。

zip 写到上级目录，不进源码树——技能上传入口拒收二进制和缓存，源码树里
留一个 .zip 就等于给自己埋雷。打包前先断言树是干净的，白名单之外一概不进包。

    py -3.14 build_package.py            # 只打包
    py -3.14 build_package.py --test     # 打包 + 解压副本跑测试和 smoke（改了代码就用这个）
"""
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

# 必须在 import clean 之前设：import 会在源码目录写出 __pycache__，
# 而下面的打包流程恰恰要求源码树零缓存——不能自己造脏再自己报错。
sys.dont_write_bytecode = True

import clean

ROOT = Path(__file__).resolve().parent
NAME = ROOT.name
OUT_DIR = ROOT.parent


def version():
    """从 mcp_server.py 里读版本号，而不是 import 它。

    import 会连带拉起 cli/core/store，在源码目录里建出 data/——打包脚本不该有写副作用，
    而且版本只是一个字符串，正则就够。
    """
    m = re.search(r'^VERSION\s*=\s*["\']([^"\']+)["\']',
                  (ROOT / "mcp_server.py").read_text(encoding="utf-8"), re.M)
    if not m:
        raise SystemExit("mcp_server.py 里找不到 VERSION，包名没法定")
    return m.group(1)

# 白名单：只有列在这里的东西进包。两类东西永远不进技能包：
# - data/：素材库是各人自己抓的料，随包发出去既过期又占地方，装完跑 collect 就有；
# - 领域数据（knowledge/*.json + config/sites.json）与 tests/：站点注册表、知识包、
#   测试样例都含使用方自带的领域内容，随技能包发布会被内容审核整体打回。
# 领域数据由 build() 另出 sidecar 数据包（*-data-*.zip），首次使用按 knowledge/README.md 导入。
# clean/build 必须一起进包：SKILL.md 让人跑它们，装出来的那份里没有，那句指引就是假的。
ROOT_FILES = ("SKILL.md", "cli.py", "mcp_server.py", "requirements.txt",
              "clean.py", "build_package.py")
PKG_DIRS = {
    "core": ("*.py",),
    "generators": ("*.py",),
    "sources": ("*.py",),
    "knowledge": ("README.md",),
    "config": ("local_kb.json",),
    "references": ("*.md",),
    "scripts": ("smoke.py",),
}
# 离线 RAG 的两个新模块必须进包：SKILL.md 里写了 rag 命令，
# 装出来的那份里没有 core/offline_rag.py，那句指引就是假的。
# core/ 已经是通配的，这里补一道断言：SKILL.md 写了 rag 命令，
# 这两个文件就必须跟着进包。
REQUIRED_MODULES = ("core/offline_rag.py", "core/offline_llm.py")
# 领域数据文件：进 sidecar 数据包，不进技能包。
DATA_FILES = [f"knowledge/{n}.json" for n in
              ("timeline", "congresses", "spirits", "regulations", "terms",
               "organisation", "calendar", "videos")] + ["config/sites.json"]


def collect():
    """返回 [(源路径, 包内相对路径)]，缺文件就报错而不是静默出一个能装但不能用的包。"""
    out = []
    for f in ROOT_FILES:
        p = ROOT / f
        if not p.is_file():
            raise SystemExit(f"缺少必带文件：{f}")
        out.append((p, f))
    for d, patterns in PKG_DIRS.items():
        base = ROOT / d
        if not base.is_dir():
            raise SystemExit(f"缺少必带目录：{d}/")
        hits = sorted({p for pat in patterns for p in base.glob(pat)})
        if not hits:
            raise SystemExit(f"{d}/ 里按 {patterns} 一个文件都没匹配到，八成是路径写错了")
        out.extend((p, f"{d}/{p.name}") for p in hits)
    # SKILL.md 让人跑 rag 命令，装出来的那份里没有这两个模块就是废指引。
    shipped = {rel for _src, rel in out}
    for rel in REQUIRED_MODULES:
        if rel not in shipped:
            raise SystemExit(f"缺少必带模块：{rel}")
    # 技能包只收两级目录：根/SKILL.md、根/一级子目录/文件。三层会被上传入口拒收，
    # 所以这里兜底拦一道，而不是等提交时才报错。
    deep = [rel for _src, rel in out if rel.count("/") > 1]
    if deep:
        raise SystemExit(f"目录层级超限（只允许 根/子目录/文件）：{deep[:5]}")
    return out


def build_data_zip(verbose=True):
    """领域数据 sidecar 包：knowledge/*.json + config/sites.json。

    与技能包分开发布：技能包过内容审核，数据包由使用方自行获取导入
    （见 knowledge/README.md）。源码树里没有这些文件时不产出（比如解压副本里再打包）。
    """
    entries = [(ROOT / rel, rel) for rel in DATA_FILES if (ROOT / rel).is_file()]
    if not entries:
        return None
    zip_path = OUT_DIR / f"{NAME}-data-{version()}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for src, rel in entries:
            z.write(src, f"{NAME}/{rel}")
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
    if len(names) != len(entries):
        raise SystemExit(f"数据包内 {len(names)} 项，预期 {len(entries)} 项，对不上")
    if verbose:
        print(f"已打包数据包 {len(names)} 个文件 → {zip_path}（{zip_path.stat().st_size / 1024:.0f} KB）")
    return zip_path


def build(verbose=True, auto_clean=False):
    if auto_clean:
        clean.main([])          # 只清缓存和运行产物，素材库保留
    dirty_files, _ = clean.junk(False)
    if dirty_files:
        raise SystemExit(
            "源码树不干净，先跑 clean.py（或给本脚本加 --clean）。残留：\n" +
            "\n".join("  " + str(p.relative_to(ROOT)) for p in dirty_files[:10]))
    entries = collect()
    zip_path = OUT_DIR / f"{NAME}-{version()}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for src, rel in entries:
            z.write(src, f"{NAME}/{rel}")
    # 回读校验：包里的每一项都必须在白名单里，且不许有缓存
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
    stray = [n for n in names
             if not n.startswith(NAME + "/")
             or "__pycache__" in n or n.endswith((".pyc", ".zip"))]
    if stray:
        raise SystemExit(f"包里混进了不该有的东西：{stray[:5]}")
    if len(names) != len(entries):
        raise SystemExit(f"包内 {len(names)} 项，白名单 {len(entries)} 项，对不上")
    if any(n.endswith(".json") and "/knowledge/" in n for n in names):
        raise SystemExit("技能包里不允许出现 knowledge/*.json，领域数据只进 sidecar 数据包")
    if verbose:
        size = zip_path.stat().st_size
        print(f"已打包 {len(names)} 个文件 → {zip_path}（{size / 1024:.0f} KB）")
        print("清单：")
        for n in sorted(names):
            print("  ", n[len(NAME) + 1:])
    build_data_zip(verbose=verbose)
    return zip_path


def verify_extracted(zip_path, with_smoke=True):
    """解压到临时目录后在副本里跑：编译、状态检查、（可选）smoke。

    必须在副本里跑而不是在源码目录跑——源码目录有开发期的旁路文件，
    只有解压出来的东西才能证明"发出去的那份"是自洽的。

    测试不再随技能包发布（领域数据与测试样例含敏感内容，内容审核会打回），
    所以验收改为：compileall（语法完整）+ status（缺包降级不炸）+ smoke（引擎通路）。
    完整测试套件在源码目录跑 `py -3.14 -m pytest tests/`。
    """
    tmp = Path(tempfile.mkdtemp(prefix="djskill-"))
    try:
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(tmp)
        pkg = tmp / NAME
        py = sys.executable
        steps = [("编译所有 .py", [py, "-X", "utf8", "-m", "compileall", "-q", str(pkg)])]
        steps.append(("status 缺包降级",
                       [py, "-X", "utf8", "-c",
                        "import cli; import json; "
                        "r=cli.run('status',{}); "
                        "assert r.get('ok'),'status failed'; "
                        "p=r.get('pack') or {}; "
                        "print('pack.ready=',p.get('ready')); "
                        "print('hint=',(p.get('hint') or '')[:80])"],
                       pkg))
        if with_smoke:
            steps.append(("smoke --no-pdf", [py, "-X", "utf8", "scripts/smoke.py", "--no-pdf"], pkg))
        ok = True
        for item in steps:
            label, cmd = item[0], item[1]
            cwd = item[2] if len(item) > 2 else tmp
            r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
            tail = (r.stdout or "")[-1500:] + (r.stderr or "")[-800:]
            print(f"[{'通过' if r.returncode == 0 else '失败'}] {label}")
            print("\n".join("   " + ln for ln in tail.strip().splitlines()[-14:]))
            ok = ok and r.returncode == 0
        print("解压副本验收：" + ("全部通过" if ok else "有问题，见上"))
        return 0 if ok else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description="打包 dangjian-material-studio 技能")
    ap.add_argument("--test", action="store_true", help="打包后在解压副本里跑测试与 smoke")
    ap.add_argument("--clean", action="store_true", help="打包前先跑一遍清理")
    ap.add_argument("--quiet", action="store_true", help="不打印清单")
    a = ap.parse_args(argv)
    zip_path = build(verbose=not a.quiet, auto_clean=a.clean)
    if a.test:
        return verify_extracted(zip_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
