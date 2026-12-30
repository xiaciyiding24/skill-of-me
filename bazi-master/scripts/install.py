# -*- coding: utf-8 -*-
"""bazi-master 离线一键安装器（零依赖，Python 3.8+）。

适用场景：技能平台为纯前端 SPA、技能包必须登录后才能在平台内安装、
无法通过链接直接下载源码时，拿到本目录源码即可本地一键安装。

用法：
    python scripts/install.py                 # 安装到自动探测的第一个可写技能目录
    python scripts/install.py --list          # 列出候选技能目录
    python scripts/install.py --target DIR    # 安装到指定目录（自动追加技能名）
    python scripts/install.py --dry-run       # 只打印将要做的事，不落盘
    python scripts/install.py --force         # 目标已存在时覆盖
    python scripts/install.py --pack OUT.zip  # 打包成 zip 便于分发（生成在包外）

安装 = 拷贝源码树（自动排除 __pycache__/.pytest_cache/.pyc）到
<技能目录>/<技能名>/，随后跑一遍包内 runtests.py 自验。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
SKILL_NAME = "bazi-master"

EXCLUDE_DIRS = {"__pycache__", ".pytest_cache", ".git"}
EXCLUDE_EXTS = {".pyc", ".pyo"}


def read_version():
    meta_path = ROOT / "_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    return meta.get("version", "0.0.0")


def candidate_dirs():
    """候选技能目录（存在者优先）。"""
    home = Path.home()
    raw = [home / ".claude" / "skills",
           Path(os.environ.get("QODER_SKILLS_DIR", home / ".qoder" / "skills")),
           Path(os.environ.get("BAZI_SKILLS_DIR", "")) if
           os.environ.get("BAZI_SKILLS_DIR") else None]
    out, seen = [], set()
    for d in raw:
        if d is None:
            continue
        d = d.expanduser().resolve()
        if str(d) not in seen:
            seen.add(str(d))
            out.append(d)
    return out


def iter_source_files():
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT)
        if any(part in EXCLUDE_DIRS for part in rel.parts):
            continue
        if p.suffix in EXCLUDE_EXTS:
            continue
        yield p, rel


def copy_tree(dest):
    n = 0
    for src, rel in iter_source_files():
        tgt = dest / rel
        tgt.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, tgt)
        n += 1
    return n


def run_self_test(dest):
    runner = dest / "tests" / "runtests.py"
    if not runner.exists():
        return False, "目标缺少 tests/runtests.py，跳过自验"
    try:
        r = subprocess.run([sys.executable, str(runner)], cwd=str(dest),
                           capture_output=True, text=True, timeout=300,
                           env={**os.environ, "BAZI_INSTALL_NESTED": "1"})
    except Exception as e:                                  # pragma: no cover
        return False, f"自验启动失败: {e}"
    # unittest 结果摘要（Ran/OK/FAILED）在 stderr，两路合并判定
    out = (r.stdout or "") + "\n" + (r.stderr or "")
    tail = "\n".join(out.splitlines()[-3:])
    ok = r.returncode == 0 and "OK" in out
    return ok, tail


def pack(zip_path):
    zip_path = Path(zip_path).expanduser().resolve()
    try:
        inside = zip_path.is_relative_to(ROOT)
    except AttributeError:                          # py3.8 兼容
        inside = str(zip_path).startswith(str(ROOT) + os.sep)
    if inside:
        raise SystemExit("打包产物不允许落在包内（上传平台禁止二进制）")
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for src, rel in iter_source_files():
            zf.write(src, str(Path(SKILL_NAME) / rel))
            n += 1
    return n, zip_path


def main(argv=None):
    ap = argparse.ArgumentParser(description=f"{SKILL_NAME} 离线安装器")
    ap.add_argument("--list", action="store_true", help="列出候选技能目录")
    ap.add_argument("--target", help="指定技能根目录（自动追加技能名）")
    ap.add_argument("--dry-run", action="store_true", help="只打印，不落盘")
    ap.add_argument("--force", action="store_true", help="目标已存在时覆盖")
    ap.add_argument("--no-test", action="store_true", help="跳过安装后自验")
    ap.add_argument("--pack", metavar="OUT_ZIP", help="仅打包为 zip，不安装")
    args = ap.parse_args(argv)

    ver = read_version()
    if args.pack:
        n, zp = pack(args.pack)
        print(f"已打包 {n} 个文件 -> {zp}")
        return 0

    if args.target:
        base = Path(args.target).expanduser().resolve()
    else:
        cands = candidate_dirs()
        if args.list:
            print(f"{SKILL_NAME} v{ver} 候选技能目录：")
            for d in cands:
                tag = "已存在" if d.is_dir() else "将创建"
                print(f"  [{tag}] {d}")
            return 0
        exist = [d for d in cands if d.is_dir()]
        base = (exist or cands or [Path.home() / ".claude" / "skills"])[0]

    dest = base / SKILL_NAME
    print(f"{SKILL_NAME} v{ver} -> {dest}")
    n_files = sum(1 for _ in iter_source_files())
    if args.dry_run:
        print(f"[dry-run] 将拷贝 {n_files} 个文件（排除缓存/字节码），不执行")
        return 0

    if dest.exists():
        if not args.force:
            print(f"目标已存在：{dest}（用 --force 覆盖）")
            return 2
        shutil.rmtree(dest)
    n = copy_tree(dest)
    print(f"已拷贝 {n} 个文件")

    if not args.no_test:
        ok, tail = run_self_test(dest)
        print("安装自验：")
        print(tail)
        if not ok:
            print("自验未通过，请检查上方输出（源码已就位，可直接人工排查）")
            return 1
    print(f"安装完成：{dest}")
    print("使用：python scripts/bazi_cli.py --help（在该目录下）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
