# -*- coding: utf-8 -*-
"""学习报告：进度、正确率、薄弱主题、预计完成日、下一步动作。

用法：python scripts/report.py [--out report.md] [--workspace DIR]
"""
import argparse

import os
import sys

sys.dont_write_bytecode = True  # CLI 直跑也不产生 __pycache__（交付禁二进制）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import caishang_common as C  # noqa: E402
C.ensure_utf8_stdout()
from course_data___init__ import load_lessons  # noqa: E402
from course_data_question_bank import question_index  # noqa: E402


def weak_lessons(st, top=5):
    """按错题次数排出薄弱课程。"""
    count = {}
    for m in st['mistakes']:
        count[m['lesson']] = count.get(m['lesson'], 0) + 1
    ranked = sorted(count.items(), key=lambda x: -x[1])[:top]
    idx = {L['key']: L for L in load_lessons()}
    return [(k, n, idx[k]['title']) for k, n in ranked]


def forecast_end(st):
    """按最近 14 天完成速度预测完成日（无数据则按计划周期口径）。"""
    if not st.get('plan'):
        return None
    completed = st['progress']['completed']
    if not completed:
        return C.add_days(st['plan']['start_date'], st['plan']['duration_days'])
    recent = [rec['date'] for rec in completed.values()
              if C.diff_days(C.today_str(), rec['date']) <= 14]
    rate = len(recent) / 14.0 if recent else 0
    remaining = st['plan']['total_lessons'] - len(completed)
    if remaining <= 0:
        return C.today_str()
    if rate < 0.05:  # 近两周几乎没学，退回计划口径
        return C.add_days(st['plan']['start_date'], st['plan']['duration_days'])
    days_needed = int(-(-remaining // max(rate, 0.07)))  # 至少 0.07 课/天
    return C.add_days(C.today_str(), days_needed)


def build_report_md(st):
    p = st.get('profile') or {}
    done = C.completed_count(st)
    planned = C.planned_total(st)
    exams = st['progress']['exams']
    passed = [e for e in exams if e['passed']]
    wrong_total = len(st['mistakes'])
    unresolved = [m for m in st['mistakes'] if not m['resolved']]

    # 正确率：按考试答题口径（每场题数以记录为准）
    correct_total = sum(e.get('correct', e.get('total', 5) - len(e['wrong'])) for e in exams)
    asked = sum(e.get('total', 5) for e in exams)
    acc = round(correct_total / asked * 100, 1) if asked else None

    lines = ['# 📊 投教学习报告', '', f'生成于 {C.today_str()}']
    if p.get('nickname'):
        lines[1] += f'（{p["nickname"]}）'
    lines.append('')
    lines.append('## 总体')
    lines.append('')
    if planned:
        lines.append(f'- 进度：**{done}/{planned} 课**（{round(done / planned * 100)}%）')
    else:
        lines.append(f'- 已学：{done} 课（计划未生成）')
    s = st['progress']['streak']
    lines.append(f'- 坚持情况：连续 {C.effective_streak(st)} 天，最佳 {s.get("best", 0)} 天')
    if acc is not None:
        lines.append(f'- 考试正确率：**{acc}%**（{len(passed)}/{len(exams)} 场通过）')
    lines.append(f'- 错题：累计 {wrong_total} 道，未消解 {len(unresolved)} 道')
    end = forecast_end(st)
    if end:
        lines.append(f'- 预计完成日：**{end}**')
    lines.append('')

    units_state = []
    if st.get('plan'):
        lines.append('## 单元状态')
        lines.append('')
        lines.append('| 单元 | 已学/总数 | 考试 |')
        lines.append('|------|-----------|------|')
        for u in st['plan']['units']:
            learnt = sum(1 for k in u['lessons'] if k in st['progress']['completed'])
            e = next((x for x in reversed(exams) if x['stage'] == u['stage']), None)
            mark = '—' if not e else (f'{e["score"]} 分 {"✅" if e["passed"] else "❌"}')
            lines.append(f'| {u["stage"]} | {learnt}/{u["count"]} | {mark} |')
        lines.append('')

    weak = weak_lessons(st)
    if weak:
        lines.append('## 薄弱课程（按错题数）')
        lines.append('')
        for k, n, title in weak:
            lines.append(f'- {k} {title}：错 {n} 题 → 重读要点+视频再来一遍')
        lines.append('')

    # ima 等知识库新知识 + 同步健康度
    from kb_learn import knowledge_stats  # noqa: WPS433
    ks = knowledge_stats(st)
    if ks['total']:
        lines.append('## ima 新知识（拓展资料）')
        lines.append('')
        lines.append(f'- 累计摄取 **{ks["ingested"]}** 条（候选待摄取 {ks["candidates"]}，'
                     f'二进制资料 {ks["binary"]}），已复习 {ks["reviewed"]} 条')
        if ks['candidates']:
            lines.append('- ⏳ 有候选未摄取：`python scripts/kb_learn.py ingest --all`')
        lines.append('')
    if st.get('kb_targets'):
        last = st.get('last_sync')
        stale = (not last) or C.diff_days(C.today_str(), last) >= 7
        if stale:
            when = '从未同步过' if not last else f'上次同步 {last}'
            lines.append(f'- 📤 知识库{when}（≥7 天口径），建议：`python scripts/kbsync.py sync`')
            lines.append('')

    lines.append('## 下一步动作')
    lines.append('')
    if unresolved:
        lines.append(f'1. 先消解 {len(unresolved)} 道错题（exam.py wrongbook）')
    due = C.due_reviews(st)
    if due:
        lines.append(f'2. 完成 {len(due)} 项到期复习')
    if planned and done < planned:
        lines.append('3. 学今天的课并打卡（daily_brief.py 看安排）')
    if st.get('certificates'):
        lines.append('4. 🎓 已结业：做年度校准五件事（两张表/再平衡/保单体检/防诈更新/复盘书写）')
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser(description='学习报告')
    ap.add_argument('--out', default=None)
    ap.add_argument('--workspace', default=None)
    args = ap.parse_args()

    st = C.load_state(args.workspace)
    md = build_report_md(st)
    print(md)
    out = args.out or os.path.join(C.workspace_dir(args.workspace), 'report.md')
    C.write_text(out, md)
    print(f'\n（报告已存 {out}，可 kbsync 同步入知识库）')
    return 0


if __name__ == '__main__':
    sys.exit(main())
