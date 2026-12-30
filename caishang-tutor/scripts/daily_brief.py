# -*- coding: utf-8 -*-
"""每日学习简报：今天的课 + 正文直达 + 视频链接 + 到期复习 + 考试提醒。

v2.2.0 重大改进：新增新用户引导内容
- 老用户（已测评定级 + 已生成日历）：原简报逻辑
- 新用户（无 state.json）：欢迎引导 + 7 步流程说明 + 测评定级入口
- 部分用户（有测评无日历）：引导生成学习计划
- 部分用户（有日历无今日新课）：休整日鼓励 + 复习提醒

用法：python scripts/daily_brief.py [--date 2026-09-01] [--save]
"""
import argparse

import os
import sys

sys.dont_write_bytecode = True  # CLI 直跑也不产生 __pycache__（交付禁二进制）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import caishang_common as C  # noqa: E402
C.ensure_utf8_stdout()
from course_data_video_guide import render_video_md, VIDEO_TIPS  # noqa: E402


# ============================================================================
# v2.2.0: 新用户欢迎引导（state 缺失/不完整时的兜底内容）
# ============================================================================

WELCOME_NEW_USER_MD = '''# 🌅 投教专员 · 首次见面（{day}）

你好呀！我是**投教专员·小满**，你的投资者教育专员。很高兴认识你 😊

## 🎁 我能为你做什么

我用六步闭环法带学一套**原创五阶 50 课**投教体系（每课 10 分钟）：

1. **🎯 测评定级** — 5 道题摸底，定位你的起点（L1-L5）
2. **📅 定制计划** — 选个学习节奏（30/60/90/180 天）
3. **🗓️ 排出日历** — 每天一课，艾宾浩斯 1/2/4/7/15 天复习节点
4. **📖 每日带练** — 早上推今天学什么 + 视频直达 + 防坑提醒
5. **📝 单元考试** — 每单元 5 题，60 分及格 / 80 分优秀
6. **🎓 结业证书** — 五单元全过即可拿证

## 🚀 现在开始（只需 1 分钟）

直接在对话里说「**测测我的投教水平**」或「**开始学习**」，我就在对话里逐题问你，5 道题后给出你的定级结果和定制计划。

## 💡 你也可以这样问我

| 你想问 | 我会回答 |
|---|---|
| 「测测我的投教水平」 | 出 5 道测评题，10 分钟内出定级 |
| 「讲讲基金风险等级，看我适不适合买」 | 讲 R1-R5 风险分级 + 适当性匹配 |
| 「帮我识别这个理财项目是不是骗局」 | 走防骗自查清单 + 必要时报警引导 |
| 「我想投诉 / 被误导购买」 | 维权阶梯：客服→12386→证监局→调解→诉讼 |

## 🛡️ 一句话原则

> **凡稳赚、带单、保本、加群的理财，立即划走。**
> 真正的投教学习不会承诺一夜暴富。

> 📘 **完整能力**：从 `references/` 还能读到 4 篇投教专题（风险等级/指数基金/防骗/维权）。
> 💬 **随时召唤**：早 8:30 我会准时推送今日学习内容（需要你确认建立定时任务）。

> ⚠️ **以上内容为投资者教育与投资者保护科普，不构成投资建议；市场有风险，投资需谨慎。**'''


WELCOME_NO_PLAN_MD = '''# 🌅 投教专员 · 准备开练（{day}）

{nickname}你回来啦！测评结果定级为 **{level_label}** ✅

## 🎯 下一步：定制学习计划

我们已经知道你的起点是 **{level}**，但还需要你确认**学习节奏**才能排出日历。

### 请告诉我你想花多少天学完？

| 总时长 | 适合人群 | 每天大约 |
|---|---|---|
| **30 天** | 突击型，时间紧想快速过一遍 | 2 课 |
| **60 天** | 标准节奏（推荐） | 1 课 |
| **90 天** | 慢节奏，稳扎稳打 | 1 课 + 复习 |
| **180 天** | 极轻松模式 | 1 课（隔日学） |
| 自定义 | 你说了算 | 告诉我天数 |

> 💡 **小满建议**：{advice}

### 怎么回复

直接在对话里说「**60 天**」或「**自定义 45 天**」，我就帮你排日历了。

也可以回复「**生成计划草案**」，我先把详细草案亮给你看再确认。

---

💡 视频学习防坑：凡稳赚、带单、保本、加群，立即划走——这是典型的引流诈骗话术。

> ⚠️ **以上内容为投资者教育与投资者保护科普，不构成投资建议。**'''


