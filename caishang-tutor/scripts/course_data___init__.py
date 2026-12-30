# -*- coding: utf-8 -*-
"""投教五阶 50 课课程数据包。

数据源：原创《投教系统知识库》（2026-08-27 建库，2026-09-26 重命名投教方向）
content_l1~l5.py，
字段：key/stage/file_title/title/mins/themes/abstract/prereq/related/body/points。
本包是 skill 的唯一课程事实源，所有脚本经 load_lessons() 消费。
"""
import sys
sys.dont_write_bytecode = True

from course_data_content_l1 import LESSONS as _L1
from course_data_content_l2 import LESSONS as _L2
from course_data_content_l3 import LESSONS as _L3
from course_data_content_l4 import LESSONS as _L4
from course_data_content_l5 import LESSONS as _L5
from course_data_glossary import TERMS

STAGES = [
    ('L1', 'L1-投资者权益启蒙', '金钱观、现金流、复利、记账预算——看不见的地基'),
    ('L2', 'L2-工具与披露认知', '存款国债货基债基股票基金指数 ETF 保险——认识工具箱与信息披露'),
    ('L3', 'L3-权益与维权实践', '开户费用定投估值配置再平衡——动手干活的合规边界'),
    ('L4', 'L4-家庭财务与养老进阶', '资产负债表、教育养老房贷、行为金融、特色品种'),
    ('L5', 'L5-防非与权益保护', '防非反诈、适当性披露、维权救济、家庭教育传承'),
]

STAGE_CODE = {code: stage for code, stage, _ in STAGES}


def load_lessons():
    """按五阶顺序返回全部课程 dict（浅拷贝，防调用方误改源数据）。"""
    out = []
    for chunk in (_L1, _L2, _L3, _L4, _L5):
        out.extend(dict(x) for x in chunk)
    return out


def lesson_index():
    lessons = load_lessons()
    return {L['key']: L for L in lessons}


def stage_lessons(stage_code):
    prefix = stage_code.lower() + '_'
    return [L for L in load_lessons() if L['key'].startswith(prefix)]


def stage_of(key):
    return key.split('_')[0].upper()


def lesson_link_title(lesson):
    """知识库同步时使用的文件标题（与 Obsidian 库 file_title 一致）。"""
    return lesson['file_title']


def total_minutes(lessons=None):
    return sum(L['mins'] for L in (lessons if lessons is not None else load_lessons()))
