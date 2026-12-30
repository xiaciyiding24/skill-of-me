# -*- coding: utf-8 -*-
"""把大纲摊平成"一页一张"的幻灯片计划。

单独抽一层的原因：HTML 兜底渲染器和 python-pptx 渲染器要看到完全相同的分页结果，
否则"没有 python-pptx 时出的课件"和"有时出的课件"页数、顺序都不一样，没法比对。
这一层只决定放什么、放几页；怎么画交给各渲染器。
"""
from core import figures
from core.util import truncate

KINDS = ("title", "toc", "section", "bullets", "quote", "figure", "video", "note", "refs", "closing")


def _cite(ev):
    who = ev.get("source") or "未署名来源"
    when = ev.get("published") or "无日期"
    return f"{who}｜{when}"


def plan(outline, bullets_per_slide=4, images_per_slide=1, add_gaps_slide=True):
    """outline -> slides。每页都带 footer（出处/页码），没有出处的要点不进正文页。"""
    slides = []
    topic = outline.get("topic", "")
    meta_bits = []
    if outline.get("audience"):
        meta_bits.append(f"学习对象：{outline['audience']}")
    if outline.get("duration_min"):
        meta_bits.append(f"建议时长：{outline['duration_min']} 分钟")
    meta_bits.append(f"证据材料 {len(outline.get('evidence_ids') or [])} 篇")

    cover = _cover_image(outline)
    slides.append({
        "kind": "title", "title": topic, "subtitle": "　".join(meta_bits),
        "footer": f"制作时间：{outline.get('created_at', '')[:10]}　材料来源见文末参考资料",
        "image": cover, "no": 1,
    })

    toc = [{"no": s.get("no"), "title": s.get("title"),
            "count": len(s.get("bullets") or [])} for s in outline.get("sections") or []
           if s.get("kind") != "video"]
    if toc:
        slides.append({"kind": "toc", "title": "目录", "items": toc,
                       "footer": "", "no": 2})

    for sec in outline.get("sections") or []:
        if sec.get("kind") == "video":
            for page in (sec.get("video_pages") or [{"title": sec.get("title", "延伸学习·视频"),
                                                     "cards": _video_cards(sec.get("videos") or [])}]):
                slides.append({"kind": "video", "title": page.get("title", "延伸学习·视频"),
                               "cards": page.get("cards") or [], "footer": _video_footer(outline),
                               "no": 0})
            continue

        slides.append({"kind": "section", "title": sec.get("title", ""),
                       "no_label": sec.get("no"), "footer": "", "no": 0})

        bullets = sec.get("bullets") or []
        for i in range(0, max(1, len(bullets)), bullets_per_slide):
            chunk = bullets[i:i + bullets_per_slide]
            if not chunk:
                continue
            slides.append({
                "kind": "bullets",
                "title": sec.get("title", ""),
                "part": f"（{i // bullets_per_slide + 1}）" if len(bullets) > bullets_per_slide else "",
                "items": [{"text": b["text"], "cite": _cite(b), "url": b.get("url", ""),
                           "id": b.get("id")} for b in chunk],
                "image": sec.get("image") if i == 0 and images_per_slide else None,
                "footer": _bullets_footer(chunk, sec),
                "no": 0,
            })

        for q in (sec.get("quotes") or [])[:1]:
            slides.append({"kind": "quote", "title": sec.get("title", ""), "text": q["text"],
                           "cite": q.get("cite", ""), "image": None,
                           "footer": "引文摘自原文，未作改写", "no": 0})

        if sec.get("figure"):
            slides.append({"kind": "figure", "title": sec.get("title", ""),
                           "spec": sec["figure"], "image": None,
                           "footer": "图示由素材/知识包中的数据生成，不含推测数字", "no": 0})

        if sec.get("image") and len(bullets) > bullets_per_slide:
            # 要点分了页，图片单独占一页放大，别挤在文字页里
            slides.append({"kind": "figure", "title": sec.get("title", ""),
                           "spec": None, "image": sec["image"],
                           "footer": f"配图来源：{sec['image'].get('from_title', '')}", "no": 0})

        if not bullets:
            slides.append({"kind": "note", "title": sec.get("title", ""),
                           "text": "本节在素材库中未找到可直接引用的原文。"
                                   "请补采材料后重新生成，或由备课人自行撰写并另行标注出处。",
                           "footer": "不编造内容是本材料的基本要求", "no": 0})

    if add_gaps_slide and outline.get("gaps"):
        slides.append({"kind": "note", "title": "使用本课件前请先补齐", "items": outline["gaps"],
                       "text": "", "footer": "以下事项由生成器如实报告，未作掩饰", "no": 0})

    if outline.get("image_errors"):
        slides.append({"kind": "note", "title": "配图抓取失败清单",
                       "items": [f"{e['title']}：{e['error']}" for e in outline["image_errors"][:12]],
                       "text": "", "footer": "缺图的页面已改用文字或数据图，不影响内容准确性", "no": 0})

    if outline.get("references"):
        for i in range(0, len(outline["references"]), 6):
            slides.append({"kind": "refs", "title": "参考资料",
                           "items": outline["references"][i:i + 6],
                           "part": f"（{i // 6 + 1}）" if len(outline["references"]) > 6 else "",
                           "footer": "全部材料均来自公开党媒网站，链接可直接核验", "no": 0})

    slides.append({"kind": "closing", "title": topic, "text": "谢谢观看",
                   "footer": f"材料由 dangjian-material-studio 于 {outline.get('created_at', '')[:16]} 生成",
                   "no": 0})

    for i, s in enumerate(slides, 1):
        s["no"] = i
        s["total"] = len(slides)
    return slides


