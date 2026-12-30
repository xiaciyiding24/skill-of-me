# -*- coding: utf-8 -*-
"""本地资料库（素材）与台账（笔记/纪要/日历/文章）。

落盘结构（全部 JSON，可整目录拷走、可 diff、可进版本库）：
    data/library/items/<id>.json     完整素材（正文+图片+出处）
    data/library/meta.json           轻量索引：id -> 标题/来源/日期/字数/是否有正文
    data/records/<type>/<id>.json    学习笔记、会议纪要、日历事项、文章稿件
    data/outputs/                    生成的 pptx/docx/pdf/html

写入一律走 util.atomic_write，避免中途断电留下半截 JSON 把整个库搞坏。
"""
import json
import sys
from pathlib import Path

from .models import (citation, is_thin, item_brief, looks_like_navigation,
                     merge_item, plausible_origin)
from .search import BM25
from .util import (DATA_DIR, ensure_dirs, item_id, now_cn, read_json, slug,
                   today_cn, truncate, write_json)

LIB = DATA_DIR / "library"
ITEMS = LIB / "items"
META_PATH = LIB / "meta.json"
RECORDS = DATA_DIR / "records"
RECORD_TYPES = ("note", "minutes", "calendar", "essay", "plan", "outline")


def _paths():
    ensure_dirs()
    ITEMS.mkdir(parents=True, exist_ok=True)
    RECORDS.mkdir(parents=True, exist_ok=True)
    for t in RECORD_TYPES:
        (RECORDS / t).mkdir(parents=True, exist_ok=True)


def _meta():
    return read_json(META_PATH, {}) or {}


def _save_meta(meta):
    write_json(META_PATH, meta)


def _meta_row(item):
    return {
        "title": item.get("title", ""),
        "source_id": item.get("source_id", ""),
        "source_name": item.get("source_name", ""),
        "column": item.get("column", ""),
        "category": item.get("category", ""),
        "kind": item.get("kind", ""),
        "published": item.get("published", ""),
        "url": item.get("url", ""),
        "chars": int(item.get("content_chars") or 0),
        "images": len(item.get("images") or []),
        "videos": len(item.get("videos") or []),
        "tags": item.get("tags") or [],
        "doc_no": item.get("doc_no", ""),
        "fingerprint": item.get("fingerprint", ""),
        "fetched_at": item.get("fetched_at", ""),
        "seen_count": int(item.get("seen_count") or 1),
    }


# ------------------------------------------------------------------ 素材写入
def save_item(item, quiet=False, replace=False):
    """保存一条素材，重复 url 时合并（保留正文更长的那条）。返回 (id, 动作)。

    replace=True 供维护程序用：repair 是要"改小"的（清空导航正文、去掉假出处），
    走合并逻辑时旧的那条字数更多反而被保留，修完等于没修。
    """
    _paths()
    if not item or not item.get("url"):
        raise ValueError("素材缺少 url，拒绝入库（避免生成不可溯源的材料）")
    iid = item.get("id") or item_id(item["url"])
    item = dict(item)
    item["id"] = iid
    path = ITEMS / f"{iid}.json"
    meta = _meta()
    action = "new"
    if path.is_file():
        old = read_json(path) or {}
        if not replace:
            item = merge_item(old, item)
            item["id"] = iid
        action = "updated" if item.get("content_chars") > int(old.get("content_chars") or 0) else "kept"
    write_json(path, item)
    meta[iid] = _meta_row(item)
    _save_meta(meta)
    _invalidate_index()
    if not quiet:
        print(f"入库 {action}: {item_brief(item)}")
    return iid, action


def save_items(items):
    _paths()
    counts = {"new": 0, "updated": 0, "kept": 0, "failed": 0}
    ids = []
    for it in items or []:
        try:
            iid, act = save_item(it, quiet=True)
            counts[act] = counts.get(act, 0) + 1
            ids.append(iid)
        except Exception as e:
            counts["failed"] += 1
            print(f"  ! 入库失败 {truncate(it.get('url', '') if it else '', 50)}: {e}", file=sys.stderr)
    return {"saved": len(ids), "ids": ids, **counts}


