#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fund-exam-coach 命令行入口。

设计约定（改这个文件前先读）：

1. **每个命令先算出结构化结果，再决定怎么打印。** `do_*()` 返回
   `{"ok", "summary", "lines", "data"}`，`main()` 负责打印，`mcp_server.py`
   直接调 `do_*()`。这样 MCP 那条路不经过 stdout，不会因为谁多印一行而把
   JSON-RPC 协议帧搅坏。
2. **答卡题按卷面序号作答**（`1=B 2=AC`），也接受完整题号。考生面对的是一串
   S2-C15-Q007 这种长编号，序号才是人能口述的东西。
3. **不藏失败。** 题量不足、日期算坏、时间不够，都用 `warn` 行说清楚，
   而不是返回一个看起来正常的数字。

    py -3.14 cli.py roles 我在银行卖基金
    py -3.14 cli.py plan --role sales_public --start 2026-10-15 --exam 2026-12-25 --minutes 90
    py -3.14 cli.py today --docx
    py -3.14 cli.py quiz S2-C15 --size 10
    py -3.14 cli.py submit A20261015... "1=B 2=AC"
    py -3.14 cli.py status
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import documents, kbdocs, kbexport, planner, progress, quiz    # noqa: E402
from core import grading, render, review, roles, store                 # noqa: E402
from core import drills as drills_mod                                   # noqa: E402
from core.model import Curriculum, ContentError                        # noqa: E402

SUBJECTS = ("S1", "S2", "S3")
SKILL_VERSION = "1.4.0"      # SKILL.md frontmatter 与 mcp_server 都读这里，避免版本链断裂


# ------------------------------------------------------------------ 基础设施

def curriculum() -> Curriculum:
    return Curriculum.load(ROOT, strict=False)


def result(ok=True, summary="", lines=None, data=None, warns=None) -> dict:
    out = {"ok": bool(ok), "summary": summary, "lines": list(lines or []),
           "data": data or {}}
    if warns:
        out["warns"] = list(warns)
    return out


def _load_state(name: str, default=None):
    return store.read_json(store.state_path(name), default=default)


def _profile_from_plan() -> dict:
    return (_load_state("plan.json", default={}) or {}).get("profile") or {}


def _fmt_minutes(n) -> str:
    n = int(n or 0)
    return f"{n} 分钟" if n < 90 else f"{n} 分钟（约 {round(n / 60, 1)} 小时）"


def _norm_date(raw: str, sample_flag: str = "--date 2026-10-20"):
    """把用户写的日期规范化成 date，认不出来就返回一条能照着改的提示。

    store.parse_date 解析失败返回 None，调用处直接 .isoformat() 会炸成
    AttributeError：用户看到的是一坨 traceback，而不是"这个日期我不认识"。
    """
    if not raw:
        return store.today(), None
    d = store.parse_date(raw)
    if d is None:
        return None, result(ok=False, summary=f"日期无法解析：{raw!r}",
                            lines=[f"认的写法：2026-10-20、2026/10/20、20261020、2026年10月20日。"
                                   f"示例：cli.py {sample_flag}"])
    return d, None


def _check_subjects(subjects):
    """科目码写错时拦下来。

    `--subjects S9` 一路走到 chapters_of() 只会得到空列表，材料层于是生成
    一份"覆盖 0 章"的空手册，用户以为技能坏了。报错要带能改的样本。
    """
    bad = [s for s in (subjects or []) if s not in SUBJECTS]
    if bad:
        return result(ok=False, summary=f"科目码不认识：{'、'.join(bad)}",
                      lines=[f"只有 {'、'.join(SUBJECTS)} 三科。示例：--subjects S1,S2"])
    return None


def _load_attempt(attempt_id: str):
    """返回 (答卷, None) 或 (None, 错误结果)。

    quiz.load_attempt 是抛 QuizError 而不是返回 None，所以老代码里的
    `if att is None` 三支全是死分支：卷号打错时用户只看到"未预期错误"，
    丢了"去看 history"这条出路。
    """
    try:
        return quiz.load_attempt(attempt_id), None
    except quiz.QuizError:
        return None, result(ok=False, summary=f"找不到卷号 {attempt_id}",
                            lines=["`cli.py history` 看最近的卷号；卷号形如 A20261013-……"])


def _parse_picks(paper: dict, tokens: str) -> dict:
    """把 `1=B 2=AC` 或 `S2-C15-Q001=B` 解析成 {question_id: "B"}。

    序号按卷面顺序（1 起）。写错序号就报错，不要静默丢掉一题——丢题会
    让"未作答"统计失真，用户以为做了其实没做。
    """
    answers = {}
    if not tokens:
        return answers
    order = [q["id"] for q in paper["questions"]]
    by_tail = {}
    for qid in order:
        tail = qid.split("-Q")[-1]
        by_tail.setdefault(tail, []).append(qid)
    import re
    for tok in re.split(r"[,;、\s]+", tokens.strip()):
        if not tok:
            continue
        if "=" not in tok:
            raise SystemExit(f"答案格式应为 序号=选项，收到 {tok!r}")
        key, raw = tok.split("=", 1)
        key, raw = key.strip(), raw.strip()
        if not key:
            raise SystemExit(f"{tok!r} 缺序号：答案格式是 序号=选项")
        if not raw:
            # 留空的 = 段以前会被收进去当"已作答"，统计里的未作答数就失真了。
            # ∅ 是合法的"这题我空着"标记，判空要在去掉 ∅ 之前做。
            raise SystemExit(f"{tok!r} 的选项是空的：不答就把这一段整段删掉，别留空等号")
        val = raw.upper().replace("∅", "")
        if key.isdigit():
            idx = int(key)
            if not 1 <= idx <= len(order):
                raise SystemExit(f"序号 {idx} 超出本卷范围 1-{len(order)}")
            qid = order[idx - 1]
        elif key in order:
            qid = key
        elif len(by_tail.get(key, [])) == 1:
            qid = by_tail[key][0]
        else:
            raise SystemExit(f"认不出题号 {key!r}：既不是序号也不是完整题号，"
                             f"也不是唯一后缀")
        if qid in answers:
            raise SystemExit(f"同一题 {qid} 被作答了两次（{tok!r} 与前面某段指向同一题）："
                             f"删掉其中一段再交卷")
        if not set(val) <= set("ABCDEFGHIJ"):
            raise SystemExit(f"题 {qid} 的作答 {val!r} 不是选项字母")
        answers[qid] = val
    return answers


# ------------------------------------------------------------------ 问答与画像


def _subject_counts(st: dict) -> list:
    out = []
    for code, s in (st.get("subjects") or {}).items():
        out.append(f"  · {code} {s.get('name', '')}：{s.get('chapters')} 章 / "
                   f"{s.get('outline_kps')} 考点 / {s.get('questions')} 题")
    return out


def do_intro() -> dict:
    cur = curriculum()
    st = cur.stats()
    lines = ["要定四件事，才能把计划排准：",
             "1. 岗位方向（决定考哪几科）；2. 开始日期与考试日期；"
             "3. 每天能投入多少分钟、一周学几天；4. 是否已经有考过的科目或认定资格。",
             ""]
    lines.append("可选岗位（`cli.py roles <你的自述>` 可以按描述自动匹配）：")
    for r in roles.roles(cur):
        lines.append(f"  · {r['code']:<18} {r.get('name', '')}　科目 "
                     f"{'、'.join(r.get('subjects', []) or [])}")
    lines += ["", "报考与认定自查要先问清这几项（`cli.py check --facts '{\"事实\": true}'`）："]
    for q in roles.eligibility_questions(cur):
        lines.append(f"  · {q.get('fact', '')}　{q.get('ask', '')}")
    lines += ["", f"内容体量（{st.get('outline_version', '')}）："]
    lines += _subject_counts(st)
    lines.append(f"  合计 {st.get('chapters')} 章 / {st.get('outline_kps_total')} 条官方考点 / "
                 f"{st.get('explained_kps_total')} 条已讲解 / {st.get('questions_total')} 题；"
                 f"结构问题 {st.get('issues', 0)} 条。")
    lines.append("提醒：协会不公布真题、题库与样题，本技能题目全部是按大纲自主命题的练习材料，"
                 "讲解默认 needs-verify（未与教材逐条核对）。")
    if kbdocs.corpus_root().is_dir():
        lines.append("想直接问考点：`cli.py kb-search \"关键词\"` 找出该读哪一节，"
                     "`cli.py kb-read S2-15.1.a` 取整条讲解；"
                     "包内 knowledge_base/ 是这些考点的读物形态，也可以直接打开看。")
    else:
        lines.append("本包的 knowledge_base/（考点读物）尚未生成：跑 `cli.py kb-build` 生成后即可 "
                     "kb-search / kb-read，或直接打开 md 阅读。")
    return result(ok=True, summary="首次使用：先确认岗位与时间，再 plan",
                  lines=lines, data=st)


