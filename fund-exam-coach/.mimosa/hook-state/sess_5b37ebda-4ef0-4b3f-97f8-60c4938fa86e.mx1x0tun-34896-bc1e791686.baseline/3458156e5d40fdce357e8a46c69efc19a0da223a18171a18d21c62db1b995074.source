# -*- coding: utf-8 -*-
"""组卷引擎：章末测 / 专项 / 跨章混合 / 全真模考。

两个不显眼但会决定成绩真假的设计：

1. **选项乱序 + 答案键回映射。** 同一道题反复练时，如果答案永远是 B，
   考生记住的是位置不是知识。这里出题时打乱选项顺序，作答记录存
   `key_map`（显示键→原始键），判分时先映射回原始键再比对。
2. **呈现层不含答案。** 卷面对象里只有题面、选项、材料；answer/analysis
   留在 answer_key 里，交卷前任何路径都拿不到，避免"出题即泄答案"。
"""
from __future__ import annotations

import random
import uuid
from datetime import datetime

from . import store

KINDS = ("chapter", "mixed", "special", "mock")
TYPE_LABEL = {"single": "单选题", "multiple": "多选题", "judge": "判断题",
              "calc": "计算题", "case": "案例题"}


class QuizError(ValueError):
    pass


def _norm_answer(value) -> tuple:
    if value is None:
        return ()
    if isinstance(value, (list, tuple, set)):
        letters = []
        for v in value:
            s = str(v).strip().upper()
            letters.extend(list(s) if len(s) > 1 else [s])
    else:
        letters = list(str(value).strip().upper())
    return tuple(sorted({l for l in letters if l.isalpha()}))


def _rng(seed=None):
    return random.Random(seed if seed is not None else random.randrange(1 << 30))


def _pool(curriculum, subject=None, chapter=None, qtype=None, kp_uid=None,
          exclude_ids=None, trusted_only=False, official_only=False) -> list:
    out = curriculum.questions_of(subject=subject, chapter=chapter, qtype=qtype,
                                  kp_uid=kp_uid, official_only=official_only)
    if exclude_ids:
        ex = set(exclude_ids)
        out = [q for q in out if q.id not in ex]
    if trusted_only:
        out = [q for q in out if q.trusted]
    return out


def _pick(pool: list, size: int, weights: dict | None = None, rng=None) -> list:
    """加权不放回抽样。weights: {question_id: 权重}，用于错题/薄弱项优先。"""
    rng = rng or _rng()
    size = min(size, len(pool))
    chosen = []
    left = list(pool)
    for _ in range(size):
        if not left:
            break
        ws = [max(0.01, (weights or {}).get(q.id, 1.0)) for q in left]
        if all(w == ws[0] for w in ws):
            chosen.append(rng.choice(left))
        else:
            chosen.append(rng.choices(left, weights=ws, k=1)[0])
        left.remove(chosen[-1])
    return chosen


def _stratified(pool: list, size: int, weights: dict | None, rng) -> list:
    """按题型分层抽样：该池存在的题型先各给一题，其余按占比分配。

    章末测如果全是单选，考生练不到多选和计算——而这两类正是失分大户。
    """
    by_type = {}
    for q in pool:
        by_type.setdefault(q.type, []).append(q)
    chosen, chosen_ids = [], set()
    types = sorted(by_type, key=lambda t: -len(by_type[t]))
    if size >= len(types):
        for t in types:
            pick = _pick(by_type[t], 1, weights, rng)
            if pick:
                chosen.append(pick[0])
                chosen_ids.add(pick[0].id)
    rest = size - len(chosen)
    if rest > 0:
        left = [q for q in pool if q.id not in chosen_ids]
        chosen.extend(_pick(left, rest, weights, rng))
    rng.shuffle(chosen)
    return chosen[:size]


def present_question(q, rng=None, shuffle_options: bool = True) -> dict:
    """生成卷面题目对象：绝不含 answer 与 analysis。"""
    rng = rng or _rng()
    keys = list(q.options.keys())
    if shuffle_options and q.type != "judge":
        keys = keys[:]
        rng.shuffle(keys)
    display = {chr(65 + i): q.options[k] for i, k in enumerate(keys)}
    key_map = {chr(65 + i): k for i, k in enumerate(keys)}
    row = {"id": q.id, "type": q.type, "type_label": TYPE_LABEL.get(q.type, q.type),
           "stem": q.stem, "options": display, "key_map": key_map,
           "chapter": q.chapter, "kp_ids": list(q.kp_uids),
           "difficulty": q.difficulty, "multi_select": q.type == "multiple",
           "confidence": q.confidence}
    if q.material:
        row["material"] = q.material
    if q.type == "multiple":
        row["hint"] = "多选题，至少两个正确答案"
    return row


