# -*- coding: utf-8 -*-
"""v1.1.0 修复回归测试：7 缺陷修复 + 健壮性优化。"""
import json
import os

import pytest

import caishang_common as C
from planner import confirm_plan, build_plan
from checkin import checkin_lesson, checkin_review
from daily_brief import build_brief_md
from exam import make_paper, grade_paper, maybe_certificate
from course_data_question_bank import question_index
from kbsync import build_bundle, sync_markdown


@pytest.fixture
def st3():
    st = C.new_state()
    st['profile'] = {'nickname': '小明', 'start_level': 3}
    st['plan'] = confirm_plan(build_plan(3), 40, '2026-09-01', 20)
    return st


def _fail_all(st, qids):
    """给定卷面全部答错的答案串。"""
    qidx = question_index()
    return ','.join('B' if qidx[q]['answer'] != 'B' else 'A' for q in qids)


# ---------------------------------------------------------------- ① MOC 完成标记
def test_moc_marks_completed_lessons(st3, tmp_path):
    for k in ('l3_01', 'l3_02'):
        st3['progress']['completed'][k] = {'date': '2026-09-01', 'minutes': 10}
    bundle = build_bundle(st3)
    by_key = {n['key']: n for n in bundle['lessons']}
    assert by_key['l3_01']['completed'] is True
    assert by_key['l3_03']['completed'] is False
    root = str(tmp_path / 'vault')
    sync_markdown({'path': root, 'type': 'obsidian'}, bundle, wikilinks=True)
    moc = open(os.path.join(root, '投教学习MOC.md'), encoding='utf-8').read()
    lines_with_mark = [l for l in moc.splitlines() if '✅' in l]
    assert len(lines_with_mark) == 2  # 只标已学的 2 课，不再恒空
    for k in ('l3_01', 'l3_02'):
        assert any(C.get_lesson(k)['file_title'] in l for l in lines_with_mark)


# ---------------------------------------------------------------- ② 错题去重
def test_mistake_dedup_on_repeat_wrong(st3):
    make_paper(st3, 'L3', 5, seed='d1')
    qids = list(st3['exam_active']['qids'])
    grade_paper(st3, _fail_all(st3, qids))
    assert len(st3['mistakes']) == 5
    # 同卷重判（模拟重考再错同一题）：条目不膨胀，attempts 计数
    st3['exam_active'] = {'stage': 'L3', 'qids': qids, 'generated': C.today_str()}
    grade_paper(st3, _fail_all(st3, qids))
    assert len(st3['mistakes']) == 5
    assert all(m['attempts'] == 2 for m in st3['mistakes'])


def test_mistake_new_entry_after_resolved(st3):
    make_paper(st3, 'L3', 5, seed='d2')
    qids = list(st3['exam_active']['qids'])
    grade_paper(st3, _fail_all(st3, qids))
    for m in st3['mistakes']:
        m['resolved'] = True
    st3['exam_active'] = {'stage': 'L3', 'qids': qids, 'generated': C.today_str()}
    grade_paper(st3, _fail_all(st3, qids))
    # 已消解的旧条目保留，新错另起条目
    assert len(st3['mistakes']) == 10
    assert sum(1 for m in st3['mistakes'] if not m['resolved']) == 5


# ---------------------------------------------------------------- ③ 有效连续天数
def test_effective_streak_breaks_after_gap(st3):
    checkin_lesson(st3, 'l3_01', day='2026-09-01')
    checkin_lesson(st3, 'l3_02', day='2026-09-02')
    assert C.effective_streak(st3, '2026-09-02') == 2
    assert C.effective_streak(st3, '2026-09-03') == 2   # 次日宽限：仍可续
    assert C.effective_streak(st3, '2026-09-04') == 0   # 中断归零
    assert st3['progress']['streak']['best'] == 2       # 最佳记录保留
    checkin_lesson(st3, 'l3_03', day='2026-09-04')      # 重新计数
    assert C.effective_streak(st3, '2026-09-04') == 1


def test_supervise_reminder_fires_after_break(st3):
    from supervise import build_report
    checkin_lesson(st3, 'l3_01', day='2026-09-01')
    checkin_lesson(st3, 'l3_02', day='2026-09-02')
    # 09-03/04 中断；09-05 检查时逾期仅 2 天（未达 ≥3 分支），连续天数预警应触发
    md, _o, _d = build_report(st3, '2026-09-05')
    assert '连续学习：0 天' in md
    assert '今天还没打卡' in md  # 预警不再是死代码


