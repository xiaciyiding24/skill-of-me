# -*- coding: utf-8 -*-
"""官方考试大纲（2026年度修订）解析与考点地图。

这是整个技能"不编造"的地基：每条知识点都挂在一个**官方考点编号**（如 4.5.c）上，
编号、能力等级（掌握/理解/了解）、考点表述原文都取自协会发布的大纲表格。
考生看到的每条考点都能回指大纲；技能自撰的讲解内容属于另一层，两者在数据里
分开存放，讲解一律标 `needs-verify`，直到使用者对照官方教材确认。

为什么必须按"表格"而不是按"文本"来解析。大纲 PDF 正文是一张四列窄表：
章名 | 节名 | 编号 | 能力等级＋考点表述。两个坑：

1. **翻页串列**。同一行被劈成两半时，顺序抽取会把两列的尾巴粘成一句——实测出现
   过 `体系 责`：前者是节名"组织架构及制度体系"的尾巴，后者是考点"……主要职责"的
   尾巴。按纯文本处理就会把"体系"吞进考点表述里，考生背到一句被污染的大纲原文，
   而这条错误会顺着组卷、错题本一路传到成绩单。
2. **单元格垂直居中**。"编号"格子在它那一行的行带里是居中的，所以某条考点的第一
   句表述可能出现在编号的**上一行**（实测 S1 的 1.3.a）。因此不能拿编号的位置当
   表述的起点，只能拿"每条表述必以能力等级词开头"这个硬锚去切块，再用编号序列
   逐一对齐——两边条数必须相等，否则报错。

所以抽取阶段用 layout 模式保留列位置，解析阶段按列把一行切成三股文本流：
章名流、节名流、表述流（编号混在表述流里，用正则在流内切出）。列边界不是猜的，
是实测的：章名格起点 0~2，节名格起点 7~8，编号列起点 18~20、表述续行 20~26。

章名与节名都不从碎片还原成"结构"，而由编号列的官方编号定结构：考点 4.5.c 一定
属于第 4 章第 5 节。解析出的节名标签按文档顺序与"编号里出现过的 (章,节) 序列"
一一配对，标签号必须等于编号里的节号；章名则取调用方声明（exam_config.json 的
chapters），两边必须完全对上。对不上就抛错——宁可不生成，也不要出一个章节错位
的考点地图。
"""
from __future__ import annotations

import re

LEVELS = ("掌握", "理解", "了解")
CN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8,
          "九": 9, "十": 10, "十一": 11, "十二": 12, "十三": 13, "十四": 14,
          "十五": 15, "十六": 16, "十七": 17, "十八": 18, "十九": 19, "二十": 20}

# 考点编号：[章.]节[-节][.]字母。编号可能整段落在表述流里（"2.8-10" 换行 ".a"），
# 所以字母是可选项：没有字母时，必须紧跟能力等级词才算编号，避免把"3.5倍"当编号。
ID_SCAN = re.compile(r"(?<![\dA-Za-z.])(\d{1,2}(?:\.\d{1,2})?(?:-\d{1,2})?)"
                     r"(?:\s*[.、．]\s*([a-z])|\s*[.、．]?(?=掌握|理解|了解))")
BARE_LETTER_RE = re.compile(r"\.?\s*([a-z])\s*\d{0,2}")
# 脚注上标也可能紧贴编号字母："8.3.c6 理解《中国共产党纪律处分条例》…"
FOOTNOTE_AFTER_ID = re.compile(r"\s*[.、．]?\s*\d{1,2}\s*(?=掌握|理解|了解)")
CHAPTER_RE = re.compile(r"^((?:二十)?[一二三四五六七八九十]{1,2})、(.*)$", re.S)
SECTION_RE = re.compile(r"^(\d{1,2}(?:-\d{1,2})?)[.、．]\s*(?!\d)(.*)$", re.S)
TABLE_START = re.compile(r"编号.*能力等级|能力等级.*编号")
TABLE_END = "其他参考法律法规"
PAGE_MARK_RE = re.compile(r"^<<<PAGE\s*\d+>>>$")
COLUMN_GAP = 2          # 列边界＝≥2 个连续空格；单元格内部的对齐空格只有 1 个
TOLERANCE = 2           # 判定格子属于编号列的列位容差（字符宽）
SECTION_COLUMN_MIN = 5  # 章名列实测 0~2、节名列实测 7~8，取中点做硬分界


