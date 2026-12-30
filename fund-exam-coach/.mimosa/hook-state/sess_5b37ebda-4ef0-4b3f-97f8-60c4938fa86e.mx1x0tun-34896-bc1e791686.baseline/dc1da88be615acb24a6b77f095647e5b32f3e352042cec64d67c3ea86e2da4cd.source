# -*- coding: utf-8 -*-
"""逐日学习计划与测试计划。

三条设计原则：

1. **先算能不能走完，再排计划。** 用户给的是"11 月 8 号考、每天 40 分钟"，
   技能必须先告诉他按全部章节走需要多少时间。排一份注定做不完的计划，
   比告诉他"不够"更有害。
2. **二轮/冲刺的任务写规格，不写死章节。** 现在还不知道他哪里薄弱，
   所以计划里存 `dyn` 标记，每天展开时再按实时进度算（见 resolve_day）。
3. **章末测跟着章节走。** 每章学完当天/次日就配测，题量按考点数在 5-20 之间
   浮动；但绝不超过该章实际可用题量——题不够就说不够，不许凑数重复。
"""
from __future__ import annotations

import math
from datetime import date, timedelta

from . import store

PHASE_BASIC = "一轮基础"
PHASE_SOLID = "二轮强化"
PHASE_SPRINT = "三轮模考冲刺"
TYPE_LABEL = {"study": "精读", "chapter_quiz": "章末测", "review_day": "周复盘",
              "mock": "全真模考", "mock_review": "模考复盘", "error_clear": "错题清零",
              "special": "专项训练", "mixed_quiz": "跨章混合测", "weak_restudy": "薄弱重学",
              "sprint_notes": "速记回炉", "rest": "休整"}


class PlanError(ValueError):
    pass


def quiz_size(chapter, quiz_min: int = 5, quiz_max: int = 20, available: int = 0) -> int:
    """章末测题量：按考点数推，夹在 [quiz_min, quiz_max]，再被实际题量封顶。"""
    wanted = max(quiz_min, round(chapter.kp_count * 1.5)) if chapter.kp_count else quiz_min
    size = min(quiz_max, wanted)
    if available:
        size = min(size, available)
    return max(0, size)


def _chapter_minutes(chapter, quiz_n: int) -> int:
    return int(chapter.est_minutes + quiz_n * 1.2 + 10)


def interleave(curriculum, subjects: list) -> list:
    """多科目按剩余学习时间加权轮换，避免一科学到头另一科还没碰。"""
    queues = {}
    remaining = {}
    for code in subjects:
        chs = curriculum.subject_chapters(code)
        if chs:
            queues[code] = list(chs)
            remaining[code] = sum(c.est_minutes for c in chs)
    out = []
    while any(queues.values()):
        code = max(queues, key=lambda c: remaining.get(c, 0))
        if not queues[code]:
            del queues[code]
            continue
        out.append(queues[code].pop(0))
        remaining[code] = sum(c.est_minutes for c in queues[code])
    return out


def _workdays(start: date, end: date, days_per_week: int) -> list:
    """考试日不进计划。days_per_week<7 时按每周休息 (7-days_per_week) 天排。

    休息日按真实星期落（周日优先，其次周六、周五），不是"砍掉窗口的前几天"——
    否则开始日期本身会被当成休息日，用户第一天就看不到任务。
    """
    all_days = []
    cur = start
    while cur < end:
        all_days.append(cur)
        cur += timedelta(days=1)
    rest = 7 - max(1, min(7, int(days_per_week)))
    if rest <= 0:
        return all_days
    rest_wd = {7 - i for i in range(rest)}
    out = [d for d in all_days if d.isoweekday() not in rest_wd]
    return out or all_days          # 窗口太短全撞上休息日时，别把计划排空


