# -*- coding: utf-8 -*-
"""抓取源基类。

分三种形态（都从 config/sites.json 读声明式配置，新增站点通常只改配置）：
- HtmlSource     栏目页 → 文章链接 → 正文（人民网家族、新华网、ccdi、dswxyjy、gmw、81）
- ApiSearchSource 有真实检索接口（gov.cn 政策库、求是网、12371）
- JsFeedSource   页面是 SPA/JS 壳，但暴露了 JS 数据文件（党建网）

所有源都遵守两条硬规则：
1. 没有 url 的素材不许入库（否则课件里的引用无法核验）；
2. 抓不到正文就如实标记 metadata_only，绝不"润色"成正文样子。
"""
import json
import re
import sys

from core import dom, net
from core.models import make_item, plausible_origin
from core.util import load_config, norm_ws, parse_date, truncate


class CollectResult:
    """一次采集的账面：成功/失败/跳过各多少，失败原因是什么。"""

    def __init__(self, source_id=""):
        self.source_id = source_id
        self.items = []
        self.failures = []
        self.skipped = []

    def add(self, item):
        self.items.append(item)

    def fail(self, url, reason):
        self.failures.append({"url": url, "reason": truncate(str(reason), 100)})

    def skip(self, url, reason):
        self.skipped.append({"url": url, "reason": truncate(str(reason), 100)})

    def summary(self):
        return {"source": self.source_id, "ok": len(self.items),
                "failed": len(self.failures), "skipped": len(self.skipped),
                "failures": self.failures[:8], "skipped_note": self.skipped[:5]}

    def __repr__(self):
        return f"<Collect {self.source_id} ok={len(self.items)} fail={len(self.failures)}>"


class BaseSource:
    kind = "html"

    def __init__(self, fetcher=None, site_id="", config=None):
        self.cfg = config or load_config()
        self.site = (self.cfg.get("sites") or {}).get(site_id, {})
        if not self.site and site_id not in ("manual", "local"):
            raise ValueError(f"站点 {site_id} 不在 config/sites.json 里")
        self.site_id = site_id
        self.name = self.site.get("name") or site_id
        self.host = self.site.get("host") or ""
        self.fetcher = fetcher or net.Fetcher(self.cfg)

    # ---------- 子类实现 ----------
    def list_channel(self, channel_id="", limit=12):
        raise NotImplementedError

    def search(self, query, limit=10, page=1):
        return []

    def fetch_article(self, url, column="", known_title=""):
        raise NotImplementedError

    # ---------- 共用工具 ----------
    @property
    def home(self):
        scheme = self.site.get("force_scheme") or "https"
        return f"{scheme}://{self.host}/"

    def _get(self, url, referer=None, timeout=None):
        resp = self.fetcher.get(url, referer=referer or self.home,
                               site=self.site, timeout=timeout)
        resp.encoding = net.sniff_encoding(resp, self.site) or resp.encoding
        return resp

    def _tree(self, url, referer=None):
        resp = self._get(url, referer=referer)
        return dom.parse(resp.text(), resp.url or url), resp

    def channels(self):
        return self.site.get("channels") or []

    def channel_url(self, channel_id=""):
        chans = self.channels()
        if not chans:
            return ""
        if not channel_id:
            return chans[0]["url"]
        for c in chans:
            if c.get("id") == channel_id:
                return c["url"]
        raise ValueError(f"栏目 {channel_id!r} 不存在；{self.name} 可选："
                         + ", ".join(c.get("id", "?") for c in chans))