def get_item(iid):
    return read_json(ITEMS / f"{iid}.json")


def get_item_by_url(url):
    return get_item(item_id(url))


def list_items(source_id="", category="", kind="", min_chars=0, has_image=None,
               since="", limit=100):
    meta = _meta()
    rows = []
    for iid, row in meta.items():
        if source_id and row.get("source_id") != source_id:
            continue
        if category and row.get("category") != category:
            continue
        if kind and row.get("kind") != kind:
            continue
        if int(row.get("chars") or 0) < min_chars:
            continue
        if has_image is not None and bool(row.get("images")) != bool(has_image):
            continue
        if since and str(row.get("published") or "") < since:
            continue
        rows.append(dict(row, id=iid))
    rows.sort(key=lambda r: (str(r.get("published") or ""), int(r.get("chars") or 0)), reverse=True)
    return rows[:limit]


def delete_item(iid):
    meta = _meta()
    path = ITEMS / f"{iid}.json"
    existed = path.is_file() or iid in meta
    if path.is_file():
        path.unlink()
    meta.pop(iid, None)
    _save_meta(meta)
    _invalidate_index()
    return existed


def _suspect_dates(row, today):
    d = row.get("published") or ""
    return bool(d) and not ("1990-01-01" <= d <= today)


def repair_dates(today=""):
    """把库里明显不可能的发布日期改掉，只用 URL 里的日期，不重新联网。

    旧版 extract_date 会拿整页文本扫日期，党史文章正文里的"1927年4月5日"
    会被当成发布日期——日期一错，按时间排序的材料和日历全乱。党媒文章页
    URL 几乎都带 /2026-02-24/ 这样的路径段，够用来纠正。
    """
    from .dom import date_from_url
    today = today or today_cn()
    meta = _meta()
    fixed, unfixable = [], []
    for iid, row in list(meta.items()):
        if not _suspect_dates(row, today):
            continue
        got = date_from_url(row.get("url") or "")
        if not got or not ("1990-01-01" <= got <= today):
            unfixable.append({"id": iid, "title": row.get("title"), "published": row.get("published"),
                              "url": row.get("url"), "action": "URL 里也读不出日期，已清空待人工核实"})
            got = ""
        item = get_item(iid)
        if item is None:
            continue
        item["published"] = got
        item.setdefault("extra", {})["date_repaired"] = {
            "was": row.get("published"), "now": got, "from": "url", "at": now_cn()}
        save_item(item, quiet=True, replace=True)
        fixed.append({"id": iid, "title": row.get("title"),
                      "was": row.get("published"), "now": got})
    return {"checked": len(meta), "repaired": len(fixed), "fixed": fixed, "unfixable": unfixable}


def repair_bodies():
    """把"整页是站点导航"的条目降为仅元数据，并清掉不像机构名的出处。

    这类条目多半是视频页/专题页：标题、日期、URL 都对，正文却是"首页 手机版 登录"。
    整条删掉会连带丢掉可放进课件的视频链接，所以只清正文、留线索；
    出处名（origin）冒标语的也一样清掉，让引注退回可信的站名。
    """
    meta = _meta()
    demoted, origins = [], []
    for iid, row in list(meta.items()):
        item = get_item(iid)
        if not item:
            continue
        changed = False
        if looks_like_navigation(item):
            item["content"] = ""
            item["paragraphs"] = []
            item["content_chars"] = 0
            item["para_count"] = 0
            item.setdefault("extra", {})["body_dropped"] = (
                "整页是站点导航，正文已清空（标题/日期/URL 保留，仍可当线索用）")
            demoted.append({"id": iid, "title": row.get("title")})
            changed = True
        if item.get("origin") and not plausible_origin(item["origin"]):
            origins.append({"id": iid, "was": truncate(item["origin"], 40)})
            item["origin"] = ""
            changed = True
        if changed:
            save_item(item, quiet=True, replace=True)
    return {"checked": len(meta), "demoted": len(demoted), "bodies": demoted,
            "origin_cleared": len(origins), "origins": origins}


