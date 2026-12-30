# -*- coding: utf-8 -*-
"""判分与诊断：分数、过线判定、置信度折扣、分项正确率。

分数本身不是目的，**这份分数能不能指导下一步动作**才是。所以这里的不变量：
- 百分制 = 正确题数/总题数×100，passed 必须严格等于 score >= pass_line；
- 合格线只从官方卷面配置读（meta.pass_score），非官方模考不给过线结论；
- 缩卷模考的分数不可比：passed 仍按分数算，但 pass_label/next_action 不许说"过线"；
- readiness 逐科取模考样本，一科的高分不能给另一科背书；
- 只要卷里有 needs-verify 的题，untrusted_items 与 score_caveat 就必须非空；
- 四个维度（章节/题型/考点/科目）拆出来的正确率都要落在 [0,1] 且能对回总数。
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from core import grading, quiz, store

MOCK_SIZE = 20


@pytest.fixture()
def mock_paper(cur):
    return quiz.build_mock(cur, "S1", size=MOCK_SIZE, seed=5)


@pytest.fixture()
def mock_attempt(cur, mock_paper, submit):
    return submit(mock_paper, ratio=0.6, seed=11)


def answer_map(paper, wrong_count=0):
    """全对作答，并把前 wrong_count 题改错（改成某个错误选项，不是空答）。"""
    out = {}
    flipped = 0
    for q in paper["questions"]:
        km = q["key_map"]
        wanted = set(paper["answer_key"][q["id"]])
        correct_disp = sorted(d for d, o in km.items() if o in wanted)
        wrong_disp = sorted(d for d in km if d not in correct_disp)
        if wrong_disp and flipped < wrong_count:
            flipped += 1
            out[q["id"]] = wrong_disp[0] if q["type"] != "multiple" else "".join(wrong_disp[:1])
        else:
            out[q["id"]] = "".join(correct_disp)
    assert flipped == wrong_count, "该卷题目太少，无法制造指定错误数"
    return out


# ---------------------------------------------------------------- 分数与过线


def test_perfect_paper_scores_100_and_passes(cur, mock_paper, submit, all_correct):
    quiz.start(mock_paper)
    att = quiz.submit(mock_paper, all_correct(mock_paper))
    assert att["total"] == att["correct"] == mock_paper["size"]
    assert att["score"] == 100.0 and att["accuracy"] == 1.0
    assert att["passed"] is True and att["pass_line"] == 60
    assert att["margin"] == 40.0 and att["blank"] == 0 and att["wrong"] == 0


@pytest.mark.parametrize("ratio", [0.0, 0.3, 0.5, 0.55, 0.6, 0.7, 1.0])
def test_passed_always_equals_score_against_pass_line(cur, ratio, submit):
    paper = quiz.build_mock(cur, "S1", size=MOCK_SIZE, seed=int(ratio * 100) + 1)
    att = submit(paper, ratio=ratio, seed=int(ratio * 1000) + 3)
    assert att["pass_line"] == cur.paper_config("S1")["pass_score"]
    assert att["passed"] == (att["score"] >= att["pass_line"])
    assert att["margin"] == round(att["score"] - att["pass_line"], 1)
    assert att["score"] == round(att["accuracy"] * 100, 1)
    assert att["accuracy"] == round(att["correct"] / att["total"], 4)


def test_pass_line_only_comes_from_official_paper_config(cur):
    """章末测/混合测不给"过线"结论：线是官方模考的 60 分，不是练习卷的分数线。"""
    p = quiz.build_chapter_quiz(cur, "S1-C05", seed=3)
    quiz.start(p)
    att = quiz.submit(p, {})
    assert att["kind"] == "chapter"
    assert att["passed"] is None and "pass_line" not in att
    bare = {"id": "A-x", "kind": "mock", "items": [], "meta": {}}
    grading.attach_score(bare)
    assert bare["passed"] is None, "meta 里没有 pass_score 时不许编一条合格线"


def test_totals_add_up_and_blanks_are_counted(cur, mock_paper, submit):
    att = submit(mock_paper, ratio=0.5, seed=23)
    assert att["total"] == mock_paper["size"] == len(att["items"])
    assert att["correct"] + att["wrong"] == att["total"]
    assert att["wrong"] >= att["blank"] >= 1, "ratio<1 的作答要留出空答，否则空白统计无从验证"
    assert len([i for i in att["items"] if i["blank"]]) == att["blank"]
    assert all(i["blank"] == (not i["answered_display"]) for i in att["items"])


def test_multiple_select_partial_answer_scores_zero(cur):
    """官方口径：多选漏选不得分。"""
    paper = quiz.build_special(cur, "multiple", subjects=["S2"], size=4, seed=6)
    answers = {}
    for q in paper["questions"]:
        correct = paper["answer_key"][q["id"]]
        assert len(correct) >= 2
        km = q["key_map"]
        answers[q["id"]] = "".join(sorted(d for d, o in km.items() if o == correct[0]))
    quiz.start(paper)
    att = quiz.submit(paper, answers)
    assert att["correct"] == 0 and att["wrong"] == att["total"]


# ---------------------------------------------------------------- 置信度折扣


def test_needs_verify_paper_carries_untrusted_count_and_caveat(cur, mock_attempt):
    assert mock_attempt["untrusted_items"] == mock_attempt["total"] > 0
    caveat = mock_attempt["score_caveat"]
    assert "needs-verify" in caveat and "教材" in caveat
    assert f"{mock_attempt['untrusted_items']}/{mock_attempt['total']}" in caveat


def test_shrunk_mock_gets_its_own_caveat(cur, mock_attempt):
    short = mock_attempt["meta"]["short_by"]
    assert short > 0, "缩到 20 题的模考必然短于官方 100 题"
    assert "缩卷" in mock_attempt["paper_caveat"]
    assert f"缺 {short} 题" in mock_attempt["paper_caveat"]


def test_fully_trusted_attempt_omits_the_caveat(cur):
    qid = cur.questions_of(chapter="S1-C05")[0].id
    att = {"id": "A-t", "kind": "chapter", "meta": {},
           "items": [{"question_id": qid, "correct": True, "blank": False}],
           "confidence_by_question": {qid: "textbook-aligned"}}
    grading.attach_score(att)
    assert att["score"] == 100.0
    assert "untrusted_items" not in att and "score_caveat" not in att


def test_attach_score_is_stable_when_recomputed(cur, mock_attempt):
    snapshot = dict(mock_attempt)
    grading.attach_score(mock_attempt)
    for k in ("score", "accuracy", "correct", "wrong", "blank", "passed", "margin",
              "untrusted_items"):
        assert mock_attempt[k] == snapshot[k]


# ---------------------------------------------------------------- 分项拆算


@pytest.mark.parametrize("dim", ["chapter", "type", "kp", "subject"])
def test_breakdown_dimensions_yield_valid_rates(cur, mock_attempt, dim):
    rows = grading.breakdown(mock_attempt, cur, dim)
    assert rows, f"{dim} 拆不出分组"
    for r in rows:
        assert {"key", "total", "correct", "wrong", "accuracy", "label"} <= set(r)
        assert 0 <= r["accuracy"] <= 1, (dim, r)
        assert r["total"] >= r["correct"] and r["wrong"] == r["total"] - r["correct"]
        assert r["accuracy"] == round(r["correct"] / r["total"], 4)
    assert [r["accuracy"] for r in rows] == sorted(r["accuracy"] for r in rows), "薄弱在前"


@pytest.mark.parametrize("dim", ["chapter", "type", "subject"])
def test_breakdown_totals_reconcile_with_the_attempt(cur, mock_attempt, dim):
    rows = grading.breakdown(mock_attempt, cur, dim)
    assert sum(r["total"] for r in rows) == mock_attempt["total"]
    assert sum(r["correct"] for r in rows) == mock_attempt["correct"]


def test_kp_dimension_can_count_a_question_more_than_once(cur, mock_attempt):
    """一题可挂多个考点：按考点拆时它会落进几个桶，总数只增不减。"""
    rows = grading.breakdown(mock_attempt, cur, "kp")
    assert sum(r["total"] for r in rows) >= mock_attempt["total"]
    multi = [i for i in mock_attempt["items"] if len(i["kp_ids"]) > 1]
    if multi:
        assert sum(r["total"] for r in rows) > mock_attempt["total"]


def test_breakdown_of_a_perfect_paper_is_all_one(cur, mock_paper, submit):
    att = submit(mock_paper, ratio=1.0, seed=2)
    assert att["wrong"] == 0
    for dim in ("chapter", "type", "kp", "subject"):
        assert all(r["accuracy"] == 1.0 for r in grading.breakdown(att, cur, dim)), dim


# ---------------------------------------------------------------- 错题与成绩单


def test_wrong_items_carry_explanation_and_kp_links(cur, mock_attempt):
    rows = grading.wrong_items(mock_attempt, cur)
    assert len(rows) == mock_attempt["wrong"]
    for r in rows:
        assert r["analysis"] and len(r["analysis"]) >= 20
        assert r["stem"] and r["options"] and r["kp_ids"]
        assert r["confidence"] in ("needs-verify", "textbook-aligned")
        assert r["source_type"]
        assert "correct_answer_display" in r and "answered_display" in r
        # 错题报到的粒度是考点，不是"你错了 3 题"——否则转不成下一步动作
        assert r["kp_titles"] and all("（" in t for t in r["kp_titles"])
    # 模考卷里不该混进非官方题型，错题本回炉时也不该
    assert {r["type"] for r in rows} <= {"single", "calc", "case"}


def test_perfect_attempt_has_no_wrong_items(cur, mock_paper, submit):
    att = submit(mock_paper, ratio=1.0, seed=4)
    assert grading.wrong_items(att, cur) == []


def test_report_card_for_mock_answers_four_questions(cur, mock_attempt):
    card = grading.report_card(mock_attempt, cur)
    assert card["kind_label"] == "全真模考" and card["attempt_id"] == mock_attempt["id"]
    assert card["score"] == mock_attempt["score"]
    assert card["by_type"] and card["by_chapter"] and card["weak_points"]
    assert len(card["weak_points"]) <= 8 and card["weak_points"][0]["accuracy"] <= 1
    assert card["wrong_count"] == len(grading.wrong_items(mock_attempt, cur))
    assert card["next_action"], "成绩单必须回答下一步做什么"
    assert card["time_advice"]
    assert card["caveats"] and all(card["caveats"])
    assert any("needs-verify" in c for c in card["caveats"])


def test_report_card_chapter_kind_skips_chapter_breakdown(cur, submit):
    p = quiz.build_chapter_quiz(cur, "S1-C05", seed=9)
    att = submit(p, ratio=0.7, seed=9)
    card = grading.report_card(att, cur)
    assert card["kind_label"] == "章末测"
    assert card["by_chapter"] == [] and card["by_type"]
    assert card["passed"] is None and card["pass_line"] is None


@pytest.mark.parametrize("kind,builder", [
    ("chapter", lambda cur: quiz.build_chapter_quiz(cur, "S1-C05", seed=9)),
    ("mixed", lambda cur: quiz.build_mixed_quiz(cur, subjects=["S2"], size=12, seed=3)),
    ("special", lambda cur: quiz.build_special(cur, "calc", subjects=["S2"], size=10, seed=3)),
    ("error", lambda cur: quiz.build_from_ids(
        cur, [q.id for q in cur.questions_of(chapter="S3-C09")][:10])),
])
def test_every_kind_of_paper_answers_next_step(cur, kind, builder, submit):
    """章末测/混合测/专项/错题回炉都要闭环：只给模考写下一步，练习就白做。"""
    att = submit(builder(cur), ratio=0.6, seed=3)
    assert att["kind"] == kind
    card = grading.report_card(att, cur)
    assert card["next_action"], "成绩单必须回答下一步做什么"
    assert card["time_advice"], "没记用时也要给官方配速参照"
    assert "72" in card["time_advice"]
    assert card["attempt_id"] == att["id"] and card["kind"] == kind


def test_failed_mock_names_the_gap_and_the_worst_point(cur, submit):
    att = submit(quiz.build_mock(cur, "S1", size=MOCK_SIZE, seed=12), ratio=0.3, seed=12)
    assert att["passed"] is False, "30% 正确率理当不过线，否则这条断言没意义"
    card = grading.report_card(att, cur)
    assert f"距过线差 {abs(card['margin']):g} 分" in card["next_action"]
    assert card["weak_points"], "没过线却报不出薄弱考点，下一步动作就落不了地"
    assert card["weak_points"][0]["label"] in card["next_action"]


# ---------------------------------------------------------------- 卷面可比性


def test_shrunk_mock_may_not_claim_a_pass(cur, submit):
    """缩到 20 题也能算出 100 分，但"过线"这两个字它不配说。

    官方卷面 100 题、60 分线。题量缩一半时蒙对几题就能推过线，所以分数照算，
    结论必须改口，并把下一步指回"补一次全卷模考"。
    """
    att = submit(quiz.build_mock(cur, "S1", size=MOCK_SIZE, seed=44), ratio=1.0, seed=1)
    assert att["score"] == 100.0 and att["passed"] is True, "本用例要先真的'过线'才有意义"
    assert att["meta"]["short_by"] > 0
    assert att["score_comparable"] is False and att["full_paper"] is False
    card = grading.report_card(att, cur)
    assert card["score_comparable"] is False
    assert card["pass_label"] != "过线" and "不作过线结论" in card["pass_label"]
    assert "全真模考" in card["next_action"] and "cli.py mock" in card["next_action"]


def test_full_paper_mock_keeps_the_plain_pass_verdict(cur, submit):
    p = quiz.build_mock(cur, "S1", seed=45)
    assert p["meta"]["short_by"] == 0, "S1 题库必须够官方 100 题，否则测不到全卷分支"
    att = submit(p, ratio=0.8, seed=2)
    assert att["score_comparable"] is True and att["full_paper"] is True
    assert grading.report_card(att, cur)["pass_label"] == "过线"


def test_practice_paper_verdict_says_there_is_no_line(cur, submit):
    att = submit(quiz.build_chapter_quiz(cur, "S1-C05", seed=46), ratio=1.0, seed=3)
    assert att["passed"] is None
    assert grading.report_card(att, cur)["pass_label"] == "练习卷不计过线"


def test_official_paper_shape_survives_from_config_into_the_mock(cur):
    """卷面题型口径只在顶层 paper 段，合并漏了就会给模考元数据留一个空字段。"""
    cfg = cur.paper_config("S1")
    assert cfg["total_questions"] == 100 and cfg["pass_score"] == 60
    assert cfg["duration_minutes"] == 120 and cfg["full_score"] == 100
    assert "单选" in cfg["question_types_official"]
    assert cur.paper_config("NOPE")["total_questions"] == 100, "未知科目也要拿得到顶层默认"
    p = quiz.build_mock(cur, "S1", size=MOCK_SIZE, seed=47)
    assert "单选" in p["meta"]["question_types"]
    assert p["meta"]["full_score"] == 100


# ---------------------------------------------------------------- 就绪度与趋势


def test_readiness_is_unknown_before_any_mock(cur, plan):
    rd = grading.readiness(cur, ["S1", "S2"], plan)
    assert rd["level"] == "unknown"
    assert "模考" in rd["verdict"]
    assert rd["mock_average_recent"] is None and rd["mock_runs"] == 0
    assert rd["coverage"]["chapters_total"] == len(cur.chapters_of(["S1", "S2"]))
    assert rd["gap"] is None
    # 倒计时来自画像里的考试日，不是写死某个数
    exam = store.parse_date(plan["profile"]["exam_date"])
    assert rd["remaining_days"] == (exam - store.today()).days
    assert [s["subject"] for s in rd["subjects"]] == ["S1", "S2"]
    assert all(s["pass_line"] == cur.paper_config(s["subject"])["pass_score"]
               for s in rd["subjects"])


def test_readiness_uses_recent_mocks_and_coverage(cur, plan, submit):
    for i in range(2):
        att = submit(quiz.build_mock(cur, "S1", size=MOCK_SIZE, seed=30 + i), ratio=0.9, seed=i)
        assert att["kind"] == "mock"
    rd = grading.readiness(cur, ["S1"], plan)
    assert rd["level"] in ("green", "yellow", "red") and rd["level"] != "unknown"
    assert rd["mock_runs"] >= 2
    assert rd["mock_average_recent"] is not None
    assert rd["gap"] == round(rd["mock_average_recent"] - 60.0, 1)
    assert rd["errorbook"]["total"] >= 1
    assert "cover_ok" not in rd and rd["coverage"]["chapter_completion"] <= 1.0


def test_readiness_without_plan_has_no_countdown(cur):
    assert grading.readiness(cur, ["S1"], None)["remaining_days"] is None


def test_readiness_never_lets_one_subject_borrow_another_s_mocks(cur, plan, submit):
    """S2 考满分不能替 S1 说"可以报"——三科卷面不同，样本不通用。

    以前 readiness 把所有模考混成一个均值，只要有一科刷高分，另一科零基础
    也能拿到 green。现在逐科取样本，gap 按最差那一科算。
    """
    submit(quiz.build_mock(cur, "S2", size=MOCK_SIZE, seed=51), ratio=1.0, seed=5)
    submit(quiz.build_mock(cur, "S1", size=MOCK_SIZE, seed=52), ratio=0.2, seed=6)
    rd = grading.readiness(cur, ["S1", "S2"], plan)
    rows = {r["subject"]: r for r in rd["subjects"]}
    assert rows["S2"]["mock_average_recent"] == 100.0
    assert rows["S1"]["mock_average_recent"] < 60.0 < rows["S2"]["mock_average_recent"]
    assert rd["gap"] == round(rows["S1"]["mock_average_recent"] - 60.0, 1) < 0
    assert rd["level"] != "green"
    assert rd["mock_runs"] == 2


def test_readiness_flags_a_subject_without_any_mock(cur, plan, submit):
    from core import progress
    for ch in cur.chapters_of(["S1", "S2"]):
        progress.mark_studied(ch.id)
    submit(quiz.build_mock(cur, "S2", size=MOCK_SIZE, seed=53), ratio=1.0, seed=7)
    rd = grading.readiness(cur, ["S1", "S2"], plan)
    assert rd["subjects_without_mock"] == ["S1"]
    assert rd["level"] == "yellow" and rd["verdict"].startswith("S1")
    rows = {r["subject"]: r for r in rd["subjects"]}
    assert rows["S1"]["mock_runs"] == 0 and rows["S1"]["mock_average_recent"] is None


def test_readiness_caps_shrunk_only_subjects_at_yellow(cur, plan, submit):
    from core import progress
    for ch in cur.chapters_of(["S1", "S2"]):
        progress.mark_studied(ch.id)
    for code in ("S1", "S2"):
        att = submit(quiz.build_mock(cur, code, size=MOCK_SIZE, seed=54), ratio=1.0, seed=9)
        assert att["meta"]["short_by"] > 0
    rd = grading.readiness(cur, ["S1", "S2"], plan)
    assert rd["level"] != "red", rd["verdict"]
    assert sorted(rd["subjects_shrunk_only"]) == ["S1", "S2"]
    assert rd["level"] == "yellow" and "缩卷" in rd["verdict"]
    assert all(r["full_paper_runs"] == 0 for r in rd["subjects"])


def test_readiness_green_needs_a_full_paper_mock_per_subject(cur, plan, submit):
    """green 的三个条件一次给齐：覆盖率满、每科都有全卷模考且过线、错题本干净。"""
    from core import progress
    day = store.today() - timedelta(days=1)
    for ch in cur.chapters_of(["S1", "S2"]):
        progress.mark_studied(ch.id, kp_ids=[k.uid for k in ch.knowledge_points],
                              on_date=day)
    for code in ("S1", "S2"):
        att = submit(quiz.build_mock(cur, code, seed=55), ratio=1.0, seed=11)
        assert att["meta"]["short_by"] == 0 and att["passed"] is True
    rd = grading.readiness(cur, ["S1", "S2"], plan)
    assert rd["coverage"]["chapter_completion"] == 1.0
    assert rd["subjects_shrunk_only"] == [] and rd["subjects_without_mock"] == []
    assert rd["level"] == "green", rd["verdict"]


def test_trend_lists_every_submitted_attempt(cur, submit):
    scores = []
    for i in range(3):
        p = quiz.build_chapter_quiz(cur, ["S1-C05", "S2-C12", "S3-C09"][i], seed=21 + i)
        att = submit(p, ratio=0.5 + 0.2 * i, seed=i)
        scores.append(att["score"])
    rows = grading.trend(limit=10)
    assert len(rows) >= 3
    assert {"date", "kind", "subject", "score", "accuracy", "passed"} <= set(rows[0])
    assert [r["score"] for r in rows][-3:] == scores, "趋势按时间顺序记录每次得分"


def test_timed_paper_records_the_official_pace_fields(cur, mock_attempt):
    assert mock_attempt["meta"]["duration_minutes"] == 120
    assert mock_attempt["elapsed_minutes"] >= 0
    assert mock_attempt["seconds_per_question"] >= 0
    assert mock_attempt["time_over_limit"] is False


def test_untimed_practice_paper_still_gets_a_pace_reference(cur, submit):
    """练习卷没官方时限，就不许编一个"你配速安全"的结论，只给参照线。

    参照线取官方口径 72 秒/题，不是本卷题量——以前会把"官方卷面 120 分钟 20 题"
    这样的话印上成绩单。
    """
    p = quiz.build_chapter_quiz(cur, "S1-C05", seed=9)
    att = submit(p, ratio=0.6, seed=9, seconds=20 * 90)
    assert "duration_minutes" not in att["meta"]
    assert att["time_source"] == "declared" and att["elapsed_minutes"] == 30.0
    assert att["seconds_per_question"] == 90.0
    assert "time_over_limit" not in att, "没有时限就不许判超不超"
    advice = grading.report_card(att, cur)["time_advice"]
    assert "72" in advice and "本卷没有时限" in advice
    assert "配速安全" not in advice


def test_declared_time_beats_the_wall_clock(cur, submit):
    """出卷后放着不做、三小时后才交卷，墙上时钟不是答题时间。"""
    p = quiz.build_mock(cur, "S1", size=MOCK_SIZE, seed=13)
    p["started_at"] = (datetime.now() - timedelta(hours=5)).strftime("%Y-%m-%d %H:%M:%S")
    att = submit(p, ratio=1.0, seed=4, seconds=100 * 60)
    assert att["time_source"] == "declared" and att["elapsed_minutes"] == 100.0
    assert att["seconds_per_question"] == 300.0
    assert att["time_over_limit"] is False, "自报 100 分钟仍在 120 分钟内"
    assert "慢于安全配速" in grading.report_card(att, cur)["time_advice"]


def test_weak_points_lists_only_the_points_that_lost_points(cur, submit):
    """全对的卷不该有"薄弱考点"：列出来反而把用户支去复习已经会的内容。"""
    att = submit(quiz.build_chapter_quiz(cur, "S1-C05", seed=15), ratio=1.0, seed=6)
    card = grading.report_card(att, cur)
    assert card["weak_points"] == [] and card["wrong_count"] == 0
    assert "全对" in card["next_action"]
    partial = submit(quiz.build_mock(cur, "S1", size=MOCK_SIZE, seed=16), ratio=0.6, seed=6)
    rows = grading.report_card(partial, cur)["weak_points"]
    assert rows and all(r["accuracy"] < 1 for r in rows), "薄弱考点只能是不会的考点"


def test_wall_clock_is_the_fallback_and_zero_time_counts_as_unmeasured(cur, submit):
    att = submit(quiz.build_mock(cur, "S1", size=MOCK_SIZE, seed=14), ratio=1.0, seed=5)
    assert att["time_source"] == "wall_clock"
    assert att["seconds_per_question"] == 0.0
    assert "未记录用时" in grading.report_card(att, cur)["time_advice"]


def test_running_over_the_official_clock_is_called_out(cur, submit):
    p = quiz.build_mock(cur, "S1", size=MOCK_SIZE, seed=7)
    p["started_at"] = (datetime.now() - timedelta(minutes=150)).strftime("%Y-%m-%d %H:%M:%S")
    att = submit(p, ratio=0.8, seed=7)
    assert att["time_over_limit"] is True and att["elapsed_minutes"] > 120
    assert "超时限" in grading.report_card(att, cur)["time_advice"]


def test_slow_but_in_time_still_warns_about_pace(cur, submit):
    p = quiz.build_mock(cur, "S1", size=MOCK_SIZE, seed=8)
    p["started_at"] = (datetime.now() - timedelta(minutes=100)).strftime("%Y-%m-%d %H:%M:%S")
    att = submit(p, ratio=0.8, seed=8)
    assert att["time_over_limit"] is False
    # 20 题做了 100 分钟 = 300 秒/题，安全线是 120 分钟 / 100 题 = 72 秒/题
    assert att["seconds_per_question"] > 72
    assert "慢于安全配速" in grading.report_card(att, cur)["time_advice"]
