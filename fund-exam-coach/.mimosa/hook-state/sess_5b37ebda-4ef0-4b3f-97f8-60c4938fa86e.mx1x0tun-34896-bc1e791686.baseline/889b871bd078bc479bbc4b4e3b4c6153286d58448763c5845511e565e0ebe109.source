# -*- coding: utf-8 -*-
"""包内本地知识库：把 413 条考点讲解摊成能直接读的 markdown，再补一层检索。

为什么在 `knowledge/*.json` 之外还要多一份 `knowledge_base/`：

- JSON 是给程序吃的。模型要回答「侧袋机制什么情况启用」，靠 CLI 取一条讲解没问题，
  但一旦要跨章节连读、要被平台的知识库检索器索引、要让用户直接打开看，
  JSON 就不是合适的载体。
- 语料层是**生成物**，不是第四份内容真值。真值链是
  `config/outline_SX.json`（官方考点地图）→ `knowledge/SX-CYY.json`（自撰讲解）
  → `knowledge_base/*.md`（本模块渲染）。手改 md 会被 `scripts/check_content.py --all`
  的同步门禁打回来，因为门禁重渲染一遍逐字节比对——语料和真值不一致时，
  用户读到的就是过期版本，这比没有语料更糟。

检索层解决另一个问题：413 条考点、上百个文件段落，「我该读哪一页」本身需要答案。
`search()` 用字符二元组 + BM25 在**真值记录**上排序（不在 md 上），
命中后回给调用方该读的语料文件与小节锚点。之所以不直接搜 md：
一旦语料过期，搜索引擎会把用户引到错误的那一页去，而同步门禁只在构建期跑。

生成不带时间戳——同样的输入必须每次产出同样的字节，否则同步门禁要么误报，
要么只能做弱比对。
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import replace
from pathlib import Path

from . import kbexport, store
from .model import Curriculum

CORPUS_DIR = "knowledge_base"
INDEX_FILE = "00_索引.md"
README_FILE = "README.md"
GENERATED_BY = "本文件由 cli.py kb-build 生成，真值在 knowledge/*.json，请勿手改"

LEVELS = ("掌握", "理解", "了解")
MAX_TOP = 50
# 匹配分低于这条线时，调用方得提醒用户"这个词可能根本不在大纲表述里"，
# 而不是把一堆弱相关当成答案。分数是 BM25 相对量，不是绝对置信度。
LOW_SCORE_HINT = 6.0


class KbError(ValueError):
    """知识库请求无法完成（考点号不存在、查询为空等）。"""


# ------------------------------------------------------------------ 文本清洗

_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HEADING = re.compile(r"^(\s{0,3})(#{1,6})(\s)", re.M)
_TRAIL = re.compile(r"[ \t]+\n")


def _clean(text) -> str:
    """把内容字段里会伪造文档结构的字符压掉。

    考点讲解是自撰文本，正常情况下不含行首 `#`。但一旦有人往 knowledge/*.json
    里粘了一段带 markdown 标题的笔记，整章语料的层级就冒充了大纲层级，
    「一条考点一节」的计数也跟着说谎。转义成 \\# 之后正文一字不少，只是不再冒充标题。
    """
    s = _CTRL.sub("", str("" if text is None else text))
    return _TRAIL.sub("\n", _HEADING.sub(r"\1\\\2\3", s))


def _safe_point(kp):
    """字段清洗过的考点副本，渲染用。"""
    out = {f: _clean(getattr(kp, f, ""))
           for f in ("title", "explanation", "section_title", "confidence", "level")}
    for f in ("key_points", "common_traps", "memory_aids", "legal_basis", "examples", "tags"):
        out[f] = [_clean(v) for v in (getattr(kp, f, None) or [])]
    for f in ("numbers", "formulas"):
        out[f] = [{k: _clean(v) for k, v in row.items()} if isinstance(row, dict)
                  else _clean(row) for row in (getattr(kp, f, None) or [])]
    return replace(kp, **out)


def _flat(text) -> str:
    """比对与包含判断用的归一化串：只留字母数字汉字，转小写。"""
    return "".join(ch.lower() for ch in str(text) if ch.isalnum())


# ------------------------------------------------------------------ 渲染

def _subject_name(cur: Curriculum, code: str) -> str:
    for s in cur.config.get("subjects", []):
        if s.get("code") == code:
            return s.get("name", code)
    return code


def _level_counts(kps) -> dict:
    c = {lv: 0 for lv in LEVELS}
    for k in kps:
        c[k.level] = c.get(k.level, 0) + 1
    return c


def _minutes_label(n) -> str:
    n = int(n or 0)
    return f"{n} 分钟" if n < 60 else f"{n} 分钟（约 {round(n / 60, 1)} 小时）"


def chapter_filename(ch) -> str:
    return f"{ch.id}_{kbexport.safe_name(ch.title, 60)}.md"


def kp_section(cur: Curriculum, kp, base: str = "###") -> str:
    """一条考点在语料里的一节；`kb-read` 返回的也是这同一段文本。"""
    ch = cur.chapters[kp.chapter]
    body = kbexport.kp_body_md(_safe_point(kp), ch, _subject_name(cur, ch.subject),
                               heading=True, base=base).rstrip()
    qs = cur.questions_of(kp_uid=kp.uid)
    if qs:
        rows = [f"- {q.id}　{q.stem if len(q.stem) <= 48 else q.stem[:48] + '……'}"
                for q in qs[:12]]
        body += (f"\n\n{base}# 配套练习题\n\n"
                 f"本章挂靠这条考点的练习材料共 {len(qs)} 题（自主命题，非官方题库）：\n\n"
                 + "\n".join(rows))
    return body


def chapter_text(cur: Curriculum, ch) -> str:
    kps = ch.knowledge_points
    lv = _level_counts(kps)
    nq = len(cur.questions_of(chapter=ch.id))
    L = [f"# {ch.id}　{ch.title}", "",
         f"> {kbexport.KIND_NOTE}", "",
         f"> {GENERATED_BY}（源文件 knowledge/{ch.id}.json）。", "",
         f"- 科目：{ch.subject} {_subject_name(cur, ch.subject)}",
         f"- 大纲版本：{cur.outlines.get(ch.subject, {}).get('outline_version', '')}",
         f"- 本文件覆盖官方考点 {len(kps)} 条："
         f"掌握 {lv.get('掌握', 0)} / 理解 {lv.get('理解', 0)} / 了解 {lv.get('了解', 0)}"
         f"｜本章练习题 {nq} 题",
         f"- 一轮学习预估 {_minutes_label(ch.est_minutes)}"
         + (f"；{ch.weight_hint}" if ch.weight_hint else ""),
         "", "## 本章导读", ch.summary or "（讲解层未写本章导读）"]
    prev_section = None
    for k in kps:
        if k.section_title and k.section_title != prev_section:
            L += ["", f"## {k.section_title}"]
        prev_section = k.section_title or prev_section
        L += ["", kp_section(cur, k)]
    return "\n".join(L).rstrip() + "\n"


def index_text(cur: Curriculum) -> str:
    st = cur.stats()
    lv = _level_counts(cur.all_kps())
    L = ["# 本地知识库索引", "",
         f"> {kbexport.KIND_NOTE}", "",
         f"> {GENERATED_BY}（源文件 config/outline_*.json 与 knowledge/*.json）。", "",
         f"- 大纲版本：{st.get('outline_version', '')}",
         f"- 体量：{st.get('chapters')} 章 / 官方考点 {st.get('outline_kps_total')} 条 / "
         f"已讲解 {st.get('explained_kps_total')} 条 / 练习题 {st.get('questions_total')} 题",
         f"- 能力等级分布：掌握 {lv.get('掌握', 0)} / 理解 {lv.get('理解', 0)} / "
         f"了解 {lv.get('了解', 0)}",
         "- 用法：按科目找到章文件，进文件按 `### 考点编号` 定位某一条；"
         '不确定在哪一节时用 `cli.py kb-search "关键词"`。']
    for code in sorted(cur.subjects()):
        chs = cur.subject_chapters(code)
        kps = [k for c in chs for k in c.knowledge_points]
        L += ["", f"## {code} {_subject_name(cur, code)}（{len(chs)} 章 / {len(kps)} 条考点）"]
        for ch in chs:
            fn = chapter_filename(ch)
            nq = len(cur.questions_of(chapter=ch.id))
            first = ch.knowledge_points[0].uid if ch.knowledge_points else "（本章无考点）"
            L += ["", f"### {ch.id}　{ch.title}",
                  f"文件：[{fn}](./{fn})｜考点 {ch.kp_count} 条｜练习 {nq} 题｜"
                  f"第一条锚点：`### {first}`"]
            L += [f"- `{k.uid}`〔{k.level}〕{k.title}" for k in ch.knowledge_points]
    return "\n".join(L) + "\n"


def readme_text(cur: Curriculum) -> str:
    st = cur.stats()
    return "\n".join([
        "# knowledge_base：包内本地知识库", "",
        f"> {kbexport.KIND_NOTE}", "",
        "## 这些文件是怎么来的", "",
        "- 真值链：`config/outline_SX.json`（官方大纲考点地图，编号与能力等级可逐条回指大纲）"
        "→ `knowledge/SX-CYY.json`（技能自撰讲解）→ 本目录（渲染出来的读物）。",
        "- 本目录**全部是生成物**。改了 knowledge/ 之后跑 `cli.py kb-build` 重生成；"
        "直接改这里的 .md 会被 `scripts/check_content.py --all` 判为语料与真值不同步。",
        "- 生成过程不含时间戳，同样的输入每次产出同样的字节，所以门禁能做逐字节比对。",
        "",
        "## 怎么读", "",
        f"- 全景：`{INDEX_FILE}` —— {st.get('outline_kps_total')} 条考点按章列出，"
        "每条带官方编号与能力等级。",
        "- 单章：`S2-C15_xxx.md` 这样一章一个文件。`#` 是章，`##` 是大纲小节，"
        "`### 考点编号` 是一条考点，`####` 是它的小节"
        "（大纲表述 / 讲解 / 要点 / 易错提醒 / 数值与时限 / 公式 / 记忆抓手 / 依据 / 举例 / 配套练习题）。",
        '- 不确定位置：`cli.py kb-search "侧袋机制" --subject S2` 拿到编号，'
        "再 `cli.py kb-read S2-15.1.c` 取整条。",
        "",
        "## 转述这些内容时要说什么", "",
        "- 考点编号与能力等级取自大纲，可以直接引用；**讲解正文是技能自撰**，"
        "尚未与现行官方统编教材逐条核对（needs-verify），引用时带上编号，"
        "不要说成「教材原话」。",
        "- 协会不公布真题、题库与样题；「配套练习题」列出的是按大纲自主命题的练习材料。",
        "- 教材与大纲受著作权保护，本目录不含教材正文；需要原文查证时由用户自行取得官方教材。",
        "",
        "## 体量", "",
        f"- {st.get('chapters')} 章 / 官方考点 {st.get('outline_kps_total')} 条 / "
        f"已讲解 {st.get('explained_kps_total')} 条 / 练习题 {st.get('questions_total')} 题。",
        f"- 检索与读取入口在 `cli.py`（kb-search / kb-read / kb-build），"
        "MCP 侧是 `exam_kb_search` / `exam_kb_read`。"]) + "\n"


def expected_files(cur: Curriculum) -> dict:
    """relpath -> 文本。生成、写盘、同步门禁共用这一个函数，避免三处各算一遍。"""
    out = {f"{CORPUS_DIR}/{README_FILE}": readme_text(cur),
           f"{CORPUS_DIR}/{INDEX_FILE}": index_text(cur)}
    for code in sorted(cur.subjects()):
        for ch in cur.subject_chapters(code):
            out[f"{CORPUS_DIR}/{chapter_filename(ch)}"] = chapter_text(cur, ch)
    return out


# ------------------------------------------------------------------ 写盘与同步门禁

def corpus_root(root=None) -> Path:
    return (Path(root) if root else store.PKG_ROOT) / CORPUS_DIR


def write_corpus(cur: Curriculum = None, root=None) -> dict:
    """按 expected_files 落盘，并删掉不在清单里的旧文件（章名改过会留下孤儿）。"""
    cur = cur or Curriculum.load(strict=False)
    base = Path(root) if root else store.PKG_ROOT
    files = expected_files(cur)
    kb_dir = base / CORPUS_DIR
    created = 0
    for rel, text in files.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if not (p.is_file() and p.read_text(encoding="utf-8") == text):
            p.write_text(text, encoding="utf-8")
            created += 1
    keep = {r.split("/", 1)[1] for r in files}
    removed = []
    for p in sorted(kb_dir.glob("*.md")) if kb_dir.is_dir() else []:
        if p.name not in keep:
            p.unlink()
            removed.append(p.name)
    return {"dir": str(kb_dir), "files": len(files), "created": created,
            "removed": removed, "bytes": sum(len(v.encode("utf-8")) for v in files.values()),
            "chapters": len(cur.chapters), "kps": len(cur.all_kps())}


def corpus_problems(cur: Curriculum = None, root=None) -> list:
    """语料与真值是否一致、渲染是否真的把每条考点落成了一节。空列表即通过。"""
    cur = cur or Curriculum.load(strict=False)
    base = Path(root) if root else store.PKG_ROOT
    kb_dir = base / CORPUS_DIR
    if not kb_dir.is_dir():
        return [f"缺少本地知识库目录 {CORPUS_DIR}/：跑 `cli.py kb-build` 生成，"
                "生成物应随技能包一起发布"]
    problems = []
    expected = expected_files(cur)
    for rel, text in sorted(expected.items()):
        p = base / rel
        if not p.is_file():
            problems.append(f"{p.name}: 语料文件缺失，跑 cli.py kb-build 重新生成")
            continue
        on_disk = p.read_text(encoding="utf-8")
        if on_disk != text:
            cut = next((i for i in range(min(len(on_disk), len(text)))
                        if on_disk[i] != text[i]), 0)
            problems.append(f"{p.name}: 语料与 knowledge/ 真值不一致"
                            f"（第 {cut + 1} 个字符起分叉），跑 cli.py kb-build 重新生成")
    for ch in cur.chapters.values():
        # 字节比对证明语料等于当前渲染结果；节数是独立数第二遍的，
        # 防的是渲染器自己漏掉一条考点——那种错比对不出来。
        p = kb_dir / chapter_filename(ch)
        if not p.is_file():
            continue
        heads = _uid_headings(p.read_text(encoding="utf-8"))
        expect = [k.uid for k in ch.knowledge_points]
        missing = [u for u in expect if u not in heads]
        extra = [u for u in heads if u not in expect]
        dup = [u for u, n in Counter(heads).items() if n > 1]
        if missing:
            problems.append(f"{p.name}: {len(missing)} 条考点没有落成独立小节 {missing[:6]}")
        if extra:
            problems.append(f"{p.name}: 出现了不属于本章的考点小节 {extra[:6]}")
        if dup:
            problems.append(f"{p.name}: 同一考点出现多节 {dup[:6]}")
    keep = {r.split("/", 1)[1] for r in expected}
    extra_files = sorted(p.name for p in kb_dir.glob("*.md") if p.name not in keep)
    if extra_files:
        problems.append(f"语料目录有 {len(extra_files)} 个不在生成清单里的 .md：{extra_files[:5]}")
    return problems


def _uid_headings(text: str) -> list:
    """语料文件里 `### S2-15.1.a　标题` 这样的小节，按出现顺序返回编号。

    编号尾部可能带连字符（如 S2-2.2-7.a），所以捕获类不能写成 `\\w.`——
    上一版就漏掉了所有带连字符的考点，门禁报了一堆假缺失。
    """
    return [m.group(1) for m in re.finditer(r"(?m)^### (S\d-[^\s　]+)[　\s]", text)]


# ------------------------------------------------------------------ 检索

_TOKEN = re.compile(r"[A-Za-z]+|\d+(?:\.\d+)?|[\u4e00-\u9fff]+")

# 字段权重：命中大纲表述与要点，比命中讲解里一句顺带提及更值得排前面。
_FIELDS = (("title", 3.0), ("tags", 2.5), ("key_points", 1.6), ("common_traps", 1.4),
           ("numbers", 1.3), ("memory_aids", 1.3), ("formulas", 1.2), ("section_title", 1.2),
           ("examples", 1.0), ("explanation", 1.0), ("legal_basis", 0.9))
_K1, _B = 1.5, 0.72
_INDEX_CACHE = {}


def _grams(text) -> list:
    """中文按字符二元组切，英文与数字按词切。

    不装分词器：技能核心逻辑零第三方依赖（requirements.txt 里两项都是可选增强），
    而考点查询几乎都是 2-4 字术语，二元组够用；误召回交给 idf 压制。
    """
    out = []
    for m in _TOKEN.finditer(str(text)):
        t = m.group(0)
        if "\u4e00" <= t[0] <= "\u9fff":
            out += [t] if len(t) == 1 else [t[i:i + 2] for i in range(len(t) - 1)]
        else:
            out.append(t.lower())
    return out


def _field_texts(kp, name) -> list:
    v = getattr(kp, name, None)
    if isinstance(v, str):
        return [v]
    if isinstance(v, (list, tuple)):
        return [" ".join(str(x) for x in item.values()) if isinstance(item, dict)
                else str(item) for item in v]
    return []


def _blob(kp) -> str:
    parts = [kp.title]
    for name, _w in _FIELDS:
        parts += _field_texts(kp, name)
    return "\n".join(parts)


def _build_index(cur: Curriculum):
    """建一次缓存住：MCP 是常驻进程，反复检索不该每次重算 413 篇。"""
    hit = _INDEX_CACHE.get(id(cur))
    if hit and hit[0] is cur:
        return hit[1]
    docs = []
    for code in sorted(cur.subjects()):
        for ch in cur.subject_chapters(code):
            for kp in ch.knowledge_points:
                tf = Counter()
                length = 0.0
                for name, w in _FIELDS:
                    for t in _field_texts(kp, name):
                        g = _grams(t)
                        length += len(g) * w
                        for tok in g:
                            tf[tok] += w
                docs.append({"kp": kp, "chapter": ch, "tf": tf, "len": length,
                             "flat_title": _flat(kp.title), "flat_uid": _flat(kp.uid),
                             "flat_body": _flat(_blob(kp))})
    n = len(docs) or 1
    avg = (sum(d["len"] for d in docs) / n) or 1.0
    df = Counter()
    for d in docs:
        for tok in d["tf"]:
            df[tok] += 1
    idf = {tok: math.log(1 + (n - c + 0.5) / (c + 0.5)) for tok, c in df.items()}
    payload = {"docs": docs, "avg": avg, "idf": idf, "n": n}
    _INDEX_CACHE[id(cur)] = (cur, payload)
    return payload


def search(query, subject=None, chapter=None, level=None, top=8, cur: Curriculum = None) -> dict:
    """在真值记录上做 BM25 检索，命中回该读的语料位置。"""
    q = str(query or "").strip()
    if not _flat(q):
        raise KbError('检索词是空的。示例：cli.py kb-search "侧袋机制" --subject S2')
    cur = cur or Curriculum.load(strict=False)
    if subject and subject not in cur.subjects():
        raise KbError(f"科目码不认识：{subject}（只有 {'、'.join(sorted(cur.subjects()))}）")
    if chapter and chapter not in cur.chapters:
        raise KbError(f"章节不存在：{chapter}（形如 S2-C15）")
    if level and level not in LEVELS:
        raise KbError(f"能力等级不认识：{level}（{'、'.join(LEVELS)}）")
    payload = _build_index(cur)
    qgrams = list(dict.fromkeys(_grams(q)))
    flat_q = _flat(q)
    scored = []
    for d in payload["docs"]:
        kp, ch = d["kp"], d["chapter"]
        if subject and ch.subject != subject:
            continue
        if chapter and ch.id != chapter:
            continue
        if level and kp.level != level:
            continue
        score, matched = 0.0, []
        for tok in qgrams:
            tf = d["tf"].get(tok)
            if not tf:
                continue
            score += payload["idf"][tok] * (tf * (_K1 + 1)) / (
                tf + _K1 * (1 - _B + _B * d["len"] / payload["avg"]))
            matched.append(tok)
        if flat_q and flat_q == d["flat_uid"]:
            score += 100.0                     # 直接报考点编号时不用猜，第一条就是它
        elif flat_q and flat_q in d["flat_title"]:
            score += 4.0
        elif flat_q and flat_q in d["flat_body"]:
            score += 1.5
        if score > 0:
            scored.append((score, matched, d))
    scored.sort(key=lambda x: (-x[0], x[2]["kp"].uid))
    hits = []
    for score, matched, d in scored[:max(1, min(int(top or 8), MAX_TOP))]:
        kp, ch = d["kp"], d["chapter"]
        hits.append({"uid": kp.uid, "title": kp.title, "level": kp.level,
                     "subject": ch.subject, "chapter": ch.id, "chapter_title": ch.title,
                     "section": kp.section_title, "score": round(score, 2),
                     "explained": kp.explained, "confidence": kp.confidence,
                     "file": f"{CORPUS_DIR}/{chapter_filename(ch)}",
                     "anchor": f"### {kp.uid}", "terms": matched,
                     "questions": len(cur.questions_of(kp_uid=kp.uid)),
                     "snippet": _snippet(kp, matched)})
    return {"query": q, "hits": hits, "matched": len(scored), "scanned": payload["n"],
            "filters": {"subject": subject, "chapter": chapter, "level": level}}


def _snippet(kp, grams) -> str:
    """取查询词第一次出现处前后各约 50 字，不打开文件也能判断值不值得深读。"""
    text = re.sub(r"\s+", " ", _blob(kp)).strip()
    low = text.lower()
    pos = -1
    for g in grams:
        i = low.find(g.lower())
        if i >= 0 and (pos < 0 or i < pos):
            pos, width = i, len(g)
    if pos < 0:
        return text[:90] + ("…" if len(text) > 90 else "")
    start, end = max(0, pos - 45), min(len(text), pos + width + 55)
    return ("…" if start > 0 else "") + text[start:end] + ("…" if end < len(text) else "")


def find_uid(raw, cur: Curriculum) -> str:
    """容忍大小写与全角空格：用户从大纲 PDF 里抄的编号经常带这些。"""
    s = str(raw or "").strip().replace("　", "")
    if s in cur.kp_index():
        return s
    flat = _flat(s)
    for uid in cur.kp_index():
        if _flat(uid) == flat:
            return uid
    raise KbError(f"考点不存在：{raw}。编号形如 S2-15.1.a；"
                  f"整库编号见 knowledge_base/{INDEX_FILE}，也可以先 kb-search 关键词")


def point_text(uid, cur: Curriculum = None) -> dict:
    """一条考点的完整 markdown——与语料里那一段出自同一个渲染函数。"""
    cur = cur or Curriculum.load(strict=False)
    real = find_uid(uid, cur)
    kp = cur.kp_index()[real]
    ch = cur.chapters[kp.chapter]
    return {"uid": kp.uid, "title": kp.title, "level": kp.level, "subject": ch.subject,
            "chapter": ch.id, "chapter_title": ch.title, "section": kp.section_title,
            "confidence": kp.confidence, "explained": kp.explained,
            "file": f"{CORPUS_DIR}/{chapter_filename(ch)}", "anchor": f"### {kp.uid}",
            "questions": len(cur.questions_of(kp_uid=kp.uid)),
            "sibling_kps": len(ch.knowledge_points), "markdown": kp_section(cur, kp)}
