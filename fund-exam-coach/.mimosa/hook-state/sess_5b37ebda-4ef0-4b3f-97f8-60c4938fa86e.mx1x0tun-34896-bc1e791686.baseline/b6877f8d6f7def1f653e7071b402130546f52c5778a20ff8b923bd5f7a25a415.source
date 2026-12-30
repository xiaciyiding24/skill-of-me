# -*- coding: utf-8 -*-
"""组卷与交卷：卷面不含答案、选项乱序可反查、模考只用官方题型、题量不足如实缩卷。

两条最容易出事的地方：
1. 卷面（questions）与答案键（answer_key）必须在数据结构上就分开，任何渲染/
   序列化路径都拿不到答案——否则"出题即泄答案"。
2. 选项是乱序呈现的，作答记录靠 key_map（显示键→原始键）反查。这一步搞反，
   整张卷的分数都是错的，错题本也会被带偏。
"""
from __future__ import annotations

import json

import pytest

from core import model, quiz


def paper_builders():
    """(标签, 构造函数)：四种组卷入口都要过同一套卷面契约。"""
    return {
        "chapter": lambda cur: quiz.build_chapter_quiz(cur, "S2-C12", seed=2026),
        "mixed": lambda cur: quiz.build_mixed_quiz(cur, subjects=["S2"], size=12, seed=3),
        "special": lambda cur: quiz.build_special(cur, "calc", subjects=["S2"], size=10, seed=4),
        "mock": lambda cur: quiz.build_mock(cur, "S1", size=20, seed=5),
    }


@pytest.fixture(params=sorted(paper_builders()))
def paper(request, cur):
    return paper_builders()[request.param](cur)


# ---------------------------------------------------------------- 卷面契约


def test_questions_never_carry_answer_or_analysis(paper, cur):
    keys = {"id", "type", "type_label", "stem", "options", "key_map", "chapter",
            "kp_ids", "difficulty", "multi_select", "confidence", "material", "hint"}
    for q in paper["questions"]:
        assert set(q) <= keys, f"{q['id']} 出现未登记字段 {set(q) - keys}"
        for forbidden in ("answer", "analysis", "answer_key", "correct"):
            assert not any(k == forbidden or k.startswith(forbidden + "_")
                           for k in q), (q["id"], list(q))
        src = cur.questions[q["id"]]
        surface = q["stem"] + q.get("material", "") + "".join(q["options"].values()) \
            + q["type_label"] + "".join(q["key_map"].values())
        assert src.analysis not in surface, f"{q['id']} 的解析被写进了卷面"
    body = json.dumps(quiz.view(paper), ensure_ascii=False)
    assert '"analysis"' not in body and '"answer_key"' not in body and '"answer"' not in body


def test_answer_key_covers_the_paper_exactly_once(paper, cur):
    assert set(paper["answer_key"]) == {q["id"] for q in paper["questions"]}
    assert paper["size"] == len(paper["questions"]) == len(paper["answer_key"])
    for qid, ans in paper["answer_key"].items():
        assert set(ans) <= set(cur.questions[qid].options)
    assert paper["status"] == "open" and paper["items"] == []


def test_size_matches_questions_and_stays_in_band(cur):
    for cid in ("S1-C05", "S2-C12", "S3-C09", "S3-C08"):
        p = quiz.build_chapter_quiz(cur, cid, seed=7)
        assert p["size"] == len(p["questions"])
        assert p["size"] <= len(cur.questions_of(chapter=cid))
        assert p["size"] <= 20
        assert len({q["id"] for q in p["questions"]}) == p["size"], "同一张卷不许出现重复题号"
        assert bool(p["meta"]["reached_bank_cap"]) == (p["size"] == p["meta"]["pool_size"])


def test_view_strips_answer_key_and_key_map(paper):
    v = quiz.view(paper)
    body = json.dumps(v, ensure_ascii=False)
    assert "answer_key" not in body and '"key_map"' not in body
    assert [q["id"] for q in v["questions"]] == [q["id"] for q in paper["questions"]]
    allowed = set(paper["questions"][0]) | {"material", "hint"}
    for q in v["questions"]:
        assert "key_map" not in q
        assert set(q) <= allowed - {"key_map"}
    assert v["size"] == paper["size"]
    assert paper["answer_key"] and all("key_map" in q for q in paper["questions"])


def test_key_map_round_trips_to_original_option(paper, cur):
    for q in paper["questions"]:
        km = q["key_map"]
        assert sorted(km) == sorted(q["options"]), q["id"]
        assert sorted(km.values()) == sorted(cur.questions[q["id"]].options), q["id"]
        for display, original in km.items():
            assert q["options"][display] == cur.questions[q["id"]].options[original]
        for correct in paper["answer_key"][q["id"]]:
            shown = [d for d, o in km.items() if o == correct]
            assert len(shown) == 1, f"{q['id']} 正确答案 {correct} 反查不到唯一显示键"
            assert km[shown[0]] == correct


