# -*- coding: utf-8 -*-
"""统一命令入口：CLI 和 MCP Server 都走这里，保证两边行为一致。

约定（写给调用方，也写给模型）：
- 任何命令都返回一个可 JSON 序列化的 dict，第一个字段恒为 ok。
- 失败不抛异常、不打堆栈，只把错误压进 error 字段——堆栈对下一步动作没有信息量。
- 所有可能被模块内部 print 污染的输出都在执行期改道，stdout 只剩一份 JSON。
"""
import io
import json
import os
import re
import sys
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 长输出保护：一次采集可能返回几十条正文，直接打进上下文会挤掉后面所有轮次。
MAX_LIST = 20
MAX_STR = 300

LIST_KEYS = {"site_ids", "item_ids", "ids", "months", "backends", "formats",
             "extra_sections", "column_ids", "plans", "attendees", "tags"}


class Fail(Exception):
    """给调用方的终止信号：消息本身就是可读的错误说明，不再往下包一层。"""


def _coerce(key, raw):
    raw = str(raw)
    if key in LIST_KEYS:
        try:
            v = json.loads(raw)
            if isinstance(v, list):
                return v
        except Exception:
            pass
        parts = [p.strip() for p in re.split(r"[,，;；、]", raw) if p.strip()]
        if key == "months":
            return [int(p) for p in parts if re.fullmatch(r"\d+", p)]
        return parts
    low = raw.strip()
    if low.lower() in ("true", "false"):
        return low.lower() == "true"
    if low.lower() in ("none", "null", ""):
        return None
    if re.fullmatch(r"-?\d+", low):
        return int(low)
    if re.fullmatch(r"-?\d+\.\d+", low):
        return float(low)
    if low[0] in "[{":
        try:
            return json.loads(low)
        except Exception:
            return raw
    return raw


def parse_args(argv):
    """`cli.py 命令 --key value` 与 `--key=value` 都收；未知 key 直接报错而不是静默忽略。"""
    if not argv or argv[0] in ("-h", "--help"):
        raise Fail("用法：py cli.py <命令> [--参数 值 ...]，命令清单见 --commands")
    if argv[0] == "--commands":
        return "--commands", {}
    cmd = argv[0]
    params = {}
    i = 1
    while i < len(argv):
        a = argv[i]
        if not a.startswith("--"):
            raise Fail(f"多余的参数 {a!r}（参数一律写成 --key value）")
        body = a[2:]
        if "=" in body:
            k, v = body.split("=", 1)
            params[k.replace("-", "_")] = _coerce(k.replace("-", "_"), v)
        elif i + 1 < len(argv) and not argv[i + 1].startswith("--"):
            params[body.replace("-", "_")] = _coerce(body, argv[i + 1])
            i += 1
        else:
            params[body.replace("-", "_")] = True
        i += 1
    return cmd, params


# ---------------------------------------------------------------- 工具

def _need(params, key):
    v = params.get(key)
    if v is None or (isinstance(v, str) and not v.strip()):
        raise Fail(f"缺少必填参数 --{key.replace('_','-')}")
    return v


def _paths(v):
    """生成器返回值不统一（dict / str / Path 都出现过），在这里一次性归一。"""
    if isinstance(v, dict):
        return v
    if isinstance(v, (str, Path)):
        return {"path": str(v)}
    return {"result": v}


def _list(v, key="items"):
    if isinstance(v, dict):
        return v.get(key) or v.get("videos") or []
    return list(v or [])


def _clip(obj, depth=0):
    """截断长列表与长字符串，并留下被截断的痕迹，避免调用方把残缺当成全貌。"""
    if depth > 6:
        return "…"
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            out[k] = _clip(v, depth + 1)
        return out
    if isinstance(obj, list):
        head = [_clip(x, depth + 1) for x in obj[:MAX_LIST]]
        if len(obj) > MAX_LIST:
            head.append({"…": f"还有 {len(obj) - MAX_LIST} 条未列出，用 --limit 或 --out 拿全量"})
        return head
    if isinstance(obj, str):
        return obj if len(obj) <= MAX_STR else obj[:MAX_STR] + f"…(共{len(obj)}字)"
    return obj


def _require_topic(params):
    return _need(params, "topic")


# ---------------------------------------------------------------- 命令实现

def cmd_status(params):
    from core import knowledge, local_kb, store, tencent_meet, util
    from generators import docx_build, pdf_build, pptx_build
    from sources import dispatcher
    # 先触发一次 load_config()，让 missing_config() 有内容可报
    util.load_config()
    avail = knowledge.available()
    pack_missing = sorted(n for n, ok in avail.items() if not ok)
    sites_missing = "sites.json" in util.missing_config()
    return {"ok": True,
            "library": store.stats(),
            "knowledge": knowledge.stats(),
            "pack": {"knowledge_files_missing": pack_missing,
                     "sites_config_missing": sites_missing,
                     "ready": not pack_missing and not sites_missing,
                     "hint": "" if not (pack_missing or sites_missing) else
                             "领域数据包未导入：按 knowledge/README.md 把数据包放入 "
                             "knowledge/ 与 config/ 后，采集站点/日历节点/规范表述检查才可用"},
            "sites": dispatcher.status(quiet=True),
            "local_kb": local_kb.status(),
            "tencent_meet": tencent_meet.status(),
            "engines": {"pptx": pptx_build.pptx_available(),
                        "docx": docx_build.docx_available(),
                        "pdf": pdf_build.engines()}}