class HtmlSource(BaseSource):
    """栏目页 → 文章列表 → 正文。"""

    kind = "html"

    def list_channel(self, channel_id="", limit=12):
        url = self.channel_url(channel_id)
        if not url:
            return []
        column = channel_id or (self.channels()[0].get("id") if self.channels() else "")
        tree, resp = self._tree(url)
        pattern = self.site.get("link_pattern") or r"\.html?$|\.shtml$"
        links = dom.links_matching(tree, pattern)
        # 栏目页里混着导航项（实测 cpc 首页第一条"文章链接"是"报刊导航"），
        # 光靠 URL 形态过滤不够，标题也要过一遍。
        links = [l for l in links
                 if _looks_like_article(l["url"], self.host) and not _NAV_TITLE.match(l["title"])]
        return [{"url": l["url"], "title": l["title"], "column": column,
                 "source_id": self.site_id, "source_name": self.name} for l in links[:limit]]

    def list_all_channels(self, limit_per_channel=8, channel_ids=None):
        out, seen = [], set()
        for chan in self.channels():
            if channel_ids and chan.get("id") not in channel_ids:
                continue
            try:
                for row in self.list_channel(chan.get("id", ""), limit_per_channel):
                    if row["url"] in seen:
                        continue
                    seen.add(row["url"])
                    out.append(row)
            except Exception as e:
                out.append({"url": "", "title": "", "column": chan.get("id", ""),
                            "source_id": self.site_id, "source_name": self.name,
                            "error": f"{chan.get('id')}: {type(e).__name__} {truncate(str(e), 60)}"})
        return out

    def fetch_article(self, url, column="", known_title=""):
        tree, resp = self._tree(url, referer=self.home)
        body, matched = _extract_body(tree, self.site.get("body_selectors") or ["body"])
        paras = body.paragraphs() if body is not None else []
        text = "\n".join(paras)
        images = dom.iter_images(body) if body is not None else dom.iter_images(tree)
        kind = self.site.get("kind_default", "news")
        note = ""
        if _VIDEO_URL.search(url):
            # 12371 的视频页与文章页同目录，只靠 VIDE 前缀区分；这类页正文很短是正常的
            kind = "video"
            note = "视频页，链接可直接放进课件"
        elif len(text) < 120:
            if images and len(images) >= 2:
                kind, note = "photo", f"图集页，正文仅 {len(text)} 字、配图 {len(images)} 张"
            elif body is None:
                note = "未命中正文选择器，仅保留元数据"
            else:
                kind, note = "thin", f"正文过短（{len(text)} 字），只能当线索用"
        title = dom.extract_title(tree, selectors=self.site.get("title_selectors"))
        # 页面标题只要可用就以它为准。检索接口的标题是"命中片段"，会被重排
        # （求是实测把关键词挪到末尾："…的内涵特征和发展重点 新质生产力"），
        # 只有页面确实抠不出标题时才退回去用它——gov.cn 文件页没有 h1 就是这种情况。
        search_title = dom.clean_title(known_title)
        if search_title and not title:
            title = search_title
        extra = {}
        if matched:
            extra["body_selector"] = matched
        if note:
            extra["note"] = note
        if search_title and search_title != title:
            extra["search_title"] = search_title
        item = make_item(
            url=url,
            title=title,
            content=text,
            source_id=self.site_id,
            source_name=self.name,
            column=column or self.site.get("name", ""),
            published=dom.extract_date(tree, getattr(tree, "raw", ""), url=url),
            origin=_meta_origin(tree),
            summary=_first_para(paras),
            images=images,
            kind=kind,
            raw_html_len=resp.bytes_len,
            extra=extra,
        )
        return item


