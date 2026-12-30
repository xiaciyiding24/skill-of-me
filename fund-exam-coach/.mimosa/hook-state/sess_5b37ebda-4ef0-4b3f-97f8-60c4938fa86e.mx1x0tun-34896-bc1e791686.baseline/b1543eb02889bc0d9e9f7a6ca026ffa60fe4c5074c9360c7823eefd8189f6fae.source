# -*- coding: utf-8 -*-
"""判分、评分与诊断。

分数本身不是目的，**这份分数能不能指导下一步动作**才是。所以这里输出的
成绩单必须回答四件事：
1. 多少分、过没过线（线从官方配置读，不写死）；
2. 错在哪些**考点**（不是只报错了哪些题）——考点粒度才能转成学习动作；
3. 缺口能不能在剩余时间内补上（readiness）；
4. 这份成绩有多少**可信折扣**：题库里有 needs-verify 的题、模考缩了卷，
   都要在单子上写明，否则用户会拿一个虚高的分数去报考。
"""
from __future__ import annotations

from datetime import datetime

from . import store

TYPE_LABEL = {"single": "单选题", "multiple": "多选题", "judge": "判断题",
              "calc": "计算题", "case": "案例题"}


def attach_score(attempt: dict) -> dict:
    """就地写分数字段。

    判分规则按题型区分：多选题**漏选不得分**（与官方一致，错选/漏选都算错），
    判断题按单选处理。百分制 = 正确题数 / 总题数 × 100。

    用时优先取 `declared_seconds`（用户自报），没有才回落出卷到交卷的墙上时钟。
    """
    items = attempt.get("items", [])
    total = len(items)
    correct = len([i for i in items if i.get("correct")])
    blank = len([i for i in items if i.get("blank")])
    attempt["total"] = total
    attempt["correct"] = correct
    attempt["wrong"] = total - correct
    attempt["blank"] = blank
    attempt["accuracy"] = round(correct / total, 4) if total else 0.0
    attempt["score"] = round(attempt["accuracy"] * 100, 1)
    meta = attempt.get("meta", {})
    pass_line = meta.get("pass_score")
    if attempt.get("kind") == "mock" and pass_line is not None:
        attempt["pass_line"] = pass_line
        attempt["passed"] = attempt["score"] >= float(pass_line)
        attempt["margin"] = round(attempt["score"] - float(pass_line), 1)
    else:
        attempt["passed"] = None
    # 缩了卷的模考仍然算分，但这个分数不能当"官方 100 题卷的水平"用：
    # 题量少一半时，蒙对几题就能把分数推过线。所以另记一个可比性标记，
    # 呈现层（cli / 成绩单 / 就绪度）据此改口，而不是继续说"过线"。
    attempt["score_comparable"] = not (attempt.get("kind") == "mock"
                                       and int(meta.get("short_by") or 0) > 0)
    if attempt.get("kind") == "mock":
        attempt["full_paper"] = attempt["score_comparable"]
    limit = meta.get("duration_minutes")
    # 用时优先取用户自报值（submit --seconds）。出卷与交卷之间的墙上时钟包含
    # 打印、翻题、走神，纸面作答时更是完全对不上，所以它只是兜底而非测量。
    declared = attempt.get("declared_seconds")
    if declared is not None:
        elapsed_seconds, attempt["time_source"] = float(declared), "declared"
    else:
        elapsed_seconds, attempt["time_source"] = None, "wall_clock"
        if attempt.get("started_at"):
            try:
                t0 = datetime.strptime(attempt["started_at"], "%Y-%m-%d %H:%M:%S")
                t1 = datetime.strptime(attempt["submitted_at"], "%Y-%m-%d %H:%M:%S")
                elapsed_seconds = (t1 - t0).total_seconds()
            except (ValueError, KeyError):
                elapsed_seconds = None
    if elapsed_seconds is not None:
        attempt["elapsed_minutes"] = round(elapsed_seconds / 60, 1)
        attempt["seconds_per_question"] = round(elapsed_seconds / max(1, total), 1)
        if limit:
            attempt["time_over_limit"] = attempt["elapsed_minutes"] > float(limit)
    untrusted = [i for i in items
                 if (attempt.get("confidence_by_question") or {}).get(i["question_id"],
                                                                      "needs-verify")
                 != "textbook-aligned"]
    if untrusted:
        attempt["untrusted_items"] = len(untrusted)
        attempt["score_caveat"] = (
            f"本卷 {len(untrusted)}/{total} 题标记为 needs-verify（未与现行教材核对），"
            f"分数仅供参考，请以官方教材/大纲复核后再据此判断水平。")
    if attempt.get("kind") == "mock" and meta.get("short_by"):
        attempt["paper_caveat"] = (
            f"官方 {meta.get('official_questions')} 题/卷，本次实际 {total} 题"
            f"（缺 {meta['short_by']} 题），缩卷模考的分数置信度低于全卷。")
    return attempt