# ---------------------------------------------------------------- 组卷


def _finalize(kind: str, subject, chapter, selected: list, meta: dict,
              rng) -> dict:
    if kind == "mock":
        order = {"single": 0, "calc": 1, "multiple": 2, "judge": 3, "case": 4}
        selected = sorted(selected, key=lambda q: (order.get(q.type, 9), q.chapter, q.id))
        slipped = [q.id for q in selected if not q.official_type]
        if slipped:
            raise QuizError(f"模考卷混入非官方题型 {slipped[:5]}：官方卷面只有单选题，"
                            f"多选/判断只用于自测，不能进模考")
    paper_questions = [present_question(q, rng) for q in selected]
    aid = f"A{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
    return {
        "id": aid, "kind": kind, "subject": subject, "chapter": chapter,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "date": store.today().isoformat(), "size": len(paper_questions),
        "questions": paper_questions,
        "answer_key": {q.id: list(q.answer) for q in selected},
        "confidence_by_question": {q.id: q.confidence for q in selected},
        "meta": meta, "status": "open", "items": [],
    }


def build_chapter_quiz(curriculum, chapter_id: str, size: int | None = None,
                       seed=None, prefer_errors: bool = True) -> dict:
    """章末测：题量按考点数落在 5-20，且不超过该章实际题量。"""
    from . import planner
    ch = curriculum.chapters.get(chapter_id)
    if ch is None:
        raise QuizError(f"章节不存在：{chapter_id}")
    pool = _pool(curriculum, chapter=chapter_id)
    if not pool:
        raise QuizError(f"{ch.title} 暂无可用题目，请先补题或导入题库")
    size = planner.quiz_size(ch, available=len(pool)) if size is None else int(size)
    size = max(1, min(size, len(pool)))
    weights = None
    if prefer_errors:
        from . import review
        weights = review.error_weights(pool)
    rng = _rng(seed)
    selected = _stratified(pool, size, weights, rng)
    return _finalize("chapter", ch.subject, chapter_id, selected, {
        "chapter_title": ch.title, "kp_count": ch.kp_count, "pool_size": len(pool),
        "reached_bank_cap": len(selected) == len(pool),
        "note": (f"该章题库共 {len(pool)} 题，本次抽 {len(selected)} 题"
                 + ("；已达该章题量上限" if len(selected) == len(pool) else ""))}, rng)


def build_mixed_quiz(curriculum, subjects=None, size: int = 15, prefer=("wrong", "weak"),
                     seed=None) -> dict:
    """跨章混合测：按章节题量占比抽样，错题与低正确率考点加权。"""
    pool = _pool(curriculum, subject=None)
    if subjects:
        codes = set(subjects)
        pool = [q for q in pool if q.subject in codes]
    if len(pool) < size:
        raise QuizError(f"可用题目 {len(pool)} 少于要求 {size}，请缩小范围或补题")
    from . import progress as prog, review
    weights = review.error_weights(pool)
    if "weak" in (prefer or ()):
        kp_acc = {r["key"]: r["accuracy"] for r in prog.accuracy_by(curriculum, prog.load(), "kp")}
        for q in pool:
            lows = [kp_acc[k] for k in q.kp_uids if k in kp_acc]
            if lows:
                worst = min(lows)
                weights[q.id] = weights.get(q.id, 1.0) * (1.0 + (1.0 - worst) * 3)
    rng = _rng(seed)
    selected = _stratified(pool, size, weights, rng)
    return _finalize("mixed", None, None, selected,
                     {"subjects": list(subjects or []), "pool_size": len(pool),
                      "prefer": list(prefer or ()),
                      "chapters_covered": sorted({q.chapter for q in selected})}, rng)


def build_special(curriculum, kind: str, subjects=None, size: int = 10, seed=None) -> dict:
    """专项训练：按题型（calc/multiple/case/judge）集中突破。"""
    if kind not in TYPE_LABEL:
        raise QuizError(f"专项题型无法识别：{kind}，可选 {list(TYPE_LABEL)}")
    pool = [q for q in _pool(curriculum, qtype=kind) if not subjects or q.subject in set(subjects)]
    if not pool:
        raise QuizError(f"没有 {TYPE_LABEL[kind]} 类别的题目可用")
    size = min(size, len(pool))
    rng = _rng(seed)
    selected = _pick(pool, size, None, rng)
    return _finalize("special", None, None, selected,
                     {"kind": kind, "pool_size": len(pool),
                      "note": f"{TYPE_LABEL[kind]} 专项 {size} 题"}, rng)