def stats():
    meta = _meta()
    rows = list(meta.values())
    by_source, by_cat = {}, {}
    for r in rows:
        key = r.get("source_name") or r.get("source_id") or "未知来源"
        by_source[key] = by_source.get(key, 0) + 1
        cat = r.get("category") or "未分类"
        by_cat[cat] = by_cat.get(cat, 0) + 1
    full = [r for r in rows if int(r.get("chars") or 0) >= 120]
    dates = sorted(r.get("published") for r in rows if r.get("published"))
    from .util import today_cn
    suspect = [r.get("id") for r in rows if _suspect_dates(r, today_cn())]
    return {
        "items": len(rows),
        "with_fulltext": len(full),
        "metadata_only": len(rows) - len(full),
        "total_chars": sum(int(r.get("chars") or 0) for r in rows),
        "images": sum(int(r.get("images") or 0) for r in rows),
        "videos": sum(int(r.get("videos") or 0) for r in rows),
        "by_source": dict(sorted(by_source.items(), key=lambda kv: -kv[1])),
        "by_category": dict(sorted(by_cat.items(), key=lambda kv: -kv[1])),
        "date_range": [dates[0], dates[-1]] if dates else [],
        "newest": dates[-1] if dates else "",
        "date_suspect": suspect,
        "records": {t: len(list((RECORDS / t).glob("*.json"))) for t in RECORD_TYPES} if RECORDS.is_dir() else {},
    }


def rebuild_index():
    """meta.json 丢了或手工改过文件后重建轻量索引。"""
    _paths()
    meta = {}
    for p in sorted(ITEMS.glob("*.json")):
        item = read_json(p)
        if item:
            meta[item.get("id") or p.stem] = _meta_row(item)
    _save_meta(meta)
    return len(meta)


# ------------------------------------------------------------------ 检索
def _corpus(query_scope="all"):
    """把库里的素材拼成检索语料。title/summary 权重更高，通过 weights 实现。"""
    meta = _meta()
    docs, weights = {}, {}
    for iid, row in meta.items():
        item = get_item(iid)
        if not item:
            continue
        head = f"{item.get('title', '')} {item.get('title', '')} {item.get('summary', '')} "
        body = item.get("content") or ""
        if query_scope == "fulltext" and is_thin(item):
            continue
        docs[iid] = head + body[:6000]
        weights[iid] = 1.0
        if not is_thin(item):
            weights[iid] *= 1.25
    return docs, weights


_INDEX_CACHE = {"built": False, "bm": None, "weights": {}}


def _invalidate_index():
    """写入/删除后必须让索引作废。

    同一次调用里"先入库再取材"是常态（本地知识库 ingest 完直接生成课件），
    而 BM25 索引是进程内缓存的——不作废的话新入库的那条永远检索不到，
    表现就是"明明导入了本地文档，课件里却没有"。
    """
    _INDEX_CACHE.update(built=False, bm=None, weights={})


def _index(force=False):
    if _INDEX_CACHE["built"] and not force and _INDEX_CACHE["bm"] is not None:
        return _INDEX_CACHE["bm"]
    docs, weights = _corpus()
    bm = BM25(docs)
    _INDEX_CACHE.update(built=True, bm=bm, weights=weights)
    return bm


def search(query, limit=15, category="", source_id="", need_fulltext=False, refresh=False):
    """返回 [(id, score, row)]。need_fulltext=True 时过滤掉只有元数据的条目。"""
    if not str(query or "").strip():
        return []
    bm = _index(force=refresh)
    weights = dict(_INDEX_CACHE["weights"])
    ranked = bm.search(query, limit=max(limit * 4, 40), weights=weights)
    meta = _meta()
    out = []
    for iid, score in ranked:
        row = meta.get(iid)
        if not row:
            continue
        if category and row.get("category") != category:
            continue
        if source_id and row.get("source_id") != source_id:
            continue
        if need_fulltext and int(row.get("chars") or 0) < 120:
            continue
        out.append((iid, round(score, 3), row))
        if len(out) >= limit:
            break
    return out


