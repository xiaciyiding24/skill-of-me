# -*- coding: utf-8 -*-
"""学习计划生成：按测评级别生成"起点→L5"学习计划，先出草案给用户确认时长，确认后落库。

用法：
  草案     python scripts/planner.py [--level 3] [--workspace DIR]
  确认     python scripts/planner.py --confirm --days 60 [--start-date 2026-09-01] [--daily-minutes 25]
"""
import argparse

import os
import sys

sys.dont_write_bytecode = True  # CLI 直跑也不产生 __pycache__（交付禁二进制）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import caishang_common as C  # noqa: E402
C.ensure_utf8_stdout()
from course_data___init__ import load_lessons, STAGES, STAGE_CODE  # noqa: E402

# 预设周期（天）——草案里给用户的确认选项
DURATION_PRESETS = [30, 60, 90, 180]


def build_plan(start_level, lessons=None):
    """生成计划草案：units + 顺序课程清单 + 汇总指标。"""
    keys = C.planned_lesson_keys(start_level)
    all_lessons = load_lessons()
    by_key = {L['key']: L for L in all_lessons}
    units = []
    for code, stage, desc in STAGES:
        if code not in C.stages_from(start_level):
            continue
        stage_keys = [k for k in keys if k.split('_')[0].upper() == code]
        mins = sum(by_key[k]['mins'] for k in stage_keys)
        units.append({'stage': code, 'stage_name': stage, 'desc': desc,
                      'lessons': stage_keys, 'count': len(stage_keys), 'minutes': mins})
    total_minutes = sum(u['minutes'] for u in units)
    return {
        'start_level': int(start_level),
        'lessons': keys,
        'units': units,
        'total_lessons': len(keys),
        'total_minutes': total_minutes,
        'exam_per_unit': len(units),
    }


def suggest_days(plan):
    """按每天 20/40 分钟两档给出建议周期（含单元考试日）。"""
    m = plan['total_minutes']
    exam_days = plan['exam_per_unit']
    busy = -(-m // 40) + exam_days     # 每天 40 分钟（强化）
    normal = -(-m // 20) + exam_days   # 每天 20 分钟（标准）
    return {'normal': normal, 'busy': busy}


def render_plan_md(plan, suggestions):
    lines = ['# 📚 投教学习计划（草案，待确认）', '']
    lines.append(f'- 起始级别：{C.LEVEL_LABELS[plan["start_level"]]}（学完直达 L5）')
    lines.append(f'- 课程总量：**{plan["total_lessons"]} 课**，约 **{plan["total_minutes"]} 分钟**')
    lines.append(f'- 单元考试：{plan["exam_per_unit"]} 场（每单元 5 题，60 分及格）')
    lines.append(f'- 建议周期：标准节奏（每天约 20 分钟）约 **{suggestions["normal"]} 天**；'
                 f'强化节奏（每天约 40 分钟）约 **{suggestions["busy"]} 天**')
    lines.append('')
    lines.append('| 单元 | 课程数 | 时长 | 内容 |')
    lines.append('|------|--------|------|------|')
    for u in plan['units']:
        lines.append(f'| {u["stage"]} {u["stage_name"]} | {u["count"]} | {u["minutes"]} 分钟 | {u["desc"]} |')
    lines.append('')
    lines.append('## 请确认学习总时长')
    lines.append('')
    for d in DURATION_PRESETS:
        tag = '（标准节奏附近）' if abs(d - suggestions['normal']) <= 7 else (
              '（强化节奏附近）' if abs(d - suggestions['busy']) <= 7 else '')
        lines.append(f'- **{d} 天** {tag}')
    lines.append('- 或直接告诉教练一个自定义天数（例如 45 天）')
    lines.append('')
    lines.append('> 回复天数后，教练将生成逐日学习日历（含复习节点与考试日），'
                 '并可同步到你的知识库。')
    return '\n'.join(lines)


def confirm_plan(plan, days, start_date, daily_minutes):
    return {
        'confirmed': True,
        'duration_days': int(days),
        'start_date': start_date,
        'daily_minutes': daily_minutes,
        'start_level': plan['start_level'],
        'lessons': plan['lessons'],
        'units': plan['units'],
        'total_lessons': plan['total_lessons'],
        'total_minutes': plan['total_minutes'],
        'exam_per_unit': plan['exam_per_unit'],
        'created': C.today_str(),
    }


def main():
    ap = argparse.ArgumentParser(description='投教学习计划生成')
    ap.add_argument('--level', type=int, choices=range(1, 6), help='起始级别（默认读测评画像）')
    ap.add_argument('--confirm', action='store_true', help='确认计划并保存')
    ap.add_argument('--days', type=int, help='总学习天数')
    ap.add_argument('--start-date', default=None, help='开始日期 YYYY-MM-DD（默认今天）')
    ap.add_argument('--daily-minutes', type=int, default=20, help='每天计划学习分钟数')
    ap.add_argument('--workspace', default=None)
    args = ap.parse_args()

    st = C.load_state(args.workspace)
    level = args.level or (st['profile'] or {}).get('start_level')
    if not level:
        print('未找到测评画像。请先运行 assess.py 测评，或用 --level 指定起始级别。')
        return 1

    plan = build_plan(level)
    suggestions = suggest_days(plan)

    if not args.confirm:
        md = render_plan_md(plan, suggestions)
        print(md)
        out = os.path.join(C.workspace_dir(args.workspace), 'plan_draft.md')
        C.write_text(out, md)
        st['plan_draft'] = plan
        C.save_state(st, args.workspace)
        print(f'\n（草案已存 {out}；确认请回复天数并运行 --confirm --days N）')
        return 0

    if not args.days or args.days < plan['exam_per_unit'] + 1:
        print(f'--days 至少为 {plan["exam_per_unit"] + 1} 天（要容纳考试日）。')
        return 1

    start_date = args.start_date or C.today_str()
    st['plan'] = confirm_plan(plan, args.days, start_date, args.daily_minutes)
    st['plan'].pop('confirmed', None)
    st['plan']['confirmed'] = True
    C.save_state(st, args.workspace)
    print(f'✅ 计划已确认：{st["plan"]["total_lessons"]} 课 / {args.days} 天 / 起 {start_date}。')
    print('下一步：python scripts/calendar_gen.py 生成逐日学习日历。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