def _chapter_title(cur, ch_id: str) -> str:
    ch = cur.chapters.get(ch_id)
    return f"{ch_id} {ch.title}" if ch else ch_id


def do_roles(text: str = None) -> dict:
    cur = curriculum()
    if text:
        hits = roles.match_role(cur, text)
        if not hits:
            return result(ok=False, summary=f"自述没命中任何岗位：{text!r}",
                          lines=["把岗位、单位类型、日常做的事说全一点再试；"
                                 "或直接 `cli.py roles` 看全部可选岗位。"],
                          data={"candidates": [r["code"] for r in roles.roles(cur)]})
        lines = []
        for h in hits:
            sp = roles.subject_plan(cur, h["code"])
            lines.append(f"  {h['code']:<18} {h.get('name', '')}　"
                         f"科目 {'、'.join(sp.get('subjects') or h.get('subjects') or [])}"
                         f"　命中词 {'、'.join(h.get('matched') or [])}")
            detail = {d["code"]: d for d in (sp.get("subject_detail") or [])}
            for code in (sp.get("subjects") or []):
                d = detail.get(code) or {}
                lines.append(f"      {code} {d.get('name', '')}："
                             f"{d.get('chapters')} 章 {d.get('questions')} 题")
            for f in (sp.get("focus_modules") or [])[:4]:
                lines.append(f"      侧重章节：{_chapter_title(cur, f)}")
            if sp.get("why"):
                lines.append(f"      依据：{sp['why']}")
            if sp.get("confirm_required"):
                lines.append("      注意：科目组合与免考以协会当次公告为准，这里只是按规则初判。")
        return result(summary=f"命中 {len(hits)} 个岗位，首位 {hits[0]['code']}",
                      lines=lines, data={"hits": hits,
                                         "subject_plan": roles.subject_plan(cur, hits[0]["code"])})
    rows = []
    lines = []
    for r in roles.roles(cur):
        sp = roles.subject_plan(cur, r["code"])
        rows.append({"role": r["code"], "name": r.get("name", ""),
                     "subjects": sp.get("subjects", []),
                     "focus": [_chapter_title(cur, f) for f in (sp.get("focus_modules") or [])],
                     "keywords": r.get("keywords", []),
                     "typical_duties": r.get("typical_duties", []),
                     "role_specific_regulations": r.get("role_specific_regulations", []),
                     "why": r.get("why", ""), "basis": r.get("basis", ""),
                     "confidence": r.get("confidence", ""),
                     "ok": sp.get("ok", False)})
        lines.append(f"  {r['code']:<18} {r.get('name', '')}　科目 "
                     f"{'、'.join(sp.get('subjects') or [])}　"
                     f"关键词 {'、'.join((r.get('keywords') or [])[:6])}")
    lines += ["", "说清岗位和要做的事，`cli.py roles 我在银行网点做理财经理` 会自动匹配。"]
    return result(summary=f"{len(rows)} 个岗位画像", lines=lines, data={"roles": rows})


def do_check(facts: dict) -> dict:
    cur = curriculum()
    ex = roles.exemption_check(cur, facts)
    lines = ["已提交的事实：" + (json.dumps(ex.get("facts") or {}, ensure_ascii=False)
                             if ex.get("facts") else "（空——先答下面这些）")]
    if not ex.get("facts"):
        lines.append("  用 --facts 传入，例如："
                     "--facts '{\"full_time_bachelor_or_above\": true}'")
        for q in roles.eligibility_questions(cur):
            lines.append(f"    · {q.get('fact')}　{q.get('ask')}")
    lines += ["", "认定规则逐条判定："]
    for r in ex.get("results", []):
        mark = "满足" if r.get("satisfied") else "不满足"
        if r.get("self_declared"):
            mark += "（自述）"
        lines.append(f"  [{mark}] {r.get('id', '')} {r.get('name', '')}　"
                     f"豁免 {'、'.join(r.get('exempts') or [])}")
        for reason in r.get("reasons") or []:
            lines.append(f"        {reason}")
        lines.append(f"        依据：{r.get('basis', '')}　可信度 {r.get('confidence', '')}")
    if ex.get("exemptions_claimed"):
        lines.append("")
        for e in ex["exemptions_claimed"]:
            lines.append(f"  ◆ 可主张认定：{e.get('rule', '')} → 豁免 "
                         f"{'、'.join(e.get('exempts') or [])}")
    lines += ["", ex.get("warning", "")]
    return result(summary=f"认定自查：满足 {len(ex.get('exemptions_claimed', []))} 条豁免规则",
                  lines=lines, data=ex)


def do_plan(role: str, subjects, start, exam, minutes, opts) -> dict:
    cur = curriculum()
    opts = dict(opts or {})
    mocks = opts.get("mocks_per_subject", 2)
    if not isinstance(mocks, int) or isinstance(mocks, bool) or mocks < 1:
        return result(ok=False, summary=f"每科模考场次必须是 ≥1 的整数，收到 {mocks!r}",
                      lines=["示例：cli.py plan --role sales_public --mocks 3"])
    sp = roles.subject_plan(cur, role) if role else None
    if role and not sp.get("ok"):
        cand = [c.get("code") for c in (sp.get("candidates") or [])]
        return result(ok=False, summary=f"认不出岗位 {role}：{sp.get('error', '')}",
                      lines=["可用岗位：" + "、".join(cand)], data=sp)
    subs = list(subjects or (sp or {}).get("subjects") or [])
    if not subs:
        return result(ok=False, summary="没定科目：--subjects S1,S2 或先 --role 选岗位")
    profile = roles.make_profile(role or "custom", subs, start, exam, minutes,
                                 facts=opts.get("facts") or {}, notes=opts.get("notes", ""))
    plan = planner.build_plan(cur, profile, opts)
    s = planner.summarize(plan)
    lines = [f"科目：{'、'.join(subs)}　窗口：{s['window']['start']} → "
             f"{s['window']['exam']}（{s['window']['calendar_days']} 天，"
             f"{s['study_days']} 个学习日，每周 {s['window']['days_per_week']} 天）",
             f"阶段：{'、'.join(f'{k} {v} 天' for k, v in (plan.get('phases') or {}).items())}",
             f"任务：精读 {s['study_tasks']} 段 / 章末测 {s['chapter_quizzes']} 场 / "
             f"全真模考 {s['mocks']} 场，合计 {_fmt_minutes(s['total_planned_minutes'])}",
             f"时间够不够：{'够' if plan.get('feasible') else '不够——见下方警示'}"]
    for w in plan.get("warnings", []):
        lines.append(f"  ⚠ [{w.get('level', 'warn')}] {w['message']}")
    for c in plan.get("checkpoints", []):
        lines.append(f"  ◆ 里程碑 {c.get('date') or '—'}　{c.get('name', '')}："
                     f"{c.get('rule', '')}")
    lines += ["", "下一步：`cli.py today` 看当天任务；`cli.py today --docx` 出可打印日课单。"]
    return result(summary=f"计划已生成并存到 {store.state_path('plan.json')}",
                  lines=lines, data=plan)


