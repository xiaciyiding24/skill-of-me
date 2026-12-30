"""《高性价比人生指南》本地知识库解析与检索。

纯 stdlib。把 book/*.md 解析成结构化条目、docs/*.md 解析成分节长文，
提供关键词检索、按节.条取条目、按证据等级/口径/性价比档筛选、统计，
以及长文的分节检索（search_docs）与按名取篇（get_doc / find_docs）。

条目结构（上游 book/*.md 原文）：

    ### 5. 把家里的食盐换成低钠盐（钾盐）
    <!-- 成本标签: 钱=少 时间=少 毅力=否 收益=中 口径=死亡率 -->
    - 成本：...
    - 说人话：...
    - 收益：...
    - 证据等级：A
    - 来源：...
    - 备注：...

性价比档按上游 index.html 的权重在本地合成：
    成本分 = COST_W.money[钱] + COST_W.time[时间] + COST_W.will[毅力]
    收益=大: 成本分==0 -> 极高, <=2 -> 高, 否则 一般
    收益=中: 成本分==0 -> 高,   否则 一般
    收益=小: 一律 一般
"""
from __future__ import annotations

import glob
import math
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BOOK_DIR = os.path.join(ROOT, "book")
DOCS_DIR = os.path.join(ROOT, "docs")

NAME = "how-to-live-better-guide"
VERSION = "1.3.0"          # 版本单一来源：plugin.json / _meta.json / SERVER 必须与它一致

COST_W = {
    "money": {"0": 0, "少": 1, "多": 2},
    "time": {"少": 0, "中": 1, "多": 2},
    "will": {"否": 0, "些": 1, "是": 2},
}
EVIDENCE_ORDER = {"A": 0, "B": 1, "C": 2}
RATIO_ORDER = {"极高": 0, "高": 1, "一般": 2}

LENS_VALUES = ("死亡率", "金钱", "时间", "自由")
# 正文里说"寿命/时间精力/金钱/人身自由"，标签里写"死亡率/时间/金钱/自由"，两套叫法都要认
LENS_ALIAS = {
    "死亡率": "死亡率", "死亡": "死亡率", "寿命": "死亡率", "活多久": "死亡率",
    "时间": "时间", "时间精力": "时间", "精力": "时间",
    "金钱": "金钱", "钱": "金钱", "花钱": "金钱",
    "自由": "自由", "人身自由": "自由", "法律": "自由", "犯法": "自由",
}
FILTER_DOMAINS = {
    "evidence": ("A", "B", "C"),
    "ratio": ("极高", "高", "一般"),
    "money": ("0", "少", "多"),
    "time": ("少", "中", "多"),
    "will": ("否", "些", "是"),
}

_HEAD = re.compile(r"^### (\d+)\.\s+(.*)$", re.M)
_LABEL = re.compile(r"<!--\s*成本标签:\s*(.*?)\s*-->")
_FIELD = re.compile(r"^-\s*(成本|说人话|收益|证据等级|来源|备注)：\s*(.*)$")
_CHAPTER_FILE = re.compile(r"^(\d+)-(.*)\.md$")
_CHAPTER_H1 = re.compile(r"^#\s+(\d+)\.\s+(.*)$", re.M)

FIELDS = ("成本", "说人话", "收益", "证据等级", "来源", "备注")


def _parse_label(text):
    out = {}
    for kv in text.split():
        if "=" in kv:
            k, v = kv.split("=", 1)
            out[k] = v
    return out


def _ratio(level, money, time, will):
    cs = COST_W["money"].get(money, 0) + COST_W["time"].get(time, 0) + COST_W["will"].get(will, 0)
    if level == "大":
        return "极高" if cs == 0 else ("高" if cs <= 2 else "一般")
    if level == "中":
        return "高" if cs == 0 else "一般"
    return "一般"


def _chapter_title(text, fallback):
    m = _CHAPTER_H1.search(text)
    return m.group(2).strip() if m else fallback


