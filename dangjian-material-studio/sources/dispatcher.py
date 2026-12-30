# -*- coding: utf-8 -*-
"""多源调度：把 config/sites.json 里的站点变成可调用对象，做采集、检索、入库、去重。

三条硬规则：
1. **只按主题检索 + 栏目抓取，不猜 URL。** 探针实测：凭 URL 形态猜的链接（如
   xuexi.cn、news.cn 旧文章）会稳定 404，只有从"活着的"栏目页/检索接口取链接才可靠。
2. **去重靠指纹而不是标题。** 同一篇文章常被多家党媒转载，标题会改、正文不改。
3. **失败要报出来。** 每个源的 CollectResult 都带失败 URL 与原因，生成材料时
   才能如实说明"这条没抓到"，而不是拿旧素材充数。
"""
import sys
from concurrent.futures import ThreadPoolExecutor

from core import figures, images, net, relevance, store
from core.models import make_item
from core.util import load_config, norm_ws, now_cn, truncate

from .base import (ApiSearchSource, BaseSource, CollectResult, HtmlSource,
                   JsFeedSource)

_KIND_CLASS = {"search_api": ApiSearchSource, "js_feed": JsFeedSource, "html": HtmlSource}

# 学习强国是纯 SPA（实测 29KB 页面只有 4 字可见文本、0 链接），采集时直接跳过而不是重试
_SKIP_REASONS = {}


def known_sites(config=None):
    """列出站点档案：id、名称、层级、类型、栏目。"""
    cfg = config or load_config()
    out = []
    for sid, site in (cfg.get("sites") or {}).items():
        out.append({
            "id": sid,
            "name": site.get("name"),
            "host": site.get("host"),
            "tier": site.get("tier", "unknown"),
            "kind": site.get("kind", "html"),
            "blocked": bool(site.get("blocked")),
            "channels": [c.get("id") for c in (site.get("channels") or [])],
            "has_search": bool(site.get("search")),
            "pace_seconds": site.get("pace_seconds"),
        })
    return out


def active_site_ids(config=None):
    """tier=skip 或 blocked 的站点不参与采集。"""
    return [s["id"] for s in known_sites(config) if s["tier"] != "skip" and not s["blocked"]]


def get_source(site_id, fetcher=None, config=None):
    cfg = config or load_config()
    site = (cfg.get("sites") or {}).get(site_id)
    if not site:
        raise ValueError(f"未知站点 {site_id}；已登记：" + ", ".join(active_site_ids(cfg)))
    if site.get("blocked"):
        _SKIP_REASONS[site_id] = site.get("reason", "已标记为不可用")
        raise ValueError(f"站点 {site_id} 不可用：{site.get('reason')}")
    cls = _KIND_CLASS.get(site.get("kind", "html"), HtmlSource)
    return cls(fetcher, site_id, cfg)


def _expand_portal(src, links, extra_depth=6):
    """cpc.people.com.cn/GB/index.html 这类门户页本身没有文章链接，
    要顺着子栏目 index 再抓一层，否则会得到 0 条结果。"""
    if len(links) >= 3:
        return links
    out = list(links)
    seen = {l["url"] for l in links}
    subs, tree_src = [], None
    try:
        for chan in src.channels():
            tree, _resp = src._tree(chan["url"])
            from core import dom
            for href, text in dom.iter_links(tree):
                if href.endswith(("index.html", "index.htm")) and href not in seen:
                    subs.append(href)
                    seen.add(href)
            break
    except Exception:
        return out
    for sub in subs[:extra_depth]:
        if len(out) >= 3:
            break
        try:
            tree, _resp = src._tree(sub)
            from core import dom
            for link in dom.links_matching(tree, src.site.get("link_pattern") or r"\.html?$"):
                if link["url"] not in seen and len(out) < extra_depth * 3:
                    seen.add(link["url"])
                    out.append(dict(link, column=link.get("column", ""), source_id=src.site_id,
                                    source_name=src.name))
        except Exception:
            continue
    return out


def collect_channels(site_ids=None, limit_per_channel=6, max_articles=30,
                     download_images=True, save=True, parallel=False, quiet=False):
    """按栏目抓取（不看关键词）：适合做"今日党媒动态"素材池。"""
    cfg = load_config()
    site_ids = site_ids or active_site_ids(cfg)
    result = CollectResult("channels")
    fetcher = net.Fetcher(cfg, verbose=not quiet)
    links = []
    for sid in site_ids:
        try:
            src = get_source(sid, fetcher, cfg)
        except ValueError as e:
            result.skip(sid, str(e))
            continue
        try:
            rows = src.list_channel("", limit_per_channel)
            rows = _expand_portal(src, rows)
            for r in rows[:limit_per_channel]:
                r.setdefault("source_id", sid)
                r.setdefault("source_name", src.name)
                links.append(r)
        except Exception as e:
            result.fail(f"{sid}/list", f"{type(e).__name__}: {truncate(str(e), 80)}")
    if not quiet:
        print(f"栏目候选 {len(links)} 条，开始抓正文（最多 {max_articles} 篇）")
    _fetch_and_collect(fetcher, links, max_articles, download_images, save, result, cfg, parallel, quiet)
    return result


