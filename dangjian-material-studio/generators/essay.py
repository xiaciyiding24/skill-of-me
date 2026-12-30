# -*- coding: utf-8 -*-
"""文章/讲稿：给出**带引注的写作骨架 + 事实核对表**，不给"看起来写完"的成稿。

为什么不出成稿：正式文章里最危险的不是写得平，而是把不存在的讲话、算错的周年、
张冠李戴的会议写进正文，而且读起来很顺。模型恰好擅长把不顺编成顺。所以这里的
分工是——**事实全部来自素材库和知识包，逐条带出处；论述性的话留白给使用者写**。
引证段落是原文摘句，一个字都不改；衔接句写成明确的填空，不用套话糊过去。
"""
import re

from core import knowledge as K
from core import store
from core import terms
from core.models import citation
from core.util import now_cn, slug, today_cn, truncate

from . import outline as OL

# 每种文体的节次与字数配比。ratio 只用来分配 target_words，不是硬指标。
KINDS = {
    "党课讲稿": {
        "desc": "书记或党员上台讲的一堂课，重在把道理讲透、把材料落地",
        "ratio": [0.12, 0.3, 0.32, 0.18, 0.08],
        "sections": [
            {"title": "开宗明义：这堂课讲什么、为什么现在讲",
             "prompts": ["用一句话交代选题缘由（结合本单位最近发生的具体事）",
                         "点明本次课要解决的一个认识问题，不要罗列三个以上"]},
            {"title": "历史脉络：这件事是怎么走过来的",
             "prompts": ["按时间讲 2-3 个关键节点，每个节点说清'当时面对什么问题、怎么决断的'",
                         "凡涉及周年、会议届次，照抄文末《事实核对表》的表述"]},
            {"title": "理论内核：核心判断和立场观点方法",
             "prompts": ["用素材原文里的判断句立论，随后用自己的话解释一遍",
                         "举一个本支部、本岗位的例子，说明这个判断落到手上是什么样"]},
            {"title": "实践要求：对照检查与具体动作",
             "prompts": ["列 2-3 条可检查的行动，写清责任人、时间、衡量标准",
                         "点一条最容易走形的风险，说清怎么防"]},
            {"title": "收尾", "prompts": ["回扣开头那个认识问题，给一句能记住的话"]},
        ],
    },
    "宣讲提纲": {
        "desc": "面向基层党员宣讲上级会议精神，重准确、重条理、可直接照纲讲",
        "ratio": [0.1, 0.35, 0.3, 0.15, 0.1],
        "sections": [
            {"title": "会议/文件基本信息", "prompts": ["什么会、什么时间、什么主题——照《事实核对表》写"]},
            {"title": "最主要的几个新提法", "prompts": ["逐条列出，每条先给原文再讲一句白话含义"]},
            {"title": "与我们这块工作的关系", "prompts": ["把新提法翻译成本单位的业务语言"]},
            {"title": "落实的抓手", "prompts": ["列具体载体：主题党日、攻关项目、制度修订"]},
            {"title": "答疑准备", "prompts": ["预列党员最可能追问的 2 个问题及回答口径"]},
        ],
    },
    "评论员文章": {
        "desc": "报刊/内网评论，观点鲜明、篇幅紧凑",
        "ratio": [0.15, 0.45, 0.3, 0.1],
        "sections": [
            {"title": "由头", "prompts": ["从一件具体的事或一条最新部署切入"]},
            {"title": "立论与论证", "prompts": ["一个中心论点，两到三个分论点",
                          "每个分论点配一条素材原文作支撑，标出处"]},
            {"title": "辨析", "prompts": ["树一个真实的模糊认识，把它驳掉"]},
            {"title": "号召", "prompts": ["落到本单位的具体要求"]},
        ],
    },
    "学习体会": {
        "desc": "个人学习心得。**体会部分不代写**，只给材料和提纲",
        "ratio": [0.15, 0.35, 0.5],
        "sections": [
            {"title": "学了什么", "prompts": ["列出本次学习的篇目、会议、原文金句"]},
            {"title": "触动最大的三处", "prompts": ["逐条摘原文，写清'为什么这条击中我'的具体经历"]},
            {"title": "对照自己", "prompts": ["找一件具体的事做对照检查",
                          "写一个下一步真要改的动作，别写'进一步加强学习'"]},
        ],
        "no_ghostwrite": True,
    },
    "工作通讯": {
        "desc": "报道本支部的做法和成效，重事实、重细节",
        "ratio": [0.15, 0.25, 0.35, 0.25],
        "sections": [
            {"title": "导语", "prompts": ["一件事 + 一个变化，两三句话"]},
            {"title": "做法", "prompts": ["按流程写清怎么组织的，谁负责、多久一次"]},
            {"title": "成效与数字", "prompts": ["只填台账里查得到的数字，查不到就写定性表述"]},
            {"title": "党员的话", "prompts": ["引一句真实发言，注明是谁、什么场合说的"]},
        ],
    },
    "主题党日方案": {
        "desc": "一次活动的安排，可直接下发",
        "ratio": [0.1, 0.25, 0.4, 0.25],
        "sections": [
            {"title": "主题与目的", "prompts": ["一句话主题 + 要解决的一个问题"]},
            {"title": "时间地点参加范围", "prompts": ["写清谁必须到、谁可以到、请假怎么补"]},
            {"title": "流程安排", "prompts": ["按分钟排环节，每个环节标材料和负责人"]},
            {"title": "资料与记录", "prompts": ["签到表、影像、纪要、信息报送由谁做"]},
        ],
    },
}

