#!/usr/bin/env python3
"""
全网网文模糊搜索引擎 - 跨平台搜索与结果编排
"""
import sys
sys.dont_write_bytecode = True  # 禁止生成 .pyc/__pycache__（交付防护）

import re, json, time, urllib.request, urllib.error, urllib.parse
from dataclasses import dataclass, field
from html import unescape as html_unescape

try:
    from bs4 import BeautifulSoup
    HAS_BS4 = True
except ImportError:
    HAS_BS4 = False


@dataclass
class SearchResult:
    title: str
    author: str = ""
    platform: str = ""
    url: str = ""
    description_snippet: str = ""
    word_count: int = 0
    status: str = ""
    relevance_score: float = 0.0
    match_details: dict = field(default_factory=dict)


# ── 错误代码及人性化消息 ──
ERROR_MESSAGES = {
    "timeout":           "请求超时（网络不稳定，可尝试切换网络或稍后重试）",
    "dns_failed":        "无法访问该网站（域名解析失败，请检查网络或确认网站地址）",
    "connection_refused":"网站暂时无法访问（可能是网络问题或服务器宕机，可稍后再试）",
    "http_error":        "网站返回错误代码 {detail}（可能正在维护或该地址已失效）",
    "encoding_error":    "页面编码解析失败（网站结构可能已更新）",
    "no_results":        "该平台未找到匹配结果（可尝试更换关键词或使用其他平台）",
    "parse_failed":      "页面解析失败（该网站可能已改版，搜索功能暂时不可用）",
    "requires_cdp":      "该平台需要用浏览器访问（请让AI助手搭配 web-access skill 帮你搜索）",
    "blocked":           "访问被拦截（可能是IP被限制或触发了反爬，建议10分钟后再试）",
    "not_found":         "该平台搜索功能已下线或URL已失效",
}


