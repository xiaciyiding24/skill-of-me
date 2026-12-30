"""multi_source 兼容包（v12.1）。

历史业务模块使用 ``from multi_source import get_provider``，而源码实际组织在
``scripts/`` 包中。本兼容包避免修改所有调用点，同时保持 provider 相对导入可用。
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.base import (  # noqa: E402,F401
    DataSource,
    MultiSourceProvider,
    SourceResponse,
    get_provider,
)
from scripts.akshare_provider import AkshareProvider  # noqa: E402,F401
from scripts.cls_provider import ClsProvider  # noqa: E402,F401
from scripts.wallstreetcn_provider import WallstreetcnProvider  # noqa: E402,F401
from scripts.csindex_provider import CsindexProvider  # noqa: E402,F401
from scripts.morningstar_provider import MorningstarProvider  # noqa: E402,F401
from scripts.howbuy_provider import HowbuyProvider  # noqa: E402,F401
from scripts.jiucaiban_provider import JiucaibanProvider  # noqa: E402,F401
from scripts.danjuan_provider import DanjuanProvider  # noqa: E402,F401
from scripts.eastmoney_v2_provider import EastmoneyV2Provider  # noqa: E402,F401
from scripts.tushare_provider import TushareProvider  # noqa: E402,F401
from . import base  # noqa: E402,F401

__all__ = [
    "DataSource", "SourceResponse", "MultiSourceProvider", "get_provider",
    "AkshareProvider", "ClsProvider", "WallstreetcnProvider",
    "CsindexProvider", "MorningstarProvider", "HowbuyProvider",
    "JiucaibanProvider", "DanjuanProvider", "EastmoneyV2Provider",
    "TushareProvider", "base",
]