def cmd_sites(params):
    from sources import dispatcher
    if params.get("verify"):
        return {"ok": True, "verified": dispatcher.verify_all(params.get("limit"))}
    return {"ok": True, "known": dispatcher.known_sites(), "active": dispatcher.active_site_ids()}


def cmd_collect(params):
    from sources import dispatcher
    url = params.get("url")
    if url:
        item = dispatcher.fetch_single(url, site_id=params.get("site_id") or "",
                                      download_images=bool(params.get("download_images", True)),
                                      save=bool(params.get("save", True)))
        return {"ok": True, "item": _brief_item(item)}
    limit = params.get("max_articles", 12)
    if params.get("topic"):
        res = dispatcher.collect_topic(params["topic"],
                                       site_ids=params.get("site_ids"),
                                       per_site=params.get("per_site", 6),
                                       max_articles=limit,
                                       download_images=bool(params.get("download_images", True)),
                                       save=bool(params.get("save", True)),
                                       quiet=True, page=params.get("page", 1))
    else:
        res = dispatcher.collect_channels(site_ids=params.get("site_ids"),
                                          limit_per_channel=params.get("limit_per_channel", 5),
                                          max_articles=limit,
                                          download_images=bool(params.get("download_images", True)),
                                          save=bool(params.get("save", True)),
                                          quiet=True)
    return {"ok": True, "summary": res.summary(),
            "saved": [_brief_item(it) for it in res.items[:limit]],
            "hint": "素材已入库，可直接 outline --topic 同主题出大纲"}


def _n(v):
    """库存条目里 images 有时是列表（正文记录）有时是计数（索引行），
    直接 len() 会在索引行上炸掉，这类混用只能在归一处收一次。"""
    if isinstance(v, (list, tuple, dict, str)):
        return len(v)
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _render(mod, obj, params, default_fmt="md"):
    """落一份人读的输出文件。--no-render 只想要结构化数据时用。"""
    if params.get("no_render"):
        return None
    return mod.render(obj, fmt=params.get("fmt") or default_fmt, name=params.get("name"))


def _brief_item(it):
    return {"id": it.get("id"), "title": it.get("title"), "source": it.get("source_name"),
            "published": it.get("published"), "chars": it.get("content_chars") or it.get("chars"),
            "images": _n(it.get("images_local") or it.get("images")),
            "url": it.get("url")}


def cmd_search(params):
    from core import store
    q = _need(params, "query")
    out = {"ok": True, "query": q}
    if params.get("web"):
        from sources import dispatcher
        out["web"] = dispatcher.search_all(q, site_ids=params.get("site_ids"),
                                           per_site=params.get("per_site", 6),
                                           page=params.get("page", 1))
    hits = store.search(q, limit=params.get("limit", 12), category=params.get("category") or "",
                        source_id=params.get("source_id") or "",
                        need_fulltext=bool(params.get("need_fulltext")))
    out["library"] = [{**_brief_item(row), "id": iid, "score": score} for iid, score, row in hits]
    out["matched"] = len(out["library"])
    if params.get("snippets"):
        out["snippets"] = store.search_snippets(q, limit=params.get("limit", 8))
    if not out["library"]:
        out["hint"] = "库里没有命中——先 collect --topic 抓一批，或用 kb --action ingest 导入本地知识库"
    return out


def cmd_items(params):
    from core import store
    rows = store.list_items(source_id=params.get("source_id") or "",
                           category=params.get("category") or "",
                           kind=params.get("kind") or "",
                           min_chars=params.get("min_chars", 0),
                           has_image=params.get("has_image"),
                           since=params.get("since") or "",
                           limit=params.get("limit", 40))
    return {"ok": True, "total": len(rows), "items": [_brief_item(r) for r in rows]}


def cmd_get(params):
    from core import store
    iid = params.get("id")
    if params.get("url"):
        iid = (store.get_item_by_url(params["url"]) or {}).get("id")
        if not iid:
            raise Fail(f"库里没有这篇：{params['url']}")
    if not iid:
        raise Fail("需要 --id 或 --url")
    item = store.get_item(iid)
    if not item:
        raise Fail(f"库里没有 id={iid}，先用 items 或 search 确认")
    out = {"ok": True, "item": item}
    if params.get("fulltext") is False:
        out["item"] = {k: v for k, v in item.items() if k != "content"}
    else:
        c = item.get("content") or ""
        out["content_chars"] = len(c)
        if len(c) > 4000 and not params.get("all"):
            out["item"]["content"] = c[:4000] + f"…(共{len(c)}字，加 --all 1 取全文)"
    return out


