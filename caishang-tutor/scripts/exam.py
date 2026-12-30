# -*- coding: utf-8 -*-
"""单元考试与错题本：每单元 5 题定制考试、自动判分、错题入库、结业证书。

用法：
  出卷     python scripts/exam.py start --stage L3 [--count 5] [--retake]
  判分     python scripts/exam.py grade --answers A,B,C,D,A
  历史     python scripts/exam.py history
  错题本   python scripts/exam.py wrongbook
  错题消解 python scripts/exam.py wrongbook --resolve q_l3_02_1,q_l4_06_2
"""
import argparse

import os
import random
import sys

sys.dont_write_bytecode = True  # CLI 直跑也不产生 __pycache__（交付禁二进制）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import caishang_common as C  # noqa: E402
C.ensure_utf8_stdout()
from course_data_question_bank import stage_questions, question_index  # noqa: E402


def eligible_questions(st, stage, retake=False):
    """组卷题池：该单元全部题；优先已学课程，重考时避开上次卷面题。"""
    pool = stage_questions(stage)
    completed = st['progress']['completed']
    # 已学课程的题排前面（考点应该都覆盖到了）
    pool = sorted(pool, key=lambda q: (q['lesson'] not in completed,))
    if retake and st.get('exam_active') and st['exam_active'].get('stage') == stage:
        last = set(st['exam_active']['qids'])
        pool = [q for q in pool if q['id'] not in last] or stage_questions(stage)
    return pool


def make_paper(st, stage, count=5, retake=False, seed=None):
    pool = eligible_questions(st, stage, retake)
    if len(pool) < count:
        raise SystemExit(f'{stage} 题池不足 {count} 题（现有 {len(pool)}）')
    seed = seed if seed is not None else f'{C.today_str()}-{stage}-retake{int(retake)}'
    rng = random.Random(seed)
    paper = rng.sample(pool, count)
    st['exam_active'] = {
        'stage': stage,
        'qids': [q['id'] for q in paper],
        'generated': C.today_str(),
    }
    return paper


def render_paper_md(paper, stage):
    lines = [f'# 📝 {stage} 单元考试（{len(paper)} 题，60 分及格）', '']
    for n, q in enumerate(paper, 1):
        lines.append(f'**{n}. [{q["type"] == "judge" and "判断" or "单选"}] {q["question"]}**')
        for i, opt in enumerate(q['options']):
            lines.append(f'   {chr(65 + i)}. {opt}')
        lines.append('')
    lines.append('---')
    lines.append('答完后运行：`python scripts/exam.py grade --answers "A,B,C,D,A"`（按题序逗号分隔）')
    return '\n'.join(lines)


def grade_paper(st, letters):
    act = st.get('exam_active')
    if not act:
        raise SystemExit('当前没有进行中的试卷，请先 start 出卷。')
    letters = [x.strip().upper() for x in letters.split(',')]
    qidx = question_index()
    if len(letters) != len(act['qids']):
        raise SystemExit(f'需要 {len(act["qids"])} 个答案，收到 {len(letters)} 个')
    correct, wrong = 0, []
    for qid, ans in zip(act['qids'], letters):
        q = qidx[qid]
        if ans == q['answer']:
            correct += 1
        else:
            wrong.append((q, ans))
    score = round(correct / len(act['qids']) * 100, 1)
    passed = score >= C.EXAM_PASS
    attempt = sum(1 for e in st['progress']['exams'] if e['stage'] == act['stage']) + 1
    record = {'stage': act['stage'], 'score': score, 'passed': passed, 'total': len(act['qids']),
              'correct': correct, 'date': C.today_str(),
              'wrong': [q['id'] for q, _ in wrong], 'attempt': attempt}
    st['progress']['exams'].append(record)
    # 错题入库：同一题未消解期间重复答错只合并计数，不堆重复条目
    for q, ans in wrong:
        existing = next((m for m in st['mistakes']
                         if m['qid'] == q['id'] and not m['resolved']), None)
        if existing:
            existing['wrong'] = ans
            existing['date'] = C.today_str()
            existing['attempts'] = existing.get('attempts', 1) + 1
            continue
        st['mistakes'].append({'qid': q['id'], 'lesson': q['lesson'], 'stage': q['stage'],
                               'wrong': ans, 'correct': q['answer'], 'date': C.today_str(),
                               'resolved': False, 'attempts': 1})
    st['exam_active'] = None
    return record, wrong


def render_result_md(record, wrong):
    qidx = question_index()
    lines = ['## 考试结果', '']
    verdict = '✅ 通过' if record['passed'] else '❌ 未通过（60 分及格，可复习后重考）'
    grade = '优秀' if record['score'] >= C.EXAM_GOOD else ('及格' if record['passed'] else '不及格')
    lines.append(f'- {record["stage"]} 单元：**{record["score"]} 分**（{grade}）—— {verdict}')
    if wrong:
        lines.append('')
        lines.append('### 错题解析（已记入错题本）')
        for q, ans in wrong:
            lines.append(f'- **{q["question"]}**')
            lines.append(f'  你选 {ans}，正确答案 **{q["answer"]}**。{q["explain"]}')
    else:
        lines.append('全对，无错题。')
    return '\n'.join(lines)


