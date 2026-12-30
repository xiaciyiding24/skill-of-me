#!/usr/bin/env python3
"""
爬虫层 - 章节正文与目录爬取

混合平台策略：
- BiqugeCrawler（主力）：笔趣阁聚合站，requests 直爬，反爬低，多镜像自动切换
- QidianCatalogCrawler：起点仅元信息，正文需 VIP/Playwright
- ZonghengCrawler：纵横目录+正文
- GenericCrawler：通用规则解析任意站点
- PlaywrightCrawler（可选）：处理 JS 渲染页，需用户主动启用

所有爬虫遵守礼貌延时（config.crawl_delay），随机 UA 轮换。
"""
import sys
sys.dont_write_bytecode = True  # 禁止生成 .pyc/__pycache__（交付防护）

import re
import time
import random
import ssl
import urllib.request
import urllib.parse
import urllib.error
from dataclasses import dataclass
from html import unescape
from typing import Optional

import config

# bs4 可选：缺失时降级到正则解析
try:
    from bs4 import BeautifulSoup
    HAS_BS4 = True
except ImportError:
    HAS_BS4 = False


def make_soup(html):
    """构建 BeautifulSoup，优先 lxml，降级 html.parser（bs4 自带，无需额外依赖）"""
    if not HAS_BS4:
        return None
    try:
        return BeautifulSoup(html, "lxml")
    except Exception:
        return BeautifulSoup(html, "html.parser")


@dataclass
class ChapterMeta:
    """章节元信息"""
    num: float
    title: str
    url: str


# ── 笔趣阁镜像列表（预置，失效可通过 mirrors 命令切换/添加）──
# v2.2.0: 新增多个镜像源（69shu、biquge.tv、biquge.info 等）
BIQUGE_MIRRORS = [
    {
        "name": "xbiqugu.la",
        "base": "https://www.xbiqugu.la",
        "search_url": "https://www.xbiqugu.la/modules/article/waps.php?searchkey={query}",
        "catalog_selector": "#list dd a",
        "content_selector": "#content",
        "encoding": "utf-8",
    },
    {
        "name": "xbiquge.la",
        "base": "https://www.xbiquge.la",
        "search_url": "https://www.xbiquge.la/modules/article/waps.php?searchkey={query}",
        "catalog_selector": "#list dd a",
        "content_selector": "#content",
        "encoding": "utf-8",
    },
    {
        "name": "69shu.pro",
        "base": "https://www.69shu.pro",
        "search_url": "https://www.69shu.pro/search.htm?keyword={query}",
        "catalog_selector": "#chapterlist a, .chapterlist a",
        "content_selector": "#content, .content, #BookText",
        "encoding": "utf-8",
    },
    {
        "name": "biquge.tv",
        "base": "https://www.biquge.tv",
        "search_url": "https://www.biquge.tv/modules/article/search.php?searchkey={query}",
        "catalog_selector": "#list dd a",
        "content_selector": "#content",
        "encoding": "utf-8",
    },
    {
        "name": "biquge.info",
        "base": "https://www.biquge.info",
        "search_url": "https://www.biquge.info/modules/article/search.php?searchkey={query}",
        "catalog_selector": "#list dd a",
        "content_selector": "#content",
        "encoding": "utf-8",
    },
    {
        "name": "biquwx.la",
        "base": "https://www.biquwx.la",
        "search_url": "https://www.biquwx.la/modules/article/waps.php?searchkey={query}",
        "catalog_selector": "#list dd a",
        "content_selector": "#content",
        "encoding": "utf-8",
    },
]

# 常见水印/广告片段（清洗时移除）
WATERMARK_PATTERNS = [
    r'笔趣阁[^\n]*',
    r'www\.[a-z0-9]+\.(la|com|co|net|cc|org|info)[^\n]*',
    r'本章未完[，,].*?继续阅读[^\n]*',
    r'手机用户请浏览.*?阅读[^\n]*',
    r'一秒记住.*?[^\n]*',
    r'【1秒记住.*?】',
    r'\(本章未完[^)]*\)',
    r'百度搜索.*?最佳体验',
    r'最新网址.*?[^\n]*',
]