# ── 搜索基类 ──
class BaseSearchProvider:
    platform_name: str = ""
    search_url_template: str = ""
    encoding: str = "utf-8"
    requires_cdp: bool = False

    def __init__(self, timeout: float = 10.0):
        self.timeout = timeout
        self.last_error: dict | None = None
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Accept-Encoding": "gzip, deflate",
        }

    def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        if self.requires_cdp:
            self.last_error = {"code": "requires_cdp", "detail": ""}
            return []
        url = self.search_url_template.format(query=urllib.parse.quote(query))
        html = self._fetch_with_retry(url)
        if html is None:
            return []
        results = self._parse_results(html, query, max_results)
        if not results:
            self.last_error = self.last_error or {"code": "no_results", "detail": ""}
        return results

    def _fetch_with_retry(self, url: str, max_retries: int = 2, backoff: float = 1.5) -> str | None:
        """带自动重试的页面获取"""
        self.last_error = None
        for attempt in range(max_retries + 1):
            if attempt > 0:
                time.sleep(backoff * attempt)
            html, err = self._fetch(url)
            if html is not None:
                return html
            # 如果是不可重试的错误类型，直接返回
            if err and err.get("code") in ("not_found", "blocked", "requires_cdp"):
                self.last_error = err
                return None
        self.last_error = err or {"code": "timeout", "detail": "所有重试均失败"}
        return None

    def _fetch(self, url: str) -> tuple[str | None, dict | None]:
        """返回 (html, error_dict)。成功时 error 为 None"""
        import ssl as _ssl
        req = urllib.request.Request(url, headers=self.headers)
        ctx = _ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = _ssl.CERT_NONE
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=ctx) as resp:
                raw = resp.read()
                # 自动解压 gzip/deflate（urllib 默认不解压）
                ce = (resp.headers.get('Content-Encoding') or '').lower()
                if 'gzip' in ce:
                    try:
                        import gzip
                        raw = gzip.decompress(raw)
                    except Exception:
                        pass
                elif 'deflate' in ce:
                    try:
                        import zlib
                        raw = zlib.decompress(raw, -zlib.MAX_WBITS)
                    except Exception:
                        try:
                            import zlib
                            raw = zlib.decompress(raw)
                        except Exception:
                            pass
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None, {"code": "not_found", "detail": str(e.code)}
            if e.code in (403, 429):
                return None, {"code": "blocked", "detail": str(e.code)}
            return None, {"code": "http_error", "detail": str(e.code)}
        except urllib.error.URLError as e:
            reason = str(e.reason).lower()
            if "timeout" in reason or "timed out" in reason:
                return None, {"code": "timeout", "detail": ""}
            if "getaddrinfo" in reason or "name" in reason:
                return None, {"code": "dns_failed", "detail": ""}
            if "connection refused" in reason or "refused" in reason:
                return None, {"code": "connection_refused", "detail": ""}
            return None, {"code": "connection_refused", "detail": reason[:50]}
        except Exception as e:
            return None, {"code": "connection_refused", "detail": str(e)[:50]}

        # 优先从 HTML meta 标签探测编码
        head = raw[:4096]
        meta_enc = None
        try:
            m = re.search(rb'charset[="\s]+([a-zA-Z0-9_-]+)', head, re.IGNORECASE)
            if m:
                meta_enc = m.group(1).decode("ascii").lower()
        except Exception:
            pass

        encodings_to_try = []
        if meta_enc and meta_enc not in ("utf-8", "utf8"):
            encodings_to_try.append(meta_enc)
        encodings_to_try.extend(["utf-8", "gbk", "gb2312", "gb18030"])

        for enc in encodings_to_try:
            try:
                text = raw.decode(enc, errors="replace")
                if text.count('�') / max(len(text), 1) <= 0.05:
                    return text, None
            except (UnicodeDecodeError, Exception):
                continue

        # 所有编码都失败，用 utf-8 兜底
        text = raw.decode("utf-8", errors="replace")
        if text.count('�') / max(len(text), 1) > 0.30:
            return None, {"code": "encoding_error", "detail": ""}
        return text, None

    def _parse_results(self, html: str, query: str, max_results: int) -> list[SearchResult]:
        raise NotImplementedError

    def _clean(self, text: str) -> str:
        text = re.sub(r"<[^>]+>", "", text)
        text = html_unescape(text)
        return re.sub(r"\s+", " ", text).strip()

    def get_error_message(self) -> str:
        """返回人性化错误消息"""
        if not self.last_error:
            return ""
        code = self.last_error["code"]
        detail = self.last_error.get("detail", "")
        template = ERROR_MESSAGES.get(code, "未知错误")
        return template.format(detail=detail)


# ── 平台搜索实现 ──


class QidianMobileSearchProvider(BaseSearchProvider):
    """起点中文网 - 移动端搜索页（可正常访问）"""
    platform_name = "起点中文网"
    search_url_template = "https://m.qidian.com/search?kw={query}"
    requires_cdp = False

    def _parse_results(self, html: str, query: str, max_results: int) -> list[SearchResult]:
        results = []
        seen_titles: set[str] = set()
        query_chars = set(query.replace(" ", ""))

        # 按 data-bid 分拆各个书籍卡片，每个 section: [pre, bid, content, bid, content, ...]
        sections = re.split(r'data-bid\s*=\s*["\']?(\d+)["\']?', html)
        for i in range(1, len(sections) - 1, 2):
            bid = sections[i]
            content = sections[i + 1]

            # 书名：从 <h2 class="_searchBookName_..."> 中提取文字（清除内部 <mark> 等标签）
            h2_m = re.search(r'<h2[^>]*class="[^"]*_searchBookName[^"]*"[^>]*>(.*?)</h2>', content, re.DOTALL)
            title = re.sub(r'<[^>]+>', '', h2_m.group(1)).strip() if h2_m else ""

            # 作者：从 <p class="_searchBookAuthor_..."> 中提取文字（清除 <mark> 等）
            author_m = re.search(r'<p[^>]*class="[^"]*_searchBookAuthor[^"]*"[^>]*>(.*?)</p>', content, re.DOTALL)
            author = re.sub(r'<[^>]+>', '', author_m.group(1)).strip() if author_m else ""

            # 简介
            desc_m = re.search(r'<p[^>]*class="[^"]*_searchBookDesc[^"]*"[^>]*>([^<]+)</p>', content)
            desc = desc_m.group(1).strip() if desc_m else ""

            if not title or title in seen_titles:
                continue
            # 关键词过滤
            if query_chars and not any(c in (title + desc) for c in query_chars):
                continue

            seen_titles.add(title)

            # 相关度：精确书名 > 书名含全部关键词 > 书名+简介含关键词
            title_set = set(title.replace(" ", ""))
            if query.replace(" ", "") == title:
                score = 0.95
            elif query_chars and query_chars.issubset(title_set):
                score = 0.75
            elif query_chars and query_chars.issubset(set(title + desc)):
                score = 0.5
            else:
                score = 0.3

            results.append(SearchResult(
                title=title,
                author=author,
                platform=self.platform_name,
                url=f"https://www.qidian.com/book/{bid}/",
                description_snippet=desc[:200],
                relevance_score=score,
            ))
            if len(results) >= max_results:
                break

        return results


