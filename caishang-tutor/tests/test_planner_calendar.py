# -*- coding: utf-8 -*-
"""计划与日历测试。"""
import pytest

import caishang_common as C
from planner import build_plan, suggest_days, confirm_plan, render_plan_md, DURATION_PRESETS
from calendar_gen import distribute, build_calendar, render_calendar_md


@pytest.fixture
def ws(tmp_path):
    return str(tmp_path / 'ws')


def test_build_plan_levels():
    p1 = build_plan(1)
    assert p1['total_lessons'] == 50 and len(p1['units']) == 5
    assert p1['total_minutes'] == 520
    p3 = build_plan(3)
    assert p3['total_lessons'] == 28 and len(p3['units']) == 3
    assert p3['lessons'][0] == 'l3_01' and p3['lessons'][-1] == 'l5_08'
    assert p3['units'][0]['count'] == 10
    p5 = build_plan(5)
    assert p5['total_lessons'] == 8 and len(p5['units']) == 1


def test_suggest_days():
    s = suggest_days(build_plan(3))
    # L3→L5：311 分钟 + 3 考试日；标准 20min/天 = ceil(311/20)+3 = 19；强化 40min/天 = 8+3 = 11
    assert s == {'normal': 19, 'busy': 11}


def test_confirm_and_render():
    plan = build_plan(3)
    cp = confirm_plan(plan, 60, '2026-09-01', 20)
    assert cp['confirmed'] and cp['duration_days'] == 60 and cp['start_date'] == '2026-09-01'
    md = render_plan_md(plan, suggest_days(plan))
    assert '请确认学习总时长' in md and '180 天' in md
    assert DURATION_PRESETS == [30, 60, 90, 180]


def test_distribute_covers_all_lessons_once():
    plan = build_plan(3)
    days = distribute(plan, 40, '2026-09-01')
    flat = [k for d in days for k in d['lessons']]
    assert flat == plan['lessons']


def test_distribute_no_unit_mixing_and_exam_days():
    plan = build_plan(1)
    days = distribute(plan, 70, '2026-09-01')
    stage_of = {k: k.split('_')[0].upper() for k in plan['lessons']}
    exams = [d['exam'] for d in days if d['exam']]
    assert exams == ['L1', 'L2', 'L3', 'L4', 'L5']  # 每单元一个考试日，顺序正确
    for d in days:
        if d['lessons']:
            assert len({stage_of[k] for k in d['lessons']}) == 1
    # 考试日紧跟在单元最后一课之后
    for i, d in enumerate(days):
        if d['exam']:
            prev = days[i - 1]
            assert prev['lessons']
            assert stage_of[prev['lessons'][-1]] == d['exam']


def test_distribute_fills_duration():
    plan = build_plan(3)
    for dur in (40, 60, 90):
        days = distribute(plan, dur, '2026-09-01')
        assert len(days) == dur, dur
        # 日期连续
        dates = [C.parse_date(d['date']) for d in days]
        assert all((dates[i + 1] - dates[i]).days == 1 for i in range(len(dates) - 1))


def test_distribute_too_short_raises():
    plan = build_plan(1)
    with pytest.raises(ValueError):
        distribute(plan, 3, '2026-09-01')


def test_build_calendar_persists(ws):
    st = C.new_state()
    st['plan'] = confirm_plan(build_plan(3), 45, '2026-09-01', 20)
    cal = build_calendar(st)
    assert st['calendar'] is not None
    assert cal['duration_days'] == 45 and len(cal['days']) == 45
    md = render_calendar_md(cal, st['plan'])
    assert '| 日期 | 星期 | 安排 |' in md and '单元复习+考试' in md


def test_build_calendar_requires_confirmed(ws):
    st = C.new_state()
    st['plan'] = build_plan(3)  # 未确认
    with pytest.raises(SystemExit):
        build_calendar(st)