class BaseContentCrawler:
    """爬虫基类：通用 fetch、清洗、礼貌延时"""
    platform_name = "通用"

    headers_pool = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
        "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36",
    ]

    def __init__(self, delay=None, proxy=None):
        self.delay = delay if delay is not None else config.get_crawl_delay()
        self.proxy = proxy if proxy is not None else config.get_proxy()
        self.last_error: Optional[str] = None

    def _random_headers(self):
        return {
            "User-Agent": random.choice(self.headers_pool),
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Accept-Encoding": "gzip, deflate",
        }

    @staticmethod
    def _decompress(raw, content_encoding):
        """自动解压 gzip/deflate 响应体（urllib 默认不解压）"""
        enc = (content_encoding or '').lower()
        if 'gzip' in enc:
            try:
                import gzip
                return gzip.decompress(raw)
            except Exception:
                pass
        elif 'deflate' in enc:
            try:
                import zlib
                return zlib.decompress(raw, -zlib.MAX_WBITS)
            except Exception:
                try:
                    import zlib
                    return zlib.decompress(raw)
                except Exception:
                    pass
        return raw

    def fetch(self, url, encoding=None, timeout=15):
        """带 gzip 解压与编码探测的页面获取，返回 (text, error)"""
        req = urllib.request.Request(url, headers=self._random_headers())
        ssl_ctx = ssl.create_default_context()
        ssl_ctx.check_hostname = False
        ssl_ctx.verify_mode = ssl.CERT_NONE
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ssl_ctx) as resp:
                raw = resp.read()
                raw = self._decompress(raw, resp.headers.get('Content-Encoding', ''))
        except urllib.error.HTTPError as e:
            return None, f"HTTP {e.code}"
        except urllib.error.URLError as e:
            reason = str(e.reason).lower()
            if "timeout" in reason or "timed out" in reason:
                return None, "请求超时"
            if "getaddrinfo" in reason or "name" in reason:
                return None, "域名解析失败"
            return None, f"连接失败: {str(e.reason)[:60]}"
        except Exception as e:
            return None, f"请求异常: {str(e)[:60]}"
        return self._decode(raw, encoding), None

    def _decode(self, raw, encoding=None):
        if encoding:
            try:
                return raw.decode(encoding, errors="replace")
            except Exception:
                pass
        # 从 meta 探测编码
        head = raw[:4096]
        meta_enc = None
        m = re.search(rb'charset[="\s]+([a-zA-Z0-9_-]+)', head, re.IGNORECASE)
        if m:
            meta_enc = m.group(1).decode("ascii", errors="ignore").lower()
        candidates = []
        if meta_enc and meta_enc not in ("utf-8", "utf8"):
            candidates.append(meta_enc)
        candidates.extend(["utf-8", "gbk", "gb2312", "gb18030"])
        for enc in candidates:
            try:
                text = raw.decode(enc, errors="replace")
                if text.count('�') / max(len(text), 1) <= 0.05:
                    return text
            except Exception:
                continue
        return raw.decode("utf-8", errors="replace")

    def clean_text(self, text):
        """清洗正文：去 HTML 标签、水印广告、多余空行"""
        text = re.sub(r'<script[^>]*>.*?</script>', '', text, flags=re.DOTALL)
        text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.DOTALL)
        text = re.sub(r'<[^>]+>', '', text)
        text = unescape(text)
        for pat in WATERMARK_PATTERNS:
            text = re.sub(pat, '', text, flags=re.IGNORECASE)
        text = re.sub(r'\r\n', '\n', text)
        text = re.sub(r'\n{3,}', '\n\n', text)
        return text.strip()

    def polite_sleep(self):
        if self.delay > 0:
            time.sleep(max(0, self.delay + random.uniform(-0.3, 0.3)))

    def fetch_chapter_robust(self, chapter_meta: ChapterMeta, retries: int = None) -> str:
        """爬取单章正文（带重试）：正文为空/过短视为瞬时失败自动重试，结束后礼貌延时。

        v2.1.0 新增：镜像偶发空响应/超时不再直接丢章，配合 CLI 并发爬取使用。
        v2.3.0：重试次数可由配置 chapter_retries 控制（默认 1，0=不重试）；
                重试退避随次数递增，避免连续撞同一台抖动节点。
        """
        if retries is None:
            retries = config.get_chapter_retries()
        content = self.fetch_chapter(chapter_meta)
        attempt = 0
        while (not content or len(content) <= 50) and attempt < retries:
            attempt += 1
            time.sleep(1.0 * attempt + random.uniform(0, 0.5))
            retry_content = self.fetch_chapter(chapter_meta)
            if retry_content and len(retry_content) > 50:
                content = retry_content
        self.polite_sleep()
        return content or ""

    def fetch_catalog(self, novel_row) -> list:
        """爬取目录页，返回 ChapterMeta 列表"""
        raise NotImplementedError

    def fetch_chapter(self, chapter_meta: ChapterMeta) -> str:
        """爬取单章正文"""
        raise NotImplementedError


