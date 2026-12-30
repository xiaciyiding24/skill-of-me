# -*- coding: utf-8 -*-
"""投教认知测评：5 题 → 判定起始级别（L1-L5）并写入用户画像。

用法：
  交互模式   python scripts/assess.py [--workspace DIR]
  批量模式   python scripts/assess.py --answers A,B,C,D,E [--nickname 小白] [--workspace DIR]
  复测       python scripts/assess.py --retake （覆盖旧画像重新定级）
"""
import argparse

import os
import sys

sys.dont_write_bytecode = True  # CLI 直跑也不产生 __pycache__（交付禁二进制）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import caishang_common as C  # noqa: E402
C.ensure_utf8_stdout()

# 5 道认知测评题：覆盖 现金流感知 / 应急防线 / 工具认知 / 风险与防骗 / 目标规划 五个维度。
# 每题按选项赋 0/1/2 分，总分 0-10 映射起始级别。
ASSESSMENT = [
    dict(
        dim='现金流感知',
        question='Q1 你能说清自己上个月大致花了多少钱、花在哪些类别上吗？',
        options=[
            ('A', '基本说不出，钱不知道花哪儿了', 0),
            ('B', '大概知道一个总数，类别说不清', 1),
            ('C', '有记账，能按类别复盘上月支出结构', 2),
        ],
    ),
    dict(
        dim='应急防线',
        question='Q2 你有专门存放的应急备用金吗？规模是？',
        options=[
            ('A', '没有备用金，或者和日常钱混在一起', 0),
            ('B', '有一些，但不够 3 个月刚性支出', 1),
            ('C', '已备足 3-6 个月刚性支出，隔离存放随取随用', 2),
        ],
    ),
    dict(
        dim='工具认知',
        question='Q3 关于你当前持有的钱（存款/理财/基金等），你能说清它们的底层资产和亏损方式吗？',
        options=[
            ('A', '没接触过任何投资，钱都在活期', 0),
            ('B', '买过理财或基金，但说不清底层投的是什么', 1),
            ('C', '能说清主要持仓的底层资产、费用和可能亏钱的方式', 2),
        ],
    ),
    dict(
        dim='风险与防骗',
        question='Q4 熟人向你推荐一个"稳赚不赔、年化 15%"的项目，你的第一反应是？',
        options=[
            ('A', '有点心动，想跟着投一点', 0),
            ('B', '半信半疑，去问问其他朋友', 1),
            ('C', "直接按骗局处理（收益>10% 准备损失本金，>15% 即骗局）", 2),
        ],
    ),
    dict(
        dim='目标规划',
        question='Q5 你有白纸黑字写下来的财务目标和预算吗？',
        options=[
            ('A', '没有，走一步看一步', 0),
            ('B', '想过，但没写下来', 1),
            ('C', '有书面目标+预算，定期盘点调整', 2),
        ],
    ),
]


def score_answers(letters):
    letters = [x.strip().upper() for x in letters]
    if len(letters) != len(ASSESSMENT):
        raise ValueError(f'需要 {len(ASSESSMENT)} 个答案，收到 {len(letters)} 个')
    total, detail = 0, []
    for q, letter in zip(ASSESSMENT, letters):
        opts = {o[0]: o for o in q['options']}
        if letter not in opts:
            raise ValueError(f'非法选项 {letter}（{q["dim"]} 只允许 {"/".join(opts)}）')
        total += opts[letter][2]
        detail.append({'dim': q['dim'], 'answer': letter, 'score': opts[letter][2]})
    return total, detail


def level_from_score(total):
    if total <= 2:
        return 1
    if total <= 4:
        return 2
    if total <= 6:
        return 3
    if total <= 8:
        return 4
    return 5


def level_comment(level, total):
    comments = {
        1: '地基还没打：先补 L1 金钱观与现金流管理，这是后面一切的地基。',
        2: '有基本意识但工具箱是空的：L2 带你逐个认识存款到保险的每一件工具。',
        3: '认知到位、实践欠账：L3 直接上手开户、费用、定投、估值与配置的实操。',
        4: '单点能力可以，体系与家庭维度待补：L4 聚焦两张表、保险落地、教育养老与行为纪律。',
        5: '基础扎实：L5 专攻防非反诈、信息甄别与维权救济，补上"守住钱"的最后一环。',
    }
    return comments[level]


def build_profile(letters, nickname=None):
    total, detail = score_answers(letters)
    level = level_from_score(total)
    return {
        'created': C.today_str(),
        'nickname': nickname,
        'answers': detail,
        'score': total,
        'max_score': len(ASSESSMENT) * 2,
        'start_level': level,
        'level_label': C.LEVEL_LABELS[level],
        'comment': level_comment(level, total),
    }


def run_interactive(nickname=None):
    print('=== 投教认知测评（5 题，选最符合现状的一项）===\n')
    letters = []
    for q in ASSESSMENT:
        print(f'【{q["dim"]}】{q["question"]}')
        for letter, text, _sc in q['options']:
            print(f'  {letter}. {text}')
        while True:
            a = input('你的选择: ').strip().upper()
            if a in {o[0] for o in q['options']}:
                break
            print('请输入有效选项字母')
        letters.append(a)
        print()
    return letters


def main():
    ap = argparse.ArgumentParser(description='投教认知测评')
    ap.add_argument('--answers', help='批量答案，如 A,B,C,D,E')
    ap.add_argument('--nickname', help='昵称（可选）')
    ap.add_argument('--retake', action='store_true', help='覆盖已有画像重新测评')
    ap.add_argument('--workspace', default=None)
    args = ap.parse_args()

    st = C.load_state(args.workspace)
    if st['profile'] and not args.retake:
        p = st['profile']
        if args.answers:
            print(f'已有画像：{p["level_label"]}（{p["score"]}/{p["max_score"]}，{p["created"]} 测评）。')
            print('重新测评会覆盖旧画像，请加 --retake 确认。')
            return 1
        print(f'已有画像：{p["level_label"]}（{p["score"]}/{p["max_score"]}，{p["created"]} 测评）。')
        print('如需重新测评请加 --retake，或直接进入 planner 制定计划。')
        return 0

    if args.answers:
        letters = args.answers.split(',')
    else:
        letters = run_interactive(args.nickname)

    profile = build_profile(letters, args.nickname)
    st['profile'] = profile
    C.save_state(st, args.workspace)

    print('\n=== 测评结果 ===')
    print(f'得分：{profile["score"]}/{profile["max_score"]}')
    for d in profile['answers']:
        print(f'  {d["dim"]}: 选 {d["answer"]}（{d["score"]} 分）')
    print(f'判定级别：{profile["level_label"]}')
    print(profile['comment'])
    print('\n下一步：python scripts/planner.py 生成学习计划（先给你确认，再排日历）。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
