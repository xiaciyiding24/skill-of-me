# -*- coding: utf-8 -*-
"""清掉技能目录里的缓存与运行产物。

技能的上传路径不收任何二进制/缓存（.pyc、__pycache__、.pytest_cache、跑出来的
docx/html、导出的知识库、SQLite 台账都算），所以打包前必须清一遍，源码树保持
"只有能读的文本"。

    py clean.py                 # 清缓存 + 状态 + 生成材料 + 知识库导出
    py clean.py --with-imports  # 连用户导入的题目/考点一起删（不可逆，慎用）
    py clean.py --check         # 只报告，不动文件

`data/imported_questions/` 和 `data/imported_knowledge/` 是用户自己攒的内容，
删了就等于删用户的资料，所以默认不碰——只清技能自己跑出来的东西。

退出码 1 = 清完还剩不该有的东西（通常是冒出了新的产物类型，需要在这里登记）。
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"

CACHE_DIRS = ("__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache")
# data/ 下这些子目录全是跑出来的，整目录清空即可
RUNTIME_SUBDIRS = ("state", "outputs", "kb")
# 用户内容：默认保留
KEEP_SUBDIRS = ("imported_questions", "imported_knowledge")
# 出现在源码树里就是错的（tests 里没有二进制样张）
BINARY_SUFFIX = {".pyc", ".pyo", ".db", ".sqlite", ".sqlite3", ".log",
                 ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico",
                 ".docx", ".dotx", ".xlsx", ".xls", ".pptx", ".pdf",
                 ".zip", ".7z", ".rar", ".obsidian"}


def junk(with_imports=False):
    """返回 (要删的文件, 要删的目录)。"""
    files, dirs = set(), set()
    subs = list(RUNTIME_SUBDIRS) + (list(KEEP_SUBDIRS) if with_imports else [])
    for name in subs:
        d = DATA / name
        if d.is_dir():
            dirs.add(d)
            files.update(p for p in d.rglob("*") if p.is_file())
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        if any(part in CACHE_DIRS for part in p.parts):
            files.add(p)
        elif p.suffix.lower() in BINARY_SUFFIX:
            files.add(p)
    for pattern in CACHE_DIRS:
        for d in list(ROOT.rglob(pattern)):
            if d.is_dir():
                dirs.add(d)
    return sorted(files), sorted(dirs)


def stray_imports():
    """导入目录里放了非 JSON 文件——装载时会被忽略，但用户不知道，值得提醒。"""
    out = []
    for name in KEEP_SUBDIRS:
        d = DATA / name
        if not d.is_dir():
            continue
        for p in d.rglob("*"):
            if p.is_file() and p.suffix.lower() not in (".json", ".md"):
                out.append(p)
    return sorted(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="清理缓存与运行产物")
    ap.add_argument("--with-imports", action="store_true",
                    help="连 data/imported_* 里用户导入的题目/考点一起删（不可逆）")
    ap.add_argument("--check", action="store_true", help="只报告，不删")
    a = ap.parse_args(argv)
    files, dirs = junk(a.with_imports)
    print(f"{'待清理' if a.check else '已清理'} {len(files)} 个文件、{len(dirs)} 个目录")
    for p in files[:12]:
        try:
            print("  ", p.relative_to(ROOT))
        except ValueError:
            print("  ", p)
    if len(files) > 12:
        print(f"   …还有 {len(files) - 12} 项")
    stray = stray_imports()
    if stray:
        print(f"提醒：imported_* 里有 {len(stray)} 个非 JSON/MD 文件，装载时会被忽略："
              f"{[str(p.relative_to(ROOT)) for p in stray[:3]]}")
    if a.check:
        return 1 if files else 0
    for p in files:
        p.unlink(missing_ok=True)
    for d in dirs:
        shutil.rmtree(d, ignore_errors=True)
    # data/ 本身要留着（运行时要往里写），里面的空目录清掉
    for name in RUNTIME_SUBDIRS + KEEP_SUBDIRS:
        d = DATA / name
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
    left = junk(a.with_imports)[0]
    if left:
        print("清完仍有二进制，请登记类型或手工处理：")
        for p in left[:20]:
            print("  ", p)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
