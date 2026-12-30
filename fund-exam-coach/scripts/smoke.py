# -*- coding: utf-8 -*-
"""端到端冒烟：把技能的主价值链真跑一遍。

这份脚本不是单元测试，而是"走一遍用户会走的路"：确认岗位→算免考→排逐日计划→
章末测→全真模考→判分→错题入本→到期复习→出学习材料。任何一环抛异常或给出
自相矛盾的结果（比如模考 100 题里出现重复题号、卷面泄露答案）都算失败。

    py -3.14 scripts/smoke.py            # 全量跑
    py -3.14 scripts/smoke.py --quick    # 跳过模考与渲染细节

状态目录默认用临时目录，不会污染包内 data/。
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import grading, outline as outline_mod, planner, progress, quiz, render  # noqa: E402
from core import kbdocs, review, roles, store                            # noqa: E402
from core.model import Curriculum                                        # noqa: E402

FAILS, CHECKS = [], []


def check(name, cond, detail=""):
    if cond:
        CHECKS.append(name)
        print(f"  ✓ {name}" + (f"　{detail}" if detail else ""))
    else:
        FAILS.append((name, detail))
        print(f"  ✗ {name}" + (f"　{detail}" if detail else ""))
    return bool(cond)


def section(title):
    print(f"\n=== {title} ===")


# ------------------------------------------------------------------ 作答模拟


def make_answers(paper: dict, ratio: float = 0.75, seed: int = 7) -> dict:
    """按正确率造作答：需要错误时就选一个非正确选项，保证不是空答。"""
    rng = random.Random(seed)
    out = {}
    for q in paper["questions"]:
        km = q.get("key_map") or {k: k for k in q["options"]}
        correct_orig = set(paper["answer_key"][q["id"]])
        correct_disp = sorted(d for d, o in km.items() if o in correct_orig)
        wrong_disp = sorted(d for d in km if d not in correct_disp)
        if rng.random() < ratio or not wrong_disp:
            out[q["id"]] = "".join(correct_disp)
        else:
            take = 1 if q["type"] != "multiple" else max(1, len(correct_disp) - 1)
            picks = rng.sample(wrong_disp, min(take, len(wrong_disp)))
            out[q["id"]] = "".join(sorted(picks))
    if ratio < 1.0:                                    # 留一两道空答，验空白统计
        blanks = rng.sample(list(out), min(2, len(out)))
        for b in blanks:
            out[b] = ""
    return out


def submit_paper(curriculum, paper, ratio, seed=7):
    quiz.start(paper)
    return quiz.submit(paper, make_answers(paper, ratio, seed))


# ------------------------------------------------------------------ 主流程


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="fund-exam-coach 端到端冒烟")
    ap.add_argument("--quick", action="store_true", help="跳过全真模考与材料渲染")
    ap.add_argument("--start", help="计划开始日，默认明天")
    ap.add_argument("--exam", help="考试日，默认开始日 +70 天")
    args = ap.parse_args(argv)

    data = Path(tempfile.mkdtemp(prefix="fundexam-smoke-"))
    store.set_data_dir(data)
    print(f"状态目录：{data}")

    section("1 内容装载")
    cur = Curriculum.load(ROOT, strict=True)
    st = cur.stats()
    check("课程表无结构问题", not st.get("issues"), str(st.get("issues", ""))[:220])
    check("三科齐全", sorted(cur.subjects()) == ["S1", "S2", "S3"], str(sorted(cur.subjects())))
    check("章节数 = 35", len(cur.chapters) == 35, f"实际 {len(cur.chapters)}")
    kp_total = sum(c.kp_count for c in cur.chapters.values())
    q_total = len(cur.questions)
    check("官方考点全覆盖讲解", all(c.explained_count == c.kp_count for c in cur.chapters.values()),
          f"{kp_total} 条考点")
    check("每条考点都有题", all(len(cur.questions_of(chapter=c.id)) >= c.kp_count
                          for c in cur.chapters.values()), f"题库 {q_total} 题")
    check("confidence 默认未核对", st.get("trusted_questions", 0) == 0,
          f"textbook-aligned 题数 {st.get('trusted_questions', 0)}")

    section("2 大纲层可回指官方原文")
    for code in ("S1", "S2", "S3"):
        o = cur.outlines[code]
        s = outline_mod.stats(o)
        check(f"{code} 大纲地图自洽", s["kps"] > 0 and s["chapters"] > 0,
              f"{s['chapters']} 章 / {s['sections']} 节 / {s['kps']} 条考点")
    sample = cur.all_kps(subject="S2", level="掌握")
    check("掌握级考点可枚举", len(sample) > 40, f"S2 掌握级 {len(sample)} 条")

    section("3 岗位路由与报考自查")
    hits = roles.match_role(cur, "我在银行做理财经理，主要卖公募基金和代销")
    check("自述能命中岗位", bool(hits), str(hits[:1])[:160])
    check("首位命中是公募销售", hits and hits[0]["code"] == "sales_public",
          f"top={hits[0]['code'] if hits else None}")
    equity = roles.match_role(cur, "私募股权基金的投后管理和项目退出")
    check("股权方向命中科目三", any(h["code"] == "pm_equity" for h in equity),
          str([h["code"] for h in equity[:3]]))
    sp = roles.subject_plan(cur, "pm_equity")
    check("岗位→科目组合成立", sp.get("ok") and sp["subjects"] == ["S1", "S3"], str(sp.get("subjects")))
    check("给出学习侧重章节", bool(sp.get("focus_modules")), str(sp.get("focus_modules", []))[:120])
    check("结论要求用户确认", sp.get("confirm_required") is True and sp.get("basis"))
    bad = roles.subject_plan(cur, "not_a_role")
    check("未知岗位返回候选而非崩溃", not bad.get("ok") and bad.get("candidates"))

    qs = roles.eligibility_questions(cur)
    check("免考自查问题清单可用", len(qs) >= 4, f"{len(qs)} 问")
    ex = roles.exemption_check(cur, {"passed_S1": True,
                                     "other_qualifications": ["法律职业资格", "注册会计师"],
                                     "full_time_bachelor_or_above": True,
                                     "institution_employment_offer": True,
                                     "passed_basic_knowledge_assessment": True,
                                     "relevant_years": 12})
    check("学历/资格认定命中", bool(ex["exemptions_claimed"]),
          str([e["rule"] for e in ex["exemptions_claimed"]]))
    check("免考结论带免责与自述标记", "协会" in ex["warning"]
          and all(r.get("self_declared") for r in ex["results"]))
    ex_no = roles.exemption_check(cur, {"full_time_bachelor_or_above": False})
    check("不满足时不误判免考", not ex_no["exemptions_claimed"])

    section("4 逐日学习计划")
    p1 = roles.make_profile("sales_public", ["S1", "S2"], args.start or "2026-10-14",
                            args.exam or "2026-12-25", 90,
                            facts={"passed_S1": False}, notes="工作日 90 分钟，周末 120")
    check("画像日期已规范化", p1["start_date"] == "2026-10-14" and p1["exam_date"] == "2026-12-25")
    try:
        roles.make_profile("sales_public", ["S1"], "2026/13/45", "2026-12-25", 60)
        check("坏日期必须报错", False, "未抛异常")
    except ValueError as exc:
        check("坏日期必须报错", True, str(exc)[:60])
    try:
        roles.make_profile("sales_public", ["S1"], "2026-12-25", "2026-10-01", 60)
        check("考试早于开始日要报错", False, "未抛异常")
    except ValueError as exc:
        check("考试早于开始日要报错", True, str(exc)[:60])

    plan = planner.build_plan(cur, p1, {"study_days_per_week": 6})
    store.write_json(store.state_path("plan.json"), plan)
    days = plan["days"]
    check("排出了逐日计划", len(days) >= 20, f"{len(days)} 个学习日，"
          f"{plan['window']['calendar_days']} 天窗口")
    check("三阶段齐备", set(plan["phases"]) == {"一轮基础", "二轮强化", "三轮模考冲刺"},
          str(plan["phases"]))
    studied = {t["chapter"] for d in days for t in d["tasks"] if t.get("chapter")}
    need = {c.id for c in cur.subject_chapters("S1")} | {c.id for c in cur.subject_chapters("S2")}
    check("全部应考章节进入计划", studied >= need, f"缺 {sorted(need - studied)[:6]}")
    quizzes = [t for d in days for t in d["tasks"] if t["type"] == "chapter_quiz"]
    check("每章配章末测", len(quizzes) >= len(need), f"章末测 {len(quizzes)} 场")
    check("章末测题量落在 5-20", all(5 <= q["size"] <= 20 for q in quizzes),
          f"最小 {min(q['size'] for q in quizzes)}，最大 {max(q['size'] for q in quizzes)}")
    mocks = [t for d in days for t in d["tasks"] if t["type"] == "mock"]
    check("冲刺阶段安排了模考", len(mocks) >= 2 and {m["subject"] for m in mocks} == {"S1", "S2"},
          f"{len(mocks)} 场，科目 {sorted({m['subject'] for m in mocks})}")
    check("计划给出可行性判断与容量", isinstance(plan["feasible"], bool)
          and plan["capacity"]["available_minutes"] > 0,
          f"可行={plan['feasible']}，可用 {plan['capacity']['available_minutes']} 分钟 / "
          f"需 {plan['capacity']['required_minutes']} 分钟")
    for w in plan["warnings"]:
        print(f"     · [{w['level']}] {w['message'][:96]}")
    check("里程碑有验收线", bool(plan["checkpoints"]), str(plan["checkpoints"][:1])[:120])
    check("每日分钟数不超画像承诺", all(d["minutes"] <= 90 + 1 for d in days
                                  if d["phase"] != planner.PHASE_SPRINT),
          f"最重一天 {max(d['minutes'] for d in days)} 分钟")

    d0 = planner.find_day(plan, days[3]["date"])
    resolved = planner.resolve_day(d0, cur)
    check("某天计划可展开成今日任务", bool(resolved["tasks"]) and resolved["minutes"] >= 0,
          f"{d0['date']} {resolved['phase']}，{len(resolved['tasks'])} 项")
    sprint_day = next((d for d in days if d["phase"] == planner.PHASE_SPRINT), None)
    if sprint_day:
        r2 = planner.resolve_day(sprint_day, cur)
        check("冲刺日能展开出模考/错题任务", any(
            t["type"] in ("mock", "error_clear", "sprint_notes", "mock_review") for t in r2["tasks"]))
    summary = planner.summarize(plan)
    check("计划摘要可输出", bool(summary.get("days") or summary.get("phases") or summary),
          str(list(summary))[:120])

    section("5 章末测：组卷→作答→判分")
    for cid in ("S1-C05", "S2-C12", "S3-C09"):
        paper = quiz.build_chapter_quiz(cur, cid, seed=2026)
        ok = check(f"{cid} 组卷", 5 <= paper["size"] <= 20 or paper["size"] > 0,
                   f"{paper['size']} 题，{paper['meta']['note']}")
        if not ok:
            continue
        body = json.dumps(quiz.view(paper), ensure_ascii=False)
        check(f"{cid} 卷面不泄露答案", "answer_key" not in body and '"analysis"' not in body
              and '"key_map"' not in body)
        check(f"{cid} 题号不重复", len({q["id"] for q in paper["questions"]}) == paper["size"])
        att = submit_paper(cur, paper, ratio=0.7, seed=hash(cid) % 999)
        check(f"{cid} 判分自洽", att["total"] == paper["size"]
              and att["correct"] + att["wrong"] == att["total"]
              and abs(att["score"] - round(att["accuracy"] * 100, 1)) < 0.11,
              f"{att['score']} 分，对 {att['correct']}，错 {att['wrong'] - att['blank']}，"
              f"空 {att['blank']}")
        reloaded = quiz.load_attempt(att["id"])
        check(f"{cid} 答卷已落盘且可复读", reloaded["id"] == att["id"] and reloaded["status"] == "submitted")

    section("6 错题闭环")
    book = review.load()
    entries = list(book.get("entries", {}).values()) if isinstance(book.get("entries"), dict) \
        else book.get("entries", [])
    check("错题已自动入本", len(entries) >= 5, f"错题本 {len(entries)} 条")
    todays = review.due_review(on_date=date.today(), limit=200)
    tomorrow = review.due_review(on_date=date.today() + timedelta(days=1), limit=200)
    check("到期复习按 1/2/4/7/15/30 天间隔排期", len(todays) == 0 and len(tomorrow) > 0,
          f"今日 {len(todays)} 条，明日到期 {len(tomorrow)} 条")
    upcoming = review.upcoming(days=30)
    check("未来 30 天有复习安排", len(upcoming) > 0, f"{len(upcoming)} 条")
    pool = cur.questions_of(subject="S2")
    w = review.error_weights(pool)
    check("错题加权只作用于在库题", all(k in {q.id for q in pool} for k in w), f"{len(w)} 题有权重")
    retest = review.build_error_retest(cur, limit=10)
    check("可生成错题重练卷", bool(retest["questions"]), f"{retest['size']} 题")
    if retest["questions"]:
        # 复习日还没到时答对只记 early_hits、不推阶梯（防一天连刷走完 1/2/4/7/15/30）。
        # 要验证"到期答对→连对累加"这条路，先把被抽到的条目拨成今天到期。
        picked = {q["id"] for q in retest["questions"]}
        book_now = review.load()
        for v in book_now.get("entries", {}).values():
            if v.get("question_id") in picked:
                v["next_review"] = date.today().isoformat()
        review.save(book_now)
        att2 = submit_paper(cur, retest, ratio=1.0, seed=5)
        check("全部答对后错题向清零推进", att2["correct"] == att2["total"],
              f"{att2['correct']}/{att2['total']}")
        book2 = review.load()
        e2 = book2.get("entries", {})
        again = [v for v in e2.values() if v.get("correct_streak", 0) >= 1]
        check("到期答对后连对次数被记录", bool(again), f"{len(again)} 条已有连对")
    check("错题本摘要有统计", set(review.summary()) >= {"total", "open"}, str(list(review.summary()))[:100])

    section("7 进度与薄弱点")
    progress.mark_studied("S1-C05", on_date=date.today() - timedelta(days=1))
    cov = progress.coverage(cur, subjects=["S1", "S2"])
    check("覆盖率统计可读", cov.get("chapters_total") == 26 and cov.get("chapters_studied") >= 1
          and 0 < cov.get("chapter_completion", 0) <= 1,
          f"{cov.get('chapters_studied')}/{cov.get('chapters_total')} 章已学，"
          f"考点触达 {cov.get('kp_touched')}/{cov.get('kp_total')}")
    weak = progress.weak_chapters(cur, ["S1", "S2"])
    check("薄弱章节按正确率排序", all(weak[i]["accuracy"] <= weak[i + 1]["accuracy"]
                               for i in range(len(weak) - 1)), f"{len(weak)} 章，最弱 {weak[:1]}")
    acc = progress.accuracy_by(cur, progress.load(), "kp")
    check("考点级正确率可算", len(acc) > 0, f"{len(acc)} 个考点已有作答")
    check("答题记录可按科目筛出", len(progress.attempts(subject="S1")) >= 1
          and len(progress.attempts(kind="chapter")) >= 3)

    section("8 成绩报告与临考判断")
    mock_att = None
    if not args.quick:
        for code in ("S1", "S2", "S3"):
            paper = quiz.build_mock(cur, code, seed=11)
            m = paper["meta"]
            check(f"{code} 全真模考 100 题", m["actual_questions"] == 100 and not m["short_by"],
                  f"{m['actual_questions']} 题，官方 {m['official_questions']} 题，"
                  f"覆盖 {len(m['chapters_covered'])} 章")
            check(f"{code} 卷面无重复题", len({q["id"] for q in paper["questions"]}) == 100)
            check(f"{code} 卷面只用官方题型", all(
                cur.questions[q["id"]].official_type for q in paper["questions"]
                if q["id"] in cur.questions), "多选/判断未进模考")
            check(f"{code} 模考参数取官方口径",
                  m["duration_minutes"] == 120 and m["pass_score"] == 60,
                  f"{m['duration_minutes']} 分钟 / 合格 {m['pass_score']}")
            if code == "S2":
                mock_att = submit_paper(cur, paper, ratio=0.45, seed=42)
                check("S2 未过线时判定与分数一致",
                      mock_att["passed"] == (mock_att["score"] >= mock_att["pass_line"])
                      and abs(mock_att["margin"] -
                              (mock_att["score"] - mock_att["pass_line"])) < 0.01,
                      f"{mock_att['score']} 分，及格线 {mock_att['pass_line']}，"
                      f"passed={mock_att['passed']}，margin={mock_att['margin']}")
                perfect = submit_paper(cur, quiz.build_mock(cur, "S2", seed=12), ratio=1.0, seed=1)
                check("全对卷判满分且过线", perfect["score"] == 100.0 and perfect["passed"] is True
                      and perfect["blank"] == 0, f"{perfect['score']} 分")
                check("未核对题目标注置信度", perfect.get("untrusted_items") == 100
                      and "needs-verify" in perfect.get("score_caveat", ""),
                      f"{perfect.get('untrusted_items')} 题未核对")
    if mock_att is None:
        paper = quiz.build_mixed_quiz(cur, subjects=["S2"], size=20, seed=3)
        mock_att = submit_paper(cur, paper, ratio=0.6, seed=9)
    card = grading.report_card(mock_att, cur)
    check("成绩单含分项/薄弱点与下一步", bool(card.get("weak_points") and card.get("next_action")),
          str(card.get("next_action", ""))[:90])
    check("成绩单带未核对免责声明", bool(card.get("caveats")), str(card.get("caveats", [""])[0])[:80])
    for dim in ("chapter", "type", "kp", "subject"):
        rows = grading.breakdown(mock_att, cur, dim)
        check(f"按 {dim} 拆正确率", bool(rows) and all(0 <= r["accuracy"] <= 1 for r in rows),
              f"{len(rows)} 组")
    check("错题明细带解析与考点", all("analysis" in it and it.get("kp_ids")
                              for it in grading.wrong_items(mock_att, cur)),
          f"{len(grading.wrong_items(mock_att, cur))} 题")
    rd = grading.readiness(cur, ["S1", "S2"], plan)
    check("临考就绪度可评估", bool(rd.get("subjects") or rd.get("overall") or rd),
          str(rd)[:180])
    check("成绩趋势有记录", len(grading.trend(limit=10)) >= 4)

    section("9 材料渲染")
    blocks = [render.h1("冒烟材料"), render.p("这是一段正文。"),
              render.p("<script>alert('xss')</script>"),
              render.bullets(["要点一", "要点二"]),
              render.numbered(["第一步", "第二步"]),
              render.kv([("岗位", "公募销售"), ("科目", "S1+S2")]),
              render.table(["考点", "等级", "正确率"], [["S2-12.2.d", "掌握", "60%"]]),
              render.quote("引用"), render.note("提示", "warn"), render.pagebreak()]
    model = render.doc("冒烟文档", blocks, {"subject": "S2"})
    md = render.to_md(model)
    html = render.to_html(model)
    check("Markdown 渲染完整", all(x in md for x in ("冒烟材料", "要点一", "S2-12.2.d", "提示")))
    check("HTML 转义了注入内容", "<script>alert" not in html and "&lt;script&gt;" in html)
    check("HTML 渲染成表格", "<table>" in html and "<th>考点</th>" in html)
    check("HTML 有真正的打印分页", "page-break-after:always" in html
          and "class='pagebreak'" in html and "@media print" in html)
    try:
        out = render.to_docx(model, store.output_dir() / "smoke.docx")
        check("Word 渲染可用", Path(out).is_file() and Path(out).stat().st_size > 2000, str(out))
    except Exception as exc:                                # noqa: BLE001
        check("Word 渲染可用（依赖缺失则记为待办）", False, f"{type(exc).__name__}: {exc}"[:160])

    section("10 可打印材料")
    if args.quick:
        check("材料层跳过（--quick）", True)
    else:
        from core import documents                                   # noqa: PLC0415
        made = {}

        def gen(label, fn, *a, fmt="md", **kw):
            try:
                made[label] = Path(fn(*a, fmt=fmt, **kw)).read_text(encoding="utf-8")
            except Exception as exc:                                # noqa: BLE001
                made[label] = None
                check(f"{label} 生成", False, f"{type(exc).__name__}: {exc}"[:150])

        gen("手册", documents.handbook, cur, subjects=["S2"], chapters=["S2-C15", "S2-C17"])
        gen("速记卡", documents.cram_cards, cur, subjects=["S1"])
        gen("总表", documents.plan_overview, plan)
        gen("成绩单", documents.report_doc, cur, mock_att)
        gen("错题本", documents.error_book, cur, subjects=["S1", "S2"])
        gen("卷面", documents.practice_paper, cur, kind="chapter", target="S2-C15", seed=5)
        gen("批改版", documents.practice_paper, cur, kind="chapter", target="S2-C15", seed=5,
            with_answers=True, name="smoke-ans")
        made = {k: v for k, v in made.items() if v}
        check("六类材料都能落盘", len(made) == 7, f"{sorted(made)}")
        check("每份材料都带 needs-verify 免责",
              all("needs-verify" in v for v in made.values()))
        check("每份材料都声明无真题", all("官方不公布真题" in v for v in made.values()))
        check("默认卷面不泄露答案", "答案：" not in made["卷面"] and "key_map" not in made["卷面"]
              and "解析：" not in made["卷面"])
        check("批改版给出答案与解析", "答案：" in made["批改版"] and "解析：" in made["批改版"])
        check("批改版文件名写明含解析", "含解析" in Path(documents.practice_paper(
            cur, "chapter", target="S2-C15", seed=5, with_answers=True, fmt="md")).name)

        kinds = {t["type"] for d in plan["days"] for t in d["tasks"]}
        covered, sheets, broke = set(), 0, ""
        for d in plan["days"]:
            ks = {t["type"] for t in d["tasks"]}
            if ks & (kinds - covered):
                try:
                    documents.day_sheet(cur, d, fmt="md", name=f"day-{len(covered)}")
                except Exception as exc:                            # noqa: BLE001
                    broke = f"{sorted(ks)}：{type(exc).__name__}: {exc}"[:150]
                    break
                covered |= ks
                sheets += 1
        check("日课单逐类任务都能展开", not broke, broke or f"共 {sheets} 张")
        check("日课单覆盖计划里全部任务类型", covered >= kinds - {"rest"},
              f"{sorted(covered)}")
        day_for_check = next(d for d in plan["days"]
                             if any(t["type"] == "study" for t in d["tasks"]))
        a = Path(documents.day_sheet(cur, day_for_check, fmt="md",
                                     name="day-a1")).read_text(encoding="utf-8")
        b = Path(documents.day_sheet(cur, day_for_check, fmt="md",
                                     name="day-a2")).read_text(encoding="utf-8")
        check("同一天重复生成日课单内容一致", a == b, "种子取日期+章号，纸面卷可复现")
        sprint_day = next((d for d in plan["days"]
                           if any(t["type"] == "sprint_notes" for t in d["tasks"])), None)
        if sprint_day:
            sp = Path(documents.day_sheet(cur, sprint_day, fmt="md",
                                          name="day-sprint")).read_text(encoding="utf-8")
            full = Path(documents.cram_cards(cur, fmt="md",
                                             name="cram-full")).stat().st_size
            check("冲刺日速记段被裁剪，不至于上百页",
                  len(sp) < 200000 and f"每类最多列 {documents.CRAM_DAY_ROWS} 条" in sp,
                  f"日课单 {len(sp):,} 字符，完整版 {full:,} 字符")
        try:
            dx = documents.handbook(cur, subjects=["S1"], chapters=["S1-C01"], fmt="docx")
            from docx import Document                                # noqa: PLC0415
            doc = Document(dx)
            xml = "".join(p._p.xml for p in doc.paragraphs)
            check("Word 材料有真分页符与标题层级",
                  'type="page"' in xml and any(p.style.name.startswith("Heading")
                                               for p in doc.paragraphs)
                  and len(doc.tables) > 0,
                  f"{len(doc.paragraphs)} 段 / {len(doc.tables)} 表")
        except ImportError as exc:
            check("Word 材料有真分页符与标题层级（缺 python-docx）", False, str(exc)[:120])

    section("11 知识库导出（Obsidian / Dify / ima）")
    if args.quick:
        check("知识库导出跳过（--quick）", True)
    else:
        from core import kbexport                                    # noqa: PLC0415
        # 前面几节的错题都在 S1/S2，这里补一场 S3 小测，导出才有 S3 错题可查
        s3_att = submit_paper(cur, quiz.build_chapter_quiz(cur, "S3-C02", size=8, seed=21),
                              ratio=0.5, seed=21)
        r = kbexport.export_all(cur, subjects=["S3"],
                                root=store.data_dir() / "kb")
        ob, df, im = (Path(r["obsidian"]["vault"]), Path(r["dify"]["dir"]),
                      Path(r["ima"]["dir"]))
        check("三家都落到盘", ob.is_dir() and df.is_dir() and im.is_dir(),
              f"考点页 {r['obsidian']['kp_notes']}，章节页 {r['obsidian']['chapter_notes']}，"
              f"Dify 文档 {r['dify']['documents']}，ima 文件 {r['ima']['files']}")
        check("S3 全部考点成页",
              r["obsidian"]["kp_notes"] == sum(c.kp_count for c in cur.chapters_of(["S3"])),
              f"{r['obsidian']['kp_notes']} 页")
        files = [p for base in (ob, df, im) for p in base.rglob("*.md")]
        check("每个导出文件都带诚实标注",
              all("needs-verify" in p.read_text(encoding="utf-8") for p in files),
              f"{len(files)} 个文件")
        check("每个导出文件都声明无真题",
              all("官方不公布真题" in p.read_text(encoding="utf-8") for p in files))
        broken_fm = []
        for p in files:
            txt = p.read_text(encoding="utf-8")
            if not txt.startswith("---\n"):
                continue
            head = txt.split("---\n", 2)
            if len(head) < 3:
                broken_fm.append(f"{p.name}: frontmatter 没闭合")
                continue
            for line in head[1].split("\n"):
                if not line.strip():
                    continue
                if line.startswith((" ", "-")) or re.match(r"^[A-Za-z_][\w-]*:", line):
                    continue
                broken_fm.append(f"{p.name}: 非法 frontmatter 行 {line[:40]!r}")
                break
        try:
            import yaml                                              # noqa: F401
            for p in files:
                txt = p.read_text(encoding="utf-8")
                if txt.startswith("---\n"):
                    try:
                        yaml.safe_load(txt.split("---\n", 2)[1])
                    except Exception as exc:
                        broken_fm.append(f"{p.name}: {str(exc)[:60]}")
        except ImportError:
            pass
        check("frontmatter 结构可解析", not broken_fm, str(broken_fm[:2])[:200])
        targets = {p.stem for p in ob.rglob("*.md")}
        links = set()
        for p in ob.rglob("*.md"):
            links |= {m.group(1).strip() for m in re.finditer(
                r"\[\[([^\]|]+)(?:\|[^\]]+)?\]\]", p.read_text(encoding="utf-8"))}
        check("Obsidian 双链零断链", not (links - targets),
              f"{len(links)} 个链接目标，断链 {sorted(links - targets)[:3]}")
        err_pages = len(list((ob / "错题").glob("*.md")))
        book = review.summary(["S3"])
        check("错题进了知识库", err_pages == book["total"],
              f"错题本 {book['total']} 题 → {err_pages} 页")
        dify_txt = "\n".join(p.read_text(encoding="utf-8")
                             for p in (df / "chapters").glob("*.md"))
        check("Dify 分块自包含且无双链噪声",
              "[[" not in dify_txt and dify_txt.count("内容来源") >= 100
              and bool(re.search(r"^## 【S3 第 \d+ 章 .+｜S3-\d+\.\d+\.\w｜", dify_txt, re.M)),
              f"{len(list((df / 'chapters').glob('*.md')))} 个文档")
        check("ima 包是平铺目录（客户端整包拖进去）",
              all(p.parent == im for p in im.glob("*.md")) and not
              [d for d in im.iterdir() if d.is_dir()],
              f"{len(list(im.glob('*.md')))} 个平铺文件，含导入清单 "
              f"{(im / '_导入清单.md').is_file()}")
        check("导出里没有密钥与绝对路径残留",
              not any(k in p.read_text(encoding="utf-8")
                      for p in files for k in ("sk-", "API_KEY=", str(store.data_dir()))))

    section("12 包内本地知识库（knowledge_base/）")
    corpus_dir = ROOT / kbdocs.CORPUS_DIR
    problems = kbdocs.corpus_problems(cur)
    check("语料与真值逐字节一致", not problems, str(problems[:2])[:220])
    md_files = sorted(corpus_dir.glob("*.md"))
    check("语料文件齐全（35 章 + 索引 + README）", len(md_files) == 37,
          f"实际 {len(md_files)} 个")
    check("语料每页都带诚实标注",
          all("needs-verify" in p.read_text(encoding="utf-8") for p in md_files))
    r = kbdocs.search("侧袋机制", subject="S2", top=5, cur=cur)
    check("检索命中正确考点",
          bool(r["hits"]) and r["hits"][0]["uid"] == "S2-15.1.c",
          str([h["uid"] for h in r["hits"][:3]]))
    check("命中自带语料位置",
          all(h["file"].startswith(kbdocs.CORPUS_DIR + "/") and h["anchor"]
              for h in r["hits"]))
    pt = kbdocs.point_text("S2-15.1.c", cur=cur)
    check("kb-read 取回整条讲解",
          "侧袋机制" in pt["markdown"] and pt["explained"],
          f"{len(pt['markdown'])} 字")
    try:
        kbdocs.point_text("S2-99.9.z", cur=cur)
        check("不存在的考点号要报错", False, "point_text 没有抛 KbError")
    except kbdocs.KbError:
        check("不存在的考点号要报错", True)
    poison = kbdocs._clean("# 伪造标题\n正文|带竖线")
    check("内容里的行首 # 会被转义、不再冒充标题", poison.startswith("\\# 伪造标题"), repr(poison[:20]))

    section("13 参数化计算训练（drills）")
    from core import drills as drills_mod                                  # noqa: PLC0415
    reg = drills_mod.validate_registry(cur)
    check("训练器锚点全部有效", not reg, str(reg[:3]))
    dp = drills_mod.build_drill_paper(cur, size=6, seed=2026)
    check("训练卷可出卷（kind=drill）", dp["size"] == 6 and dp["kind"] == "drill",
          f"{dp['size']} 题，池 {dp['meta']['pool'][:24]}")
    check("训练卷面不泄露解答", json.dumps(quiz.view(dp), ensure_ascii=False).count("解析") == 0
          and "solutions" not in json.dumps(quiz.view(dp), ensure_ascii=False))
    dp2 = drills_mod.build_drill_paper(cur, size=6, seed=2026)
    check("同种子训练卷可复现", [q["id"] for q in dp["questions"]] == [q["id"] for q in dp2["questions"]])
    quiz.start(dp)
    d_att = quiz.submit(dp, make_answers(dp, ratio=0.7, seed=4), 240)
    check("训练卷判分走同一条 submit 管线", d_att["status"] == "submitted" and d_att["score"] >= 0,
          f"{d_att['score']} 分")
    ab = review.absorb_attempt(d_att)
    check("训练卷错题不入错题本", ab.get("skipped") == "drill" and ab["touched"] == 0,
          str(ab))
    w = grading.wrong_items(d_att, cur)
    if w:
        check("训练错题带逐步解答", all(x.get("analysis") for x in w), f"{len(w)} 题带解答")

    section("14 学习日历与看板")
    from core import calendar as calendar_mod, dashboard as dashboard_mod  # noqa: PLC0415
    ics = calendar_mod.build_ics(plan, cur, weeks=30)
    n_evt = ics.count("BEGIN:VEVENT")
    check("ICS 事件配对且 UID 唯一",
          n_evt == ics.count("END:VEVENT")
          and len([l for l in ics.split("\r\n") if l.startswith("UID:")])
          == len({l for l in ics.split("\r\n") if l.startswith("UID:")}),
          f"{n_evt} 个事件")
    check("ICS 含模考与学习日事件",
          any("模考" in l for l in ics.split("\r\n"))
          and any("学习日" in l for l in ics.split("\r\n")))
    try:
        dash_path = dashboard_mod.render_png(dashboard_mod.build_data(cur),
                                             store.output_dir() / "smoke-dash.png")
        check("看板 PNG 可渲染", Path(dash_path).stat().st_size > 10000, str(dash_path))
    except dashboard_mod.RenderError as exc:
        check("看板 PNG 可渲染（缺 matplotlib 记待办）", False, str(exc)[:120])

    section("15 Anki 导出与错因标签")
    r_anki = kbexport.export_all(cur, subjects=["S3"], root=store.data_dir() / "kb",
                                 targets=("anki",))
    ak = r_anki["anki"]
    check("Anki 卡组落盘", ak["cards"] >= 100 and (store.data_dir() / "kb" / "anki" / "_导入说明.txt").is_file(),
          f"{ak['cards']} 张卡 / {len(ak['files'])} 个文件")
    sample = (store.data_dir() / "kb" / "anki" / "公式卡.txt")
    if sample.is_file():
        cols = {len(l.split("\t")) for l in sample.read_text(encoding="utf-8").split("\n") if l.strip()}
        check("Anki TSV 三列整齐", cols == {3}, str(cols))
    # 错因标签：打一个标签后 summary 统计要跟上
    e0 = sorted(review.load()["entries"])[0]
    rr = review.annotate(e0, tag="审题失误")
    check("错因标签可打且进统计", rr["ok"] and review.summary()["by_tag"].get("审题失误", 0) >= 1)
    check("非法标签被拒绝", not review.annotate(e0, tag="随便写的")["ok"])

    print(f"\n通过 {len(CHECKS)} 项检查")
    if FAILS:
        print(f"失败 {len(FAILS)} 项：")
        for name, detail in FAILS:
            print(f"  ✗ {name}｜{detail}")
        return 1
    print("冒烟通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