class OutlineError(ValueError):
    pass


def chapter_uid(subject: str, number: int) -> str:
    return f"{subject}-C{int(number):02d}"


def kp_uid(subject: str, outline_no: str) -> str:
    """官方编号即考点主键：S1-4.5.c。可回指大纲，天然不重号。"""
    return f"{subject}-{outline_no}"


def chapter_of_kp(outline_id: str) -> int:
    return int(str(outline_id).split(".")[0].split("-")[0])


def section_of_kp(outline_id: str) -> str:
    parts = str(outline_id).split(".")
    return parts[1] if len(parts) > 2 else ""


# ---------------------------------------------------------------- 版面还原


def _cells(line: str) -> list:
    """把一行版面文本切成 [(列起点, 格子文字)]。

    只承认"≥2 个连续空格"为列边界：PDF 为了两端对齐会在单元格内部塞空格
    （实测 '投 后管 理模'），单空格必须当作同一格的文字接着读。
    """
    out, i, n = [], 0, len(line)
    while i < n:
        while i < n and line[i] == " ":
            i += 1
        if i >= n:
            break
        j = i
        while j < n:
            if line[j] != " ":
                j += 1
                continue
            k = j
            while k < n and line[k] == " ":
                k += 1
            if k - j >= COLUMN_GAP and k < n:
                break
            j = k
        out.append((i, line[i:j].strip()))
        i = j
    return out


def _pages(text: str) -> list:
    """版面文本 → 每页的有效行。保留列位置；前言、页码、表头、参考法规一律不进。"""
    pages, current = [], []
    for raw in text.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if PAGE_MARK_RE.match(stripped):
            if current:
                pages.append(current)
                current = []
            continue
        if stripped.startswith(TABLE_END):
            break                       # 表格到此结束，后面是参考法规清单
        if not stripped or re.fullmatch(r"\d{1,3}", stripped):
            continue
        # 表头行必须先判：它自己就以"章名"开头，放在下面的过滤之后会永远命中不了，
        # 于是前面的"一、总体目标/二、能力等级"这类前言就被当成第一章收进来了。
        if TABLE_START.search(stripped):
            pages, current = [], []     # 真正的表格从这一行才开始
            continue
        if stripped.startswith(("对应教材", "章名", "节名", "能力等级")):
            continue
        current.append(line)
    if current:
        pages.append(current)
    return pages


