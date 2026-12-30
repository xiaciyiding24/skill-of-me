# -*- coding: utf-8 -*-
"""装完先跑这个：把大纲→页面规划→四种成品→笔记/纪要/日历/文章走一遍。

不联网（不抓站点、不取视频），只用库里已有的素材和内置知识包，所以它检验的是
"这台机器上的引擎和代码通不通"，而不是"网上有没有资料"。

    py scripts/smoke.py            # 全跑
    py scripts/smoke.py --no-pdf   # 跳过 PDF（要调 Word/PowerPoint 或无头浏览器，慢）

退出码 0 = 每一步都出东西了；非 0 = 有步骤失败，最后一行会列出是哪几步。
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import figures, knowledge as K, store, tencent_meet  # noqa: E402
from generators import calendar as CAL  # noqa: E402
from generators import deck, deck_html, docx_build, essay, minutes  # noqa: E402
from generators import notes, outline, pdf_build, pptx_build  # noqa: E402

TOPIC = "理论学习"
SKIP_PDF = "--no-pdf" in sys.argv
report = {}


def step(name, fn):
    t0 = time.time()
    try:
        out = fn() or {}
        report[name] = {"ok": True, "sec": round(time.time() - t0, 2), "out": out}
        print(f"[ok] {name} {round(time.time() - t0, 2)}s "
              f"-> {json.dumps(out, ensure_ascii=False, default=str)[:300]}")
    except Exception as e:  # noqa: BLE001 —— 冒烟要一次看全所有问题，不能第一个就停
        report[name] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        print(f"[FAIL] {name}: {type(e).__name__}: {e}")
    return report[name]


OUTLINE = {}
SL = []


def grab():
    global SL
    o = outline.build_outline(TOPIC, audience="机关全体党员", duration_min=45, max_items=6)
    rid, _path = outline.save(o)
    OUTLINE.update(o=o, id=rid)
    SL = deck.plan(o)
    deck.render_figures(SL, TOPIC)
    return {"outline_id": rid, "sections": len(o["sections"]),
            "slides": len(SL), "blueprint": o.get("blueprint"), "by_kind": deck.stats(SL)}


def render_one(kind):
    o, name = OUTLINE["o"], "smoke"
    if kind == "html":
        p, d, c = deck_html.render(SL, o, name=name)
        return {"html": p, "dir": d, "assets": c}
    if kind == "pptx":
        r = pptx_build.render(SL, o, name=name)
        return r if isinstance(r, dict) else {"path": str(r)}
    r = docx_build.render(o, name=name)
    return r if isinstance(r, dict) else {"path": str(r)}


def to_pdf(source_key, fn):
    if SKIP_PDF:
        return {"skipped": "--no-pdf"}
    out = (report.get(source_key) or {}).get("out") or {}
    src = out.get("path") or out.get("html")
    if not src:
        raise RuntimeError(f"没有 {source_key} 成品可转")
    r = fn(src)
    if not r.get("ok"):
        raise RuntimeError(f"PDF 未产出：{r.get('error')}")
    return r


def illustrated():
    """图文并茂是硬要求：既要有抓来的原文配图，也要有生成的数据图。

    只在素材库非空时卡这一条。原文配图来自抓来的素材，数据图要两行以上才画得出来，
    刚装好的机器两样都没有——这时把缺图判成失败，等于把"还没有料"报成"引擎坏了"。
    空库状态下图链路另有 figures_pipeline 专门自检，素材库非空则严格校验。
    """
    st = deck.stats(SL)
    items = ((report.get("库与引擎") or {}).get("out") or {}).get("items") or 0
    bad = [f"{k} 没出成品：{(report.get(k) or {}).get('error')}"
           for k in ("html", "pptx", "docx") if not (report.get(k) or {}).get("ok")]
    if not items:
        if bad:
            raise RuntimeError("；".join(bad))
        return dict(st, skipped="素材库为空，原文配图与数据图未校验：跑 collect 采料后重跑本脚本")
    if not st["with_figure"]:
        bad.append("没有生成任何数据图")
    if not st["with_image"]:
        bad.append("没有任何配图")
    if not st["with_source_image"]:
        bad.append(f"库里有 {items} 篇素材，却一张原文配图都没用上")
    ppt = (report.get("pptx") or {}).get("out") or {}
    if ppt.get("missing_images"):
        bad.append(f"pptx 有缺图：{ppt['missing_images']}")
    doc = (report.get("docx") or {}).get("out") or {}
    if not doc.get("images"):
        bad.append("docx 里一张图都没有")
    if bad:
        raise RuntimeError("；".join(bad))
    return st



def figures_pipeline():
    """不依赖素材库的图链路自检：拿知识包里数出来的分布画一张数据图。

    素材库为空的那台机器上，"能不能出图"只能这样验；Pillow 没装时按正常降级放行，
    因为技能本就约定图回落成文字。
    """
    if not figures.figures_available():
        return {"skipped": "未安装 Pillow：数据图回落成文字，属正常降级"}
    by = {}
    for r in K.regulations():
        cat = str(r.get("cat") or "未分类")
        by[cat] = by.get(cat, 0) + 1
    title, unit = "知识包·法规类别分布", "部"
    if not by:
        # 知识包未导入时用素材库来源分布顶上；库也是空的就画占位条——
        # 这一步验的是"图链路本身通不通"，数据从哪来不重要。
        for src, n in ((store.stats().get("by_source") or {}).items()):
            by[str(src)] = int(n or 0)
        title, unit = "素材库·来源分布", "条"
    if not by:
        by = {"（空库占位）": 0}
        title, unit = "图链路自检（空库占位）", "条"
    data = sorted(by.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
    spec = {"kind": "bar", "data": [[k, v] for k, v in data], "unit": unit,
            "title": title}
    path = figures.render(spec, name="smoke-图链路")
    if not path or not Path(path).is_file():
        raise RuntimeError(f"装了 Pillow 却一张图都没生成：{path}")
    return {"png": str(path), "bytes": Path(path).stat().st_size, "bars": len(data)}


def mk_note():
    n = notes.build_note(TOPIC, learner="张三", org="机关第一党支部", max_items=4)
    rid, _p = notes.save(n)
    r = notes.render(n, fmt="md")
    return {"id": rid, "path": r["path"], "excerpts": len(n.get("excerpts") or []),
            "concepts": len(n.get("concepts") or []), "gaps": n.get("gaps")}


def mk_minutes():
    mt = tencent_meet.manual_meeting(subject="支部委员会研究主题党日方案", date="2026-10-09",
                                     host="张三", attendees=["张三", "李四", "王五"])
    script = ("张三：今天主要研究十月份支部学习日怎么安排。第一，决定围绕理论学习开展一次专题学习。"
              "第二，由李四负责准备课件，十月十日前完成。"
              "王五：建议加上重温入党誓词环节，地点放在党员活动室。"
              "张三：可以，这一项就这么定。李四你先把课件做出来，下次支委会审议。")
    m = minutes.build_minutes(mt, transcript=script, recorder="张三")
    rid, _p = minutes.save(m)
    r = minutes.render(m, fmt="md")
    return {"id": rid, "path": r["path"], "decisions": len(m.get("decisions") or []),
            "actions": len(m.get("actions") or []), "gaps": m.get("gaps")}


def mk_calendar():
    c = CAL.build_calendar(2026, months=[7, 10], org="机关第一党支部", with_materials=True)
    rid, _p = CAL.save(c)
    r = CAL.render(c, fmt="both")
    return {"id": rid, "md": r["path"], "ics": (r.get("ics") or {}).get("path"),
            "stats": c["stats"], "gaps": c["gaps"]}


def mk_essay():
    e = essay.build_essay(TOPIC, kind="党课讲稿", audience="机关全体党员",
                          length=1800, author="张三")
    rid, _p = essay.save(e)
    r = essay.render(e, fmt="md")
    return {"id": rid, "path": r["path"], "stats": e["stats"], "gaps": e["gaps"]}


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print(f"数据目录：{store.DATA_DIR}")
    step("库与引擎", lambda: {"items": store.stats().get("items"),
                              "pdf": pdf_build.engines()})
    step("图链路", figures_pipeline)
    if not step("outline+plan", grab)["ok"]:
        print("大纲都建不出来，后面不跑了")
        return 1
    o = OUTLINE["o"]
    if o.get("sections"):
        for kind in ("html", "pptx", "docx"):
            step(kind, lambda k=kind: render_one(k))
        step("图文并茂", illustrated)
        step("pdf.office", lambda: to_pdf("docx", pdf_build.from_office))
        step("pdf.html", lambda: to_pdf("html", pdf_build.from_html))
    for name, fn in (("notes", mk_note), ("minutes", mk_minutes),
                     ("calendar", mk_calendar), ("essay", mk_essay)):
        step(name, fn)
    fails = {k: v for k, v in report.items() if not v["ok"]}
    print("\nSUMMARY " + json.dumps({k: v["ok"] for k, v in report.items()}, ensure_ascii=False))
    if fails:
        print("失败步骤：" + json.dumps(fails, ensure_ascii=False)[:1500])
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
