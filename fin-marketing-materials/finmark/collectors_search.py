"""搜索发现收集器：用搜索引擎查询发现机构营销素材页（默认关闭，易触发风控）。"""
from __future__ import annotations

import base64
import re
from html.parser import HTMLParser
from urllib.parse import quote_plus, urlsplit, parse_qs, urlencode

from finmark.http import FetchError
from finmark.collectors_base import BaseCollector, CollectResult, SourceError, http_get, headers_for

ENGINES = {
    "bing": "https://www.bing.com/search?q={q}&count=20",
    "baidu": "https://www.baidu.com/s?wd={q}",
    "sogou": "https://www.sogou.com/web?query={q}",
    "so360": "https://www.so.com/s?q={q}",
}

_RESULT_URL = re.compile(r'href="(https?://[^"]+)"')


def unwrap_bing_url(url: str) -> str:
    """解码必应跳转链接（/ck/a?...&u=a1<base64url>）中的真实目标 URL。"""
    try:
        if "bing.com" not in urlsplit(url).netloc.lower():
            return url
        u_vals = parse_qs(urlsplit(url).query).get("u") or []
        if not u_vals:
            return url
        u = u_vals[0]
        if u.startswith("a1"):
            u = u[2:]
        pad = "=" * (-len(u) % 4)
        decoded = base64.urlsafe_b64decode(u + pad).decode("utf-8", "strict")
        if decoded.startswith(("http://", "https://")):
            return decoded
    except Exception:  # noqa: BLE001 - 解码失败按原链接处理（后续按引擎域过滤）
        pass
    return url


class _SerpParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self._cur = None
        self._buf = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            d = dict(attrs)
            href = d.get("href", "")
            if href.startswith("http"):
                self._cur = href
                self._buf = []

    def handle_data(self, data):
        if self._cur is not None:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._cur is not None:
            text = re.sub(r"\s+", " ", "".join(self._buf)).strip()
            if text:
                self.links.append((text, self._cur))
            self._cur = None
            self._buf = []


class SearchCollector(BaseCollector):
    name = "search"
    _ENGINE_HOSTS = ("bing.com", "baidu.com", "sogou.com", "so.com", "google.com",
                     "microsoft.com", "msn.com")

    def __init__(self, http, engine: str = "bing", max_results: int = 20,
                 query_template: str = "{name} 投教 OR 营销 OR 活动"):
        self.http = http
        self.engine = engine
        self.max_results = max_results
        self.query_template = query_template

    def build_query_url(self, institution_name: str, engine: str = None,
                        query_template: str = None, site: str = "") -> str:
        eng = engine or self.engine
        if eng not in ENGINES:
            raise ValueError(f"不支持的搜索引擎 {eng}，可选: {', '.join(ENGINES)}")
        tpl = query_template or self.query_template
        q_raw = tpl.format(name=institution_name)
        if site:
            q_raw = f"site:{site} " + q_raw
        q = quote_plus(q_raw)
        return ENGINES[eng].format(q=q)

    def parse_serp(self, html: str) -> list:
        p = _SerpParser()
        p.feed(html or "")
        out = []
        for text, url in p.links:
            real = unwrap_bing_url(url)
            host = urlsplit(real).netloc.lower()
            if any(eh in host for eh in self._ENGINE_HOSTS):
                continue
            if real in ("https://", "http://"):
                continue
            out.append((text, real))
        return out

    def fetch(self, institution, channel_source) -> CollectResult:
        result = CollectResult()
        opts = getattr(channel_source, "options", None) or {}
        engine = opts.get("engine") or self.engine
        max_results = int(opts.get("max_results", self.max_results) or self.max_results)
        try:
            q_url = self.build_query_url(institution.name, engine=engine,
                                         query_template=opts.get("query_template"),
                                         site=opts.get("site", ""))
            resp = http_get(self.http, q_url, headers=headers_for(channel_source) or None)
        except FetchError as e:
            result.errors.append(SourceError(institution.name, channel_source.channel,
                                             e.kind, str(e)[:200]))
            return result
        except (ValueError, KeyError) as e:
            result.errors.append(SourceError(institution.name, channel_source.channel,
                                             "config", str(e)[:200]))
            return result
        seen = set()
        count = 0
        keywords = channel_source.include_keywords or []
        for text, url in self.parse_serp(resp.text):
            if count >= max_results:
                break
            if url in seen or len(text) < 6:
                continue
            if keywords and not any(k in text for k in keywords):
                # 搜索场景关键词默认只辅助查询不硬过滤，除非显式 strict_keywords
                if opts.get("strict_keywords"):
                    continue
            seen.add(url)
            result.materials.append(self.make_material(
                institution, channel_source, title=text, url=url))
            count += 1
        return result
