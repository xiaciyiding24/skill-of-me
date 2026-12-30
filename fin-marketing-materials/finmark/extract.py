"""HTML/正文/日期/媒体地址提取（纯标准库实现，跨平台行为一致，无额外依赖）。"""
from __future__ import annotations

import html as html_lib
import re
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urljoin

_CN_TZ = timezone(timedelta(hours=8))  # 国内金融营销素材统一按北京时间口径
_DATE_RE = re.compile(r"(20\d{2})[-/年.](\d{1,2})[-/月.](\d{1,2})(?:日)?")
_DOC_LINK_RE = re.compile(r"\.(pdf|docx?|pptx?|xlsx?)(\?|#|$)", re.I)
_BAD_IMG_TOKENS = ("logo", "icon", "avatar", "qrcode", "qr_code", "emoji", "loading",
                   "blank", "spinner", "sprite", "placeholder", "transparent", ".svg")
_SKIP_TEXT_TAGS = {"script", "style", "noscript", "svg", "template", "nav", "footer"}
_VOID_TAGS = {"br", "img", "meta", "link", "input", "hr", "source", "wbr", "area", "base", "col", "embed", "param", "track"}
_BLOCK_TAGS = {"p", "div", "section", "article", "h1", "h2", "h3", "h4", "li",
               "br", "blockquote", "tr"}

_ISO_DATE_PREFIX = re.compile(r"^\s*(20\d{2})-(\d{1,2})-(\d{1,2})")


def parse_any_date(raw: str) -> str:
    """把常见日期格式/Unix 时间戳解析为 YYYY-MM-DD，失败返回空串。"""
    if raw is None:
        return ""
    if isinstance(raw, (int, float)):
        raw = str(int(raw))
    raw = str(raw).strip()
    if not raw:
        return ""

    # Unix 时间戳（秒 10 位或毫秒 13 位，可带小数字符）
    if re.fullmatch(r"\d{10}(?:\.\d+)?", raw):
        ts = float(raw)
        if 1_000_000_000 <= ts <= 4_100_000_000:
            return datetime.fromtimestamp(ts, tz=_CN_TZ).strftime("%Y-%m-%d")
    if re.fullmatch(r"\d{13}", raw):
        ts = int(raw) / 1000.0
        if 1_000_000_000 <= ts <= 4_100_000_000:
            return datetime.fromtimestamp(ts, tz=_CN_TZ).strftime("%Y-%m-%d")

    m = _ISO_DATE_PREFIX.search(raw)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"

    m = _DATE_RE.search(raw)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"

    # 微博/社区相对时间
    today = datetime.now(_CN_TZ).date()
    if raw in ("刚刚",) or raw.endswith("秒前") or raw.endswith("分钟前") or raw.endswith("小时前"):
        return today.isoformat()
    if raw == "昨天" or raw.startswith("昨天"):
        return (today - timedelta(days=1)).isoformat()
    if raw == "今天" or raw.startswith("今天"):
        return today.isoformat()

    try:
        dt = parsedate_to_datetime(raw)
        return dt.strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        pass
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return ""


def strip_html(fragment: str) -> str:
    """去除 HTML 标签并还原实体，压缩多余空白。"""
    if not fragment:
        return ""
    txt = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", fragment)
    txt = re.sub(r"(?i)<br\s*/?>", "\n", txt)
    txt = re.sub(r"(?i)</(p|div|li|h\d|section)>", "\n", txt)
    txt = re.sub(r"<[^>]+>", "", txt)
    txt = html_lib.unescape(txt)
    txt = re.sub(r"[ \t\r\f\v]+", " ", txt)
    txt = re.sub(r"\n\s*\n+", "\n", txt)
    return txt.strip()