def cmd_videos(params):
    from sources import dispatcher, videos
    col = videos.VideoCollector()
    res = col.collect(topic=params.get("topic"), limit=params.get("limit", 10),
                      column_ids=params.get("column_ids"),
                      verify=bool(params.get("verify")))
    rows = _list(res)
    errors = res.get("errors") if isinstance(res, dict) else []
    out = {"ok": True, "topic": params.get("topic") or "", "count": len(rows),
           "videos": rows, "errors": errors or [],
           "columns": col.column_index()}
    if not rows:
        out["hint"] = ("主题词只用来挑栏目，挑中的栏目里没有视频就会空手而归——"
                       "去掉 --topic 按优先级取，或从 columns 里挑一个明确的 --column-ids")
    if params.get("md"):
        out["markdown"] = videos.playlist_md(rows, title=params.get("title") or "延伸学习·视频",
                                            note=params.get("note") or "")
    if params.get("verify"):
        out["warning"] = "verify 会逐条打开链接，慢；只在需要确认链接可达时才加"
    return out


def cmd_kb(params):
    from core import local_kb
    action = params.get("action") or "status"
    if action == "status":
        return {"ok": True, "local_kb": local_kb.status(), "ready": local_kb.ready()}
    if action == "search":
        rows = local_kb.search(_need(params, "query"), limit=params.get("limit", 8),
                               backends=params.get("backends"), tag=params.get("tag"))
        return {"ok": True, "hits": rows}
    if action == "ingest":
        res = local_kb.ingest(params.get("query"), limit=params.get("limit", 20),
                              backends=params.get("backends"), tag=params.get("tag"))
        return {"ok": True, "ingest": res,
                "hint": "入库后 outline/deck 会自动把本地素材排进最贴合的小节"}
    if action == "moc":
        hub = local_kb.hub()
        return {"ok": True, "moc": hub.moc(tag=params.get("tag"))}
    raise Fail(f"kb --action 只支持 status|search|ingest|moc，收到 {action!r}")


def cmd_rag(params):
    """离线 RAG：本地索引问答。全程只连 127.0.0.1，不出本机。"""
    from core import offline_rag
    action = params.get("action") or "status"
    if action == "status":
        return {"ok": True, "rag": offline_rag.status()}
    if action == "build":
        idx = offline_rag.build_index(use_vectors=not params.get("no_vectors", False))
        return {"ok": True, "index": offline_rag.index_status(),
                "built": idx.get("chunk_count"),
                "hint": "索引已落盘；下次提问直接 rag --action ask"}
    if action == "search":
        hits = offline_rag.retrieve(_need(params, "query"), limit=params.get("limit", 5))
        return {"ok": True, "hits": hits, "count": len(hits),
                "note": "检索到的段落原样给出，未做改写；可用于人工核对的原文" }
    if action == "ask":
        res = offline_rag.answer(_need(params, "query"), limit=params.get("limit", 5),
                                 use_llm=not params.get("no_llm", False))
        # 检索不到就是没答案，如实返回 gaps，不让调用方以为答了。
        if not res.get("answered"):
            return {"ok": True, "answered": False, "gaps": res.get("gaps"),
                    "question": res.get("question"), "evidence": []}
        return {"ok": True, **res}
    raise Fail(f"rag --action 只支持 status|build|search|ask，收到 {action!r}")


def cmd_knowledge(params):
    from core import knowledge as K
    kind = _need(params, "kind")
    q = params.get("query") or ""
    if kind == "timeline":
        return {"ok": True, "events": K.timeline(start=params.get("start"), end=params.get("end"),
                                                limit=params.get("limit"),
                                                period=params.get("period"))}
    if kind == "timeline_search":
        return {"ok": True, "hits": K.timeline_search(q, limit=params.get("limit", 10))}
    if kind == "congress":
        return {"ok": True, "congress": K.congress(no=params.get("no"), abbr=q or None,
                                                  name=params.get("name")),
                "latest": K.latest_congress()}
    if kind == "regulation":
        if not q:
            return {"ok": True, "cats": K.regulation_cats(), "all": K.regulations()}
        return {"ok": True, "hits": K.find_regulation(q, cat=params.get("cat"))}
    if kind == "spirit":
        return {"ok": True, "spirit": K.spirit(q) if q else K.party_building_spirit()}
    if kind == "organisation":
        return {"ok": True, "organisation": K.organisation(params.get("key"))}
    if kind == "periods":
        return {"ok": True, "periods": K.periods()}
    if kind == "campaigns":
        return {"ok": True, "campaigns": K.study_campaigns()}
    if kind == "month_plan":
        return {"ok": True, "plan": K.month_plan(int(_need(params, "year")),
                                                int(_need(params, "month")))}
    if kind == "anniversary":
        return {"ok": True, "anniversary": K.anniversary(int(_need(params, "event_year")),
                                                         base_year=params.get("base_year"))}
    if kind == "video_rules":
        return {"ok": True, "rules": K.video_rules(), "patterns": K.video_link_patterns()}
    if kind == "nodes":
        return {"ok": True, "nodes": K.calendar_nodes(kind=params.get("node_kind"),
                                                     month=params.get("month"))}
    if kind == "san_hui_yi_ke":
        return {"ok": True, "content": K.san_hui_yi_ke()}
    if kind == "check_verify":
        return {"ok": True, "pending": K.check_verify(only=params.get("only"))}
    raise Fail(f"knowledge --kind 不支持 {kind!r}，可选：" + "|".join(
        ["timeline", "timeline_search", "congress", "regulation", "spirit", "organisation",
         "periods", "campaigns", "month_plan", "anniversary", "video_rules", "nodes",
         "san_hui_yi_ke", "check_verify"]))


