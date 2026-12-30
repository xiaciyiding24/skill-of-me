# -*- coding: utf-8 -*-
"""知识库导出：Obsidian / Dify / ima 三种落点，外加错题入知识库。

为什么要分三家写，而不是一份通用 md 到处贴：三家的检索方式根本不同。

- **Obsidian** 靠双链和 frontmatter 属性成图。链接是资产，考点编号当页名、
  章节回指、同节考点横向串起来，图谱才有意义。
- **Dify** 靠向量分块召回。每个分块必须自包含，"见第 3 章"这种指代在召回后
  是无意义碎片，所以每条考点前面都要重述科目与章节上下文；双链是噪声。
- **ima** 客户端只能手动拖文件夹（官方没有开放上传 API，别编接口）。所以
  产出是平铺、按名字就能排序的一堆 .md，配一张导入清单。

三条硬约束：
1. **诚实标注跟着走。** 每条考点笔记的 frontmatter 里带 confidence，正文里带
   "自主撰写、未与教材核对"，用户把知识库分享出去时这句话还在。
2. **不替用户抄教材。** 协会统编教材与大纲受著作权保护（见 exam_config 的
   copyright_caution）。导出内容只含考点编号、能力等级和技能自撰讲解；导入说明
   让用户自己把教材/法规原文作为**查证依据**，不鼓励整段扫描进知识库。
3. **不写任何密钥。** Dify 只给接口形态和操作步骤，API Key 由用户自己拿着。
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from . import review, store

ILLEGAL = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
KIND_NOTE = ("内容来源：技能依据中国证券投资基金业协会官方考试大纲自主撰写的讲解与练习题，"
             "标记为 needs-verify，尚未与现行官方统编教材逐条核对；考点编号与能力等级取自大纲，"
             "可逐条回指原文。官方不公布真题、题库与样题。")


# ------------------------------------------------------------------ 小工具


def safe_name(name: str, maxlen: int = 70) -> str:
    """文件名去掉跨平台禁字符。用户会把库拷到手机/U 盘，不能只保证 Windows 能写。"""
    s = ILLEGAL.sub(" ", str(name)).strip().strip(".")
    s = re.sub(r"\s+", " ", s)
    return (s[:maxlen] or "未命名")


def _dump(value) -> str:
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return json.dumps(str(value), ensure_ascii=False)


def _yaml(rows) -> str:
    """手写 YAML frontmatter，只支持标量和字符串列表——够用，且不依赖 pyyaml。

    值统一走 json.dumps：JSON 的双引号标量是合法 YAML 标量，中文、冒号、
    井号都不会把结构搞坏（frontmatter 解析失败在 Obsidian 里是静默的，
    属性面板直接空掉，很难发现）。
    """
    out = ["---"]
    for key, value in rows:
        if isinstance(value, (list, tuple)):
            if not value:
                continue
            out.append(f"{key}:")
            out += [f"  - {_dump(v)}" for v in value]
        else:
            out.append(f"{key}: {_dump(value)}")
    out.append("---")
    return "\n".join(out)


def _kp_link(kp) -> str:
    return f"[[{safe_name(kp.uid)}|{kp.uid}]]"


def _file(base, rel: str, text: str) -> str:
    """rel 可以带子目录（"章节/xxx.md"），目录自动建。"""
    p = base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return str(p)


def _chapters(curriculum, subjects) -> list:
    chs = curriculum.chapters_of(subjects)
    return sorted(chs, key=lambda c: (c.subject, c.number))


def _kp_tags(kp) -> list:
    tags = ["基金从业/考点", kp.subject, kp.level, kp.confidence]
    for t in (kp.tags or [])[:6]:
        clean = str(t).replace(" ", "-")
        if clean and f"标签/{clean}" not in tags:
            tags.append(f"标签/{clean}")
    return tags


def _cell(text) -> str:
    """表格单元：竖线会截断列，换行会截断行，两者都得先收掉。"""
    return str(text).replace("|", r"\|").replace("\r", " ").replace("\n", "<br>")


def kp_body_md(kp, ch, subject_name: str = "", heading: bool = True, base: str = "#") -> str:
    """考点正文（不含 frontmatter）。Obsidian 与 Dify 共用，链接部分各自补。

    `base` 是这一条考点的标题层级：单页导出用 `#`，包内知识库把整章合成一个文件，
    考点就得退到 `##`/`###`，否则一个文件里出现多个 H1、目录结构全平。
    小节标题统一在 base 下面一级，调用方只决定入口层级。
    """
    sub = base + "#"
    L = []
    if heading:
        L.append(f"{base} {kp.uid}　{kp.title}〔{kp.level}〕")
    L.append(f"> {KIND_NOTE}")
    L.append("")
    L.append(f"- 科目：{ch.subject} {subject_name}".rstrip())
    L.append(f"- 章节：{ch.subject} 第 {ch.number} 章 {ch.title}")
    if kp.section_title:
        L.append(f"- 大纲小节：{kp.section_title}")
    L.append(f"- 官方考点编号：{kp.uid}（大纲条目 {kp.outline_id}）")
    L.append(f"- 能力等级：{kp.level}｜内容置信度：{kp.confidence}")
    L.append("")
    L.append(f"{sub} 大纲表述")
    L.append(kp.title)
    if kp.explanation:
        L += ["", f"{sub} 讲解", kp.explanation]
    if kp.key_points:
        L += ["", f"{sub} 要点"] + [f"{i}. {v}" for i, v in enumerate(kp.key_points, 1)]
    if kp.common_traps:
        L += ["", f"{sub} 易错提醒"] + [f"- {t}" for t in kp.common_traps]
    if kp.numbers:
        L += ["", f"{sub} 须记住的数值与时限", "", "| 项目 | 口径 |", "| --- | --- |"]
        L += [f"| {_cell(n.get('item', ''))} | {_cell(n.get('value', ''))} |" for n in kp.numbers]
    if kp.formulas:
        L += ["", f"{sub} 公式", "", "| 名称 | 表达 |", "| --- | --- |"]
        L += [f"| {_cell(f.get('name', ''))} | {_cell(f.get('expr', ''))} |" for f in kp.formulas]
    if kp.memory_aids:
        L += ["", f"{sub} 记忆抓手"] + [f"- {m}" for m in kp.memory_aids]
    if kp.legal_basis:
        L += ["", f"{sub} 依据（回查法规原文用）"] + [f"- {b}" for b in kp.legal_basis]
    if kp.examples:
        L += ["", f"{sub} 举例"] + [f"- {e}" for e in kp.examples]
    return "\n".join(L) + "\n"


def _error_note_body(q, e, curriculum) -> str:
    L = [f"# 错题　{e['question_id']}", "", f"> {KIND_NOTE}", "",
         "## 题干", q.stem if q else "（该题已不在当前题库）"]
    if q:
        L += ["", "## 选项"] + [f"- {k}．{v}" for k, v in sorted(q.options.items())]
    L += ["", f"- 我的作答：{'、'.join(e.get('answered_display', [])) or '未作答'}",
          f"- 正确答案：{''.join(sorted(q.answer)) if q else '?'}",
          "", "## 解析", (q.analysis if q else "")]
    if e.get("kp_ids"):
        L += ["", "## 挂靠考点"] + [f"- {k}" for k in e["kp_ids"]]
    L += ["", "## 复习状态",
          f"- 累计错 {e.get('wrong_count', 1)} 次，当前连对 {e.get('correct_streak', 0)} 次",
          f"- 首次错误 {e.get('first_wrong', '')}｜最近错误 {e.get('last_wrong', '')}",
          f"- 下次复习 {e.get('next_review', '')}｜状态 {e.get('status', 'open')}",
          "- 间隔阶梯：1/2/4/7/15/30 天，连对 3 次且走完最长间隔才算掌握"]
    if e.get("note"):
        L += ["", "## 我的批注", e["note"]]
    return "\n".join(L) + "\n"


def _error_entries(subjects=None) -> list:
    entries = [e for e in review.all_entries()
               if not subjects or e.get("subject") in set(subjects)]
    return sorted(entries, key=lambda e: (e.get("subject", ""), e.get("chapter", ""),
                                          e["question_id"]))


# ------------------------------------------------------------------ Obsidian


def obsidian(curriculum, subjects=None, root=None, with_errors=True) -> dict:
    """生成 Obsidian vault：一个考点一页，章节页和 MOC 用双链串起来。"""
    root = Path(root) if root else store.data_dir() / "kb" / "obsidian"
    vault = root / "基金从业考试"
    chs = _chapters(curriculum, subjects)
    made = {"vault": str(vault), "kp_notes": 0, "chapter_notes": 0, "error_notes": 0}
    subj_names = curriculum.subjects()

    for ch in chs:
        rel = f"{safe_name(ch.subject + ' ' + subj_names.get(ch.subject, {}).get('name', ''))}/" \
              f"章节/{safe_name(f'{ch.subject} 第{ch.number}章 {ch.title}')}.md"
        L = [_yaml([("type", "章节"), ("uid", ch.id), ("subject", ch.subject),
                    ("number", ch.number), ("title", ch.title), ("kp_count", ch.kp_count),
                    ("mastery_count", ch.mastery_count), ("est_minutes", ch.est_minutes),
                    ("weight_hint", ch.weight_hint or ""), ("confidence", "needs-verify"),
                    ("tags", ["基金从业/章节", ch.subject])]), ""]
        L.append(f"# {ch.subject} 第 {ch.number} 章　{ch.title}")
        L.append(f"> {KIND_NOTE}")
        if ch.summary:
            L += ["", "## 本章在考什么", ch.summary]
        L += ["", f"## 考点清单（{ch.kp_count} 条，其中「掌握」{ch.mastery_count} 条）"]
        by_section = {}
        for k in ch.knowledge_points:
            by_section.setdefault(k.section_title or "（大纲未分节）", []).append(k)
        for sec, kps in by_section.items():
            L.append(f"\n### {sec}")
            for k in kps:
                L.append(f"- {_kp_link(k)}　{k.title}〔{k.level}〕")
        L += ["", "## 学习", f"- 建议时长：{ch.est_minutes} 分钟",
              f"- 章末测：在技能里发起 `{ch.id} 章末测`（5-20 题，按本章考点出）",
              "- 学完把本页勾掉：Ctrl+P → 无；本页仅作导航，做题与判分都回技能里。"]
        _file(vault, rel, "\n".join(L) + "\n")
        made["chapter_notes"] += 1

        for k in ch.knowledge_points:
            rel = (f"{safe_name(ch.subject + ' ' + subj_names.get(ch.subject, {}).get('name', ''))}/"
                   f"考点/{safe_name(k.uid)}.md")
            body = kp_body_md(k, ch, subj_names.get(ch.subject, {}).get("name", ""))
            siblings = [x for x in ch.knowledge_points
                        if x.uid != k.uid and x.section_title and x.section_title == k.section_title]
            links = ["", "## 关联", f"- 所属章节：[[{safe_name(f'{ch.subject} 第{ch.number}章 {ch.title}')}]]"]
            if siblings:
                links.append("- 同小节考点：" + "、".join(_kp_link(x) for x in siblings[:8]))
            if k.tags:
                links.append("- 标签：" + " ".join(f"#{str(t).replace(' ', '-')}" for t in k.tags[:8]))
            fm = _yaml([("type", "考点"), ("uid", k.uid), ("outline_id", k.outline_id),
                        ("subject", ch.subject), ("chapter", ch.id), ("chapter_title", ch.title),
                        ("section", k.section_title or ""), ("level", k.level),
                        ("confidence", k.confidence), ("title", k.title),
                        ("aliases", [f"{k.uid} {k.title}"]), ("tags", _kp_tags(k))])
            _file(vault, rel, fm + "\n\n" + body + "\n".join(links) + "\n")
            made["kp_notes"] += 1

    if with_errors:
        entries = _error_entries(subjects)
        for e in entries:
            q = curriculum.questions.get(e["question_id"])
            fm = _yaml([("type", "错题"), ("question_id", e["question_id"]),
                        ("subject", e.get("subject", "")), ("chapter", e.get("chapter", "")),
                        ("wrong_count", e.get("wrong_count", 1)),
                        ("correct_streak", e.get("correct_streak", 0)),
                        ("next_review", e.get("next_review", "")), ("status", e.get("status", "open")),
                        ("kp_ids", list(e.get("kp_ids", []))),
                        ("confidence", (q.confidence if q else "needs-verify")),
                        ("tags", ["基金从业/错题", e.get("subject", "")])])
            _file(vault, f"错题/{safe_name(e['question_id'])}.md",
                  fm + "\n\n" + _error_note_body(q, e, curriculum))
            made["error_notes"] += 1

    _obsidian_moc(vault, curriculum, chs, subj_names, made)
    return made


def _obsidian_moc(vault, curriculum, chs, subj_names, made) -> None:
    L = [_yaml([("type", "MOC"), ("title", "基金从业考试 · 总览"),
                ("tags", ["基金从业/MOC"]), ("generated", store.today().isoformat())]), "",
         "# 基金从业考试 · 知识库总览", f"> {KIND_NOTE}", ""]
    by_subject = {}
    for ch in chs:
        by_subject.setdefault(ch.subject, []).append(ch)
    for code, rows in sorted(by_subject.items()):
        name = subj_names.get(code, {}).get("name", code)
        L.append(f"## {code}　{name}")
        L.append(f"共 {len(rows)} 章 / {sum(c.kp_count for c in rows)} 条考点，"
                 f"建议合计 {sum(c.est_minutes for c in rows)} 分钟。")
        for ch in rows:
            L.append(f"- [[{safe_name(f'{ch.subject} 第{ch.number}章 {ch.title}')}]]"
                     f"（{ch.kp_count} 考点，掌握 {ch.mastery_count}）")
        L.append("")
    L += ["## 错题", "- 错题目录：`错题/`，一条错题一页，页头有下次复习日期与状态。",
          "  错题由技能在交卷后自动写入，导出时刷新。",
          "", "## 这份库怎么用",
          "- 学习顺序、章末测、模考、判分、间隔复习全部在技能（cli.py）里进行；"
          "本库是**读书笔记与查证底稿**，不是第二个计划表。",
          "- 每条考点都标了 needs-verify。核对过教材的，把该页 frontmatter 的 "
          "`confidence` 改成 `textbook-aligned`，技能重新装载时会认这个状态。",
          "- 官方教材与大纲受著作权保护，别把教材正文整段抄进来；"
          "需要抄的是**你自己的**推导和错题订正。"]
    if made.get("error_notes") is not None:
        L.append(f"- 本次导出：{made['kp_notes']} 条考点页、{made['chapter_notes']} 个章节页、"
                 f"{made['error_notes']} 条错题页。")
    _file(vault, "00 总览.md", "\n".join(L) + "\n")


# ------------------------------------------------------------------ Dify


def dify(curriculum, subjects=None, root=None, with_errors=True) -> dict:
    """生成 Dify 知识库导入包：一章一个文档，分块自包含。"""
    root = Path(root) if root else store.data_dir() / "kb" / "dify"
    out = root / "fund-exam"
    chs = _chapters(curriculum, subjects)
    subj_names = curriculum.subjects()
    made = {"dir": str(out), "documents": 0, "error_documents": 0}

    for ch in chs:
        name = subj_names.get(ch.subject, {}).get("name", "")
        L = [f"# {ch.subject} {name}　第 {ch.number} 章　{ch.title}", "",
             f"> {KIND_NOTE}", ""]
        if ch.summary:
            L += ["## 本章概述", ch.summary, ""]
        for k in ch.knowledge_points:
            # 每条考点自带完整上下文：Dify 召回的是分块，"同上""见前节"在库里没有意义
            L.append(f"## 【{ch.subject} 第 {ch.number} 章 {ch.title}｜{k.uid}｜{k.level}】{k.title}")
            L.append("")
            L.append(kp_body_md(k, ch, name, heading=False))
            L.append("")
        _file(out, f"chapters/{safe_name(f'{ch.subject}-C{ch.number:02d} {ch.title}')}.md",
              "\n".join(L))
        made["documents"] += 1

    if with_errors:
        entries = _error_entries(subjects)
        if entries:
            by_subject = {}
            for e in entries:
                by_subject.setdefault(e.get("subject", "?"), []).append(e)
            for code, rows in sorted(by_subject.items()):
                L = [f"# {code} 错题订正（{len(rows)} 题）", "", f"> {KIND_NOTE}", ""]
                for e in rows:
                    q = curriculum.questions.get(e["question_id"])
                    ch = curriculum.chapters.get(e.get("chapter", ""))
                    L.append(f"## {e['question_id']}｜{ch.title if ch else e.get('chapter', '')}"
                             f"｜错 {e.get('wrong_count', 1)} 次｜下次复习 {e.get('next_review', '')}")
                    L.append("")
                    L.append(_error_note_body(q, e, curriculum).split("\n", 2)[-1])
                _file(out, f"errors/{safe_name(f'{code}-错题订正')}.md", "\n".join(L))
                made["error_documents"] += 1

    _dify_readme(out, curriculum, chs, made)
    return made


def _dify_readme(out, curriculum, chs, made) -> None:
    kp_n = sum(c.kp_count for c in chs)
    L = ["# Dify 知识库导入说明", "", f"> {KIND_NOTE}", "",
         f"本次导出 {made['documents']} 个章节文档（{kp_n} 条考点）"
         f"和 {made['error_documents']} 个错题文档，都在本目录里。", "",
         "## 手动导入（最省事）",
         "1. Dify → 知识库 → 创建知识库，名字如 `基金从业考试`。",
         "2. 添加文档 → 上传文件 → 选中 `chapters/` 里全部 .md。",
         "3. 分段设置：选**按分隔符/标题分段**，分隔符用 `## `（一条考点一个块），"
         "块长建议 500-800 字；错题文档同理。",
         "4. 索引方式：向量索引（或混合检索）+ 你已有的 embedding 模型；"
         "召回测试用一条考点编号（如 `S2-12.2.d`）验一下能不能命中。",
         "5. 检索参数建议 top-k 4-6，score 阈值先放开，看召回质量再收。",
         "", "## 用 API 导入（要自动化才需要）",
         "Dify 提供 Dataset API：先建知识库拿 `dataset_id`，再按文件建文档"
         "（`POST /v1/datasets`、`POST /v1/datasets/{dataset_id}/document/create-by-file`，"
         "鉴权用 `Authorization: Bearer <Dataset API Key>`）。",
         "具体路径与字段以你部署的 Dify 版本接口文档为准。",
         "**API Key 不要写进技能目录或本包里**，放你自己的环境变量。",
         "", "## 这个库用来干什么",
         "把技能导出的考点/错题当检索底座，让通用 AI 回答时先命中大纲口径，"
         "再展开解释。注意库内所有讲解标 needs-verify——它比裸模型更贴合大纲，"
         "但不等于教材原文，关键数字、时限、费率仍要回教材与法规原文核。",
         ""]
    _file(out, "_导入说明.md", "\n".join(L))


# ------------------------------------------------------------------ ima


def ima(curriculum, subjects=None, root=None, with_errors=True) -> dict:
    """生成 ima 导入包：平铺 .md + 导入清单，用户在客户端整包拖进去。

    ima.copilot 没有开放上传接口，只能在客户端知识库页面手动导入。这里就按
    "手动拖一个文件夹"来组织：不套子目录、文件名带科目与章号（排序稳定），
    一个文件讲一件事，省得用户在客户端里逐个点。
    """
    root = Path(root) if root else store.data_dir() / "kb" / "ima"
    out = root / "基金从业考试"
    chs = _chapters(curriculum, subjects)
    subj_names = curriculum.subjects()
    made = {"dir": str(out), "files": 0}

    for ch in chs:
        name = subj_names.get(ch.subject, {}).get("name", "")
        L = [f"# {ch.subject} {name}　第 {ch.number} 章　{ch.title}", "", f"> {KIND_NOTE}", ""]
        if ch.summary:
            L += ["## 本章概述", ch.summary, ""]
        for k in ch.knowledge_points:
            L.append(f"## 【{k.uid}｜{k.level}】{k.title}")
            L.append("")
            L.append(kp_body_md(k, ch, name, heading=False))
        _file(out, f"{safe_name(f'{ch.subject}-C{ch.number:02d} {ch.title}')}.md", "\n".join(L))
        made["files"] += 1

    entries = _error_entries(subjects) if with_errors else []
    if entries:
        L = [f"# 错题本（{len(entries)} 题）", "", f"> {KIND_NOTE}", ""]
        for e in entries:
            q = curriculum.questions.get(e["question_id"])
            ch = curriculum.chapters.get(e.get("chapter", ""))
            L.append(f"## {e['question_id']}｜{ch.subject if ch else ''} "
                     f"{ch.title if ch else ''}")
            L.append("")
            L.append(_error_note_body(q, e, curriculum).split("\n", 2)[-1])
        _file(out, "_错题本.md", "\n".join(L))
        made["files"] += 1

    L = ["# ima 导入清单", "", f"> {KIND_NOTE}", "",
         f"目录里 {made['files']} 个 .md：每章一份考点笔记"
         + (f"，外加错题本 1 份（{len(entries)} 题）。" if entries else "。"),
         "", "## 怎么进 ima",
         "1. ima 没有开放知识库上传接口，只能在 **ima 客户端**里做：打开知识库 → 导入 → "
         "把本目录的 .md 拖进去（或整文件夹一次性导入）。",
         "2. 建一个专门的知识库，名字如 `基金从业考试`，别和别的资料混在一起——"
         "混了之后检索会被无关内容稀释。",
         "3. 导入完在 ima 里问一条考点编号（如 `S2-12.2.d`）验证命中。",
         "4. 技能每次重新导出都会覆盖本目录，ima 那边需要重新导入或替换；"
         "错题本变动最频繁，建议每次交卷后再导出一次。",
         "", "## 岗位该补什么材料",
         "技能给的地图（考点编号 + 能力等级 + 自主撰写讲解）用来定"
         "**学什么、学到什么程度**；数字、时限、费率、法规口径要回官方教材与法规原文核对。",
         "把你自己买到的统编教材、协会当次公告与大纲 PDF 作为**查证依据**放在手边；"
         "注意教材与大纲受著作权保护，不要整段复制进知识库，也不要对外传播。",
         "各科目对应教材：", ""]
    for code in sorted(subj_names):
        s = subj_names[code]
        L.append(f"- {code}　{s.get('name', '')}：{s.get('textbook', '')}")
    L += ["", "## 用户自材料放哪儿",
          "- 结构化题目（JSON）→ 技能状态目录 `data/imported_questions/`，"
          "技能装载时会校验并并入题库。",
          "- 结构化考点补充（JSON）→ `data/imported_knowledge/`，按 `chapter` + `uid` 叠加到对应考点。",
          "- 散记、讲义、老师给的补充资料 → 直接放 ima 或 Obsidian，不必进技能。",
          ""]
    _file(out, "_导入清单.md", "\n".join(L))
    return made


# ------------------------------------------------------------------ Anki 卡组

ANKI_NOTE = ("导入方法：Anki 桌面版/AnkiDroid → 文件→导入，选择 .txt（分隔符 Tab），"
             "字段映射【正面/背面/标签】。标签含科目与考点编号，可用于按章节筛选。"
             "本卡组内容为技能依据官方大纲自主撰写的讲解，标记 needs-verify，"
             "尚未与官方统编教材逐条核对；官方不公布真题、题库与样题。"
             "数值/时限/费率等关键口径请回教材与法规原文核对后再记。")


def _anki_rows(curriculum, subjects) -> dict:
    """四类卡的数据：数值/公式/口诀/概念，外加错题卡（如有）。"""
    rows = {"数值卡": [], "公式卡": [], "口诀卡": [], "概念卡": []}
    for ch in _chapters(curriculum, subjects):
        for k in ch.knowledge_points:
            if not k.explained:
                continue
            tag = f"fundexam {ch.subject}-{ch.id.split('-C')[1]} needs-verify"
            for n in (k.numbers or []):
                front = f"【数值】{n.get('item', '')}（{k.uid}）"
                rows["数值卡"].append((front, str(n.get("value", "")), tag))
            for f in (k.formulas or []):
                front = f"【公式】{f.get('name', '')}（{k.uid}）"
                rows["公式卡"].append((front, str(f.get("expr", "")), tag))
            for m in (k.memory_aids or []):
                front = f"【口诀】{k.title[:24]}（{k.uid}）"
                rows["口诀卡"].append((front, str(m), tag))
            if k.key_points:
                back = "；".join(str(x) for x in k.key_points[:4])[:400]
                rows["概念卡"].append((f"{k.uid} {k.title}", back, tag))
    return rows


def anki(curriculum, subjects=None, root=None, with_errors=True) -> dict:
    """生成 Anki/类 Anki 应用可导入的 TSV 卡组：正面<Tab>背面<Tab>标签。

    四类卡（数值/公式/口诀/概念）分文件导出，错题卡一条一正面；所有卡带
    科目-章号标签。Anki 的导入器吃 UTF-8 TSV；字段内容里不允许出现裸
    Tab/换行，统一在写盘前压掉。
    """
    # root 语义与 obsidian/dify/ima 一致：export_all 传"专属子目录"，独立调用
    # 不传时落到 data/kb/anki。文件直接平铺在 root 下，不再多套一层目录。
    root = Path(root) if root else store.data_dir() / "kb" / "anki"
    out = root
    rows = _anki_rows(curriculum, subjects)
    made = {"dir": str(out), "cards": 0, "files": []}
    for name, items in rows.items():
        if not items:
            continue
        lines = []
        for front, back, tag in items:
            front = str(front).replace("\t", " ").replace("\n", " ")
            back = str(back).replace("\t", " ").replace("\n", " ")
            lines.append(f"{front}\t{back}\t{tag}")
        p = _file(out, f"{name}.txt", "\n".join(lines) + "\n")
        made["files"].append(p)
        made["cards"] += len(items)
    if with_errors:
        entries = _error_entries(subjects)
        if entries:
            lines = []
            for e in entries:
                q = curriculum.questions.get(e["question_id"])
                front = f"【错题】{(q.stem if q else e['question_id'])[:60]}"
                back = (f"答：{''.join(sorted(q.answer)) if q else '?'}｜"
                        f"解析：{(q.analysis if q else '')[:150]}｜"
                        f"下次复习 {e.get('next_review', '')}")
                lines.append(f"{_clean_anki(front)}\t{_clean_anki(back)}\t"
                             f"fundexam 错题 {e.get('subject', '')}")
            p = _file(out, "错题卡.txt", "\n".join(lines) + "\n")
            made["files"].append(p)
            made["cards"] += len(lines)
    _file(out, "_导入说明.txt", ANKI_NOTE)
    made["files"].append(str(out / "_导入说明.txt"))
    return made


def _clean_anki(s) -> str:
    return str(s).replace("\t", " ").replace("\n", " ").replace("\r", " ")


# ------------------------------------------------------------------ 一把梭


def export_all(curriculum, subjects=None, root=None, targets=("obsidian", "dify", "ima"),
               with_errors=True) -> dict:
    """一次导出各家，返回各自落点与计数。缺哪个 target 就跳过哪个。"""
    root = Path(root) if root else store.data_dir() / "kb"
    out = {}
    for t in targets:
        if t == "obsidian":
            out[t] = obsidian(curriculum, subjects, root / "obsidian", with_errors)
        elif t == "dify":
            out[t] = dify(curriculum, subjects, root / "dify", with_errors)
        elif t == "ima":
            out[t] = ima(curriculum, subjects, root / "ima", with_errors)
        elif t == "anki":
            out[t] = anki(curriculum, subjects, root / "anki", with_errors)
        else:
            out[t] = {"error": f"未知导出目标：{t}（可选 obsidian/dify/ima/anki）"}
    out["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return out
