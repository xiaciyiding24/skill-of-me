# -*- coding: utf-8 -*-
"""学习笔记生成。

体会部分不代写。原因很直接：学习笔记要本人署名、要在组织生活会上念，
机器编出来的"深刻认识到…"既过不了关，也把使用者架在火上。
所以这里做的是——把该抄的原文摘录准（带出处），把该想的题列清楚（提示到具体段落），
使用者填完就是一份能交的笔记。
传了 reflections 就原样收录并过术语检查；没传就留明确的待填空位。
"""
from core import knowledge as K, store, terms
from core.util import norm_ws, now_cn, today_cn, truncate

from . import outline as OL

_REFLECTION_PROMPTS = [
    "结合本节摘录，谈谈对本单位/本岗位最直接的启发是什么（不要写空话，落到一件具体的事）。",
    "对照要求，自己或本支部目前存在的差距在哪一条？举一个近期发生的具体例子。",
    "下一步打算怎么做？写出一条可检查的动作，并给出时间节点。",
]


def build_note(topic, learner="", org="", date="", item_ids=None, max_items=4,
               source_text="", meeting="", reflections=None, questions=None,
               actions=None, keywords=""):
    """topic 必填。source_text 是使用者自己粘的原文（优先于素材库检索结果）。"""
    if not str(topic or "").strip():
        raise ValueError("必须给 topic——没有主题就没法检索学习材料")
    evidence = []
    if item_ids:
        evidence = [it for it in (store.get_item(i) for i in item_ids) if it]
    if not evidence:
        hits = store.search(topic, limit=max_items * 2, need_fulltext=True)
        evidence = [store.get_item(i) for i, _s, _r in hits][:max_items]
        evidence = [e for e in evidence if e]

    kws = OL._keywords(topic, keywords)
    excerpts = []
    if source_text:
        for s in OL.sentences(norm_ws(source_text), lo=20, hi=180)[:8]:
            excerpts.append({"text": s, "source": "使用者提供的原文", "url": "",
                             "published": "", "id": ""})
    for it in evidence:
        for s in OL.pick_bullets(it, kws, n=3, avoid=[e["text"] for e in excerpts]):
            excerpts.append({"text": s, "source": it.get("origin") or it.get("source_name"),
                             "url": it.get("url", ""), "published": it.get("published", ""),
                             "id": it.get("id")})
    excerpts = excerpts[:12]

    concepts = _concepts(topic, keywords)
    used_ids = list(dict.fromkeys([e["id"] for e in excerpts if e["id"]] +
                                  [it.get("id") for it in evidence]))

    note = {
        "title": f"{topic}·学习笔记", "topic": topic,
        "learner": learner, "org": org,
        "date": date or today_cn(), "meeting": meeting,
        "excerpts": excerpts, "concepts": concepts,
        "evidence_ids": used_ids,
        "references": store.bibliography(used_ids),
        "reflections": reflections or [],
        "questions": questions or [],
        "actions": actions or [],
        "prompts": [] if reflections else _REFLECTION_PROMPTS,
        "created_at": now_cn(),
        "mode": "extractive",
    }
    note["gaps"] = _gaps(note)
    return note


def _concepts(topic, keywords="", limit=6):
    """从知识包里挑相关条目当"关键概念"。带 verify 标记的一律提示回查原文。

    取不到解释文字的条目直接丢掉——笔记里出现一个只有名字、正文空白的"概念"，
    比少列一条更糟。三个知识包的说法字段各不相同（formulation / note / text），
    早先统一按 summary 取，结果这一栏常年是空的。
    """
    kws = OL.short_keys(topic, keywords)
    out = []

    def add(name, text, kind, verify=False, note=""):
        name, text = str(name or "").strip(), str(text or "").strip()
        if name and text and not any(c["name"] == name for c in out):
            out.append({"name": name, "text": truncate(text, 160), "kind": kind,
                        "verify": bool(verify), "note": note})

    for s in K.spirits():
        if any(k in str(s.get("name", "")) + str(s.get("formulation", "")) for k in kws):
            add(s.get("name"), s.get("formulation"), "精神谱系", s.get("verify"))
    for r in K.regulations():
        if any(k in str(r.get("name", "")) + str(r.get("abbr", "")) for k in kws):
            # 32 部法规里只有 7 部带了 note，其余用"类别/发布日期/通过会议"拼一句——
            # 这些字段都是知识包里的现成事实，比留一个空白条目强。
            desc = str(r.get("note") or "").strip() or \
                "｜".join(str(x) for x in (r.get("cat"), r.get("date")) if x)
            if r.get("adopted_by"):
                desc = (desc + "｜" if desc else "") + f"{r['adopted_by']}通过"
            add(r.get("name"), desc, "党内法规", r.get("verify"))
    for t in K.load("terms").get("canonical", []):
        # 只比术语名，不比那段长表述：规范表述动辄几十字，2 字短词撞进去的概率很高，
        # 挑回来的会是"看起来沾边其实无关"的条目。
        if any(k in str(t.get("term", "")) for k in kws):
            add(t.get("term"), t.get("text"), "规范术语",
                note="语序固定，不可调换、不可简称")
    return out[:limit]