def _desc_columns(pages: list) -> list:
    """每页"考点编号打头的格子"的列起点中位数，就是该页编号列的位置。"""
    cols = []
    for page in pages:
        hits = [start for line in page
                for start, cell in _cells(line) if ID_SCAN.match(cell)]
        hits.sort()
        cols.append(hits[len(hits) // 2] if hits else None)
    known = [c for c in cols if c is not None]
    fallback = sorted(known)[len(known) // 2] if known else 0
    return [c if c is not None else fallback for c in cols]


def _route_cells(cells: list, col: int) -> tuple:
    """把一行的格子归到三列：(章名流, 节名流, 表述流)。

    本行若有编号打头的格子，它和它右边的都算表述流——表头列永远在它左边。
    没有编号时（跨页的半截句子）退回按列位判断：≥ 编号列左边界进表述流，
    ≥ SECTION_COLUMN_MIN 进节名流，更左的是章名流。
    """
    first_id = next((i for i, (_s, c) in enumerate(cells) if ID_SCAN.match(c)), None)
    chapter, section, desc = [], [], []
    for i, (start, cell) in enumerate(cells):
        if not cell:
            continue
        if (first_id is not None and i >= first_id) or start >= col - TOLERANCE:
            desc.append(cell)
        elif start >= SECTION_COLUMN_MIN:
            section.append(cell)
        else:
            chapter.append(cell)
    return chapter, section, desc


# ---------------------------------------------------------------- 拼装


def _tight(parts) -> str:
    return re.sub(r"\s+", "", "".join(parts))


class _Section:
    """节名格里的碎片：首格带节号，后续碎片是换行剩下的半截标题。"""
    __slots__ = ("number", "parts")

    def __init__(self, number, first=""):
        self.number, self.parts = number, [first]

    @property
    def title(self) -> str:
        return _tight(self.parts)


class _Chapter:
    __slots__ = ("number", "parts")

    def __init__(self, number, first=""):
        self.number, self.parts = number, [first]

    @property
    def title(self) -> str:
        return _tight(self.parts)


def _scan_ids(desc_cells: list) -> tuple:
    """表述流 → (编号序列, 去掉编号后的文字碎片)。

    三种脏东西必须分开处理，都是实测遇到的：
    - 一格可能塞两个编号（"…企业清算的类型7.5.b 理解清算退出的流程"）；
    - 字母被排到下一行的（"2.8-10" … ".a"）先记 letter=None，
      遇到孤立的字母格再回填给最近的那个缺字母编号；
    - 脚注上标会和表述粘成 "1 掌握公募基金从业人员…"。真编号一定带节号
      （"4.5" 这种有点的形式），所以"纯数字＋等级词"判定为脚注，数字删掉、
      文字留下。
    """
    ids, pieces = [], []
    for cell in desc_cells:
        bare = BARE_LETTER_RE.fullmatch(cell.strip())
        if bare and any(i["letter"] is None for i in ids):
            for row in reversed(ids):
                if row["letter"] is None:
                    row["letter"] = bare.group(1)
                    break
            continue
        pos = 0
        for m in ID_SCAN.finditer(cell):
            pieces.append(cell[pos:m.start()])
            pos = m.end()
            if m.group(2) is None and "." not in m.group(1):
                continue                        # 脚注上标，不是编号
            ids.append({"number": m.group(1), "letter": m.group(2)})
            if m.group(2):
                fn = FOOTNOTE_AFTER_ID.match(cell, pos)
                if fn:
                    pos = fn.end()              # 紧贴编号的脚注上标
        pieces.append(cell[pos:])
    missing = [i["number"] for i in ids if i["letter"] is None]
    if missing:
        raise OutlineError(f"编号缺字母后缀：{missing[:6]}，孤立的字母格没回填上")
    return ids, [p for p in pieces if p]


def _split_blocks(pieces: list) -> tuple:
    """文字碎片拼成表述流，再按能力等级词切块——每块就是一条考点的表述。

    顺手抹掉所有空白：PDF 为了两端对齐会在单元格内部塞空格（'投 后管 理模'），
    那些空格不是原文的一部分，留着会把考点表述切成读不通的碎片。
    """
    full = re.sub(r"\s+", "", "".join(pieces))
    starts, i = [], 0
    while i < len(full):
        hit = next((lv for lv in LEVELS if full.startswith(lv, i)), None)
        if hit:
            starts.append(i)
            i += len(hit)
        else:
            i += 1
    return full, starts


def parse_layout(text: str) -> dict:
    """版面文本 → 考点行 + 章标签 + 节标签 + 三条原文流（供回指校验）。"""
    pages = _pages(text)
    columns = _desc_columns(pages)
    chapters, sections, desc_cells = [], [], []
    chapter = section = None
    for pi, page in enumerate(pages):
        for line in page:
            cells = [c for c in _cells(line) if c[1]]
            ch_flow, sec_flow, desc_flow = _route_cells(cells, columns[pi])
            desc_cells.extend(desc_flow)
            for cell in ch_flow:
                mc = CHAPTER_RE.match(cell)
                if mc:
                    chapter = _Chapter(CN_NUM.get(mc.group(1), 0), mc.group(2))
                    chapters.append(chapter)
                elif chapter is None:
                    raise OutlineError(
                        f"章名流出现无主文本（第 {pi + 1} 页）：{cell[:30]!r}")
                else:
                    chapter.parts.append(cell)
            for cell in sec_flow:
                ms = SECTION_RE.match(cell)
                if ms:
                    section = _Section(ms.group(1), ms.group(2))
                    sections.append(section)
                elif section is None:
                    raise OutlineError(
                        f"节名流出现无主文本（第 {pi + 1} 页）：{cell[:30]!r}")
                else:
                    section.parts.append(cell)
    ids, pieces = _scan_ids(desc_cells)
    full, starts = _split_blocks(pieces)
    if len(ids) != len(starts):
        pos = starts[len(ids)] if len(starts) > len(ids) else len(full)
        raise OutlineError(
            f"编号 {len(ids)} 条与能力等级块 {len(starts)} 块对不上，"
            f"分歧处：…{full[max(0, pos - 30):pos + 30]}…")
    rows = [{"outline_id": f"{ids[i]['number']}.{ids[i]['letter']}",
             "number": ids[i]["number"], "letter": ids[i]["letter"],
             "level": full[starts[i]:starts[i] + 2],
             "statement": full[starts[i] + 2:starts[i + 1] if i + 1 < len(starts)
                              else len(full)]}
            for i in range(len(ids))]
    return {"rows": rows, "chapters": chapters, "sections": sections,
            "desc_flat": full,
            "sec_flat": _tight([cell for s in sections for cell in s.parts]),
            "ch_flat": _tight([cell for c in chapters for cell in c.parts])}


# ---------------------------------------------------------------- 组装地图


def parse_outline(text: str, subject: str, subject_name: str, chapters: list) -> dict:
    """官方大纲版面文本 → 章/节/考点三层地图。

    chapters: exam_config 里声明的 [{"number":1,"title":"金融市场与资产管理"}, ...]。
    骨架由官方编号定：4.5.c 一定在第 4 章第 5 节；节名标签按文档顺序与编号里出现过
    的 (章, 节) 序列一一配对，标签号必须等于编号里的节号。任何一处对不上就抛错——
    宁可不生成，也不要出一个章节错位的考点地图。
    """
    parsed = parse_layout(text)
    rows, labels = parsed["rows"], parsed["sections"]
    if not rows:
        raise OutlineError(f"{subject} 大纲解析结果为空，检查输入是否为大纲表格正文")
    declared = {int(c["number"]): c["title"] for c in chapters}
    tree = {n: {"number": n, "title": t, "uid": chapter_uid(subject, n),
                "subject": subject, "sections": []} for n, t in declared.items()}

    keys = []
    for row in rows:
        ch_no = chapter_of_kp(row["outline_id"])
        sec_no = section_of_kp(row["outline_id"])
        if ch_no not in declared:
            raise OutlineError(f"{subject} 考点 {row['outline_id']} 落在声明章节之外")
        if not sec_no:
            raise OutlineError(f"{subject} 考点 {row['outline_id']} 没有节号，无法归位")
        if not keys or keys[-1] != (ch_no, sec_no):
            keys.append((ch_no, sec_no))
    if len(keys) != len(labels):
        raise OutlineError(
            f"{subject} 编号里出现 {len(keys)} 个节，表头解析到 {len(labels)} 个节名标签，"
            f"对不上。\n  编号侧：{keys}\n  标签侧："
            f"{[(s.number, s.title[:12]) for s in labels]}")
    titles = {}
    for (ch_no, sec_no), lab in zip(keys, labels):
        if lab.number != sec_no:
            raise OutlineError(f"{subject} 第 {ch_no} 章：考点编号的节号是 {sec_no}，"
                               f"节名标签却是 {lab.number}（{lab.title[:20]}）")
        titles[(ch_no, sec_no)] = lab.title or sec_no

    for row in rows:
        oid = row["outline_id"]
        ch = tree[chapter_of_kp(oid)]
        sec_no = section_of_kp(oid)
        node = next((s for s in ch["sections"] if s["outline_section"] == sec_no), None)
        if node is None:
            node = {"outline_section": sec_no, "title": titles[(ch["number"], sec_no)],
                    "kps": []}
            ch["sections"].append(node)
        node["kps"].append({
            "outline_id": oid, "uid": kp_uid(subject, oid), "level": row["level"],
            "statement": row["statement"], "chapter_uid": ch["uid"],
            "chapter_number": ch["number"], "section_title": node["title"]})
    out = {"subject": subject, "subject_name": subject_name,
           "outline_version": "基金从业资格考试大纲（2026年度修订）",
           "chapters": [tree[n] for n in sorted(tree)]}
    _validate(out, subject, parsed)
    return out


def _norm_title(text) -> str:
    return re.sub(r"[、，。（）：:\s]", "", str(text))


def _validate(outline: dict, subject: str, parsed: dict) -> None:
    """解析完必须自检。每一条都是实测踩过的坑，不是想象出来的规则。"""
    problems = []
    pdf_chapters = parsed["chapters"]
    if len(pdf_chapters) != len(outline["chapters"]):
        problems.append(f"表头解析到 {len(pdf_chapters)} 章，声明的是 "
                        f"{len(outline['chapters'])} 章")
    for ch in outline["chapters"]:
        kps = flatten_kps(ch)
        if not kps:
            problems.append(f"{ch['uid']} 没有解析到任何考点")
        got = next((c.title for c in pdf_chapters if c.number == ch["number"]), "")
        if _norm_title(ch["title"]) != _norm_title(got):
            problems.append(f"{ch['uid']} 章名与大纲表头不一致：声明 {ch['title']} / "
                            f"表头 {got or '（未解析到）'}")
        for s in ch["sections"]:
            t = s["title"]
            if len(t) < 4:
                problems.append(f"{ch['uid']} 第 {s['outline_section']} 节节名过短："
                                f"{t!r}，八成是碎片没归位")
            elif t not in parsed["sec_flat"]:
                problems.append(f"{ch['uid']} 第 {s['outline_section']} 节节名不在节名流里：{t}")
            prev_letter = ""
            for k in s["kps"]:
                if k["level"] not in LEVELS:
                    problems.append(f"{k['uid']} 能力等级异常：{k['level']}")
                if len(k["statement"]) < 4:
                    problems.append(f"{k['uid']} 考点表述为空或过短：{k['statement']!r}")
                elif k["statement"] not in parsed["desc_flat"]:
                    problems.append(f"{k['uid']} 考点表述不是表述流的连续片段："
                                    f"{k['statement'][:40]}")
                letter = k["outline_id"].rsplit(".", 1)[1]
                if letter <= prev_letter:
                    problems.append(f"{k['uid']} 同节内编号不递增（上一条是 {prev_letter}），"
                                    f"列位或切块可能错位")
                prev_letter = letter
    if problems:
        raise OutlineError(f"{subject} 大纲解析自检未通过：\n  " + "\n  ".join(problems[:20]))


def flatten_kps(chapter: dict) -> list:
    return [k for s in chapter.get("sections", []) for k in s.get("kps", [])]


def flatten(outline: dict) -> list:
    return [k for c in outline["chapters"] for k in flatten_kps(c)]


def stats(outline: dict) -> dict:
    kps = flatten(outline)
    by_level = {}
    for k in kps:
        by_level[k["level"]] = by_level.get(k["level"], 0) + 1
    return {"subject": outline["subject"], "subject_name": outline["subject_name"],
            "chapters": len(outline["chapters"]),
            "sections": sum(len(c["sections"]) for c in outline["chapters"]),
            "kps": len(kps), "by_level": by_level,
            "by_chapter": {c["uid"]: {"title": c["title"], "sections": len(c["sections"]),
                                      "kps": len(flatten_kps(c))}
                           for c in outline["chapters"]}}