def _cover_image(outline):
    for sec in outline.get("sections") or []:
        if sec.get("image"):
            return sec["image"]
    return None


def _video_cards(videos):
    out = []
    for v in videos:
        title = v.get("title") or ""
        out.append({
            "title": truncate(title, 40) if title and not title.startswith("VIDE") else "（未取到标题）",
            "url": v.get("url", ""), "column": v.get("column", ""),
            "site": v.get("site", ""), "published": v.get("published", ""),
            "reachable": v.get("reachable"), "cover": v.get("cover") or "",
        })
    return out


def _video_footer(outline):
    vids = (outline.get("videos") or {})
    bits = [f"链接采集时间：{(vids.get('at') or '')[:16]}"]
    if vids.get("verified"):
        bits.append("已回访确认可访问")
    else:
        bits.append("未回访，讲课前请点开确认")
    bits.append("扫码或点击链接观看，不下载、不转存")
    return "　".join(bits)


def _bullets_footer(chunk, sec):
    srcs = []
    for b in chunk:
        c = _cite(b)
        if c not in srcs:
            srcs.append(c)
    return "本页出处：" + "；".join(srcs[:3])


def stats(slides):
    from collections import Counter
    c = Counter(s["kind"] for s in slides)
    return {"slides": len(slides), "by_kind": dict(c),
            "with_image": sum(1 for s in slides if s.get("image")),
            # spec 在 render_figures 里会被清掉，所以成图数量要认 spec_rendered，
            # 否则图文并茂永远统计成 0，这个指标就白设了。
            "with_figure": sum(1 for s in slides if s.get("spec_rendered")),
            "with_source_image": sum(1 for s in slides
                                     if s.get("image") and not s.get("spec_rendered")),
            "figure_skipped": sum(1 for s in slides if s.get("figure_skipped")),
            "video_cards": sum(len(s.get("cards") or []) for s in slides if s["kind"] == "video"),
            "figures_available": figures.figures_available()}


def render_figures(slides, outline_topic=""):
    """把 spec 变成实际图片文件，就地写回 slide['image']。没有 PIL 就跳过并标注。"""
    done, skipped = [], []
    for idx, s in enumerate(slides):
        spec = s.get("spec")
        if not spec:
            continue
        try:
            path = figures.render(spec, name=f"{outline_topic or 'deck'}-{idx + 1}-{spec.get('kind')}")
        except Exception as e:
            path = None
            skipped.append({"slide": s.get("no"), "reason": f"{type(e).__name__}: {e}"})
        if path:
            s["image"] = {"local": str(path), "alt": spec.get("title", ""), "generated": True}
            s["spec_rendered"] = True
            done.append(str(path))
        else:
            s["figure_skipped"] = "未安装 Pillow，无法生成数据图" if not figures.figures_available() \
                else "数据不足，未生成图"
            skipped.append({"slide": s.get("no"), "reason": s["figure_skipped"]})
        s["spec"] = None
    return {"rendered": len(done), "paths": done, "skipped": skipped}
