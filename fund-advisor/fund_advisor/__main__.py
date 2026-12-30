"""python -m fund_advisor 官方入口代理。"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import runpy
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
for p in (str(ROOT), str(SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)


def main() -> None:
    """执行根目录兼容入口，保持所有既有子命令行为不变。"""
    runpy.run_path(str(ROOT / "__main__.py"), run_name="__main__")


if __name__ == "__main__":
    main()
