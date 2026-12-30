# -*- coding: utf-8 -*-
"""素材条目模型与规范化。

一条 Item 就是一张"可溯源的资料卡"：站名、栏目、发布日期、正文、图片、原始出处
全部结构化存下来，供后续生成课件时引用。字段设计的第一原则是**可核验**——
生成材料时任何一句话都要能回指到某条 item 的某个字段，禁止凭记忆补。
"""
import hashlib
import re

from .util import item_id, norm_ws, now_cn, parse_date, slug, truncate

KINDS = ("news", "policy", "theory", "history", "speech", "video", "photo", "thin",
         "regulation", "local", "case")
CATEGORIES = {
    "党建动态": ["党建", "基层党组织", "支部", "党员教育", "组织生活", "主题党日", "三会一课"],
    "党史资料": ["党史", "革命", "长征", "抗战", "建党", "纪念馆", "回忆录", "文献"],
    "政策文件": ["国务院", "印发", "通知", "意见", "规划", "条例", "规定", "办法"],
    "理论阐释": ["理论", "论述", "学习", "思想", "研究", "解读", "党课"],
    "纪律作风": ["纪律", "作风", "反腐", "监督", "巡视", "廉政", "问责"],
    "重要讲话": ["讲话", "强调", "指出", "座谈会", "代表大会", "会议"],
}


def _classify(title, content=""):
    hay = f"{title} {content[:200]}"
    best, score = "党建动态", 0
    for cat, kws in CATEGORIES.items():
        hit = sum(1 for k in kws if k in hay)
        if hit > score:
            best, score = cat, hit
    return best


def _tags_from(text, extra=()):
    tags = []
    for cat, kws in CATEGORIES.items():
        for k in kws:
            if k in text and k not in tags:
                tags.append(k)
    for k in extra:
        if k and k not in tags:
            tags.append(str(k))
    return tags[:12]


def make_item(url, title, content="", source_id="", source_name="", column="",
              published="", origin="", summary="", images=None, videos=None,
              kind="news", category="", doc_no="", extra=None, fetched_at=None,
              raw_html_len=0):
    """把抓到的字段规范化成一条素材。content 为空时视为"仅元数据"条目。"""
    url = str(url or "").strip()
    if not url:
        raise ValueError("素材必须有 url")
    content = norm_ws(content)
    paragraphs = [p for p in content.split("\n") if len(p.strip()) >= 2]
    title = truncate(str(title or "").strip(), 160, "")
    full_text = f"{title}\n{summary or ''}\n{content[:3000]}"
    return {
        "id": item_id(url),
        "url": url,
        "title": title or slug(url, 30),
        "source_id": source_id,
        "source_name": source_name or source_id,
        "column": column,
        "published": parse_date(published) or "",
        "published_raw": str(published or "")[:40],
        "origin": origin or "",
        "summary": truncate(summary or (paragraphs[0] if paragraphs else ""), 220),
        "content": content,
        "paragraphs": paragraphs,
        "images": [dict(im) for im in (images or []) if isinstance(im, dict)],
        "videos": [dict(v) for v in (videos or []) if isinstance(v, dict)],
        "kind": kind if kind in KINDS else "news",
        "category": category or _classify(title, content),
        "doc_no": doc_no,
        "content_chars": len(content),
        "para_count": len(paragraphs),
        "tags": _tags_from(full_text, (column, category)),
        "fingerprint": hashlib.sha1((title + content[:400]).encode("utf-8")).hexdigest()[:12],
        "fetched_at": fetched_at or now_cn(),
        "raw_html_len": raw_html_len,
        "extra": dict(extra or {}),
    }


_NAV_MARK = re.compile(r"(首页|手机版|用户中心|设为首页|收藏本站|登录|注册|下载|搜索|客户端|"
                       r"微博|微信|扫码|投稿邮箱|设为首页)")


