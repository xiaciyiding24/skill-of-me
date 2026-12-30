"""浏览器渲染收集器（collector: browser）：基于可选依赖 Playwright 处理 JS 渲染页面。

- 零强依赖：未安装 Playwright 时返回 kind="dependency" 的明确指引，不影响其它收集器；
- 优先复用本机已安装的 Edge / Chrome（channel=msedge / chrome），无需下载 Chromium；
- 支持将用户自己的 Cookie 注入浏览器上下文（headers.Cookie，支持 ${ENV}），不绕过登录墙。
"""
from __future__ import annotations

from urllib.parse import urljoin, urlsplit

from finmark.collectors_base import BaseCollector, CollectResult, SourceError, headers_for

_EXTRACT_JS = """
(linkSelector) => {
  const norm = (u) => {
    try { return new URL(u, document.baseURI).href; } catch (e) { return ''; }
  };
  const links = [];
  const sel = linkSelector || 'a[href]';
  document.querySelectorAll(sel).forEach(a => {
    const t = (a.innerText || a.textContent || '').replace(/\\s+/g, ' ').trim();
    const h = norm(a.getAttribute('href') || '');
    let img = '';
    const im = a.querySelector('img');
    if (im) img = im.getAttribute('data-src') || im.getAttribute('src') || '';
    if (h) links.push({text: t, href: h, img: img ? norm(img) : ''});
  });
  const metas = {};
  document.querySelectorAll('meta').forEach(m => {
    const k = m.getAttribute('property') || m.getAttribute('name');
    if (k && m.content && !metas[k]) metas[k] = m.content;
  });
  const imgs = Array.from(document.querySelectorAll('img')).map(i =>
    i.getAttribute('data-src') || i.getAttribute('data-original') || i.getAttribute('src') || '')
    .filter(Boolean).map(norm).filter(Boolean);
  const vids = Array.from(document.querySelectorAll('video[src], video source[src]')).map(v => norm(v.src)).filter(Boolean);
  return {
    title: (metas['og:title'] || document.title || '').trim(),
    description: (metas['og:description'] || metas['description'] || '').slice(0, 500),
    cover: metas['og:image'] ? norm(metas['og:image']) : '',
    links: links,
    images: imgs.slice(0, 40),
    videos: vids.slice(0, 10),
    text: (document.body ? document.body.innerText : '').slice(0, 30000)
  };
}
"""


def _launch_browser(p, headless: bool, channel_opt: str = "auto"):
    attempts = []
    if channel_opt and channel_opt != "auto":
        attempts = [channel_opt]
    else:
        attempts = ["msedge", "chrome", None]
    last_err = None
    for ch in attempts:
        try:
            if ch:
                return p.chromium.launch(channel=ch, headless=headless), ch
            return p.chromium.launch(headless=headless), "bundled-chromium"
        except Exception as e:  # noqa: BLE001 - 尝试下一个浏览器通道
            last_err = e
    raise RuntimeError(
        f"未能启动 Edge/Chrome/Chromium（{str(last_err)[:160]}）。"
        "可安装 Chrome/Edge，或执行 `playwright install chromium` 后重试")