def do_today(on_date: str = None, as_fmt: str = None) -> dict:
    cur = curriculum()
    plan = _load_state("plan.json", default={})
    if not plan.get("days"):
        return result(ok=False, summary="还没有计划，先跑 cli.py plan")
    day_date, err = _norm_date(on_date, "today --date 2026-10-20")
    if err:
        return err
    iso = day_date.isoformat()
    day = planner.find_day(plan, iso)
    if day is None:
        upcoming = sorted(d["date"] for d in plan["days"] if d["date"] >= iso)
        near = sorted(d["date"] for d in plan["days"])
        lines = [f"计划范围 {near[0]} ~ {near[-1]}，学习日 {len(near)} 天。"]
        lines.append(f"  {iso} 不是学习日（休息日不排任务）。"
                     + (f"最近的学习日是 {upcoming[0]}。" if upcoming
                        else "这一天之后计划已经走完。"))
        lines.append("  看全部学习日：cli.py days；换日期：cli.py today --date 2026-10-20")
        return result(ok=False, summary=f"{iso} 不在计划里（休息日或计划外）", lines=lines)
    resolved = planner.resolve_day(day, cur)
    prof = plan.get("profile") or {}
    lines = [f"{resolved['date']}（周{resolved['weekday']}）　{resolved['phase']}　"
             f"距考试 {resolved.get('remaining_days')} 天　"
             f"计划 {_fmt_minutes(resolved.get('minutes', 0))}"]
    for i, t in enumerate(resolved["tasks"], 1):
        label = planner.TYPE_LABEL.get(t["type"], t["type"])
        title = t.get("title") or t.get("note") or ""
        lines.append(f"  {i}. [{label}] {title}　{_fmt_minutes(t.get('minutes', 0))}"
                     + (f"　→ {t.get('chapter')}" if t.get("chapter") else ""))
        if t["type"] == "study" and t.get("chapter"):
            lines.append(f"       学习完标记：cli.py study {t['chapter']}")
        elif t["type"] == "chapter_quiz" and t.get("chapter"):
            lines.append(f"       做题：cli.py quiz {t['chapter']} --size {t.get('size', 10)}")
        elif t["type"] in ("mock",) and t.get("subject"):
            lines.append(f"       模考：cli.py mock {t['subject']}")
        elif t["type"] == "error_clear":
            lines.append("       错题：cli.py review --due")
        elif t["type"] == "mixed_quiz" and t.get("questions"):
            lines.append(f"       混合测 {len(t['questions'])} 题："
                         f"cli.py quiz --ids {','.join(t['questions'][:3])}…")
        elif t.get("status") == "skipped":
            lines.append(f"       （{t.get('note', '')}）")
    # 当天背景信息：错题到期 + 可考性一行 + 计算速练建议（不改变任务本身）
    from core import review as review_mod, grading as grading_mod
    err_s = review_mod.summary(prof.get("subjects") or None)
    if err_s["total"]:
        lines.append(f"  ◆ 错题：待复习 {err_s['open']} 题，今日到期 {err_s['due_today']} 题"
                     f"（cli.py review --due / --retest）")
    rd = grading_mod.readiness(cur, prof.get("subjects") or list(SUBJECTS), plan or None)
    lines.append(f"  ◆ 可考性：[{rd.get('level')}] {rd.get('verdict')}")
    lines.append("  ◆ 速练：cli.py drills（10 题参数化计算训练，数字每次不同）")
    out = {"summary": lines[0], "lines": lines[1:], "data": resolved}
    if as_fmt:
        path = documents.day_sheet(cur, resolved, fmt=as_fmt,
                                   subjects=prof.get("subjects"))
        out["data"]["document"] = path
        out["lines"].append(f"  已生成日课单：{path}")
    return result(**out)


def do_days(phase: str = None, limit: int = 20) -> dict:
    plan = _load_state("plan.json", default={})
    if not plan.get("days"):
        return result(ok=False, summary="还没有计划，先跑 cli.py plan")
    days = [d for d in plan["days"] if not phase or d["phase"] == phase]
    lines = []
    for d in days[:limit]:
        tasks = "；".join((t.get("title") or t.get("note") or t["type"])[:18]
                          for t in d["tasks"] if t["type"] != "rest") or "休整"
        lines.append(f"  {d['date']} 周{d['weekday']} [{d['phase'][:4]}] "
                     f"{_fmt_minutes(d['minutes']):<10} {tasks[:70]}")
    return result(summary=f"{len(days)} 个学习日（显示前 {min(limit, len(days))} 天）",
                  lines=lines, data={"days": days[:limit]})


# ------------------------------------------------------------------ 学习与测试


def do_study(chapter_id: str, on_date: str = None) -> dict:
    cur = curriculum()
    ch = cur.chapters.get(chapter_id)
    if ch is None:
        return result(ok=False, summary=f"章节不存在：{chapter_id}",
                      lines=[f"形如 S2-C15。可先 `cli.py days` 或看手册章节列表。"])
    day, err = _norm_date(on_date, "study S1-C05 --date 2026-10-20")
    if err:
        return err
    entry = progress.mark_studied(ch.id, kp_ids=[k.uid for k in ch.knowledge_points],
                                  on_date=day)
    cov = progress.coverage(cur, [ch.subject])
    return result(summary=f"{ch.subject} 第 {ch.number} 章「{ch.title}」已标记学完",
                  lines=[f"  本章 {ch.kp_count} 条考点（掌握 {ch.mastery_count} 条），"
                         f"建议 {ch.est_minutes} 分钟",
                         f"  状态：{entry['status']}｜学习日期 {len(entry['studied_dates'])} 天",
                         f"  {ch.subject} 覆盖：{cov['chapters_studied']}/{cov['chapters_total']} 章",
                         "", f"  章末测：cli.py quiz {ch.id}（题库 {len(cur.questions_of(chapter=ch.id))} 题可用）"],
                  data={"chapter": ch.id, "entry": entry, "coverage": cov})


def _print_paper(paper: dict, cur) -> list:
    lines = []
    for i, q in enumerate(paper["questions"], 1):
        if q.get("material"):
            lines.append(f"      材料：{q['material']}")
        lines.append(f"  {i}. ({q.get('type_label', q['type'])}) {q['stem']}")
        for k, v in sorted(q["options"].items()):
            lines.append(f"      {k}．{v}")
        if q.get("hint"):
            lines.append(f"      〔{q['hint']}〕")
    return lines


def do_quiz(chapter_id: str = None, size: int = None, kp: str = None,
            ids: str = None, subjects=None) -> dict:
    cur = curriculum()
    if ids:
        paper = quiz.build_from_ids(cur, [x.strip() for x in ids.split(",") if x.strip()])
        head = f"指定题目 {paper['size']} 题"
    elif kp:
        paper = quiz._pool(cur, kp_uid=kp)
        if not paper:
            return result(ok=False, summary=f"考点 {kp} 没有可用题目")
        paper = quiz.build_from_ids(cur, [q.id for q in paper][:size or 5], kind="kp")
        head = f"考点 {kp} 专项 {paper['size']} 题"
    elif chapter_id:
        paper = quiz.build_chapter_quiz(cur, chapter_id, size=size)
        head = f"{cur.chapters[paper['chapter']].title} 章末测"
    else:
        paper = quiz.build_mixed_quiz(cur, subjects=subjects, size=size or 15)
        head = "跨章混合测"
    view = quiz.view(paper)
    quiz.start(paper)
    lines = [f"卷号：{view['id']}　{view['size']} 题　"
             f"覆盖章节：{len({q['chapter'] for q in view['questions']})} 个"]
    lines += _print_paper(view, cur)
    lines += ["", f"作答后交卷：cli.py submit {view['id']} \"1=B 2=AC\"",
              "（不确定的题可以不给该题答案，会按未作答统计）"]
    return result(summary=head, lines=lines,
                  data={"attempt_id": view["id"], "paper": view,
                        "untrusted": sum(1 for v in paper["confidence_by_question"].values()
                                         if v != "textbook-aligned")})


def do_mock(subject: str, size: int = None) -> dict:
    cur = curriculum()
    if subject not in SUBJECTS:
        return result(ok=False, summary=f"科目应为 S1/S2/S3，收到 {subject!r}")
    paper = quiz.build_mock(cur, subject, size=size)
    meta = paper["meta"]
    view = quiz.view(paper)
    quiz.start(paper)
    # 题型口径来自配置（meta.question_types），不在这里重写一遍官方口径
    types = str(meta.get("question_types") or "官方卷面单选题型").split("；")[0]
    lines = [f"卷号：{view['id']}　{meta['actual_questions']} 题"
             f"（官方卷面 {meta.get('official_questions') or meta['actual_questions']} 题）　"
             f"{meta.get('duration_minutes') or '?'} 分钟　"
             f"合格 {meta.get('pass_score', '?')} 分",
             f"覆盖 {len(meta['chapters_covered'])} 章；题型：{types}"]
    if meta.get("short_by"):
        lines.append(f"  ⚠ 比官方卷面少 {meta['short_by']} 题：缩卷分数与全卷不可比，"
                     f"交卷后不会给你过线结论")
    if meta.get("note"):
        lines.append(f"  说明：{meta['note']}")
    lines.append("")
    lines += _print_paper(view, cur)
    lines += ["", f"交卷：cli.py submit {view['id']} \"1=A 2=B …\""]
    return result(summary=f"{subject} 全真模考已出卷", lines=lines,
                  data={"attempt_id": view["id"], "meta": meta, "paper": view})


