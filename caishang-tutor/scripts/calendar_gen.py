# -*- coding: utf-8 -*-
"""学习日历生成：把已确认计划摊到逐日日历——新课 + 单元考试日（复习节点由打卡动态生成）。

用法：python scripts/calendar_gen.py [--workspace DIR] [--out calendar.md]
"""
import argparse

import os
import sys
from datetime import timedelta

sys.dont_write_bytecode = True  # CLI 直跑也不产生 __pycache__（交付禁二进制）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import caishang_common as C  # noqa: E402
C.ensure_utf8_stdout()

WEEKDAY_CN = ['一', '二', '三', '四', '五', '六', '日']


def distribute(plan, duration_days, start_date):
    """按课时分钟数把课程摊到学习日；单元最后一课的次日为考试日。

    规则：① 同一天不跨单元；② 当日时长达到日均预算即收（弹性 1.6 倍防碎片）；
    ③ 每单元结束插入 1 个考试日。返回 days 列表。
    """
    lessons = plan['lessons']
    units = plan['units']
    stage_of, unit_last = {}, {}
    for u in units:
        for k in u['lessons']:
            stage_of[k] = u['stage']
        unit_last[u['lessons'][-1]] = u['stage']

    exam_days_needed = len(units)
    lesson_days_available = duration_days - exam_days_needed
    if lesson_days_available < 1:
        raise ValueError('总天数不足以容纳课程与考试日，请增加天数')

    total_minutes = sum(C.get_lesson(k)['mins'] for k in lessons)
    budget = total_minutes / lesson_days_available  # 每学习日目标分钟

    # 第一遍：贪心装课（不跨单元、当日达标即收）
    packed = []
    i = 0
    while i < len(lessons):
        today_keys, day_minutes, pending_exam = [], 0, None
        while i < len(lessons):
            k = lessons[i]
            m = C.get_lesson(k)['mins']
            if today_keys and stage_of[k] != stage_of[today_keys[0]]:
                break
            if today_keys and day_minutes + m > budget * 1.6:
                break
            today_keys.append(k)
            day_minutes += m
            i += 1
            if k in unit_last:
                pending_exam = unit_last[k]
                break
            if day_minutes >= budget:
                break
        packed.append({'lessons': today_keys, 'exam': None, 'minutes': day_minutes})
        if pending_exam:
            packed.append({'lessons': [], 'exam': pending_exam, 'minutes': 0})

    # 第二遍：把"机动/复习消化日"均匀插入，使日历铺满用户确认的总时长。
    # 约束：机动日不插在考试日紧前（单元最后一课的次日必须就是考试日）。
    extra = max(0, duration_days - len(packed))
    gap_every = len(packed) / (extra + 1) if extra else None
    days, cur, emitted, gaps_used = [], C.parse_date(start_date), 0, 0
    for item in packed:
        if (extra and gaps_used < extra and emitted >= gap_every * (gaps_used + 1)
                and not item['exam']):
            days.append({'date': C.fmt_date(cur), 'lessons': [], 'exam': None,
                         'minutes': 0, 'weekday': cur.weekday(), 'note': '机动/复习消化'})
            cur = cur + timedelta(days=1)
            gaps_used += 1
        days.append({'date': C.fmt_date(cur), 'lessons': item['lessons'], 'exam': item['exam'],
                     'minutes': item['minutes'], 'weekday': cur.weekday()})
        cur = cur + timedelta(days=1)
        emitted += 1
    while gaps_used < extra:  # 尾部兜底（extra 很大时）
        days.append({'date': C.fmt_date(cur), 'lessons': [], 'exam': None,
                     'minutes': 0, 'weekday': cur.weekday(), 'note': '机动/复习消化'})
        cur = cur + timedelta(days=1)
        gaps_used += 1
    return days


def build_calendar(st):
    plan = st['plan']
    if not plan or not plan.get('confirmed'):
        raise SystemExit('计划未确认。先运行 planner.py --confirm --days N。')
    days = distribute(plan, plan['duration_days'], plan['start_date'])
    cal = {'start_date': plan['start_date'], 'duration_days': plan['duration_days'],
           'generated': C.today_str(), 'days': days}
    st['calendar'] = cal
    return cal


def render_calendar_md(cal, plan):
    lines = ['# 🗓️ 投教学习日历', '']
    lines.append(f'- 周期：{cal["start_date"]} 起，共 {cal["duration_days"]} 天')
    lines.append(f'- 课程：{plan["total_lessons"]} 课 / 约 {plan["total_minutes"]} 分钟；'
                 f'考试 {plan["exam_per_unit"]} 场')
    lines.append('- 复习节点：每课学完后按 1/2/4/7/15 天艾宾浩斯间隔自动提醒（见每日简报）')
    lines.append('')
    lines.append('| 日期 | 星期 | 安排 | 时长 |')
    lines.append('|------|------|------|------|')
    for d in cal['days']:
        wd = f'周{WEEKDAY_CN[d["weekday"]]}'
        if d['exam']:
            arrange = f'📝 **{d["exam"]} 单元复习+考试**（5 题）'
            mins = '—'
        elif d.get('note'):
            arrange = f'💤 {d["note"]}'
            mins = '—'
        else:
            titles = []
            for k in d['lessons']:
                L = C.get_lesson(k)
                titles.append(f'{k} {L["file_title"]}（{L["mins"]}min）')
            arrange = '<br>'.join(titles) if titles else '机动/补课'
            mins = f'{d["minutes"]}min'
        lines.append(f'| {d["date"]} | {wd} | {arrange} | {mins} |')
    lines.append('')
    lines.append('> 每天开工看 `daily_brief.py`；学完一课 `checkin.py --lesson <key>` 打卡；'
                 '考试日 `exam.py start --stage <单元>`。')
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser(description='生成逐日学习日历')
    ap.add_argument('--workspace', default=None)
    ap.add_argument('--out', default=None, help='日历 md 输出路径')
    args = ap.parse_args()

    st = C.load_state(args.workspace)
    cal = build_calendar(st)
    C.save_state(st, args.workspace)
    md = render_calendar_md(cal, st['plan'])
    print(md)
    out = args.out or os.path.join(C.workspace_dir(args.workspace), 'calendar.md')
    C.write_text(out, md)
    print(f'\n（日历已存 {out}）')
    print('下一步：python scripts/kbsync.py 配置知识库并同步，或直接 daily_brief.py 开始第一天。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