class FanqieSearchProvider(BaseSearchProvider):
    platform_name = "番茄小说"
    search_url_template = "https://fanqienovel.com/search?keyword={query}"
    requires_cdp = True


class BiqugeSearchProvider(BaseSearchProvider):
    """笔趣阁聚合站搜索 - requests 直搜，反爬低，主力搜索源"""
    platform_name = "笔趣阁"
    requires_cdp = False

    def __init__(self, timeout: float = 10.0):
        super().__init__(timeout)
        self._mirror = None

    def _get_mirror(self):
        if self._mirror is None:
            try:
                import config as _cfg
                from crawlers import BIQUGE_MIRRORS as _M
                idx = _cfg.get_mirror_index()
                self._mirror = _M[idx % len(_M)]
            except Exception:
                # 降级默认镜像（配置或 crawlers 不可用时）
                self._mirror = {
                    "base": "https://www.xbiquge.la",
                    "search_url": "https://www.xbiquge.la/modules/article/waps.php?searchkey={query}",
                    "encoding": "utf-8",
                }
        return self._mirror

    def search(self, query: str, max_results: int = 5) -> list:
        m = self._get_mirror()
        self.search_url_template = m["search_url"]
        url = self.search_url_template.format(query=urllib.parse.quote(query))
        html = self._fetch_with_retry(url)
        if html is None:
            return []
        results = self._parse_results(html, query, max_results)
        if not results:
            self.last_error = self.last_error or {"code": "no_results", "detail": ""}
        return results

    def _parse_results(self, html: str, query: str, max_results: int) -> list:
        m = self._get_mirror()
        base = m["base"]
        query_chars = set(query.replace(" ", ""))
        results = []
        seen = set()

        if HAS_BS4:
            try:
                soup = BeautifulSoup(html, "lxml")
            except Exception:
                # 修复：lxml 未安装时直接崩溃，降级到 bs4 自带解析器
                soup = BeautifulSoup(html, "html.parser")
            # 笔趣阁搜索结果常见结构：.result-item 或表格行
            items = soup.select(".result-item, .result-game-item, .novelslist2 li")
            if not items:
                rows = soup.select("table tr")
                items = [r for r in rows[1:] if r.select_one("a[href]")]
            for item in items[:max_results * 3]:
                a = item.select_one("a[href]")
                if not a:
                    continue
                title = a.get_text(strip=True)
                href = a.get("href", "")
                if not title or not href or title in seen:
                    continue
                url = urllib.parse.urljoin(base, href)
                author = ""
                for sel in [".author", ".result-game-item-info-tag", "td:nth-child(3)"]:
                    node = item.select_one(sel)
                    if node:
                        author = node.get_text(" ", strip=True)
                        break
                desc = ""
                for sel in [".result-game-item-desc", ".intro"]:
                    node = item.select_one(sel)
                    if node:
                        desc = node.get_text(" ", strip=True)[:200]
                        break
                seen.add(title)
                title_set = set(title.replace(" ", ""))
                if query.replace(" ", "") == title:
                    score = 0.95
                elif query_chars and query_chars.issubset(title_set):
                    score = 0.80
                elif query_chars and any(c in title for c in query_chars):
                    score = 0.55
                else:
                    score = 0.35
                results.append(SearchResult(
                    title=title, author=author, platform=self.platform_name,
                    url=url, description_snippet=desc, relevance_score=score,
                ))
                if len(results) >= max_results:
                    break
        else:
            # 无 bs4 时正则兜底
            pattern = r'<a[^>]+href="([^"]+)"[^>]*>([^<]{2,30})</a>'
            for mm in re.finditer(pattern, html):
                href, title = mm.group(1), mm.group(2).strip()
                if not title or title in seen:
                    continue
                if not re.search(r'/\d+_\d+|book|info', href, re.IGNORECASE):
                    continue
                url = urllib.parse.urljoin(base, href)
                seen.add(title)
                results.append(SearchResult(
                    title=title, platform=self.platform_name, url=url,
                    relevance_score=0.4,
                ))
                if len(results) >= max_results:
                    break
        return results