class BiqugeCrawler(BaseContentCrawler):
    """笔趣阁聚合站爬虫 - 主力，多镜像自动切换"""
    platform_name = "笔趣阁"

    def __init__(self, mirror_index=None, **kwargs):
        super().__init__(**kwargs)
        if mirror_index is None:
            mirror_index = config.get_mirror_index()
        self.mirror = BIQUGE_MIRRORS[mirror_index % len(BIQUGE_MIRRORS)]
        self.base = self.mirror["base"]

    def fetch_catalog(self, novel_row) -> list:
        catalog_url = novel_row["catalog_url"] or novel_row["url"]
        text, err = self.fetch(catalog_url, encoding=self.mirror.get("encoding"))
        if err:
            self.last_error = err
            return []
        return self._parse_catalog(text, catalog_url)

    def _parse_catalog(self, html, base_url) -> list:
        chapters = []
        if HAS_BS4:
            soup = make_soup(html)
            links = soup.select(self.mirror["catalog_selector"]) or soup.select("#list a")
            for i, a in enumerate(links, 1):
                title = a.get_text(strip=True)
                href = a.get("href", "")
                if not title or not href:
                    continue
                url = urllib.parse.urljoin(base_url, href)
                chapters.append(ChapterMeta(num=i, title=title, url=url))
        else:
            # 正则兜底
            pattern = r'<a[^>]+href="([^"]+\.html?)"[^>]*>([^<]+)</a>'
            for i, m in enumerate(re.finditer(pattern, html), 1):
                href, title = m.group(1), m.group(2).strip()
                url = urllib.parse.urljoin(base_url, href)
                chapters.append(ChapterMeta(num=i, title=title, url=url))
        return chapters

    def fetch_chapter(self, chapter_meta: ChapterMeta) -> str:
        text, err = self.fetch(chapter_meta.url, encoding=self.mirror.get("encoding"))
        if err:
            self.last_error = err
            return ""
        return self._parse_content(text)

    def _parse_content(self, html) -> str:
        if HAS_BS4:
            soup = make_soup(html)
            node = soup.select_one(self.mirror["content_selector"])
            if not node:
                # 备选 selector
                for sel in ["#content", ".content", "#BookText", "#htmlContent",
                            ".chapter-content", "#bookContent"]:
                    node = soup.select_one(sel)
                    if node:
                        break
            if not node:
                return ""
            for br in node.find_all("br"):
                br.replace_with("\n")
            content = node.get_text("\n")
        else:
            m = re.search(r'<div[^>]*id="content"[^>]*>(.*?)</div>', html, re.DOTALL)
            content = m.group(1) if m else ""
        return self.clean_text(content)

    def search(self, query, max_results=10):
        """笔趣阁站内搜索，返回 [{title, url, platform}]"""
        url = self.mirror["search_url"].format(query=urllib.parse.quote(query))
        text, err = self.fetch(url, encoding=self.mirror.get("encoding"))
        if err:
            self.last_error = err
            return []
        results = []
        if HAS_BS4:
            soup = make_soup(text)
            # 笔趣阁搜索结果常见结构
            items = (soup.select(".result-item, .result-game-item, .novelslist li, "
                                 "table.grid tr")[1:] if soup.select("table.grid tr") else
                     soup.select(".result-item, .result-game-item"))
            for item in items[:max_results]:
                a = item.select_one("a[href]")
                if not a:
                    continue
                title = a.get_text(strip=True)
                href = a.get("href", "")
                if not title or not href:
                    continue
                book_url = urllib.parse.urljoin(self.base, href)
                results.append({"title": title, "url": book_url, "platform": "笔趣阁"})
        return results