_YEARISH = re.compile(r"(?:1[5-9]|20)\d{2}\s*年")
_NUMBERISH = re.compile(r"\d+(?:\.\d+)?\s*(?:%|亿|万|万人|个|次|名|项|条|人)")


def available_kinds():
    return {k: v["desc"] for k, v in KINDS.items()}


def _kw(topic, extra=""):
    return OL._keywords(topic, extra)


_CN_NUM = {1: "一", 2: "二", 3: "三", 4: "四", 5: "五", 6: "六", 7: "七", 8: "八", 9: "九",
           10: "十", 11: "十一", 12: "十二", 13: "十三", 14: "十四", 15: "十五",
           16: "十六", 17: "十七", 18: "十八", 19: "十九", 20: "二十"}


def _congress_hits(topic):
    """主题里点名的届次（数字 + "大"/"次"/"届"的显式写法）。

    只认显式届次。拿"党的/中国"这类泛词去扫全称，会把 20 届全捞进核对表，
    素材原文被 rows 截断整批挤掉——核对表越全，正文证据越少。
    """
    out = []
    for c in sorted(K.congresses(), key=lambda x: -(x.get("no") or 0)):
        cn = _CN_NUM.get(c.get("no"))
        if not cn:
            continue
        if (f"第{cn}次" in topic or f"第{cn}届" in topic
                or re.search(rf"(?<![一二三四五六七八九十\d]){cn}[大届]", topic)):
            out.append(c)
    return out


def _facts(topic, limit=12):
    """攒一份"这篇文章可能用到的事实"清单，每条都带出处和核实标记。

    只从知识包和素材库里取；取不到就不列。写作者照着这张表填年份、届次、提法，
    比让他凭印象敲键盘安全得多。
    """
    rows = []
    # 按名字挑条目要短词：kws 是长词优先的，前几位都是整句长短语，在党代会名/节点名
    # 里找不到子串，会把这些事实整批漏掉。
    names = OL.short_keys(topic)

    def add(claim, value, source, verify=False, url=""):
        if value and not any(r["value"] == value for r in rows):
            rows.append({"claim": claim, "value": value, "source": source,
                         "verify": bool(verify), "url": url})

    sp = K.spirit(topic)
    if sp:
        add("精神谱系表述", f"{sp.get('name','')}：{sp.get('formulation') or sp.get('note','')}",
            "内置知识包 spirits.json", sp.get("verify"))
    for c in _congress_hits(topic):
        opened = str(c.get("start") or c.get("end") or "")[:10]
        add("党代会", f"{c.get('name','')}（{opened}召开）" if opened
            else f"{c.get('name','')}（会期待核实）",
            "内置知识包 congresses.json", c.get("verify"))
    for reg in K.find_regulation(topic)[:4]:
        add("党内法规", f"《{reg.get('name','')}》（{reg.get('date','')}）",
            "内置知识包 regulations.json", reg.get("verify"))
    for ev in K.timeline_search(topic, limit=6):
        add("党史事件", f"{ev.get('date','')} {ev.get('title','')}", "内置知识包 timeline.json",
            ev.get("verify"))
    for node in K.calendar_nodes("fixed"):
        if any(k in str(node.get("name", "")) for k in names):
            ann = K.anniversary(node["event_year"]) if node.get("event_year") else None
            add("日历节点", f"{node.get('name','')}"
                           + (f"（{node['event_year']}年事件，{today_cn()[:4]}年是{ann}周年）" if ann else ""),
                "内置知识包 calendar.json", node.get("verify"))
    for iid, _score, row in store.search(topic, limit=limit, need_fulltext=True):
        item = store.get_item(iid) or {}
        if str(item.get("title", "")):
            add("素材原文", item.get("title"), f"{row.get('source_name','')} {row.get('published','')}",
                url=row.get("url"))
    return rows[:limit + 6]