# ── Provider 注册表 ──
# 注意：笔趣阁为 v2.0 新增主力搜索源（requests 直搜，反爬低）；
# 起点移动端可直搜；番茄需要 CDP 浏览器配合 web-access skill 使用。
SEARCH_PROVIDER_MAP: dict[str, type[BaseSearchProvider]] = {
    "笔趣阁": BiqugeSearchProvider,
    "起点中文网": QidianMobileSearchProvider,
    "番茄小说": FanqieSearchProvider,
}

ALL_PLATFORMS = list(SEARCH_PROVIDER_MAP.keys())

# 已移除的平台（供文档和错误提示使用）
DEPRECATED_PLATFORMS = {
    "纵横中文网": "搜索功能已下线（404）",
    "晋江文学城": "搜索页面结构变更，解析失效",
    "飞卢小说": "搜索接口已404",
    "SF轻小说": "搜索域名失效",
    "刺猬猫": "搜索接口已404",
    "QQ阅读": "搜索接口已404",
}


def get_providers(platforms: list[str] | None = None, timeout: float = 10.0) -> list[BaseSearchProvider]:
    """获取搜索 Provider 实例列表"""
    if platforms is None:
        platforms = ALL_PLATFORMS
    providers = []
    for name in platforms:
        cls = SEARCH_PROVIDER_MAP.get(name)
        if cls:
            providers.append(cls(timeout=timeout))
    return providers


def _search_workers() -> int:
    """搜索并发数（读配置，config 不可用时回退 3）"""
    try:
        import config as _c
        return _c.get_search_concurrency()
    except Exception:
        return 3


