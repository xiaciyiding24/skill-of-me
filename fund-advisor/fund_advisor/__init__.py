"""fund-advisor 官方 Python 包入口（v12.1）。

保持零依赖：包本身只做路径与版本代理，实际业务模块位于 scripts/。
"""
import sys
sys.dont_write_bytecode = True

import atexit
import json
import shutil
from pathlib import Path

_PKG_DIR = Path(__file__).resolve().parent


def _drop_own_pyc() -> None:
    """`python -m fund_advisor` 会在执行本文件之前写入 __init__.cpython-*.pyc。

    上传通道按扩展名把 pyc 判为二进制并整批拒收；导入后立刻自删，
    并注册 atexit 兜底（运行期后续导入已被 dont_write_bytecode 挡住）。
    """
    shutil.rmtree(_PKG_DIR / "__pycache__", ignore_errors=True)


_drop_own_pyc()
atexit.register(_drop_own_pyc)

ROOT = Path(__file__).resolve().parent.parent
try:  # 版本只在 _meta.json 里维护一份，包内不再写死（v12.3 修：曾停留在 12.1.0）
    __version__ = json.loads((ROOT / "_meta.json").read_text(encoding="utf-8"))["version"]
except Exception:
    __version__ = "12.3.0"

__all__ = ["__version__", "ROOT"]