# ---------------------------------------------------------------- ④ 证书平均分口径
def test_certificate_avg_uses_best_per_stage(st3):
    st3['progress']['exams'] = [
        {'stage': 'L3', 'score': 100.0, 'passed': True, 'total': 5, 'correct': 5,
         'date': '2026-09-10', 'wrong': [], 'attempt': 1},
        {'stage': 'L3', 'score': 80.0, 'passed': True, 'total': 5, 'correct': 4,
         'date': '2026-09-12', 'wrong': [], 'attempt': 2},  # 通过后刷分重考
        {'stage': 'L4', 'score': 90.0, 'passed': True, 'total': 5, 'correct': 4,
         'date': '2026-09-14', 'wrong': [], 'attempt': 1},
        {'stage': 'L5', 'score': 70.0, 'passed': True, 'total': 5, 'correct': 3,
         'date': '2026-09-16', 'wrong': [], 'attempt': 1},
    ]
    assert C.all_units_passed(st3)
    cert = maybe_certificate(st3)
    assert cert['avg_score'] == round((100 + 90 + 70) / 3, 1)  # 86.7 而非 85.0


# ---------------------------------------------------------------- ⑤ 测评画像保护
def test_assess_refuses_overwrite_without_retake(tmp_path, monkeypatch, capsys):
    import assess
    ws = str(tmp_path / 'ws')
    monkeypatch.setattr('sys.argv', ['assess.py', '--answers', 'A,A,A,A,A', '--workspace', ws])
    assert assess.main() == 0
    saved = json.load(open(os.path.join(ws, 'state.json'), encoding='utf-8'))
    assert saved['profile']['score'] == 0
    # 无 --retake 再测：拒绝覆盖
    monkeypatch.setattr('sys.argv', ['assess.py', '--answers', 'C,C,C,C,C', '--workspace', ws])
    assert assess.main() == 1
    saved = json.load(open(os.path.join(ws, 'state.json'), encoding='utf-8'))
    assert saved['profile']['score'] == 0
    # --retake 覆盖
    monkeypatch.setattr('sys.argv', ['assess.py', '--answers', 'C,C,C,C,C',
                                     '--retake', '--workspace', ws])
    assert assess.main() == 0
    saved = json.load(open(os.path.join(ws, 'state.json'), encoding='utf-8'))
    assert saved['profile']['score'] == 10


# ---------------------------------------------------------------- ⑥ 复习打卡守卫
def test_checkin_review_requires_learned(st3):
    with pytest.raises(SystemExit):
        checkin_review(st3, 'l3_01', 1, day='2026-09-02')  # 未学
    checkin_lesson(st3, 'l3_01', day='2026-09-01')
    with pytest.raises(SystemExit):
        checkin_review(st3, 'l3_01', 3, day='2026-09-02')  # 非法节点
    checkin_review(st3, 'l3_01', 1, day='2026-09-02')
    assert 'l3_01@1' in st3['progress']['reviews_done']


# ---------------------------------------------------------------- ⑦ 简报防坑条款
def test_brief_footer_contains_anti_fraud(st3):
    md = build_brief_md(st3, '2026-09-01')
    assert '视频学习防坑' in md
    assert '稳赚' in md and '划走' in md  # 核心反诈条款不再缺席


# ---------------------------------------------------------------- 健壮性
def test_load_state_corrupt_json(tmp_path):
    ws = str(tmp_path / 'ws')
    os.makedirs(ws)
    with open(os.path.join(ws, 'state.json'), 'w', encoding='utf-8') as f:
        f.write('{broken json')
    with pytest.raises(SystemExit):
        C.load_state(ws)


def test_atomic_write_leaves_no_tmp(tmp_path):
    ws = str(tmp_path / 'ws')
    C.save_state(C.new_state(), ws)
    C.write_text(os.path.join(ws, 'note.md'), 'hi')
    leftovers = [f for f in os.listdir(ws) if f.endswith('.tmp')]
    assert leftovers == []
    assert open(os.path.join(ws, 'note.md'), encoding='utf-8').read() == 'hi\n'