ADVICE_BY_LEVEL = {
    1: "L1 是入门，30-60 天足够，不要拖太久——越早建立基础概念，越不容易被坑。",
    2: "L2 已经入门，60 天标准节奏最舒服，每天 10 分钟。",
    3: "L3 进入投资实操，60-90 天，每天 1 课 + 周末复习，效果最好。",
    4: "L4 涉及家庭规划，建议 90-180 天，让概念真正落地到你的家庭账本里。",
    5: "L5 是风险防范和维权，建议 30-60 天快速过，这部分越早学越受益。",
}


def build_welcome_new_user(day):
    """新用户（无 state.json 或 profile=None）：返回完整欢迎引导。"""
    return WELCOME_NEW_USER_MD.format(day=day)


def build_welcome_no_plan(st, day):
    """已有测评但无计划：引导进入计划确认环节。"""
    p = st.get('profile') or {}
    nickname = p.get('nickname') or '同学'
    level = p.get('level', 3)
    level_label = C.LEVEL_LABELS.get(level, f'L{level}')
    advice = ADVICE_BY_LEVEL.get(level, ADVICE_BY_LEVEL[3])
    return WELCOME_NO_PLAN_MD.format(
        day=day, nickname=nickname + '，',
        level=level, level_label=level_label,
        advice=advice,
    )


def build_brief_md(st, day=None):
    """构建每日简报。v2.2.0: 根据 state 完整度分发到不同形态。"""
    day = day or C.today_str()
    p = st.get('profile') or {}

    # v2.2.0: 三种兜底场景
    # 场景 1：全新用户（无 profile）
    if not p:
        return build_welcome_new_user(day)

    # 场景 2：已测评但无计划
    if not st.get('plan') or not st.get('calendar'):
        return build_welcome_no_plan(st, day)

    # 场景 3：正常用户
    return _build_normal_brief(st, day, p)