def _split_length(kind, length):
    cfg = KINDS[kind]
    n = len(cfg["sections"])
    ratio = (cfg["ratio"] + [0] * n)[:n]
    total = sum(ratio) or 1
    return [max(40, int(length * r / total)) for r in ratio]


def _clean_length(length):
    """脏篇幅（负数、非数字）落回默认 1500：抬头那句"篇幅目标：N 字"是要印进文档的。"""
    try:
        n = int(length)
    except (TypeError, ValueError):
        return 1500
    return n if n > 0 else 1500


def build_essay(topic, kind="党课讲稿", audience="", length=1500, item_ids=None,
                max_items=6, title="", author="", org="", date="", notes=""):
    """组一份带引注的写作骨架。

    素材来源只有两个：素材库里已入库的文章（逐句摘录，标出处）和内置知识包
    （年份、届次、规范表述）。两者都给不出来的，写进 gaps 让使用者去补采，
    绝不由模型补。
    """
    kind = kind if kind in KINDS else "党课讲稿"
    cfg = KINDS[kind]
    length = _clean_length(length)
    evidence = OL.select_evidence(topic, item_ids=item_ids, max_items=max_items)
    kws = _kw(topic, " ".join(cfg_section_kw(cfg)))
    targets = _split_length(kind, length)

    used, out = [], []
    refs = []

    def ref_of(item):
        """参考资料编号必须全文唯一。每节各自从 1 开始编号，读者按 [1] 去找会找不到。"""
        c = citation(item)
        if c not in refs:
            refs.append(c)
        return refs.index(c) + 1

    for i, sec in enumerate(cfg["sections"]):
        skws = (_kw(sec["title"], " ".join(sec.get("prompts") or [])[:80]) + kws)[:60]
        quotes = []
        for it in evidence:
            for s in OL.pick_bullets(it, skws, n=1, avoid=used):
                if s in used or any(OL._near_dup(s, q["text"]) for q in quotes):
                    continue
                used.append(s)
                quotes.append({"text": s, "ref": ref_of(it), "source": it.get("source_name"),
                               "title": it.get("title"), "url": it.get("url"),
                               "published": it.get("published")})
                if len(quotes) >= 3:
                    break
            if len(quotes) >= 3:
                break
        lead = None
        for it in evidence:
            got = OL.pick_quote(it, skws, avoid=used)
            if got:
                got["ref"] = ref_of(it)
                used.append(got["text"])
                lead = got
                break
        out.append({"index": i + 1, "title": sec["title"], "role": cfg["desc"],
                    "target_words": targets[i], "prompts": sec["prompts"],
                    "quotes": quotes, "lead_quote": lead})

    gaps = []
    empty = [s["title"] for s in out if not s["quotes"]]
    if empty:
        gaps.append(f"以下小节在素材库里摘不到可用原文，需要先补采再写："
                    f"{'、'.join(truncate(x, 24) for x in empty)}")
    if cfg.get("no_ghostwrite"):
        gaps.append("本文体（学习体会）的主观感受部分不代写：机器编出来的体会既过不了组织审核，"
                    "也把写的人架在火上。骨架里只给原文摘记和提问，正文请本人撰写。")
    facts = _facts(topic)
    unverifiable = [f for f in facts if f.get("verify")]
    if unverifiable:
        gaps.append(f"事实核对表里有 {len(unverifiable)} 条标记为待核实（知识包 verify=true），"
                    "写进正文前必须回查权威原文。")
    if not facts:
        gaps.append("知识包和素材库里都没匹配到相关事实条目——这篇稿子目前没有任何可引用的"
                    "年份、会议或提法，请先用采集功能补素材。")

    return {
        "topic": topic, "kind": kind, "audience": audience,
        "length": length, "title": title or f"关于{topic}的{kind}",
        "author": author, "org": org, "date": date or today_cn(),
        "notes": notes, "created_at": now_cn(), "mode": "extractive-skeleton",
        "sections": out, "facts": facts, "references": refs,
        "evidence": [OL._ev_row(it) for it in evidence],
        "gaps": gaps,
        "stats": {"sections": len(out), "quotes": len(used), "facts": len(facts),
                  "references": len(refs),
                  "quoted_words": sum(len(q["text"]) for s in out for q in s["quotes"])},
    }


def cfg_section_kw(cfg):
    out = []
    for s in cfg["sections"]:
        out += [x for x in re.split(r"[、，,。：:；;（）()\s]+", s["title"] + " " +
                                    " ".join(s.get("prompts") or [])) if len(x) >= 2]
    return out[:24]


