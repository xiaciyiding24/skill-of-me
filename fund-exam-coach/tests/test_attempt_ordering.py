# -*- coding: utf-8 -*-
"""作答时间线排序。

卷号只精确到秒（A20261013033217-681bce），后缀是随机的，所以按文件名排序在
"一秒钟内交两张卷"时会给出一条乱序的时间线——趋势图、最近三次均分、可考性判断
全都取错样本。这里连着交卷，逼出同秒场景。
"""
from __future__ import annotations

from core import grading, progress, quiz


def _submit_three(cur, submit):
    scores = []
    ids = []
    for i, ch in enumerate(("S1-C01", "S1-C02", "S2-C01")):
        p = quiz.build_chapter_quiz(cur, ch, size=5, seed=100 + i)
        att = submit(p, ratio=[0.2, 0.6, 1.0][i], seed=i)
        scores.append(att["score"])
        ids.append(att["id"])
    return scores, ids


def test_same_second_attempts_keep_submission_order(cur, submit):
    scores, ids = _submit_three(cur, submit)
    rows = grading.trend(limit=10)
    assert [r["score"] for r in rows] == scores, \
        f"趋势要按交卷先后排；同秒交卷时文件名排序会乱（卷号 {ids}）"


def test_recent_lists_newest_first(cur, submit):
    scores, _ = _submit_three(cur, submit)
    rows = quiz.recent(limit=10)
    assert [r["score"] for r in rows][:3] == list(reversed(scores))


def test_progress_attempts_and_readiness_use_the_same_timeline(cur, submit):
    scores, _ = _submit_three(cur, submit)
    assert [a["score"] for a in progress.attempts()] == scores
    rd = grading.readiness(cur, ["S1", "S2"], None)
    assert rd["mock_runs"] == 0 and rd["level"] == "unknown", \
        "章末测不算模考，不能凭它给出'可考'的结论"
