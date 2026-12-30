"""RSS/Atom 收集器：兼容 RSS2、Atom、命名空间媒体字段与 enclosure 附件。"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from urllib.parse import urljoin

from finmark.http import FetchError
from finmark.collectors_base import BaseCollector, CollectResult, SourceError, http_get, headers_for
from finmark.extract import parse_any_date, strip_html


def _child_elems(elem, *names):
    out = []
    for child in elem.iter():
        if child.tag.split("}")[-1] in names:
            out.append(child)
    return out


def _text(elem, *names) -> str:
    for n in names:
        for child in elem.iter():
            tag = child.tag.split("}")[-1]
            if tag == n and child.text:
                return child.text.strip()
    return ""


def _abs_link(raw: str, feed_url: str) -> str:
    link = (raw or "").strip()
    if link.startswith("//"):
        link = "https:" + link
    return urljoin(feed_url, link)


class RssCollector(BaseCollector):
    name = "rss"

    def __init__(self, http, max_items: int = 50):
        self.http = http
        self.max_items = max_items

    def parse_feed(self, xml_text: str, feed_url: str = "") -> list:
        """返回 [(title, link, date, summary)]，兼容 RSS2 与 Atom。"""
        items, _extra = self.parse_feed_full(xml_text, feed_url)
        return items

    def parse_feed_full(self, xml_text: str, feed_url: str = "") -> tuple:
        """返回 ([(title, link, date, summary)], [extra_dict])，含封面与 enclosure。"""
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError as e:
            raise ValueError(f"XML 解析失败: {e}") from e
        items, extras = [], []
        for elem in root.iter():
            tag = elem.tag.split("}")[-1]
            if tag == "item":
                title = _text(elem, "title")
                link = _text(elem, "link")
                # 部分 RSS 用 guid 或 enclosure 链接
                if not link:
                    guid = _text(elem, "guid")
                    if guid.startswith("http"):
                        link = guid
                link = _abs_link(link, feed_url) if link else ""
                date = parse_any_date(_text(elem, "pubDate", "date", "published", "updated"))
                summary = strip_html(_text(elem, "description", "summary", "content"))[:500]
                extra = {}
                imgs, atts = [], []
                for child in elem.iter():
                    ctag = child.tag.split("}")[-1]
                    if ctag == "enclosure" and child.get("url"):
                        u = _abs_link(child.get("url"), feed_url)
                        typ = (child.get("type") or "").lower()
                        if typ.startswith("image/"):
                            imgs.append(u)
                        else:
                            atts.append(u)
                    elif ctag in ("thumbnail", "content") and child.get("url"):
                        u = _abs_link(child.get("url"), feed_url)
                        imgs.append(u)
                if imgs:
                    extra["cover"] = imgs[0]
                    extra["images"] = imgs
                if atts:
                    extra["attachments"] = atts
                if title and link:
                    items.append((title, link, date, summary))
                    extras.append(extra)
            elif tag == "entry":
                title = _text(elem, "title")
                links = []
                for child in elem:
                    if child.tag.split("}")[-1] == "link":
                        links.append(child)
                # 优先 rel=alternate 或未标 rel 的链接，避开 rel=self/edit
                link = ""
                for prefer_alt in (True, False):
                    for lk in links:
                        rel = lk.get("rel") or ""
                        href = lk.get("href") or ""
                        if not href:
                            continue
                        if lk.get("type", "").startswith("image"):
                            continue
                        if prefer_alt and rel in ("", "alternate"):
                            link = href
                            break
                        if not prefer_alt and rel not in ("self", "edit") and href:
                            link = href
                            break
                    if link:
                        break
                if not link and links and links[0].get("href"):
                    link = links[0].get("href")
                link = _abs_link(link, feed_url) if link else ""
                date = parse_any_date(_text(elem, "published", "updated", "date"))
                summary = strip_html(_text(elem, "summary", "content", "description"))[:500]
                extra = {}
                atts = []
                for lk in links:
                    if lk.get("rel") == "enclosure" and lk.get("href"):
                        u = _abs_link(lk.get("href"), feed_url)
                        if (lk.get("type") or "").startswith("image"):
                            extra.setdefault("images", []).append(u)
                            extra.setdefault("cover", u)
                        else:
                            atts.append(u)
                if atts:
                    extra["attachments"] = atts
                if title and link:
                    items.append((title, link, date, summary))
                    extras.append(extra)
        return items, extras

    def fetch(self, institution, channel_source) -> CollectResult:
        result = CollectResult()
        opts = getattr(channel_source, "options", None) or {}
        max_items = int(opts.get("max_items", self.max_items) or self.max_items)
        keywords = channel_source.include_keywords or []
        exclude = list(getattr(channel_source, "exclude_keywords", None) or [])
        for feed_url in channel_source.start_urls:
            try:
                resp = http_get(self.http, feed_url, headers=headers_for(channel_source) or None)
                items, extras = self.parse_feed_full(resp.text, feed_url=feed_url)
            except FetchError as e:
                result.errors.append(SourceError(institution.name, channel_source.channel,
                                                 e.kind, str(e)[:200], url=feed_url))
                continue
            except ValueError as e:
                result.errors.append(SourceError(institution.name, channel_source.channel,
                                                 "parse", str(e)[:200], url=feed_url))
                continue
            n = 0
            for (title, link, date, summary), extra in zip(items, extras):
                if n >= max_items:
                    break
                if keywords and not any(k in (title + summary) for k in keywords):
                    continue
                if exclude and any(k in (title + summary) for k in exclude):
                    continue
                m = self.make_material(institution, channel_source, title=title, url=link,
                                       publish_date=date, summary=summary[:200])
                if extra:
                    m.extra.update(extra)
                result.materials.append(m)
                n += 1
        return result