class ApiSearchSource(BaseSource):
    """带检索接口的站点；正文仍回抓页面。"""

    kind = "search_api"

    def list_channel(self, channel_id="", limit=12):
        """栏目抓取沿用 HTML 源的实现：这些站点同样配了 channels（政策文件库、求是首页、12371 各专栏）。"""
        if not self.channels():
            return []
        return HtmlSource(self.fetcher, self.site_id, self.cfg).list_channel(channel_id, limit)

    @property
    def _spec(self):
        spec = self.site.get("search") or {}
        if not spec:
            raise ValueError(f"{self.name} 没配 search 段")
        return spec

    def search(self, query, limit=10, page=1, extra_values=None):
        spec = self._spec
        values = {"query": query, "page": page, "limit": limit,
                  "start": "2020-01-01", "end": _future_date(), "today": parse_date("") or ""}
        values.update(extra_values or {})
        referer = spec.get("referer") or self.home
        if (spec.get("method") or "GET").upper() == "POST":
            payload = net.build_json(spec.get("json") or {}, values)
            resp = self.fetcher.post_json(spec["endpoint"], payload, referer=referer, site=self.site)
        else:
            params = net.build_params(spec.get("params") or {}, values)
            url = f"{spec['endpoint']}?{net.to_query(params)}"
            resp = self.fetcher.get(url, referer=referer, site=self.site)
        return self._parse_search(resp, spec, limit)

    def _parse_search(self, resp, spec, limit):
        if spec.get("kind_html"):
            return self._parse_search_html(resp, limit)
        data = resp.json()
        rows = []
        for path in _list_paths(spec):
            got = _walk(data, path)
            if isinstance(got, list) and got:
                rows = got
                break
        fields = spec.get("fields") or {}
        out = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            url = dom.abs_url(self.home, row.get(fields.get("url", "url"), "") or "")
            if not url:
                continue
            out.append({
                "url": url,
                "title": dom.clean_title(row.get(fields.get("title", "title"), "") or ""),
                "date": parse_date(row.get(fields.get("date", "pubtimeStr"), "")) or "",
                "origin": row.get(fields.get("origin", "puborg"), "") or "",
                "summary": norm_ws(row.get(fields.get("summary", "summary"), "") or "")[:300],
                "doc_no": row.get(fields.get("doc_no", "pcode"), "") or "",
                "category": row.get(fields.get("category", "childtype"), "") or "",
                "doc_type": row.get(fields.get("doc_type", "wjlx"), "") or "",
                "source_id": self.site_id, "source_name": self.name,
            })
            if len(out) >= limit:
                break
        return out

    def _parse_search_html(self, resp, limit):
        tree = dom.parse(resp.text(), resp.url)
        pat = self.site.get("link_pattern") or r"ARTI\d+\.shtml"
        rows = dom.links_matching(tree, pat)[:limit]
        return [{"url": r["url"], "title": r["title"], "date": parse_date(r["url"]) or "",
                 "origin": "", "summary": "", "doc_no": "", "category": "",
                 "source_id": self.site_id, "source_name": self.name} for r in rows]

    def fetch_article(self, url, column="", known_title=""):
        """API 命中之后回抓正文，复用 HtmlSource 的解析逻辑。"""
        html_src = HtmlSource(self.fetcher, self.site_id, self.cfg)
        item = html_src.fetch_article(url, column=column or self.name, known_title=known_title)
        return item


