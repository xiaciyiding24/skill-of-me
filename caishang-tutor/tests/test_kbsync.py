# -*- coding: utf-8 -*-
"""知识库同步六适配器测试（notion 离线降级路径）。"""
import json
import os
import sqlite3

import pytest

import caishang_common as C
from planner import confirm_plan, build_plan
from calendar_gen import build_calendar
from exam import make_paper, grade_paper
from course_data_question_bank import question_index
import kbsync
from kbsync import (build_bundle, sync_markdown, sync_sqlite, sync_csv, sync_json,
                    sync_notion, render_lesson_md, note_filename, TARGET_TYPES)


@pytest.fixture
def st_full(tmp_path):
    st = C.new_state()
    st['profile'] = {'nickname': '小明', 'start_level': 3}
    st['plan'] = confirm_plan(build_plan(3), 40, '2026-09-01', 20)
    build_calendar(st)
    for k in ['l3_01', 'l3_02', 'l3_03']:
        st['progress']['completed'][k] = {'date': '2026-09-01', 'minutes': 10}
    make_paper(st, 'L3', 5, seed='k1')
    qidx = question_index()
    ans = ['B' if qidx[q]['answer'] != 'B' else 'A' for q in st['exam_active']['qids']]
    grade_paper(st, ','.join(ans))  # 制造错题
    return st


def test_build_bundle(st_full):
    b = build_bundle(st_full)
    assert len(b['lessons']) == 50
    assert b['plan']['data']['total_lessons'] == 28
    assert len(b['calendar']['data']['days']) == 40
    assert len(b['glossary']['data']) == 45
    assert b['exams']['data'] and b['wrongbook']['data']
    # 子集
    b2 = build_bundle(st_full, ['lessons', 'plan'])
    assert 'glossary' not in b2 and 'lessons' in b2


def test_markdown_adapter(st_full, tmp_path):
    root = str(tmp_path / 'md')
    target = {'path': root, 'type': 'markdown'}
    written = sync_markdown(target, build_bundle(st_full), wikilinks=False)
    assert len(written) == 55  # 50 课 + 计划/日历/术语/考试/错题
    note = os.path.join(root, '01-课程', note_filename(C.get_lesson('l3_01')))
    text = open(note, encoding='utf-8').read()
    assert '---' in text and 'key: l3_01' in text          # frontmatter
    assert '核心要点' in text and '课后自测' in text       # 要点+自测
    assert 'bilibili.com' in text                          # 视频引导
    assert '](01-课程/' in text                            # 相对链接（非 wikilink）


def test_obsidian_adapter(st_full, tmp_path):
    root = str(tmp_path / 'vault')
    target = {'path': root, 'type': 'obsidian'}
    written = sync_markdown(target, build_bundle(st_full), wikilinks=True)
    assert any(f.endswith('投教学习MOC.md') for f in written)  # MOC 只在 obsidian 模式
    moc = open(os.path.join(root, '投教学习MOC.md'), encoding='utf-8').read()
    assert '[[什么是财商]]' in moc
    note = open(os.path.join(root, '01-课程', note_filename(C.get_lesson('l1_02'))),
                encoding='utf-8').read()
    assert '[[' in note and '](01-课程/' not in note  # 双链而非相对链接


def test_sqlite_adapter(st_full, tmp_path):
    db = str(tmp_path / 'data.db')
    target = {'path': db, 'type': 'sqlite'}
    files = sync_sqlite(target, build_bundle(st_full))
    assert files == [db]
    conn = sqlite3.connect(db)
    cur = conn.cursor()
    cur.execute('SELECT COUNT(*) FROM lessons')
    assert cur.fetchone()[0] == 50
    cur.execute('SELECT COUNT(*) FROM calendar_days')
    assert cur.fetchone()[0] == 40
    cur.execute('SELECT COUNT(*) FROM glossary')
    assert cur.fetchone()[0] == 45
    cur.execute('SELECT COUNT(*) FROM mistakes')
    assert cur.fetchone()[0] == 5
    conn.close()
    # 幂等重跑
    sync_sqlite(target, build_bundle(st_full))
    conn = sqlite3.connect(db)
    cur = conn.cursor()
    cur.execute('SELECT COUNT(*) FROM lessons')
    assert cur.fetchone()[0] == 50
    conn.close()


def test_csv_adapter(st_full, tmp_path):
    root = str(tmp_path / 'csv')
    target = {'path': root, 'type': 'csv'}
    files = sync_csv(target, build_bundle(st_full))
    names = sorted(os.path.basename(f) for f in files)
    assert names == ['calendar.csv', 'exams.csv', 'lessons.csv', 'mistakes.csv']
    byname = {os.path.basename(f): f for f in files}
    import csv as csvmod
    with open(byname['lessons.csv'], encoding='utf-8-sig') as f:
        rows = list(csvmod.DictReader(f))
    assert len(rows) == 50 and rows[0]['key']
    with open(byname['mistakes.csv'], encoding='utf-8-sig') as f:
        rows = list(csvmod.DictReader(f))
    assert len(rows) == 5


def test_json_adapter(st_full, tmp_path):
    root = str(tmp_path / 'json')
    target = {'path': root, 'type': 'json'}
    files = sync_json(target, build_bundle(st_full))
    data = json.load(open(files[0], encoding='utf-8'))
    assert len(data['lessons']) == 50 and data['generated']


def test_notion_offline_guard(st_full):
    target = {'type': 'notion', 'path': None, 'options': {}}
    with pytest.raises(SystemExit):  # 缺 token/database_id 给出明确指引
        sync_notion(target, build_bundle(st_full))


def test_render_lesson_md_content():
    from course_data___init__ import load_lessons
    idx = {L['key']: L for L in load_lessons()}
    L = idx['l1_04']
    md = render_lesson_md(L, idx, wikilinks=True)
    assert '# 复利的力量' in md
    assert '参考答案' in md and '<details' in md
    assert '前置知识' in md  # l1_04 有 prereq l1_03


def test_target_types():
    assert TARGET_TYPES == ['obsidian', 'markdown', 'notion', 'sqlite', 'json', 'csv',
                            'ima', 'yuque', 'siyuan', 'flomo']
