"""一键清理 Skill 包内禁止上传的缓存/隐藏/二进制文件。

平台禁止上传以下类型/路径（与 stock-valuation-screener / mid-leader-assistant
等 skill 的上传失败教训一致）：

| 类型 | 原因 |
|------|------|
| `*.pyc`            | 字节码缓存，平台二进制闸刀拦截 |
| `__pycache__/`     | Python 自动生成的字节码目录 |
| `.pytest_cache/`   | pytest 生成的隐藏缓存目录（隐藏文件/夹禁止上传） |

使用::

    python scripts/cli_clean_pyc.py                 # 实际删除
    python scripts/cli_clean_pyc.py --dry-run       # 仅打印，不删
    python scripts/cli_clean_pyc.py --root ../..    # 指定 skill 根目录
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

# 禁止自身生成 .pyc（与 SKILL.md "禁止文件清单" 保持一致）
sys.dont_write_bytecode = True  # 禁止生成 .pyc（平台禁止上传二进制文件）

FORBIDDEN_NAMES = {"__pycache__", ".pytest_cache"}
FORBIDDEN_SUFFIXES = {".pyc"}


def _scan(root: Path) -> list[Path]:
    """递归收集所有命中禁止名单的文件/目录。"""
    hits: list[Path] = []
    for p in root.rglob("*"):
        if p.is_dir():
            if p.name in FORBIDDEN_NAMES:
                hits.append(p)
        else:
            if p.suffix in FORBIDDEN_SUFFIXES:
                hits.append(p)
    return sorted(hits)


def _rel(p: Path, root: Path) -> str:
    try:
        return str(p.relative_to(root))
    except ValueError:
        return str(p)


def clean(root: Path, dry_run: bool = False) -> int:
    """扫描并删除命中项；返回删除数量。"""
    hits = _scan(root)
    if not hits:
        print(f"✅ {root}: 无残留（未发现 .pyc / __pycache__ / .pytest_cache）")
        return 0

    print(f"🔍 {root}: 发现 {len(hits)} 个命中项")
    removed = 0
    for p in hits:
        rel = _rel(p, root)
        if p.is_dir():
            kind = "目录"
            action = shutil.rmtree
        else:
            kind = "文件"
            action = p.unlink
        if dry_run:
            print(f"  [DRY] {kind}: {rel}")
        else:
            try:
                action(p)  # type: ignore[arg-type]
                print(f"  ✔ 移除 {kind}: {rel}")
                removed += 1
            except OSError as e:
                print(f"  ✖ 失败 {rel}: {e}", file=sys.stderr)
    return removed


def main() -> int:
    parser = argparse.ArgumentParser(description="清理 skill 包内禁止上传的二进制/隐藏文件")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="skill 根目录（默认：本脚本上级目录）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="仅打印命中项，不实际删除",
    )
    args = parser.parse_args()

    root = args.root.resolve()
    if not root.is_dir():
        print(f"✖ 目录不存在：{root}", file=sys.stderr)
        return 1

    removed = clean(root, dry_run=args.dry_run)
    if removed and not args.dry_run:
        print(f"\n🧹 本次共移除 {removed} 项。建议下次开发前执行一次。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