def do_drills(kind: str = None, size: int = 10, subjects=None,
              list_only: bool = False) -> dict:
    """参数化计算训练卷：随机数出题、判分同正式卷、错题不入错题本。

    `--list` 列训练器清单并校验锚点；无参数时出一张 10 题混合训练卷。
    """
    cur = curriculum()
    if list_only:
        problems = drills_mod.validate_registry(cur)
        lines = ["  每个训练器锚定一条官方考点（公式取自包内真值讲解），数字随机生成："]
        for d in drills_mod.DRILLS:
            lines.append(f"  · {d['id']:<18} {d['name']}　{d['hint']}")
        if problems:
            lines += ["", "  ⚠ 锚点问题：" + "；".join(problems)]
        return result(ok=not problems,
                      summary=f"{len(drills_mod.DRILLS)} 个计算训练器"
                              + (f"，{len(problems)} 个锚点问题" if problems else ""),
                      lines=lines,
                      data={"drills": drills_mod.drill_ids(), "problems": problems})
    try:
        paper = drills_mod.build_drill_paper(cur, kinds=_split(kind),
                                             subjects=_split(subjects), size=size)
    except drills_mod.DrillError as exc:
        return result(ok=False, summary=f"出不了训练卷：{exc}",
                      lines=["  `cli.py drills --list` 看可用训练器；"
                             "--kind 逗号分隔训练器 id，--subjects 限定科目"])
    view = quiz.view(paper)
    quiz.start(paper)
    lines = [f"卷号：{view['id']}　{view['size']} 题（参数化生成，每次数字不同）"]
    lines += _print_paper(view, cur)
    lines += ["", f"作答后交卷：cli.py submit {view['id']} \"1=B 2=AC\"",
              "（判分与正式卷同一条管线；训练题不入错题本，逐步解答在 cli.py report 里看）"]
    return result(summary=f"计算训练卷已出卷（{view['size']} 题）", lines=lines,
                  data={"attempt_id": view["id"], "paper": view})


def do_submit(attempt_id: str, tokens: str, seconds: int = None) -> dict:
    att, err = _load_attempt(attempt_id)
    if err:
        return err
    if att.get("status") == "submitted":
        return result(ok=False, summary=f"{attempt_id} 已经交过卷了",
                      lines=[f"上次得分 {att.get('score')}，重复交卷不会覆盖记录。"])
    answers = _parse_picks(att, tokens)
    attempt = quiz.submit(att, answers, seconds)
    cur = curriculum()
    card = grading.report_card(attempt, cur)
    # 只有官方卷面才有合格线可印。章末测/专项的 pass_line 是 None，
    # 直接写进 f-string 会变成"（合格线 None）"，用户会以为线没设。
    line = f"得分 {attempt.get('score')} / 100"
    if attempt.get("pass_line") is not None:
        line += f"（合格线 {attempt.get('pass_line')}）"
    lines = [f"{line}　"
             f"答对 {attempt.get('correct')}/{attempt.get('total')}　"
             f"未作答 {attempt.get('blank')}　判定：{card['pass_label']}"]
    if attempt.get("passed") is False:
        lines.append(f"  差 {abs(attempt.get('margin') or 0):.1f} 分")
    for c in card.get("caveats", []):
        lines.append(f"  ⚠ {c}")
    if card.get("time_advice"):
        lines.append(f"  配速：{card['time_advice']}")
    for dim, key in (("按题型", "by_type"), ("按章节", "by_chapter")):
        rows = card.get(key) or []
        if rows:
            lines.append(f"  {dim}：" + "、".join(
                f"{r.get('label', r.get('key'))} {round(r.get('accuracy', 0) * 100)}%"
                for r in rows[:6]))
    weak = card.get("weak_points") or []      # 只含丢分考点，全对时这行不出现
    if weak:
        lines.append("  最弱考点：" + "、".join(
            f"{w.get('key')}（{w.get('correct')}/{w.get('total')}）" for w in weak[:5]))
    lines.append("")
    lines.append(f"  下一步：{card.get('next_action', '')}")
    lines.append(f"  错题已入本：cli.py errors（复习：cli.py review --due）")
    lines.append(f"  成绩单：cli.py report {attempt_id} --docx")
    return result(summary=f"已判分：{attempt.get('score')} 分", lines=lines,
                  data={"attempt_id": attempt_id, "card": card,
                        "score": attempt.get("score"), "passed": attempt.get("passed"),
                        "wrong": [w["question_id"] for w in grading.wrong_items(attempt, cur)]})


def do_report(attempt_id: str, fmt: str = None) -> dict:
    cur = curriculum()
    att, err = _load_attempt(attempt_id)
    if err:
        return err
    if att.get("status") != "submitted":
        return result(ok=False, summary=f"{attempt_id} 还没交卷")
    card = grading.report_card(att, cur)
    lines = [f"{card.get('kind_label')}　{card.get('score')} 分　"
             f"答对 {card.get('correct')}/{card.get('total')}　空 {card.get('blank')}",
             f"判定：{card['pass_label']}"
             f"　用时 {card.get('elapsed_minutes') or '未记录'} 分钟"]
    for c in card.get("caveats", []):
        lines.append(f"  ⚠ {c}")
    for w in grading.wrong_items(att, cur):
        lines.append(f"  ✗ {w['question_id']}　你答 {''.join(w.get('answered_display') or []) or '未作答'}"
                     f" → 正确 {''.join(w.get('correct_answer_display', []))}")
        lines.append(f"      {w.get('stem', '')[:70]}")
        lines.append(f"      解析：{(w.get('analysis') or '')[:120]}")
        if w.get("kp_ids"):
            lines.append(f"      考点：{'、'.join(w['kp_ids'])}")
    data = {"card": card, "wrong": grading.wrong_items(att, cur)}
    if fmt:
        path = documents.report_doc(cur, att, fmt=fmt)
        data["document"] = path
        lines.append(f"  已生成：{path}")
    return result(summary=f"成绩单：{card.get('score')} 分，错题 {len(data['wrong'])} 题",
                  lines=lines, data=data)


def do_history(limit: int = 10) -> dict:
    rows = quiz.recent(limit=limit)
    if not rows:
        return result(summary="还没有作答记录", lines=["`cli.py quiz S2-C15` 来一场章末测。"])
    lines = []
    for a in rows:
        # recent() 给的是 size（题数），老代码取 total 永远是 '?'。
        # 缩卷模考要在这张表里看得出来，否则历史列表里两行 70 分看起来等价。
        mark = ("" if a.get("score_comparable", True) or a.get("kind") != "mock"
                else f"（缩卷，缺 {a.get('short_by')} 题，分数不可比）")
        lines.append(f"  {a.get('id')}　{a.get('kind', ''):<8} {a.get('subject') or a.get('chapter') or '':<8}"
                     f"　{a.get('date')}　{a.get('status')}　"
                     f"得分 {a.get('score', '—')}／{a.get('size') or '?'} 题{mark}")
    return result(summary=f"最近 {len(rows)} 次作答", lines=lines, data={"attempts": rows})


# ------------------------------------------------------------------ 错题闭环


def do_errors(subject: str = None, limit: int = 30) -> dict:
    cur = curriculum()
    subjects = [subject] if subject else None
    s = review.summary(subjects)
    lines = [f"错题本：{s['total']} 题　待复习 {s['open']}　今日到期 {s['due_today']}　"
             f"已掌握 {s['cleared']}　反复错(≥3) {s['repeat_offenders']}"]
    if s.get("by_chapter"):
        lines.append("  章节分布：" + "、".join(
            f"{(cur.chapters.get(c) or '').title if cur.chapters.get(c) else c}×{n}"
            for c, n in list(s["by_chapter"].items())[:8]))
    entries = [e for e in review.all_entries(limit=limit)
               if not subjects or e.get("subject") in set(subjects)]
    for e in entries[:limit]:
        lines.append(f"  {e['question_id']}　错 {e.get('wrong_count', 1)} 次　"
                     f"下次 {e.get('next_review', '')}　[{review.STATUS_LABEL.get(e.get('status'), e.get('status'))}]"
                     + (f"　错因:{'、'.join(e.get('error_tags') or [])}" if e.get("error_tags") else "")
                     + (f"　批注：{e['note']}" if e.get("note") else ""))
    lines += ["", "  出题重练：cli.py review --retest；"
                  "批注：cli.py annotate <题号> --note \"看漏了'除权日'\""]
    return result(summary=f"错题 {s['total']} 题", lines=lines, data={"summary": s, "entries": entries})