def load_items():
    """解析全部章节，返回条目列表。每条字段：
    chapter, chapter_title, item, title, ref(如 '1.5'),
    cost, plain, benefit, evidence, source, note,
    label{钱,时间,毅力,收益,口径}, ratio, file
    """
    items = []
    for path in sorted(glob.glob(os.path.join(BOOK_DIR, "*.md"))):
        base = os.path.basename(path)
        cm = _CHAPTER_FILE.match(base)
        ch_no = int(cm.group(1)) if cm else 0
        ch_fb = cm.group(2) if cm else base
        text = open(path, encoding="utf-8").read()
        ch_title = _chapter_title(text, ch_fb)

        heads = list(_HEAD.finditer(text))
        for idx, h in enumerate(heads):
            start = h.end()
            end = heads[idx + 1].start() if idx + 1 < len(heads) else len(text)
            body = text[start:end]

            lab_m = _LABEL.search(body)
            label = _parse_label(lab_m.group(1)) if lab_m else {}

            fields = {}
            cur = None
            for line in body.splitlines():
                fm = _FIELD.match(line)
                if fm:
                    cur = fm.group(1)
                    fields[cur] = fm.group(2).strip()
                elif cur is not None:
                    fields[cur] += "\n" + line.rstrip()

            level = label.get("收益", "小")
            money = label.get("钱", "0")
            t = label.get("时间", "少")
            w = label.get("毅力", "否")
            ev_raw = fields.get("证据等级", "").strip()
            evidence = ev_raw[:1] if ev_raw[:1] in ("A", "B", "C") else ev_raw
            items.append({
                "chapter": ch_no,
                "chapter_title": ch_title,
                "item": int(h.group(1)),
                "title": h.group(2).strip(),
                "ref": "%d.%d" % (ch_no, int(h.group(1))),
                "cost": fields.get("成本", "").strip(),
                "plain": fields.get("说人话", "").strip(),
                "benefit": fields.get("收益", "").strip(),
                "evidence": evidence,
                "evidence_raw": ev_raw,
                "source": fields.get("来源", "").strip(),
                "note": fields.get("备注", "").strip(),
                "label": label,
                "ratio": _ratio(level, money, t, w),
                "file": base,
            })
    return items


def list_chapters(items=None):
    items = items if items is not None else load_items()
    seen = {}
    for it in items:
        seen.setdefault(it["chapter"], {"chapter": it["chapter"],
                                        "title": it["chapter_title"],
                                        "count": 0, "file": it["file"]})
        seen[it["chapter"]]["count"] += 1
    return [seen[k] for k in sorted(seen)]


def get_item(ref, items=None):
    """ref 形如 '8.17' 或 ('8','17')。返回条目或 None。"""
    items = items if items is not None else load_items()
    if isinstance(ref, (tuple, list)):
        ch, it = int(ref[0]), int(ref[1])
    else:
        parts = str(ref).strip().split(".")
        if len(parts) != 2:
            return None
        ch, it = int(parts[0]), int(parts[1])
    for x in items:
        if x["chapter"] == ch and x["item"] == it:
            return x
    return None


_CJK = re.compile(r"[一-鿿]")
_ASCII_WORD = re.compile(r"[A-Za-z0-9]+")


def _ngrams(text, n=2):
    """中文按 n-gram 切，连续 ASCII 词整体保留。返回子词列表（去重保序）。"""
    out, seen = [], set()
    buf = []
    for ch in text:
        if _CJK.match(ch):
            buf.append(ch)
        else:
            if len(buf) >= n:
                for i in range(len(buf) - n + 1):
                    g = "".join(buf[i:i + n])
                    if g not in seen:
                        seen.add(g)
                        out.append(g)
            buf = []
    if len(buf) >= n:
        for i in range(len(buf) - n + 1):
            g = "".join(buf[i:i + n])
            if g not in seen:
                seen.add(g)
                out.append(g)
    # 单字词（查询只有一个汉字时）也保留
    if not out and len(text) == 1 and _CJK.match(text):
        out.append(text)
    # ASCII 词
    for w in _ASCII_WORD.findall(text):
        lw = w.lower()
        if lw not in seen:
            seen.add(lw)
            out.append(lw)
    return out


def _tokenize(query):
    """把查询拆成检索词：先按空白/标点切成短语，每个短语若含中文再展开成 2-gram。
    返回 (phrases, tokens)。phrases 用于整词命中加成，tokens 用于 OR 召回。"""
    phrases = [p for p in re.split(r"[\s,，、;；。.!！?？()（）]+", query.strip()) if p]
    tokens = []
    seen = set()
    for ph in phrases:
        if _CJK.search(ph):
            for g in _ngrams(ph, 2):
                if g not in seen:
                    seen.add(g)
                    tokens.append(g)
            # 单汉字短语
            if len(ph) == 1 and ph not in seen:
                seen.add(ph)
                tokens.append(ph)
        else:
            lw = ph.lower()
            if lw not in seen:
                seen.add(lw)
                tokens.append(lw)
    return phrases, tokens


