#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""clean.py — 上传前清理脚本（零依赖）。

专家清单 avatar 必填，`avatars/expert.png` 是专家包唯一允许的二进制；
技能上传包仍然零二进制。本脚本清理：
  1. __pycache__/、*.pyc、*.pyo
  2. .pytest_cache/
  3. data/（运行期生成：日志、jsonl 台账、发票/报销产物——不打进包）
  4. 除 avatars/expert.png 外的所有图片、zip/pdf/docx/pptx/xls 等二进制、
     *.log、*.tmp、nul、.DS_Store、Thumbs.db

`--check` 与构建闸使用同一份后缀清单：落在包里的报销 zip、导出的 docx
或其它图片都会被判残留，只有清单指定的那张头像豁免。

用法：
  python clean.py          # 清理并打印删除清单
  python clean.py --check  # 只检查是否有残留，退出码 1=有残留

日常开发建议 export PYTHONDONTWRITEBYTECODE=1 防生成 .pyc。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent

AVATAR_REL = "avatars/expert.png"
BANNED_DIRS = {"__pycache__", ".pytest_cache", "data"}
BANNED_SUFFIX = (".pyc", ".pyo", ".log", ".tmp", ".db", ".sqlite", ".sqlite3",
                 ".zip", ".gz", ".pdf", ".doc", ".docx", ".ppt", ".pptx",
                 ".xls", ".xlsx", ".png", ".jpg", ".jpeg", ".gif", ".ico",
                 ".bmp", ".webp")
BANNED_NAMES = {".DS_Store", "Thumbs.db", "nul", "desktop.ini"}


def _walk():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        yield Path(dirpath), dirnames, filenames


def collect():
    """返回将要删除的目录与文件路径列表（不实际删除）。"""
    rm_dirs, rm_files = [], []
    for dpath, dirnames, filenames in _walk():
        for d in list(dirnames):
            full = dpath / d
            if d in BANNED_DIRS or d.endswith(".egg-info"):
                rm_dirs.append(full)
        for fn in filenames:
            full = dpath / fn
            if full.relative_to(ROOT).as_posix() == AVATAR_REL:
                continue
            if fn in BANNED_NAMES or fn.endswith(BANNED_SUFFIX):
                rm_files.append(full)
    return rm_dirs, rm_files


def main(argv):
    check_only = "--check" in argv
    rm_dirs, rm_files = collect()
    # 只删 ROOT 之下的相对项，data/ 在 ROOT 顶层也删
    if check_only:
        leftover = [str(p.relative_to(ROOT)) for p in rm_dirs + rm_files]
        if leftover:
            print("发现残留（需清理）:")
            for x in leftover:
                print("  -", x)
            return 1
        print("干净：无二进制/缓存/运行期残留。")
        return 0

    removed = []
    for p in rm_dirs:
        if p.exists():
            import shutil
            shutil.rmtree(p, ignore_errors=True)
            removed.append(str(p.relative_to(ROOT)) + "/")
    for p in rm_files:
        if p.exists():
            try:
                p.unlink()
                removed.append(str(p.relative_to(ROOT)))
            except OSError as e:
                print("跳过（占用?）:", p.name, e, file=sys.stderr)
    print("已清理 %d 项:" % len(removed))
    for x in removed:
        print("  -", x)
    if not removed:
        print("  （无需清理）")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
