# -*- coding: utf-8 -*-
"""清掉技能目录里的缓存与运行产物。

技能上传路径不收任何二进制/缓存文件（.pyc、__pycache__、.pytest_cache、抓来的图片、
生成的 pptx/docx/pdf 都算），所以打包前必须清一遍。

    py clean.py              # 清缓存 + 跑出来的成品/台账/生成的图
    py clean.py --library    # 连素材库和它配套的抓图一起清（不可逆，慎用）
    py clean.py --check      # 只报告，不动文件

images/ 是抓来的素材配图，和 data/library 里的条目是一对：只删图不删条目，
库里就会留下一堆指向不存在文件的"配图"，课件渲染时才报缺图。所以默认不碰它，
要碰就连素材库一起碰（--library）。

退出码 1 = 清完还剩不该有的东西（通常是冒出了新的产物类型，需要在这里登记）。
"""
import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"

CACHE_DIRS = ("__pycache__", ".pytest_cache", ".mypy_cache")
# 这些目录里的东西全是跑出来的，整目录清空即可
# rag = 离线 RAG 的索引（data/rag），是从素材库派生的运行产物，不是素材。
SCRATCH_DIRS = ("outputs", "records", "figures", "kb", "cache", "rag")
# 和素材库配套的：删就要一起删，不能只删一半
PAIRED_DIRS = ("images",)
# 出现在源码树里就是错的（tests 里的样张是 .html，不在这里）
BINARY_SUFFIX = {".pyc", ".pyo", ".db", ".sqlite", ".sqlite3", ".log",
                 ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico",
                 ".pptx", ".docx", ".dotx", ".xlsx", ".pdf", ".zip", ".7z", ".rar"}


def junk(also_library=False):
    """返回 (要删的文件, 要删的目录)。"""
    files, dirs = set(), set()
    scratch = list(SCRATCH_DIRS) + (list(PAIRED_DIRS) if also_library else [])
    for d in (DATA / s for s in scratch):
        if d.is_dir():
            dirs.add(d)
            files.update(p for p in d.rglob("*") if p.is_file())
    if also_library and (DATA / "library").is_dir():
        dirs.add(DATA / "library")
        files.update(p for p in (DATA / "library").rglob("*") if p.is_file())
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        if any(part in CACHE_DIRS for part in p.parts):
            files.add(p)
        elif p.suffix.lower() in BINARY_SUFFIX and DATA not in p.parents:
            files.add(p)   # 源码树里混进来的二进制
    for d in list(ROOT.rglob("__pycache__")) + list(ROOT.rglob(".pytest_cache")):
        if d.is_dir():
            dirs.add(d)
    return sorted(files), sorted(dirs)


def orphan_images():
    """素材库指向的配图文件不见了——通常是清了 images/ 却留着库。"""
    import json
    items = DATA / "library" / "items"
    if not items.is_dir():
        return 0
    n = 0
    for p in items.glob("*.json"):
        try:
            row = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        for hero in row.get("images_local") or []:
            loc = hero.get("local") if isinstance(hero, dict) else None
            if loc and not Path(loc).is_file():
                n += 1
    return n



def main(argv=None):
    ap = argparse.ArgumentParser(description="清理缓存与运行产物")
    ap.add_argument("--library", action="store_true",
                    help="连 data/library 和配套的 data/images 一起删（不可逆）")
    ap.add_argument("--check", action="store_true", help="只报告，不删")
    a = ap.parse_args(argv)
    files, dirs = junk(a.library)
    label = "待清理" if a.check else "已清理"
    print(f"{label} {len(files)} 个文件、{len(dirs)} 个目录")
    for p in files[:12]:
        print("  ", p.relative_to(ROOT))
    if len(files) > 12:
        print(f"   …还有 {len(files) - 12} 项")
    orphan = orphan_images()
    if orphan:
        print(f"提醒：素材库里 {orphan} 处配图指向不存在的文件——"
              "重跑 collect 会把图补回来，或加 --library 把库一起清掉")
    if a.check:
        return 1 if files else 0
    for p in files:
        p.unlink()
    for d in dirs:
        shutil.rmtree(d, ignore_errors=True)
    # 空的数据目录留着没用，但 data/ 本身要存在（运行时往里写）
    for d in [DATA / s for s in SCRATCH_DIRS + PAIRED_DIRS] + [DATA / "library"]:
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
    # 用同一个判定复查：素材库里的图片是抓来的正当文件，不该被报成残留二进制
    left = junk(a.library)[0]
    if left:
        print("清完仍有二进制，请登记类型或手工处理：")
        for p in left[:20]:
            print("  ", p.relative_to(ROOT))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