def check(text, strict=True):
    """对成稿做规范表述检查。strict=True 时 error 级问题直接抛，不允许出稿。"""
    issues = terms.check_text(text, include_warn=True)
    rep = terms.report_text(text, title="文章文风检查")
    if strict:
        terms.check_or_raise(text, autofix=True)
    return {"issues": issues, "report": rep,
            "words": len(re.sub(r"\s", "", text or "")),
            "forbidden_reminder": terms.forbidden()}


def save(essay, rid=None):
    return store.save_record("essay", dict(essay, id=rid or "", title=essay.get("title", "")))


def load(rid):
    return store.get_record("essay", rid)


def _by_line(e):
    L = [f"# {e.get('title','')}", ""]
    if e.get("kind") == "主题党日方案":
        L.append(f"> 文体：{e['kind']}｜适用：一次活动的安排稿")
    else:
        L.append(f"> 文体：{e['kind']}（{KINDS.get(e['kind'],{}).get('desc','')}）")
    head = [x for x in [e.get("org"), e.get("author"), e.get("date"), e.get("audience")] if x]
    if head:
        L.append("> " + "｜".join(head))
    L += [f"> 篇幅目标：{e.get('length')} 字。本骨架的引证句全部是素材原文、未作改写；"
          "标 `【本人撰写】` 的部分需要你自己写，工具不代拟。", ""]

    L += ["## 正文骨架", ""]
    for s in e["sections"]:
        L.append(f"### {s['index']}、{s['title']}")
        L.append("")
        L.append(f"*目标字数：约 {s['target_words']} 字*")
        L.append("")
        lq = s.get("lead_quote")
        if lq:
            L.append(f"> 可用引文：{lq['text']} ^[{lq.get('ref','')}]")
            L.append(f"> —— {lq.get('cite','')}")
            L.append("")
        for q in s["quotes"]:
            L.append(f"- 原文摘记：{q['text']} ^[{q['ref']}]")
            L.append(f"  （{q.get('title','')}｜{q.get('source','')}｜{q.get('published','')}）")
        if s["quotes"]:
            L.append("")
        L.append(f"【本人撰写】需要写清：")
        for p in s["prompts"]:
            L.append(f"- {p}")
        L.append("")

    if e.get("notes"):
        L += ["## 写作提示", "", e["notes"], ""]

    if e.get("facts"):
        L += ["## 事实核对表", "",
              "> 正文里出现的年份、届次、周年、法规名、规范提法，一律从这张表抄。"
              "表里没有的，先补素材再写，不要凭印象。", ""]
        L += ["| 事项 | 可用表述 | 来源 | 需核实 |", "|---|---|---|---|"]
        for f in e["facts"]:
            L.append(f"| {f['claim']} | {truncate(f['value'], 90, '')} | {f['source']} | "
                     f"{'⚠ 是' if f.get('verify') else '否'} |")
        L.append("")

    if e.get("gaps"):
        L += ["## ⚠ 待补", ""] + [f"- {g}" for g in e["gaps"]] + [""]

    if e.get("references"):
        L += ["## 参考资料", ""]
        for i, r in enumerate(e["references"], 1):
            L.append(f"[{i}] {r}")
        L.append("")

    L += ["## 写作红线", ""]
    for x in terms.forbidden():
        L.append(f"- {x}")
    L += ["", "---", f"生成时间：{e.get('created_at','')}｜抽取式骨架，引证为原文，论述留白"]
    return L


def to_markdown(e):
    return "\n".join(_by_line(e))


def render(e, fmt="md", name=None):
    from core.util import OUTPUT_DIR, ensure_dirs
    ensure_dirs()
    stem = slug(name or e.get("topic") or "essay", 40)
    text = to_markdown(e)
    checked = terms.check_or_raise(text, autofix=True)
    path = OUTPUT_DIR / f"{stem}-{e.get('kind','文章')}-{today_cn()}.md"
    path.write_text(checked, encoding="utf-8", newline="\n")
    out = {"path": str(path), "engine": "markdown", "gaps": e.get("gaps") or [],
           "stats": e.get("stats"), "words": len(re.sub(r"\s", "", checked))}
    if fmt in ("docx", "word"):
        from . import docx_build
        got = docx_build.markdown_to_docx(
            checked, OUTPUT_DIR / f"{stem}-{e.get('kind')}-{today_cn()}.docx")
        out["docx"] = got or {"ok": False, "error": "未安装 python-docx，只给出 Markdown"}
    if fmt == "pdf":
        from . import pdf_build
        if out.get("docx", {}).get("path"):
            out["pdf"] = pdf_build.from_office(out["docx"]["path"],
                                               str(OUTPUT_DIR / f"{stem}-{today_cn()}.pdf"))
        else:
            out["pdf"] = {"ok": False, "error": "缺 python-docx，无法转 PDF"}
    return out