def workload(curriculum, subjects: list, profile: dict, quiz_min=5, quiz_max=20,
             mocks_per_subject=2) -> dict:
    """把"走完全部"需要的时间先算清楚。"""
    mocks_per_subject = max(1, int(mocks_per_subject or 1))
    chapters = interleave(curriculum, subjects)
    counts = curriculum.question_count_by_chapter()
    chapter_minutes = 0
    quiz_items = 0
    short = []
    for ch in chapters:
        n = quiz_size(ch, quiz_min, quiz_max, counts.get(ch.id, 0))
        chapter_minutes += _chapter_minutes(ch, n)
        quiz_items += n
        if n < quiz_min:
            short.append({"chapter": ch.id, "title": ch.title,
                          "available": counts.get(ch.id, 0), "target": quiz_min})
    mock_minutes = 0
    mocks = []
    for code in subjects:
        paper = curriculum.paper_config(code)
        m = int(paper.get("duration_minutes", 120)) + 45   # 45 分钟复盘
        mock_minutes += m * mocks_per_subject
        mocks.append({"subject": code, "duration_minutes": m,
                      "runs": mocks_per_subject,
                      "total_questions": paper.get("total_questions"),
                      "available_bank": len(curriculum.questions_of(subject=code,
                                                                   official_only=True))})
    weekly_reviews = 0
    return {
        "chapters": len(chapters),
        "chapter_minutes": chapter_minutes,
        "quiz_items": quiz_items,
        "mock_minutes": mock_minutes,
        "mocks": mocks,
        "total_required_minutes": chapter_minutes + mock_minutes,
        "round1_required_minutes": chapter_minutes,
        "chapters_below_quiz_min": short,
    }


