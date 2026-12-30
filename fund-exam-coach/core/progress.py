# -*- coding: utf-8 -*-
"""学习进度与考点掌握度。

计划是静态的，掌握度是动态的——二轮"重学薄弱章节"具体重学哪几章，必须在
当天从这份状态里算出来，而不是在第一天写死。所以 planner 生成的是**任务规格**，
到这里查实际进度后再展开。
"""
from __future__ import annotations

from datetime import datetime

from . import store

STATUS_ORDER = ("todo", "learning", "studied", "quizzed", "mastered")
MASTER_THRESHOLD = 0.8          # 考点正确率门槛
CHAPTER_MASTER_THRESHOLD = 0.85


def load() -> dict:
    data = store.read_json(store.state_path("progress.json"), default=None) or {}
    data.setdefault("chapters", {})
    data.setdefault("kps", {})
    data.setdefault("history", [])
    return data


def save(progress: dict) -> None:
    progress["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    store.write_json(store.state_path("progress.json"), progress)


def _chapter_entry(progress: dict, chapter_id: str) -> dict:
    return progress["chapters"].setdefault(chapter_id, {
        "status": "todo", "studied_dates": [], "quiz_scores": [],
        "last_studied": None, "last_quiz": None})


def mark_studied(chapter_id: str, kp_ids=None, on_date=None) -> dict:
    progress = load()
    entry = _chapter_entry(progress, chapter_id)
    day = store.iso(on_date) if on_date is not None else store.today().isoformat()
    if day not in entry["studied_dates"]:
        entry["studied_dates"].append(day)
    entry["last_studied"] = day
    if entry["status"] == "todo":
        entry["status"] = "learning"
    if entry["status"] == "learning":
        entry["status"] = "studied"
    for kp in (kp_ids or []):
        rec = progress["kps"].setdefault(kp, {"seen": 0, "correct": 0, "wrong": 0,
                                              "last_result": None, "last_date": None})
        rec.setdefault("studied", 0)
        rec["studied"] += 1
    save(progress)
    return entry


def record_quiz(attempt: dict) -> dict:
    """把一次作答结果并进掌握度。attempt 结构见 quiz.py。"""
    progress = load()
    chapter_id = attempt.get("chapter")
    entry = _chapter_entry(progress, chapter_id) if chapter_id else None
    if entry is not None:
        entry["quiz_scores"].append({
            "attempt_id": attempt["id"], "date": attempt["date"],
            "kind": attempt["kind"], "accuracy": attempt["accuracy"],
            "score": attempt.get("score"), "total": attempt.get("total")})
        entry["last_quiz"] = attempt["date"]
        if attempt["accuracy"] >= CHAPTER_MASTER_THRESHOLD and entry["status"] in ("studied", "quizzed"):
            entry["status"] = "mastered"
        elif entry["status"] in ("studied", "learning"):
            entry["status"] = "quizzed"
    for item in attempt.get("items", []):
        for kp in item.get("kp_ids", []):
            rec = progress["kps"].setdefault(kp, {"seen": 0, "correct": 0, "wrong": 0,
                                                  "last_result": None, "last_date": None})
            rec["seen"] += 1
            if item.get("correct"):
                rec["correct"] += 1
            else:
                rec["wrong"] += 1
            rec["last_result"] = "correct" if item.get("correct") else "wrong"
            rec["last_date"] = attempt["date"]
    save(progress)
    return progress


def kp_mastery(progress: dict, kp_id: str) -> float:
    rec = progress["kps"].get(kp_id)
    if not rec:
        return 0.0
    seen = rec.get("seen", 0)
    if seen == 0:
        return 1.0 if rec.get("studied") else 0.0
    return rec["correct"] / seen


def accuracy_by(curriculum, progress: dict, dimension: str) -> list:
    """按 chapter / type / subject / kp 维度算正确率，供薄弱诊断和热力图用。

    dimension=kp 时返回的是考点粒度，这是"哪里薄弱"真正有用的答案——
    总分只告诉你没过线，考点粒度才告诉你回去读哪一节。
    """
    attempts = _load_attempts()
    buckets = {}
    for att in attempts:
        if att.get("kind") == "mock" and dimension in ("chapter", "kp"):
            pass          # 模考也要参与章节/考点诊断
        for item in att.get("items", []):
            q = curriculum.questions.get(item["question_id"])
            if q is None:
                continue
            keys = {
                "chapter": [q.chapter],
                "subject": [q.subject],
                "type": [q.type],
                "kp": list(q.kp_uids) or [q.chapter],
            }[dimension]
            for key in keys:
                b = buckets.setdefault(key, {"key": key, "seen": 0, "correct": 0})
                b["seen"] += 1
                if item.get("correct"):
                    b["correct"] += 1
    rows = []
    for b in buckets.values():
        b["accuracy"] = round(b["correct"] / b["seen"], 4) if b["seen"] else 0.0
        b["wrong"] = b["seen"] - b["correct"]
        if dimension == "chapter":
            ch = curriculum.chapters.get(b["key"])
            b["title"] = ch.title if ch else b["key"]
            b["subject"] = ch.subject if ch else ""
        elif dimension == "subject":
            b["title"] = curriculum.subjects().get(b["key"], {}).get("name", b["key"])
        elif dimension == "kp":
            title = ""
            for ch in curriculum.chapters.values():
                for k in ch.knowledge_points:
                    if k.uid == b["key"]:
                        title = k.title
                        break
                if title:
                    break
            b["title"] = title or b["key"]
        elif dimension == "type":
            b["title"] = {"single": "单选题", "multiple": "多选题", "judge": "判断题",
                          "calc": "计算题", "case": "案例/材料题"}.get(b["key"], b["key"])
        rows.append(b)
    rows.sort(key=lambda r: (r["accuracy"], -r["seen"]))
    return rows


def weak_chapters(curriculum, subjects=None, limit: int = 5, min_seen: int = 3) -> list:
    """错题多且正确率低的章节。没有作答记录时返回空——不拿"没做过"当"薄弱"。"""
    progress = load()
    rows = []
    for rec in accuracy_by(curriculum, progress, "chapter"):
        if rec["seen"] < min_seen:
            continue
        if subjects and curriculum.chapters.get(rec["key"]) and \
                curriculum.chapters[rec["key"]].subject not in subjects:
            continue
        rows.append(rec)
    return rows[:limit]


def unstudied_chapters(curriculum, subjects=None) -> list:
    progress = load()
    out = []
    for ch in curriculum.chapters_of(subjects):
        entry = progress["chapters"].get(ch.id, {})
        if entry.get("status", "todo") in ("todo", "learning"):
            out.append(ch)
    return out


def coverage(curriculum, subjects=None) -> dict:
    """学到哪了：章节完成度、考点触达率、题库消耗率。"""
    progress = load()
    chapters = curriculum.chapters_of(subjects)
    done = [c for c in chapters
            if progress["chapters"].get(c.id, {}).get("status") in ("studied", "quizzed", "mastered")]
    tested = [c for c in chapters if progress["chapters"].get(c.id, {}).get("last_quiz")]
    kps_total = sum(c.kp_count for c in chapters)
    kps_touched = len([k for c in chapters for k in c.knowledge_points
                       if k.uid in progress["kps"] and
                       (progress["kps"][k.uid].get("studied") or progress["kps"][k.uid].get("seen"))])
    q_total = len(curriculum.questions_of(subject=None) if not subjects
                  else [q for q in curriculum.questions.values() if q.subject in set(subjects)])
    attempted = set()
    for att in _load_attempts():
        for item in att.get("items", []):
            attempted.add(item["question_id"])
    if subjects:
        # 消耗率的分母按科目过滤了，分子也得按题自己的科目来数，否则另一科的作答
        # 会把本科消耗率抬上去，极端时超过 1.0。
        subjects_set = set(subjects)
        attempted = {qid for qid in attempted
                     if (q := curriculum.questions.get(qid)) is not None
                     and q.subject in subjects_set}
    return {
        "chapters_total": len(chapters),
        "chapters_studied": len(done),
        "chapters_tested": len(tested),
        "chapter_completion": round(len(done) / len(chapters), 4) if chapters else 0.0,
        "kp_total": kps_total,
        "kp_touched": kps_touched,
        "questions_total": q_total,
        "questions_attempted": len(attempted),
        "question_consumption": round(len(attempted) / q_total, 4) if q_total else 0.0,
    }


def _attempt_order(path, data) -> tuple:
    """作答时间线排序键。

    主键用**交卷时刻**而不是 `date`：`date` 是出卷那天，一张周五出、周日交的卷
    按 date 排会插到周六前面，趋势与"最近三次"就取错样本。
    卷号只精确到秒（A20261013033217-681bce），同一秒内交两张卷时按文件名的
    随机后缀排序会把时间线打乱，所以再用 mtime（100ns 粒度）做同秒内的决胜键。
    """
    try:
        seq = path.stat().st_mtime_ns
    except OSError:
        seq = 0
    stamp = (data.get("submitted_at") or data.get("created_at")
             or data.get("date") or "")
    return (str(stamp), seq, path.name)


def _load_attempts() -> list:
    d = store.state_path("attempts")
    if not d.is_dir():
        return []
    rows = []
    for p in sorted(d.glob("*.json")):
        try:
            data = store.read_json(p)
        except ValueError:
            continue          # 坏文件由 damaged_attempts() 报出来，别拖垮整条时间线
        if isinstance(data, dict) and data.get("items"):
            rows.append((_attempt_order(p, data), data))
    rows.sort(key=lambda r: r[0])
    return [data for _, data in rows]


def damaged_attempts() -> list:
    """读不出来的答卷文件名。

    断电或强行中断会留下半截 JSON。跳过它是对的，但静默跳过等于悄悄少了几次
    作答记录，所以 status/history 拿这个列表提醒用户档案有问题。
    """
    d = store.state_path("attempts")
    if not d.is_dir():
        return []
    out = []
    for p in sorted(d.glob("*.json")):
        try:
            data = store.read_json(p)
        except ValueError:
            out.append(p.name)
            continue
        if not isinstance(data, dict):
            out.append(p.name)
    return out


def attempts(subject: str = None, kind: str = None) -> list:
    out = []
    for att in _load_attempts():
        if subject and att.get("subject") != subject:
            continue
        if kind and att.get("kind") != kind:
            continue
        out.append(att)
    return out