def _gaps(n):
    g = []
    if not n["excerpts"]:
        g.append("没有摘到任何原文：素材库里可能还没有这个主题的材料。"
                 "先跑采集（collect_topic）或直接把原文粘进 source_text，不要凭空写笔记。")
    if not n["reflections"]:
        g.append("学习体会为空。这部分必须本人撰写——机器代写既不符合要求，"
                 "也容易写出与本人岗位无关的套话。已给出写作提示。")
    if not n["actions"]:
        g.append("未填写「下一步打算」。笔记要有可检查的落点，否则容易流于抄录。")
    if any(c.get("verify") for c in n["concepts"]):
        g.append("关键概念里有标记为待核实的条目（知识包 verify=true）："
                 "引用前请回查原文，不要直接照抄进笔记。")
    return g


def save(note, rid=None):
    return store.save_record("note", dict(note, id=rid or "", title=note.get("title", "")))


def load(rid):
    return store.get_record("note", rid)


def to_markdown(n):
    L = [f"# {n.get('title','')}", ""]
    rows = [("学习主题", n.get("topic")), ("学习人", n.get("learner")),
            ("所在支部", n.get("org")), ("学习时间", n.get("date"))]
    if n.get("meeting"):
        rows.append(("关联会议", n["meeting"]))
    for k, v in rows:
        L.append(f"- **{k}**：{v or '（待补）'}")
    L += ["", "## 一、原文摘记", "",
          "> 以下为逐句摘录，未作改写。每条均标注出处，可回溯核验。", ""]
    if not n.get("excerpts"):
        L.append("_（未摘到原文，见文末「待补」一节）_")
    for i, e in enumerate(n["excerpts"], 1):
        L.append(f"**{i}.** {e['text']}")
        bits = [x for x in [e.get("source"), e.get("published"), e.get("url")] if x]
        L.append(f"　　—— {'｜'.join(bits)}")
        L.append("")

    if n.get("concepts"):
        L += ["## 二、关键概念", ""]
        for c in n["concepts"]:
            flag = "　⚠待核实，引用前回查原文" if c.get("verify") else ""
            L.append(f"- **{c.get('name')}**（{c.get('kind')}）：{c.get('text')}{flag}")
        L.append("")

    L += ["## 三、学习体会", ""]
    if n.get("reflections"):
        for r in n["reflections"]:
            L.append(terms.check_or_raise(str(r), autofix=True))
            L.append("")
    else:
        L.append("_（本人撰写。以下提示按条作答，答完删除提示行。）_")
        L.append("")
        for i, p in enumerate(n.get("prompts") or [], 1):
            L.append(f"{i}. {p}")
            L.append("　　答：")
            L.append("")

    if n.get("questions"):
        L += ["## 四、疑问与待深入", ""] + [f"- {q}" for q in n["questions"]] + [""]
    if n.get("actions"):
        L += ["## 五、下一步打算", "", "| 动作 | 时间节点 | 可检查的标准 |", "|---|---|---|"]
        for a in n["actions"]:
            if isinstance(a, dict):
                L.append(f"| {a.get('action','')} | {a.get('due','')} | {a.get('check','')} |")
            else:
                L.append(f"| {a} |  |  |")
        L.append("")

    if n.get("gaps"):
        L += ["## ⚠ 待补", ""] + [f"- {g}" for g in n["gaps"]] + [""]
    if n.get("references"):
        L += ["## 参考资料", ""] + n["references"] + [""]
    L += ["---", f"生成时间：{n.get('created_at','')}｜抽取式整理，摘录均为原文"]
    return "\n".join(L)


def render(n, fmt="md", name=None):
    from core.util import OUTPUT_DIR, ensure_dirs, slug
    ensure_dirs()
    stem = slug(name or n.get("topic") or "note", 40)
    text = to_markdown(n)
    terms.check_or_raise(text, autofix=True)
    fell_back = False
    if fmt in ("docx", "word"):
        try:
            from docx import Document
        except ImportError:
            fell_back = True
        else:
            from .docx_build import _heading, _para, FONT
            doc = Document()
            for line in text.split("\n"):
                if line.startswith("# "):
                    _para(doc, line[2:], size=20, bold=True, font=FONT, space_after=12)
                elif line.startswith("## "):
                    _heading(doc, line[3:], 1)
                elif line.startswith("|"):
                    _para(doc, line.replace("|", " ").strip(), size=10.5, space_after=2)
                elif line.strip():
                    _para(doc, line, size=11.5, space_after=6, line=1.6)
            path = OUTPUT_DIR / f"{stem}-学习笔记-{today_cn()}.docx"
            doc.save(str(path))
            return {"path": str(path), "engine": "python-docx", "gaps": n.get("gaps") or []}
    path = OUTPUT_DIR / f"{stem}-学习笔记-{today_cn()}.md"
    path.write_text(text, encoding="utf-8", newline="\n")
    return {"path": str(path), "engine": "markdown",
            "note": "未安装 python-docx，已输出 Markdown" if fell_back else "",
            "gaps": n.get("gaps") or []}