def do_review(mode: str, subject: str = None, limit: int = 20, size: int = None) -> dict:
    cur = curriculum()
    subjects = [subject] if subject else None
    if mode == "upcoming":
        rows = review.upcoming(days=14, subjects=subjects)
        lines = [f"  {r['date']}：{r['count']} 题到期" for r in rows[:14]]
        return result(summary="未来 14 天复习负荷", lines=lines or ["  暂无排期"], data={"rows": rows})
    if mode == "retest":
        try:
            paper = review.build_error_retest(cur, limit=size or limit, subjects=subjects)
        except quiz.QuizError as exc:
            s = review.summary(subjects)
            return result(ok=False, summary=f"出不了错题重练卷：{exc}",
                          lines=[f"  错题本：共 {s['total']} 题，待复习 {s['open']}，"
                                 f"已掌握 {s['cleared']}",
                                 "  已掌握的题按 1/2/4/7/15/30 天间隔排期，重练只抽待复习的。",
                                 "  先做几套章节测或模考：cli.py quiz S2-C15"],
                          data={"summary": s})
        view = quiz.view(paper)
        quiz.start(paper)
        lines = [f"卷号：{view['id']}　{view['size']} 题"]
        if paper["meta"].get("note"):
            lines.append(f"  说明：{paper['meta']['note']}")
        lines += _print_paper(view, cur)
        lines.append(f"  交卷：cli.py submit {view['id']} \"1=B …\"")
        return result(summary=f"错题重练已出卷（{view['size']} 题）", lines=lines,
                      data={"attempt_id": view["id"], "paper": view})
    items = review.due_review(limit=limit, subjects=subjects)
    if not items:
        s = review.summary(subjects)
        return result(summary="今天没有到期错题",
                      lines=[f"  待复习 {s['open']} 题，最早到期 "
                             f"{min((e.get('next_review') or '9999') for e in review.all_entries()) if s['open'] else '—'}",
                             "  想提前练：cli.py review --retest"])
    lines = [f"今日到期 {len(items)} 题："]
    for e in items[:limit]:
        q = cur.questions.get(e["question_id"])
        lines.append(f"  {e['question_id']}　错 {e.get('wrong_count', 1)} 次　"
                     f"{(q.stem[:48] + '…') if q else '（题已不在库）'}")
    lines.append("  重练出题：cli.py review --retest")
    return result(summary=f"今日到期错题 {len(items)} 题", lines=lines, data={"items": items})


def do_annotate(qid: str, note: str = None, status: str = None, tag: str = None) -> dict:
    # review.annotate 的返回契约是 {"ok": bool, "error"/"entry"}，不是 None。
    # 按 None 判断等于所有失败都当成功报，用户以为批注写进去了其实没有。
    res = review.annotate(qid, note=note, status=status, tag=tag)
    if not res.get("ok"):
        return result(ok=False, summary=res.get("error") or f"{qid} 批注未生效",
                      lines=["`cli.py errors` 纠错题本里的题号（题号要对得上才改得动）；"
                             "错因标签可选：" + "、".join(review.ERROR_TAGS)])
    entry = res["entry"]
    return result(summary=f"{qid} 已更新",
                  lines=[f"  批注：{entry.get('note', '')}",
                         f"  错因：{'、'.join(entry.get('error_tags') or []) or '（未打标签）'}",
                         f"  状态：{review.STATUS_LABEL.get(entry.get('status'), entry.get('status'))}"
                         f"　下次复习：{entry.get('next_review', '')}"],
                  data=entry)


def do_status() -> dict:
    cur = curriculum()
    plan = _load_state("plan.json", default={})
    subs = (plan.get("profile") or {}).get("subjects") or list(SUBJECTS)
    cov = progress.coverage(cur, subs)
    err = review.summary(subs)
    rd = grading.readiness(cur, subs, plan or None)
    lines = [f"科目：{'、'.join(subs)}　画像："
             f"{(plan.get('profile') or {}).get('role', '未设')}　"
             f"窗口 {(plan.get('window') or {}).get('start', '—')} → "
             f"{(plan.get('window') or {}).get('exam', '—')}"
             f"（剩 {rd.get('remaining_days')} 天）" if plan else "还没有计划（cli.py plan 生成）",
             f"覆盖：{cov['chapters_studied']}/{cov['chapters_total']} 章、"
             f"考点 {cov['kp_touched']}/{cov['kp_total']}　"
             f"已掌握 {cov.get('chapters_mastered', 0)} 章",
             f"作答：{len(progress.attempts())} 次，其中模考 "
             f"{len([a for a in progress.attempts(kind='mock')])} 次",
             f"错题：{err['total']} 题（待复习 {err['open']}、今日到期 {err['due_today']}、"
             f"已掌握 {err['cleared']}）",
             f"可考性：[{rd.get('level')}] {rd.get('verdict')}"]
    bad = progress.damaged_attempts()
    if bad:
        # 半截 JSON 会被时间线跳过，但"跳过"必须说出来，否则统计凭空少几次作答
        lines.insert(1, f"  ⚠ 有 {len(bad)} 个答卷文件读不出来"
                        f"（{'、'.join(bad[:3])}{'…' if len(bad) > 3 else ''}），"
                        f"这些记录已从统计里跳过。确认没用的话删掉，要留档就移出去。")
    # 逐科样本数要说得出口：三科共用一个均分时，用户看不出哪一科其实没考过
    rows = rd.get("subjects") or []
    if rows:
        lines.append("  各科模考：" + "、".join(
            f"{r['subject']} "
            f"{'—' if r['mock_average_recent'] is None else r['mock_average_recent']} 分"
            f"（{r['mock_runs']} 次，其中全卷 {r['full_paper_runs']} 次）" for r in rows))
    if rd.get("subjects_shrunk_only"):
        lines.append(f"  只有缩卷样本：{'、'.join(rd['subjects_shrunk_only'])}"
                     f"——这些科目的分数不与官方 100 题卷面比较")
    weak = progress.weak_chapters(cur, subs)
    if weak:
        lines.append("  最薄弱章节：" + "、".join(
            f"{w['title']}（{round(w['accuracy'] * 100)}%）" for w in weak[:5]))
    t = grading.trend(limit=10)
    if t:
        lines.append("  近期分数：" + " → ".join(
            f"{r.get('score', '—')}" for r in t[-8:]))
    return result(summary=rd.get("verdict", ""), lines=lines,
                  data={"coverage": cov, "errorbook": err, "readiness": rd, "weak": weak})


# ------------------------------------------------------------------ 看板与日历


def do_dashboard() -> dict:
    """学习看板：一张 PNG（趋势/模考/覆盖/错题/错因/负荷）+ 文本摘要。"""
    from core import dashboard as dashboard_mod
    cur = curriculum()
    data = dashboard_mod.build_data(cur)
    lines = [f"科目：{'、'.join(data['subjects'])}　"
             f"覆盖 {data['coverage']['chapters_studied']}/{data['coverage']['chapters_total']} 章｜"
             f"错题 {data['errorbook']['total']} 题（待复习 {data['errorbook']['open']}）｜"
             f"今日到期 {data['due_today']} 题",
             f"可考性：[{data['readiness']['level']}] {data['readiness']['verdict']}"]
    try:
        path = dashboard_mod.render_png(data, store.output_dir() / "dashboard.png")
    except dashboard_mod.RenderError as exc:
        lines.append(f"  ⚠ {exc}")
        return result(ok=False, summary="看板数据已算好，但 PNG 渲染失败",
                      lines=lines, data=data)
    lines.append(f"  已生成看板：{path}")
    lines.append("  （分数趋势不含训练卷；各面板口径见 SKILL.md 的 dashboard 说明）")
    return result(summary="学习看板已生成", lines=lines, data={**data, "document": path})


def do_ics(weeks: int = 26, out: str = None) -> dict:
    """学习日历导出：计划+模考+错题复习到期 → 手机日历可导入的 .ics。"""
    from core import calendar as calendar_mod
    cur = curriculum()
    plan = _load_state("plan.json", default={})
    if not plan.get("days"):
        return result(ok=False, summary="还没有计划，先跑 cli.py plan",
                      lines=["日历事件取自计划与错题本；先 plan 再导日历。"])
    path = out or str(store.output_dir() / "study-calendar.ics")
    try:
        text = calendar_mod.build_ics(plan, cur, weeks=weeks, path=path)
    except Exception as exc:                                    # noqa: BLE001
        return result(ok=False, summary=f"日历导出失败：{type(exc).__name__}: {exc}")
    events = text.count("BEGIN:VEVENT")
    import os
    lines = [f"  已生成日历：{path}　{events} 个事件（学习日/模考/错题复习"
             + ("" if not plan.get("profile", {}).get("exam_date") else "/考试日") + "）",
             "  导入：手机日历 App → 添加日历/导入文件（iOS 直接打开 .ics；",
             "  Android 用 Google 日历网页版或本地日历 App 导入；",
             "  Outlook：文件 → 打开和导出 → 导入导出）。"]
    return result(summary=f"学习日历已导出（{events} 个事件）", lines=lines,
                  data={"path": path, "events": events,
                        "bytes": os.path.getsize(path) if os.path.exists(path) else 0})