def test_options_are_actually_shuffled_on_paper(cur):
    p = quiz.build_mixed_quiz(cur, subjects=["S2"], size=20, seed=13)
    moved = [q for q in p["questions"] if q["type"] != "judge"
             and q["key_map"] != {k: k for k in q["key_map"]}]
    assert len(moved) >= 5, "同一种题永远答案在同一个位置，考生背的是位置不是知识"


def test_judge_options_keep_stable_a_b_order(cur):
    p = quiz.build_special(cur, "judge", subjects=["S2"], size=6, seed=2)
    for q in p["questions"]:
        assert sorted(q["options"]) == ["A", "B"] and sorted(q["key_map"]) == ["A", "B"]
        assert q["key_map"] == {"A": "A", "B": "B"}, "判断题只有对/错两项，不该被打乱"
        assert q["multi_select"] is False


def test_case_and_multiple_papers_carry_their_extras(cur):
    p = quiz.build_special(cur, "case", subjects=["S2"], size=4, seed=8)
    assert all(q["material"] for q in p["questions"])
    m = quiz.build_special(cur, "multiple", subjects=["S2"], size=4, seed=8)
    for q in m["questions"]:
        assert q["multi_select"] is True and q.get("hint")
        assert len(m["answer_key"][q["id"]]) >= 2


def test_confidence_is_carried_per_question(paper, cur):
    assert set(paper["confidence_by_question"]) == set(paper["answer_key"])
    assert all(c in model.CONFIDENCE_LEVELS for c in paper["confidence_by_question"].values())
    assert all(q["confidence"] == paper["confidence_by_question"][q["id"]]
               for q in paper["questions"])


def test_same_seed_gives_the_same_paper(cur):
    a = quiz.build_chapter_quiz(cur, "S2-C12", seed=99)
    b = quiz.build_chapter_quiz(cur, "S2-C12", seed=99)
    assert [q["id"] for q in a["questions"]] == [q["id"] for q in b["questions"]]
    assert [q["key_map"] for q in a["questions"]] == [q["key_map"] for q in b["questions"]]
    c = quiz.build_chapter_quiz(cur, "S2-C12", seed=100)
    assert {q["id"] for q in a["questions"]} != {q["id"] for q in c["questions"]}


# ---------------------------------------------------------------- 模考口径


def test_mock_paper_uses_only_official_types(cur):
    p = quiz.build_mock(cur, "S1", size=30, seed=1)
    for q in p["questions"]:
        src = cur.questions[q["id"]]
        assert src.official_type, f"模考混入非官方题型 {q['id']}（{src.type}）"
        assert q["type"] in model.OFFICIAL_TYPES
    assert not [q for q in p["questions"] if q["type"] in model.TRAINING_TYPES]


def test_mock_paper_rejects_training_types(cur):
    """_finalize 的守门：多选/判断题混进模考必须抛 QuizError，而不是静默出卷。"""
    training = [q.id for q in cur.questions_of(subject="S2", qtype="multiple")][:2]
    training += [q.id for q in cur.questions_of(subject="S2", qtype="judge")][:1]
    assert training, "题库里应当有自测题型，否则这条守门无从验证"
    assert all(not cur.questions[i].official_type for i in training)
    with pytest.raises(quiz.QuizError) as exc:
        quiz.build_from_ids(cur, training, kind="mock")
    assert "非官方题型" in str(exc.value)
    single = [q.id for q in cur.questions_of(subject="S1", qtype="single")[:10]]
    ok = quiz.build_from_ids(cur, single, kind="mock")
    assert ok["kind"] == "mock" and ok["size"] == len(single)


def test_full_mock_matches_official_paper_facts(cur):
    p = quiz.build_mock(cur, "S1", seed=11)
    m = p["meta"]
    cfg = cur.paper_config("S1")
    assert m["actual_questions"] == p["size"] == cfg["total_questions"] == 100
    assert m["short_by"] == 0
    assert m["duration_minutes"] == cfg["duration_minutes"] == 120
    assert m["pass_score"] == cfg["pass_score"] == 60
    assert len({q["id"] for q in p["questions"]}) == 100
    assert set(m["chapters_covered"]) == {c.id for c in cur.subject_chapters("S1")}
    assert m["chapters_without_bank"] == []
    order = {"single": 0, "calc": 1, "multiple": 2, "judge": 3, "case": 4}
    seq = [q["type"] for q in p["questions"]]
    assert seq == sorted(seq, key=order.get), "模考按官方题型顺序排列，单选在前"