class BrowserCollector(BaseCollector):
    name = "browser"

    def __init__(self, http=None, timeout_ms: int = 30000, wait_ms: int = 2000):
        self.http = http
        self.timeout_ms = timeout_ms
        self.wait_ms = wait_ms

    def fetch(self, institution, channel_source) -> CollectResult:
        result = CollectResult()
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            return CollectResult(errors=[SourceError(
                institution.name, channel_source.channel, "dependency",
                "浏览器渲染收集器需要 Playwright：pip install playwright（核心包无需下载 Chromium，"
                "Windows/macOS 可直接调用系统 Edge/Chrome；也可执行 playwright install chromium）。"
                "若不便安装，请改用 web/rss/import 收集器")])
        except Exception as e:  # noqa: BLE001
            return CollectResult(errors=[SourceError(institution.name, channel_source.channel,
                                                     "dependency", f"Playwright 导入异常: {e}")])

        opts = getattr(channel_source, "options", None) or {}
        urls = list(channel_source.start_urls or []) + list(opts.get("urls") or [])
        if not urls:
            result.errors.append(SourceError(institution.name, channel_source.channel,
                                             "config", "browser 收集器需要提供 start_urls"))
            return result

        mode = opts.get("mode", "links")  # links（从渲染页提取链接） / detail（页面本身即素材）
        headless = bool(opts.get("headless", True))
        timeout_ms = int(opts.get("timeout_ms", self.timeout_ms) or self.timeout_ms)
        wait_ms = int(opts.get("wait_ms", self.wait_ms) or 0)
        max_items = int(opts.get("max_items", opts.get("max_links", 50)) or 50)
        min_title_len = int(opts.get("min_title_len", 4) or 4)
        link_selector = opts.get("link_selector", "")
        keywords = channel_source.include_keywords or []
        exclude = list(getattr(channel_source, "exclude_keywords", None) or [])
        hdrs = headers_for(channel_source)
        cookie_str = hdrs.pop("Cookie", "") or hdrs.pop("cookie", "")

        try:
            with sync_playwright() as p:
                browser, used_ch = _launch_browser(p, headless, opts.get("browser_channel", "auto"))
                try:
                    context = browser.new_context(
                        user_agent=hdrs.get("User-Agent") or None,
                        locale="zh-CN", ignore_https_errors=True,
                        viewport={"width": 1366, "height": 900})
                    if cookie_str and urls:
                        host = urlsplit(urls[0]).hostname or ""
                        ck_list = []
                        for pair in cookie_str.split(";"):
                            if "=" not in pair:
                                continue
                            name, val = pair.split("=", 1)
                            if name.strip():
                                ck_list.append({"name": name.strip(), "value": val.strip(),
                                                "domain": host, "path": "/"})
                        if ck_list:
                            context.add_cookies(ck_list)
                    page = context.new_page()
                    if hdrs:
                        page.set_extra_http_headers({k: v for k, v in hdrs.items()
                                                     if k.lower() not in ("user-agent", "cookie")})
                    for u in urls:
                        try:
                            page.goto(u, wait_until="domcontentloaded", timeout=timeout_ms)
                            if wait_ms:
                                page.wait_for_timeout(wait_ms)
                            data = page.evaluate(_EXTRACT_JS, link_selector)
                            final_u = page.url or u
                        except Exception as e:  # noqa: BLE001 - 单页超时/导航异常隔离
                            kind = "timeout" if "timeout" in str(e).lower() else "blocked"
                            result.errors.append(SourceError(institution.name, channel_source.channel,
                                                             kind, f"浏览器打开页面失败: {str(e)[:180]}", url=u))
                            continue

                        if mode == "detail":
                            m = self.make_material(institution, channel_source,
                                                   title=data.get("title") or u, url=final_u,
                                                   summary=data.get("description") or "")
                            m.extra.update({
                                "cover": data.get("cover", ""), "images": data.get("images", []),
                                "video_urls": data.get("videos", []),
                                "content_text": data.get("text", ""),
                                "skip_detail_fetch": True, "title_explicit": False,
                                "browser_channel": used_ch,
                            })
                            result.materials.append(m)
                            continue

                        seen = set()
                        n = 0
                        for lk in data.get("links") or []:
                            if n >= max_items:
                                break
                            t, href = (lk.get("text") or "").strip(), lk.get("href") or ""
                            if not href.startswith(("http://", "https://")) or len(t) < min_title_len:
                                continue
                            if keywords and not any(k in t for k in keywords):
                                continue
                            if exclude and any(k in t for k in exclude):
                                continue
                            if opts.get("same_domain", True):
                                h = urlsplit(href).netloc.lower()
                                b = urlsplit(final_u).netloc.lower()
                                b_bare = b[4:] if b.startswith("www.") else b
                                if h != b_bare and not h.endswith("." + b_bare):
                                    continue
                            if href in seen:
                                continue
                            seen.add(href)
                            m = self.make_material(institution, channel_source, title=t, url=href)
                            if lk.get("img"):
                                m.extra["images"] = [urljoin(final_u, lk["img"])]
                            result.materials.append(m)
                            n += 1
                finally:
                    browser.close()
        except Exception as e:  # noqa: BLE001 - 浏览器整体失败（如依赖缺失/权限）隔离
            msg = str(e)
            kind = "dependency" if "playwright" in msg.lower() or "executable" in msg.lower() else "exception"
            result.errors.append(SourceError(institution.name, channel_source.channel, kind, msg[:240]))
        return result