# ------------------------------------------------------------------ 材料与知识库


DOCS = ("handbook", "cram", "plan", "day", "paper", "errorbook", "report")
KB_TARGETS = ("obsidian", "dify", "ima", "anki")
PAPER_KINDS = ("chapter", "mixed", "special", "mock")

def do_docs(kind: str, target: str = None, subjects=None, fmt: str = "docx",
            size: int = None, with_answers: bool = False, date_: str = None,
            attempt_id: str = None, paper: str = "chapter",
            include_cleared: bool = False, include_retired: bool = False) -> dict:
    cur = curriculum()
    err = _check_subjects(subjects)
    if err:
        return err
    # 格式与卷种先在这儿拦下来：documents 层抛 ValueError 对命令行是"未预期错误"，
    # 对 MCP 是一条异常，都不如一句能照着改的 ok=False。
    if str(fmt or "docx").strip().lower().lstrip(".") not in documents.FMT_ALIASES:
        return result(ok=False, summary=f"未知输出格式 {fmt!r}",
                      lines=["可选 md / html / docx，别名 markdown、word 也认。"])
    if kind == "paper" and paper not in PAPER_KINDS:
        return result(ok=False, summary=f"未知练习卷类型 {paper!r}",
                      lines=[f"可选：{'、'.join(PAPER_KINDS)}"])
    if kind not in DOCS:
        # MCP 那边没有 argparse 的 choices 兜着，陌生 kind 会让 path 根本没被赋值
        return result(ok=False, summary=f"未知材料类型 {kind!r}，可选：{'、'.join(DOCS)}",
                      lines=["kind 是位置参数，例如 cli.py docs errorbook。"])
    if (include_cleared or include_retired) and kind != "errorbook":
        return result(ok=False, summary="--include-cleared / --include-retired 只作用于错题本",
                      lines=[f"当前要出的是 {kind}。错题本写法：cli.py docs errorbook --include-cleared"])
    if kind == "handbook":
        if target and target not in cur.chapters:
            # 写错的章节号以前会被静默丢掉，于是"出一章"变成"出整本三科"
            return result(ok=False, summary=f"章节不存在：{target}",
                          lines=["形如 S2-C15。不带 --target 就是整本手册。"])
        path = documents.handbook(cur, subjects=subjects,
                                  chapters=[target] if target else None, fmt=fmt)
    elif kind == "cram":
        path = documents.cram_cards(cur, subjects=subjects, fmt=fmt)
    elif kind == "plan":
        plan = _load_state("plan.json", default={})
        if not plan.get("days"):
            return result(ok=False, summary="没有计划，先 cli.py plan")
        path = documents.plan_overview(plan, curriculum=cur, fmt=fmt)
    elif kind == "day":
        plan = _load_state("plan.json", default={})
        if not plan.get("days"):
            return result(ok=False, summary="没有计划，先 cli.py plan")
        day_date, err = _norm_date(date_, "docs day --date 2026-10-20")
        if err:
            return err
        iso = day_date.isoformat()
        day = planner.find_day(plan, iso)
        if day is None:
            return result(ok=False, summary=f"{iso} 不在计划里",
                          lines=["休息日不排任务；`cli.py days` 看全部学习日。"])
        path = documents.day_sheet(cur, planner.resolve_day(day, cur), fmt=fmt,
                                   subjects=(plan.get("profile") or {}).get("subjects"))
    elif kind == "errorbook":
        path = documents.error_book(cur, subjects=subjects, fmt=fmt,
                                    include_cleared=include_cleared,
                                    include_retired=include_retired)
    elif kind == "report":
        if not attempt_id:
            return result(ok=False, summary="docs report 需要卷号",
                          lines=["示例：cli.py docs report A20261013……（`cli.py history` 查）"])
        att, err = _load_attempt(attempt_id)
        if err:
            return err
        if att.get("status") != "submitted":
            return result(ok=False, summary=f"{attempt_id} 还没交卷",
                          lines=["成绩单只出已交卷的卷；先 `cli.py submit`。"])
        path = documents.report_doc(cur, att, fmt=fmt)
    elif kind == "paper":
        # target 的含义跟着 --paper 变：章号 / 科目码 / 专项题型；mixed 不需要 target
        path = documents.practice_paper(cur, kind=paper,
                                        target=None if paper == "mixed" else target,
                                        subjects=subjects, size=size,
                                        with_answers=with_answers, fmt=fmt)
    else:
        return result(ok=False, summary=f"未知材料类型 {kind!r}，"
                                        f"可选：{'、'.join(DOCS)}")
    p = Path(path)
    return result(summary=f"已生成 {p.name}",
                  lines=[f"  路径：{path}", f"  大小：{p.stat().st_size:,} 字节",
                         "  打印建议：Word/PDF 直接打印；HTML 用浏览器打印（已带分页样式）。"],
                  data={"path": path, "bytes": p.stat().st_size})


def do_kb(targets=("obsidian", "dify", "ima"), subjects=None) -> dict:
    cur = curriculum()
    err = _check_subjects(subjects)
    if err:
        return err
    bad = [t for t in targets if t not in KB_TARGETS]
    if bad:
        return result(ok=False, summary=f"不认识导出目标：{'、'.join(bad)}",
                      lines=[f"可选：{'、'.join(KB_TARGETS)}"])
    r = kbexport.export_all(cur, subjects=subjects, targets=targets)
    lines, failed = [], []
    for t in targets:
        v = r.get(t) or {}
        if v.get("error"):
            failed.append(t)
            lines.append(f"  ✗ {t}：{v['error']}")
            continue
        if t == "obsidian":
            lines.append(f"  ◆ Obsidian vault：{v['vault']}　{v['kp_notes']} 考点页 / "
                         f"{v['chapter_notes']} 章节页 / {v['error_notes']} 错题页")
            lines.append("    Obsidian 里“打开文件夹作为仓库”指向该目录即可看图谱。")
        elif t == "dify":
            lines.append(f"  ◆ Dify 导入包：{v['dir']}　{v['documents']} 个章节文档 / "
                         f"{v['error_documents']} 个错题文档")
            lines.append("    分段用 `## ` 分隔（一条考点一块），说明见 _导入说明.md。")
        elif t == "ima":
            lines.append(f"  ◆ ima 导入包：{v['dir']}　{v['files']} 个平铺 .md")
            lines.append("    ima 没有开放上传接口，需在客户端知识库页面手动把这些 .md 拖进去。")
        elif t == "anki":
            lines.append(f"  ◆ Anki 卡组：{v['dir']}　{v['cards']} 张卡 / {len(v['files'])} 个文件")
            lines.append("    Anki/AnkiDroid → 文件→导入 .txt（分隔符 Tab）；说明见 _导入说明.txt。")
    lines += ["", "  导出内容全部标 needs-verify；错题页带下次复习日期，随复习状态更新。"]
    # 全失败还回 ok:true，调用方（和模型）会以为已经导好了；部分失败也要说出来
    if failed and len(failed) == len(targets):
        return result(ok=False, summary=f"导出全部失败：{'、'.join(failed)}", lines=lines, data=r)
    if failed:
        return result(ok=False, summary=f"部分导出失败：{'、'.join(failed)}",
                      lines=["  成功的那部分已经落盘，失败的看上面原因。"], data=r)
    return result(summary=f"知识库已导出（{'、'.join(targets)}）", lines=lines, data=r)


def do_kb_build(check: bool = False) -> dict:
    """生成/校验包内 knowledge_base/ 语料。

    `--check` 只报不同步不改文件，是发布前的门禁；不带就是真写盘。
    语料是生成物，所以这两条路都不该让用户手工维护 md。
    """
    cur = curriculum()
    if check:
        problems = kbdocs.corpus_problems(cur)
        if problems:
            return result(ok=False, summary=f"本地知识库与真值不同步：{len(problems)} 项",
                          lines=[f"  · {p}" for p in problems[:15]]
                          + ["", "  跑 `py -3.14 cli.py kb-build` 重新生成（改了 knowledge/ 之后必须重跑）。"],
                          data={"problems": problems})
        exp = kbdocs.expected_files(cur)
        return result(summary="本地知识库与 knowledge/ 真值一致",
                      lines=[f"  ✓ {len(exp) - 2} 个章文件 + 索引 + README，共 "
                             f"{sum(len(v.encode('utf-8')) for v in exp.values()):,} 字节，"
                             f"覆盖 {len(cur.all_kps())} 条官方考点"],
                      data={"files": len(exp), "kps": len(cur.all_kps())})
    r = kbdocs.write_corpus(cur)
    lines = [f"  ◆ 语料目录：{r['dir']}",
             f"  ◆ 文件：{r['files']} 个（章文件 {r['chapters']} 个 + 索引 + README），"
             f"共 {r['bytes']:,} 字节",
             f"  ◆ 覆盖官方考点：{r['kps']} 条（一条考点一小节）",
             f"  ◆ 本次写盘：{r['created']} 个文件"
             + (f"，清理孤儿文件 {len(r['removed'])} 个：{'、'.join(r['removed'][:5])}"
                if r["removed"] else "")]
    lines += ["", "  语料是生成物：改了 knowledge/ 或 config/outline_ 就重跑本命令，"
                  "直接编辑 md 会被 scripts/check_content.py --all 判为不同步。"]
    return result(summary=f"本地知识库已生成（{r['files']} 个文件 / {r['kps']} 条考点）",
                  lines=lines, data=r)