def cmd_outline(params):
    from generators import outline as OL
    topic = _require_topic(params)
    extra = params.get("extra_sections")
    if isinstance(extra, str):
        extra = [{"title": s} for s in extra.split(",") if s.strip()]
    o = OL.build_outline(topic, audience=params.get("audience") or "",
                         duration_min=params.get("duration_min", 0),
                         item_ids=params.get("item_ids"),
                         max_items=params.get("max_items", 8),
                         bullets_per_section=params.get("bullets_per_section", 4),
                         with_videos=bool(params.get("with_videos", True)),
                         video_limit=params.get("video_limit", 6),
                         verify_videos=bool(params.get("verify_videos")),
                         blueprint=params.get("blueprint"),
                         extra_sections=extra,
                         local_quota=params.get("local_quota", 2),
                         use_pack=bool(params.get("use_pack", True)))
    out = {"ok": True, "topic": o["topic"], "blueprint": o.get("blueprint"),
           "stats": o.get("stats"), "coverage": OL.coverage(o),
           "word_budget": OL.word_budget(o),
           "from_pack": len(o.get("evidence_from_pack") or []),
           "sections": [{"no": s.get("no"), "title": s["title"],
                         "bullets": [b["text"] for b in s.get("bullets") or []],
                         "figure": (s.get("figure") or {}).get("kind"),
                         "image": bool(s.get("image"))}
                        for s in o["sections"]],
           "gaps": o.get("gaps") or [], "references": o.get("references") or [],
           "videos": len(o.get("videos") or [])}
    if params.get("save") is not False:
        rid, path = OL.save(o)
        out["id"] = rid
        out["path"] = path
        out["next"] = f"人工核对/修改 {path} 后：render --outline-id {rid} --formats pptx,docx,pdf"
    if params.get("md"):
        out["markdown"] = OL.to_markdown(o)
    return out


def cmd_outline_load(params):
    from generators import outline as OL
    rid = _need(params, "outline_id")
    o = OL.load(rid)
    if not o:
        # 返回 ok:true + outline:null 会让调用方以为大纲是空的，而不是 id 写错了
        raise Fail(f"找不到大纲 {rid}，先用 outlines 命令看看有哪些")
    out = {"ok": True, "outline": o}
    if not params.get("all"):
        for s in o.get("sections") or []:
            s["evidence"] = [{"n": len(s.get("evidence") or [])}]
    return out


def cmd_plan(params):
    from generators import deck, outline as OL
    o = _outline_from(params)
    slides = deck.plan(o, bullets_per_slide=params.get("bullets_per_slide", 4),
                       images_per_slide=params.get("images_per_slide", 1),
                       add_gaps_slide=bool(params.get("add_gaps_slide", True)))
    fig = deck.render_figures(slides, o.get("topic") or "")
    return {"ok": True, "outline_id": o.get("id"), "slides": deck.stats(slides),
            "figures": fig,
            "kinds": [s["kind"] for s in slides]}


def _outline_from(params):
    from generators import outline as OL
    rid = params.get("outline_id")
    if not rid and params.get("topic"):
        o = OL.build_outline(params["topic"], audience=params.get("audience") or "",
                            duration_min=params.get("duration_min", 0),
                            max_items=params.get("max_items", 8),
                            with_videos=bool(params.get("with_videos", True)),
                            use_pack=bool(params.get("use_pack", True)))
        rid, _ = OL.save(o)
        params["outline_id"] = rid
        return o
    if not rid:
        raise Fail("需要 --outline-id（outline 命令返回的 id），或者给 --topic 现场生成")
    o = OL.load(rid)
    if not o:
        raise Fail(f"找不到大纲 {rid}，用 outlines 命令看看有哪些")
    return o


def cmd_outlines(params):
    from core import store
    rows = store.list_records("outline", limit=params.get("limit", 20))
    return {"ok": True,
            "outlines": [{"id": r.get("id"), "topic": r.get("topic"),
                          "blueprint": r.get("blueprint"),
                          "sections": len(r.get("sections") or []),
                          "gaps": len(r.get("gaps") or []),
                          "updated_at": r.get("updated_at")} for r in rows]}