def build_mock(curriculum, subject: str, size: int = None, seed=None,
               chapters=None) -> dict:
    """全真模考：题量/时长/合格线取官方配置，题目按章节分布抽样。

    题库不足官方题量时**如实缩卷**并在 meta 里标注，不做重复填充——
    一份"100 题里有 30 题重复"的模考，分数是不可信的。
    """
    s = curriculum.subjects().get(subject)
    if not s:
        raise QuizError(f"科目不存在：{subject}")
    # 走 paper_config 而不是 s["paper"]：官方题型口径只写在顶层 paper 段，
    # 直接取科目那一份会让卷面口径丢掉。
    paper_cfg = curriculum.paper_config(subject)
    official = int(paper_cfg.get("total_questions") or 0)
    chs = [c for c in curriculum.subject_chapters(subject) if c.kp_count] if not chapters \
        else [curriculum.chapters[c] for c in chapters if c in curriculum.chapters]
    counts = {c.id: len(_pool(curriculum, chapter=c.id, official_only=True)) for c in chs}
    total_bank = sum(counts.values())
    if total_bank == 0:
        raise QuizError(f"{subject} 没有可用题目，无法组模考卷")
    target = size or (official or total_bank)
    target = min(target, total_bank)
    # 按章节题量占比分配名额，至少 1 题（有题的章节）
    quota = {}
    for cid, n in counts.items():
        if n == 0:
            continue
        share = int(round(target * n / total_bank))
        quota[cid] = max(1, min(n, share))
    drift = target - sum(quota.values())
    for cid in sorted(counts, key=lambda c: -counts[c]):
        if drift == 0:
            break
        if drift > 0 and quota[cid] < counts[cid]:
            quota[cid] += 1
            drift -= 1
        elif drift < 0 and quota[cid] > 1:
            quota[cid] -= 1
            drift += 1
    selected = []
    rng = _rng(seed)
    for cid, want in quota.items():
        pool = _pool(curriculum, chapter=cid, official_only=True)
        selected.extend(_stratified(pool, min(want, len(pool)), None, rng))
    covered = {q.chapter for q in selected}
    missing = [c.id for c in chs if counts.get(c.id, 0) == 0]
    return _finalize("mock", subject, None, selected, {
        "subject_name": s.get("name", subject),
        "official_questions": official or None,
        "actual_questions": len(selected),
        "short_by": max(0, (official or len(selected)) - len(selected)),
        "duration_minutes": paper_cfg.get("duration_minutes"),
        "pass_score": paper_cfg.get("pass_score"),
        "question_types": paper_cfg.get("question_types_official", ""),
        "full_score": paper_cfg.get("full_score"),
        "chapters_covered": sorted(covered),
        "chapters_without_bank": missing,
        "note": (f"按官方 {official} 题/卷，题库仅覆盖 {len(selected)} 题，已如实缩卷"
                 if official and len(selected) < official else
                 f"{len(selected)} 题，按章节题量占比抽样")}, rng)


def build_from_ids(curriculum, question_ids, kind: str = "error", meta: dict | None = None) -> dict:
    """按题号组卷：错题重练、用户自带题号、导入题库后的定向抽题都走这里。

    题号去重：`answer_key` 是按题号建的字典，重复题号会在卷面上出现两次却只
    有一份答案，判分分母跟着缩水（卷面写 4 题、实际按 3 题算分）。
    """
    selected, missing, duplicated = [], [], []
    seen = set()
    for qid in question_ids or []:
        if qid in seen:
            duplicated.append(qid)
            continue
        seen.add(qid)
        q = curriculum.questions.get(qid)
        if q is None:
            missing.append(qid)
            continue
        selected.append(q)
    if not selected:
        raise QuizError(f"这些题号在题库里找不到：{missing[:10]}")
    subjects = sorted({q.subject for q in selected})
    meta = dict(meta or {})
    if missing:
        meta["missing_ids"] = missing[:20]
    if duplicated:
        meta["duplicate_ids"] = sorted(set(duplicated))[:20]
        meta["note"] = ((meta.get("note") or "") +
                        f"｜题号去重 {len(set(duplicated))} 个").lstrip("｜")
    meta.setdefault("subjects", subjects)
    rng = _rng(meta.get("seed"))
    return _finalize(kind, subjects[0] if len(subjects) == 1 else None,
                     None, selected, meta, rng)