def breakdown(attempt: dict, curriculum, dimension: str = "chapter") -> list:
    """按 chapter / type / kp / subject 维度拆正确率。"""
    buckets = {}
    for item in attempt.get("items", []):
        q = curriculum.questions.get(item["question_id"])
        if q is None:
            continue
        if dimension == "chapter":
            keys = [q.chapter]
        elif dimension == "kp":
            keys = list(q.kp_uids) or [q.chapter]
        elif dimension == "subject":
            keys = [q.subject]
        else:
            keys = [q.type]
        for k in keys:
            b = buckets.setdefault(k, {"key": k, "total": 0, "correct": 0})
            b["total"] += 1
            if item.get("correct"):
                b["correct"] += 1
    rows = []
    for b in buckets.values():
        b["accuracy"] = round(b["correct"] / b["total"], 4)
        b["wrong"] = b["total"] - b["correct"]
        if dimension == "chapter":
            ch = curriculum.chapters.get(b["key"])
            b["label"] = f"{ch.subject}｜{ch.title}" if ch else b["key"]
        elif dimension == "type":
            b["label"] = TYPE_LABEL.get(b["key"], b["key"])
        else:
            b["label"] = b["key"]
        rows.append(b)
    rows.sort(key=lambda r: r["accuracy"])
    return rows


def wrong_items(attempt: dict, curriculum) -> list:
    """错题明细（含题面、考生答案、正确答案、解析、挂靠考点）。"""
    out = []
    by_id = {q["id"]: q for q in attempt.get("questions", [])}
    for item in attempt.get("items", []):
        if item.get("correct"):
            continue
        q = curriculum.questions.get(item["question_id"])
        row = dict(item)
        row["stem"] = q.stem if q else by_id.get(item["question_id"], {}).get("stem", "")
        row["options"] = {k: by_id.get(item["question_id"], {}).get("options", {}).get(k, "")
                          for k in ("A", "B", "C", "D", "E")
                          if k in by_id.get(item["question_id"], {}).get("options", {})}
        if q:
            row["analysis"] = q.analysis
            row["material"] = q.material
            row["confidence"] = q.confidence
            row["source_type"] = q.source_type
            row["kp_titles"] = _kp_titles(curriculum, q.kp_uids)
        else:
            # 参数化训练题不在题库里：解析取答卷自带 solutions，
            # 否则复盘时"你选了 B"对不上"你漏了折现"。
            row["analysis"] = (attempt.get("solutions") or {}).get(item["question_id"], "")
            row["kp_titles"] = []
        out.append(row)
    return out


def _kp_titles(curriculum, kp_ids) -> list:
    titles = []
    for ch in curriculum.chapters.values():
        for k in ch.knowledge_points:
            if k.uid in kp_ids:
                titles.append(f"{k.uid} {k.title}（{k.level}）")
    return titles


def _pass_label(card: dict) -> str:
    """把过线结论写成一句诚实的话。

    三个层次不能混：练习卷压根没有线；全真模考才谈过线；缩卷模考的分数
    与 100 题卷面不可比，所以不许它说"过线"——但"未过线"可以保留，
    因为题量不足时算出来的低分只会高估水平，提醒用户别停在这一步是安全的。
    """
    if card.get("passed") is None:
        return "练习卷不计过线"
    if not card.get("score_comparable", True):
        return ("缩卷卷面，不作过线结论" if card["passed"] else "未过线（缩卷卷面）")
    return "过线" if card["passed"] else "未过线"