def looks_like_navigation(item):
    """正文其实是一页站点导航——视频页、专题页最容易中招。

    判定：短段落一大把、最长的一段也不像正文，且成段出现站点功能词。
    这种"正文"进课件会摘出一堆"网站首页 / 手机版"，比不抓更糟。
    """
    paras = [str(p) for p in (item.get("paragraphs") or []) if str(p).strip()]
    if len(paras) < 12:
        return False
    longest = max(len(p) for p in paras)
    if longest >= 60:
        return False
    hits = sum(1 for p in paras if _NAV_MARK.search(p))
    return hits >= max(3, len(paras) // 6)


# 出处名要像机构名。实测 12371 视频页的 meta 里会冒出"于我们坚守的理论"这类横幅标语，
# 直接当出处写进引注，整份材料的可信度就被这一行拖垮。
_QUOTE_STRIP = re.compile(r"[“”‘’\"'《》「」\s]")
_ORIGIN_SHAPE = re.compile(r"(网|报|社|台|部|委|局|院|中心|新闻|电视|广播|杂志|期刊|出版|党|政府|"
                           r"人大|政协|大学|学校|学会|集团|公众号|客户端|联播|学习平台|观|论)|"
                           r"^[A-Za-z][A-Za-z0-9 .'-]{1,30}$")
# 只挡站点功能词，不能用 _NAV_MARK——里面"微信/微博"是页面导航的标志，
# 可"“新闻联播”微信公众号"是真实出处，跟着一起挡就把对的清掉了。
_ORIGIN_BLOCK = re.compile(r"首页|登录|注册|设为首页|收藏本站|扫码|投稿|邮箱|下载|搜索|坚守")


def plausible_origin(val):
    raw = str(val or "").strip()
    if not raw or len(raw) > 24:
        return False
    core = _QUOTE_STRIP.sub("", raw)      # “新闻联播”微信公众号 去掉引号后才判得出来
    if _ORIGIN_BLOCK.search(core):
        return False
    return bool(_ORIGIN_SHAPE.search(core))


def is_thin(item):
    """正文太短/为空/整页是导航：只能当线索，不能直接进课件。"""
    return int(item.get("content_chars") or 0) < 120 or looks_like_navigation(item)


def citation(item, prefix=""):
    """生成脚注文本。出处、日期、URL 三要素齐全才允许进材料。"""
    who = item.get("origin") or item.get("source_name") or "未知来源"
    when = item.get("published") or item.get("published_raw") or "日期未标注"
    return f'{prefix}{item.get("title", "")}｜{who}｜{when}｜{item.get("url", "")}'


def merge_item(old, new):
    """重复抓取时保留信息更多的一条，但记下新的抓取时间。"""
    if not old:
        return new
    keep_score = lambda it: int(it.get("content_chars") or 0) + (500 if it.get("images") else 0)
    base, other = (new, old) if keep_score(new) >= keep_score(old) else (old, new)
    merged = dict(base)
    merged["fetched_at"] = new.get("fetched_at") or old.get("fetched_at")
    merged["seen_count"] = int(old.get("seen_count") or 1) + 1
    for key in ("images", "videos", "tags"):
        have = {json_hash(x) for x in merged.get(key) or []}
        for x in other.get(key) or []:
            if json_hash(x) not in have:
                merged.setdefault(key, []).append(x)
    if not merged.get("content") and other.get("content"):
        merged["content"] = other["content"]
    return merged


def json_hash(obj):
    # tags 是字符串列表，images/videos 是字典列表——同一个去重逻辑要同时吃下两种，
    # 所以对非字典直接序列化，不能 dict()。
    if isinstance(obj, dict):
        obj = sorted(obj.items())
    return hashlib.sha1(repr(obj).encode("utf-8", "ignore")).hexdigest()[:12]


def item_brief(item, maxlen=90):
    return (f"[{item.get('id')}] {truncate(item.get('title', ''), maxlen)}"
            f" ｜{item.get('source_name', '')}｜{item.get('published') or '无日期'}"
            f"｜{item.get('content_chars', 0)}字｜{len(item.get('images') or [])}图")


DATE_HINT = re.compile(r"(20\d{2})年")
