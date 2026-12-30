"""收集器基类与扩展注册机制。

扩展方式：第三方/用户收集器继承 BaseCollector，设置唯一 name，
并用 ``@register_collector("my_collector")`` 装饰（或在启动前调用
``register_collector("my_collector", MyCollector)``），即可在 YAML 的
``collector: my_collector`` 中直接引用并通过 SourceRegistry 校验。
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from finmark.models import Material

# 内置收集器名称（SourceRegistry 校验时合并自定义注册表）
BUILTIN_COLLECTOR_NAMES = (
    "web", "rss", "search",
    "wechat", "weibo", "bilibili", "douyin", "xueqiu",
    "api", "browser", "import",
)

# 运行期注册表：{name: collector_class 或 factory(http)}
COLLECTOR_REGISTRY: dict = {}


def register_collector(name: str, cls=None):
    """注册自定义收集器（支持 @register_collector('x') 装饰器或函数调用）。"""
    key = (name or "").strip()
    if not key:
        raise ValueError("收集器名称不能为空")

    def _register(target):
        COLLECTOR_REGISTRY[key] = target
        return target

    if cls is None:
        return _register
    return _register(cls)


def available_collector_names() -> list:
    """全部可用收集器名称（内置 + 已注册自定义）。"""
    return sorted(set(BUILTIN_COLLECTOR_NAMES) | set(COLLECTOR_REGISTRY))


@dataclass
class SourceError:
    institution: str
    channel: str
    kind: str
    message: str
    url: str = ""


@dataclass
class CollectResult:
    materials: list = field(default_factory=list)   # list[Material]
    errors: list = field(default_factory=list)      # list[SourceError]
    meta: dict = field(default_factory=dict)        # 附加运行信息（如被跳过条数）


class BaseCollector:
    """收集器接口：fetch(institution, channel_source) -> CollectResult"""

    name = "base"

    def __init__(self, http=None):
        self.http = http

    def fetch(self, institution, channel_source) -> CollectResult:
        raise NotImplementedError

    def make_material(self, institution, channel_source, title, url,
                      publish_date="", summary="") -> Material:
        return Material(
            title=(title or "").strip() or "(无标题)",
            url=url,
            institution=institution.name,
            institution_type=institution.type,
            channel=channel_source.channel,
            publish_date=publish_date,
            summary=(summary or "").strip(),
            collector=self.name,
        )

    def http_get(self, url: str, channel_source=None, extra_headers=None):
        """带可选请求头的 HTTP GET，兼容仅接收 url 参数的旧式 FakeHttp。"""
        headers = headers_for(channel_source, extra_headers)
        return http_get(self.http, url, headers=headers)


# ---------------------------------------------------------------- 通用工具
_ENV_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_URL_IN_TEXT_RE = re.compile(r"https?://[^\s<>\"'，。、；！？（）【】《》「」]+", re.I)

# 域名关键词 -> (platform 标识, channel 值, 推荐 collector 名称)
DOMAIN_PLATFORM_RULES = (
    ("mp.weixin.qq.com", "wechat", "wechat", "wechat"),
    ("weixin.sogou.com", "wechat", "wechat", "wechat"),
    ("channels.weixin.qq.com", "video_account", "video_account", "browser"),
    ("weixin.qq.com", "wechat", "wechat", "wechat"),
    ("xiaohongshu.com", "xiaohongshu", "xiaohongshu", "browser"),
    ("xhslink.com", "xiaohongshu", "xiaohongshu", "browser"),
    ("douyin.com", "douyin", "douyin", "douyin"),
    ("iesdouyin.com", "douyin", "douyin", "douyin"),
    ("bilibili.com", "bilibili", "bilibili", "bilibili"),
    ("b23.tv", "bilibili", "bilibili", "bilibili"),
    ("weibo.com", "weibo", "weibo", "weibo"),
    ("weibo.cn", "weibo", "weibo", "weibo"),
    ("xueqiu.com", "xueqiu", "xueqiu", "xueqiu"),
    ("kuaishou.com", "kuaishou", "kuaishou", "browser"),
    ("zhihu.com", "zhihu", "zhihu", "browser"),
    ("toutiao.com", "toutiao", "toutiao", "web"),
    ("eastmoney.com", "tt_fund", "tt_fund", "web"),
    ("fund.eastmoney.com", "tt_fund", "tt_fund", "web"),
    ("antfortune.com", "ant_fortune", "ant_fortune", "web"),
    ("qian.qq.com", "tx_licai", "tx_licai", "web"),
)

_ASSET_EXT_RE = re.compile(
    r"\.(pdf|docx?|pptx?|xlsx?|zip|rar|7z|mp4|mov|m3u8|webm|mp3|m4a|wav|ogg|"
    r"jpe?g|png|webp|gif|bmp|svg)(\?|#|$)", re.I)


def platform_from_url(url: str) -> tuple:
    """根据 URL 识别 (platform, channel, 推荐 collector)。

    无法匹配已知平台时返回 ("", "official_site", "web")。
    """
    u = (url or "").strip()
    if not u:
        return "", "official_site", "web"
    if u.startswith("file://") or (not u.startswith("http") and "://" not in u):
        return "local_file", "other", "import"
    host = urlsplit(u).netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    for needle, platform, channel, collector in DOMAIN_PLATFORM_RULES:
        if host == needle or host.endswith("." + needle):
            return platform, channel, collector
    return "", "official_site", "web"


def extract_urls(text: str) -> list:
    """从分享口令/混合文本中提取 http(s) 链接（去尾部标点、保序去重）。"""
    out, seen = [], set()
    for m in _URL_IN_TEXT_RE.findall(text or ""):
        u = m.rstrip(".,;:!?)]}）】》\"'")
        if u and u not in seen:
            seen.add(u)
            out.append(u)
    return out


def is_direct_asset_url(url: str) -> bool:
    return bool(_ASSET_EXT_RE.search(url or ""))


def expand_env(value):
    """把字符串中的 ${ENV_VAR} 替换为环境变量值（未设置时保留原占位符以便排查）。"""
    if not isinstance(value, str):
        return value
    return _ENV_RE.sub(lambda m: os.environ.get(m.group(1), m.group(0)), value)


def headers_for(channel_source=None, extra_headers=None) -> dict:
    """合并渠道配置的 headers / options.headers 与运行时附加请求头。"""
    merged = {}
    if channel_source is not None:
        base = getattr(channel_source, "headers", None) or {}
        opts = getattr(channel_source, "options", None) or {}
        opt_headers = opts.get("headers") if isinstance(opts, dict) else None
        for d in (base, opt_headers or {}):
            if isinstance(d, dict):
                for k, v in d.items():
                    if v is not None and str(v) != "":
                        merged[str(k)] = str(expand_env(str(v)))
    for k, v in (extra_headers or {}).items():
        if v is not None and str(v) != "":
            merged[str(k)] = str(expand_env(str(v)))
    return merged


def http_get(http, url: str, headers=None, timeout=None):
    """调用 http.get，自动适配不支持 headers/timeout 关键字的测试替身。

    注意：仅当 TypeError 由“未知关键字参数”引起时才降级重试，避免掩盖真实代码错误。
    """
    kw = {}
    if headers:
        kw["headers"] = headers
    if timeout is not None:
        kw["timeout"] = timeout
    if not kw:
        return http.get(url)
    try:
        return http.get(url, **kw)
    except TypeError as e:
        msg = str(e)
        if "keyword argument" in msg or "positional argument" in msg:
            return http.get(url)
        raise