def test_thin_bank_is_reported_not_padded(cur):
    """凑不满官方题量时只许如实缩卷：不许重复注水，short_by 要说清缺多少。"""
    p = quiz.build_mock(cur, "S2", chapters=["S2-C01"], size=60, seed=3)
    m = p["meta"]
    available = len(cur.questions_of(chapter="S2-C01", official_only=True))
    assert p["size"] == m["actual_questions"] == min(60, available) == available
    assert m["short_by"] == m["official_questions"] - p["size"] > 0
    assert len({q["id"] for q in p["questions"]}) == p["size"], "缩卷不许出现重复题"
    assert "缩卷" in m["note"]
    assert m["chapters_without_bank"] == []


def test_mock_of_unknown_subject_or_empty_bank_raises(cur):
    with pytest.raises(quiz.QuizError):
        quiz.build_mock(cur, "S9", seed=1)


# ---------------------------------------------------------------- build_from_ids


def test_build_from_ids_preserves_given_order(cur):
    ids = [q.id for q in cur.questions_of(subject="S3")[:6]]
    shuffled = [ids[i] for i in (3, 0, 5, 1, 4, 2)]
    p = quiz.build_from_ids(cur, shuffled, kind="error")
    assert [q["id"] for q in p["questions"]] == shuffled
    assert p["subject"] == "S3" and p["meta"]["subjects"] == ["S3"]
    assert p["answer_key"].keys() <= set(shuffled)


def test_build_from_ids_reports_missing_ids_without_losing_the_rest(cur):
    good = [q.id for q in cur.questions_of(subject="S1")[:3]]
    p = quiz.build_from_ids(cur, good + ["S1-C99-Q999"], kind="error")
    assert [q["id"] for q in p["questions"]] == good
    assert p["meta"]["missing_ids"] == ["S1-C99-Q999"]
    with pytest.raises(quiz.QuizError):
        quiz.build_from_ids(cur, ["NOPE-Q001"], kind="error")


def test_build_from_ids_across_subjects_leaves_subject_blank(cur):
    ids = [cur.questions_of(subject="S1")[0].id, cur.questions_of(subject="S2")[0].id]
    p = quiz.build_from_ids(cur, ids, kind="error")
    assert p["subject"] is None and sorted(p["meta"]["subjects"]) == ["S1", "S2"]


def test_build_from_ids_deduplicates_repeated_question_ids(cur):
    """重复题号只排一次：answer_key 按题号建，重复会让卷面题数与判分分母脱钩。

    触发路径是 `cli.py quiz --ids A,A,B`，以及计划里被写重复的题号。去重前卷面
    印 4 题、answer_key 只有 3 键：得分按 /3 算，纸上第 4 题永不判分、错题本少一条。
    """
    ids = [q.id for q in cur.questions_of(subject="S1")[:3]]
    p = quiz.build_from_ids(cur, [ids[0]] + ids + [ids[1]], kind="error")
    assert [q["id"] for q in p["questions"]] == ids, "按首次出现的顺序去重"
    assert p["size"] == len(p["answer_key"]) == 3
    assert set(p["meta"]["duplicate_ids"]) == {ids[0], ids[1]}
    assert "去重" in p["meta"]["note"]


# ---------------------------------------------------------------- 交卷与判分


def test_start_persists_the_attempt(cur, tmp_data):
    p = quiz.build_chapter_quiz(cur, "S1-C05", seed=4)
    shown = quiz.start(p)
    assert "answer_key" not in shown
    assert p["started_at"]
    loaded = quiz.load_attempt(p["id"])
    assert loaded["id"] == p["id"] and loaded["status"] == "open"
    assert set(loaded["answer_key"]) == set(p["answer_key"])
    with pytest.raises(quiz.QuizError):
        quiz.load_attempt("A-not-there")


def test_all_correct_answers_score_full_and_map_back(cur, paper, all_correct, submit):
    att = submit(paper, ratio=1.0, seed=1)
    assert att["correct"] == att["total"] == paper["size"]
    assert att["accuracy"] == 1.0 and att["blank"] == 0
    for it in att["items"]:
        assert it["correct"] and not it["blank"]
        assert it["answered_original"] == sorted(paper["answer_key"][it["question_id"]])
        km = next(q["key_map"] for q in paper["questions"]
                  if q["id"] == it["question_id"])
        assert it["answered_display"] == [d for d, o in sorted(km.items()) if o in
                                          it["answered_original"]]