# 字段权重：标题 > 说人话 > 收益 > 成本 > 备注 > 章节名
_FIELD_W = (("title", 10), ("plain", 5), ("benefit", 4),
            ("cost", 3), ("note", 2), ("chapter_title", 1))


def _hay(it):
    return "\n".join([it["title"], it["plain"], it["benefit"], it["cost"],
                      it["note"], it["chapter_title"]])


def _idf(tokens, hays):
    """按文档频率给检索词加权（BM25 式 idf，除以 log(N) 归一）：
    「小时」「要不要」几乎每条都有，区分度低；「通勤」只在少数条目出现，
    命中它才是真相关。权重只影响排序，不影响召回。"""
    n = max(len(hays), 1)
    w = {}
    for tok in tokens:
        df = sum(1 for h in hays if tok in h)
        w[tok] = math.log(1.0 + (n - df + 0.5) / (df + 0.5)) / math.log(n)
    return w


def _score(it, phrases, tokens, weights=None):
    weights = weights or {}
    title = it["title"]
    fields = {"title": title, "plain": it["plain"], "benefit": it["benefit"],
              "cost": it["cost"], "note": it["note"],
              "chapter_title": it["chapter_title"]}
    s = 0.0
    # 整词/短语命中：标题里出现整个短语给高分
    for ph in phrases:
        if len(ph) >= 2 and ph in title:
            s += 20 * weights.get(ph.lower(), 1.0)
    # 子词按字段加权，再按词的区分度加权
    for tok in tokens:
        tw = weights.get(tok, 1.0)
        for fname, w in _FIELD_W:
            text = fields[fname]
            if not text:
                continue
            c = text.count(tok)
            if c:
                s += w * min(c, 3) * tw
    return s


def search(query, items=None, limit=20):
    """关键词检索。中文自动 2-gram 切词，标题/说人话/收益分字段加权，
    整词命中额外加成，常见词按文档频率降权。返回按相关度排序的条目（带 _score）。"""
    items = items if items is not None else load_items()
    phrases, tokens = _tokenize(query)
    if not tokens:
        return []
    hays = [_hay(it) for it in items]
    weights = _idf(tokens + [p.lower() for p in phrases if not _CJK.search(p)], hays)
    out = []
    for it in items:
        s = _score(it, phrases, tokens, weights)
        if s > 0:
            d = dict(it)
            d["_score"] = s
            out.append(d)
    out.sort(key=lambda x: (-x["_score"],
                            RATIO_ORDER.get(x["ratio"], 9),
                            EVIDENCE_ORDER.get(x["evidence"], 9)))
    return out[:limit]


def check_filters(items, evidence=None, lens=None, ratio=None,
                  money=None, time=None, will=None, chapter=None):
    """校验筛选参数，返回 (规范化后的参数, 认不出的项)。

    认不出就明说，绝不静默按原值跑出一片空结果再让用户以为是知识库没有。
    """
    norm, bad = {}, []
    for key, val in (("evidence", evidence), ("ratio", ratio), ("money", money),
                     ("time", time), ("will", will)):
        if val in (None, ""):
            continue
        v = str(val).strip()
        if key == "evidence":
            v = v[:1].upper()
        if key == "ratio":
            v = {"极高性价比": "极高"}.get(v, v)
        if v in FILTER_DOMAINS[key]:
            norm[key] = v
        else:
            bad.append({"field": key, "given": val, "valid": list(FILTER_DOMAINS[key])})
    if lens not in (None, ""):
        v = LENS_ALIAS.get(str(lens).strip())
        if v:
            norm["lens"] = v
        else:
            bad.append({"field": "lens", "given": lens, "valid": list(LENS_VALUES)})
    if chapter not in (None, ""):
        try:
            c = int(str(chapter).strip())
        except ValueError:
            c = None
        present = {it["chapter"] for it in items}
        if c is None or c not in present:
            bad.append({"field": "chapter", "given": chapter,
                        "valid": "1-%d（实际存在的节号）" % max(present)})
        else:
            norm["chapter"] = c
    return norm, bad