def collect_topic(query, site_ids=None, per_site=8, max_articles=30,
                  download_images=True, save=True, quiet=False, page=1):
    """按主题检索优先：先用有 API 的站点检索，再用栏目抓取补足。"""
    cfg = load_config()
    site_ids = site_ids or active_site_ids(cfg)
    result = CollectResult(f"topic:{query}")
    fetcher = net.Fetcher(cfg, verbose=not quiet)
    links, seen = [], set()
    for sid in site_ids:
        try:
            src = get_source(sid, fetcher, cfg)
            rows = src.search(query, limit=per_site, page=page)
            for r in rows:
                r.setdefault("source_id", sid)
                r.setdefault("source_name", src.name)
                if r.get("url") and r["url"] not in seen:
                    seen.add(r["url"])
                    links.append(r)
        except Exception as e:
            result.skip(sid, f"{type(e).__name__}: {truncate(str(e), 60)}")
    if not quiet:
        print(f"主题「{query}」检索命中 {len(links)} 条（{len(site_ids)} 个源）")
    _fetch_and_collect(fetcher, links, max_articles, download_images, save, result, cfg, False, quiet,
                       topic=query)
    return result


def _topic_match(query, item):
    return relevance.match(query, item)


def _relevance_ok(query, item):
    return relevance.ok(query, item)


def _fetch_and_collect(fetcher, links, max_articles, download_images, save, result, cfg,
                       parallel, quiet, topic=""):
    for l in links:
        if not l.get("url"):
            result.fail("(无链接)", f"列表行缺 url 被丢弃：{l.get('error') or l.get('title') or '未知原因'}")
    todo = [l for l in links if l.get("url")][:max_articles]
    if not todo:
        print("! 没有可抓的文章链接。常见原因：站点被拦截、主题词太窄、栏目页改版。", file=sys.stderr)
        return result

    def work(link):
        sid = link.get("source_id", "")
        try:
            src = get_source(sid, fetcher, cfg)
            item = src.fetch_article(link["url"], column=link.get("column", ""),
                                     known_title=link.get("title", ""))
        except Exception as e:
            result.fail(link.get("url", "?"), f"{type(e).__name__}: {truncate(str(e), 80)}")
            return None
        for key in ("summary", "origin", "doc_no", "category"):
            if link.get(key) and not item.get(key):
                item[key] = link[key]
        if link.get("summary") and not item.get("summary"):
            item["summary"] = link["summary"]
        if topic:
            ok, got, frag = _relevance_ok(topic, item)
            item.setdefault("extra", {})["topic_match"] = {
                "topic": topic, "longest": got, "fragment": frag, "accepted": ok}
            if not ok:
                result.skip(item.get("url", ""),
                            f"与主题「{topic}」最长公共片段仅 {got} 字（{frag or '无'}）：检索接口按分词 OR 匹配，判为不相干")
                return None
        if download_images and item.get("images"):
            images.localize_images(item, fetcher, referer=link["url"])
        return item

    items = [work(l) for l in todo] if not parallel else _parallel(work, todo)
    items = [i for i in items if i]
    # 指纹去重（转载文章正文相同）
    seen_fp = set()
    kept = []
    for item in items:
        fp = item.get("fingerprint")
        if fp in seen_fp:
            result.skip(item.get("url", ""), "指纹重复（同一篇的转载）")
            continue
        seen_fp.add(fp)
        kept.append(item)
    for item in kept:
        result.add(item)
    if save and kept:
        store.save_items(kept)
    if not quiet:
        print(f"采集完成：入库 {len(kept)} 篇（失败 {len(result.failures)}，重复/跳过 {len(result.skipped)}）")
        for row in kept[:12]:
            print(f"  · {row.get('id')} {truncate(row.get('title',''),40)} "
                  f"｜{row.get('source_name')}｜{row.get('published') or '无日期'}"
                  f"｜{row.get('content_chars')}字｜{len(row.get('images_local') or [])}图")
    return result


def _parallel(fn, rows, workers=4):
    out = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for r in pool.map(fn, rows):
            out.append(r)
    return out


def fetch_single(url, site_id="", download_images=True, save=True):
    """抓任意一个 URL 入库。site_id 为空时按域名自动认。"""
    cfg = load_config()
    fetcher = net.Fetcher(cfg)
    if not site_id:
        site_id, _site = fetcher.site_for_url(url)
    if not site_id:
        raise ValueError(f"URL 不在已登记站点内：{url}。可在 config/sites.json 里新增站点，"
                         "或先用 verify_site 跑通再登记。")
    src = get_source(site_id, fetcher, cfg)
    item = src.fetch_article(url)
    if download_images and item.get("images"):
        images.localize_images(item, fetcher, referer=url)
    if save:
        store.save_item(item)
    return item


