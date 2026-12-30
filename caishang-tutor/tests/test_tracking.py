# -*- coding: utf-8 -*-
"""打卡 / 每日简报 / 监督 / 报告 测试。"""
import pytest

import caishang_common as C
from planner import confirm_plan, build_plan
from calendar_gen import build_calendar
from checkin import checkin_lesson, checkin_review, render_list
from daily_brief import build_brief_md, overdue_lessons
from supervise import build_report, build_remind_md
from report import build_report_md, weak_lessons, forecast_end
from exam import grade_paper, make_paper


@pytest.fixture
def st_with_plan(tmp_path):
    st = C.new_state()
    st['profile'] = {'nickname': '小明', 'start_level': 3}
    st['plan'] = confirm_plan(build_plan(3), 40, '2026-09-01', 20)
    build_calendar(st)
    return st


def test_checkin_lesson(st_with_plan):
    L, reviews = checkin_lesson(st_with_plan, 'l3_01', minutes=9, day='2026-09-01')
    assert 'l3_01' in st_with_plan['progress']['completed']
    assert reviews == ['2026-09-02', '2026-09-03', '2026-09-05', '2026-09-08', '2026-09-16']
    assert st_with_plan['progress']['streak']['current'] == 1
    with pytest.raises(SystemExit):  # 重复打卡拒绝
        checkin_lesson(st_with_plan, 'l3_01', day='2026-09-02')


def test_checkin_review_suppresses_due(st_with_plan):
    checkin_lesson(st_with_plan, 'l3_01', day='2026-09-01')
    due = C.due_reviews(st_with_plan, '2026-09-02')
    assert due == [('l3_01', 1, '2026-09-02')]
    checkin_review(st_with_plan, 'l3_01', 1, day='2026-09-02')
    assert C.due_reviews(st_with_plan, '2026-09-02') == []
    with pytest.raises(SystemExit):
        checkin_review(st_with_plan, 'l3_01', 1, day='2026-09-03')


def test_render_list(st_with_plan):
    checkin_lesson(st_with_plan, 'l3_01', day='2026-09-01')
    md = render_list(st_with_plan, '2026-09-01')
    assert 'l3_01' in md and '✅' in md
    assert '今日新课' in md


def test_daily_brief(st_with_plan):
    md = build_brief_md(st_with_plan, '2026-09-01')
    assert '每日简报' in md
    assert 'l3_01' in md and '核心要点' in md
    assert 'bilibili.com' in md  # 视频引导
    # 学习后隔天出现复习提醒
    checkin_lesson(st_with_plan, 'l3_01', day='2026-09-01')
    md = build_brief_md(st_with_plan, '2026-09-02')
    assert '到期复习' in md and 'l3_01' in md


def test_overdue(st_with_plan):
    assert overdue_lessons(st_with_plan, '2026-09-01') == []
    due = overdue_lessons(st_with_plan, '2026-09-03')
    keys = [k for k, _p, _l in due]
    assert 'l3_01' in keys
    checkin_lesson(st_with_plan, 'l3_01', day='2026-09-01')
    due = overdue_lessons(st_with_plan, '2026-09-03')
    assert 'l3_01' not in [k for k, _p, _l in due]


def test_supervise_report(st_with_plan):
    md, overdue, due = build_report(st_with_plan, '2026-09-03')
    assert '学习监督报告' in md and '逾期未学' in md
    assert overdue  # 09-03 有逾期
    # 全部学完后无逾期
    for i, k in enumerate(['l3_01', 'l3_02', 'l3_03', 'l3_04']):
        checkin_lesson(st_with_plan, k, day='2026-09-0%d' % (i + 1))
    md, overdue, due = build_report(st_with_plan, '2026-09-02')
    assert '无逾期课程' in md
    remind = build_remind_md(md, st_with_plan, '2026-09-02')
    assert '投教专员提醒' in remind and '小明' in remind


def test_weak_lessons_and_forecast(st_with_plan):
    assert weak_lessons(st_with_plan) == []
    st_with_plan['mistakes'].append({'qid': 'q_l3_06_1', 'lesson': 'l3_06', 'stage': 'L3',
                                     'wrong': 'A', 'correct': 'B', 'date': '2026-09-05',
                                     'resolved': False, 'attempts': 1})
    weak = weak_lessons(st_with_plan)
    assert weak[0][0] == 'l3_06' and weak[0][1] == 1
    # 预测：无进度 → 计划口径
    end = forecast_end(st_with_plan)
    assert end == C.add_days('2026-09-01', 40)


def test_report_md(st_with_plan):
    # 造一场考试：80 分
    make_paper(st_with_plan, 'L3', 5, seed='t1')
    grade_paper(st_with_plan, 'B,A,B,A,A')  # 以实际卷面为准的假答案可能有错题，无所谓
    md = build_report_md(st_with_plan)
    assert '投教学习报告' in md and '进度' in md
    assert '| 单元 | 已学/总数 | 考试 |' in md
    assert '下一步动作' in md