def do_kb_search(query: str, subject: str = None, chapter: str = None,
                 level: str = None, top: int = 8) -> dict:
    try:
        r = kbdocs.search(query, subject=subject, chapter=chapter, level=level,
                          top=top, cur=curriculum())
    except kbdocs.KbError as exc:
        return result(ok=False, summary=f"检索没有执行：{exc}",
                      lines=["  示例：cli.py kb-search \"侧袋机制\" --subject S2 --top 5"])
    hits = r["hits"]
    if not hits:
        return result(ok=False, summary=f"没找到与「{r['query']}」相关的考点",
                      lines=["  换个说法再试：大纲用语通常是「…的概念/特点/相关规定」，"
                             "把修饰词去掉只留核心术语命中率更高；"
                             "也可以先翻 knowledge_base/00_索引.md 按章定位"],
                      data=r)
    lines = []
    for i, h in enumerate(hits, 1):
        lines.append(f"  {i}. {h['uid']}〔{h['level']}〕{h['title']}")
        lines.append(f"     {h['subject']} 第 {h['chapter'].split('-C')[1]} 章 {h['chapter_title']}"
                     f"｜相关练习 {h['questions']} 题｜匹配分 {h['score']}")
        if h["snippet"]:
            lines.append(f"     摘要：{h['snippet']}")
        lines.append(f"     读它：{h['file']} → `{h['anchor']}`")
    warns = []
    if hits and hits[0]["score"] < kbdocs.LOW_SCORE_HINT:
        warns.append("本次最高匹配分偏低，检索词可能不在大纲表述里；"
                     "结论前先打开索引确认这条考点到底存不存在。")
    if any(h["confidence"] != "textbook-aligned" for h in hits):
        lines += ["", "  命中条目的讲解均为技能自撰（needs-verify），考点编号与能力等级取自大纲；"
                      "引用时带编号，别当成教材原话。"]
    return result(summary=f"检索「{r['query']}」：{len(hits)} 条命中"
                          f"（共 {r['matched']} 条相关，全库 {r['scanned']} 条）",
                  lines=lines, data=r, warns=warns or None)


def do_kb_read(uid: str) -> dict:
    try:
        r = kbdocs.point_text(uid, cur=curriculum())
    except kbdocs.KbError as exc:
        return result(ok=False, summary=f"读不到这条考点：{exc}",
                      lines=["  示例：cli.py kb-read S2-15.1.a"])
    lines = [f"  位置：{r['file']} → `{r['anchor']}`",
             f"  本章共 {r['sibling_kps']} 条考点，挂靠本考点的练习 {r['questions']} 题；"
             f"讲解置信度 {r['confidence']}（考点编号与能力等级取自大纲，讲解为技能自撰）", ""]
    lines += r["markdown"].splitlines()
    return result(summary=f"{r['uid']}〔{r['level']}〕{r['title']}", lines=lines, data=r)


def do_content() -> dict:
    cur = curriculum()
    st = cur.stats()
    corpus = kbdocs.corpus_problems(cur)
    lines = [f"大纲：{st.get('outline_version', '')}"]
    lines += _subject_counts(st)
    nv = sum((s.get("needs_verify_items") or 0) for s in (st.get("subjects") or {}).values())
    lines.append(f"  合计：{st.get('chapters')} 章 / 官方考点 {st.get('outline_kps_total')} / "
                 f"已讲解 {st.get('explained_kps_total')} / 题 {st.get('questions_total')}")
    lines.append(f"  未逐条核对教材的条目 {nv} 条（全部标 needs-verify，使用时请回指大纲编号）")
    if corpus:
        lines.append(f"  本地知识库 knowledge_base/：{len(corpus)} 项与真值不同步")
        for c in corpus[:6]:
            lines.append(f"    ⚠ {c}")
        lines.append("    修法是跑 `py -3.14 cli.py kb-build` 重新生成，别手改 md。")
    else:
        lines.append("  本地知识库 knowledge_base/：与真值一致（可直接 kb-search / 翻 00_索引.md）")
    lines.append(f"  结构问题 {st.get('issues', 0) + len(corpus)} 条")
    for i in (st.get("issue_sample") or [])[:10]:
        lines.append(f"    ⚠ {i}")
    issues = (st.get("issues") or 0) + len(corpus)
    return result(ok=not issues,
                  summary="内容体检：" + ("无结构问题" if not issues else f"{issues} 条问题"),
                  lines=lines, data={**st, "corpus_problems": corpus,
                                     "corpus_ok": not corpus})


def do_where() -> dict:
    d = store.data_dir()
    lines = [f"  技能包：{ROOT}", f"  状态目录：{d}"
             f"（环境变量 {store.DATA_DIR_ENV} 可改到包外）",
             f"  计划：{store.state_path('plan.json')}",
             f"  错题本：{store.state_path('errorbook.json')}",
             f"  作答记录：{store.state_path('attempts')}",
             f"  生成材料：{store.output_dir()}",
             f"  用户导入题目：{d / 'imported_questions'}（JSON，装载时校验并入题库）",
             f"  用户导入考点：{d / 'imported_knowledge'}（JSON，按 chapter+uid 叠加讲解）",
             f"  包内本地知识库：{kbdocs.corpus_root()}（生成物，读物形态；真值在 knowledge/）"]
    return result(summary=f"数据目录 {d}", lines=lines,
                  data={"root": str(ROOT), "data": str(d), "outputs": str(store.output_dir()),
                        "kb_corpus": str(kbdocs.corpus_root())})


# ------------------------------------------------------------------ CLI