def build_plan(curriculum, profile: dict, opts: dict | None = None) -> dict:
    opts = opts or {}
    quiz_min = int(opts.get("quiz_min", 5))
    quiz_max = int(opts.get("quiz_max", 20))
    days_per_week = max(1, min(7, int(opts.get("study_days_per_week",
                                               profile.get("study_days_per_week", 7)))))

    start = store.parse_date(profile.get("start_date"))
    exam = store.parse_date(profile.get("exam_date"))
    if not start:
        raise PlanError("缺少开始日期，无法排逐日计划")
    if not exam:
        exam = start + timedelta(days=int(opts.get("default_window_days", 60)))
        profile = dict(profile, exam_date=exam.isoformat(),
                       _assumed_exam_date=True)
    if exam <= start:
        raise PlanError(f"考试日期 {exam} 必须晚于开始日期 {start}")

    subjects = profile.get("subjects") or []
    unknown = [s for s in subjects if s not in curriculum.subjects()]
    if unknown:
        raise PlanError(f"画像里的科目代码不认识：{unknown}")
    if not subjects:
        raise PlanError("画像没有科目，请先确认岗位（roles.subject_plan）")

    day_list = _workdays(start, exam, days_per_week)
    if not day_list:
        raise PlanError("起始日到考试日之间没有可用于学习的日期")

    # mocks_per_subject 决定每科考几场全真模考；以前这个参数只在 CLI 上存在，
    # 排课时写死 2 场，--mocks 4 等于没传。
    mocks_per_subject = max(1, int(opts.get("mocks_per_subject", 2) or 2))
    load = workload(curriculum, subjects, profile, quiz_min, quiz_max,
                    mocks_per_subject=mocks_per_subject)
    daily_minutes = int(profile.get("daily_minutes") or 60)
    available = len(day_list) * daily_minutes

    # 三轮切分：模考日固定留给最后，强化留 25%，其余给一轮
    n_subjects = len(subjects)
    mock_slots = max(1, n_subjects * mocks_per_subject)
    sprint_days = min(max(mock_slots, math.ceil(len(day_list) * 0.15)),
                      max(1, len(day_list) // 3))
    solid_days = min(max(3, math.ceil(len(day_list) * 0.25)), max(1, len(day_list) // 3))
    basic_days = max(1, len(day_list) - sprint_days - solid_days)
    basic_capacity = basic_days * daily_minutes
    feasible = basic_capacity >= load["round1_required_minutes"] and available >= load[
        "total_required_minutes"]

    warnings = _feasibility_warnings(profile, day_list, load, available, basic_capacity,
                                     daily_minutes, feasible)

    chapters = interleave(curriculum, subjects)
    counts = curriculum.question_count_by_chapter()
    days = []
    cursor = 0            # day_list 游标
    used = 0              # 当日已用分钟

    def open_day(phase: str, d: date):
        return {"date": d.isoformat(), "weekday": "一二三四五六日"[d.weekday()],
                "phase": phase, "tasks": [], "minutes": 0, "day_index": len(days) + 1}

    current = open_day(PHASE_BASIC, day_list[0])
    opened = True         # current 还没写进 days；roll() 会把它落地

    def roll() -> bool:
        """结束当天并另起一天。没有可用日期时返回 False，调用方必须停止排课。

        这里刻意只让 roll() 一处负责 days.append：早期版本在两个分支里各 append
        一次，日期耗尽时会把同一天写进计划两遍，章末测还会被塞进已经排满的一天。
        """
        nonlocal current, cursor, used, opened
        days.append(current)
        opened = False
        cursor += 1
        if cursor >= len(day_list):
            return False
        current = open_day(PHASE_BASIC, day_list[cursor])
        used = 0
        opened = True
        return True

    for ch in chapters:
        available_q = counts.get(ch.id, 0)
        n = quiz_size(ch, quiz_min, quiz_max, available_q)
        quiz_minutes = int(n * 1.2)
        study_total = ch.est_minutes
        part = 0
        while study_total > 0:
            space = daily_minutes - used
            take = min(space, study_total)
            # 当天已用尽，或（第一章的第一块）剩余空间不足以开一个像样的学习块
            if space <= 0 or (part == 0 and take < 15 and study_total > 20):
                if not roll():
                    break
                continue
            part += 1
            current["tasks"].append({
                "type": "study", "subject": ch.subject, "chapter": ch.id,
                "title": ch.title, "minutes": take,
                "part": part,
                "kp_ids": [k.uid for k in ch.knowledge_points],
                "note": (f"{ch.title}｜{ch.kp_count} 个考点" if part == 1 else
                         f"{ch.title}（续 {part}）")})
            current["minutes"] += take
            used += take
            study_total -= take
        if not opened:
            break
        if n:
            room = daily_minutes - used
            if room < max(10, quiz_minutes) and not roll():
                break
            room = daily_minutes - used
            # 日预算本身比一场测还小（例如每天 15 分钟 vs 24 分钟的测）时，
            # 按当天放得下的题量缩测，而不是把这一天撑到超过用户说的时间。
            n_fit = min(n, max(1, int(room / 1.2)))
            q_minutes = int(n_fit * 1.2)
            current["tasks"].append({
                "type": "chapter_quiz", "subject": ch.subject, "chapter": ch.id,
                "title": f"{ch.title} 章末测", "size": n_fit,
                "minutes": q_minutes, "bank_available": available_q})
            current["minutes"] += q_minutes
            used += q_minutes
    if opened:
        days.append(current)

    # 补齐剩余天数：二轮/三轮
    covered = {d["date"] for d in days}
    remaining_days = [d for d in day_list if d.isoformat() not in covered]
    sprint_dates = set(d.isoformat() for d in day_list[-sprint_days:]) if sprint_days else set()
    for d in remaining_days:
        iso = d.isoformat()
        if iso in sprint_dates:
            phase, tasks = _sprint_tasks(curriculum, subjects, d, day_list, profile,
                                         mock_used=_mock_index(days, iso))
        else:
            phase, tasks = _solid_tasks(curriculum, subjects, d, profile,
                                        opts, quiz_min, quiz_max, days)
        if tasks:
            row = {"date": iso, "weekday": "一二三四五六日"[d.weekday()], "phase": phase,
                   "tasks": tasks, "minutes": sum(t.get("minutes", 0) for t in tasks),
                   "day_index": len(days) + 1}
            days.append(row)
        else:
            days.append({"date": iso, "weekday": "一二三四五六日"[d.weekday()],
                         "phase": phase, "tasks": [{"type": "rest", "minutes": 0}],
                         "minutes": 0, "day_index": len(days) + 1})
    days.sort(key=lambda x: x["date"])
    for i, row in enumerate(days, start=1):
        row["day_index"] = i
        row["remaining_days"] = (exam - date.fromisoformat(row["date"])).days

    checkpoints = _checkpoints(curriculum, days, subjects, profile)
    plan = {
        "profile": profile,
        "generated_at": store.today().isoformat(),
        "window": {"start": start.isoformat(), "exam": exam.isoformat(),
                   "calendar_days": (exam - start).days, "study_days": len(day_list),
                   "days_per_week": days_per_week},
        "phases": {"一轮基础": basic_days, "二轮强化": solid_days, "三轮模考冲刺": sprint_days},
        "workload": load,
        "capacity": {"daily_minutes": daily_minutes, "available_minutes": available,
                     "required_minutes": load["total_required_minutes"],
                     "round1_capacity": basic_capacity,
                     "round1_required": load["round1_required_minutes"]},
        "feasible": feasible,
        "warnings": warnings,
        "days": days,
        "checkpoints": checkpoints,
    }
    store.write_json(store.state_path("plan.json"), plan)
    return plan


def _mock_index(days, iso):
    return len([t for d in days if d["date"] < iso for t in d["tasks"] if t["type"] == "mock"])


def _sprint_tasks(curriculum, subjects, d: date, day_list, profile, mock_used=0):
    """三轮：逐科全真模考 + 复盘，最后一天错题清零。"""
    daily = int(profile.get("daily_minutes", 60))
    is_last = d == day_list[-1]
    if is_last:
        return PHASE_SPRINT, [
            {"type": "error_clear", "minutes": int(profile.get("daily_minutes", 60) * 0.6),
             "limit": 30, "note": "考前最后一天：只做错题本，不学新内容"},
            {"type": "sprint_notes", "minutes": int(profile.get("daily_minutes", 60) * 0.4),
             "note": "数字/时限/公式速记卡过一遍"}]
    if not subjects:
        return PHASE_SPRINT, [{"type": "sprint_notes", "minutes": daily,
                               "note": "画像无科目，无法安排模考"}]
    code = subjects[mock_used % len(subjects)]
    paper = curriculum.paper_config(code)
    tasks = [{"type": "mock", "subject": code, "minutes": min(daily, int(paper.get(
        "duration_minutes", 120))), "full": True,
        "total_questions": paper.get("total_questions"),
        "duration_minutes": paper.get("duration_minutes"),
        "pass_score": paper.get("pass_score"),
        "note": f"{curriculum.subjects().get(code, {}).get('name', code)} 全真模考"}]
    if daily >= int(paper.get("duration_minutes", 120)) + 30:
        tasks.append({"type": "mock_review", "subject": code, "minutes": daily - tasks[0]["minutes"],
                      "note": "逐题复盘，错题入本"})
    return PHASE_SPRINT, tasks


def _solid_tasks(curriculum, subjects, d: date, profile, opts, quiz_min, quiz_max, days):
    """二轮：薄弱重学（动态）+ 专项 + 跨章混合测。"""
    daily = int(profile.get("daily_minutes", 60))
    n = len([x for x in days if x["phase"] == PHASE_SOLID])
    special_kinds = ["calc", "multiple", "case", "judge"]
    tasks = [
        {"type": "weak_restudy", "dyn": "weak_chapters", "count": 2,
         "minutes": int(daily * 0.45), "subjects": subjects,
         "note": "按当天错题本自动选薄弱章节"},
        {"type": "mixed_quiz", "dyn": "mixed_quiz", "subjects": subjects,
         "size": opts.get("mixed_quiz_size", 15), "minutes": int(daily * 0.35)},
        {"type": "special", "kind": special_kinds[n % len(special_kinds)],
         "subjects": subjects, "minutes": int(daily * 0.2),
         "note": "专项突破（按题型短板轮转）"}]
    return PHASE_SOLID, tasks


def _feasibility_warnings(profile, day_list, load, available, basic_capacity,
                          daily_minutes, feasible) -> list:
    out = []
    if profile.get("_assumed_exam_date"):
        out.append({"level": "warn", "code": "exam_date_assumed",
                    "message": "未提供考试日期，按开始日 +60 天预估。请确认后重排。"})
    need = load["round1_required_minutes"]
    if basic_capacity < need:
        gap = need - basic_capacity
        extra = math.ceil(gap / max(1, len(day_list)))
        out.append({
            "level": "block", "code": "time_shortfall",
            "message": (f"一轮基础需要约 {need} 分钟，按当前节奏只有 {basic_capacity} 分钟；"
                        f"缺口 {gap} 分钟。三条出路：①每日加时到 {daily_minutes + extra} 分钟；"
                        f"②把考试日往后推 {math.ceil(gap / max(1, daily_minutes))} 个学习日；"
                        f"③先只学『掌握』级考点，可压缩约 30-40%。")})
    if load["chapters_below_quiz_min"]:
        out.append({"level": "warn", "code": "bank_thin",
                    "message": (f"{len(load['chapters_below_quiz_min'])} 个章节的可用题量低于章末测"
                                f"最少题数，章末测会被迫缩短（清单见 workload）。")})
    for m in load["mocks"]:
        if m["total_questions"] and m["available_bank"] < m["total_questions"]:
            out.append({"level": "warn", "code": "mock_bank_short", "subject": m["subject"],
                        "message": (f"{m['subject']} 题库共 {m['available_bank']} 题，"
                                    f"不足官方 {m['total_questions']} 题/卷；模考将按实际题量组卷并如实标注。")})
    if (exam_left := len(day_list)) <= 7:
        out.append({"level": "warn", "code": "very_short_window",
                    "message": f"只有 {exam_left} 个学习日，建议只做考点串讲 + 模考循环。"})
    if not out and not feasible:
        out.append({"level": "warn", "code": "tight", "message": "总体时间偏紧，按周复核进度。"})
    return out


def _checkpoints(curriculum, days, subjects, profile) -> list:
    """里程碑：每章一测 = 天然检查点；这里额外给出阶段验收线。"""
    rows = []
    for code in subjects:
        chs = curriculum.subject_chapters(code)
        target = curriculum.paper_config(code).get("pass_score", 60)
        done = [d["date"] for d in days
                for t in d["tasks"]
                if t["type"] in ("chapter_quiz", "mock") and t.get("subject") == code]
        rows.append({"name": f"{code} 一轮验收", "subject": code, "chapters": len(chs),
                     "pass_line": target,
                     "date": done[-1] if done else None,
                     "rule": f"{code} 全部章节测完成 + 模考 ≥ {target} 分视为可报考"})
    last_quiz = [d for d in days for t in d["tasks"] if t["type"] in ("chapter_quiz", "mock")]
    if last_quiz:
        rows.append({"name": "考前终检", "date": last_quiz[-1]["date"],
                     "rule": "错题本剩余 ≤ 10%，且全部模考过线"})
    return rows


def resolve_day(day: dict, curriculum) -> dict:
    """把动态任务展开成今天真正要做的事。计划里的 dyn 在这里落地。"""
    from . import progress as prog
    out = {"date": day["date"], "phase": day["phase"], "weekday": day.get("weekday", ""),
           "remaining_days": day.get("remaining_days"), "tasks": [], "minutes": 0}
    subjects = day.get("subjects") or []
    for t in day["tasks"]:
        task = dict(t)
        if task.get("dyn") == "weak_chapters":
            weak = prog.weak_chapters(curriculum, task.get("subjects") or None,
                                      limit=task.get("count", 2))
            if not weak:
                task["status"] = "skipped"
                task["note"] = "尚无错题记录，二轮改为按未掌握章节复习"
                subjects_hint = task.get("subjects") or []
                pending = prog.unstudied_chapters(curriculum, subjects_hint)
                task["chapters"] = [{"chapter": c.id, "title": c.title} for c in pending[:2]]
            else:
                task["chapters"] = [{"chapter": w["key"], "title": w.get("title", ""),
                                     "accuracy": w["accuracy"], "wrong": w["wrong"]} for w in weak]
        elif task.get("dyn") == "mixed_quiz":
            from . import quiz
            try:
                spec = quiz.build_mixed_quiz(curriculum, subjects=task.get("subjects") or None,
                                             size=task.get("size", 15),
                                             prefer=("wrong", "weak"), seed=task.get("seed"))
                # spec["questions"] 是卷面 dict，不是 Question 对象
                meta = spec.get("meta") or {}
                task["questions"] = [q["id"] for q in spec["questions"]]
                task["note"] = (f"跨章混合测 {len(task['questions'])} 题，"
                                f"覆盖 {len(meta.get('chapters_covered') or [])} 章")
            except quiz.QuizError as exc:
                task["status"] = "empty"
                task["note"] = str(exc)
        elif task.get("dyn") == "error_clear" or task["type"] == "error_clear":
            from . import review
            items = review.due_review(limit=task.get("limit", 20))
            task["count"] = len(items)
            task["note"] = (f"今日到期错题 {len(items)} 题" if items
                            else "无到期错题，可做全量错题重练")
        out["tasks"].append(task)
        out["minutes"] += int(task.get("minutes", 0))
    return out


def find_day(plan: dict, iso_date: str) -> dict | None:
    for d in plan.get("days", []):
        if d["date"] == iso_date:
            return d
    return None


def load_plan() -> dict:
    return store.read_json(store.state_path("plan.json"), default={}) or {}


def summarize(plan: dict) -> dict:
    days = plan.get("days", [])
    return {
        "window": plan.get("window"),
        "phases": plan.get("phases"),
        "feasible": plan.get("feasible"),
        "study_days": len(days),
        "study_tasks": len([t for d in days for t in d["tasks"] if t["type"] == "study"]),
        "chapter_quizzes": len([t for d in days for t in d["tasks"] if t["type"] == "chapter_quiz"]),
        "mocks": len([t for d in days for t in d["tasks"] if t["type"] == "mock"]),
        "total_planned_minutes": sum(d.get("minutes", 0) for d in days),
        "warnings": plan.get("warnings", []),
    }