def test_answering_with_unmapped_letters_is_marked_wrong(cur, paper):
    """把答案键上的原始字母直接当显示键交上来——乱序过的题必须判错。"""
    quiz.start(paper)
    raw = {qid: "".join(a) for qid, a in paper["answer_key"].items()}
    att = quiz.submit(paper, raw)
    identity = [q for q in paper["questions"]
                if q["key_map"].get(raw[q["id"]], raw[q["id"]]) != raw[q["id"]]]
    assert att["correct"] + att["wrong"] == att["total"]
    if identity:
        assert att["correct"] < att["total"], "选项确实被打乱了，不反查 key_map 就会判错"
    for it in att["items"]:
        q = next(x for x in paper["questions"] if x["id"] == it["question_id"])
        expected = sorted({q["key_map"].get(l, l) for l in it["answered_display"]})
        assert it["answered_original"] == expected
        assert it["correct"] == (expected == sorted(paper["answer_key"][it["question_id"]]))


def test_blank_answers_count_as_blank(cur, paper):
    quiz.start(paper)
    att = quiz.submit(paper, {})
    assert att["blank"] == att["total"] and att["correct"] == 0
    assert all(it["blank"] and not it["correct"] for it in att["items"])
    assert att["score"] == 0.0

    good = {q["id"]: "".join(sorted(d for d, o in q["key_map"].items()
                                    if o in set(paper["answer_key"][q["id"]])))
            for q in paper["questions"]}
    for qid in list(good)[:2]:
        good[qid] = ""                        # 留两道空答
    quiz.start(paper)
    att2 = quiz.submit(paper, good)
    assert att2["blank"] == 2 and att2["correct"] == paper["size"] - 2
    assert att2["wrong"] == att2["total"] - att2["correct"] == 2


def test_attempt_totals_and_ids_stay_consistent(cur, paper, submit):
    att = submit(paper, ratio=0.6, seed=17)
    assert att["total"] == paper["size"]
    assert att["correct"] + att["wrong"] == att["total"]
    assert att["wrong"] >= att["blank"]
    assert att["items"] and len({it["question_id"] for it in att["items"]}) == att["total"]
    assert [it["question_id"] for it in att["items"]] == [q["id"] for q in paper["questions"]]
    assert att["status"] == "submitted" and att["submitted_at"]


def test_partial_answer_on_single_choice_is_wrong(cur, paper):
    """官方口径：多选漏选/错选都不得分，单选答案必须唯一命中。"""
    quiz.start(paper)
    km0 = paper["questions"][0]["key_map"]
    correct = set(paper["answer_key"][paper["questions"][0]["id"]])
    wrong_display = [d for d, o in km0.items() if o not in correct][0]
    good = {q["id"]: "".join(sorted(d for d, o in q["key_map"].items()
                                    if o in set(paper["answer_key"][q["id"]])))
            for q in paper["questions"]}
    good[paper["questions"][0]["id"]] = wrong_display
    att = quiz.submit(paper, good)
    first = att["items"][0]
    assert not first["correct"] and not first["blank"]
    assert att["correct"] == att["total"] - 1
    assert first["correct_answer_display"] and first["answered_display"] == [wrong_display]


def test_recent_lists_finished_attempts(cur, submit):
    p = quiz.build_chapter_quiz(cur, "S1-C05", seed=6)
    att = submit(p, ratio=0.8, seed=3)
    rows = quiz.recent(limit=5, kind="chapter")
    assert [r["id"] for r in rows if r["id"] == att["id"]]
    hit = next(r for r in rows if r["id"] == att["id"])
    assert hit["status"] == "submitted" and hit["score"] == att["score"]
    assert hit["size"] == p["size"]


# ---------------------------------------------------------------- 组卷报错


@pytest.mark.parametrize("call", [
    lambda cur: quiz.build_chapter_quiz(cur, "S9-C99"),
    lambda cur: quiz.build_special(cur, "not_a_type", subjects=["S1"]),
    lambda cur: quiz.build_special(cur, "judge", subjects=["S9"]),
    lambda cur: quiz.build_mixed_quiz(cur, subjects=["S2"], size=10 ** 7),
    lambda cur: quiz.build_mixed_quiz(cur, subjects=["S9"]),
])
def test_bad_requests_raise_quiz_error_not_silent_degradation(cur, call):
    with pytest.raises(quiz.QuizError):
        call(cur)


def test_explicit_size_is_clamped_to_the_bank(cur):
    """题量超过该章可用题量时照实缩卷，并在 meta 里说明已达上限（不许重复注水）。"""
    p = quiz.build_chapter_quiz(cur, "S1-C01", size=10 ** 6, seed=2)
    bank = len(cur.questions_of(chapter="S1-C01"))
    assert p["size"] == bank and p["meta"]["reached_bank_cap"] is True
    assert len({q["id"] for q in p["questions"]}) == p["size"]
    assert "上限" in p["meta"]["note"]