def build_parser() -> argparse.ArgumentParser:
    # --json 挂在顶层时，`cli.py plan --role x --json` 会报 unrecognized arguments：
    # 子命令后面只会解析子解析器的参数。所以两边都注册一次。
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="输出机器可读 JSON")

    ap = argparse.ArgumentParser(description="基金从业考试学习教练", parents=[common])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, *args, **kw):
        return sub.add_parser(name, parents=[common], *args, **kw)

    add("intro", help="首次使用：问什么、能干什么")
    p = add("roles", help="岗位→科目（可传自述文本自动匹配）")
    p.add_argument("text", nargs="*")
    p = add("check", help="报考与认定自查")
    p.add_argument("--facts", default="{}", help='JSON，如 {"passed_S1": true}')
    p = add("plan", help="生成逐日学习计划与测试计划")
    p.add_argument("--role", default=None)
    p.add_argument("--subjects", default=None, help="如 S1,S2")
    p.add_argument("--start", required=True)
    p.add_argument("--exam", default=None)
    p.add_argument("--minutes", type=int, default=90)
    p.add_argument("--days-per-week", type=int, default=6)
    p.add_argument("--mocks", type=int, default=2, help="每科模考场次")
    p.add_argument("--quiz-min", type=int, default=5)
    p.add_argument("--quiz-max", type=int, default=20)
    p.add_argument("--notes", default="")
    p = add("today", help="当天任务")
    p.add_argument("--date", default=None)
    p.add_argument("--docx", action="store_true", help="同时生成 Word 日课单")
    p.add_argument("--md", action="store_true")
    p = add("days", help="列出计划中的学习日")
    p.add_argument("--phase", default=None)
    p.add_argument("--limit", type=int, default=20)
    p = add("study", help="标记某章已学完")
    p.add_argument("chapter")
    p.add_argument("--date", default=None)
    p = add("quiz", help="章末测/混合测/考点专项")
    p.add_argument("chapter", nargs="?", default=None)
    p.add_argument("--size", type=int, default=None)
    p.add_argument("--kp", default=None, help="按单个考点出题")
    p.add_argument("--ids", default=None, help="按题号列表出题")
    p.add_argument("--subjects", default=None)
    p = add("mock", help="全真模考")
    p.add_argument("subject")
    p.add_argument("--size", type=int, default=None)
    p = add("drills", help="参数化计算训练：随机数出题，判分同正式卷，不入错题本")
    p.add_argument("kind", nargs="?", default=None, help="训练器 id，逗号分隔；不给则混合出卷")
    p.add_argument("--list", action="store_true", help="列出全部训练器并校验锚点")
    p.add_argument("--subjects", default=None)
    p.add_argument("--size", type=int, default=10)
    p = add("submit", help="交卷判分")
    p.add_argument("attempt_id")
    p.add_argument("answers", help='如 "1=B 2=AC"')
    p.add_argument("--seconds", type=int, default=None)
    p = add("report", help="成绩单与错题订正")
    p.add_argument("attempt_id")
    p.add_argument("--docx", action="store_true")
    p.add_argument("--md", action="store_true")
    p = add("history", help="最近作答")
    p.add_argument("--limit", type=int, default=10)
    p = add("errors", help="错题本")
    p.add_argument("--subject", default=None)
    p.add_argument("--limit", type=int, default=30)
    p = add("review", help="间隔复习")
    p.add_argument("--due", action="store_true")
    p.add_argument("--upcoming", action="store_true")
    p.add_argument("--retest", action="store_true", help="把错题组成一张复习卷")
    p.add_argument("--subject", default=None)
    p.add_argument("--limit", type=int, default=20)
    p = add("annotate", help="给错题加批注、错因标签或改状态")
    p.add_argument("question_id")
    p.add_argument("--note", default=None)
    p.add_argument("--tag", default=None,
                   help="错因标签：" + "、".join(review.ERROR_TAGS))
    p.add_argument("--status", default=None, choices=[None, "open", "cleared", "retired"])
    p = add("status", help="覆盖率/错题存量/可考性")
    add("dashboard", help="学习看板 PNG：趋势/模考均分/章节覆盖/错题/错因/复习负荷")
    p = add("ics", help="把计划+模考+错题复习到期导出为手机日历可导入的 .ics")
    p.add_argument("--weeks", type=int, default=26, help="复习事件往前排多久（默认半年）")
    p.add_argument("--out", default=None, help="输出文件路径（默认 outputs/study-calendar.ics）")
    p = add("docs", help="生成可打印材料")
    p.add_argument("kind", choices=DOCS)
    p.add_argument("--target", default=None, help="章节号 / 科目码 / 专项题型，随 --paper 变")
    p.add_argument("--paper", default="chapter", choices=PAPER_KINDS)
    p.add_argument("--subjects", default=None)
    p.add_argument("--size", type=int, default=None)
    p.add_argument("--with-answers", action="store_true", help="练习卷带答案与解析")
    p.add_argument("--date", default=None, help="day 材料取哪天")
    p.add_argument("--attempt", default=None, help="report 材料取哪张卷")
    p.add_argument("--include-cleared", action="store_true",
                   help="错题本把已掌握的题也列上（只对 errorbook 有效）")
    p.add_argument("--include-retired", action="store_true",
                   help="错题本把已停用的题也列上（只对 errorbook 有效）")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--docx", dest="fmt", action="store_const", const="docx")
    g.add_argument("--md", dest="fmt", action="store_const", const="md")
    g.add_argument("--html", dest="fmt", action="store_const", const="html")
    p.set_defaults(fmt="docx")
    p = add("kb", help="导出到 Obsidian / Dify / ima")
    p.add_argument("--targets", default="obsidian,dify,ima,anki")
    p.add_argument("--subjects", default=None)
    p = add("kb-search", help="在包内本地知识库里检索考点（返回该读哪个文件的哪一节）")
    p.add_argument("query", nargs="+")
    p.add_argument("--subject", default=None, help="限定科目 S1/S2/S3")
    p.add_argument("--chapter", default=None, help="限定章节，如 S2-C15")
    p.add_argument("--level", default=None, choices=list(kbdocs.LEVELS),
                   help="只看某个能力等级")
    p.add_argument("--top", type=int, default=8, help=f"返回前 N 条（1-{kbdocs.MAX_TOP}）")
    p = add("kb-read", help="按考点编号读一条考点的完整讲解")
    p.add_argument("uid", help="官方考点编号，如 S2-15.1.a")
    p = add("kb-build", help="生成/校验包内 knowledge_base/ 语料（knowledge/ 的读物形态）")
    p.add_argument("--check", action="store_true", help="只报语料与真值是否同步，不写盘")
    add("content", help="内容与题库体检")
    add("where", help="数据与输出目录")
    return ap


def _split(value):
    return [x.strip() for x in (value or "").split(",") if x.strip()] or None


def dispatch(ns) -> dict:
    cmd = ns.cmd
    if cmd == "intro":
        return do_intro()
    if cmd == "roles":
        return do_roles(" ".join(ns.text) if ns.text else None)
    if cmd == "check":
        return do_check(json.loads(ns.facts))
    if cmd == "plan":
        opts = {"study_days_per_week": ns.days_per_week, "mocks_per_subject": ns.mocks,
                "quiz_min": ns.quiz_min, "quiz_max": ns.quiz_max, "notes": ns.notes}
        return do_plan(ns.role, _split(ns.subjects), ns.start, ns.exam, ns.minutes, opts)
    if cmd == "today":
        return do_today(ns.date, "docx" if ns.docx else ("md" if ns.md else None))
    if cmd == "days":
        return do_days(ns.phase, ns.limit)
    if cmd == "study":
        return do_study(ns.chapter, ns.date)
    if cmd == "quiz":
        return do_quiz(ns.chapter, ns.size, ns.kp, ns.ids, _split(ns.subjects))
    if cmd == "mock":
        return do_mock(ns.subject, ns.size)
    if cmd == "drills":
        return do_drills(ns.kind, ns.size, _split(ns.subjects), list_only=bool(ns.list))
    if cmd == "submit":
        return do_submit(ns.attempt_id, ns.answers, ns.seconds)
    if cmd == "report":
        return do_report(ns.attempt_id, "docx" if ns.docx else ("md" if ns.md else None))
    if cmd == "history":
        return do_history(ns.limit)
    if cmd == "errors":
        return do_errors(ns.subject, ns.limit)
    if cmd == "review":
        mode = "retest" if ns.retest else ("upcoming" if ns.upcoming else "due")
        return do_review(mode, ns.subject, ns.limit)
    if cmd == "annotate":
        return do_annotate(ns.question_id, ns.note, ns.status, ns.tag)
    if cmd == "status":
        return do_status()
    if cmd == "dashboard":
        return do_dashboard()
    if cmd == "ics":
        return do_ics(weeks=ns.weeks, out=ns.out)
    if cmd == "docs":
        return do_docs(ns.kind, target=ns.target, subjects=_split(ns.subjects), fmt=ns.fmt,
                       paper=ns.paper,
                       size=ns.size, with_answers=ns.with_answers, date_=ns.date,
                       attempt_id=ns.attempt,
                       include_cleared=ns.include_cleared, include_retired=ns.include_retired)
    if cmd == "kb":
        return do_kb(tuple(_split(ns.targets)) or ("obsidian", "dify", "ima", "anki"), _split(ns.subjects))
    if cmd == "kb-search":
        return do_kb_search(" ".join(ns.query), ns.subject, ns.chapter, ns.level, ns.top)
    if cmd == "kb-read":
        return do_kb_read(ns.uid)
    if cmd == "kb-build":
        return do_kb_build(check=bool(ns.check))
    if cmd == "content":
        return do_content()
    if cmd == "where":
        return do_where()
    return result(ok=False, summary=f"未知命令 {cmd}")


def main(argv=None) -> int:
    ap = build_parser()
    ns = ap.parse_args(argv)
    try:
        r = dispatch(ns)
    except (ContentError, SystemExit) as exc:
        if isinstance(exc, SystemExit) and exc.code not in (None, 0):
            print(f"✗ {exc}")
            return 2
        if isinstance(exc, SystemExit):
            raise
        print(f"✗ 内容装载失败：{exc}")
        return 2
    except ValueError as exc:
        print(f"✗ 参数或数据有问题：{exc}")
        return 2
    except Exception as exc:                                    # noqa: BLE001
        print(f"✗ 未预期错误：{type(exc).__name__}: {exc}")
        return 1
    if getattr(ns, "json", False):
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return 0 if r.get("ok") else 1
    print(("✓ " if r.get("ok") else "✗ ") + r.get("summary", ""))
    for line in r.get("lines", []):
        print(line)
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