class JsFeedSource(BaseSource):
    """站点正文抓不稳，但有 JS 数据文件（党建网）。拿到的是标题/摘要/来源/日期/封面。"""

    kind = "js_feed"

    def feed_dates(self):
        guide = self.site.get("feed", {}).get("guide")
        if not guide:
            return []
        tree_text = self._get(guide, referer=self.home).text()
        m = re.search(r"PAGE_INDEX_MAP\w*\s*=\s*(\{.*?\})\s*;?", tree_text, re.S)
        if not m:
            return []
        try:
            mapping = json.loads(m.group(1))
        except json.JSONDecodeError:
            return []
        return [(k, v) for k, v in mapping.items()
                if isinstance(v, str) and v.endswith(".js") and not k.startswith("page_")]

    def list_channel(self, channel_id="", limit=12):
        feed = self.site.get("feed", {})
        dates = self.feed_dates()
        if not dates:
            return []
        rows, seen = [], set()
        for _, fname in dates:
            if len(rows) >= limit:
                break
            url = feed["sub_template"].replace("{filename}", fname)
            try:
                text = self._get(url, referer=self.home).text()
            except Exception as e:
                continue
            for rec in _parse_js_array(text, feed.get("article_var", "MI4_PAGE_ARTICLE")):
                fields = feed.get("fields") or {}
                u = rec.get(fields.get("url", "url")) or ""
                if not u or u in seen:
                    continue
                seen.add(u)
                rows.append({
                    "url": u,
                    "title": norm_ws(dom.clean_title(rec.get(fields.get("title", "title"), ""))),
                    "date": parse_date(rec.get(fields.get("date", "pub_date"), "")) or "",
                    "origin": rec.get(fields.get("origin", "miOrigin"), "") or "",
                    "column": rec.get(fields.get("column", "subNm"), "") or "",
                    "summary": norm_ws(rec.get(fields.get("summary", "miSummary"), ""))[:400],
                    "tags": [t for t in (rec.get(fields.get("tags", "miTags"), "") or "").split(",") if t],
                    "cover": rec.get(fields.get("cover", "miCover169"), "") or "",
                    "source_id": self.site_id, "source_name": self.name,
                })
                if len(rows) >= limit:
                    break
        return rows

    def search(self, query, limit=10, page=1):
        rows = self.list_channel(limit=120)
        hits = [r for r in rows if query and query in (r["title"] + r["summary"])]
        return hits[:limit]

    def fetch_article(self, url, column="", known_title=""):
        """详情页在 200/404 之间抖动：抓到就算赚，抓不到退化成元数据条目。"""
        rows = {r["url"]: r for r in self.list_channel(limit=200)}
        meta = rows.get(url, {})
        title_hint = dom.clean_title(known_title or meta.get("title", ""))
        try:
            html_src = HtmlSource(self.fetcher, self.site_id, self.cfg)
            item = html_src.fetch_article(url, column=column or meta.get("column", ""),
                                          known_title=title_hint)
            if meta:
                item["summary"] = item["summary"] or meta.get("summary", "")
                item["published"] = item["published"] or meta.get("date", "")
                item["origin"] = item["origin"] or meta.get("origin", "")
                if meta.get("cover"):
                    cover_url = dom.abs_url(self.home, meta["cover"])
                    if not any(im.get("url") == cover_url for im in item["images"]):
                        item["images"].insert(0, {"url": cover_url, "alt": "封面"})
            return item
        except Exception:
            return make_item(
                url=url, title=title_hint or truncate(url, 30), content="",
                source_id=self.site_id, source_name=self.name,
                column=meta.get("column", ""), published=meta.get("date", ""),
                origin=meta.get("origin", ""), summary=meta.get("summary", ""),
                images=[{"url": dom.abs_url(self.home, meta["cover"]), "alt": "封面"}] if meta.get("cover") else [],
                kind="thin", extra={"note": "详情页不可达，仅元数据（党建网详情页在 200/404 抖动）"},
            )


# ------------------------------------------------------------------ helpers
def _list_paths(spec):
    if spec.get("list_paths"):
        return spec["list_paths"]
    if spec.get("list_path"):
        return [spec["list_path"]]
    return ["data.list", "list", "result"]


def _walk(obj, path):
    cur = obj
    for key in str(path).split("."):
        if isinstance(cur, dict):
            cur = cur.get(key)
        elif isinstance(cur, list) and key.isdigit():
            cur = cur[int(key)] if int(key) < len(cur) else None
        else:
            return None
        if cur is None:
            return None
    return cur


def _parse_js_array(text, var_name):
    m = re.search(rf"{re.escape(var_name)}\s*=\s*(\[.*?\])\s*;?\s*(?://.*\n)?$", text, re.S | re.M)
    if not m:
        m = re.search(r"(\[.*\])", text, re.S)
    if not m:
        return []
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return []


def _extract_body(tree, selectors):
    """按选择器取正文，**挑文本最长的那个**而不是第一个命中的。

    人民网家族同域名下就有多套模板（实测 cpc.people 的老模板用 .rm_txt_con，
    新模板用 #rm_txt_zw，图集页两者都只有几十字），先命中不等于命中对。
    全都没像样内容时，退化成"最大的文本块"兜底。
    """
    best, best_sel = None, ""
    for sel in selectors or []:
        for node in dom.select(tree, sel, limit=3):
            ln = len(node.text())
            if ln > (len(best.text()) if best is not None else -1):
                best, best_sel = node, sel
    if best is not None and len(best.text()) >= 120:
        return best, best_sel
    # 兜底：找文本最多的块级容器，且要求它像正文（有多个段落）
    cand = None
    for node in tree.iter_all():
        if node.tag not in ("div", "article", "section", "td"):
            continue
        paras = node.paragraphs()
        if len(paras) < 3:
            continue
        ln = len(node.text())
        if cand is None or ln > cand[1]:
            cls = ".".join(sorted(node.classes)) or ("#" + node.id if node.id else node.tag)
            cand = (node, ln, cls)
    if cand and cand[1] > (len(best.text()) if best is not None else 0):
        return cand[0], f"auto:{cand[2]}"
    return best, best_sel


