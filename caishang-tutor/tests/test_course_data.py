# -*- coding: utf-8 -*-
"""课程数据包完整性测试：50 课 / 45 术语 / 100 题 / 视频引导。"""
import pytest

from course_data___init__ import (load_lessons, lesson_index, stage_lessons, STAGES,
                         TERMS, total_minutes)
from course_data_question_bank import QUESTIONS, stage_questions, lesson_questions
from course_data_video_guide import (LESSON_QUERIES, search_links, lesson_video_links,
                                     render_video_md, PLATFORMS, VIDEO_TIPS)


def test_stages_shape():
    assert [c for c, _, _ in STAGES] == ['L1', 'L2', 'L3', 'L4', 'L5']
    counts = {c: len(stage_lessons(c)) for c, _, _ in STAGES}
    assert counts == {'L1': 10, 'L2': 12, 'L3': 10, 'L4': 10, 'L5': 8}


def test_fifty_lessons_unique_ordered():
    lessons = load_lessons()
    assert len(lessons) == 50
    keys = [L['key'] for L in lessons]
    assert len(set(keys)) == 50
    # 全局顺序：L1 → L5，阶段内序号递增
    order = [L['key'].split('_')[0] for L in lessons]
    assert order == sorted(order)
    idx = lesson_index()
    for L in lessons:
        assert L['mins'] > 0
        assert L['title'] and L['abstract'] and L['body']
        assert len(L['points']) >= 3
        assert idx[L['key']] is not None


def test_prereq_related_valid_and_backwards():
    lessons = load_lessons()
    pos = {L['key']: i for i, L in enumerate(lessons)}
    for L in lessons:
        for k in L['prereq'] + L['related']:
            assert k in pos, f'{L["key"]} 引用无效 {k}'
        for k in L['prereq']:
            assert pos[k] < pos[L['key']], f'{L["key"]} 前置 {k} 不在前方'


def test_total_minutes():
    assert total_minutes() == 520


def test_glossary():
    idx = lesson_index()
    assert len(TERMS) == 45
    for term, definition, keys in TERMS:
        assert term and definition
        assert keys, term
        for k in keys:
            assert k in idx, f'{term} 引用无效 {k}'


def test_question_bank_structure():
    assert len(QUESTIONS) == 100
    ids = [q['id'] for q in QUESTIONS]
    assert len(set(ids)) == 100
    idx = lesson_index()
    for q in QUESTIONS:
        assert q['lesson'] in idx, q['id']
        assert q['stage'] == q['lesson'].split('_')[0].upper()
        assert q['type'] in ('single', 'judge')
        if q['type'] == 'single':
            assert len(q['options']) == 4
        else:
            assert q['options'] == ['正确', '错误']
        assert q['answer'] in [chr(65 + i) for i in range(len(q['options']))]
        assert q['explain']


def test_every_lesson_has_two_questions():
    for L in load_lessons():
        qs = lesson_questions(L['key'])
        assert len(qs) == 2, L['key']
        types = {q['type'] for q in qs}
        assert types == {'single', 'judge'}, L['key']


def test_stage_questions():
    assert len(stage_questions('L1')) == 20   # 10 课 × 2
    assert len(stage_questions('L5')) == 16
    total = sum(len(stage_questions(c)) for c, _, _ in STAGES)
    assert total == 100


def test_video_guide():
    assert set(PLATFORMS) == {'bilibili', 'douyin', 'kuaishou'}
    for L in load_lessons():
        assert L['key'] in LESSON_QUERIES
        blocks = lesson_video_links(L['key'])
        assert len(blocks) == 2
        for b in blocks:
            assert len(b['links']) == 3
    links = search_links('复利')
    assert any('search.bilibili.com' in u for _k, _n, u, _h in links)
    assert any('douyin.com/search' in u for _k, _n, u, _h in links)
    assert any('kuaishou.com/search' in u for _k, _n, u, _h in links)
    md = render_video_md('l1_04')
    assert '视频快速学习' in md and 'bilibili.com' in md
    assert len(VIDEO_TIPS) >= 3


def test_stage_prefix_lookup():
    ls = stage_lessons('L4')
    assert all(x['key'].startswith('l4_') for x in ls)
