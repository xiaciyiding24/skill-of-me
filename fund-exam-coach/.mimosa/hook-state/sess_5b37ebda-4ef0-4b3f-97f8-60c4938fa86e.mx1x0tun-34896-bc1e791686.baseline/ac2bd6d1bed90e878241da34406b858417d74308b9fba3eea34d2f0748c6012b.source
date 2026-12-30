# -*- coding: utf-8 -*-
"""错题闭环与掌握度：间隔阶梯怎么爬、进度怎么算、薄弱点从哪来。

这一块是整个技能包的"学习科学"部分，值得固化下来的是**形状**而不是数字：

1. 间隔阶梯 1/2/4/7/15/30 必须逐级推进，答错就跌回第一级；连对且爬到 30 天才算
   清零（cleared），"停用"（retired）只能由用户自己声明——三者不能混为一谈。
2. 到期队列只认真实作答时间（attempt 的 date），排期不能靠系统时钟作弊。
3. 没做过 ≠ 薄弱：`weak_chapters` 在样本不足时必须闭嘴。
4. 状态要能在 JSON 里来回：`mark_studied` 收到 `datetime.date` 也必须落盘成
   `YYYY-MM-DD`（store.write_json 没有 default=str，日期对象直接进 JSON 会炸）。
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

import pytest

from core import progress as prog
from core import quiz, review, store
from core.review import CLEAR_STREAK, INTERVALS

TODAY = store.today()
DAY0 = date(2026, 3, 1)


# ---------------------------------------------------------------- 造数据的小工具


def item_of(qid="S1-C01-Q001", chapter="S1-C01", qtype="single"):
    return {"question_id": qid, "chapter": chapter, "type": qtype,
            "kp_ids": [f"{chapter}.1.a"], "answered_display": ["C"],
            "correct_answer_display": ["A"]}


def put_entry(qid, *, status="open", due_in=0, wrong_count=1, chapter="S1-C01",
              subject="S1", qtype="single", streak=0, idx=0):
    """直接写错题本，用来精确控制到期日/状态/错次。"""
    book = review.load()
    book["entries"][qid] = {
        "question_id": qid, "subject": subject, "chapter": chapter, "kp_ids": [],
        "type": qtype, "status": status, "wrong_count": wrong_count,
        "correct_streak": streak, "interval_index": idx,
        "first_wrong": (TODAY - timedelta(days=1)).isoformat(),
        "last_wrong": (TODAY - timedelta(days=1)).isoformat(),
        "next_review": (TODAY + timedelta(days=due_in)).isoformat(),
        "attempts": ["A-seed"], "note": ""}
    review.save(book)
    return book["entries"][qid]


def manual_attempt(items, correct_flags, on_day=None):
    """不经组卷、直接构造一份答卷喂给 absorb_attempt。"""
    return {"id": "A-manual", "kind": "chapter", "chapter": "S1-C07",
            "date": (on_day or TODAY).isoformat(),
            "items": [{"question_id": q, "chapter": "S1-C07", "type": "single",
                       "kp_ids": [], "correct": bool(f), "answered_display": ["B"],
                       "correct_answer_display": ["A"]}
                      for q, f in zip(items, correct_flags)]}


def wrong_map(paper):
    """每题挑一个错误选项（不是空答），用来制造真错题。"""
    out = {}
    for q in paper["questions"]:
        km = q["key_map"]
        right = set(paper["answer_key"][q["id"]])
        out[q["id"]] = sorted(d for d, o in km.items() if o not in right)[0]
    return out


def right_map(paper):
    out = {}
    for q in paper["questions"]:
        km = q["key_map"]
        right = set(paper["answer_key"][q["id"]])
        out[q["id"]] = "".join(sorted(d for d, o in km.items() if o in right))
    return out


def handin(paper, answers):
    """开考并按指定的键交卷——走的是 quiz.submit 真实链路（判分+进度+错题本）。"""
    quiz.start(paper)
    return quiz.submit(paper, answers)


# ---------------------------------------------------------------- 间隔阶梯


def test_wrong_answer_enters_the_book_due_tomorrow():
    entry = {}
    it = item_of()
    e = review.record_wrong(entry, {"id": "A1", "items": []}, it, DAY0)
    assert entry[it["question_id"]] is e
    assert e["status"] == "open" and e["wrong_count"] == 1 and e["correct_streak"] == 0
    assert e["interval_index"] == 0
    assert e["next_review"] == (DAY0 + timedelta(days=INTERVALS[0])).isoformat()
    assert e["first_wrong"] == e["last_wrong"] == DAY0.isoformat()
    assert e["attempts"] == ["A1"]
    assert e["subject"] == "S1" and e["chapter"] == "S1-C01"


def test_staircase_walks_the_documented_intervals():
    """阶梯本身是契约：1/2/4/7/15/30，走完 6 级 + 连对 3 次才清零。"""
    assert INTERVALS == (1, 2, 4, 7, 15, 30) and CLEAR_STREAK == 3
    entry, it = {}, item_of()
    e = review.record_wrong(entry, {"id": "A1", "items": []}, it, DAY0)
    day, last, steps = DAY0 + timedelta(days=INTERVALS[0]), None, []
    while e["status"] == "open":
        assert len(steps) <= len(INTERVALS), "阶梯走不完，复习永远清不了零"
        e = review.record_correct(entry, it["question_id"], it, day)
        steps.append((e["interval_index"], e["correct_streak"]))
        assert e["next_review"] == (day + timedelta(days=INTERVALS[e["interval_index"]])).isoformat()
        last, day = day, date.fromisoformat(e["next_review"])
    assert [i for i, _ in steps] == list(range(1, len(INTERVALS)))
    assert e["status"] == "cleared" and e["interval_index"] == len(INTERVALS) - 1
    assert e["correct_streak"] >= CLEAR_STREAK
    assert e["cleared_at"] == last.isoformat(), "清零记在最后一次答对的那天"
    assert e["next_review"] == (last + timedelta(days=INTERVALS[-1])).isoformat()


def test_streak_alone_does_not_clear_a_question():
    """连对够 3 次但间隔还没爬到 30 天，仍然留在复习循环里。"""
    entry, it = {}, item_of()
    e = review.record_wrong(entry, {"id": "A1", "items": []}, it, DAY0)
    day = DAY0 + timedelta(days=1)
    for _ in range(CLEAR_STREAK):
        e = review.record_correct(entry, it["question_id"], it, day)
        day = date.fromisoformat(e["next_review"])
    assert e["correct_streak"] == CLEAR_STREAK and e["status"] == "open"
    assert e["interval_index"] < len(INTERVALS) - 1


def test_relapse_sends_the_question_back_to_day_one():
    entry, it = {}, item_of()
    qid = it["question_id"]
    e = review.record_wrong(entry, {"id": "A1", "items": []}, it, DAY0)
    day = DAY0 + timedelta(days=1)
    for _ in range(4):
        e = review.record_correct(entry, qid, it, day)
        day = date.fromisoformat(e["next_review"])
    assert e["interval_index"] == 4 and e["status"] == "open"
    e = review.record_wrong(entry, {"id": "A2", "items": []}, it, day)
    assert e["interval_index"] == 0 and e["correct_streak"] == 0
    assert e["wrong_count"] == 2 and e["status"] == "open"
    assert e["next_review"] == (day + timedelta(days=INTERVALS[0])).isoformat()
    assert e["attempts"] == ["A1", "A2"]


def test_record_correct_ignores_unknown_and_retired_entries():
    entry, it = {}, item_of()
    assert review.record_correct(entry, "S1-C99-Q999", it, DAY0) is None
    e = review.record_wrong(entry, {"id": "A1", "items": []}, it, DAY0)
    e["status"] = "retired"
    after = review.record_correct(entry, it["question_id"], it, DAY0)
    assert after["status"] == "retired" and after["correct_streak"] == 0
    assert "next_review" in after and after["interval_index"] == 0


def test_same_attempt_never_lands_in_the_log_twice():
    entry, it = {}, item_of()
    att = {"id": "A-dup", "items": []}
    for _ in range(8):
        review.record_wrong(entry, att, it, DAY0)
    assert entry[it["question_id"]]["attempts"] == ["A-dup"]


# ---------------------------------------------------------------- 到期队列


def test_due_review_only_returns_whats_overdue_or_due():
    put_entry("Q-due-today", due_in=0)
    put_entry("Q-due-tomorrow", due_in=1)
    put_entry("Q-overdue", due_in=-3)
    rows = review.due_review(limit=50)
    assert [r["question_id"] for r in rows] == ["Q-overdue", "Q-due-today"]
    assert rows[0]["overdue_days"] == 3 and rows[1]["overdue_days"] == 0
    assert all(r["priority"] >= r["wrong_count"] * 2 for r in rows)
    assert [r["priority"] for r in rows] == sorted((r["priority"] for r in rows), reverse=True)
    assert rows[0]["priority"] > rows[1]["priority"], "逾期又错得多的排前面"


def test_due_review_honours_limit_status_and_subject():
    for i in range(5):
        put_entry(f"Q-s1-{i}", due_in=-1, subject="S1")
    put_entry("Q-s2", due_in=-1, subject="S2")
    put_entry("Q-cleared", due_in=-1, status="cleared")
    put_entry("Q-retired", due_in=-1, status="retired")
    assert len(review.due_review(limit=3)) == 3
    assert {r["subject"] for r in review.due_review(limit=50, subjects=["S2"])} == {"S2"}
    ids = [r["question_id"] for r in review.due_review(limit=50)]
    assert "Q-retired" not in ids and "Q-cleared" not in ids
    assert "Q-cleared" in [r["question_id"] for r in
                           review.due_review(limit=50, include_cleared=True)]
    # 到期日由调用方指定：对象和字符串两种写法等价，未来的队列只会更长不会更短
    assert review.due_review(on_date=TODAY - timedelta(days=2), limit=50) == []
    by_day = (TODAY + timedelta(days=1)).isoformat()
    assert len(review.due_review(on_date=by_day, limit=50)) == \
        len(review.due_review(on_date=TODAY + timedelta(days=1), limit=50)) == 6


def test_upcoming_previews_the_load_and_folds_overdue_into_one_bucket():
    put_entry("Q-overdue-a", due_in=-2)
    put_entry("Q-today", due_in=0)
    put_entry("Q-in-3", due_in=3)
    put_entry("Q-in-20", due_in=20)
    put_entry("Q-cleared", due_in=1, status="cleared")
    buckets = dict(review.upcoming(days=14))
    assert buckets == {"已逾期": 1, TODAY.isoformat(): 1,
                       (TODAY + timedelta(days=3)).isoformat(): 1}
    dated = [k for k in buckets if k != "已逾期"]
    assert dated == sorted(dated)
    assert dict(review.upcoming(days=14, subjects=["S2"])) == {}


def test_absorb_attempt_schedules_off_the_attempt_date_not_the_clock():
    back = TODAY - timedelta(days=10)
    review.absorb_attempt(manual_attempt(["S1-C07-Q001"], [False], on_day=back))
    e = review.load()["entries"]["S1-C07-Q001"]
    assert e["first_wrong"] == back.isoformat()
    assert e["next_review"] == (back + timedelta(days=1)).isoformat()
    rows = review.due_review(limit=50)
    assert [r["question_id"] for r in rows] == ["S1-C07-Q001"]
    assert rows[0]["overdue_days"] == 9


# ---------------------------------------------------------------- 组卷加权


def test_error_weights_only_touch_questions_that_are_in_the_book(cur):
    qs = cur.questions_of(chapter="S1-C01")
    due, cleared, clean = qs[0].id, qs[1].id, qs[2].id
    put_entry(due, wrong_count=2, due_in=0, status="open")
    put_entry(cleared, wrong_count=1, due_in=5, status="cleared")
    w = review.error_weights(qs)
    assert set(w) <= {q.id for q in qs}
    assert w[due] == round((1 + 1.5 * 2) * 1.5, 3), "错题 > 即将到期 > 普通题"
    assert cleared not in w, "cleared 的定义是本轮不再考，继续加权等于把练习时间花在过关题上"
    assert clean not in w
    assert all(v > 1.0 for v in w.values())
    assert review.error_weights([due]) == {due: w[due]}, "也接受纯题号列表"
    assert review.error_weights([]) == {}


def test_error_weights_survive_an_empty_book(cur):
    assert review.error_weights(cur.questions_of(subject="S2")) == {}


# ---------------------------------------------------------------- 错题本账目


def test_summary_counts_are_internally_consistent(cur):
    put_entry("Q-a", status="open", due_in=0, wrong_count=3, chapter="S1-C01")
    put_entry("Q-b", status="open", due_in=2, wrong_count=1, chapter="S1-C02", qtype="calc")
    put_entry("Q-c", status="cleared", due_in=7, chapter="S1-C01", qtype="case")
    put_entry("Q-d", status="retired", due_in=-1, chapter="S2-C05", subject="S2")
    s = review.summary()
    assert {"total", "open", "cleared", "retired", "due_today",
            "repeat_offenders", "by_chapter", "by_type"} <= set(s)
    assert s["total"] == 4 and s["open"] + s["cleared"] + s["retired"] == s["total"]
    assert s["open"] == 2 and s["cleared"] == 1 and s["retired"] == 1
    assert s["due_today"] == 1, "只有到期且未清零的才算今日任务"
    assert s["repeat_offenders"] == 1, "错 3 次以上才算惯性错题"
    assert sum(s["by_type"].values()) == s["total"]
    assert sum(s["by_chapter"].values()) <= s["total"]
    assert s["by_chapter"]["S1-C01"] == 2
    s2 = review.summary(["S2"])
    assert s2["total"] == 1 and s2["retired"] == 1 and s2["due_today"] == 0


def test_all_entries_puts_repeat_offenders_first(cur):
    put_entry("Q-1", wrong_count=1, chapter="S1-C01")
    put_entry("Q-2", wrong_count=4, chapter="S1-C02")
    put_entry("Q-3", wrong_count=2, chapter="S1-C03", status="cleared")
    rows = review.all_entries()
    assert [r["wrong_count"] for r in rows] == [4, 2, 1]
    assert [r["question_id"] for r in review.all_entries(status="open")] == ["Q-2", "Q-1"]
    assert len(review.all_entries(limit=2)) == 2
    assert review.all_entries(status="retired") == []


def test_annotate_records_the_reason_and_can_retire_or_reopen(cur):
    qid = cur.questions_of(chapter="S1-C02")[0].id
    put_entry(qid, due_in=5, streak=2)
    r = review.annotate(qid, note="把'应当'记成'必须'")
    assert r["ok"] and r["entry"]["note"] == "把'应当'记成'必须'"
    assert review.load()["entries"][qid]["note"] == "把'应当'记成'必须'"

    assert review.annotate(qid, status="done")["ok"] is False
    assert review.annotate("S1-C99-Q999", note="x")["ok"] is False

    assert review.annotate(qid, status="retired")["entry"]["status"] == "retired"
    assert review.due_review(limit=100) == []
    assert review.summary()["retired"] == 1

    back = review.annotate(qid, status="open")["entry"]
    assert back["next_review"] == TODAY.isoformat() and back["correct_streak"] == 0
    assert len(review.due_review(limit=100)) == 1


# ---------------------------------------------------------------- 错题重练卷


def test_error_retest_refuses_when_the_book_is_empty(cur):
    with pytest.raises(quiz.QuizError) as ei:
        review.build_error_retest(cur, limit=5)
    assert "没有可重练的题" in str(ei.value)


def test_error_retest_prefers_todays_due_queue(cur):
    a = cur.questions_of(chapter="S1-C03")[0].id
    b = cur.questions_of(chapter="S1-C03")[1].id
    put_entry(a, due_in=0, subject="S1", chapter="S1-C03")
    put_entry(b, due_in=1, subject="S1", chapter="S1-C03")
    paper = review.build_error_retest(cur, limit=10)
    assert paper["kind"] == "error" and paper["size"] == 1
    assert paper["questions"][0]["id"] == a
    assert "今日到期 1 题" in paper["meta"]["note"]
    # 换个"今天"就能拿到明天的队列
    later = review.build_error_retest(cur, limit=10, on_date=TODAY + timedelta(days=1))
    assert {q["id"] for q in later["questions"]} == {a, b}
    assert "今日到期 2 题" in later["meta"]["note"]


def test_error_retest_practices_early_instead_of_erroring(cur):
    """上一天刚练完、今天没有到期项：照抽不误，但要说清是提前练。"""
    a = cur.questions_of(chapter="S1-C04")[0].id
    b = cur.questions_of(chapter="S1-C04")[1].id
    put_entry(a, due_in=4, chapter="S1-C04", subject="S1")
    put_entry(b, due_in=2, chapter="S1-C04", subject="S1")
    paper = review.build_error_retest(cur, limit=10)
    assert "提前抽取" in paper["meta"]["note"]
    assert (TODAY + timedelta(days=2)).isoformat() in paper["meta"]["note"]
    assert {q["id"] for q in paper["questions"]} == {a, b}
    assert paper["meta"]["note"].startswith("错题重练 2 题")


def test_error_retest_drops_questions_that_left_the_bank(cur):
    put_entry("S1-C99-Q999", due_in=0)
    with pytest.raises(quiz.QuizError):
        review.build_error_retest(cur, limit=5)
    keep = cur.questions_of(chapter="S1-C05")[0].id
    put_entry(keep, due_in=0, chapter="S1-C05", subject="S1")
    paper = review.build_error_retest(cur, limit=5)
    assert [q["id"] for q in paper["questions"]] == [keep]


def test_error_retest_can_include_cleared_questions(cur):
    qid = cur.questions_of(chapter="S1-C06")[0].id
    put_entry(qid, due_in=0, status="cleared")
    with pytest.raises(quiz.QuizError):
        review.build_error_retest(cur, limit=5)
    paper = review.build_error_retest(cur, limit=5, include_cleared=True)
    assert [q["id"] for q in paper["questions"]] == [qid]


def test_full_loop_from_wrong_answer_to_cleared(cur, monkeypatch):
    """答错入本 → 到期那天再练对 → 间隔一级级推到 30 天 → 连对 3 次清零。

    时钟按到期日走：这是复习闭环的真实形态。未到期就练对不推进阶梯，
    由 test_practising_before_the_due_date_does_not_climb_the_ladder 单独钉住。
    """
    q = cur.questions_of(chapter="S1-C08")[0]
    clock = {"day": TODAY}
    monkeypatch.setattr(store, "today", lambda: clock["day"])
    p = quiz.build_from_ids(cur, [q.id], kind="error")
    handin(p, wrong_map(p))
    e = review.load()["entries"][q.id]
    assert e["status"] == "open" and e["interval_index"] == 0
    assert e["next_review"] == (TODAY + timedelta(days=1)).isoformat()
    assert review.due_review(limit=50) == [], "刚入本题今天就该放过"

    for step in range(1, len(INTERVALS)):
        clock["day"] = date.fromisoformat(review.load()["entries"][q.id]["next_review"])
        drill = quiz.build_from_ids(cur, [q.id], kind="error")
        handin(drill, right_map(drill))
        e = review.load()["entries"][q.id]
        assert e["interval_index"] == step and e["correct_streak"] == step
        assert e["next_review"] == (clock["day"] + timedelta(days=INTERVALS[step])).isoformat()
        assert e["status"] == ("cleared" if step == len(INTERVALS) - 1 else "open")
    assert e.get("early_hits", 0) == 0, "全程都在到期日练习，不该有提前练习计数"
    s = review.summary()
    assert s["cleared"] == 1 and s["open"] == 0 and s["due_today"] == 0


def test_practising_before_the_due_date_does_not_climb_the_ladder(cur, monkeypatch):
    """铁律 6 的守门用例：没到期就练对，不能把 1/2/4/7/15/30 一天走完。

    章末测/混合测会加权抽到未清零的错题，重练卷也会"提前抽"，所以这条路
    天天都能走到。若提前做对也算数，刷几张卷子就能让错题显示"已掌握"。
    """
    q = cur.questions_of(chapter="S1-C08")[1]
    clock = {"day": TODAY}
    monkeypatch.setattr(store, "today", lambda: clock["day"])
    p = quiz.build_from_ids(cur, [q.id], kind="error")
    handin(p, wrong_map(p))
    before = review.load()["entries"][q.id]
    assert before["interval_index"] == 0 and before["correct_streak"] == 0
    assert before["next_review"] == (TODAY + timedelta(days=INTERVALS[0])).isoformat()

    for _ in range(len(INTERVALS) + CLEAR_STREAK):      # 同一天反复练对
        drill = quiz.build_from_ids(cur, [q.id], kind="error")
        handin(drill, right_map(drill))
    e = review.load()["entries"][q.id]
    assert e["status"] == "open", "提前练习把错题刷成已掌握了"
    assert e["interval_index"] == 0 and e["correct_streak"] == 0
    assert e["next_review"] == before["next_review"], "到期日被提前练习推后了"
    assert e["early_hits"] == len(INTERVALS) + CLEAR_STREAK

    clock["day"] = date.fromisoformat(e["next_review"])  # 到期那天再练，才算数
    drill = quiz.build_from_ids(cur, [q.id], kind="error")
    handin(drill, right_map(drill))
    e = review.load()["entries"][q.id]
    assert e["interval_index"] == 1 and e["correct_streak"] == 1


def test_cleared_and_retired_questions_leave_the_weighting_pool(cur):
    """已掌握/已停用的题回到普通权重：本轮不再考，别抢练习时间。"""
    qs = cur.questions_of(chapter="S1-C01")
    open_id, cleared_id, retired_id = qs[0].id, qs[1].id, qs[2].id
    put_entry(open_id, wrong_count=2, due_in=0, status="open")
    put_entry(cleared_id, wrong_count=4, due_in=-3, status="cleared")
    put_entry(retired_id, wrong_count=4, due_in=-3, status="retired")
    w = review.error_weights(qs)
    assert open_id in w and w[open_id] > 1
    assert cleared_id not in w and retired_id not in w


def test_absorb_attempt_only_counts_questions_it_actually_moved(cur):
    qids = [q.id for q in cur.questions_of(chapter="S1-C07")[:4]]
    att = manual_attempt(qids, [False, True, False, True])
    res = review.absorb_attempt(att)
    assert res["touched"] == 2, "本卷答对但不在错题本里的题不该被记成'动过'"
    assert res["open"] == 2 == review.summary()["open"]
    assert review.summary()["total"] == 2


def test_resubmitting_the_same_attempt_does_not_inflate_the_wrong_count(cur):
    """同一张卷重复入账不重复计错：wrong_count 是惯性错题数的唯一依据。"""
    p = quiz.build_from_ids(cur, [q.id for q in cur.questions_of(chapter="S1-C01")[:3]],
                            kind="error")
    quiz.start(p)
    answers = wrong_map(p)
    att = quiz.submit(p, answers)
    quiz.submit(p, answers)
    quiz.submit(p, answers)
    entries = review.load()["entries"]
    assert [e["attempts"].count(att["id"]) for e in entries.values()] == [1, 1, 1]
    assert [e["wrong_count"] for e in entries.values()] == [1, 1, 1]


def test_retired_question_stays_retired_when_it_is_answered_again(cur):
    """停用是用户声明"这题不考了"，一次作答不能把它悄悄改回复习循环。

    章末测按错题加权抽题，停用中的题仍可能出现在卷子上，所以这里只记账
    （retired_relapse + 错次），状态与到期日一律不动。
    """
    qid = "Q-retire-me"
    put_entry(qid, status="retired", due_in=-1, wrong_count=1)
    book = review.load()
    e = review.record_wrong(book["entries"], {"id": "A-r"},
                            item_of(qid=qid, chapter="S1-C01"), TODAY)
    assert e["status"] == "retired"
    assert e["wrong_count"] == 2 and e["retired_relapse"] == 1
    assert e["next_review"] == (TODAY - timedelta(days=1)).isoformat()
    assert e["interval_index"] == 0 and e["correct_streak"] == 0
    review.save(book)
    assert review.annotate(qid, note="又错一次")["entry"]["status"] == "retired"
    assert review.due_review(limit=50) == [], "停用的题不进到期队列"


# ---------------------------------------------------------------- 进度与掌握度


def test_mark_studied_survives_a_json_round_trip_when_given_a_date_object(cur):
    """core 里最容易踩的一脚：把 date 直接塞进 json.dump 会 TypeError。"""
    kps = [k.uid for k in cur.chapters["S1-C05"].knowledge_points[:3]]
    day = TODAY - timedelta(days=1)
    entry = prog.mark_studied("S1-C05", kp_ids=kps, on_date=day)
    assert entry["studied_dates"] == [day.isoformat()]
    assert entry["last_studied"] == day.isoformat()
    raw = json.loads(store.state_path("progress.json").read_text(encoding="utf-8"))
    assert raw["chapters"]["S1-C05"]["studied_dates"] == [day.isoformat()]
    assert raw["kps"][kps[0]]["studied"] == 1
    prog.mark_studied("S1-C05", on_date=day)
    assert prog.load()["chapters"]["S1-C05"]["studied_dates"] == [day.isoformat()]


def test_mark_studied_accepts_the_shapes_a_human_types(cur):
    for value, want in [("2026-11-08", date(2026, 11, 8)),
                        ("2026年11月8日", date(2026, 11, 8)),
                        (datetime(2026, 11, 8, 9, 30), date(2026, 11, 8)),
                        (date(2026, 11, 8), date(2026, 11, 8))]:
        entry = prog.mark_studied("S2-C03", on_date=value)
        assert store.parse_date(entry["last_studied"]) == want, value
    # 同一天的同一种写法重复登记，不叠第二笔
    again = prog.mark_studied("S2-C03", on_date=date(2026, 11, 8))
    assert again["studied_dates"].count("2026-11-08") == 1
    assert all(store.parse_date(d) == date(2026, 11, 8) for d in again["studied_dates"])


def test_chapter_state_advances_with_the_work(cur, submit):
    assert prog.load()["chapters"] == {}
    assert prog.mark_studied("S1-C05")["status"] == "studied"
    att = submit(quiz.build_chapter_quiz(cur, "S1-C05", size=10, seed=4), ratio=1.0, seed=4)
    assert att["accuracy"] >= prog.CHAPTER_MASTER_THRESHOLD
    e = prog.load()["chapters"]["S1-C05"]
    assert e["status"] == "mastered" and e["last_quiz"] == att["date"]
    assert e["quiz_scores"][-1]["attempt_id"] == att["id"]
    assert e["quiz_scores"][-1]["score"] == att["score"] == 100.0
    assert e["quiz_scores"][-1]["total"] == att["total"] == 10


def test_a_bad_quiz_leaves_the_chapter_at_quizzed(cur, submit):
    prog.mark_studied("S1-C05")
    att = submit(quiz.build_chapter_quiz(cur, "S1-C05", size=10, seed=6), ratio=0.3, seed=6)
    assert att["accuracy"] < prog.CHAPTER_MASTER_THRESHOLD
    e = prog.load()["chapters"]["S1-C05"]
    assert e["status"] == "quizzed" and e["last_quiz"] == att["date"]
    assert len(e["quiz_scores"]) == 1


def test_a_quiz_on_an_unread_chapter_does_not_claim_mastery(cur, submit):
    att = submit(quiz.build_chapter_quiz(cur, "S2-C10", size=10, seed=2), ratio=1.0, seed=2)
    e = prog.load()["chapters"]["S2-C10"]
    assert att["accuracy"] == 1.0
    assert e["status"] not in ("mastered",), "没学过就直接满分，不该跳到掌握"


def test_kp_mastery_only_counts_real_answers(cur):
    q = cur.questions_of(chapter="S1-C06")[0]
    kp = q.kp_uids[0]
    assert prog.kp_mastery(prog.load(), kp) == 0.0, "没碰过的考点不叫掌握"
    prog.mark_studied(q.chapter, kp_ids=[kp])
    assert prog.kp_mastery(prog.load(), kp) == 1.0, "读过题但一次没答：按已学给满分掌握"
    first = quiz.build_from_ids(cur, [q.id], kind="error")
    handin(first, wrong_map(first))
    assert prog.kp_mastery(prog.load(), kp) == 0.0
    second = quiz.build_from_ids(cur, [q.id], kind="error")
    handin(second, right_map(second))
    assert prog.kp_mastery(prog.load(), kp) == 0.5, "一错一对"


@pytest.mark.parametrize("dim", ["chapter", "type", "subject", "kp"])
def test_accuracy_by_yields_valid_sorted_rows_for_every_dimension(cur, submit, dim):
    seen_total = 0
    for cid in ("S1-C05", "S2-C12", "S3-C09"):
        att = submit(quiz.build_chapter_quiz(cur, cid, size=8, seed=3), ratio=0.5, seed=3)
        seen_total += len(att["items"])
    rows = prog.accuracy_by(cur, prog.load(), dim)
    assert rows, f"{dim} 维拆不出分组"
    for r in rows:
        assert {"key", "title", "seen", "correct", "wrong", "accuracy"} <= set(r)
        assert r["seen"] == r["correct"] + r["wrong"] and r["seen"] > 0
        assert 0 <= r["accuracy"] <= 1
        assert r["accuracy"] == round(r["correct"] / r["seen"], 4)
    assert [(r["accuracy"], -r["seen"]) for r in rows] == \
        sorted((r["accuracy"], -r["seen"]) for r in rows), "薄弱在前、样本多的更靠前"
    if dim in ("chapter", "type", "subject"):
        assert sum(r["seen"] for r in rows) == seen_total, "每题在每个维度只落一个桶"
    else:
        assert sum(r["seen"] for r in rows) >= seen_total, "一题挂多个考点时会重复计数"


def test_accuracy_by_rejects_an_unknown_dimension(cur, submit):
    submit(quiz.build_chapter_quiz(cur, "S1-C05", size=5, seed=1), ratio=0.5, seed=1)
    with pytest.raises(KeyError):
        prog.accuracy_by(cur, prog.load(), "zodiac")


def test_weak_chapters_stays_quiet_without_enough_evidence(cur):
    assert prog.weak_chapters(cur, ["S1"]) == [], "没做过就不许评薄弱"
    thin = quiz.build_chapter_quiz(cur, "S1-C08", size=2, seed=1)
    handin(thin, wrong_map(thin))
    assert prog.weak_chapters(cur, ["S1"]) == [], "只有 2 题样本，全错也不算薄弱章节"
    for cid in ("S1-C05", "S1-C06"):
        p = quiz.build_chapter_quiz(cur, cid, size=10, seed=2)
        handin(p, wrong_map(p))
    rows = prog.weak_chapters(cur, ["S1"])
    assert len(rows) == 2 and all(r["seen"] >= 3 for r in rows)
    assert [r["accuracy"] for r in rows] == sorted(r["accuracy"] for r in rows)
    assert rows[0]["accuracy"] == 0.0
    assert len(prog.weak_chapters(cur, ["S1"], limit=1)) == 1
    assert prog.weak_chapters(cur, ["S3"]) == []
    assert prog.weak_chapters(cur, ["S1"], min_seen=1000) == []


def test_unstudied_chapters_and_coverage_move_together(cur):
    total = len(cur.chapters_of(["S1"]))
    assert len(prog.unstudied_chapters(cur, ["S1"])) == total
    prog.mark_studied("S1-C01")
    assert len(prog.unstudied_chapters(cur, ["S1"])) == total - 1
    assert len(prog.unstudied_chapters(cur)) == len(cur.chapters) - 1
    cov = prog.coverage(cur, ["S1"])
    assert cov["chapters_total"] == total and cov["chapters_studied"] == 1
    assert 0 < cov["chapter_completion"] <= 1
    assert cov["kp_total"] == sum(c.kp_count for c in cur.chapters_of(["S1"]))
    assert cov["chapters_tested"] == 0
    assert len(prog.unstudied_chapters(cur, ["S1", "S2"])) == \
        len(cur.chapters_of(["S1", "S2"])) - 1
    assert prog.unstudied_chapters(cur, ["S2"]) == cur.chapters_of(["S2"])


def test_coverage_bounds_and_consumption_are_self_consistent(cur, submit):
    p = quiz.build_chapter_quiz(cur, "S1-C05", size=8, seed=2)
    prog.mark_studied("S1-C05", kp_ids=[k.uid for k in cur.chapters["S1-C05"].knowledge_points[:2]])
    att = submit(p, ratio=0.5, seed=2)
    cov = prog.coverage(cur, ["S1"])
    assert cov["kp_touched"] >= 2 and cov["kp_touched"] <= cov["kp_total"]
    assert cov["chapters_tested"] == 1 and cov["chapters_studied"] == 1
    assert cov["questions_attempted"] == len({i["question_id"] for i in att["items"]})
    assert cov["questions_attempted"] <= cov["questions_total"]
    assert 0 < cov["question_consumption"] <= 1
    assert cov["question_consumption"] == round(
        cov["questions_attempted"] / cov["questions_total"], 4)
    clean = prog.coverage(cur, ["S3"])
    assert clean["chapters_studied"] == 0 and clean["kp_touched"] == 0
    assert clean["chapter_completion"] == 0.0


def test_coverage_question_consumption_is_scoped_to_the_subjects(cur, submit):
    att = submit(quiz.build_chapter_quiz(cur, "S2-C12", seed=3), ratio=1.0, seed=3)
    assert att["chapter"] == "S2-C12"
    cov = prog.coverage(cur, ["S3"])
    assert cov["questions_attempted"] == 0 and cov["question_consumption"] == 0.0


def test_attempts_are_filtered_and_keep_the_real_submission_order(cur, submit):
    assert prog.attempts() == []
    ids = []
    for cid in ("S1-C05", "S2-C12"):
        ids.append(submit(quiz.build_chapter_quiz(cur, cid, size=5, seed=6),
                          ratio=0.6, seed=6)["id"])
    mock = submit(quiz.build_mock(cur, "S2", size=8, seed=6), ratio=0.6, seed=6)
    ids.append(mock["id"])
    assert [a["id"] for a in prog.attempts()] == ids, "时间线按交卷先后，不是按文件名随机后缀"
    assert [a["id"] for a in prog.attempts(kind="mock")] == [mock["id"]]
    assert [a["id"] for a in prog.attempts(subject="S1")] == [ids[0]]
    assert [a["id"] for a in prog.attempts(subject="S2", kind="chapter")] == [ids[1]]
    assert [a["id"] for a in prog.attempts(subject="S2")] == [ids[1], mock["id"]]
    assert prog.attempts(subject="S3") == []