def search_all(query, site_ids=None, per_site=8, page=1):
    """只检索不抓正文，用于快速看有哪些资料可选。"""
    cfg = load_config()
    site_ids = site_ids or active_site_ids(cfg)
    fetcher = net.Fetcher(cfg)
    hits, errors = [], []
    for sid in site_ids:
        try:
            src = get_source(sid, fetcher, cfg)
            rows = src.search(query, limit=per_site, page=page)
            for r in rows:
                r["source_id"] = sid
                r["source_name"] = src.name
            hits.extend(rows)
        except Exception as e:
            errors.append({"site": sid, "error": f"{type(e).__name__}: {truncate(str(e), 70)}"})
    return {"query": query, "total": len(hits), "hits": hits, "errors": errors}


def verify_site(site_id, quiet=True):
    """站点体检：能否拿到文章链接、正文能否抓到。

    新站点登记前必须跑这个，不要凭 HTML 结构猜选择器。有检索接口的站点，
    栏目页挂掉不算失败（gov.cn 的 zhengceku 稳定 403，但 search-gov/data 是好的）。
    """
    cfg = load_config()
    fetcher = net.Fetcher(cfg)
    site = cfg.get("sites", {}).get(site_id, {})
    rep = {"site": site_id, "name": site.get("name"), "ok": False, "steps": []}
    if site.get("blocked"):
        rep["steps"].append(f"跳过：{site.get('reason')}")
        return rep
    try:
        src = get_source(site_id, fetcher, cfg)
    except ValueError as e:
        rep["steps"].append(f"构造失败：{e}")
        return rep

    has_search = bool(site.get("search"))
    search_first = has_search and (site.get("search_first") or not src.channels())
    links = []

    if not search_first:
        try:
            links = _expand_portal(src, src.list_channel("", 6))
            rep["steps"].append(f"栏目识别到 {len(links)} 篇文章链接")
        except Exception as e:
            rep["steps"].append(f"栏目页失败：{type(e).__name__} {truncate(str(e), 80)}")
    elif site.get("channels_note"):
        rep["steps"].append(f"栏目不可用，直接走检索接口：{truncate(site['channels_note'], 60)}")

    if not links and has_search:
        try:
            links = src.search("党建", limit=3)
            rep["steps"].append(f"检索接口命中 {len(links)} 条")
        except Exception as e:
            rep["steps"].append(f"检索接口失败：{type(e).__name__} {truncate(str(e), 70)}")

    links = [l for l in links if l.get("url")]
    if not links:
        rep["steps"].append("拿不到任何文章链接")
        return rep

    # 第一条不一定是正文页（图集/标签说明/视频页），多试几条再判生死
    for link in links[:3]:
        try:
            item = src.fetch_article(link["url"])
        except Exception as e:
            rep["steps"].append(f"正文抓取失败：{type(e).__name__} {truncate(str(e), 80)}")
            continue
        chars = int(item.get("content_chars") or 0)
        rep["steps"].append(f"《{truncate(item.get('title',''), 24)}》正文 {chars} 字 / "
                            f"{item.get('para_count')} 段 / {len(item.get('images') or [])} 图")
        if chars >= 120:
            rep["ok"] = True
            break
    if not rep["ok"]:
        rep["steps"].append("连续 3 条正文都不足 120 字：正文选择器可能失效，或该站以图集/视频为主，请更新 body_selectors")
    return rep


def verify_all(limit=None):
    ids = active_site_ids()[:limit] if limit else active_site_ids()
    return [verify_site(sid) for sid in ids]


def figure_for(item, kind="timeline", data=None, title=""):
    """给某条素材配一张数据图（站点没图时的图文并茂主力）。"""
    if not figures.figures_available():
        return None
    return figures.render({"kind": kind, "data": data or [], "title": title},
                          name=f"{item.get('id', 'x')}-{kind}")


def status(quiet=False):
    cfg = load_config()
    sites = known_sites(cfg)
    info = {
        "sites": len(sites),
        "active": len(active_site_ids(cfg)),
        "blocked": [s["id"] for s in sites if s["tier"] == "skip" or s["blocked"]],
        "with_search_api": [s["id"] for s in sites if s["has_search"]],
        "transport": "requests" if net.HAS_REQUESTS else "urllib",
        "pil": figures.figures_available(),
        "library": store.stats(),
        "now": now_cn(),
    }
    if not quiet:
        print(f"站点 {info['sites']} 个（可用 {info['active']}，已排除 {len(info['blocked'])}）")
        print(f"检索接口：{', '.join(info['with_search_api']) or '无'}")
        print(f"传输层 {info['transport']}｜PIL 绘图 {'可用' if info['pil'] else '不可用'}")
        lib = info["library"]
        print(f"资料库：{lib['items']} 条（含正文 {lib['with_fulltext']}，仅元数据 {lib['metadata_only']}），"
              f"{lib['total_chars']} 字，{lib['images']} 图")
        if lib.get("by_source"):
            print("按来源：" + "、".join(f"{k} {v}" for k, v in list(lib["by_source"].items())[:8]))
    return info


if __name__ == "__main__":
    status()