def maybe_certificate(st):
    """五单元全部及格 → 生成结业证书记录。"""
    if not C.all_units_passed(st):
        return None
    certs = st.setdefault('certificates', [])
    exams = st['progress']['exams']
    # 每单元取及格场次中的最高分，避免通过后刷分重考拉高/重复累加平均分
    best = {}
    for e in exams:
        if e['passed']:
            best[e['stage']] = max(best.get(e['stage'], 0.0), float(e['score']))
    avg = round(sum(best.values()) / max(1, len(best)), 1)
    cert = {'date': C.today_str(), 'avg_score': avg,
            'nickname': (st.get('profile') or {}).get('nickname') or '学员'}
    if not certs:
        certs.append(cert)
    return cert


def render_certificate_md(cert, st):
    p = st.get('profile') or {}
    lines = ['# 🎓 投教五阶课程 结业证书', '',
             f'**{cert["nickname"]}**（{p.get("level_label", "")}起点）',
             '',
             f'已于 {cert["date"]} 完成全部五个单元的课程学习与考试，',
             f'五场单元考试平均分 **{cert["avg_score"]} 分**。',
             '',
             '> 八条随身律：安全优先 / 时间复利 / 配置定命 / 成本意识 / 不懂不投 / 话术警戒 / 程序治心 / 生活为本',
             '',
             '*本证书由 caishang-tutor 投教专员系统颁发*']
    return '\n'.join(lines)


def render_wrongbook_md(st, unresolved_only=True):
    items = [m for m in st['mistakes'] if (not m['resolved'] or not unresolved_only)]
    if not items:
        return '错题本是空的——继续保持！'
    qidx = question_index()
    lines = ['## 📕 错题本', '']
    for m in items:
        q = qidx[m['qid']]
        mark = '' if not m['resolved'] else '（已消解）'
        lines.append(f'- **[{m["stage"]}/{m["lesson"]}] {q["question"]}**{mark}')
        lines.append(f'  正确答案 **{m["correct"]}**（你当时选 {m["wrong"]}，{m["date"]}）。{q["explain"]}')
    lines.append('')
    lines.append('复习后会背了就消解：`python scripts/exam.py wrongbook --resolve qid1,qid2`')
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser(description='单元考试与错题本')
    ap.add_argument('action', choices=['start', 'grade', 'history', 'wrongbook'])
    ap.add_argument('--stage', choices=['L1', 'L2', 'L3', 'L4', 'L5'])
    ap.add_argument('--count', type=int, default=5)
    ap.add_argument('--retake', action='store_true', help='重考（换一套题）')
    ap.add_argument('--answers', help='判分答案，如 A,B,C,D,A')
    ap.add_argument('--resolve', help='错题消解 qid 列表')
    ap.add_argument('--workspace', default=None)
    args = ap.parse_args()

    st = C.load_state(args.workspace)

    if args.action == 'start':
        if not args.stage:
            raise SystemExit('start 需要 --stage L1..L5')
        paper = make_paper(st, args.stage, args.count, args.retake)
        C.save_state(st, args.workspace)
        md = render_paper_md(paper, args.stage)
        print(md)
        out = os.path.join(C.workspace_dir(args.workspace), f'exam_{args.stage}.md')
        C.write_text(out, md)
        print(f'\n（试卷已存 {out}）')
        return 0

    if args.action == 'grade':
        if not args.answers:
            raise SystemExit('grade 需要 --answers A,B,C,D,A')
        record, wrong = grade_paper(st, args.answers)
        cert = maybe_certificate(st)
        C.save_state(st, args.workspace)
        print(render_result_md(record, wrong))
        if cert:
            print()
            print(render_certificate_md(cert, st))
            out = os.path.join(C.workspace_dir(args.workspace), 'certificate.md')
            C.write_text(out, render_certificate_md(cert, st))
            print(f'\n🎉 五单元全部通过！结业证书已存 {out}')
        return 0

    if args.action == 'history':
        exams = st['progress']['exams']
        if not exams:
            print('还没有考试记录。')
            return 0
        print('| 日期 | 单元 | 分数 | 结果 | 第几次 |')
        print('|------|------|------|------|--------|')
        for e in exams:
            print(f'| {e["date"]} | {e["stage"]} | {e["score"]} | {"✅" if e["passed"] else "❌"} | {e["attempt"]} |')
        return 0

    if args.action == 'wrongbook':
        if args.resolve:
            qids = {x.strip() for x in args.resolve.split(',') if x.strip()}
            hit = 0
            for m in st['mistakes']:
                if m['qid'] in qids and not m['resolved']:
                    m['resolved'] = True
                    hit += 1
            C.save_state(st, args.workspace)
            print(f'已消解 {hit} 道错题。')
            return 0
        print(render_wrongbook_md(st))
        return 0


if __name__ == '__main__':
    sys.exit(main())
