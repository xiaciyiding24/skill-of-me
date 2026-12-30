# -*- coding: utf-8 -*-
"""科普视频采集：从 knowledge/videos.json 登记的栏目页实时抓视频链接，供 PPT 嵌入。

为什么链接必须实时抓、不能写死在知识文件里：
视频页会下架、会换 URL。写死的链接放进课件，三个月后点开就是 404，
而课件是要拿去讲、要存档的。所以这里只做两件事——
1. 从栏目页抓当前的 {标题, 视频页 URL}；
2. 抓完立刻回访一次确认还在（reachable），不在的如实标出来。

绝对不做的事：凭标题猜视频 URL、编视频 ID、编时长和集数。
"""
import re

from core import dom, knowledge, net
from core.util import load_config, norm_ws, now_cn, parse_date, truncate

VIDEO_PATTERN = r"/\d{4}[/-]\d{2}[/-]\d{2}/VIDE\d+\.shtml"

# 展播页里同一个视频常有两个 <a>：一个包缩略图（无文字）、一个是"视频下载"按钮。
# 只取第一个命中就会把按钮文案当标题，所以按 URL 合并时要挑"最像标题"的那个。
_JUNK_TITLE = re.compile(
    r"^(视频下载|下载|播放|在线观看|立即观看|观看|更多|详情|查看|点击进入|视频|精彩视频|"
    r"全屏|分享|收藏|投屏|高清|标清|\d+|VIDE\d+)$")


def _title_score(t):
    t = norm_ws(t)
    if not t:
        return -1
    if _JUNK_TITLE.match(t):
        return 0
    return len(t)


class VideoCollector:
    def __init__(self, fetcher=None, config=None):
        self.cfg = config or load_config()
        self.fetcher = fetcher or net.Fetcher(self.cfg)
        self.columns = knowledge.video_columns()

    def column_index(self):
        """栏目清单（含实测视频数），用于让使用者先选栏目再抓。"""
        return [{"id": c.get("id"), "name": c.get("name"), "url": c.get("url"),
                 "site_id": c.get("site_id"), "kind": c.get("kind"),
                 "topic": c.get("topic") or [],
                 "verified_video_count": c.get("verified_video_count")}
                for c in self.columns]

    def collect_column(self, column_id, limit=12, verify=False):
        col = next((c for c in self.columns if c.get("id") == column_id), None)
        if col is None:
            raise ValueError(f"未登记的视频栏目 {column_id!r}；可选："
                             + ", ".join(c.get("id", "?") for c in self.columns))
        return self._scrape(col, limit, verify)

    def collect(self, topic=None, limit=12, column_ids=None, verify=False):
        """按主题跨栏目收集视频。topic 为空就按 priority 取前几个栏目。"""
        cols = self.columns
        if column_ids:
            cols = [c for c in cols if c.get("id") in column_ids]
        elif topic:
            hit = [c for c in cols
                   if topic in (c.get("name") or "") or any(topic in t for t in (c.get("topic") or []))]
            cols = hit or cols
        rows, errors = [], []
        for col in cols:
            if len(rows) >= limit:
                break
            try:
                rows.extend(self._scrape(col, max(2, limit - len(rows)), verify))
            except Exception as e:
                errors.append({"column": col.get("id"), "url": col.get("url"),
                               "error": f"{type(e).__name__}: {truncate(str(e), 90)}"})
        rows = _dedupe(rows)[:limit]
        return {"topic": topic or "", "videos": rows, "count": len(rows),
                "columns_tried": [c.get("id") for c in cols], "errors": errors,
                "verified": bool(verify), "at": now_cn(),
                "rule": "链接来自栏目页实时抓取；未 verify 时不保证当前仍可访问"}

    def _scrape(self, col, limit, verify=False):
        url = col.get("url")
        site = (self.cfg.get("sites") or {}).get(col.get("site_id"), {}) or {}
        resp = self.fetcher.get(url, referer=_home(url), site=site)
        tree = dom.parse(resp.text(), resp.url or url)
        out = []
        for a in tree.find_all_by(lambda n: n.tag == "a"):
            href = dom.abs_url(url, a.get("href"))
            if not href or not re.search(VIDEO_PATTERN, href):
                continue
            title = _anchor_title(a) or _title_from_url(href)
            out.append({
                "url": href,
                "title": title,
                "column_id": col.get("id"),
                "column": col.get("name"),
                "site": site.get("name") or col.get("site_id"),
                "kind": col.get("kind") or "video",
                "topic": col.get("topic") or [],
                "published": parse_date(href) or "",
                "cover": _cover_of(a),
                "reachable": None,
            })
        out = _dedupe(out)[:limit]
        if verify:
            self.mark_reachable(out)
        else:
            self.resolve_titles(out)
        return out

    def resolve_titles(self, videos, timeout=12):
        """只给"没抓到标题"的条目回抓详情页补标题。

        栏目页的视频缩略图 <a> 常常只包一张图、没有文字，不补的话清单里全是
        VIDE1737004081039151 这种编号——放进课件等于没放。已经拿到标题的不重复请求。
        """
        for v in videos:
            if _title_score(v.get("title")) > 0:
                continue
            try:
                resp = self.fetcher.get(v["url"], referer=_home(v["url"]), timeout=timeout, retries=0)
                t = dom.clean_title(dom.extract_title(dom.parse(resp.text(), v["url"])))
                if _title_score(t) > 0:
                    v["title"] = t
                    v["title_from"] = "详情页"
                v.setdefault("reachable", resp.status < 400)
                v["http_status"] = resp.status
            except Exception as e:
                v["error"] = f"{type(e).__name__}: {truncate(str(e), 70)}"
        return videos

    def mark_reachable(self, videos, timeout=12):
        """回访每个链接确认还活着。失败不抛，只标记——课件里要如实写。
        顺便补标题：栏目页抓到的可能只有 VIDE 编号或"视频下载"这类按钮文案。"""
        for v in videos:
            try:
                resp = self.fetcher.get(v["url"], referer=_home(v["url"]), timeout=timeout, retries=0)
                v["reachable"] = resp.status < 400
                v["http_status"] = resp.status
                if _title_score(v.get("title")) <= 0:
                    t = dom.extract_title(dom.parse(resp.text(), v["url"]))
                    if _title_score(t) > 0:
                        v["title"] = dom.clean_title(t)
                        v["title_from"] = "详情页"
            except Exception as e:
                v["reachable"] = False
                v["error"] = f"{type(e).__name__}: {truncate(str(e), 70)}"
        return videos


