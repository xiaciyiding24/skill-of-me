# -*- coding: utf-8 -*-
"""公共模块 + 测评测试。"""
import json
import os

import pytest

import caishang_common as C
from assess import (ASSESSMENT, score_answers, level_from_score, build_profile,
                    level_comment)


def test_new_state_shape(tmp_path):
    st = C.new_state()
    assert st['version'] == C.STATE_VERSION
    assert st['profile'] is None and st['plan'] is None and st['calendar'] is None
    assert st['progress']['completed'] == {}
    assert st['mistakes'] == [] and st['kb_targets'] == []


def test_state_roundtrip(tmp_path):
    ws = str(tmp_path / 'ws')
    st = C.new_state()
    st['profile'] = {'start_level': 3}
    p = C.save_state(st, ws)
    assert os.path.exists(p)
    st2 = C.load_state(ws)
    assert st2['profile']['start_level'] == 3
    # 再存一轮保持幂等
    C.save_state(st2, ws)
    assert C.load_state(ws)['profile']['start_level'] == 3


def test_date_helpers():
    assert C.add_days('2026-09-01', 15) == '2026-09-16'
    assert C.diff_days('2026-09-16', '2026-09-01') == 15
    assert C.fmt_date(C.parse_date('2026-09-01')) == '2026-09-01'


def test_stages_from():
    assert C.stages_from(1) == ['L1', 'L2', 'L3', 'L4', 'L5']
    assert C.stages_from(3) == ['L3', 'L4', 'L5']
    assert C.stages_from(5) == ['L5']
    assert len(C.planned_lesson_keys(1)) == 50
    assert len(C.planned_lesson_keys(3)) == 28
    assert C.planned_lesson_keys(3)[0] == 'l3_01'


def test_update_streak():
    st = C.new_state()
    C.update_streak(st, '2026-09-01')
    assert st['progress']['streak'] == {'current': 1, 'best': 1, 'last_date': '2026-09-01'}
    C.update_streak(st, '2026-09-02')
    assert st['progress']['streak']['current'] == 2
    C.update_streak(st, '2026-09-02')  # 同一天不重复计
    assert st['progress']['streak']['current'] == 2
    C.update_streak(st, '2026-09-05')  # 断档
    assert st['progress']['streak']['current'] == 1
    assert st['progress']['streak']['best'] == 2


def test_due_reviews():
    st = C.new_state()
    st['progress']['completed']['l1_01'] = {'date': '2026-09-01', 'minutes': 8}
    assert C.due_reviews(st, '2026-09-01') == []  # 学完当天没有到期复习
    due = C.due_reviews(st, '2026-09-02')
    assert due == [('l1_01', 1, '2026-09-02')]
    due = C.due_reviews(st, '2026-09-05')
    assert [x[1] for x in due] == [1, 2, 4]
    st['progress']['reviews_done']['l1_01@1'] = '2026-09-02'
    due = C.due_reviews(st, '2026-09-05')
    assert [x[1] for x in due] == [2, 4]
    due = C.due_reviews(st, '2026-10-01')
    assert [x[1] for x in due] == [2, 4, 7, 15]


def test_get_lesson_raises():
    with pytest.raises(KeyError):
        C.get_lesson('l9_99')


# ---------------------------------------------------------------- 测评
def test_assessment_five_questions():
    assert len(ASSESSMENT) == 5
    dims = [q['dim'] for q in ASSESSMENT]
    assert len(set(dims)) == 5
    for q in ASSESSMENT:
        assert len(q['options']) == 3
        assert sorted(o[2] for o in q['options']) == [0, 1, 2]


def test_score_answers():
    total, detail = score_answers(['A', 'A', 'A', 'A', 'A'])
    assert total == 0
    total, _ = score_answers(['C', 'C', 'C', 'C', 'C'])
    assert total == 10
    with pytest.raises(ValueError):
        score_answers(['A', 'B'])
    with pytest.raises(ValueError):
        score_answers(['A', 'B', 'C', 'D', 'E'])


@pytest.mark.parametrize('score,level', [
    (0, 1), (2, 1), (3, 2), (4, 2), (5, 3), (6, 3), (7, 4), (8, 4), (9, 5), (10, 5),
])
def test_level_from_score(score, level):
    assert level_from_score(score) == level


def test_build_profile():
    p = build_profile(['B', 'B', 'B', 'B', 'B'], nickname='小明')
    assert p['score'] == 5 and p['start_level'] == 3
    assert p['level_label'] == 'L3 权益与维权实践'
    assert 'L3' in p['comment']
    assert len(p['answers']) == 5
    for lv in range(1, 6):
        assert level_comment(lv, lv * 2)
