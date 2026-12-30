# -*- coding: utf-8 -*-
"""Word 导出 + 端到端全流程测试。"""
import json
import os

import pytest

import caishang_common as C
from planner import confirm_plan, build_plan
from calendar_gen import build_calendar
from checkin import checkin_lesson
from exam import make_paper, grade_paper
from course_data_question_bank import question_index

docx = pytest.importorskip('docx', reason='python-docx 未安装时跳过 Word 测试')

from argparse import Namespace  # noqa: E402

from word_export import build_docx, lessons_for_scope, next_unit_stage  # noqa: E402


def _args(**kw):
    return Namespace(all=kw.get('all', False), stage=kw.get('stage'), week=kw.get('week'))


@pytest.fixture
def st_e2e(tmp_path):
    st = C.new_state()
    st['profile'] = {'nickname': '小明', 'start_level': 2}
    st['plan'] = confirm_plan(build_plan(2), 50, '2026-09-01', 20)
    build_calendar(st)
    return st


def answers(st):
    qidx = question_index()
    return ','.join(qidx[q]['answer'] for q in st['exam_active']['qids'])


def test_word_stage(tmp_path, st_e2e):
    lessons, title = lessons_for_scope(st_e2e, _args(stage='L2'))
    assert len(lessons) == 12
    doc = build_docx(lessons, title)
    out = str(tmp_path / 'L2.docx')
    doc.save(out)
    assert os.path.exists(out) and os.path.getsize(out) > 10000
    d2 = docx.Document(out)
    texts = [p.text for p in d2.paragraphs]
    assert any('指数与指数基金' in t for t in texts)
    assert any('课后自测' in t for t in texts)
    assert any('参考答案' in t for t in texts)


def test_word_all(tmp_path, st_e2e):
    lessons, title = lessons_for_scope(st_e2e, _args(all=True))
    assert len(lessons) == 50
    out = str(tmp_path / 'all.docx')
    build_docx(lessons, title).save(out)
    assert os.path.getsize(out) > 50000


def test_word_week(tmp_path, st_e2e):
    lessons, title = lessons_for_scope(st_e2e, _args(week=1))
    assert lessons
    build_docx(lessons, title).save(str(tmp_path / 'w1.docx'))


def test_next_unit_stage(st_e2e):
    assert next_unit_stage(st_e2e) == 'L2'
    for k in st_e2e['plan']['lessons']:
        if k.startswith('l2_'):
            st_e2e['progress']['completed'][k] = {'date': '2026-09-10', 'minutes': 10}
    make_paper(st_e2e, 'L2', 5, seed='w1')
    grade_paper(st_e2e, answers(st_e2e))
    assert next_unit_stage(st_e2e) == 'L3'


def test_full_journey(st_e2e, tmp_path):
    """端到端：测评(已画像)→计划→日历→打卡→考试→错题→证书→知识库→报告。"""
    st = st_e2e
    # 1. 打卡第一课
    checkin_lesson(st, st['plan']['lessons'][0], day='2026-09-01')
    assert st['progress']['streak']['current'] == 1
    # 2. 全部课程学完
    for i, k in enumerate(st['plan']['lessons']):
        if k not in st['progress']['completed']:
            checkin_lesson(st, k, day='2026-09-%02d' % (i % 28 + 1))
    assert C.completed_count(st) == 40  # L2→L5 = 12+10+10+8
    # 3. 三场考试全过
    for stage in ('L2', 'L3', 'L4', 'L5'):
        make_paper(st, stage, 5, seed='e2e-' + stage)
        record, _wrong = grade_paper(st, answers(st))
        assert record['passed'], stage
    # 4. 结业证书
    from exam import maybe_certificate, render_certificate_md
    cert = maybe_certificate(st)
    assert cert and '小明' in render_certificate_md(cert, st)
    # 5. 知识库同步（obsidian + sqlite + csv）
    st.setdefault('certificates', []).append(cert)
    import kbsync
    bundle = kbsync.build_bundle(st)
    vault = str(tmp_path / 'vault')
    kbsync.sync_markdown({'path': vault, 'type': 'obsidian'}, bundle, wikilinks=True)
    assert os.path.exists(os.path.join(vault, '05-结业证书.md'))
    db = str(tmp_path / 'x.db')
    kbsync.sync_sqlite({'path': db, 'type': 'sqlite'}, bundle)
    # 6. 报告
    from report import build_report_md
    md = build_report_md(st)
    assert '100%' in md and '结业' in md
