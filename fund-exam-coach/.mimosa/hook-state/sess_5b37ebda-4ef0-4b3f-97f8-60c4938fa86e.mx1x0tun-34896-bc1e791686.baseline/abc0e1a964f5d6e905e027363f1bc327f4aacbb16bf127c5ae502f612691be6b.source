# -*- coding: utf-8 -*-
"""逐日计划：容量先算、任务写规格、日期不重复、每天不超时。

这里最要紧的三条不变量都是修过的真问题：
- 任何一天的分钟数不得超过画像承诺的 daily_minutes（早期版本会把章末测塞进
  已经排满的一天，用户拿到的是"每天 90 分钟"、实际 110 分钟的计划）；
- 日期耗尽时 roll() 只允许一处 append，否则同一天被写两遍；
- 二轮/冲刺的任务是 dyn 规格，resolve_day 展开时 mixed_quiz 的
  spec["questions"] 是卷面 dict 列表而不是 Question 对象。
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from core import planner, quiz, roles
from core.model import Curriculum

QUIZ_MIN, QUIZ_MAX = 5, 20


def build(cur, subjects=("S1", "S2"), minutes=90, start="2026-10-14", exam="2026-12-25",
          dpw=6, role="sales_public", **opts):
    profile = roles.make_profile(role, list(subjects), start, exam, minutes)
    return planner.build_plan(cur, profile, dict({"study_days_per_week": dpw}, **opts))


def tasks_of(plan, *types):
    return [t for d in plan["days"] for t in d["tasks"] if t["type"] in types]


# ---------------------------------------------------------------- 结构


def test_plan_has_all_three_phases(plan):
    assert set(plan["phases"]) == {planner.PHASE_BASIC, planner.PHASE_SOLID,
                                   planner.PHASE_SPRINT}
    assert all(v > 0 for v in plan["phases"].values())
    assert set(d["phase"] for d in plan["days"]) == set(plan["phases"])
    # 阶段天数之和 = 学习日总数
    assert sum(plan["phases"].values()) == plan["window"]["study_days"] == len(plan["days"])


def test_every_exam_relevant_chapter_enters_the_plan(cur, plan):
    need = {c.id for c in cur.chapters_of(["S1", "S2"])}
    studied = {t["chapter"] for d in plan["days"] for t in d["tasks"] if t.get("chapter")}
    assert studied >= need, f"漏章：{sorted(need - studied)[:5]}"
    assert {d["subject"] for t in tasks_of(plan, "study") for d in [t]} <= {"S1", "S2"}


def test_every_chapter_gets_a_chapter_quiz_in_size_range(cur, plan):
    quizzes = tasks_of(plan, "chapter_quiz")
    covered = {q["chapter"] for q in quizzes}
    need = {c.id for c in cur.chapters_of(["S1", "S2"])}
    assert covered == need, f"缺章末测：{sorted(need - covered)[:5]}"
    assert all(QUIZ_MIN <= q["size"] <= QUIZ_MAX for q in quizzes)
    assert all(q["size"] <= q["bank_available"] for q in quizzes), "题量不许超过该章实际可用题量"


def test_quiz_size_is_exactly_what_planner_would_compute(cur, plan):
    counts = cur.question_count_by_chapter()
    for q in tasks_of(plan, "chapter_quiz"):
        ch = cur.chapters[q["chapter"]]
        assert q["size"] == planner.quiz_size(ch, QUIZ_MIN, QUIZ_MAX, counts.get(ch.id, 0))


def test_quiz_size_bounds_and_bank_cap(cur):
    """题量按考点数推，夹在 [5,20]，再被该章实际题量封顶。"""
    for cid in ("S1-C01", "S2-C09", "S3-C08"):
        ch = cur.chapters[cid]
        bank = len(cur.questions_of(chapter=cid))
        uncapped = planner.quiz_size(ch, QUIZ_MIN, QUIZ_MAX, 0)
        assert QUIZ_MIN <= uncapped <= QUIZ_MAX, cid
        assert uncapped == min(QUIZ_MAX, max(QUIZ_MIN, round(ch.kp_count * 1.5)))
        assert planner.quiz_size(ch, QUIZ_MIN, QUIZ_MAX, bank) == min(uncapped, bank)
        for scarce in (1, 3):
            assert planner.quiz_size(ch, QUIZ_MIN, QUIZ_MAX, scarce) == scarce, "题不够就照实缩"


def test_mock_days_are_scheduled_for_every_subject_in_sprint(cur, plan):
    mocks = tasks_of(plan, "mock")
    assert len(mocks) >= 2 * len(plan["profile"]["subjects"])
    assert {m["subject"] for m in mocks} == set(plan["profile"]["subjects"])
    for m in mocks:
        assert m["full"] is True
        cfg = cur.paper_config(m["subject"])
        assert m["total_questions"] == cfg["total_questions"]
        assert m["duration_minutes"] == cfg["duration_minutes"]
        assert m["pass_score"] == cfg["pass_score"]


def test_mocks_per_subject_actually_controls_sprint_and_workload(cur):
    """--mocks 以前等于没传：排课写死每科 2 场，workload 连一场的复盘时间都不算足。"""
    kw = dict(dpw=4)      # 窗口够走完一轮，但 15% 的天数上限压不住"每科 4 场"的槽位数
    base = build(cur, ("S1", "S2"), 90, mocks_per_subject=1, **kw)
    more = build(cur, ("S1", "S2"), 90, mocks_per_subject=4, **kw)
    assert base["phases"][planner.PHASE_SPRINT] < more["phases"][planner.PHASE_SPRINT]
    base_mocks, more_mocks = tasks_of(base, "mock"), tasks_of(more, "mock")
    assert len(more_mocks) > len(base_mocks), "每科 4 场必须比每科 1 场排出更多模考"
    assert {m["subject"] for m in more_mocks} == {"S1", "S2"}
    one = cur.paper_config("S1")["duration_minutes"] + 45
    assert base["workload"]["mock_minutes"] == one * 2 * 1
    assert more["workload"]["mock_minutes"] == one * 2 * 4
    assert more["workload"]["mocks"][0]["runs"] == 4


# ---------------------------------------------------------------- 每日负荷


@pytest.mark.parametrize("subjects,minutes,dpw", [
    (("S1", "S2"), 90, 6), (("S1", "S2", "S3"), 45, 7), (("S1", "S3"), 60, 5),
    (("S1", "S2"), 120, 7), (("S2",), 30, 7), (("S1",), 25, 6), (("S3",), 40, 5),
])
def test_no_day_ever_exceeds_profiled_daily_minutes(cur, subjects, minutes, dpw):
    p = build(cur, subjects, minutes, dpw=dpw)
    for d in p["days"]:
        assert d["minutes"] <= minutes, f"{d['date']} 排了 {d['minutes']} 分钟 > {minutes}"
        assert d["minutes"] == sum(t.get("minutes", 0) for t in d["tasks"])


def test_tiny_daily_budget_still_respects_daily_minutes(cur):
    """日预算小于一场章末测时，计划要缩题量而不是把这天撑爆。"""
    p = build(cur, ("S1",), 15, dpw=6)
    assert all(d["minutes"] <= 15 for d in p["days"]), \
        [(d["date"], d["minutes"]) for d in p["days"] if d["minutes"] > 15][:3]


def test_chapter_study_is_split_across_days_instead_of_overflowing(cur):
    """一章的 est_minutes 大于一天容量时必须拆成多个 part，而不是把一天撑爆。"""
    p = build(cur, ("S1", "S2"), 30)
    parts = {}
    for t in tasks_of(p, "study"):
        parts.setdefault(t["chapter"], set()).add(t["part"])
    assert any(len(v) > 1 for v in parts.values()), "小日容量下应当出现跨天拆分"
    assert all(d["minutes"] <= 30 for d in p["days"])


# ---------------------------------------------------------------- 日期完整性


def test_dates_are_unique_sorted_and_inside_the_window(plan):
    dates = [d["date"] for d in plan["days"]]
    assert len(dates) == len(set(dates)) == len(plan["days"])
    assert dates == sorted(dates)
    assert [d["day_index"] for d in plan["days"]] == list(range(1, len(dates) + 1))
    start = date.fromisoformat(plan["window"]["start"])
    exam = date.fromisoformat(plan["window"]["exam"])
    for d in plan["days"]:
        day = date.fromisoformat(d["date"])
        assert start <= day < exam, "考试日不进计划"
        assert d["remaining_days"] == (exam - day).days


@pytest.mark.parametrize("days_window", [3, 5, 9])
def test_exhausted_dates_never_write_the_same_day_twice(cur, days_window):
    """日期不够时必须停笔（并给出不足警示），绝不能把同一天重复塞进计划。"""
    start = date(2026, 10, 14)
    p = build(cur, ("S1", "S2"), 40, start=start.isoformat(),
              exam=(start + timedelta(days=days_window)).isoformat(), dpw=7)
    dates = [d["date"] for d in p["days"]]
    assert len(dates) == len(set(dates)), f"日期被重复写入：{dates}"
    assert len(dates) <= days_window
    assert all(d["minutes"] <= 40 for d in p["days"])
    assert p["feasible"] is False
    assert any(w["code"] == "time_shortfall" for w in p["warnings"])


def test_study_days_per_week_reduces_the_number_of_study_days(cur):
    p6 = build(cur, ("S1", "S2"), 90, dpw=6)
    p5 = build(cur, ("S1", "S2"), 90, dpw=5)
    assert p5["window"]["study_days"] < p6["window"]["study_days"]
    assert len(p5["days"]) == p5["window"]["study_days"]
    assert p6["window"]["study_days"] < p6["window"]["calendar_days"]


# ---------------------------------------------------------------- 容量判断


def test_capacity_and_feasibility_are_self_consistent(cur, plan):
    cap, load = plan["capacity"], plan["workload"]
    assert cap["daily_minutes"] == plan["profile"]["daily_minutes"]
    assert cap["available_minutes"] == plan["window"]["study_days"] * cap["daily_minutes"]
    assert cap["required_minutes"] == load["total_required_minutes"]
    assert load["total_required_minutes"] == load["chapter_minutes"] + load["mock_minutes"]
    expected = (cap["round1_capacity"] >= load["round1_required_minutes"]
                and cap["available_minutes"] >= cap["required_minutes"])
    assert plan["feasible"] is expected
    assert isinstance(plan["feasible"], bool)


def test_workload_counts_come_from_the_curriculum(cur, plan):
    load = plan["workload"]
    assert load["chapters"] == len(cur.chapters_of(plan["profile"]["subjects"]))
    assert {m["subject"] for m in load["mocks"]} == set(plan["profile"]["subjects"])
    for m in load["mocks"]:
        assert m["total_questions"] == cur.paper_config(m["subject"])["total_questions"]
        assert m["available_bank"] == len(cur.questions_of(subject=m["subject"],
                                                           official_only=True))
        assert m["available_bank"] >= m["total_questions"], "题库撑不起全真模考必须能被发现"


def test_infeasible_profile_gets_a_block_level_warning(cur):
    p = build(cur, ("S1", "S2", "S3"), 20)
    assert p["feasible"] is False
    codes = {w["code"] for w in p["warnings"]}
    assert "time_shortfall" in codes
    block = [w for w in p["warnings"] if w["level"] == "block"]
    assert block and "分钟" in block[0]["message"]


def test_assumed_exam_date_is_flagged(cur):
    profile = roles.make_profile("sales_public", ["S1"], "2026-10-14", None, 60)
    p = planner.build_plan(cur, profile, {})
    assert any(w["code"] == "exam_date_assumed" for w in p["warnings"])
    assert p["window"]["exam"] > p["window"]["start"]


def test_checkpoints_carry_the_official_pass_line(cur, plan):
    rows = plan["checkpoints"]
    assert rows
    for code in plan["profile"]["subjects"]:
        hit = [r for r in rows if r.get("subject") == code]
        assert hit and hit[0]["pass_line"] == cur.paper_config(code)["pass_score"]
        assert hit[0]["chapters"] == len(cur.subject_chapters(code))
    final = [r for r in rows if r.get("name") == "考前终检"]
    assert final and final[0]["date"] in {d["date"] for d in plan["days"]}


# ---------------------------------------------------------------- 落盘


def test_plan_is_written_into_the_isolated_state_dir(cur, tmp_data):
    p = build(cur, ("S2",), 60)
    f = tmp_data / "state" / "plan.json"
    assert f.is_file(), "计划必须落到隔离出来的状态目录，而不是包内 data/"
    assert planner.load_plan()["days"] == p["days"]
    assert "attempts" not in [x.name for x in f.parent.iterdir()]


def test_find_day_and_summarize_agree_with_the_plan(plan):
    known = plan["days"][7]["date"]
    assert planner.find_day(plan, known)["date"] == known
    assert planner.find_day(plan, "1999-01-01") is None
    s = planner.summarize(plan)
    assert s["study_days"] == len(plan["days"])
    assert s["chapter_quizzes"] == len(tasks_of(plan, "chapter_quiz"))
    assert s["mocks"] == len(tasks_of(plan, "mock"))
    assert s["total_planned_minutes"] == sum(d["minutes"] for d in plan["days"])
    assert s["feasible"] is plan["feasible"]
    assert s["phases"] == plan["phases"]


# ---------------------------------------------------------------- 输入校验


def test_bad_profiles_are_rejected_before_scheduling(cur):
    with pytest.raises(planner.PlanError):
        planner.build_plan(cur, {"subjects": ["S9"], "start_date": "2026-10-14",
                                 "exam_date": "2026-12-25", "daily_minutes": 60}, {})
    with pytest.raises(planner.PlanError):
        planner.build_plan(cur, {"subjects": [], "start_date": "2026-10-14",
                                 "exam_date": "2026-12-25", "daily_minutes": 60}, {})
    with pytest.raises(planner.PlanError):
        planner.build_plan(cur, {"subjects": ["S1"], "start_date": None,
                                 "exam_date": None, "daily_minutes": 60}, {})
    with pytest.raises(planner.PlanError):
        planner.build_plan(cur, {"subjects": ["S1"], "start_date": "2026-12-25",
                                 "exam_date": "2026-12-25", "daily_minutes": 60}, {})


# ---------------------------------------------------------------- resolve_day


def test_resolve_day_expands_every_day_of_the_plan_without_error(cur, plan):
    for d in plan["days"]:
        r = planner.resolve_day(d, cur)
        assert r["date"] == d["date"] and r["phase"] == d["phase"]
        assert len(r["tasks"]) == len(d["tasks"])
        assert r["minutes"] == sum(t.get("minutes", 0) for t in r["tasks"]) >= 0


def test_resolve_day_expands_every_declared_task_type(cur):
    """8 种以上任务类型都要能展开，且不许改动原计划里的任务对象。"""
    day = {"date": "2026-11-20", "weekday": "五", "phase": planner.PHASE_SOLID,
           "remaining_days": 35, "minutes": 0,
           "tasks": [{"type": "study", "subject": "S2", "chapter": "S2-C12",
                      "title": "章", "minutes": 20, "kp_ids": ["S2-12.2.a"], "part": 1},
                     {"type": "chapter_quiz", "subject": "S2", "chapter": "S2-C12",
                      "title": "章末测", "size": 8, "minutes": 10},
                     {"type": "review_day", "minutes": 10},
                     {"type": "mock", "subject": "S2", "minutes": 30, "full": True,
                      "total_questions": 100, "duration_minutes": 120, "pass_score": 60},
                     {"type": "mock_review", "subject": "S2", "minutes": 10},
                     {"type": "error_clear", "minutes": 15, "limit": 20},
                     {"type": "special", "kind": "calc", "subjects": ["S2"], "minutes": 10},
                     {"type": "mixed_quiz", "dyn": "mixed_quiz", "subjects": ["S2"],
                      "size": 12, "minutes": 15},
                     {"type": "weak_restudy", "dyn": "weak_chapters", "subjects": ["S2"],
                      "count": 2, "minutes": 20},
                     {"type": "sprint_notes", "minutes": 20},
                     {"type": "rest", "minutes": 0}]}
    assert {t["type"] for t in day["tasks"]} == set(planner.TYPE_LABEL), "任务类型清单已变化"
    before = [dict(t) for t in day["tasks"]]
    r = planner.resolve_day(day, cur)
    assert len(r["tasks"]) == len(day["tasks"])
    assert {t["type"] for t in r["tasks"]} == set(planner.TYPE_LABEL)
    assert day["tasks"] == before, "resolve_day 只能展开副本，不许改写计划本体"


def test_resolve_day_lands_mixed_quiz_dyn_as_question_ids(cur):
    """spec["questions"] 是卷面 dict 列表，展开成任务时必须取 q["id"]。"""
    day = {"date": "2026-11-20", "phase": planner.PHASE_SOLID, "minutes": 0,
           "tasks": [{"type": "mixed_quiz", "dyn": "mixed_quiz", "subjects": ["S2"],
                      "size": 12, "minutes": 15, "seed": 42}]}
    task = planner.resolve_day(day, cur)["tasks"][0]
    assert task.get("status") != "empty"
    assert isinstance(task["questions"], list) and task["questions"]
    assert all(isinstance(i, str) for i in task["questions"]), "dyn 展开后必须只剩题号"
    assert all(i in cur.questions for i in task["questions"])
    assert "覆盖" in task["note"]
    paper = quiz.build_from_ids(cur, task["questions"], kind="mixed")
    assert paper["size"] == len(task["questions"])


def test_resolve_day_reuses_the_same_seed_for_the_same_task(cur):
    day = {"date": "2026-11-20", "phase": planner.PHASE_SOLID, "minutes": 0,
           "tasks": [{"type": "mixed_quiz", "dyn": "mixed_quiz", "subjects": ["S2"],
                      "size": 10, "minutes": 12, "seed": "fixed"}]}
    a = planner.resolve_day(day, cur)["tasks"][0]["questions"]
    b = planner.resolve_day(day, cur)["tasks"][0]["questions"]
    assert a == b, "同种子必须给同一张卷，否则纸面日课单无法复现"


def test_resolve_day_mixed_quiz_reports_empty_instead_of_raising(cur):
    day = {"date": "2026-11-20", "phase": planner.PHASE_SOLID, "minutes": 0,
           "tasks": [{"type": "mixed_quiz", "dyn": "mixed_quiz", "subjects": ["S2"],
                      "size": 10 ** 6, "minutes": 15}]}
    task = planner.resolve_day(day, cur)["tasks"][0]
    assert task["status"] == "empty" and task["note"]
    assert "questions" not in task


def test_resolve_day_weak_restudy_falls_back_without_attempts(cur, plan):
    """还没有作答记录时不能报"薄弱章节=0 就跳过"，要退到未学章节。"""
    day = {"date": "2026-11-20", "phase": planner.PHASE_SOLID, "minutes": 0,
           "tasks": [{"type": "weak_restudy", "dyn": "weak_chapters", "subjects": ["S2"],
                      "count": 2, "minutes": 20}]}
    task = planner.resolve_day(day, cur)["tasks"][0]
    assert task["status"] == "skipped"
    assert task["chapters"] and all(c["chapter"] in cur.chapters for c in task["chapters"])
    assert all(cur.chapters[c["chapter"]].subject == "S2" for c in task["chapters"])


def test_resolve_day_error_clear_counts_due_items(cur, plan):
    day = {"date": plan["days"][-1]["date"], "phase": planner.PHASE_SPRINT, "minutes": 0,
           "tasks": [{"type": "error_clear", "minutes": 20, "limit": 30}]}
    task = planner.resolve_day(day, cur)["tasks"][0]
    assert task["count"] == 0, "空错题本展开后必须是 0 而不是报错"
    assert "无到期错题" in task["note"]


def test_resolve_day_sprint_landing(cur, plan):
    """冲刺日的 dyn/规格要能落地成当天真正做的事。"""
    sprint_days = [d for d in plan["days"] if d["phase"] == planner.PHASE_SPRINT]
    mock_day = next(d for d in sprint_days if any(t["type"] == "mock" for t in d["tasks"]))
    r = planner.resolve_day(mock_day, cur)
    mock = next(t for t in r["tasks"] if t["type"] == "mock")
    assert mock["subject"] in plan["profile"]["subjects"]
    assert mock["minutes"] <= plan["capacity"]["daily_minutes"]
    assert mock["pass_score"] == cur.paper_config(mock["subject"])["pass_score"]

    last = plan["days"][-1]
    assert {t["type"] for t in last["tasks"]} == {"error_clear", "sprint_notes"}
    rl = planner.resolve_day(last, cur)
    assert any(t["type"] == "sprint_notes" for t in rl["tasks"])
    assert rl["minutes"] <= plan["capacity"]["daily_minutes"]
    assert all("dyn" not in t or t.get("questions") is not None or t.get("chapters") is not None
               or t.get("status") in ("skipped", "empty")
               for t in r["tasks"] + rl["tasks"]), "dyn 任务展开后必须落地或明确标注状态"


def test_interleave_keeps_subject_order_and_covers_every_chapter(cur):
    chs = planner.interleave(cur, ["S1", "S2", "S3"])
    assert {c.id for c in chs} == {c.id for c in cur.chapters.values()}
    for code in ("S1", "S2", "S3"):
        seq = [c.number for c in chs if c.subject == code]
        assert seq == sorted(seq), f"{code} 章节被排乱了"
    first_subjects = [c.subject for c in chs[:6]]
    assert len(set(first_subjects)) >= 2, "轮换取章：不能一科学完才碰下一科"
