# -*- coding: utf-8 -*-
"""考试系统测试：出卷/判分/错题本/证书。"""
import pytest

import caishang_common as C
from planner import confirm_plan, build_plan
from exam import (make_paper, render_paper_md, grade_paper, render_result_md,
                  render_wrongbook_md, maybe_certificate, render_certificate_md)
from course_data_question_bank import question_index


@pytest.fixture
def st_exam(tmp_path):
    st = C.new_state()
    st['profile'] = {'nickname': '小明', 'start_level': 3}
    st['plan'] = confirm_plan(build_plan(3), 40, '2026-09-01', 20)
    for k in st['plan']['lessons']:
        if k.startswith('l3_'):
            st['progress']['completed'][k] = {'date': '2026-09-10', 'minutes': 10}
    return st


def qanswers(st):
    qidx = question_index()
    return ','.join(qidx[q]['answer'] for q in st['exam_active']['qids'])


def test_make_paper(st_exam):
    paper = make_paper(st_exam, 'L3', 5, seed='s1')
    assert len(st_exam['exam_active']['qids']) == 5
    assert all(q['stage'] == 'L3' for q in paper)
    md = render_paper_md(paper, 'L3')
    assert 'L3 单元考试' in md and '60 分及格' in md
    assert '答案' not in md.split('---')[0]  # 卷面不含答案


def test_retake_changes_paper(st_exam):
    make_paper(st_exam, 'L3', 5, seed='s1')
    first = list(st_exam['exam_active']['qids'])
    make_paper(st_exam, 'L3', 5, retake=True)
    second = st_exam['exam_active']['qids']
    assert set(first) & set(second) == set() or first != second


def test_grade_perfect(st_exam):
    make_paper(st_exam, 'L3', 5, seed='s2')
    record, wrong = grade_paper(st_exam, qanswers(st_exam))
    assert record['score'] == 100.0 and record['passed'] and not wrong
    assert st_exam['exam_active'] is None  # 判分后清卷
    assert len(st_exam['progress']['exams']) == 1


def test_grade_fail_and_mistakes(st_exam):
    make_paper(st_exam, 'L3', 5, seed='s3')
    qidx = question_index()
    wrong_ans = []
    for qid in st_exam['exam_active']['qids']:
        right = qidx[qid]['answer']
        wrong_ans.append('B' if right != 'B' else 'A')
    record, wrong = grade_paper(st_exam, ','.join(wrong_ans))
    assert record['score'] == 0.0 and not record['passed']
    assert len(wrong) == 5
    assert len(st_exam['mistakes']) == 5
    assert all(not m['resolved'] for m in st_exam['mistakes'])
    md = render_result_md(record, wrong)
    assert '错题解析' in md and '正确答案' in md


def test_grade_pass_threshold(st_exam):
    make_paper(st_exam, 'L3', 5, seed='s4')
    qidx = question_index()
    # 3 对 2 错 = 60 分及格
    ans = [qidx[q]['answer'] for q in st_exam['exam_active']['qids']]
    ans[3] = 'B' if ans[3] != 'B' else 'A'
    ans[4] = 'B' if ans[4] != 'B' else 'A'
    record, wrong = grade_paper(st_exam, ','.join(ans))
    assert record['score'] == 60.0 and record['passed']


def test_grade_length_mismatch(st_exam):
    make_paper(st_exam, 'L3', 5, seed='s5')
    with pytest.raises(SystemExit):
        grade_paper(st_exam, 'A,B')
    assert st_exam['exam_active'] is not None  # 未消耗


def test_wrongbook_resolve(st_exam):
    make_paper(st_exam, 'L3', 5, seed='s6')
    qidx = question_index()
    ans = ['B' if qidx[q]['answer'] != 'B' else 'A' for q in st_exam['exam_active']['qids']]
    grade_paper(st_exam, ','.join(ans))
    md = render_wrongbook_md(st_exam)
    assert '错题本' in md
    qid = st_exam['mistakes'][0]['qid']
    st_exam['mistakes'][0]['resolved'] = True
    assert qid not in render_wrongbook_md(st_exam)


def test_certificate(st_exam):
    # L3 已在 fixture 里学完；补 L4/L5 学完+及格
    for stage in ('L3', 'L4', 'L5'):
        for k in st_exam['plan']['lessons']:
            if k.startswith(stage.lower() + '_'):
                st_exam['progress']['completed'][k] = {'date': '2026-09-20', 'minutes': 10}
        make_paper(st_exam, stage, 5, seed='c' + stage)
        grade_paper(st_exam, qanswers(st_exam))
    assert C.all_units_passed(st_exam)
    cert = maybe_certificate(st_exam)
    assert cert and cert['avg_score'] == 100.0
    assert not maybe_certificate(st_exam) or len(st_exam['certificates']) == 1  # 幂等
    md = render_certificate_md(cert, st_exam)
    assert '结业证书' in md and '小明' in md
