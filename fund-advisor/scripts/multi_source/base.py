"""兼容转发 scripts.base。"""
from scripts.base import (  # noqa: F401
    DataSource,
    MultiSourceProvider,
    SourceResponse,
    get_provider,
)

__all__ = ["DataSource", "MultiSourceProvider", "SourceResponse", "get_provider"]
