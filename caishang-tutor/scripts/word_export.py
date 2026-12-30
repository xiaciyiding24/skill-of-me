# -*- coding: utf-8 -*-
"""Word 学习资料生成：定期把课程打成 .docx 学习材料（正文+要点+自测题）。

用法：
  某单元     python scripts/word_export.py --stage L3 [--out 路径.docx]
  第 N 周    python scripts/word_export.py --week 2 [--out 路径.docx]
  五阶全集   python scripts/word_export.py --all [--out 路径.docx]
  （不带参数 = 按当前计划输出"下一份该学的资料"：未完成课程中最靠前的整单元）
"""
import argparse

import os
import sys

sys.dont_write_bytecode = True  # CLI 直跑也不产生 __pycache__（交付禁二进制）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import caishang_common as C  # noqa: E402
C.ensure_utf8_stdout()
from course_data___init__ import load_lessons  # noqa: E402
from course_data_question_bank import lesson_questions  # noqa: E402

from docx import Document  # type: ignore  # noqa: E402
from docx.shared import Pt  # type: ignore  # noqa: E402


def _style(doc):
    """正文 12pt/1.5 倍行距，标题走内置样式。"""
    normal = doc.styles['Normal']
    normal.font.name = '微软雅黑'
    normal.font.size = Pt(12)
    try:
        from docx.oxml.ns import qn  # noqa: WPS433
        normal.element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
    except Exception:  # noqa: BLE001 - 无 rPr 时静默跳过
        pass


def add_lesson_to_doc(doc, L):
    doc.add_heading(f'{L["key"]} {L["title"]}', level=2)
    p = doc.add_paragraph()
    run = p.add_run(L['abstract'])
    run.italic = True
    for para in L['body'].strip().split('\n'):
        text = para.strip()
        if not text:
            continue
        if text.startswith('#'):
            doc.add_heading(text.lstrip('# ').strip(), level=3)
        else:
            doc.add_paragraph(text)
    doc.add_heading('核心要点', level=3)
    for pt in L['points']:
        doc.add_paragraph(pt, style='List Bullet')
    qs = lesson_questions(L['key'])
    if qs:
        doc.add_heading('课后自测', level=3)
        for n, q in enumerate(qs, 1):
            doc.add_paragraph(f'{n}. {q["question"]}')
            for i, opt in enumerate(q['options']):
                doc.add_paragraph(f'   {chr(65 + i)}. {opt}')
        doc.add_paragraph('参考答案：' + '；'.join(
            f'{n}. {q["answer"]}' for n, q in enumerate(qs, 1)))


def next_unit_stage(st):
    """当前计划内第一个尚未及格的单元。"""
    for u in st['plan']['units']:
        if not C.unit_exam_passed(st, u['stage']):
            return u['stage']
    return None


def lessons_for_scope(st, args):
    all_lessons = {L['key']: L for L in load_lessons()}
    if args.all:
        return list(load_lessons()), '投教五阶课程全集'
    if args.stage:
        stage_keys = [k for k in ((st.get('plan') or {}).get('lessons') or all_lessons)
                      if k.split('_')[0].upper() == args.stage.upper()]
        return [all_lessons[k] for k in stage_keys], f'{args.stage.upper()} 单元学习资料'
    if args.week:
        cal = st.get('calendar')
        if not cal:
            raise SystemExit('--week 需要先生成学习日历。')
        w = args.week
        lessons = []
        for i, d in enumerate(cal['days']):
            if (i // 7) + 1 == w:
                for k in d['lessons']:
                    lessons.append(all_lessons[k])
        if not lessons:
            raise SystemExit(f'第 {w} 周没有安排课程。')
        return lessons, f'第 {w} 周学习任务单（{len(lessons)} 课）'
    # 默认：下一个待完成单元
    if not st.get('plan'):
        raise SystemExit('未确认学习计划。先 planner.py --confirm，或改用 --stage/--all。')
    stage = next_unit_stage(st)
    if not stage:
        stage = st['plan']['units'][-1]['stage']
    stage_keys = [k for k in st['plan']['lessons'] if k.split('_')[0].upper() == stage]
    return [all_lessons[k] for k in stage_keys], f'{stage} 单元学习资料'


def build_docx(lessons, title, subtitle=''):
    doc = Document()
    _style(doc)
    doc.add_heading(title, level=0)
    if subtitle:
        doc.add_paragraph(subtitle)
    total = sum(L['mins'] for L in lessons)
    doc.add_paragraph(f'共 {len(lessons)} 课 / 约 {total} 分钟 · caishang-tutor 生成于 {C.today_str()}')
    for L in lessons:
        add_lesson_to_doc(doc, L)
    return doc


def main():
    ap = argparse.ArgumentParser(description='Word 学习资料生成')
    ap.add_argument('--stage')
    ap.add_argument('--week', type=int)
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--out', default=None)
    ap.add_argument('--workspace', default=None)
    args = ap.parse_args()

    st = C.load_state(args.workspace)
    lessons, title = lessons_for_scope(st, args)
    doc = build_docx(lessons, title)
    out = args.out or os.path.join(C.workspace_dir(args.workspace),
                                   f'{title}.docx'.replace('/', '_'))
    doc.save(out)
    print(f'✅ Word 学习资料已生成：{out}（{len(lessons)} 课）')
    print('请打印或在手机/电脑上离线学习；学完记得 checkin 打卡。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