def _build_normal_brief(st, day, p):
    """原有简报逻辑（提取为独立函数，方便 v2.2.0 复用）。"""
    lines = [f'# 🌅 投教专员 · 每日简报（{day}）', '']
    if p.get('nickname'):
        lines.append(f'{p["nickname"]}，')
    s = st['progress']['streak']
    done_total = C.completed_count(st)
    planned = C.planned_total(st) or 50
    lines.append(f'连续学习 **{C.effective_streak(st, day)}** 天（最佳 {s.get("best", 0)}），'
                 f'总进度 **{done_total}/{planned}** 课。')
    lines.append('')

    d = C.calendar_day(st, day)
    day_lessons = list(d['lessons']) if d else []
    if d is None:
        lines.append('今天日历无安排——休整日，或计划已学完。')
        lines.append('')
        lines.append('💡 **如果你的计划已学完**：恭喜结业！如需重学或补弱项课程，告诉我「**重置计划**」或「**补 L3 课程**」即可。')
        lines.append('')
    else:
        if d['lessons']:
            lines.append('## 📖 今日新课')
            lines.append('')
            for k in d['lessons']:
                L = C.get_lesson(k)
                done = '（已学 ✅）' if k in st['progress']['completed'] else ''
                lines.append(f'### {k} {L["title"]}（{L["mins"]} 分钟）{done}')
                lines.append('')
                lines.append(f'> {L["abstract"]}')
                lines.append('')
                lines.append(L['body'].strip())
                lines.append('')
                lines.append('**核心要点**')
                lines.append('')
                for pt in L['points']:
                    lines.append(f'- {pt}')
                lines.append('')
                video = render_video_md(k)
                if video:
                    lines.append(video)
                    lines.append('')
                lines.append(f'学完打卡：`python scripts/checkin.py --lesson {k}`')
                lines.append('')
        if d['exam']:
            passed = C.unit_exam_passed(st, d['exam'])
            if passed:
                lines.append(f'## 📝 {d["exam"]} 单元考试已通过 ✅')
            else:
                lines.append(f'## 📝 {d["exam"]} 单元复习+考试日')
                lines.append('')
                lines.append('1. 先过错题本与本单元要点')
                lines.append(f'2. 出卷：`python scripts/exam.py start --stage {d["exam"]}`')
                lines.append('3. 60 分及格；未过可复习后 `--retake` 重考')
            lines.append('')
        if d.get('note'):
            lines.append(f'## 💤 {d["note"]}')
            lines.append('今天没有新课，适合补进度或做到期复习。')
            lines.append('')

    # ima 等知识库摄取的拓展资料（与今日课程相关；来源分层，不替代教材）
    try:
        from kb_learn import supplements_for_lessons  # noqa: WPS433
        sup = supplements_for_lessons(st, day_lessons)
        if sup:
            lines.append('## 📚 ima 拓展资料（今日课程相关）')
            lines.append('')
            for k, r in sup:
                src = f'知识库「{r["kb_name"]}」' if r['source'] == 'ima_kb' else '个人笔记'
                lines.append(f'- 【{k}】《{r["title"]}》（{src}）')
                if r.get('digest_md'):
                    for ln in r['digest_md'].splitlines():
                        lines.append('  ' + ln)
            lines.append('')
    except Exception:
        pass  # 拓展资料是可选的，缺失不影响主简报

    due = C.due_reviews(st, day)
    if due:
        lines.append('## 🔁 到期复习（艾宾浩斯）')
        lines.append('')
        for key, off, dd in due:
            lines.append(f'- {key} 第 {off} 天复习（{dd} 到期）：重读要点 + 错题，'
                         f'完成后 `checkin.py --review {key} --offset {off}`')
        lines.append('')

    overdue = overdue_lessons(st, day)
    if overdue:
        lines.append('## ⏰ 逾期补课')
        lines.append('')
        for key, plan_day, late in overdue:
            lines.append(f'- {key} 原定 {plan_day}（已逾期 {late} 天）')
        lines.append('')

    lines.append('---')
    lines.append('💡 视频学习防坑：' + '；'.join((VIDEO_TIPS[0], VIDEO_TIPS[2])))
    lines.append('')
    lines.append('> ⚠️ **以上内容为投资者教育与投资者保护科普，不构成投资建议；市场有风险，投资需谨慎。**')
    return '\n'.join(lines)


def overdue_lessons(st, day):
    """日历已排且日期早于 day、尚未完成的课。"""
    out = []
    for d in (st.get('calendar') or {}).get('days', []):
        for k in d['lessons']:
            if k in st['progress']['completed']:
                continue
            late = C.diff_days(day, d['date'])
            if late > 0:
                out.append((k, d['date'], late))
    return out


def main():
    ap = argparse.ArgumentParser(description='每日学习简报')
    ap.add_argument('--date', default=None)
    ap.add_argument('--save', action='store_true', help='同时存到 workspace/briefs/ 并可同步知识库')
    ap.add_argument('--workspace', default=None)
    args = ap.parse_args()

    st = C.load_state(args.workspace)
    md = build_brief_md(st, args.date)
    print(md)
    if args.save:
        day = args.date or C.today_str()
        out = os.path.join(C.workspace_dir(args.workspace), 'briefs', f'brief_{day}.md')
        C.write_text(out, md)
        print(f'\n（简报已存 {out}）')
    return 0


if __name__ == '__main__':
    sys.exit(main())