def report_card(attempt: dict, curriculum) -> dict:
    """一次作答的完整成绩单。"""
    kind = attempt.get("kind")
    card = {
        "attempt_id": attempt.get("id"), "kind": kind,
        "kind_label": {"chapter": "章末测", "mixed": "跨章混合测",
                       "special": "专项训练", "mock": "全真模考",
                       "drill": "参数化计算训练"}.get(kind, kind),
        "subject": attempt.get("subject"), "chapter": attempt.get("chapter"),
        "date": attempt.get("date"), "score": attempt.get("score"),
        "correct": attempt.get("correct"), "total": attempt.get("total"),
        "blank": attempt.get("blank"), "passed": attempt.get("passed"),
        "pass_line": attempt.get("pass_line"), "margin": attempt.get("margin"),
        "score_comparable": attempt.get("score_comparable", True),
        "elapsed_minutes": attempt.get("elapsed_minutes"),
        "seconds_per_question": attempt.get("seconds_per_question"),
        "by_chapter": breakdown(attempt, curriculum, "chapter") if kind != "chapter" else [],
        "by_type": breakdown(attempt, curriculum, "type"),
        # 只报真正丢分的考点：全对的卷子把 100% 的考点列成"薄弱考点"，
        # 用户照着补的就是自己已经会的部分，白花时间。
        "weak_points": [r for r in breakdown(attempt, curriculum, "kp")
                        if r["accuracy"] < 1][:8],
        "wrong_count": len(wrong_items(attempt, curriculum)),
        "caveats": [c for c in (attempt.get("score_caveat"), attempt.get("paper_caveat")) if c],
        "meta": attempt.get("meta", {}),
    }
    # 任何一张卷都要回答"下一步做什么"和"配速够不够"——只给模考写，
    # 用户做完章末测就拿不到可执行反馈。
    card["pass_label"] = _pass_label(card)
    card["time_advice"] = _time_advice(attempt)
    card["next_action"] = _next_action(attempt, card, curriculum)
    return card


def _time_advice(attempt: dict) -> str:
    total = max(1, int(attempt.get("total") or 1))
    meta = attempt.get("meta") or {}
    limit = meta.get("duration_minutes")
    # 参照线永远是官方口径：100 题 / 120 分钟 → 72 秒/题。
    # 之前拿本卷题量当官方题量，练习卷的成绩单上会印出"官方卷面 120 分钟 20 题"。
    official = int(meta.get("official_questions") or 100)
    pace = (float(limit) * 60 / official) if limit else 72.0
    spq = attempt.get("seconds_per_question")
    if attempt.get("time_over_limit"):
        return (f"超时限作答（{attempt.get('elapsed_minutes')} 分 / 限 {limit} 分），"
                f"考场上会被动丢题，需练速度")
    if not spq:
        return ("未记录用时。官方卷面 120 分钟 100 题，安全配速约 72 秒/题；"
                "下次作答把用时记上（submit --seconds）")
    if not limit:
        return (f"平均 {spq} 秒/题（自报用时 {attempt.get('elapsed_minutes')} 分钟）。"
                f"本卷没有时限，只按官方口径 72 秒/题作参照"
                f"{'，已高于参照线，练习时开始计时' if spq > 72 else '，在参照线内'}")
    if spq > pace * 1.15:
        return f"平均 {spq} 秒/题，慢于安全配速 {round(pace)} 秒，难题要先跳过"
    return f"平均 {spq} 秒/题，配速安全（{round(pace)} 秒/题以内）"


def _next_action(attempt: dict, card: dict, curriculum) -> str:
    weak = card.get("weak_points") or []
    if card.get("passed") is False:
        if weak:
            return (f"距过线差 {abs(card.get('margin') or 0):g} 分，优先补：{weak[0]['label']}")
        return "先做错题回炉，再重考本卷"
    if card.get("passed") is True and not card.get("score_comparable", True):
        meta = attempt.get("meta") or {}
        return (f"本卷只 {card.get('total')}/{meta.get('official_questions') or card.get('total')} 题，"
                f"过线结论不成立。补齐官方卷面后重考一次全真模考"
                f"（cli.py mock {card.get('subject') or ''}）"
                f"{'；先看错题：cli.py errors' if card.get('wrong_count') else ''}")
    if card.get("wrong_count"):
        base = (f"错题 {card['wrong_count']} 题已入本，按 1/2/4/7/15/30 天到期复习"
                f"（cli.py review --due）")
        if weak:
            return f"{base}；本卷最弱是 {weak[0]['label']}" \
                   f"（正确率 {round(weak[0]['accuracy'] * 100)}%）"
        return base
    return "本卷全对且无薄弱考点，推进下一章节或加大模考强度"