def _first_para(paras, n=200):
    for p in paras or []:
        if len(p) >= 20:
            return truncate(p, n)
    return truncate((paras or [""])[0], n)


def _meta_origin(tree):
    for meta in tree.find_all_by(lambda n: n.tag == "meta"):
        name = (meta.get("name") or meta.get("property") or "").lower()
        if name in ("source", "mediaid", "weibo: article:media_name", "og:site_name"):
            val = norm_ws(meta.get("content", ""))
            if val and len(val) <= 40 and plausible_origin(val):
                return val
    m = re.search(r"(来源|来源：|稿件来源)[:：]?\s*([^\s，。;；<]{2,20})", tree.text()[:2500])
    got = m.group(2) if m else ""
    return got if plausible_origin(got) else ""


_ARTICLE_HINT = re.compile(r"(/\d{4}[/\-]\d{2,4}/|content_\d+|detail_\d+|ARTI\d+|VIDE\d+|/c\.html|_\d{6,}\.html|/t\d{8}_)")

# 12371 的视频页与文章页同在 /YYYY-MM-DD/ 目录下，只靠 VIDE 前缀区分
_VIDEO_URL = re.compile(r"/VIDE\d+\.shtml", re.I)

# 栏目页里的导航/功能项。实测 cpc.people.com.cn 首页第一条"文章链接"其实是"报刊导航"，
# ccdi 要闻页第一条其实是"标签说明"，不滤掉就会浪费一次抓取并产出一条 0 字素材。
_NAV_TITLE = re.compile(
    r"^(报刊导航|导航|网站导航|设为首页|收藏本站|关于我们|联系我们|友情链接|网站地图|"
    r"标签说明|网站说明|版权声明|免责声明|隐私政策|意见反馈|举报|投稿|邮箱|帮助|"
    r"下载|更多|滚动|直播|专题|客户端|手机版|English|微博|微信|RSS|订阅|返回顶部|"
    r"登录|注册|旧版|搜索)$", re.I)

# 站点自身的功能页目录。这类路径长得完全像文章（ccdi 的 /bqsm/202004/t20200426_17825.html），
# 光看 URL 形态分不出来，只能按目录名黑名单挡。
_INFRA_PATH = re.compile(
    r"/(bqsm\d*|wzsm|gywm|about|login|logout|pass|passport|register|search|help|"
    r"images?|css|js|static|assets|download|feedback|mail)\b", re.I)


def _looks_like_article(url, host=""):
    """栏目页里混着大量子栏目链接，靠 URL 形态把文章挑出来。"""
    if not url or url.startswith(("javascript:", "mailto:", "#")):
        return False
    path = url.split("?", 1)[0]
    if path.endswith(("/index.html", "/index.htm", "/index.shtml", "/")):
        return False
    if re.search(r"\.(js|css|png|jpg|jpeg|gif|ico|pdf|zip|mp4|woff2?)$", path, re.I):
        return False
    if _INFRA_PATH.search(path):
        return False
    if host and not _same_host(path, host):
        return False
    return bool(_ARTICLE_HINT.search(path)) or bool(re.search(r"\d{6,}", path.split("/")[-1]))


def _same_host(url, host):
    """同注册域才算。ccdi 要闻页里混着 mail.ncs.gov.cn 这类外链，
    而 12371 的栏目页在 news.12371.cn、链接却指向 www.12371.cn，所以比的是注册域不是全名。"""
    m = re.match(r"https?://([^/]+)", url, re.I)
    if not m:
        return True
    return _reg_domain(m.group(1)) == _reg_domain(host)


def _reg_domain(h):
    parts = str(h or "").lower().split(":")[0].strip(".").split(".")
    if parts[:1] == ["www"]:
        parts = parts[1:]
    if len(parts) >= 3 and parts[-2] in ("com", "net", "org", "gov", "edu", "ac"):
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _future_date():
    from core.util import today_cn
    y = int(today_cn()[:4]) + 1
    return f"{y}-12-31"