def filter_items(items=None, evidence=None, lens=None, ratio=None,
                 money=None, time=None, will=None, chapter=None, limit=200):
    """按维度筛选。evidence=A/B/C，lens=口径(死亡率/金钱/时间/自由，正文里的
    寿命/时间精力/人身自由等别名自动归一)，ratio=极高/高/一般，
    money/time/will 用标签原值，chapter=节号。参数是否合法请先用 check_filters。"""
    items = items if items is not None else load_items()
    lens = LENS_ALIAS.get(lens, lens)
    out = []
    for it in items:
        lb = it["label"]
        if evidence and it["evidence"] != evidence:
            continue
        if lens and lb.get("口径") != lens:
            continue
        if ratio and it["ratio"] != ratio:
            continue
        if money and lb.get("钱") != money:
            continue
        if time and lb.get("时间") != time:
            continue
        if will and lb.get("毅力") != will:
            continue
        if chapter is not None and it["chapter"] != int(chapter):
            continue
        out.append(it)
    out.sort(key=lambda x: (RATIO_ORDER.get(x["ratio"], 9),
                            EVIDENCE_ORDER.get(x["evidence"], 9),
                            x["chapter"], x["item"]))
    return out[:limit]


def stats(items=None):
    items = items if items is not None else load_items()
    from collections import Counter
    return {
        "total": len(items),
        "chapters": len({it["chapter"] for it in items}),
        "evidence": dict(Counter(it["evidence"] for it in items)),
        "ratio": dict(Counter(it["ratio"] for it in items)),
        "lens": dict(Counter(it["label"].get("口径", "?") for it in items)),
    }


# ---------------- docs/ 长文：解析、分节检索、按名取篇 ----------------

_DOC_SEC = re.compile(r"^(#{2,3})\s+(.*)$", re.M)
_DOC_H1 = re.compile(r"^#\s+(.*)$", re.M)


def load_docs():
    """解析 docs/*.md 为长文列表。每篇：
    key(文件名去 .md), title(H1，缺则用文件名), file, intro(首节前的引言),
    sections[{heading, level, body}], chars
    """
    docs = []
    for path in sorted(glob.glob(os.path.join(DOCS_DIR, "*.md"))):
        base = os.path.basename(path)
        text = open(path, encoding="utf-8").read()
        m1 = _DOC_H1.search(text)
        title = m1.group(1).strip() if m1 else base[:-3]
        marks = list(_DOC_SEC.finditer(text))
        sections = []
        for i, s in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
            sections.append({"heading": s.group(2).strip(),
                             "level": len(s.group(1)),
                             "body": text[s.end():end].strip()})
        head_part = text[:marks[0].start()] if marks else text
        intro = "\n".join(ln for ln in head_part.splitlines()
                          if not ln.startswith("#")).strip()
        docs.append({"key": base[:-3], "title": title, "file": base,
                     "intro": intro, "sections": sections, "chars": len(text)})
    return docs


def find_docs(key, docs=None):
    """按名字找长文：先精确匹配文件名，再按空格/顿号切词，
    每个词落在文件名或标题里即命中。返回命中列表（可能多于一篇）。"""
    docs = docs if docs is not None else load_docs()
    k = str(key or "").strip()
    if not k:
        return []
    if k.lower().endswith(".md"):
        k = k[:-3]
    exact = [d for d in docs if d["key"] == k]
    if exact:
        return exact
    toks = [t for t in re.split(r"[\s、，,;；/]+", k) if t]
    return [d for d in docs if all(t in d["key"] or t in d["title"] for t in toks)]


def search_docs(query, docs=None, limit=8):
    """长文分节检索。以「节」为命中单元（整篇太长，直接返回全文既费 token
    又淹没重点），节标题权重高于正文，常见词按文档频率降权（与条目检索同一套 idf）。
    返回 [{doc_key, doc_title, heading, level, body, _score}] 按分降序。"""
    docs = docs if docs is not None else load_docs()
    phrases, tokens = _tokenize(query)
    if not tokens:
        return []
    chunks = [(d, s) for d in docs for s in d["sections"] if s["body"]]
    hays = [s["heading"] + "\n" + s["body"] for _d, s in chunks]
    weights = _idf(tokens + [p.lower() for p in phrases
                             if not _CJK.search(p)], hays)
    out = []
    for (d, s), _h in zip(chunks, hays):
        sc = 0.0
        for ph in phrases:
            if len(ph) < 2:
                continue
            w = weights.get(ph.lower(), 1.0)
            if ph in s["heading"]:
                sc += 20 * w
            if ph in d["title"]:
                sc += 6
        for tok in tokens:
            tw = weights.get(tok, 1.0)
            c = s["heading"].count(tok)
            if c:
                sc += 6 * min(c, 3) * tw
            cb = s["body"].count(tok)
            if cb:
                sc += 2 * min(cb, 5) * tw
            if tok in d["title"]:
                sc += 3 * tw
        if sc > 0:
            out.append({"doc_key": d["key"], "doc_title": d["title"],
                        "heading": s["heading"], "level": s["level"],
                        "body": s["body"], "_score": sc})
    out.sort(key=lambda x: -x["_score"])
    return out[:limit]