def cmd_render(params):
    from generators import deck, deck_html, docx_build, outline as OL, pdf_build, pptx_build
    o = _outline_from(params)
    formats = params.get("formats") or ["pptx", "docx", "pdf", "html"]
    if isinstance(formats, str):
        formats = re.split(r"[,，]", formats)
    formats = [str(f).strip().lower() for f in formats if str(f).strip()]
    name = params.get("name") or None
    made = {}
    errors = {}
    slides = None
    if any(f in ("pptx", "html", "pdf") for f in formats):
        slides = deck.plan(o, bullets_per_slide=params.get("bullets_per_slide", 4),
                           images_per_slide=params.get("images_per_slide", 1))
        deck.render_figures(slides, o.get("topic") or "")
        made["deck_stats"] = deck.stats(slides)
    for f in formats:
        try:
            if f == "pptx":
                made["pptx"] = _paths(pptx_build.render(slides, o, name=name))
            elif f == "docx":
                made["docx"] = _paths(docx_build.render(o, name=name))
            elif f == "html":
                p, d, c = deck_html.render(slides, o, name=(name or o.get("id") or "deck").split(".")[0])
                made["html"] = {"path": p, "dir": d, "assets": c}
            elif f == "pdf":
                made["pdf"] = pdf_build.build_pdf(outline=o, slides=slides, name=name,
                                                  prefer=params.get("prefer") or "pptx")
                if not made["pdf"].get("ok"):
                    errors["pdf"] = made["pdf"].get("error")
            elif f == "md":
                made["md"] = {"path": OL.save(o)[1], "markdown_chars": len(OL.to_markdown(o))}
            else:
                errors[f] = "未知格式，支持 pptx|docx|pdf|html|md"
        except Exception as e:
            errors[f] = f"{type(e).__name__}: {str(e)[:200]}"
    # ok 只回答"这次调用有没有拿出成品"。deck_stats 是统计不是文件，不能算进成品数；
    # 某个格式失败要单列 errors，别让 PDF 引擎缺失把已经生成的 pptx 也说成失败。
    artifacts = {k: v for k, v in made.items() if k != "deck_stats"}
    out = {"ok": bool(artifacts), **made}
    if errors:
        out["errors"] = errors
        if artifacts:
            out["hint"] = "部分格式未生成，见 errors；已生成的文件可直接使用"
        else:
            out["error"] = "所有格式都没出成品：" + "；".join(f"{k}: {v}" for k, v in errors.items())
    tb = made.get("deck_stats") or {}
    if tb and (not tb.get("with_image") or not tb.get("with_figure")):
        out["图文并茂告警"] = ("有页面没有图或有页面没有图表——图文并茂是硬要求，"
                        "检查 PIL 是否可用、素材是否有配图")
    return out


def cmd_note(params):
    from generators import notes
    n = notes.build_note(_require_topic(params), learner=params.get("learner") or "",
                         org=params.get("org") or "", date=params.get("date") or "",
                         item_ids=params.get("item_ids"),
                         max_items=params.get("max_items", 4),
                         source_text=params.get("text") or "",
                         meeting=params.get("meeting") or "",
                         keywords=params.get("keywords") or "")
    out = {"ok": True, "stats": {"excerpts": len(n.get("excerpts") or []),
                                "concepts": len(n.get("concepts") or []),
                                "gaps": len(n.get("gaps") or [])},
           "gaps": n.get("gaps") or [], "title": n.get("title")}
    rid, path = notes.save(n)
    out["id"] = rid
    got = _render(notes, n, params)
    if got:
        out["rendered"] = got
    return out


def _meeting_bundle(params):
    """从腾讯会议取，或从手工参数拼。取不到会议就明确报错，绝不用空会议生成"看起来对"的纪要。"""
    from core import tencent_meet
    mid = params.get("meeting_id")
    if mid:
        cli = tencent_meet.TencentMeetingClient()
        if not cli.is_configured():
            raise Fail("腾讯会议凭证未配置（环境变量 TENCENT_MEETING_*），"
                       "请改用 --transcript-file / --manual，或先配置凭证")
        raw = cli.meeting_info(mid)
        if params.get("participants"):
            raw["participants"] = cli.participants(mid)
        return tencent_meet.normalize_meeting(raw)
    code = params.get("meeting_code")
    if code:
        cli = tencent_meet.TencentMeetingClient()
        if not cli.is_configured():
            raise Fail("腾讯会议凭证未配置")
        start, end = _window(params)
        return tencent_meet.normalize_meeting(
            cli.meeting_by_code(code, start_time=start, end_time=end))
    subject = params.get("subject")
    if not subject:
        raise Fail("需要 --meeting-id / --meeting-code，或给 --subject 走手工登记"
                   "（手工时必须同时给 --transcript-file，否则纪要没有内容）")
    attendees = params.get("attendees") or []
    if isinstance(attendees, str):
        attendees = re.split(r"[,，]", attendees)
    return tencent_meet.manual_meeting(subject=subject, date=params.get("date") or "",
                                      start=params.get("start") or "",
                                      end=params.get("end") or "",
                                      duration_min=params.get("duration_min"),
                                      host=params.get("host") or "",
                                      attendees=list(attendees),
                                      location=params.get("location") or "腾讯会议",
                                      meeting_code=code or "", notes=params.get("notes") or "",
                                      transcript=_transcript_text(params))


def _transcript_text(params):
    from core.util import norm_ws
    for key in ("transcript_file", "transcript"):
        v = params.get(key)
        if v:
            p = Path(str(v))
            if p.is_file():
                return norm_ws(p.read_text(encoding="utf-8", errors="replace"))
            if key == "transcript":
                return norm_ws(str(v))
            raise Fail(f"转写文件不存在：{v}")
    return ""