def search_snippets(query, limit=8, window=180):
    """检索并给出命中位置的上下文，供写材料时直接引用。"""
    hits = search(query, limit=limit, need_fulltext=True)
    out = []
    for iid, score, row in hits:
        item = get_item(iid) or {}
        content = item.get("content") or ""
        q = str(query).strip()
        pos = content.find(q[:4]) if q else -1
        if pos < 0:
            snippet = truncate(content, window)
        else:
            start = max(0, pos - 40)
            snippet = content[start:start + window]
        out.append({"id": iid, "score": score, "title": row.get("title"),
                    "source": row.get("source_name"), "published": row.get("published"),
                    "url": row.get("url"), "snippet": snippet,
                    "chars": row.get("chars"), "images": row.get("images")})
    return out


def export_library(fmt="json", category="", source_id=""):
    """导出整个库（或筛选子集）成一个 JSON/JSONL/CSV 文件路径。"""
    _paths()
    rows = list_items(source_id=source_id, category=category, limit=100000)
    from .util import OUTPUT_DIR
    stamp = now_cn()[:10]
    if fmt == "jsonl":
        path = OUTPUT_DIR / f"library_{stamp}.jsonl"
        with path.open("w", encoding="utf-8", newline="\n") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        return str(path), len(rows)
    if fmt == "csv":
        import csv
        path = OUTPUT_DIR / f"library_{stamp}.csv"
        cols = ["id", "title", "source_name", "column", "category", "kind", "published",
                "chars", "images", "videos", "url"]
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow({**r, "id": r.get("id", "")})
        return str(path), len(rows)
    items = [get_item(r["id"]) for r in rows]
    path = OUTPUT_DIR / f"library_{stamp}.json"
    write_json(path, [i for i in items if i])
    return str(path), len([i for i in items if i])


def bibliography(ids):
    """给定素材 id 列表，产出文末参考资料清单（写材料必附）。"""
    out = []
    for iid in ids or []:
        item = get_item(iid) if isinstance(iid, str) else iid
        if item:
            out.append(citation(item, prefix=f"{len(out) + 1}. "))
    return out


# ------------------------------------------------------------------ 台账
def save_record(rtype, payload):
    if rtype not in RECORD_TYPES:
        raise ValueError(f"未知台账类型 {rtype}，可选：{', '.join(RECORD_TYPES)}")
    _paths()
    rid = payload.get("id") or f"{rtype}-{slug(payload.get('title', 'untitled'), 24)}-{item_id(json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str))[:6]}"
    path = RECORDS / rtype / f"{rid}.json"
    row = dict(payload)
    row["id"] = rid
    row.setdefault("created_at", now_cn())
    row["updated_at"] = now_cn()
    if path.is_file():
        old = read_json(path) or {}
        row["created_at"] = old.get("created_at", row["created_at"])
        row["revision"] = int(old.get("revision") or 1) + 1
    write_json(path, row)
    return rid, str(path)


def get_record(rtype, rid):
    return read_json(RECORDS / rtype / f"{rid}.json")


def list_records(rtype, limit=100, since=""):
    out = []
    for p in sorted((RECORDS / rtype).glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        row = read_json(p) or {}
        if since and str(row.get("date") or row.get("updated_at") or "") < since:
            continue
        out.append(row)
        if len(out) >= limit:
            break
    return out


def find_records(rtype, keyword):
    hits = []
    for row in list_records(rtype, limit=500):
        hay = json.dumps(row, ensure_ascii=False)
        if keyword and keyword in hay:
            hits.append(row)
    return hits


def reset_cache():
    _INDEX_CACHE.update(built=False, bm=None, weights={})
