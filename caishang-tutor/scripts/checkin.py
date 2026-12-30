# -*- coding: utf-8 -*-
"""学习打卡：学完一课打卡（自动排艾宾浩斯复习节点、更新连续天数）。

用法：
  打卡     python scripts/checkin.py --lesson l3_01 [--minutes 10] [--date 2026-09-02]
  复习打卡 python scripts/checkin.py --review l1_04 [--offset 2]
  待办     python scripts/checkin.py --list
"""
import argparse

import os
import sys

sys.dont_write_bytecode = True  # CLI 直跑也不产生 __pycache__（交付禁二进制）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import caishang_common as C  # noqa: E402
C.ensure_utf8_stdout()
from course_data_question_bank import lesson_questions  # noqa: E402


def checkin_lesson(st, key, minutes=None, day=None):
    L = C.get_lesson(key)
    day = day or C.today_str()
    if key in st['progress']['completed']:
        rec = st['progress']['completed'][key]
        raise SystemExit(f'{key} 已于 {rec["date"]} 打过卡（不重复计）。')
    st['progress']['completed'][key] = {'date': day, 'minutes': minutes or L['mins']}
    C.update_streak(st, day)
    reviews = [C.add_days(day, off) for off in C.REVIEW_OFFSETS]
    return L, reviews


def checkin_review(st, key, offset, day=None):
    day = day or C.today_str()
    if key not in st['progress']['completed']:
        raise SystemExit(f'{key} 尚未打卡学习，请先学完再复习。')
    if offset not in C.REVIEW_OFFSETS:
        raise SystemExit(f'非法复习节点 {offset}，只支持 {"/".join(map(str, C.REVIEW_OFFSETS))} 天')
    mark = f'{key}@{offset}'
    if mark in st['progress']['reviews_done']:
        raise SystemExit(f'{mark} 已复习过。')
    st['progress']['reviews_done'][mark] = day
    C.update_streak(st, day)


def render_list(st, day=None):
    day = day or C.today_str()
    d = C.calendar_day(st, day)
    lines = [f'### {day} 待办', '']
    if d:
        if d['lessons']:
            lines.append('**今日新课：**')
            for k in d['lessons']:
                L = C.get_lesson(k)
                done = '✅' if k in st['progress']['completed'] else '⬜'
                lines.append(f'- {done} {k} {L["title"]}（{L["mins"]}min）')
        if d['exam']:
            passed = C.unit_exam_passed(st, d['exam'])
            lines.append(f'- {"✅" if passed else "📝"} {d["exam"]} 单元复习+考试'
                         f'（exam.py start --stage {d["exam"]}）')
        if d.get('note'):
            lines.append(f'- 💤 {d["note"]}')
    else:
        lines.append('- 日历中今天没有安排（休整或计划已完成）。')
    due = C.due_reviews(st, day)
    if due:
        lines.append('')
        lines.append('**到期复习：**')
        for key, off, dd in due:
            lines.append(f'- 🔁 {key} 第 {off} 天复习（{dd} 到期）')
    wrong_open = [m for m in st['mistakes'] if not m['resolved']]
    if wrong_open:
        lines.append('')
        lines.append(f'**错题本：** {len(wrong_open)} 道未消解（exam.py wrongbook）')
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser(description='学习打卡')
    ap.add_argument('--lesson')
    ap.add_argument('--minutes', type=int)
    ap.add_argument('--review', help='复习打卡的课程 key')
    ap.add_argument('--offset', type=int, choices=C.REVIEW_OFFSETS, help='第几天复习节点')
    ap.add_argument('--date', help='补打卡日期 YYYY-MM-DD')
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--workspace', default=None)
    args = ap.parse_args()

    st = C.load_state(args.workspace)

    if args.list or not (args.lesson or args.review):
        print(render_list(st, args.date))
        return 0

    if args.lesson:
        L, reviews = checkin_lesson(st, args.lesson, args.minutes, args.date)
        C.save_state(st, args.workspace)
        s = st['progress']['streak']
        print(f'✅ 已打卡：{args.lesson} {L["title"]}（连续学习 {s["current"]} 天，最佳 {s["best"]}）')
        print(f'🔁 复习节点已排：{" / ".join(reviews)}')
        qs = lesson_questions(args.lesson)
        if qs:
            print(f'✏️ 课后自测 {len(qs)} 题已就绪（见知识库课程页或 word_export.py）')
        return 0

    if args.review:
        if not args.offset:
            raise SystemExit('--review 需要 --offset（1/2/4/7/15）')
        checkin_review(st, args.review, args.offset, args.date)
        C.save_state(st, args.workspace)
        print(f'✅ 复习打卡完成：{args.review}@{args.offset} 天')
        return 0


if __name__ == '__main__':
    sys.exit(main())