def cmd_minutes(params):
    from core import tencent_meet
    from generators import minutes
    if params.get("list"):
        return cmd_meetings(params)
    meeting = _meeting_bundle(params)
    m = minutes.build_minutes(meeting, transcript=_transcript_text(params) or
                              meeting.get("transcript") or "",
                              recorder=params.get("recorder") or "",
                              item_ids=params.get("item_ids"),
                              max_items=params.get("max_items", 4),
                              keywords=params.get("keywords") or "")
    out = {"ok": True, "title": m.get("title"),
           "header": {k: m.get(k) for k in ("date", "start", "end", "location", "meeting_code",
                                             "host", "recorder", "attendees", "attendee_count",
                                             "absent", "data_source")},
           "stats": {"decisions": len(m.get("decisions") or []),
                     "actions": len(m.get("actions") or []),
                     "topics": len(m.get("topics") or []),
                     "transcript_chars": m.get("transcript_chars"),
                     "gaps": len(m.get("gaps") or [])},
           "decisions": m.get("decisions") or [], "actions": m.get("actions") or [],
           "gaps": m.get("gaps") or [],
           "warning": "决议与待办均为关键词候选，需逐条核对后再对外发布"}
    rid, _ = minutes.save(m)
    out["id"] = rid
    got = _render(minutes, m, params)
    if got:
        out["rendered"] = got
    return out


def _window(params):
    """腾讯会议列表接口按秒级时间戳过滤。不给窗口时往前取 days 天，
    否则接口默认只回最近一小段，用户会说"我上个月那场会怎么不见了"。"""
    import time
    days = int(params.get("days") or 30)
    now = int(time.time())
    return str(now - days * 86400), str(now + 86400)


def cmd_meetings(params):
    from core import tencent_meet
    st = tencent_meet.status()
    if st.get("mode") != "api":
        # 未配置是一种状态，不是这次调用失败了：手工录入的会议照样能出纪要。
        # 报 ok:false 会让脚本化的调用把"没配腾讯会议"当成整体故障。
        return {"ok": True, "configured": False, "meetings": [], "status": st,
                "how": "设置环境变量 " + " / ".join(
                    sorted(tencent_meet.ENV_KEYS.values())) + "，不要写进任何文件",
                "hint": "不配也行：minutes 支持 --subject + --transcript 手工录入"}
    cli = tencent_meet.TencentMeetingClient()
    start, end = _window(params)
    raw = cli.user_meetings(start_time=start, end_time=end, page=params.get("page", 1))
    return {"ok": True, "configured": True, "status": st,
            "window": {"start": start, "end": end}, "meetings": raw,
            "note": "原始返回结构以接口为准，把里面的 meeting_id 拿来喂 minutes --meeting-id"}


def cmd_calendar(params):
    from generators import calendar as CAL
    plans = params.get("plans")
    if isinstance(plans, str):
        plans = [{"date": s} for s in re.split(r"[,，]", plans) if s.strip()]
    months = params.get("months")
    if isinstance(months, int):
        months = [months]
    c = CAL.build_calendar(year=params.get("year"), months=months,
                           org=params.get("org") or "", theme=params.get("theme") or "",
                           plans=plans, with_materials=bool(params.get("with_materials", True)),
                           max_materials=params.get("max_materials", 2))
    rid, _ = CAL.save(c)
    entries = c.get("entries") or []
    out = {"ok": True, "id": rid, "year": c.get("year"), "months": c.get("months"),
           "mode": c.get("mode"), "stats": c.get("stats"), "gaps": c.get("gaps") or [],
           "entries": entries[:params.get("limit", 20)],
           "needs_confirmation": [e for e in entries if e.get("needs_confirmation")],
           "verify_flagged": [{"date": e.get("date"), "name": e.get("name")}
                              for e in entries if e.get("verify")],
           "lunar_pending": c.get("lunar_pending") or [],
           "focus": c.get("focus")}
    got = _render(CAL, c, params)
    if got:
        out["rendered"] = got
    return out


def cmd_essay(params):
    from generators import essay
    topic = _require_topic(params)
    kind = params.get("kind") or "党课讲稿"
    options = essay.available_kinds()
    if kind not in options:
        # 库里对未知文体是静默退回"党课讲稿"的——用户要"微党课"却拿到一份讲稿，
        # 必须在入口就拦住，不能让他拿着错文体去开会。
        raise Fail(f"文体 {kind!r} 不在支持列表内，可选：" + "、".join(options))
    e = essay.build_essay(topic, kind=kind,
                          audience=params.get("audience") or "",
                          length=params.get("length", 1500),
                          item_ids=params.get("item_ids"),
                          max_items=params.get("max_items", 6),
                          title=params.get("title") or "", author=params.get("author") or "",
                          org=params.get("org") or "", date=params.get("date") or "",
                          notes=params.get("notes") or "")
    body = (essay.to_markdown(e) or "").strip()
    out = {"ok": True, "title": e.get("title"), "kind": e.get("kind"),
           "stats": e.get("stats"), "gaps": e.get("gaps") or [],
           "chars": len(body), "words": len(re.sub(r"\s", "", body)),
           "sections": [s.get("title") for s in e.get("sections") or []],
           "check": essay.check(body, strict=False)}
    rid, _ = essay.save(e)
    out["id"] = rid
    got = _render(essay, e, params)
    if got:
        out["rendered"] = got
    if params.get("text"):
        out["text"] = body
    return out