def get_doc(key, section=None, docs=None):
    """按名字取一整篇长文（含分节结构）。section 给定时只返回标题或正文
    含该关键词的节。返回 None 表示没找到（调用方用 find_docs 看歧义）。"""
    docs = docs if docs is not None else load_docs()
    hits = find_docs(key, docs)
    if not hits:
        return None
    if len(hits) > 1:
        return {"ambiguous": True, "matches": [
            {"key": d["key"], "title": d["title"]} for d in hits]}
    d = hits[0]
    if section:
        kw = str(section).strip()
        sel = [s for s in d["sections"]
               if kw and (kw in s["heading"] or kw in s["body"])]
        return dict(d, sections=sel, section_filter=kw,
                    matched=len(sel))
    return dict(d)


def format_item(it, full=True):
    lines = ["### %s（第 %d 节第 %d 条）" % (it["title"], it["chapter"], it["item"])]
    lines.append("性价比：%s | 证据等级：%s | 口径：%s" % (
        it["ratio"], it["evidence"], it["label"].get("口径", "?")))
    if full:
        lines.append("- 成本：%s" % it["cost"])
        lines.append("- 说人话：%s" % it["plain"])
        lines.append("- 收益：%s" % it["benefit"])
        lines.append("- 来源：%s" % it["source"])
        if it["note"]:
            lines.append("- 备注：%s" % it["note"])
    else:
        lines.append("- 说人话：%s" % it["plain"])
    return "\n".join(lines)


