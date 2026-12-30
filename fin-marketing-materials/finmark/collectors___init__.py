"""收集器注册表：构建全部内置收集器，并支持 register_collector 注册的第三方收集器。

注意：因 skill 平铺分发约束，文件名保持 collectors___init__.py，导入路径为
``finmark.collectors___init__``（测试 test_v130 对此有路径守卫）。
"""
from __future__ import annotations

from finmark.collectors_base import (
    BaseCollector, CollectResult, SourceError, COLLECTOR_REGISTRY,
    register_collector, available_collector_names,
)
from finmark.collectors_web import WebCollector
from finmark.collectors_rss import RssCollector
from finmark.collectors_search import SearchCollector
from finmark.collectors_platform import (
    WechatCollector, WeiboCollector, BilibiliCollector, DouyinCollector, XueqiuCollector,
)
from finmark.collectors_api import JsonApiCollector
from finmark.collectors_browser import BrowserCollector
from finmark.collectors_import import ImportCollector

# 已实例化的内置名称（自定义收集器不应与之重名覆盖内置，除非显式同名）
BUILTIN_CLASSES = {
    "web": WebCollector,
    "rss": RssCollector,
    "search": SearchCollector,
    "wechat": WechatCollector,
    "weibo": WeiboCollector,
    "bilibili": BilibiliCollector,
    "douyin": DouyinCollector,
    "xueqiu": XueqiuCollector,
    "api": JsonApiCollector,
    "browser": BrowserCollector,
    "import": ImportCollector,
}


def _build_custom(target, http, kwargs):
    """兼容类构造器 / 工厂函数（带 http 或无参）。"""
    for args in ((http, kwargs), (http,), ()):
        try:
            if len(args) == 2:
                return target(http=http, **kwargs)
            return target(*args)
        except TypeError as e:
            if "keyword argument" not in str(e) and "argument" not in str(e):
                raise
            continue
    return target()


def build_collectors(http, **kwargs) -> dict:
    """按 collector 名称构建实例。kwargs 可覆盖默认参数（max_links / max_items / engine 等）。

    返回字典至少包含 11 个内置收集器：
      web / rss / search / wechat / weibo / bilibili / douyin / xueqiu / api / browser / import
    """
    collectors = {
        "web": WebCollector(http, max_links=kwargs.get("max_links", 50)),
        "rss": RssCollector(http, max_items=kwargs.get("max_items", 50)),
        "search": SearchCollector(http, engine=kwargs.get("engine", "bing"),
                                  max_results=kwargs.get("max_results", 20)),
        "wechat": WechatCollector(http),
        "weibo": WeiboCollector(http),
        "bilibili": BilibiliCollector(http, max_items=kwargs.get("max_items", 20)),
        "douyin": DouyinCollector(http),
        "xueqiu": XueqiuCollector(http),
        "api": JsonApiCollector(http, max_items=kwargs.get("max_items", 50)),
        "browser": BrowserCollector(http),
        "import": ImportCollector(http, enrich=kwargs.get("enrich", True)),
    }
    for name, target in COLLECTOR_REGISTRY.items():
        collectors[name] = _build_custom(target, http, kwargs)
    return collectors


__all__ = ["BaseCollector", "CollectResult", "SourceError", "WebCollector",
           "RssCollector", "SearchCollector", "WechatCollector", "WeiboCollector",
           "BilibiliCollector", "DouyinCollector", "XueqiuCollector",
           "JsonApiCollector", "BrowserCollector", "ImportCollector",
           "register_collector", "available_collector_names", "build_collectors"]