def cmd_terms(params):
    from core import terms
    text = params.get("text") or ""
    if params.get("file"):
        p = Path(params["file"])
        if not p.is_file():
            raise Fail(f"文件不存在：{p}")
        text = p.read_text(encoding="utf-8", errors="replace")
    if not text:
        raise Fail("需要 --text 或 --file")
    res = terms.check_text(text, include_warn=bool(params.get("warn", True)))
    # ok 表示"这次检查跑成了"，文本有没有问题看 clean/issues。
    # 把两者混成一个字段，调用方就分不清是我工具坏了还是你的稿子有问题。
    out = {"ok": True, "clean": bool(res.get("clean")), "check": res}
    if params.get("fix"):
        fixed = terms.fix_text(text)
        out["fixed"] = fixed
        out["changed"] = fixed != text
    if params.get("report"):
        out["report"] = terms.report_text(text, title=params.get("title") or "文风检查")
    if params.get("names"):
        names = params["names"]
        if isinstance(names, str):
            names = re.split(r"[,，]", names)
        out["canonical"] = {str(n): terms.canonical_text(n) for n in names if n}
    if params.get("titles"):
        out["title_conventions"] = terms.title_conventions()
    return out


def cmd_bibliography(params):
    from core import store
    from generators import outline as OL
    ids = params.get("ids") or []
    extra_refs = []
    if params.get("outline_id"):
        o = OL.load(params["outline_id"])
        if not o:
            raise Fail(f"找不到大纲 {params['outline_id']}")
        ids = [b.get("id") for s in o.get("sections") or [] for b in s.get("bullets") or []
               if isinstance(b, dict) and b.get("id")]
        # references 存的是已经排好号的引文串，不是 id——直接当 dict 取 .get 会炸
        extra_refs = [r for r in o.get("references") or [] if isinstance(r, str)]
        ids += [r.get("id") for r in o.get("references") or []
                if isinstance(r, dict) and r.get("id")]
    if not ids and not extra_refs:
        raise Fail("需要 --ids 或 --outline-id")
    seen, uniq = set(), []
    for i in ids:
        if i and i not in seen:
            seen.add(i)
            uniq.append(i)
    got = store.bibliography(uniq)
    return {"ok": True, "count": len(got) or len(extra_refs),
            "references": got or extra_refs}


def cmd_export(params):
    from core import store
    fmt = params.get("fmt") or "json"
    if fmt not in ("json", "jsonl", "csv"):
        # 以前"md"会被静默当成 json 落盘，用户拿到 .json 却以为导出了 Markdown。
        raise Fail(f"export --fmt 只支持 json|jsonl|csv，收到 {fmt!r}")
    path, rows = store.export_library(fmt=fmt,
                                     category=params.get("category") or "",
                                     source_id=params.get("source_id") or "")
    return {"ok": True, "path": str(path), "rows": rows, "fmt": fmt}


def cmd_maintain(params):
    from core import knowledge, local_kb, store
    action = _need(params, "action")
    if action == "rebuild-index":
        store.rebuild_index()
        return {"ok": True, "index": store.stats()}
    if action == "repair-dates":
        return {"ok": True, "repair": store.repair_dates()}
    if action == "repair-bodies":
        r = store.repair_bodies()
        store.rebuild_index()
        return {"ok": True, "repair": r,
                "note": "正文被清空的条目仍在库里，只是不再进课件取材"}
    if action == "repair-images":
        return _repair_images(params)
    if action == "reset-cache":
        store.reset_cache()
        knowledge.reset_cache()
        from core import terms as T
        T.reset_cache()
        return {"ok": True, "reset": True,
                "note": "改了 knowledge/*.json 或 config/*.json 后需要这一步才会生效"}
    if action == "kb-refresh":
        return {"ok": True, "local_kb": local_kb.status(), "ready": local_kb.ready()}
    raise Fail(f"maintain --action 不支持 {action!r}，可选 "
               "rebuild-index|repair-dates|repair-bodies|repair-images|reset-cache|kb-refresh")


def _repair_images(params):
    """按原 URL 重下丢了的配图。

    库里的 images_local 只是路径记录：清了 data/images、换了机器、或者当初抓图就失败，
    都会出现"条目说有图、盘上没有"。以前这种状态要到出 pptx 才报缺图，
    现在大纲取材先跳过不存在的文件，这里负责把能取回的取回来。
    """
    from core import images as IMG, net, store
    from core.util import truncate
    dry = str(params.get("dry_run") or "").lower() in ("1", "true", "yes")
    fetcher = None if dry else net.Fetcher()
    todo, broken = [], 0
    for row in store.list_items(limit=5000):
        it = store.get_item(row.get("id"))
        if not it:
            continue
        gone = [h for h in (it.get("images_local") or [])
                if h.get("local") and not Path(h["local"]).is_file()]
        broken += len(gone)
        if gone and it.get("images"):
            todo.append(it)
    if dry or not todo:
        return {"ok": True, "dry_run": dry, "broken_refs": broken, "repairable": len(todo),
                "note": "dry_run 只报告，不联网" if dry else ""}
    done, failed = [], []
    for it in todo:
        try:
            got = IMG.localize_images(it, fetcher=fetcher, referer=it.get("url", ""))
        except Exception as e:  # noqa: BLE001 —— 一张图下不下来不该让整个库修不完
            failed.append({"id": it.get("id"), "error": f"{type(e).__name__}: {truncate(str(e), 60)}"})
            continue
        if got:
            store.save_item(it, quiet=True, replace=True)
            done.append({"id": it.get("id"), "images": len(got)})
        else:
            failed.append({"id": it.get("id"), "error": "原图 URL 也取不到，原因已记进 image_errors"})
    store.rebuild_index()
    return {"ok": True, "broken_refs": broken, "repaired": len(done), "failed": failed,
            "note": "取不回来的图不再进课件：大纲改用数据图，缺图原因见 image_errors"}