# ---------------------------------------------------------------- 作答与交卷


def start(paper: dict) -> dict:
    """落盘一张待答卷，返回卷面（去掉 answer_key）。

    记下开始时间：模考要对照官方时长算配速，没有这个时间戳就只能给一个
    没有意义的名次。
    """
    paper.setdefault("started_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    store.state_path("attempts").mkdir(parents=True, exist_ok=True)
    store.write_json(store.state_path("attempts", paper["id"] + ".json"), paper)
    return view(paper)


def view(paper: dict) -> dict:
    out = {k: v for k, v in paper.items() if k not in ("answer_key", "solutions")}
    out["questions"] = [{k: v for k, v in q.items() if k != "key_map"}
                        for q in paper["questions"]]
    return out


def load_attempt(attempt_id: str) -> dict:
    data = store.read_json(store.state_path("attempts", f"{attempt_id}.json"))
    if not data:
        raise QuizError(f"答卷不存在：{attempt_id}")
    return data


def submit(attempt: dict, answers: dict, seconds: int = None) -> dict:
    """answers: {question_id: "A" | ["A","C"] | "AC"}；写回 items 并交卷。

    卷面选项是乱序呈现的，所以先把用户作答的显示键经 key_map 映射回题库原始键，
    再与答案键比对——这一步搞反，整张卷的分数就是错的。

    `seconds` 是用户自报的用时。纸面作答、或者出卷与交卷之间隔了几小时的时候，
    墙上时钟算出来的 elapsed 既不是答题时间，也不能拿来判配速，所以自报值优先。
    """
    from . import grading
    key = attempt["answer_key"]
    questions = {q["id"]: q for q in attempt["questions"]}
    items = []
    for qid, correct_answer in key.items():
        q = questions[qid]
        km = q.get("key_map", {})
        shown = _norm_answer(answers.get(qid))
        original = tuple(sorted({km.get(l, l) for l in shown}))
        expected = tuple(sorted(correct_answer))
        is_correct = bool(shown) and original == expected
        items.append({
            "question_id": qid, "type": q["type"], "chapter": q["chapter"],
            "kp_ids": q.get("kp_ids", []),
            "answered_display": list(shown), "answered_original": list(original),
            "answered_text": _options_text(q, shown),
            "correct_answer_original": list(expected),
            "correct_answer_display": [_display_key(q, a) for a in expected],
            "correct_answer_text": _options_text(q, [_display_key(q, a) for a in expected]),
            "correct": is_correct, "blank": not bool(shown)})
    items.sort(key=lambda it: qid_order(attempt, it["question_id"]))
    attempt["items"] = items
    attempt["status"] = "submitted"
    attempt["submitted_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if seconds is not None and int(seconds) >= 0:      # 自报用时优先于墙上时钟
        attempt["declared_seconds"] = int(seconds)
    grading.attach_score(attempt)
    store.write_json(store.state_path("attempts", attempt["id"] + ".json"), attempt)
    from . import progress as prog, review
    prog.record_quiz(attempt)
    review.absorb_attempt(attempt)
    return attempt


def qid_order(attempt: dict, qid: str) -> int:
    for i, q in enumerate(attempt["questions"]):
        if q["id"] == qid:
            return i
    return 9999


def _display_key(q: dict, original_key: str) -> str:
    km = q.get("key_map", {})
    return next((disp for disp, orig in km.items() if orig == original_key), original_key)


def _options_text(q: dict, display_keys) -> str:
    opts = q.get("options", {})
    return "；".join(f"{k}. {opts.get(k, '')}".rstrip(". ") for k in display_keys)


def recent(limit: int = 10, kind: str = None) -> list:
    """最近作答，新的在前。排序键跟 progress._load_attempts 走同一套，
    否则同秒交卷时"最近三次"会取错样本（卷号只到秒）。"""
    from . import progress
    rows = []
    for att in reversed(progress._load_attempts()):
        if kind and att.get("kind") != kind:
            continue
        rows.append({"id": att.get("id"), "kind": att.get("kind"),
                     "subject": att.get("subject"), "chapter": att.get("chapter"),
                     "date": att.get("date"), "status": att.get("status"),
                     "size": att.get("size"), "score": att.get("score"),
                     "accuracy": att.get("accuracy"), "passed": att.get("passed"),
                     "score_comparable": att.get("score_comparable", True),
                     "short_by": (att.get("meta") or {}).get("short_by")})
        if len(rows) >= limit:
            break
    return rows
