# -*- coding: utf-8 -*-
"""内容契约层：考纲配置、官方考点地图、讲解叠加层、题库的加载与校验。

三层数据，责任严格分开：

1. `config/exam_config.json` —— 考试事实（科目/卷面/岗位组合/资格认定/来源）。
2. `config/outline_SX.json` —— **官方大纲考点地图**，由 scripts/fetch_outline.py
   从协会 PDF 解析而来。考点编号（如 4.5.c）、能力等级、考点表述都是原文口径，
   这一层不是我写的，可以逐条回指大纲。
3. `knowledge/SX-CYY.json` —— 技能**自撰的讲解叠加层**，按考点 uid 挂到地图上。
   讲解默认 `needs-verify`，只有使用者对照官方教材确认后才能升级。

为什么要分：考生问"这个考点考试要求掌握到什么程度"，答案的权威来源是大纲，
不是模型的记忆；而"这个考点具体讲什么"才是补充讲解。混在一起，用户就无法判断
哪句话可以直接相信。组卷、判分、错题本、导出全部建立在这套契约上——
一道答案不在选项里的题会让成绩整体失真，所以契约校验宁可报错也不静默容忍。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import outline as outline_mod
from . import store

LEVELS = outline_mod.LEVELS                     # ("掌握", "理解", "了解") —— 取自官方口径
CONFIDENCE_LEVELS = ("textbook-aligned", "needs-verify")
OPTION_KEYS = ("A", "B", "C", "D", "E")
# 官方卷面只有单选题（含组合型/材料型）。multi/judge 是自测辅助题型，
# 只用于概念辨析训练，绝不能进全真模考。
OFFICIAL_TYPES = ("single", "calc", "case")
TRAINING_TYPES = ("multiple", "judge")
QUESTION_TYPES = OFFICIAL_TYPES + TRAINING_TYPES
TYPE_LABEL = {"single": "单选题", "calc": "计算单选题", "case": "材料/组合型单选题",
              "multiple": "多选题（自测用，非官方题型）",
              "judge": "判断题（自测用，非官方题型）"}


class ContentError(ValueError):
    """内容与契约不符。"""


# ---------------------------------------------------------------- 数据结构


@dataclass
class KnowledgePoint:
    """一条官方考点 + 可选的自撰讲解叠加层。"""
    uid: str                                  # S1-4.5.c
    subject: str
    chapter: str
    outline_id: str
    title: str                                # 大纲原文表述
    level: str                                # 掌握/理解/了解
    section_title: str = ""
    explanation: str = ""                     # 自撰讲解正文
    key_points: list = field(default_factory=list)
    common_traps: list = field(default_factory=list)
    memory_aids: list = field(default_factory=list)
    numbers: list = field(default_factory=list)
    formulas: list = field(default_factory=list)
    legal_basis: list = field(default_factory=list)
    examples: list = field(default_factory=list)
    confidence: str = "needs-verify"
    tags: list = field(default_factory=list)

    @property
    def explained(self) -> bool:
        return bool(self.explanation or self.key_points)

    @property
    def trusted(self) -> bool:
        return self.confidence == "textbook-aligned"

    @property
    def display_title(self) -> str:
        return self.title

    def as_dict(self) -> dict:
        return {"uid": self.uid, "outline_id": self.outline_id, "title": self.title,
                "level": self.level, "explained": self.explained,
                "confidence": self.confidence}


@dataclass
class Chapter:
    id: str
    subject: str
    number: int
    title: str
    sections: list = field(default_factory=list)          # [{outline_section,title}]
    summary: str = ""
    est_minutes: int = 60
    weight_hint: str = ""
    knowledge_points: list = field(default_factory=list)   # 讲解叠加后的考点

    @property
    def kp_count(self) -> int:
        return len(self.knowledge_points)

    @property
    def explained_count(self) -> int:
        return len([k for k in self.knowledge_points if k.explained])

    @property
    def mastery_count(self) -> int:
        return len([k for k in self.knowledge_points if k.level == "掌握"])


@dataclass
class Question:
    id: str
    subject: str
    chapter: str
    type: str
    stem: str
    options: dict
    answer: tuple
    analysis: str
    kp_uids: tuple = ()
    difficulty: int = 2
    material: str = ""
    confidence: str = "needs-verify"
    source_type: str = "依据考试大纲自主命题"
    tags: tuple = ()

    @property
    def trusted(self) -> bool:
        return self.confidence == "textbook-aligned"

    @property
    def official_type(self) -> bool:
        return self.type in OFFICIAL_TYPES

    def answer_line(self) -> str:
        return "".join(sorted(self.answer))


# ---------------------------------------------------------------- 校验


def validate_knowledge_point(kp: dict, where: str) -> list:
    problems = []
    if not kp.get("uid"):
        problems.append(f"{where}: 缺 uid（必须是官方考点编号，如 S1-4.5.c）")
    if kp.get("confidence") and kp["confidence"] not in CONFIDENCE_LEVELS:
        problems.append(f"{where}: confidence 必须是 {CONFIDENCE_LEVELS} 之一")
    body = kp.get("explanation") or ""
    if len(body) > 3000:
        problems.append(f"{where}: explanation 过长（{len(body)} 字），一条考点讲不透，应精简")
    if re.search(r"真题|历年考试原卷", body):
        problems.append(f"{where}: explanation 提及'真题'，与'官方不公布真题'的口径冲突")
    for lst in ("key_points", "common_traps", "memory_aids", "examples"):
        value = kp.get(lst)
        if value is not None and not isinstance(value, list):
            problems.append(f"{where}: {lst} 必须是列表")
    for num in (kp.get("numbers") or []):
        if isinstance(num, dict) and not (num.get("value") and num.get("item")):
            problems.append(f"{where}: numbers 元素必须含 item/value")
    for f in (kp.get("formulas") or []):
        if isinstance(f, dict) and not (f.get("expr") and f.get("name")):
            problems.append(f"{where}: formulas 元素必须含 name/expr")
    return problems


def validate_question(q: dict, where: str) -> list:
    problems = []
    for k in ("id", "stem", "type", "answer", "analysis", "chapter"):
        if not q.get(k):
            problems.append(f"{where}: 缺 {k}")
    qtype = q.get("type")
    if qtype and qtype not in QUESTION_TYPES:
        problems.append(f"{where}: type 必须是 {QUESTION_TYPES} 之一，实为 {qtype!r}")
        return problems
    opts = q.get("options") or {}
    ans = q.get("answer")
    if isinstance(ans, str):
        ans = list(ans)
    if qtype == "judge":
        if sorted(opts) != ["A", "B"]:
            problems.append(f"{where}: 判断题 options 必须恰为 A/B")
    else:
        if len(opts) < 2:
            problems.append(f"{where}: options 至少 2 项")
        if len(opts) > len(OPTION_KEYS):
            problems.append(f"{where}: options 超出 A-E 范围")
        bad = [k for k in opts if k not in OPTION_KEYS]
        if bad:
            problems.append(f"{where}: 非法选项键 {bad}")
    for key, text in opts.items():
        if not str(text).strip():
            problems.append(f"{where}: 选项 {key} 为空")
    if not isinstance(ans, list) or not ans:
        problems.append(f"{where}: answer 必须是非空列表")
    else:
        unknown = [a for a in ans if a not in opts]
        if unknown:
            problems.append(f"{where}: answer 含未知选项键 {unknown}")
        if qtype in ("single", "calc", "case", "judge") and len(ans) != 1:
            problems.append(f"{where}: {TYPE_LABEL.get(qtype, qtype)} 答案必须唯一，实为 {ans}")
        if qtype == "multiple" and len(ans) < 2:
            problems.append(f"{where}: 多选题答案至少 2 项")
    if qtype == "case" and not q.get("material"):
        problems.append(f"{where}: 材料/组合型题缺 material")
    if len((q.get("analysis") or "").strip()) < 8:
        problems.append(f"{where}: 解析过短，无法支撑复盘")
    if re.search(r"真题", (q.get("analysis") or "") + (q.get("stem") or "")):
        problems.append(f"{where}: 题干或解析声称'真题'，官方不公布真题，须改为自主命题表述")
    if q.get("confidence") and q["confidence"] not in CONFIDENCE_LEVELS:
        problems.append(f"{where}: confidence 必须是 {CONFIDENCE_LEVELS} 之一")
    if not (q.get("kp_uids") or q.get("outline_uids")):
        problems.append(f"{where}: 题目必须挂到官方考点（kp_uids）")
    return problems


# ---------------------------------------------------------------- 加载


def _norm(text) -> str:
    return "".join(ch.lower() for ch in str(text) if ch.isalnum())


class Curriculum:
    def __init__(self, config, outlines, chapters, questions, issues):
        self.config = config
        self.outlines = outlines            # subject -> outline dict
        self.chapters = chapters            # chapter_uid -> Chapter
        self.questions = questions          # question_id -> Question
        self.issues = issues

    @classmethod
    def load(cls, root: Path | None = None, strict: bool = False) -> "Curriculum":
        root = Path(root) if root else store.PKG_ROOT
        config = store.read_json(root / "config" / "exam_config.json")
        if not config:
            raise ContentError("缺少 config/exam_config.json，技能无法确定科目与卷面规则")
        issues = []
        outlines = {}
        for path in sorted((root / "config").glob("outline_S*.json")):
            data = store.read_json(path)
            if data and data.get("subject"):
                outlines[data["subject"]] = data
        missing_outline = [s["code"] for s in config.get("subjects", [])
                           if s["code"] not in outlines]
        if missing_outline:
            raise ContentError(
                f"缺少官方考点地图：{missing_outline}。config/outline_SX.json 应随技能包自带，"
                "缺失说明安装不完整，请重新获取本技能包"
                "（源码树维护者可用 scripts/fetch_outline.py 从协会大纲 PDF 重新生成）")

        chapters = {}
        for subject, o in outlines.items():
            for ch in o["chapters"]:
                uid = ch["uid"]
                declared = cls._declared_chapter(config, subject, ch["number"])
                chapters[uid] = Chapter(
                    id=uid, subject=subject, number=ch["number"], title=ch["title"],
                    sections=ch.get("sections", []),
                    est_minutes=int(declared.get("est_minutes") or 0),
                    weight_hint=declared.get("weight_hint", ""))
                chapters[uid].knowledge_points = [
                    KnowledgePoint(uid=k["uid"], subject=subject, chapter=uid,
                                   outline_id=k["outline_id"], title=k["statement"],
                                   level=k["level"], section_title=k.get("section_title", ""))
                    for k in outline_mod.flatten_kps(ch)]

        # 讲解叠加层
        overlay_path = root / "knowledge"
        if overlay_path.is_dir():
            for path in sorted(overlay_path.glob("*.json")):
                data = store.read_json(path)
                if not isinstance(data, dict):
                    issues.append(f"{path.name}: 顶层必须是对象")
                    continue
                ch = chapters.get(data.get("chapter") or "")
                if ch is None:
                    issues.append(f"{path.name}: 章节 {data.get('chapter')} 不在官方考点地图里")
                    continue
                ch.summary = data.get("summary", ch.summary)
                if data.get("est_minutes"):
                    ch.est_minutes = int(data["est_minutes"])
                by_uid = {k.uid: k for k in ch.knowledge_points}
                for raw in data.get("kps", []):
                    where = f"{path.name}/{raw.get('uid')}"
                    problems = validate_knowledge_point(raw, where)
                    issues.extend(problems)
                    if problems:
                        continue
                    target = by_uid.get(raw["uid"])
                    if target is None:
                        issues.append(f"{where}: 该考点不在官方大纲的 {ch.id} 下，讲解被忽略")
                        continue
                    for f in ("explanation", "key_points", "common_traps", "memory_aids",
                              "numbers", "formulas", "legal_basis", "examples",
                              "confidence", "tags"):
                        if f in raw:
                            setattr(target, f, raw[f])
                ch.knowledge_points.sort(key=lambda k: outline_mod.chapter_of_kp(k.outline_id) * 1000
                                         + _section_sort_key(k.outline_id))

        # 章节学习时长：优先讲解层，其次按考点数推算
        for ch in chapters.values():
            if not ch.est_minutes:
                ch.est_minutes = cls._estimate_minutes(ch)

        questions = {}
        sig_seen = {}
        qdirs = [root / "questions"]
        imported = store.data_dir() / "imported_questions"
        if imported.is_dir():
            qdirs.append(imported)
        for qdir in qdirs:
            for path in sorted(qdir.glob("*.json")):
                data = store.read_json(path)
                if not isinstance(data, dict):
                    issues.append(f"{path.name}: 顶层必须是对象")
                    continue
                for raw in data.get("questions", []):
                    where = f"{path.name}/{raw.get('id')}"
                    # 章节与科目在文件头声明一次即可，逐题重复只会长出错字的概率。
                    raw.setdefault("chapter", data.get("chapter"))
                    raw.setdefault("subject", data.get("subject"))
                    problems = validate_question(raw, where)
                    issues.extend(problems)
                    if problems:
                        continue
                    qid = raw["id"]
                    if qid in questions:
                        issues.append(f"{where}: 题目 id 重复")
                        continue
                    q = Question(
                        id=qid, subject=raw.get("subject") or data.get("subject", ""),
                        chapter=raw["chapter"], type=raw["type"], stem=raw["stem"].strip(),
                        options={k: str(v).strip() for k, v in (raw.get("options") or {}).items()},
                        answer=tuple(sorted(raw["answer"])), analysis=raw["analysis"].strip(),
                        kp_uids=tuple(raw.get("kp_uids") or raw.get("outline_uids") or ()),
                        difficulty=int(raw.get("difficulty", 2)),
                        material=(raw.get("material") or "").strip(),
                        confidence=raw.get("confidence", "needs-verify"),
                        source_type=raw.get("source_type", "依据考试大纲自主命题"),
                        tags=tuple(raw.get("tags", [])))
                    questions[qid] = q
                    sig = (q.chapter, q.type, _norm(q.stem), tuple(sorted(q.options.items())))
                    if sig in sig_seen:
                        issues.append(f"{where}: 与 {sig_seen[sig]} 题干+选项完全重复")
                    sig_seen[sig] = qid

        imported_k = store.data_dir() / "imported_knowledge"
        if imported_k.is_dir():
            issues.extend(cls._merge_imported_knowledge(chapters, imported_k))

        for qid, q in questions.items():
            ch = chapters.get(q.chapter)
            if ch is None:
                issues.append(f"{qid}: 挂靠章节 {q.chapter} 不在官方考点地图里")
                continue
            known = {k.uid for k in ch.knowledge_points}
            orphan = [u for u in q.kp_uids if u not in known]
            if orphan:
                issues.append(f"{qid}: kp_uids 指向不存在的官方考点 {orphan}")

        if issues and strict:
            raise ContentError("内容契约校验未通过：\n" + "\n".join(issues[:40]))
        return cls(config, outlines, chapters, questions, issues)

    @staticmethod
    def _merge_imported_knowledge(chapters, directory) -> list:
        issues = []
        for path in sorted(directory.glob("*.json")):
            data = store.read_json(path)
            ch = chapters.get((data or {}).get("chapter", ""))
            if ch is None:
                issues.append(f"导入层 {path.name}: 章节 {data.get('chapter')} 不存在")
                continue
            by_uid = {k.uid: k for k in ch.knowledge_points}
            for raw in (data or {}).get("kps", []):
                target = by_uid.get(raw.get("uid"))
                if target is None:
                    issues.append(f"导入层 {path.name}/{raw.get('uid')}: 考点不存在")
                    continue
                problems = validate_knowledge_point(raw, f"导入层/{raw.get('uid')}")
                if problems:
                    issues.extend(problems)
                    continue
                for f in ("explanation", "key_points", "common_traps", "memory_aids",
                          "numbers", "formulas", "legal_basis", "examples"):
                    if raw.get(f):
                        setattr(target, f, raw[f])
                target.confidence = raw.get("confidence", "textbook-aligned")
        return issues

    @staticmethod
    def _declared_chapter(config, subject, number) -> dict:
        for s in config.get("subjects", []):
            if s["code"] != subject:
                continue
            for c in s.get("chapters", []):
                if int(c.get("number", -1)) == int(number):
                    return c
        return {}

    @staticmethod
    def _estimate_minutes(ch: Chapter) -> int:
        """一轮学习时长估算：掌握级 7 分钟/条，理解 5，了解 3，再加 10 分钟通读。"""
        weights = {"掌握": 7, "理解": 5, "了解": 3}
        base = sum(weights.get(k.level, 5) for k in ch.knowledge_points)
        return max(25, int(base + 10))

    # ---- 查询

    def subjects(self) -> dict:
        return {s["code"]: s for s in self.config.get("subjects", [])}

    def subject_chapters(self, subject: str) -> list:
        return sorted([c for c in self.chapters.values() if c.subject == subject],
                      key=lambda c: c.number)

    def chapters_of(self, subject_codes=None) -> list:
        codes = set(subject_codes or [])
        rows = [c for c in self.chapters.values() if not codes or c.subject in codes]
        return sorted(rows, key=lambda c: (c.subject, c.number))

    def all_kps(self, subject=None, chapter=None, level=None,
                explained_only=False) -> list:
        out = []
        for ch in self.chapters.values():
            if subject and ch.subject != subject:
                continue
            if chapter and ch.id != chapter:
                continue
            for k in ch.knowledge_points:
                if level and k.level != level:
                    continue
                if explained_only and not k.explained:
                    continue
                out.append(k)
        return out

    def questions_of(self, subject=None, chapter=None, qtype=None,
                     kp_uid=None, official_only=False) -> list:
        out = []
        for q in self.questions.values():
            if subject and q.subject != subject:
                continue
            if chapter and q.chapter != chapter:
                continue
            if qtype and q.type != qtype:
                continue
            if kp_uid and kp_uid not in q.kp_uids:
                continue
            if official_only and not q.official_type:
                continue
            out.append(q)
        return sorted(out, key=lambda q: q.id)

    def question_count_by_chapter(self, subject=None, official_only=False) -> dict:
        counts = {}
        for q in self.questions.values():
            if subject and q.subject != subject:
                continue
            if official_only and not q.official_type:
                continue
            counts[q.chapter] = counts.get(q.chapter, 0) + 1
        return counts

    def paper_config(self, subject: str) -> dict:
        """官方卷面口径：顶层默认 + 该科目的覆盖项。

        `question_types_official`、`full_score` 只写在顶层，科目级的 paper 只覆盖
        题量/时长/合格线/每题分值。以前直接返回科目那一份（顶层只在科目整段
        缺失时才当默认），卷面题型口径就丢了——模考元数据与卷头印出空题型。
        """
        merged = dict(self.config.get("paper", {}))
        merged.update(self.subjects().get(subject, {}).get("paper", {}))
        return merged

    def kp_index(self) -> dict:
        return {k.uid: k for ch in self.chapters.values() for k in ch.knowledge_points}

    def stats(self) -> dict:
        by_subject = {}
        for s in self.config.get("subjects", []):
            code = s["code"]
            chs = self.subject_chapters(code)
            kps = [k for c in chs for k in c.knowledge_points]
            qs = self.questions_of(subject=code)
            by_subject[code] = {
                "name": s.get("name", code),
                "chapters": len(chs),
                "outline_kps": len(kps),
                "explained_kps": len([k for k in kps if k.explained]),
                "level_掌握": len([k for k in kps if k.level == "掌握"]),
                "questions": len(qs),
                "questions_official": len([q for q in qs if q.official_type]),
                "needs_verify_items": len([q for q in qs if not q.trusted])
                + len([k for k in kps if k.explained and not k.trusted]),
                "coverage_questions_per_kp": round(len(qs) / len(kps), 2) if kps else 0,
            }
        kps_all = [k for ch in self.chapters.values() for k in ch.knowledge_points]
        return {
            "outline_version": self.outlines.get("S1", {}).get("outline_version"),
            "subjects": by_subject,
            "chapters": len(self.chapters),
            "outline_kps_total": len(kps_all),
            "explained_kps_total": len([k for k in kps_all if k.explained]),
            "questions_total": len(self.questions),
            "issues": len(self.issues),
            "issue_sample": self.issues[:20],
        }


def _section_sort_key(outline_id: str) -> int:
    parts = str(outline_id).split(".")
    try:
        return int(parts[1].split("-")[0]) * 100 + (int(parts[2]) if len(parts) > 2 else 0)
    except (ValueError, IndexError):
        return 0


def load_curriculum(strict: bool = False) -> Curriculum:
    return Curriculum.load(strict=strict)