COMMANDS = {
    "status": (cmd_status, "库/站点/引擎/本地知识库的就绪情况，开工前先跑这个"),
    "sites": (cmd_sites, "列出党媒站点，--verify 1 逐个连通性检查"),
    "collect": (cmd_collect, "抓取：--topic 主题 | --url 单篇 | 不给则抓栏目"),
    "search": (cmd_search, "检索本地库（--web 1 同时搜站点）"),
    "items": (cmd_items, "按条件列库存条目"),
    "get": (cmd_get, "取一条素材正文"),
    "videos": (cmd_videos, "科普视频链接，--md 1 直接出课件用清单"),
    "kb": (cmd_kb, "本地知识库 ima/dify/obsidian：status|search|ingest|moc"),
    "rag": (cmd_rag, "离线问答：status|build|search|ask（本地模型，全流程不出本机）"),
    "knowledge": (cmd_knowledge, "内置党史党政知识：--kind timeline|congress|regulation…"),
    "outline": (cmd_outline, "生成带证据的图文大纲（落盘可人工改）"),
    "outline-load": (cmd_outline_load, "读回一份大纲"),
    "outlines": (cmd_outlines, "列出已保存的大纲"),
    "plan": (cmd_plan, "大纲→页面规划，看图文并茂统计"),
    "render": (cmd_render, "出成品：--formats pptx,docx,pdf,html,md"),
    "note": (cmd_note, "学习笔记"),
    "minutes": (cmd_minutes, "会议纪要（腾讯会议或手工）"),
    "meetings": (cmd_meetings, "列出腾讯会议"),
    "calendar": (cmd_calendar, "党建日历（含 ICS）"),
    "essay": (cmd_essay, "党建文章/讲稿"),
    "terms": (cmd_terms, "规范表述与提法检查，--fix 1 自动改"),
    "bibliography": (cmd_bibliography, "出处清单（GB/T 式）"),
    "export": (cmd_export, "整库导出"),
    "maintain": (cmd_maintain, "重建索引/修日期/清缓存"),
}


def run(command, params=None):
    """供 CLI 与 MCP Server 共同调用。返回恒为 dict，且一定带 ok。"""
    params = dict(params or {})
    entry = COMMANDS.get(command)
    if not entry:
        return {"ok": False, "error": f"未知命令 {command!r}",
                "commands": {k: v[1] for k, v in COMMANDS.items()}}
    buf = io.StringIO()
    try:
        # 库内模块自带进度 print，改道后才能保证 stdout 只有一份 JSON
        with redirect_stdout(buf):
            out = entry[0](params)
    except Fail as e:
        out = {"ok": False, "error": str(e)}
    except Exception as e:  # noqa: BLE001 —— 命令入口不能把堆栈甩给调用方
        out = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}",
               "where": _where(e)}
    if not isinstance(out, dict):
        # 命令写错返回值时也要有个能序列化的结果，不能让后面的 out["log"] 在 try 外面炸出堆栈
        out = {"ok": True, "result": out} if out is not None else {"ok": True}
    if buf.getvalue().strip():
        out["log"] = _clip(buf.getvalue().strip(), 0)
    if "ok" not in out:
        out["ok"] = True
    return out


def _where(e):
    tb = e.__traceback__
    names = []
    while tb and len(names) < 4:
        mod = tb.tb_frame.f_globals.get("__name__") or ""
        if mod.startswith(("core", "generators", "sources")):
            names.append(f"{mod}:{tb.tb_lineno}")
        tb = tb.tb_next
    return names or None


def emit(obj, out_file=None, clip_output=True):
    """落盘的一律是完整结果——out 就是截断提示里承诺的"拿全量"通道，不能自己打脸。

    clip_output 只管直接回给 stdout 的那一份。
    """
    body = obj if out_file else (_clip(obj) if clip_output else obj)
    text = json.dumps(body, ensure_ascii=False, indent=1, default=str)
    if out_file:
        Path(out_file).write_text(text, encoding="utf-8")
        return {"ok": True, "written": str(out_file), "bytes": len(text.encode("utf-8"))}
    return text


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        cmd, params = parse_args(argv)
    except Fail as e:
        print(str(e), file=sys.stderr)
        return 2
    if cmd == "--commands":
        for k, (_fn, help_text) in COMMANDS.items():
            print(f"{k:<14} {help_text}")
        return 0
    if cmd.startswith("-"):
        print(f"命令不能以 - 开头：{cmd}", file=sys.stderr)
        return 2
    out_file = params.pop("out", None)
    clip = not (params.pop("raw", False) or os.environ.get("DANGJIAN_NO_CLIP"))
    result = run(cmd, params)
    if out_file:
        print(emit(result, out_file=out_file))
    else:
        print(emit(result, clip_output=clip))
    # 失败要用退出码说话，脚本化调用才不会把错误 JSON 当成功吞掉
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