class QidianCatalogCrawler(BaseContentCrawler):
    """起点中文网 - 仅元信息，正文需 VIP 或 Playwright"""
    platform_name = "起点中文网"

    def fetch_catalog(self, novel_row) -> list:
        # 起点目录页 JS 渲染，requests 拿不到
        self.last_error = ("起点目录为 JS 渲染，requests 无法获取。"
                           "建议：① 用笔趣阁源（搜同名书）；② 启用 Playwright（config set enable_browser true）")
        return []

    def parse_meta(self, url, html):
        """从起点详情页解析元信息"""
        title = (self._re(html, r'<h1[^>]*>(.*?)</h1>')
                 or self._re(html, r'"bookName"\s*:\s*"([^"]+)"')
                 or self._re(html, r'<span class="title">(.*?)</span>'))
        author = (self._re(html, r'<a[^>]*class="writer"[^>]*>(.*?)</a>')
                  or self._re(html, r'"authorName"\s*:\s*"([^"]+)"')
                  or self._re(html, r'作者[：:]\s*([^<\n]+)'))
        desc = (self._re(html, r'<div[^>]*class="book-intro[^"]*"[^>]*>(.*?)</div>', re.DOTALL)
                or self._re(html, r'<p class="intro">(.*?)</p>', re.DOTALL) or "")
        status = "连载中" if "连载" in html else ("完结" if "完结" in html else "")
        return {
            "title": self._clean(title),
            "author": self._clean(author),
            "description": self._clean(desc),
            "status": status,
            "platform": "起点中文网",
            "url": url,
        }

    def _re(self, html, pattern, flags=0):
        m = re.search(pattern, html, flags)
        return m.group(1) if m else ""

    def _clean(self, text):
        return re.sub(r'<[^>]+>', '', text or '').strip()


class ZonghengCrawler(BaseContentCrawler):
    """纵横中文网"""
    platform_name = "纵横中文网"

    def fetch_catalog(self, novel_row) -> list:
        url = novel_row["catalog_url"] or novel_row["url"]
        text, err = self.fetch(url)
        if err:
            self.last_error = err
            return []
        chapters = []
        if HAS_BS4:
            soup = make_soup(text)
            links = (soup.select(".chapter-list a, .bookChapter a, #chapterList a")
                     or soup.select(".chapter a, .chapterList a"))
            for i, a in enumerate(links, 1):
                href = a.get("href", "")
                title = a.get_text(strip=True)
                if not title or not href:
                    continue
                url2 = urllib.parse.urljoin(url, href)
                chapters.append(ChapterMeta(num=i, title=title, url=url2))
        return chapters

    def fetch_chapter(self, chapter_meta):
        text, err = self.fetch(chapter_meta.url)
        if err:
            self.last_error = err
            return ""
        if HAS_BS4:
            soup = make_soup(text)
            for sel in [".content", "#chaptercontent", ".read-content", "#content"]:
                node = soup.select_one(sel)
                if node and len(node.get_text()) > 100:
                    for br in node.find_all("br"):
                        br.replace_with("\n")
                    return self.clean_text(node.get_text("\n"))
        return ""


class GenericCrawler(BaseContentCrawler):
    """通用爬虫：基于通用规则解析任意网文站点"""
    platform_name = "通用"

    def fetch_catalog(self, novel_row) -> list:
        url = novel_row["catalog_url"] or novel_row["url"]
        text, err = self.fetch(url)
        if err:
            self.last_error = err
            return []
        if not HAS_BS4:
            return []
        soup = make_soup(text)
        chapters = []
        seen = set()
        # 通用策略：链接含 chapter/数字/.html 且文本像章节名
        for a in soup.select("a[href]"):
            href = a.get("href", "")
            title = a.get_text(strip=True)
            if not title or len(title) > 60 or len(title) < 2:
                continue
            if not re.search(r'(chapter|/\d+|\.html?)', href, re.IGNORECASE):
                continue
            full = urllib.parse.urljoin(url, href)
            if full in seen:
                continue
            seen.add(full)
            chapters.append(ChapterMeta(num=len(chapters) + 1, title=title, url=full))
        return chapters

    def fetch_chapter(self, chapter_meta):
        text, err = self.fetch(chapter_meta.url)
        if err:
            self.last_error = err
            return ""
        if not HAS_BS4:
            return ""
        soup = make_soup(text)
        for sel in ["#content", ".content", "#BookText", "#htmlContent",
                    ".chapter-content", ".read-content", "#chaptercontent",
                    "article", ".novel-content", "#bookContent"]:
            node = soup.select_one(sel)
            if node and len(node.get_text()) > 200:
                for br in node.find_all("br"):
                    br.replace_with("\n")
                return self.clean_text(node.get_text("\n"))
        return ""