def readiness(curriculum, subjects: list, plan: dict | None = None) -> dict:
    """可考性判断：章节覆盖 + 本科目近期模考 + 错题存量三块一起看。

    单看模考分会骗人——覆盖 40% 章节却模考 70 分，多半是因为考的正好是
    学过的那部分。所以覆盖率不足时，结论必须降级。

    两条不能破的口径：
    1. **模考样本按科目取。** S2 考了 90 分不能给 S1 的结论背书，
       三科卷面内容与难度都不同，混在一起取均值等于凭空造样本。
    2. **缩卷模考不等于全卷水平。** 官方卷面 100 题，题量不足时分数不可比，
       所以全缩卷样本最高只给 yellow，并且要说明缺哪一科样本。
    """
    from . import progress as prog, review
    wanted = [s for s in (subjects or []) if s]
    attempts = prog.attempts(kind="mock")
    if wanted:
        attempts = [a for a in attempts if a.get("subject") in set(wanted)]
    mock_scores = [a for a in attempts if a.get("status") == "submitted"]
    cov = prog.coverage(curriculum, subjects)
    err = review.summary()
    codes = wanted or sorted({a.get("subject") for a in mock_scores if a.get("subject")})
    lines = []
    for code in codes:
        rows = [a for a in mock_scores if a.get("subject") == code]
        full = [a for a in rows if not (a.get("meta") or {}).get("short_by")]
        recent = [a["score"] for a in rows[-3:] if a.get("score") is not None]
        cfg = curriculum.paper_config(code)
        lines.append({
            "subject": code, "pass_line": cfg.get("pass_score"),
            "mock_runs": len(rows), "full_paper_runs": len(full),
            "mock_average_recent": round(sum(recent) / len(recent), 1) if recent else None,
            "average_of": len(recent)})
    scored = [r for r in lines if r["mock_average_recent"] is not None]
    avg = round(sum(r["mock_average_recent"] for r in scored) / len(scored), 1) if scored else None
    worst = min(scored, key=lambda r: r["mock_average_recent"]) if scored else None
    pass_line = 60.0
    for r in lines:
        if r["pass_line"]:
            pass_line = float(r["pass_line"])
            break
    missing = [r["subject"] for r in lines if r["mock_runs"] == 0]
    shrunk_only = [r["subject"] for r in scored if r["full_paper_runs"] == 0]
    score_ok = bool(scored) and all(r["mock_average_recent"] >= pass_line for r in scored)
    cover_ok = cov["chapter_completion"] >= 0.9
    err_ok = err["open"] <= max(3, int(err["total"] * 0.1)) if err["total"] else True
    if not mock_scores:
        level, verdict = "unknown", "还没做过模考，无法判断可考性。至少完成一次全真模考。"
    elif not cover_ok:
        level = "red"
        verdict = (f"章节覆盖率 {round(cov['chapter_completion'] * 100)}% 不足 90%，"
                   f"模考分数不足以支撑判断，先把剩余章节补完。")
    elif missing:
        level = "yellow"
        verdict = (f"{'、'.join(missing)} 还没有模考样本，现在的结论只覆盖了"
                   f"{'、'.join(r['subject'] for r in scored) or '没有一科'}。"
                   f"每科都要有一次全卷模考再谈可考性。")
    elif score_ok and err_ok and not shrunk_only:
        level, verdict = "green", (f"{'、'.join(r['subject'] for r in lines)} 近 "
                                   f"{worst['average_of']} 次全卷模考均分最低 "
                                   f"{worst['mock_average_recent']}，过线且错题存量可控，"
                                   f"可按计划报考。")
    elif score_ok and shrunk_only:
        level = "yellow"
        verdict = (f"过线，但 {'、'.join(shrunk_only)} 只有缩卷模考样本"
                   f"（不足官方 100 题/卷），分数与全卷不可比，补一次全卷模考再定。")
    elif score_ok:
        level, verdict = "yellow", f"模考均分 {avg} 已过线，但错题本仍有 {err['open']} 题未清，收尾后再报。"
    else:
        weak = worst or {"subject": "、".join(codes), "mock_average_recent": avg}
        level, verdict = "red", (f"{weak['subject']} 模考均分 {weak['mock_average_recent']} "
                                 f"未达 {pass_line} 分线，按薄弱考点回炉后重考。")
    return {
        "level": level, "verdict": verdict,
        "mock_average_recent": avg, "mock_runs": len(mock_scores),
        "subjects_without_mock": missing, "subjects_shrunk_only": shrunk_only,
        "coverage": cov, "errorbook": err, "subjects": lines,
        "remaining_days": _remaining_days(plan),
        "gap": None if worst is None else round(worst["mock_average_recent"] - pass_line, 1),
    }


def _remaining_days(plan: dict | None) -> int | None:
    if not plan:
        return None
    exam = store.parse_date((plan.get("profile") or {}).get("exam_date"))
    if not exam:
        return None
    return (exam - store.today()).days


def trend(limit: int = 20) -> list:
    rows = []
    from . import progress as prog
    for att in prog.attempts(kind=None)[-limit:]:
        rows.append({"date": att.get("date"), "kind": att.get("kind"),
                    "subject": att.get("subject"), "score": att.get("score"),
                    "total": att.get("total"),
                    "score_comparable": att.get("score_comparable", True),
                    "accuracy": att.get("accuracy"), "passed": att.get("passed")})
    return rows