class PageHTMLParser(HTMLParser):
    """提取 meta、标题、正文段落、图片、视频/音频、文档附件链接。"""

    def __init__(self, base_url: str = "", content_id: str = ""):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.content_id = content_id
        self.meta: dict = {}
        self.title_tag: list = []
        self.author_tag: list = []
        self.paragraphs: list = []
        self.all_text: list = []
        self.images: list = []
        self.videos: list = []
        self.vid_posters: list = []
        self.audios: list = []
        self.links: list = []       # [(href, text)]
        self.attachments: list = []  # [(text, abs_url)]
        self._skip_depth = 0
        self._in_title = False
        self._content_depth = 0     # 在指定 id（如 js_content）容器内深度
        self._cur_link = None
        self._link_buf: list = []
        self._p_depth = 0
        self._p_buf: list = []
        self._act_tag = None
        self._act_buf: list = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        d = dict(attrs)
        if tag == "meta":
            key = (d.get("property") or d.get("name") or d.get("itemprop") or "").lower()
            content = d.get("content")
            if key and content and key not in self.meta:
                self.meta[key] = content.strip()
            return

        if self.content_id and tag not in _VOID_TAGS:
            if self._content_depth == 0 and d.get("id") == self.content_id:
                self._content_depth = 1
            elif self._content_depth > 0:
                self._content_depth += 1

        if tag in _SKIP_TEXT_TAGS:
            self._skip_depth += 1
            return
        self._note_tag_assets(tag, d)

        if tag == "title":
            self._in_title = True
        if self.content_id and d.get("id") == "activity-name":
            self._act_tag = tag
            self._act_buf = []
        if tag == "p":
            self._p_depth += 1
            if self._p_depth == 1:
                self._p_buf = []

    def handle_startendtag(self, tag, attrs):
        self._note_tag_assets(tag.lower(), dict(attrs))

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in _SKIP_TEXT_TAGS:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if tag == "title":
            self._in_title = False
        if self._act_tag and tag == self._act_tag:
            self.meta["wechat_title"] = "".join(self._act_buf).strip()
            self._act_tag = None
            self._act_buf = []
        if tag == "p" and self._p_depth > 0:
            self._p_depth -= 1
            if self._p_depth == 0:
                t = self._clean_text("".join(self._p_buf))
                if len(t) >= 6:
                    self.paragraphs.append(t)
        if self._cur_link is not None and tag == "a":
            t = self._clean_text("".join(self._link_buf))
            href = self._cur_link
            abs_u = urljoin(self.base_url, href) if self.base_url else href
            self.links.append((abs_u, t))
            if _DOC_LINK_RE.search(href or ""):
                self.attachments.append((t, abs_u))
            self._cur_link = None
            self._link_buf = []
        if self._content_depth > 0 and tag not in _VOID_TAGS:
            self._content_depth -= 1

    def handle_data(self, data):
        if self._act_tag:
            self._act_buf.append(data)
        if self._in_title:
            self.title_tag.append(data)
        if self._skip_depth > 0:
            return
        if self.content_id and self._content_depth == 0:
            return
        if self._cur_link is not None:
            self._link_buf.append(data)
        if self._p_depth > 0:
            self._p_buf.append(data)
        self.all_text.append(data)

    def _note_tag_assets(self, tag: str, d: dict):
        if tag == "img":
            u = (d.get("data-src") or d.get("data-original") or d.get("data-lazy-src")
                 or d.get("src") or "")
            if u:
                abs_u = urljoin(self.base_url, u) if self.base_url else u
                if is_probable_content_image(abs_u):
                    self.images.append(abs_u)
        elif tag == "video":
            if d.get("poster"):
                p = urljoin(self.base_url, d["poster"]) if self.base_url else d["poster"]
                self.vid_posters.append(p)
            if d.get("src"):
                self.videos.append(urljoin(self.base_url, d["src"]) if self.base_url else d["src"])
        elif tag == "source":
            src = d.get("src")
            if src:
                abs_u = urljoin(self.base_url, src) if self.base_url else src
                if re.search(r"\.(mp4|m3u8|mov)(\?|$)", src, re.I):
                    self.videos.append(abs_u)
                elif re.search(r"\.(mp3|m4a|wav)(\?|$)", src, re.I):
                    self.audios.append(abs_u)
        elif tag == "audio" and d.get("src"):
            self.audios.append(urljoin(self.base_url, d["src"]) if self.base_url else d["src"])
        elif tag == "a" and d.get("href") and self._cur_link is None:
            self._cur_link = d["href"]
            self._link_buf = []

    @staticmethod
    def _clean_text(s: str) -> str:
        s = re.sub(r"[ \t\r\f\v]+", " ", s or "")
        s = re.sub(r"\s*\n\s*", "\n", s)
        return s.strip()


def is_probable_content_image(url: str) -> bool:
    if not url or url.startswith("data:"):
        return False
    u = url.lower()
    return not any(tok in u for tok in _BAD_IMG_TOKENS)


def _dedup(seq) -> list:
    out, seen = [], set()
    for x in seq:
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def extract_page_detail(html: str, base_url: str = "", content_id: str = "") -> dict:
    """从 HTML 提取标题、日期、摘要、正文、图片、音视频和附件链接。"""
    p = PageHTMLParser(base_url=base_url, content_id=content_id)
    try:
        p.feed(html or "")
        p.close()
    except Exception:  # noqa: BLE001 - 畸形 HTML 尽量返回已解析部分
        pass

    meta = p.meta
    title = (meta.get("og:title") or meta.get("wechat_title") or "").strip()
    if not title:
        title = "".join(p.title_tag).strip()
    if not title:
        title = "".join(p.all_text).strip()[:40]

    date_raw = (meta.get("article:published_time") or meta.get("og:article:published_time")
                or meta.get("publishdate") or meta.get("publish_date") or meta.get("pubdate")
                or meta.get("date") or meta.get("weibo:article:create_at") or "")
    pub_date = parse_any_date(date_raw)

    text = "\n".join(p.paragraphs).strip() if p.paragraphs else "\n".join(
        t.strip() for t in p.all_text if t and t.strip())
    text = text[:50000]
    summary = (meta.get("og:description") or meta.get("description") or "").strip()
    if not summary:
        summary = (p.paragraphs[0][:300] if p.paragraphs else text[:300])

    images = _dedup([meta.get("og:image", ""), meta.get("twitter:image", "")]
                    + p.images + p.vid_posters)
    videos = _dedup(p.videos)
    audios = _dedup(p.audios)
    attachments = []
    seen_a = set()
    for t, u in p.attachments:
        if u and u not in seen_a:
            seen_a.add(u)
            attachments.append((t, u))
    author = (meta.get("author") or meta.get("og:article:author") or "").strip()

    return {
        "title": title[:200],
        "date": pub_date,
        "summary": summary[:500],
        "text": text,
        "images": images,
        "videos": videos,
        "audios": audios,
        "attachments": attachments,
        "author": author,
        "meta": meta,
    }
