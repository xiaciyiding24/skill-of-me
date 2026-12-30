"""平台专属收集器：微信公众号、微博、B站、抖音、雪球。

统一原则：
1. 只做公开接口与公开页面的只读采集，绝不绕过登录墙、滑块或验证码；
2. 命中登录墙/风控时返回明确的错误类型（blocked / auth_required / parse）与可操作的解决建议；
3. 已提取的正文、封面与图片放入 Material.extra，避免下载阶段重复请求详情页。
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from urllib.parse import unquote, urlencode, urlsplit, quote_plus

from finmark.http import FetchError, ERR_BLOCKED, ERR_AUTH, ERR_PARSE
from finmark.collectors_base import (
    BaseCollector, CollectResult, SourceError, extract_urls, headers_for, http_get,
)
from finmark.extract import extract_page_detail, parse_any_date, strip_html

ERR_PLATFORM = "platform_error"

# 平台收集器给用户的修复提示（在报错 message 后追加，避免盲目重试）
AUTH_HINTS = {
    "wechat": "建议：稍后重试（间隔数分钟）；或在渠道 headers 配置 Cookie；或直接保存文章 URL 用 --url 导入。",
    "weibo": "建议：在渠道 headers.Cookie 配置 '${WEIBO_COOKIE}'（env 环境变量注入，勿明文写死），或提供 m.weibo.cn 链接重试。",
    "bilibili": "建议：降低并发与频率；空间接口若 -412 可配置浏览器 Cookie（${BILIBILI_COOKIE}）后重试。",
    "douyin": "建议：抖音网页版登录墙/滑块不绕过。可在 headers.Cookie 配置 ${DOUYIN_COOKIE}，或改用 collector: browser（Playwright + 系统 Edge/Chrome），或用 import 导入截图与文案 CSV。",
    "xueqiu": "建议：雪球需要 xq_a_token Cookie；可配置 headers.Cookie 为 '${XUEQIU_COOKIE}'，稍后重试或换用公开组合页链接。",
}


# ==================================================================== 微信公众号
_WECHAT_CT_RE = re.compile(r'var\s+ct\s*=\s*["\']?(\d{10})["\']?')
_WECHAT_CREATE_RE = re.compile(r'var\s+createTime\s*=\s*["\']([^"\']+)["\']')
_WECHAT_COVER_RE = re.compile(r'var\s+msg_cdn_url\s*=\s*["\']([^"\']+)["\']')
_WECHAT_NICK_RE = re.compile(r'var\s+nickname\s*=\s*(?:htmlDecode\()?["\']([^"\']+)["\']')
_WECHAT_JSNAME_RE = re.compile(r'<strong[^>]*id=["\']js_name["\'][^>]*>(.*?)</strong>', re.S)


def is_wechat_block_page(html_text: str, url: str = "") -> bool:
    u = (url or "").lower()
    if "weixin110.qq.com" in u or "mp/verify" in u:
        return True
    head = (html_text or "")[:8000]
    if "id=\"js_content\"" in head or 'id="js_content"' in (html_text or ""):
        return False
    return any(tok in head for tok in ("当前环境异常", "环境异常", "访问过于频繁", "操作太频繁",
                                      "<title>验证</title>", "完成以下操作验证"))


def parse_wechat_html(html_text: str, url: str = "") -> dict | None:
    """解析公众号文章 HTML；命中验证页或无法识别正文时返回 None。"""
    if not html_text or is_wechat_block_page(html_text, url):
        return None
    d = extract_page_detail(html_text, base_url=url, content_id="js_content")
    m_nick = _WECHAT_JSNAME_RE.search(html_text)
    author = strip_html(m_nick.group(1)) if m_nick else ""
    if not author:
        m2 = _WECHAT_NICK_RE.search(html_text)
        if m2:
            author = unquote(m2.group(1))
    pub_date = ""
    m_ct = _WECHAT_CT_RE.search(html_text)
    if m_ct:
        pub_date = parse_any_date(m_ct.group(1))
    if not pub_date:
        m_cr = _WECHAT_CREATE_RE.search(html_text)
        if m_cr:
            pub_date = parse_any_date(m_cr.group(1))
    if not pub_date:
        pub_date = d["date"]
    m_cv = _WECHAT_COVER_RE.search(html_text)
    cover = m_cv.group(1).replace("&amp;", "&") if m_cv else ""
    if not cover and d["images"]:
        cover = d["images"][0]
    title = d["title"]
    text = d["text"]
    if not title and not text:
        return None
    return {
        "title": title, "author": author, "date": pub_date,
        "summary": d["summary"], "content_text": text,
        "cover": cover, "images": d["images"], "videos": d["videos"],
    }


class WechatCollector(BaseCollector):
    name = "wechat"

    def parse_article(self, html_text: str, url: str = "") -> dict | None:
        return parse_wechat_html(html_text, url)

    def fetch(self, institution, channel_source) -> CollectResult:
        result = CollectResult()
        opts = getattr(channel_source, "options", None) or {}
        raw_inputs = list(channel_source.start_urls or []) + list(opts.get("urls") or [])
        urls = []
        seen = set()
        for item in raw_inputs:
            candidates = extract_urls(item) or ([item.strip()] if str(item).startswith("http") else [])
            for u in candidates:
                if u not in seen:
                    seen.add(u)
                    urls.append(u)

        if opts.get("mode") == "sogou_search" or opts.get("query"):
            q = opts.get("query") or institution.name
            sogou_url = "https://weixin.sogou.com/weixin?type=2&query=" + quote_plus(q)
            try:
                resp = http_get(self.http, sogou_url, headers=headers_for(channel_source) or None)
                if "antispider" in (getattr(resp, "final_url", "") or "") or "验证码" in resp.text[:5000]:
                    result.errors.append(SourceError(institution.name, channel_source.channel,
                                                     ERR_BLOCKED, "搜狗微信搜索触发验证码，未绕过。" + AUTH_HINTS["wechat"]))
                else:
                    for m in re.finditer(r'href="(/link\?url=[^"]+|https?://mp\.weixin\.qq\.com/[^"]+)"', resp.text):
                        u = m.group(1).replace("&amp;", "&")
                        if u.startswith("/"):
                            u = "https://weixin.sogou.com" + u
                        if u not in seen:
                            seen.add(u)
                            urls.append(u)
                            if len(urls) >= int(opts.get("max_items", 10)):
                                break
            except FetchError as e:
                result.errors.append(SourceError(institution.name, channel_source.channel,
                                                 e.kind, str(e)[:200] + "。" + AUTH_HINTS["wechat"]))

        max_items = int(opts.get("max_items", 50) or 50)
        count = 0
        for u in urls:
            if count >= max_items:
                break
            if not u.startswith("http"):
                continue
            try:
                resp = self.http_get(u, channel_source)
            except FetchError as e:
                result.errors.append(SourceError(institution.name, channel_source.channel,
                                                 e.kind, str(e)[:180] + "。" + AUTH_HINTS["wechat"], url=u))
                continue
            final_u = getattr(resp, "final_url", "") or u
            parsed = self.parse_article(resp.text, url=final_u)
            if parsed is None:
                kind = ERR_BLOCKED if is_wechat_block_page(resp.text, final_u) else ERR_PARSE
                result.errors.append(SourceError(
                    institution.name, channel_source.channel, kind,
                    "公众号页面未解析出正文（可能为分享页失效、视频/图片单页或风控验证）。" + AUTH_HINTS["wechat"],
                    url=u))
                continue
            m = self.make_material(institution, channel_source,
                                   title=parsed["title"] or u,
                                   url=u if "mp.weixin.qq.com" in u else final_u,
                                   publish_date=parsed["date"], summary=parsed["summary"])
            m.channel = "wechat"
            m.extra.update({
                "author": parsed["author"], "content_text": parsed["content_text"],
                "cover": parsed["cover"], "images": parsed["images"],
                "video_urls": parsed["videos"], "platform": "wechat",
                "skip_detail_fetch": True,  # HTML 已抓取，避免对微信重复请求
            })
            if getattr(m, "title", None) and parsed["title"]:
                m.extra["title_explicit"] = False
            # 附带原始 HTML 供下载器直接落盘（下划线属性不进 to_dict/SQLite payload）
            m._raw_html = (resp.content or b"") if getattr(resp, "content", None) else b""
            result.materials.append(m)
            count += 1
        return result


# ==================================================================== 微博
def extract_weibo_bid(u: str) -> str:
    patterns = [
        r"weibo\.com/\d+/([A-Za-z0-9]+)",
        r"/(?:status|detail)/(?:\d+/)?([A-Za-z0-9]+)",
        r"[?&]id=([0-9A-Za-z]+)",
    ]
    for pat in patterns:
        m = re.search(pat, u or "")
        if m:
            return m.group(1)
    return ""


def extract_weibo_uid(u: str) -> str:
    m = re.search(r"(?:weibo\.com/u/|m\.weibo\.cn/u/|weibo\.com/)(\d{5,})", u or "")
    return m.group(1) if m else ""


def _full_url(u: str) -> str:
    if not u:
        return ""
    if u.startswith("//"):
        return "https:" + u
    return u


def parse_mblog(mblog: dict) -> dict:
    text = strip_html(mblog.get("text_raw") or mblog.get("text") or "")
    page_info = mblog.get("page_info") or {}
    title = page_info.get("page_title") or (text[:36] + "…" if len(text) > 36 else text) or "(微博无文字)"
    bid = str(mblog.get("bid") or mblog.get("mid") or "")
    url = mblog.get("url") or (f"https://m.weibo.cn/status/{bid}" if bid else "")
    if not url and mblog.get("id"):
        url = f"https://m.weibo.cn/status/{mblog['id']}"
    date = parse_any_date(str(mblog.get("created_at") or ""))
    images = []
    for p in mblog.get("pics") or []:
        if isinstance(p, dict):
            u = ((p.get("large") or {}).get("url")) or p.get("url") or ""
        else:
            u = str(p or "")
        if u:
            images.append(_full_url(u))
    videos = []
    media_info = page_info.get("media_info") or {}
    for k in ("mp4_720p_mp4", "mp4_hd_url", "mp4_sd_url", "stream_url", "url"):
        if media_info.get(k):
            videos.append(_full_url(media_info[k]))
            break
    author = (mblog.get("user") or {}).get("screen_name", "")
    mid = str(mblog.get("mid") or mblog.get("id") or "")
    return {
        "title": title.strip(), "text": text, "url": url, "date": date,
        "images": images, "videos": videos, "author": author, "mid": mid,
        "is_long": bool(mblog.get("isLongText")),
        "cover": images[0] if images else _full_url(page_info.get("page_pic", "") if isinstance(page_info.get("page_pic"), str) else (page_info.get("page_pic") or {}).get("url", "")),
    }


def iter_weibo_mblogs(payload: dict) -> list:
    if not isinstance(payload, dict):
        return []
    out = []
    for card in payload.get("cards") or []:
        if not isinstance(card, dict):
            continue
        if isinstance(card.get("mblog"), dict):
            out.append(card["mblog"])
        for sub in card.get("card_group") or []:
            if isinstance(sub, dict) and isinstance(sub.get("mblog"), dict):
                out.append(sub["mblog"])
    return out


class WeiboCollector(BaseCollector):
    name = "weibo"

    def _get_json(self, url: str, channel_source) -> dict:
        resp = self.http_get(url, channel_source)
        txt = (resp.text or "").lstrip()
        if not txt.startswith("{") and not txt.startswith("["):
            raise FetchError(ERR_BLOCKED, "微博返回非 JSON（疑似登录页或风控页），请提供 Cookie")
        data = json.loads(txt)
        if isinstance(data, dict) and data.get("ok") in (0, False) and not (data.get("data")):
            msg = data.get("msg") or str(data)[:80]
            kind = ERR_AUTH if "登录" in msg else ERR_PLATFORM
            raise FetchError(kind, f"微博接口返回 ok={data.get('ok')}: {msg}")
        return data if isinstance(data, dict) else {}

    def _mblog_to_material(self, mblog: dict, institution, ch, fetch_long: bool = True) -> Material:
        info = parse_mblog(mblog)
        if info["is_long"] and fetch_long and info["mid"]:
            try:
                ext = self._get_json(f"https://m.weibo.cn/statuses/extend?id={info['mid']}", ch)
                long_txt = ((ext.get("data") or {}).get("longTextContent")) or ""
                if long_txt:
                    full = strip_html(long_txt)
                    info["text"] = full or info["text"]
                    info["title"] = full[:36] + "…" if len(full) > 36 else full
            except Exception:  # noqa: BLE001 - 长文接口失败时保留摘要文本
                pass
        m = self.make_material(institution, ch, title=info["title"] or "(微博)",
                               url=info["url"] or f"https://m.weibo.cn/status/{info['mid']}",
                               publish_date=info["date"], summary=info["text"][:300])
        m.channel = "weibo"
        m.extra.update({
            "author": info["author"], "content_text": info["text"],
            "images": info["images"], "cover": info["cover"],
            "video_urls": info["videos"], "platform": "weibo",
            "skip_detail_fetch": True, "title_explicit": False,
        })
        return m

    def fetch(self, institution, channel_source) -> CollectResult:
        result = CollectResult()
        opts = getattr(channel_source, "options", None) or {}
        raw = list(channel_source.start_urls or []) + list(opts.get("urls") or [])
        uids = [str(u) for u in (opts.get("user_ids") or [])]
        bids = []
        seen_b = set()
        for item in raw:
            s = str(item).strip()
            b = extract_weibo_bid(s)
            if b and ("/status" in s or "/detail" in s or "weibo.com/" in s and re.search(r"weibo\.com/\d+/[A-Za-z0-9]+", s)):
                if b not in seen_b:
                    seen_b.add(b)
                    bids.append(b)
                continue
            u = extract_weibo_uid(s)
            if u and u not in uids:
                uids.append(u)

        max_items = int(opts.get("max_items", 30) or 30)
        count = 0
        for bid in bids:
            if count >= max_items:
                break
            api = f"https://m.weibo.cn/statuses/show?id={bid}"
            try:
                data = self._get_json(api, channel_source)
                mblog = data.get("data") or data
                if isinstance(mblog.get("mblog"), dict):
                    mblog = mblog["mblog"]
                if not isinstance(mblog, dict) or not (mblog.get("text") or mblog.get("id") or mblog.get("mid")):
                    raise FetchError(ERR_PARSE, "微博 show 接口未返回有效 mblog 数据（可能微博已删除/仅粉见）")
                result.materials.append(self._mblog_to_material(mblog, institution, channel_source))
                count += 1
            except (FetchError, ValueError) as e:
                kind = e.kind if isinstance(e, FetchError) else ERR_PARSE
                msg = str(e)[:160]
                if kind in (ERR_BLOCKED, ERR_AUTH, "http_4xx"):
                    msg += "。" + AUTH_HINTS["weibo"]
                result.errors.append(SourceError(institution.name, channel_source.channel, kind, msg, url=api))

        container_id = opts.get("container_id") or ""
        if container_id and not uids:
            m_cid = re.search(r"107603(\d+)", str(container_id)) or re.search(r"(\d{5,})", str(container_id))
            if m_cid:
                uids.append(m_cid.group(1))
        max_pages = max(1, int(opts.get("max_pages", 1) or 1))
        for uid in uids:
            cid = container_id or f"107603{uid}"
            for page in range(1, max_pages + 1):
                if count >= max_items:
                    break
                api = (f"https://m.weibo.cn/api/container/getIndex?type=uid&value={uid}"
                       f"&containerid={cid}&page={page}")
                try:
                    data = self._get_json(api, channel_source)
                    cards = (data.get("data") or {}).get("cards") or []
                    mblogs = iter_weibo_mblogs({"cards": cards})
                    if not mblogs and page == 1:
                        result.errors.append(SourceError(
                            institution.name, channel_source.channel, ERR_BLOCKED,
                            "微博用户时间线返回 0 条（需登录 Cookie 或用户不存在）。" + AUTH_HINTS["weibo"],
                            url=api))
                    for mb in mblogs:
                        if count >= max_items:
                            break
                        result.materials.append(self._mblog_to_material(mb, institution, channel_source))
                        count += 1
                except (FetchError, ValueError) as e:
                    kind = e.kind if isinstance(e, FetchError) else ERR_PARSE
                    msg = str(e)[:160] + ("。" + AUTH_HINTS["weibo"] if kind in (ERR_BLOCKED, ERR_AUTH, "http_4xx") else "")
                    result.errors.append(SourceError(institution.name, channel_source.channel, kind, msg, url=api))
                    break
        return result


# ==================================================================== B站
MIXIN_KEY_ENC_TAB = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43, 5, 49,
    33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13, 37, 48, 7, 16, 24, 55, 40, 61,
    26, 17, 44, 1, 52, 30, 51, 59, 36, 11, 20, 34, 22, 25,
]


def get_mixin_key(orig: str) -> str:
    return "".join(orig[i] for i in MIXIN_KEY_ENC_TAB if i < len(orig))[:32]


def wbi_sign(params: dict, img_key: str, sub_key: str, wts: int = None) -> dict:
    """B站 WBI 接口签名（纯函数，可离线复现测试）。"""
    mixin_key = get_mixin_key(img_key + sub_key)
    p = dict(params)
    p["wts"] = round(time.time()) if wts is None else int(wts)
    clean = {}
    for k in sorted(p):
        v = str(p[k])
        clean[k] = "".join(ch for ch in v if ch not in "!'()*")
    query = urlencode(clean)
    p["w_rid"] = hashlib.md5((query + mixin_key).encode("utf-8")).hexdigest()
    return p


def extract_bv(u: str) -> str:
    m = re.search(r"(BV[0-9A-Za-z]{10})", u or "")
    return m.group(1) if m else ""


def extract_bvid_aid(u: str) -> str:
    m = re.search(r"/video/av(\d+)", u or "", re.I)
    return m.group(1) if m else ""


def extract_bilibili_mid(u: str) -> str:
    m = re.search(r"space\.bilibili\.com/(\d+)", u or "")
    return m.group(1) if m else ""


class BilibiliCollector(BaseCollector):
    name = "bilibili"

    def __init__(self, http, max_items: int = 20):
        self.http = http
        self.max_items = max_items
        self._wbi_cache = None  # (timestamp, img_key, sub_key)

    def _bili_get(self, url: str, ch) -> dict:
        extra = {"Referer": "https://www.bilibili.com/"} if not headers_for(ch).get("Referer") else {}
        merged = dict(extra)
        merged.update(headers_for(ch))
        resp = http_get(self.http, url, headers=merged or None)
        try:
            payload = json.loads(resp.text or "{}")
        except ValueError as e:
            raise FetchError(ERR_PARSE, f"B站接口返回非 JSON: {str(e)[:80]}") from e
        if not isinstance(payload, dict):
            raise FetchError(ERR_PARSE, "B站接口返回非对象 JSON")
        code = payload.get("code", 0)
        if code != 0:
            kind = ERR_BLOCKED if code in (-412, -403, -404) and code != -404 else (ERR_AUTH if code == -101 else ERR_PLATFORM)
            if code == -404:
                kind = "http_4xx"
            raise FetchError(kind, f"B站 API code={code}: {payload.get('message') or payload.get('msg') or ''}",
                             status=0)
        return payload.get("data") or {}

    def _wbi_keys(self, ch) -> tuple:
        if self._wbi_cache and time.time() - self._wbi_cache[0] < 3600:
            return self._wbi_cache[1], self._wbi_cache[2]
        data = self._bili_get("https://api.bilibili.com/x/web-interface/nav", ch)
        wbi = data.get("wbi_img") or {}
        img_url, sub_url = wbi.get("img_url") or "", wbi.get("sub_url") or ""
        if not img_url or not sub_url:
            raise FetchError(ERR_PLATFORM, "无法从 nav 接口获取 B站 WBI 密钥")
        img_key = urlsplit(img_url).path.rsplit("/", 1)[-1].split(".")[0]
        sub_key = urlsplit(sub_url).path.rsplit("/", 1)[-1].split(".")[0]
        self._wbi_cache = (time.time(), img_key, sub_key)
        return img_key, sub_key

    def _space_videos(self, mid: str, max_items: int, ch) -> list:
        img_key, sub_key = self._wbi_keys(ch)
        signed = wbi_sign({"mid": int(mid), "ps": min(30, max(1, max_items)), "pn": 1},
                          img_key, sub_key)
        url = "https://api.bilibili.com/x/space/wbi/arc/search?" + urlencode(signed)
        data = self._bili_get(url, ch)
        vlist = ((data.get("list") or {}).get("vlist")) or []
        out = []
        for v in vlist[:max_items]:
            pic = _full_url(v.get("pic") or "")
            bvid = v.get("bvid") or ""
            out.append({
                "bvid": bvid, "title": v.get("title") or bvid,
                "desc": v.get("description") or "", "date": parse_any_date(str(v.get("created") or "")),
                "pic": pic, "mid": mid,
            })
        return out

    def _view_info(self, bvid: str = "", aid: str = "", ch=None) -> dict:
        qs = f"bvid={bvid}" if bvid else f"aid={aid}"
        d = self._bili_get(f"https://api.bilibili.com/x/web-interface/view?{qs}", ch)
        bv = d.get("bvid") or bvid
        cid = d.get("cid") or ""
        owner = (d.get("owner") or {}).get("name") or ""
        desc = (d.get("desc") or "").strip()
        return {
            "bvid": bv, "aid": str(d.get("aid") or aid or ""), "cid": str(cid),
            "title": d.get("title") or bv, "desc": desc,
            "date": parse_any_date(str(d.get("pubdate") or "")),
            "pic": _full_url(d.get("pic") or ""), "owner": owner,
            "url": f"https://www.bilibili.com/video/{bv}" if bv else "",
        }

    def fetch(self, institution, channel_source) -> CollectResult:
        result = CollectResult()
        opts = getattr(channel_source, "options", None) or {}
        raw = list(channel_source.start_urls or []) + list(opts.get("urls") or [])
        max_items = int(opts.get("max_items", self.max_items) or self.max_items)
        count = 0

        def _emit_video(info, ch):
            nonlocal count
            if not info or count >= max_items:
                return
            m = self.make_material(institution, ch, title=info["title"], url=info["url"],
                                   publish_date=info["date"], summary=info["desc"][:300])
            m.channel = "bilibili"
            m.material_form = "video"
            m.extra.update({
                "author": info.get("owner", ""), "cover": info.get("pic", ""),
                "images": [info["pic"]] if info.get("pic") else [],
                "content_text": info.get("desc", ""), "platform": "bilibili",
                "bvid": info.get("bvid"), "cid": info.get("cid"),
                "skip_detail_fetch": True, "title_explicit": False,
            })
            if opts.get("download_video") and info.get("bvid") and info.get("cid"):
                try:
                    pd = self._bili_get(
                        f"https://api.bilibili.com/x/player/playurl?bvid={info['bvid']}&cid={info['cid']}&qn=16&fnval=1", ch)
                    durls = pd.get("durl") or []
                    if durls and durls[0].get("url"):
                        m.extra["video_urls"] = [durls[0]["url"]]
                except FetchError:
                    m.extra["video_note"] = "playurl 获取失败（高清晰度或会员视频通常需登录 Cookie）"
            result.materials.append(m)
            count += 1

        for item in raw:
            if count >= max_items:
                break
            s = str(item).strip()
            if not s:
                continue
            try:
                if s.startswith("https://b23.tv/") or s.startswith("http://b23.tv/"):
                    resp = self.http_get(s, channel_source)
                    s = getattr(resp, "final_url", "") or s
                mid = extract_bilibili_mid(s)
                if mid or opts.get("mid"):
                    videos = self._space_videos(str(mid or opts["mid"]), max_items - count, channel_source)
                    for v in videos:
                        if count >= max_items:
                            break
                        m = self.make_material(institution, channel_source, title=v["title"],
                                               url=f"https://www.bilibili.com/video/{v['bvid']}" if v["bvid"] else s,
                                               publish_date=v["date"], summary=v["desc"][:300])
                        m.channel = "bilibili"
                        m.material_form = "video"
                        m.extra.update({
                            "cover": v["pic"], "images": [v["pic"]] if v["pic"] else [],
                            "content_text": v["desc"], "platform": "bilibili",
                            "bvid": v["bvid"], "skip_detail_fetch": True, "title_explicit": False,
                        })
                        result.materials.append(m)
                        count += 1
                    continue
                bv = extract_bv(s) or extract_bv(str(opts.get("bvid") or ""))
                aid = extract_bvid_aid(s)
                if bv or aid:
                    info = self._view_info(bvid=bv, aid=aid, ch=channel_source)
                    _emit_video(info, channel_source)
                elif s.startswith("http"):
                    result.errors.append(SourceError(institution.name, channel_source.channel,
                                                     "config", "B站链接需包含 BV 号、av 号或 space.bilibili.com/<mid>，或使用 b23.tv 短链", url=s))
            except FetchError as e:
                msg = str(e)[:180]
                if e.kind in (ERR_BLOCKED, ERR_AUTH):
                    msg += "。" + AUTH_HINTS["bilibili"]
                result.errors.append(SourceError(institution.name, channel_source.channel,
                                                 e.kind, msg, url=s[:200]))
            except Exception as e:  # noqa: BLE001
                result.errors.append(SourceError(institution.name, channel_source.channel,
                                                 "exception", str(e)[:180], url=s[:200]))
        return result


# ==================================================================== 抖音
def extract_aweme_id(u: str) -> str:
    for pat in (r"/(?:video|note)/(\d{10,})", r"modal_id=(\d{10,})", r"aweme_id=(\d{10,})"):
        m = re.search(pat, u or "")
        if m:
            return m.group(1)
    return ""


def _first_url(obj) -> str:
    if isinstance(obj, str):
        return obj
    if isinstance(obj, dict):
        urls = obj.get("urlList") or obj.get("url_list") or obj.get("Urls")
        if isinstance(urls, list) and urls:
            return str(urls[0])
        for k in ("src", "url"):
            if obj.get(k):
                return str(obj[k])
    if isinstance(obj, list) and obj:
        return _first_url(obj[0])
    return ""


def parse_aweme_detail(d: dict, aweme_id: str = "") -> dict | None:
    if not isinstance(d, dict):
        return None
    desc = (d.get("desc") or "").strip()
    aid = str(d.get("awemeId") or d.get("aweme_id") or aweme_id or "")
    create = d.get("createTime") or d.get("create_time") or ""
    if not desc and not create:
        return None
    author = ""
    a = d.get("author") or d.get("authorInfo")
    if isinstance(a, dict):
        author = a.get("nickname") or a.get("nickName") or ""
    video = d.get("video") or {}
    cover = (_first_url(video.get("cover")) or _first_url(video.get("originCover"))
             or _first_url(video.get("dynamicCover")) or _first_url(d.get("cover")))
    play = video.get("playApi") or video.get("playAddr") or ""
    play_url = _first_url(play) if not isinstance(play, str) else play
    if play_url and play_url.startswith("//"):
        play_url = "https:" + play_url
    return {
        "title": desc[:60] or f"抖音作品 {aid}",
        "content_text": desc, "summary": desc[:300],
        "date": parse_any_date(str(create)) if str(create) else "",
        "author": author, "cover": cover, "images": [cover] if cover else [],
        "video_urls": [play_url] if play_url else [],
        "url": f"https://www.douyin.com/video/{aid}" if aid else "",
        "aweme_id": aid,
    }


def find_aweme_in_json(obj, target_id: str = "", depth: int = 0, _seen=None) -> dict | None:
    """在 RENDER_DATA 嵌套 JSON 中查找包含 desc 与 video/awemeId 的对象。"""
    if _seen is None:
        _seen = set()
    if depth > 35 or obj is None:
        return None
    oid = id(obj)
    if oid in _seen:
        return None
    if isinstance(obj, (dict, list)):
        _seen.add(oid)
    if isinstance(obj, dict):
        if ("desc" in obj and ("video" in obj or "awemeId" in obj or "aweme_id" in obj)
                and ("createTime" in obj or "create_time" in obj or target_id and str(obj.get("awemeId") or obj.get("aweme_id")) == target_id)):
            parsed = parse_aweme_detail(obj, target_id)
            if parsed and (not target_id or parsed["aweme_id"] == target_id):
                return parsed
        for v in obj.values():
            found = find_aweme_in_json(v, target_id, depth + 1, _seen)
            if found:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = find_aweme_in_json(v, target_id, depth + 1, _seen)
            if found:
                return found
    return None


class DouyinCollector(BaseCollector):
    name = "douyin"

    def parse_html(self, html_text: str, url: str = "", aweme_id: str = "") -> dict | None:
        # 1) SSR RENDER_DATA（URL 编码 JSON）
        m = re.search(r'<script[^>]*id=["\']RENDER_DATA["\'][^>]*>(.*?)</script>', html_text or "", re.S)
        if m:
            try:
                data = json.loads(unquote(m.group(1)))
                found = find_aweme_in_json(data, target_id=aweme_id)
                if found:
                    return found
            except ValueError:
                pass
        # 2) 非登录拦截的普通 SSR HTML（标题/封面兜底）
        low = (html_text or "")[:6000]
        if any(t in low for t in ("登录后查看", "登录抖音", "captcha_verify", "verify.zijieapi")) and "desc" not in low:
            return None
        d = extract_page_detail(html_text or "", base_url=url)
        if d["title"] and ("抖音" in d["title"] or aweme_id):
            cover = d["images"][0] if d["images"] else ""
            return {"title": d["title"].replace(" - 抖音", ""), "content_text": d["text"] or d["summary"],
                    "summary": d["summary"], "date": d["date"], "author": d["author"],
                    "cover": cover, "images": d["images"], "video_urls": d["videos"],
                    "url": url, "aweme_id": aweme_id}
        return None

    def fetch(self, institution, channel_source) -> CollectResult:
        result = CollectResult()
        opts = getattr(channel_source, "options", None) or {}
        raw = list(channel_source.start_urls or []) + list(opts.get("urls") or [])
        max_items = int(opts.get("max_items", 20) or 20)
        count = 0
        seen_ids = set()

        for item in raw:
            if count >= max_items:
                break
            text_item = str(item or "").strip()
            urls = extract_urls(text_item) or ([text_item] if text_item.startswith("http") else [])
            if not urls:
                result.errors.append(SourceError(institution.name, channel_source.channel,
                                                 "config", "输入中未找到 http(s) 链接（可粘贴含链接的抖音分享文案或链接）"))
                continue
            u = urls[0]
            work_url, html = u, ""
            try:
                aweme_id = extract_aweme_id(u)
                # 短链或缺少 aweme_id 的链接先跟随重定向拿目标地址与页面
                if "v.douyin.com" in u or not aweme_id or "www.douyin.com" in u:
                    resp = self.http_get(u, channel_source)
                    html = resp.text or ""
                    final_u = getattr(resp, "final_url", "") or u
                    if final_u and "douyin.com" in final_u:
                        work_url = final_u
                    if not aweme_id:
                        aweme_id = extract_aweme_id(final_u) or extract_aweme_id(html[:5000])
                if not aweme_id:
                    result.errors.append(SourceError(
                        institution.name, channel_source.channel, "parse",
                        "未能从抖音链接中解析出作品 ID（短链可能已失效或未跳转到作品页）。" + AUTH_HINTS["douyin"], url=u))
                    continue
                if aweme_id in seen_ids:
                    continue
                seen_ids.add(aweme_id)
                if not html:
                    resp = self.http_get(work_url, channel_source)
                    html = resp.text or ""
                parsed = self.parse_html(html, url=work_url, aweme_id=aweme_id)
                if not parsed:
                    kind = ERR_AUTH if any(t in html[:8000] for t in ("登录", "login", "verify")) else ERR_BLOCKED
                    result.errors.append(SourceError(
                        institution.name, channel_source.channel, kind,
                        "抖音页面未返回公开作品数据（登录墙/滑块验证或作品不可见，未尝试绕过）。" + AUTH_HINTS["douyin"],
                        url=u))
                    continue
                m = self.make_material(institution, channel_source,
                                       title=parsed["title"], url=parsed["url"] or work_url,
                                       publish_date=parsed["date"], summary=parsed["summary"])
                m.channel = "douyin"
                m.extra.update({
                    "author": parsed["author"], "cover": parsed["cover"],
                    "images": parsed["images"], "content_text": parsed["content_text"],
                    "video_urls": parsed["video_urls"], "platform": "douyin",
                    "aweme_id": parsed["aweme_id"], "skip_detail_fetch": True,
                    "title_explicit": False,
                })
                result.materials.append(m)
                count += 1
            except FetchError as e:
                result.errors.append(SourceError(institution.name, channel_source.channel,
                                                 e.kind, str(e)[:160] + "。" + AUTH_HINTS["douyin"], url=u))
            except Exception as e:  # noqa: BLE001
                result.errors.append(SourceError(institution.name, channel_source.channel,
                                                 "exception", str(e)[:160], url=u))
        return result


# ==================================================================== 雪球
def parse_xueqiu_status(d: dict) -> dict | None:
    if not isinstance(d, dict):
        return None
    text = strip_html(d.get("text") or d.get("description") or "")
    title = (d.get("title") or "").strip() or (text[:40] + "…" if len(text) > 40 else text)
    if not text and not title:
        return None
    target = d.get("target") or ""
    sid = str(d.get("id") or "")
    url = target if target.startswith("http") else (f"https://xueqiu.com{target}" if target else f"https://xueqiu.com/statuses/{sid}")
    pic = _full_url(d.get("pic") or "")
    author = ((d.get("user") or {}).get("screen_name")) or ""
    date = parse_any_date(str(d.get("created_at") or ""))
    return {"title": title[:80] or "雪球动态", "content_text": text, "summary": text[:300],
            "date": date, "url": url, "images": [pic] if pic else [], "cover": pic,
            "author": author, "id": sid}


class XueqiuCollector(BaseCollector):
    name = "xueqiu"

    def _warmup(self, ch):
        try:
            self.http_get("https://xueqiu.com/", ch)
        except FetchError:
            pass

    def _get_json(self, api_url: str, ch, retry: bool = True) -> dict:
        try:
            resp = self.http_get(api_url, ch)
        except FetchError as e:
            if retry and e.status in (400, 401, 403):
                self._warmup(ch)
                return self._get_json(api_url, ch, retry=False)
            raise
        txt = (resp.text or "").lstrip()
        if not txt.startswith("{"):
            if retry:
                self._warmup(ch)
                return self._get_json(api_url, ch, retry=False)
            raise FetchError(ERR_BLOCKED, "雪球返回非 JSON（缺少有效 xq_a_token Cookie 或被风控）")
        try:
            data = json.loads(txt)
        except ValueError as e:
            raise FetchError(ERR_PARSE, f"雪球 JSON 解析失败: {e}") from e
        if isinstance(data, dict) and data.get("error_code"):
            code = str(data.get("error_code"))
            desc = data.get("error_description") or data.get("error_msg") or ""
            if retry and code in ("10022", "40016", "401", "10001"):
                self._warmup(ch)
                return self._get_json(api_url, ch, retry=False)
            raise FetchError(ERR_AUTH if code in ("10022", "40016") else ERR_BLOCKED,
                             f"雪球接口 error_code={code}: {desc}")
        return data if isinstance(data, dict) else {}

    def _to_material(self, st: dict, institution, ch):
        info = parse_xueqiu_status(st)
        if not info:
            return None
        m = self.make_material(institution, ch, title=info["title"], url=info["url"],
                               publish_date=info["date"], summary=info["summary"])
        m.channel = "xueqiu"
        m.extra.update({
            "author": info["author"], "cover": info["cover"], "images": info["images"],
            "content_text": info["content_text"], "platform": "xueqiu",
            "skip_detail_fetch": True, "title_explicit": False,
        })
        return m

    def fetch(self, institution, channel_source) -> CollectResult:
        result = CollectResult()
        opts = getattr(channel_source, "options", None) or {}
        raw = list(channel_source.start_urls or []) + list(opts.get("urls") or [])
        uids = [str(u) for u in (opts.get("user_ids") or [])]
        sids, seen_s = [], set()
        for item in raw:
            s = str(item).strip()
            ms = (re.search(r"xueqiu\.com/\d+/(\d+)", s)
                  or re.search(r"[?&]id=(\d{6,})", s))
            if ms:
                if ms.group(1) not in seen_s:
                    seen_s.add(ms.group(1))
                    sids.append(ms.group(1))
                continue
            mu = re.search(r"xueqiu\.com/u/(\d+)", s) or re.search(r"xueqiu\.com/(\d+)", s)
            if mu and mu.group(1) not in uids:
                uids.append(mu.group(1))
        for u in opts.get("status_ids") or []:
            if str(u) not in seen_s:
                seen_s.add(str(u))
                sids.append(str(u))

        max_items = int(opts.get("max_items", 30) or 30)
        self._warmup(channel_source)
        count = 0
        for sid in sids:
            if count >= max_items:
                break
            api = f"https://xueqiu.com/statuses/show.json?id={sid}"
            try:
                data = self._get_json(api, channel_source)
                m = self._to_material(data, institution, channel_source)
                if m:
                    result.materials.append(m)
                    count += 1
                else:
                    result.errors.append(SourceError(institution.name, channel_source.channel,
                                                     "parse", "雪球动态无正文", url=api))
            except FetchError as e:
                result.errors.append(SourceError(institution.name, channel_source.channel,
                                                 e.kind, str(e)[:160] + "。" + AUTH_HINTS["xueqiu"], url=api))

        max_pages = max(1, int(opts.get("max_pages", 1) or 1))
        for uid in uids:
            for page in range(1, max_pages + 1):
                if count >= max_items:
                    break
                api = f"https://xueqiu.com/v4/statuses/user_timeline.json?user_id={uid}&page={page}"
                try:
                    data = self._get_json(api, channel_source)
                    statuses = data.get("statuses") or data.get("list") or []
                    if not statuses and page == 1:
                        result.errors.append(SourceError(
                            institution.name, channel_source.channel, "parse",
                            "雪球用户时间线返回空列表（可能为私密账号、ID 非用户 ID 或 Cookie 权限不足）。"
                            + AUTH_HINTS["xueqiu"], url=api))
                    for st in statuses:
                        if count >= max_items:
                            break
                        m = self._to_material(st, institution, channel_source)
                        if m:
                            result.materials.append(m)
                            count += 1
                except FetchError as e:
                    result.errors.append(SourceError(institution.name, channel_source.channel,
                                                     e.kind, str(e)[:160] + "。" + AUTH_HINTS["xueqiu"], url=api))
                    break
        return result