class PlaywrightCrawler(BaseContentCrawler):
    """可选：Playwright 浏览器爬虫，处理 JS 渲染页（起点正文、番茄等）"""
    platform_name = "浏览器渲染"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._playwright = None
        self._browser = None

    def _ensure_browser(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.last_error = ("未安装 playwright，请运行:\n"
                               "  pip install playwright\n"
                               "  playwright install chromium")
            return False
        if self._browser is None:
            self._playwright = sync_playwright().start()
            launch_args = {"headless": True}
            if self.proxy:
                launch_args["proxy"] = {"server": self.proxy.get("http", "")}
            self._browser = self._playwright.chromium.launch(**launch_args)
        return True

    def fetch(self, url, encoding=None, timeout=20):
        if not self._ensure_browser():
            return None, self.last_error
        try:
            page = self._browser.new_page()
            page.set_extra_http_headers({"Accept-Language": "zh-CN,zh;q=0.9"})
            page.goto(url, timeout=timeout * 1000, wait_until="domcontentloaded")
            html = page.content()
            page.close()
            return html, None
        except Exception as e:
            return None, f"浏览器渲染失败: {str(e)[:60]}"

    def close(self):
        try:
            if self._browser:
                self._browser.close()
            if self._playwright:
                self._playwright.stop()
        except Exception:
            pass
        self._browser = None
        self._playwright = None


# ── 番茄小说爬虫（v2.2.0 新增）──
class FanqieCrawler(BaseContentCrawler):
    """番茄小说爬虫 - 使用 Playwright 渲染"""
    platform_name = "番茄小说"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._playwright = None
        self._browser = None

    def _ensure_browser(self):
        """确保 Playwright 浏览器已启动"""
        if self._browser:
            return True
        try:
            from playwright.sync_api import sync_playwright
            self._playwright = sync_playwright().start()
            launch_args = {"headless": True}
            if self.proxy:
                launch_args["proxy"] = {"server": self.proxy.get("http", "")}
            self._browser = self._playwright.chromium.launch(**launch_args)
            return True
        except ImportError:
            self.last_error = "未安装 playwright，请运行: pip install playwright && playwright install chromium"
            return False
        except Exception as e:
            self.last_error = f"浏览器启动失败: {str(e)[:60]}"
            return False

    def fetch(self, url, encoding=None, timeout=25):
        """使用 Playwright 获取页面"""
        if not self._ensure_browser():
            return None, self.last_error
        try:
            page = self._browser.new_page()
            page.set_extra_http_headers({"Accept-Language": "zh-CN,zh;q=0.9"})
            page.goto(url, timeout=timeout * 1000, wait_until="domcontentloaded")
            page.wait_for_timeout(2000)
            html = page.content()
            page.close()
            return html, None
        except Exception as e:
            return None, f"番茄小说渲染失败: {str(e)[:60]}"

    def fetch_catalog(self, novel_row) -> list:
        """获取番茄小说目录"""
        url = novel_row["catalog_url"] or novel_row["url"]
        text, err = self.fetch(url)
        if err:
            self.last_error = err
            return []
        if not HAS_BS4:
            return []
        soup = make_soup(text)
        chapters = []
        for sel in [".chapter-item a", "a[href*='/chapter']", ".catalog-list a"]:
            items = soup.select(sel)
            if items:
                for i, a in enumerate(items, 1):
                    title = a.get_text(strip=True)
                    href = a.get("href", "")
                    if not title or not href:
                        continue
                    full_url = urllib.parse.urljoin(url, href)
                    chapters.append(ChapterMeta(num=i, title=title, url=full_url))
                break
        return chapters

    def fetch_chapter(self, chapter_meta: ChapterMeta) -> str:
        """获取番茄小说章节正文"""
        text, err = self.fetch(chapter_meta.url)
        if err:
            self.last_error = err
            return ""
        if not HAS_BS4:
            return ""
        soup = make_soup(text)
        for sel in [".muye-reader-content .read-content", "#novelContent",
                    ".chapter-content", ".read-content", "#content"]:
            node = soup.select_one(sel)
            if node and len(node.get_text()) > 200:
                for br in node.find_all("br"):
                    br.replace_with("\n")
                return self.clean_text(node.get_text("\n"))
        return ""

    def close(self):
        """关闭浏览器"""
        try:
            if self._browser:
                self._browser.close()
            if self._playwright:
                self._playwright.stop()
        except Exception:
            pass
        self._browser = None
        self._playwright = None


# ── 69shu 特殊解析支持 ──
class Shu69Crawler(BiqugeCrawler):
    """69书吧特殊解析（继承笔趣阁，微调选择器）"""
    platform_name = "69书吧"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._69shu_mirror = {
            "name": "69shu.pro",
            "base": "https://www.69shu.pro",
            "catalog_selector": "#chapterlist a, .chapterlist a, .list-chapter a",
            "content_selector": "#content, .content, #BookText, #novelContent",
            "encoding": "utf-8",
        }
        self.mirror = self._69shu_mirror
        self.base = self._69shu_mirror["base"]

    def fetch_chapter(self, chapter_meta: ChapterMeta) -> str:
        """69shu 章节获取（特殊处理）"""
        text, err = self.fetch(chapter_meta.url)
        if err:
            self.last_error = err
            return ""
        if not HAS_BS4:
            return ""
        soup = make_soup(text)
        for sel in self._69shu_mirror["content_selector"].split(", "):
            node = soup.select_one(sel.strip())
            if node and len(node.get_text()) > 100:
                for br in node.find_all("br"):
                    br.replace_with("\n")
                for ad in node.select(".ad, .shu69-ad, script, style"):
                    ad.decompose()
                return self.clean_text(node.get_text("\n"))
        return ""


# ── 爬虫路由 ──
def detect_platform(url):
    """检测平台（v2.2.0 扩展：69shu、番茄正式支持）"""
    url_lower = url.lower()
    if "69shu" in url_lower or "69书吧" in url_lower:
        return "69书吧"
    if "biquge" in url_lower or "biquwx" in url_lower or "biqu" in url_lower:
        return "笔趣阁"
    if "qidian" in url_lower:
        return "起点中文网"
    if "zongheng" in url_lower:
        return "纵横中文网"
    if "fanqie" in url_lower:
        return "番茄小说"
    if "jjwxc" in url_lower:
        return "晋江文学城"
    if "faloo" in url_lower:
        return "飞卢小说"
    if "sfacg" in url_lower:
        return "SF轻小说"
    if "ciweimao" in url_lower:
        return "刺猬猫"
    if "book.qq.com" in url_lower:
        return "QQ阅读"
    return "未知平台"


def get_crawler(url, platform=None):
    """根据 URL/平台返回合适的爬虫实例（v2.2.0 扩展）"""
    if not platform:
        platform = detect_platform(url)
    if platform == "69书吧":
        return Shu69Crawler()
    if platform == "番茄小说":
        if config.is_browser_enabled():
            return FanqieCrawler()
        return GenericCrawler()  # 降级
    if platform == "笔趣阁":
        return BiqugeCrawler()
    if platform == "起点中文网":
        return QidianCatalogCrawler()
    if platform == "纵横中文网":
        return ZonghengCrawler()
    return GenericCrawler()


def get_browser_crawler():
    """获取 Playwright 爬虫（仅在 enable_browser=true 时返回实例，否则 None）"""
    if not config.is_browser_enabled():
        return None
    return PlaywrightCrawler()


def test_mirror(mirror_index):
    """测试某个笔趣阁镜像是否可用，返回 (ok, info)"""
    m = BIQUGE_MIRRORS[mirror_index % len(BIQUGE_MIRRORS)]
    crawler = BiqugeCrawler(mirror_index=mirror_index, delay=0)
    try:
        text, err = crawler.fetch(m["base"], timeout=8)
        if err:
            return False, f"❌ {m['name']}: {err}"
        return True, f"✅ {m['name']}: 可访问 ({len(text)} bytes)"
    except Exception as e:
        return False, f"❌ {m['name']}: {str(e)[:60]}"