def _home(url):
    m = re.match(r"(https?://[^/]+/)", url or "")
    return m.group(1) if m else ""


def _anchor_title(a):
    """视频缩略图的 <a> 常常只包一张图、没有文字，标题要从四个地方依次找。
    展播页里还混着"视频下载"这类按钮文案，一律不算标题。"""
    txt = norm_ws(a.text(with_breaks=False))
    if len(txt) >= 4 and not _JUNK_TITLE.match(txt):
        return txt
    for attr in ("title", "alt", "data-title"):
        v = norm_ws(a.get(attr))
        if len(v) >= 4 and not _JUNK_TITLE.match(v):
            return v
    for img in a.find_all_by(lambda n: n.tag == "img"):
        v = norm_ws(img.get("alt") or img.get("title"))
        if len(v) >= 4 and not _JUNK_TITLE.match(v):
            return v
    parent = getattr(a, "parent", None)
    if parent is not None:
        for sib in parent.children:
            if sib is a or sib.tag in ("script", "style"):
                continue
            v = norm_ws(sib.text(with_breaks=False))
            if 4 <= len(v) <= 80 and not _JUNK_TITLE.match(v):
                return v
    return ""


def _cover_of(a):
    for img in a.find_all_by(lambda n: n.tag == "img"):
        src = img.get("src") or img.get("data-src") or img.get("data-original") or ""
        if src and not src.startswith("data:"):
            return dom.abs_url("", src)
    return ""


def _title_from_url(url):
    m = re.search(r"/(VIDE\d+)\.shtml", url)
    return m.group(1) if m else truncate(url.split("/")[-1], 30)


def _dedupe(rows):
    """按 URL 合并。同一视频在展播页常有多个入口（缩略图 + "视频下载"按钮），
    要挑标题最像标题的那个，而不是先到先得。"""
    by_url = {}
    order = []
    for r in rows:
        key = r.get("url")
        if not key:
            continue
        if key not in by_url:
            by_url[key] = r
            order.append(key)
            continue
        old = by_url[key]
        if _title_score(r.get("title")) > _title_score(old.get("title")):
            merged = dict(r)
            merged["cover"] = r.get("cover") or old.get("cover")
            by_url[key] = merged
        elif not old.get("cover") and r.get("cover"):
            old["cover"] = r["cover"]
    return [by_url[k] for k in order]


def playlist_md(videos, title="延伸学习·视频", note=""):
    """把视频清单渲染成 Markdown，可直接贴进 Word/PDF 材料。"""
    lines = [f"## {title}", ""]
    if not videos:
        lines.append("> 未获取到视频链接。可能原因：栏目页改版、站点临时拦截、主题词太窄。")
        lines.append("> 不要手工补链接——编造的视频地址比没有视频更糟。")
        return "\n".join(lines)
    for i, v in enumerate(videos, 1):
        flag = "" if v.get("reachable") is None else ("　✓可达" if v["reachable"] else "　✗链接已失效")
        title = v.get("title") or ""
        if _title_score(title) <= 0:
            title = "（未取到标题，请点开链接确认后再写进讲稿）"
        lines.append(f"{i}. **{title}**")
        lines.append(f"   - 栏目：{v.get('column', '')}（{v.get('site', '')}）"
                     + (f"　日期：{v['published']}" if v.get("published") else "") + flag)
        lines.append(f"   - 链接：{v['url']}")
        lines.append("")
    if note:
        lines += [f"> {note}", ""]
    lines.append(f"> 链接采集时间：{now_cn()}。视频页可能下架，讲课前请再点开确认一次。")
    return "\n".join(lines)


def playlist_for_ppt(videos, per_slide=3):
    """切成 PPT 用的分页结构，每页 per_slide 条。"""
    pages = []
    for i in range(0, len(videos), per_slide):
        chunk = videos[i:i + per_slide]
        pages.append({
            "title": "延伸学习·视频" if len(pages) == 0 else f"延伸学习·视频（{len(pages) + 1}）",
            "cards": [{"title": truncate(v["title"], 40) if _title_score(v.get("title")) > 0
                       else "（未取到标题）",
                       "url": v["url"],
                       "column": v.get("column", ""), "published": v.get("published", ""),
                       "reachable": v.get("reachable"), "cover": v.get("cover") or ""}
                      for v in chunk],
        })
    return pages
