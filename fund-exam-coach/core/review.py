# -*- coding: utf-8 -*-
"""错题本与间隔重复复习。

错题不是记下来就完了，得**在快忘的时候再考一次**。这里用一条固定的
间隔阶梯（1/2/4/7/15/30 天）而不是完整 SM-2：考生要的是"今天做哪 20 道错题"，
不是一套需要调参数的记忆算法。连对且间隔爬到 30 天才算清除。

**阶梯只在到期那天推进。** 章末测/混合测会按权重抽到未清零的错题，提前做对
只记 `early_hits`，不推间隔、不累加连对——否则一天连刷几张卷子就能把 30 天
走完，错题本显示"已掌握"，实际从没在遗忘点上复习过，整个闭环就变成自我安慰。

三种"清除"必须分开：
- `open`：还在循环里，到期要重做；
- `cleared`：连续答对到达最长间隔，本轮不再考；
- `retired`：用户明确说这题不考了（如超纲/题目本身有问题）。
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from . import store

INTERVALS = (1, 2, 4, 7, 15, 30)
CLEAR_STREAK = 3           # 至少连对 3 次
STATUS_LABEL = {"open": "待复习", "cleared": "已掌握", "retired": "已停用"}
# 错因标签：闭环里的"为什么错"。批注是自由文本，标签是受限词表——受限词表
# 才能统计出"错因分布"，看板与错题本据此提示该补概念还是该练速度。
ERROR_TAGS = ("概念不清", "审题失误", "计算失误", "考点混淆", "记忆偏差", "时间不够")
DEFAULT_TAG = "概念不清"


def _path():
    return store.state_path("errorbook.json")


def load() -> dict:
    data = store.read_json(_path(), default=None) or {}
    data.setdefault("entries", {})
    return data


def save(book: dict) -> None:
    book["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    store.write_json(_path(), book)


def _add_days(base: date, n: int) -> str:
    return (base + timedelta(days=n)).isoformat()


def record_wrong(entry: dict, attempt: dict, item: dict, now: date) -> dict:
    qid = item["question_id"]
    aid = (attempt or {}).get("id")
    e = entry.get(qid, {
        "question_id": qid, "subject": item.get("chapter", "")[:2],
        "chapter": item["chapter"], "kp_ids": item.get("kp_ids", []),
        "type": item["type"], "wrong_count": 0, "correct_streak": 0,
        "interval_index": -1, "first_wrong": now.isoformat(),
        "attempts": [], "status": "open", "note": ""})
    if aid and aid in e["attempts"]:
        # 同一张卷重复入账（重复 submit / 重放）不重复计错，否则 wrong_count 与
        # 组卷权重虚高，用户看到的"惯性错题"数是假的。
        return e
    e["wrong_count"] += 1
    e["last_wrong"] = now.isoformat()
    if e.get("status") == "retired":
        # 停用是用户声明"这题不考了"，不能被一次作答悄悄改回复习循环；
        # 只记下又错一次，要不要恢复由用户在 errors 里自己决定。
        e["retired_relapse"] = int(e.get("retired_relapse", 0)) + 1
        if aid and aid not in e["attempts"]:
            e["attempts"].append(aid)
        entry[qid] = e
        return e
    e["correct_streak"] = 0
    e["interval_index"] = 0
    e["next_review"] = _add_days(now, INTERVALS[0])
    e["status"] = "open"
    if aid and aid not in e["attempts"][-5:]:
        e["attempts"].append(aid)
    e["answered_display"] = item.get("answered_display", [])
    e["correct_answer_display"] = item.get("correct_answer_display", [])
    entry[qid] = e
    return e


def record_correct(entry: dict, qid: str, item: dict, now: date,
                   attempt_id: str | None = None) -> dict:
    e = entry.get(qid)
    if not e:
        return None
    if e.get("status") == "retired":
        return e
    if attempt_id and attempt_id in e.get("attempts", []):
        return e
    due = store.parse_date(e.get("next_review"))
    if due and now < due:
        # 提前练到 ≠ 到期复习：答对不推进阶梯、不累加连对。
        # 否则一天连做几张加权抽到同一道题的卷子，就能把 1/2/4/7/15/30 一口气走完，
        # 错题显示"已掌握"，实际上一次都没在遗忘点上复习过。
        e["last_correct"] = now.isoformat()
        e["early_hits"] = int(e.get("early_hits", 0)) + 1
        e["last_early_hit"] = now.isoformat()
        entry[qid] = e
        return e
    e["correct_streak"] = e.get("correct_streak", 0) + 1
    e["last_correct"] = now.isoformat()
    idx = min(e.get("interval_index", 0) + 1, len(INTERVALS) - 1)
    e["interval_index"] = idx
    e["next_review"] = _add_days(now, INTERVALS[idx])
    if e["correct_streak"] >= CLEAR_STREAK and idx == len(INTERVALS) - 1:
        e["status"] = "cleared"
        e["cleared_at"] = now.isoformat()
    if attempt_id:
        attempts = e.get("attempts") or []
        if attempt_id not in attempts:
            e["attempts"] = attempts + [attempt_id]
    entry[qid] = e
    return e


def absorb_attempt(attempt: dict) -> dict:
    """交卷后调用：错题入本，本卷涉及的旧错题按结果推进或回退。

    kind="drill" 的参数化训练卷不入错题本：训练题是即时反馈练习，题号以 DR-
    开头且不在静态题库里，入本后错题本里全是"该题已不在题库"的死条目。
    """
    if attempt.get("kind") == "drill":
        return {"touched": 0, "open": summary()["open"], "skipped": "drill"}
    book = load()
    entry = book["entries"]
    now = date.fromisoformat(attempt.get("date") or store.today().isoformat())
    aid = attempt.get("id")
    touched = 0
    for item in attempt.get("items", []):
        qid = item["question_id"]
        if item.get("correct"):
            if record_correct(entry, qid, item, now, attempt_id=aid):
                touched += 1
        else:
            record_wrong(entry, attempt, item, now)
            touched += 1
    save(book)
    return {"touched": touched, "open": summary()["open"]}


def due_review(on_date=None, limit: int = 50, subjects=None, include_cleared=False) -> list:
    """今天到期的错题。过期越久、错得越多的排前面。"""
    on = on_date or store.today()
    if isinstance(on, str):
        on = date.fromisoformat(on)
    book = load()
    rows = []
    for e in book["entries"].values():
        if e.get("status") == "retired":
            continue
        if e.get("status") == "cleared" and not include_cleared:
            continue
        if subjects and e.get("subject") and e["subject"] not in set(subjects):
            continue
        nxt = store.parse_date(e.get("next_review"))
        if not nxt or nxt > on:
            continue
        overdue = (on - nxt).days
        rows.append(dict(e, overdue_days=overdue,
                         priority=round(e["wrong_count"] * 2 + overdue * 0.5, 2)))
    rows.sort(key=lambda r: (-r["priority"], r["question_id"]))
    return rows[:limit]


def upcoming(days: int = 14, subjects=None) -> list:
    """未来 n 天的复习负载预览，用来判断冲刺期会不会被错题压垮。"""
    on = store.today()
    book = load()
    buckets = {}
    for e in book["entries"].values():
        if e.get("status") != "open":
            continue
        if subjects and e.get("subject") not in set(subjects):
            continue
        nxt = store.parse_date(e.get("next_review"))
        if not nxt:
            continue
        delta = (nxt - on).days
        if delta < 0:
            key = "已逾期"
        elif delta >= days:
            continue
        else:
            key = nxt.isoformat()
        buckets[key] = buckets.get(key, 0) + 1
    return sorted(buckets.items(), key=lambda kv: (kv[0] == "已逾期", kv[0]))


def error_weights(pool) -> dict:
    """组卷加权：只有还在复习循环里的错题才提权。

    已掌握（cleared）与已停用（retired）的题回到普通权重——按铁律"cleared 本轮
    不再考"，让它们继续吃加权等于把练习时间花在已经过关的题上，还会把
    "错题优先"这张卷变成重复练同一批老题。
    """
    book = load()
    on = store.today()
    weights = {}
    for q in pool:
        key = q.id if hasattr(q, "id") else q
        e = book["entries"].get(key)
        if not e or e.get("status") not in ("open", None):
            continue
        w = 1.0 + 1.5 * e.get("wrong_count", 1)
        nxt = store.parse_date(e.get("next_review"))
        if nxt and nxt <= on:
            w *= 1.5            # 到期的排最前：今天该复习的，别拖成逾期
        weights[key] = round(w, 3)
    return weights


def summary(subjects=None) -> dict:
    book = load()
    entries = [e for e in book["entries"].values()
               if not subjects or e.get("subject") in set(subjects)]
    on = store.today()
    due = [e for e in entries if e.get("status") == "open"
           and (store.parse_date(e.get("next_review")) or on) <= on]
    by_chapter, by_type = {}, {}
    for e in entries:
        by_chapter[e["chapter"]] = by_chapter.get(e["chapter"], 0) + 1
        by_type[e.get("type", "?")] = by_type.get(e.get("type", "?"), 0) + 1
    return {
        "total": len(entries),
        "open": len([e for e in entries if e.get("status") == "open"]),
        "cleared": len([e for e in entries if e.get("status") == "cleared"]),
        "retired": len([e for e in entries if e.get("status") == "retired"]),
        "due_today": len(due),
        "repeat_offenders": len([e for e in entries if e.get("wrong_count", 0) >= 3]),
        "by_chapter": dict(sorted(by_chapter.items(), key=lambda kv: -kv[1])[:10]),
        "by_type": by_type,
        "by_tag": dict(sorted(
            {t: sum(1 for e in entries if t in (e.get("error_tags") or []))
             for t in ERROR_TAGS}.items(), key=lambda kv: -kv[1])) if entries else {},
    }


def annotate(qid: str, note: str = None, status: str = None, tag: str = None) -> dict:
    """给错题加一句"我当时为什么错"，或手工改状态/停用/打错因标签。

    tag 必须取自 ERROR_TAGS 词表：自由文本批注（note）与受限标签（tag）分工
    不同——批注解释具体错因，标签用于跨题统计错因分布。
    """
    book = load()
    e = book["entries"].get(qid)
    if not e:
        return {"ok": False, "error": f"错题本里没有 {qid}"}
    if tag is not None:
        if tag not in ERROR_TAGS:
            return {"ok": False, "error": f"错因标签只能是 {'、'.join(ERROR_TAGS)}，"
                                          f"收到 {tag!r}"}
        tags = e.get("error_tags") or []
        if tag not in tags:
            tags.append(tag)
        e["error_tags"] = tags
    if note:
        e["note"] = note
    if status:
        if status not in STATUS_LABEL:
            return {"ok": False, "error": f"status 只能是 {list(STATUS_LABEL)}"}
        e["status"] = status
        if status == "open":
            e["next_review"] = store.today().isoformat()
            e["correct_streak"] = 0
    book["entries"][qid] = e
    save(book)
    return {"ok": True, "entry": e}


def all_entries(status: str = None, limit: int = None) -> list:
    book = load()
    rows = [e for e in book["entries"].values() if not status or e.get("status") == status]
    rows.sort(key=lambda e: (-e.get("wrong_count", 0), e.get("last_wrong") or "", e["question_id"]))
    return rows[:limit] if limit else rows


def _open_entries(subjects=None) -> list:
    book = load()
    rows = [e for e in book["entries"].values()
            if e.get("status") == "open"
            and (not subjects or not e.get("subject") or e["subject"] in set(subjects))]
    rows.sort(key=lambda e: (-e.get("wrong_count", 0), e.get("last_wrong") or "", e["question_id"]))
    return rows


def build_error_retest(curriculum, limit: int = 20, subjects=None,
                       include_cleared=False, on_date=None) -> dict:
    """把错题组成一张复习卷：优先今日到期，没有到期的就从未清零错题里抽。

    用户说"重练错题"时手里往往有错题本但没有到期项（间隔复习的上一天）。这时候
    报错是没用的——照抽不误，但要在卷面说明这是提前练的，别让人以为复习节奏白排了。
    """
    from . import quiz
    queue = due_review(on_date=on_date, limit=limit * 3, subjects=subjects,
                       include_cleared=include_cleared)
    note = f"今日到期 {len(queue)} 题"
    if not queue:
        queue = _open_entries(subjects)
        nearest = min([d for d in (store.parse_date(e.get("next_review")) for e in queue)
                       if d], default=None)
        note = (f"今日无到期错题，改从未清零错题中提前抽取"
                + (f"（最近到期 {nearest.isoformat()}）" if nearest else ""))
    ids = [e["question_id"] for e in queue if e["question_id"] in curriculum.questions]
    if not ids:
        raise quiz.QuizError("错题本里没有可重练的题。先做几套章节测或模考，"
                             "或放宽 include_cleared 重练已掌握的题。")
    rng = quiz._rng(None)
    rng.shuffle(ids)
    ids = ids[:limit]
    paper = quiz.build_from_ids(curriculum, ids, kind="error", meta={
        "note": f"错题重练 {len(ids)} 题｜{note}",
        "subjects": list(subjects or [])})
    return paper