# ── 搜索引擎编排器 ──
class FuzzySearchEngine:
    def __init__(self, platforms: list[str] | None = None, timeout: float = 10.0,
                 max_per_platform: int = 5):
        self.providers = get_providers(platforms, timeout)
        self.max_per_platform = max_per_platform

    def search(self, query: str) -> dict:
        """主搜索入口，返回结构化结果字典

        v2.3.0：多平台并发搜索（默认 3 并发，config: search_concurrency）。
        原先串行逐个平台请求，总耗时≈各平台之和；现在是各平台耗时的最大值。
        结果顺序仍按 provider 注册顺序合并，保证输出稳定可复现。
        """
        start_time = time.time()
        skipped: dict[str, str] = {}

        runnable = [p for p in self.providers if not p.requires_cdp]
        for p in self.providers:
            if p.requires_cdp:
                skipped[p.platform_name] = "requires_cdp"

        workers = min(_search_workers(), len(runnable) or 1)
        outcomes: list = []
        if workers > 1 and len(runnable) > 1:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futures = [ex.submit(self._search_one, p, query) for p in runnable]
                outcomes = [f.result() for f in futures]  # 按提交顺序取回
        else:
            outcomes = [self._search_one(p, query) for p in runnable]

        all_results: list[SearchResult] = []
        searched_count = 0
        for p, results, err_msg, ok in outcomes:
            if results:
                all_results.extend(results)
            if ok:
                searched_count += 1
            if err_msg:
                skipped[p.platform_name] = err_msg

        self._score_results(all_results, query)
        all_results.sort(key=lambda r: r.relevance_score, reverse=True)
        all_results = self._deduplicate(all_results)

        return {
            "query": query,
            "results": all_results,
            "platforms_searched": searched_count,
            "platforms_skipped": skipped,
            "search_time_ms": int((time.time() - start_time) * 1000),
        }

    def _search_one(self, provider, query: str) -> tuple:
        """在独立线程中执行单个平台搜索，异常不外泄。

        返回 (provider, results, error_message, searched_ok)。
        provider 各实例独立、无共享状态，可安全并发；异常统一转成
        「意外错误」写进 platforms_skipped，保持与串行版本一致的用户体验。
        """
        try:
            results = provider.search(query, self.max_per_platform)
        except Exception as e:
            return provider, [], f"意外错误: {str(e)[:60]}", False
        err_msg = provider.get_error_message() if provider.last_error else ""
        return provider, results, err_msg, True

    def _score_results(self, results: list[SearchResult], query: str):
        query_chars = set(query.replace(" ", ""))
        query_tokens = [t for t in re.split(r"\s+", query) if t]

        for r in results:
            title = r.title.replace(" ", "")
            desc = r.description_snippet

            if query.replace(" ", "") == title:
                title_score = 1.0
            elif all(c in title for c in query_chars) and len(query_chars) >= 2:
                seq_pos = -1
                all_in_seq = True
                for c in query_chars:
                    pos = title.find(c, seq_pos + 1)
                    if pos == -1:
                        all_in_seq = False
                        break
                    seq_pos = pos
                title_score = 0.85 if all_in_seq else 0.50 * (len(query_chars & set(title)) / max(len(query_chars), 1))
            else:
                overlap = len(query_chars & set(title)) / max(len(query_chars), 1)
                title_score = 0.50 * overlap + 0.30 * (sum(1 for t in query_tokens if t in title) / max(len(query_tokens), 1))

            if desc:
                matched_tokens = sum(1 for t in query_tokens if t in desc)
                matched_chars = len(query_chars & set(desc))
                desc_score = 0.6 * (matched_tokens / max(len(query_tokens), 1)) + 0.4 * (matched_chars / max(len(query_chars), 1))
            else:
                desc_score = 0.0

            author_score = 0.3 if (r.author and any(t in r.author for t in query_tokens)) else 0.0
            r.relevance_score = 0.50 * title_score + 0.40 * desc_score + 0.10 * author_score
            r.match_details = {
                "title_score": round(title_score, 3),
                "desc_score": round(desc_score, 3),
                "author_score": round(author_score, 3),
            }

    def _deduplicate(self, results: list[SearchResult]) -> list[SearchResult]:
        seen: dict[str, SearchResult] = {}
        for r in results:
            key = f"{r.title}|{r.author}" if r.author else r.title
            if key in seen:
                existing = seen[key]
                if len(r.description_snippet) > len(existing.description_snippet):
                    seen[key] = r
            else:
                seen[key] = r
        return list(seen.values())

    def format_table(self, result: dict) -> str:
        lines = []
        query = result["query"]
        results = result["results"]
        lines.append(f"\n🔍 搜索「{query}」")
        lines.append("━" * 80)

        # ── 平台状态面板 ──
        lines.append("  📡 平台状态：")
        for name, cls in SEARCH_PROVIDER_MAP.items():
            if cls is BiqugeSearchProvider:
                lines.append(f"    ✅ {name}  - 可直搜 + 可爬正文（推荐）")
            elif cls is FanqieSearchProvider:
                lines.append(f"    ✅ {name}  - 正常（需CDP浏览器）")
            else:
                lines.append(f"    ✅ {name}  - 正常（可直搜）")
        for name, reason in DEPRECATED_PLATFORMS.items():
            short = reason.split("，")[0].split("（")[0]
            lines.append(f"    ❌ {name}  - {short}")
        lines.append("")

        if not results:
            lines.append("  😕 未找到相关结果")
            lines.append("")
            lines.append("  💡 解决方案（任选一种）：")
            lines.append("     ① 检查网络后重试（笔趣阁镜像可能不稳定，可用 mirrors 命令切换镜像）")
            lines.append("     ② 浏览器打开笔趣阁/起点搜索，找到书后复制URL，用 add-novel <URL> 添加")
            lines.append("     ③ 直接提供小说URL，用 add-novel <URL> 添加到追更列表")
            lines.append("     ④ 对AI助手说「用 web-access 帮我在番茄小说搜索《xxx》」")
        else:
            header = f'  {"#":<3} {"书名":<20} {"作者":<12} {"平台":<10} {"匹配":<5} ★'
            lines.append(header)
            lines.append("  " + "─" * 70)
            for i, r in enumerate(results, 1):
                stars = self._score_stars(r.relevance_score)
                score_label = f"{r.relevance_score:.0%}"
                lines.append(f'  {i:<3} {r.title[:18]:<20} {r.author[:10]:<12} {r.platform:<10} {score_label:<5} {stars}')

        lines.append("━" * 80)
        searched = result["platforms_searched"]
        skipped = len(result.get("platforms_skipped", {}))
        total_p = len(SEARCH_PROVIDER_MAP) + len(DEPRECATED_PLATFORMS)
        lines.append(f"  📊 搜索了 {searched}/{total_p} 个可用平台，找到 {len(results)} 条结果 "
                     f"（耗时 {result['search_time_ms'] / 1000:.1f}秒）")

        # 详细跳过原因
        for name, reason in result.get("platforms_skipped", {}).items():
            if reason != "requires_cdp":
                lines.append(f"  ⚠️  {name}：{reason}")

        if results:
            lines.append("")
            lines.append("  💡 使用 add-novel <URL> 将小说添加到追更列表")
        lines.append("")
        return "\n".join(lines)

    def format_json(self, result: dict) -> str:
        output = {
            "query": {"raw": result["query"]},
            "total_results": len(result["results"]),
            "platforms_searched": result["platforms_searched"],
            "platforms_skipped": result["platforms_skipped"],
            "search_time_ms": result["search_time_ms"],
            "deprecated_platforms": DEPRECATED_PLATFORMS,
            "results": [
                {
                    "rank": i + 1,
                    "title": r.title,
                    "author": r.author,
                    "platform": r.platform,
                    "url": r.url,
                    "description_snippet": r.description_snippet,
                    "word_count": r.word_count,
                    "status": r.status,
                    "relevance_score": round(r.relevance_score, 4),
                    "match_details": r.match_details,
                }
                for i, r in enumerate(result["results"])
            ],
        }
        return json.dumps(output, ensure_ascii=False, indent=2)

    def format_simple(self, result: dict) -> str:
        lines = []
        for i, r in enumerate(result["results"], 1):
            stars = self._score_stars(r.relevance_score)
            lines.append(f"[{r.platform}] {r.title} - {r.author} | {r.url} | {stars}")
        return "\n".join(lines)

    def _score_stars(self, score: float) -> str:
        if score >= 0.80:
            return "★★★★★"
        if score >= 0.60:
            return "★★★★☆"
        if score >= 0.40:
            return "★★★☆☆"
        if score >= 0.20:
            return "★★☆☆☆"
        return "★☆☆☆☆"
