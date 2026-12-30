# -*- coding: utf-8 -*-
"""学习监督：给定时任务（agent 用 CronCreate 建立）调用的检查器，输出监督报告与提醒文案。

用法：
  检查     python scripts/supervise.py --check [--as-of 2026-09-05]
  提醒文案 python scripts/supervise.py --check --remind-md remind.md
"""
import argparse

import os
import sys

sys.dont_write_bytecode = True  # CLI 直跑也不产生 __pycache__（交付禁二进制）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import caishang_common as C  # noqa: E402
C.ensure_utf8_stdout()
from daily_brief import overdue_lessons  # noqa: E402


def build_report(st, as_of=None):
    as_of = as_of or C.today_str()
    overdue = overdue_lessons(st, as_of)
    due = C.due_reviews(st, as_of)
    today = C.calendar_day(st, as_of)
    s = st['progress']['streak']
    done = C.completed_count(st)
    planned_total = C.planned_total(st)
    planned = planned_total or 1

    lines = [f'# 🛡️ 学习监督报告（{as_of}）', '']
    lines.append(f'- 进度：{done}/{planned_total} 课（{round(done / planned * 100)}%）')
    lines.append(f'- 连续学习：{C.effective_streak(st, as_of)} 天（最佳 {s.get("best", 0)}）')
    lines.append('')

    if today:
        todo = [k for k in today['lessons'] if k not in st['progress']['completed']]
        exam_pending = today['exam'] and not C.unit_exam_passed(st, today['exam'])
        if todo:
            lines.append(f'**今日应学（{len(todo)} 课）：** ' + '、'.join(
                f'{k} {C.get_lesson(k)["file_title"]}' for k in todo))
        elif exam_pending:
            lines.append(f'**今日是 {today["exam"]} 单元考试日**，尚未通过，请出卷应考。')
        elif today['exam']:
            lines.append(f'今日 {today["exam"]} 考试日已通过 ✅')
        else:
            lines.append('今日新课已全部完成 ✅')
    else:
        lines.append('今日无日历安排。')
    lines.append('')

    if overdue:
        lines.append(f'**⚠️ 逾期未学（{len(overdue)} 课）：**')
        for k, p, late in overdue:
            lines.append(f'- {k}（原定 {p}，逾期 {late} 天）')
        lines.append('')
    else:
        lines.append('无逾期课程 ✅')
        lines.append('')

    if due:
        lines.append(f'**🔁 到期复习（{len(due)} 项）：** ' +
                     '、'.join(f'{k}@{off}天' for k, off, _d in due))
        lines.append('')

    unresolved = [m for m in st['mistakes'] if not m['resolved']]
    if unresolved:
        lines.append(f'**📕 未消解错题：{len(unresolved)} 道**（exam.py wrongbook 查看）')
        lines.append('')

    # ima 新知识待办 + 知识库同步健康度
    from kb_learn import knowledge_stats  # noqa: WPS433
    ks = knowledge_stats(st)
    if ks.get('candidates'):
        lines.append(f'**📥 ima 候选资料 {ks["candidates"]} 条待摄取**'
                     '（kb_learn.py ingest --all，摄取后进每日简报）')
        lines.append('')
    if st.get('kb_targets'):
        last = st.get('last_sync')
        if not last or C.diff_days(as_of, last) >= 7:
            when = '从未同步' if not last else f'上次同步 {last}'
            lines.append(f'**📤 知识库{when}**（kbsync.py sync 把最新计划/成果入库）')
            lines.append('')

    # 判断是否需要预警升级
    max_late = max((late for _k, _p, late in overdue), default=0)
    if max_late >= 7:
        lines.append('> 🚨 **连续逾期 ≥7 天**：建议与教练对话调整计划（减载或延期），避免弃学。')
    elif max_late >= 3:
        lines.append('> ⚠️ 逾期 ≥3 天：建议本周末集中补课一次，先补最早逾期的课。')
    elif C.effective_streak(st, as_of) == 0 and st['progress']['completed']:
        lines.append('> 💪 今天还没打卡，从 10 分钟的一小课开始也是胜利。')
    return '\n'.join(lines), overdue, due


def build_remind_md(report_md, st, as_of):
    p = st.get('profile') or {}
    name = p.get('nickname') or '同学'
    head = [f'> 📣 **投教专员提醒**（{as_of}，发给 {name}）', '']
    return '\n'.join(head) + report_md


def main():
    ap = argparse.ArgumentParser(description='学习监督检查')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--as-of', default=None)
    ap.add_argument('--remind-md', default=None, help='同时输出提醒文案到指定 md')
    ap.add_argument('--workspace', default=None)
    args = ap.parse_args()

    st = C.load_state(args.workspace)
    as_of = args.as_of or C.today_str()
    report, _overdue, _due = build_report(st, as_of)
    print(report)
    if args.remind_md:
        C.write_text(args.remind_md, build_remind_md(report, st, as_of))
        print(f'\n（提醒文案已存 {args.remind_md}，可直接推送给用户）')
    return 0


if __name__ == '__main__':
    sys.exit(main())
