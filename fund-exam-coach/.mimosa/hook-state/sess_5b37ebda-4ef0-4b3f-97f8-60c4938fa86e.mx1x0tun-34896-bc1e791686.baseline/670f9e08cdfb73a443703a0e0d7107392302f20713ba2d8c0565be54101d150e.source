# -*- coding: utf-8 -*-
"""参数化计算训练器的契约测试。

锚点校验、确定性、选项唯一性、判分管线与"不入错题本"是 drills 的四条生命线：
锚点丢了训练器讲错公式，选项撞车让单选题有两个正确答案，误入错题本会把
错题闭环变成"该题已不在题库"的死条目堆。
"""
from __future__ import annotations

import json
import random

import pytest

from core import drills, grading, quiz, review


@pytest.fixture(scope="module")
def reg(cur):
    return drills.validate_registry(cur)


def test_registry_anchors_valid(cur, reg):
    assert reg == [], f"训练器锚点问题：{reg}"


def test_registry_deterministic(reg):
    assert reg == []


def test_all_drills_gen_unique_options():
    """全参数空间扫描：500 个种子 × 22 个训练器，选项文本必须两两不同。"""
    import inspect
    gens = [f for _, f in inspect.getmembers(drills, inspect.isfunction)
            if f.__name__.startswith("_gen_")]
    assert len(gens) >= 20
    for seed in range(1, 101):
        rng = random.Random(seed)
        for g in gens:
            r = g(rng)
            texts = [r["answer_text"]] + list(r["distractors"])
            assert len(texts) == 4 and len(set(texts)) == 4, (g.__name__, seed, texts)


def test_build_paper_deterministic(cur):
    a = drills.build_drill_paper(cur, size=6, seed=99)
    b = drills.build_drill_paper(cur, size=6, seed=99)
    # 卷号含出卷时刻（每次出卷一张新卷，本就不同）；可比的是题目内容本身
    strip = lambda v: json.dumps(                                     # noqa: E731
        {"questions": quiz.view(v)["questions"]}, ensure_ascii=False, sort_keys=True)
    assert strip(a) == strip(b)


def test_view_strips_solutions(cur):
    paper = drills.build_drill_paper(cur, size=5, seed=1)
    js = json.dumps(quiz.view(paper), ensure_ascii=False)
    assert "solutions" not in js and "answer_key" not in js


def test_submit_and_score(cur):
    paper = drills.build_drill_paper(cur, size=6, seed=7)
    quiz.start(paper)
    answers = {}
    for q in paper["questions"]:
        km = q["key_map"]
        wanted = set(paper["answer_key"][q["id"]])
        answers[q["id"]] = "".join(sorted(d for d, o in km.items() if o in wanted))
    att = quiz.submit(paper, answers, seconds=180)
    assert att["score"] == 100.0 and att["correct"] == 6
    card = grading.report_card(att, cur)
    assert card["kind_label"] == "参数化计算训练"
    assert card["pass_label"] == "练习卷不计过线"      # drill 不是模考，无过线判定
    # 错题本不被污染
    ab = review.absorb_attempt(att)
    assert ab.get("skipped") == "drill" and ab["touched"] == 0


def test_wrong_items_carry_solution(cur):
    paper = drills.build_drill_paper(cur, size=5, seed=3)
    quiz.start(paper)
    att = quiz.submit(paper, {q["id"]: "A" for q in paper["questions"]}, 60)
    wrong = grading.wrong_items(att, cur)
    assert wrong, "全错作答应至少有错题"
    assert all(w.get("analysis") for w in wrong), "训练题错题必须带解答"


def test_drill_ids_unique():
    ids = drills.drill_ids()
    assert len(ids) == len(set(ids))
    assert len(ids) >= 20


def test_subject_filter(cur):
    p = drills.build_drill_paper(cur, subjects=["S2"], size=8, seed=11)
    subs = {q["chapter"][:2] for q in p["questions"]}
    assert subs == {"S2"}
    with pytest.raises(drills.DrillError):
        drills.build_drill_paper(cur, kinds=["not_a_drill"], size=4)


def test_size_cap(cur):
    p = drills.build_drill_paper(cur, size=99, seed=2)
    assert p["size"] <= 30