def _cli(argv):
    import argparse
    import json
    p = argparse.ArgumentParser(prog="kb_search",
                                description="《高性价比人生指南》本地检索")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("search", help="关键词检索")
    sp.add_argument("query", nargs="+")
    sp.add_argument("-n", "--limit", type=int, default=10)
    sp.add_argument("--full", action="store_true", help="输出整条而非摘要")
    sp.add_argument("--json", action="store_true")

    gp = sub.add_parser("get", help="按 节.条 取条目，如 8.17")
    gp.add_argument("ref")
    gp.add_argument("--json", action="store_true")

    lp = sub.add_parser("chapters", help="列出全部章节")
    lp.add_argument("--json", action="store_true")

    fp = sub.add_parser("filter", help="按维度筛选")
    fp.add_argument("--evidence", choices=["A", "B", "C"])
    fp.add_argument("--lens", help="口径：死亡率/金钱/时间/自由（寿命、时间精力、人身自由等别名自动归一）")
    fp.add_argument("--ratio", choices=["极高", "高", "一般"])
    fp.add_argument("--money", choices=["0", "少", "多"], help="钱")
    fp.add_argument("--time", choices=["少", "中", "多"], help="时间")
    fp.add_argument("--will", choices=["否", "些", "是"], help="毅力")
    fp.add_argument("--chapter", type=int)
    fp.add_argument("-n", "--limit", type=int, default=50)
    fp.add_argument("--json", action="store_true")

    tp = sub.add_parser("stats", help="统计")
    tp.add_argument("--json", action="store_true")

    dp = sub.add_parser("docs", help="列出 docs/ 长文")
    dp.add_argument("--json", action="store_true")

    dsp = sub.add_parser("dsearch", help="长文分节检索")
    dsp.add_argument("query", nargs="+")
    dsp.add_argument("-n", "--limit", type=int, default=5)
    dsp.add_argument("--full", action="store_true", help="输出整节正文")
    dsp.add_argument("--json", action="store_true")

    dg = sub.add_parser("dget", help="按名字取长文，如 dget 结婚")
    dg.add_argument("key")
    dg.add_argument("--section", help="只返回标题/正文含该词的节")
    dg.add_argument("--json", action="store_true")

    vp = sub.add_parser("version", help="版本与库规模")
    vp.add_argument("--json", action="store_true")

    args = p.parse_args(argv)
    items = load_items()

    def emit(obj, human):
        if getattr(args, "json", False):
            print(json.dumps(obj, ensure_ascii=False, indent=2))
        else:
            print(human)

    if args.cmd == "search":
        query = " ".join(args.query)
        res = search(query, items, limit=args.limit)
        if args.json:
            emit(res, "")
        else:
            if not res:
                print("未命中：%s（%d 条里确实没有相关的，别改词硬凑；"
                      "流程类问题可再试 dsearch 检索 9 篇长文）"
                      % (query, len(items)))
            for it in res:
                print(format_item(it, full=args.full))
                print()
    elif args.cmd == "version":
        st = stats(items)
        emit({"name": "how-to-live-better-guide", "version": VERSION, "total": st["total"],
              "chapters": st["chapters"]},
             "how-to-live-better-guide %s / %d 条 / %d 章" % (VERSION, st["total"], st["chapters"]))
    elif args.cmd == "get":
        it = get_item(args.ref, items)
        if args.json:
            emit(it, "")
        else:
            print(format_item(it) if it else "没有这条：%s" % args.ref)
    elif args.cmd == "chapters":
        chs = list_chapters(items)
        if args.json:
            emit(chs, "")
        else:
            for c in chs:
                print("第 %2d 节  %-22s %3d 条  %s" % (
                    c["chapter"], c["title"], c["count"], c["file"]))
    elif args.cmd == "filter":
        norm, bad = check_filters(items, evidence=args.evidence, lens=args.lens,
                                  ratio=args.ratio, money=args.money,
                                  time=args.time, will=args.will,
                                  chapter=args.chapter)
        if bad:
            out = {"ok": False, "problem": "筛选参数没认出来，未执行筛选", "invalid": bad}
            emit(out, "参数没认出来，未执行筛选（避免给出误导性的 0 条）：\n" +
                 "\n".join("  %s=%r 可用值：%s" % (b["field"], b["given"], b["valid"])
                           for b in bad))
            return 2
        res = filter_items(items, limit=args.limit, **norm)
        if args.json:
            emit(res, "")
        else:
            print("命中 %d 条" % len(res))
            for it in res:
                print("%-6s [%s|%s|%s] %s" % (it["ref"], it["ratio"],
                                              it["evidence"],
                                              it["label"].get("口径", "?"),
                                              it["title"]))
    elif args.cmd == "stats":
        emit(stats(items), json.dumps(stats(items), ensure_ascii=False, indent=2))
    elif args.cmd == "docs":
        docs = load_docs()
        human = "\n".join("%-16s %2d 节 %6d 字  %s" % (
            d["key"], len(d["sections"]), d["chars"], d["title"]) for d in docs)
        emit([{"key": d["key"], "title": d["title"], "file": d["file"],
               "sections": len(d["sections"]), "chars": d["chars"]}
              for d in docs], human)
    elif args.cmd == "dsearch":
        query = " ".join(args.query)
        res = search_docs(query, limit=args.limit)
        if args.json:
            emit(res, "")
        else:
            if not res:
                print("长文未命中：%s（换词最多再试两次；确实没有就说长文里没写）" % query)
            for r in res:
                print("## %s ｜《%s》" % (r["heading"], r["doc_key"]))
                body = r["body"]
                if not args.full and len(body) > 200:
                    body = body[:200] + "…"
                print(body)
                print()
    elif args.cmd == "dget":
        d = get_doc(args.key, section=args.section)
        if d is None:
            keys = "、".join(x["key"] for x in load_docs())
            emit({"ok": False, "problem": "找不到长文：%s" % args.key, "valid": keys},
                 "找不到长文：%s\n可用文件名：%s" % (args.key, keys))
            return 2
        if args.json:
            emit(d, "")
        else:
            if d.get("ambiguous"):
                print("名字撞上多篇，给更完整的文件名：%s" %
                      "、".join(m["key"] for m in d["matches"]))
                return 2
            print("# %s（文件：%s）" % (d["title"], d["file"]))
            if d.get("section_filter"):
                print("[只输出含「%s」的节，命中 %d 节]" % (
                    d["section_filter"], d["matched"]))
            if d.get("intro"):
                print(d["intro"])
            for s in d["sections"]:
                print()
                print("%s %s" % ("#" * s["level"], s["heading"]))
                print(s["body"])
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(_cli(sys.argv[1:]))
