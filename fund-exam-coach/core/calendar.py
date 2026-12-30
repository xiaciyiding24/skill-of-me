# -*- coding: utf-8 -*-
"""学习日历导出：把计划、模考、错题复习到期日学习日写进手机日历。

为什么是 .ics：计划在 CLI 状态目录里只有玩家自己看得见；"每天学什么、哪天
模考、错题哪天到期"必须出现在考生真正每天打开的地方——手机日历。ICS 是
纯文本协议，零依赖手写即可，不需要装 icalendar 包。

三条硬约束：
1. **事件必须能被日历软件接受。** RFC 5545：行结束 CRLF、文本字段转义、
   每个事件必须 UID/DTSTAMP，全天事件用 VALUE=DATE。转义不完全时 Outlook
   会静默丢事件，所以每个文本字段都过 _esc()。
2. **不泄漏路径。** 事件描述里不出现本地路径（路径对日历双链没意义，还可能带
   用户名）；需要命令的地方给 CLI 命令本身，不给绝对路径。
3. **不硬编码考试日。** 考试日事件取 profile.exam_date，没排计划就不出
   考试日事件，不说"默认 11-28"。
"""
from __future__ import annotations

from datetime import datetime, timedelta

from . import store, review
from . import planner as planner_mod

PRODID = "-//fund-exam-coach//study-calendar 1.0//CN"
STAMP = None      # build 时统一取 now()，保证全文件同一个 DTSTAMP

_ICS_ESCAPES = (("\\", "\\\\"), (";", "\\;"), (",", "\\,"),
                ("\n", "\\n"))


def _esc(text) -> str:
    """RFC 5545 文本转义：反斜杠、分号、逗号、换行。"""
    s = str(text or "")
    s = s.replace("\\", "\\\\").replace(";", r"\;").replace(",", r"\,")
    return s.replace("\n", r"\n")


def _date_lit(d) -> str:
    return d.strftime("%Y%m%d")


def _stamp() -> str:
    global STAMP
    if STAMP is None:
        STAMP = datetime.now().strftime("%Y%m%dT%H%M%S")
    return STAMP


def _vevent(uid, summary, d, timed=None, description="", categories="FUNDEXAM") -> list:
    """拼一个 VEVENT。timed 给 (start_dt, end_dt) 时出定点事件，否则全天事件。"""
    L = ["BEGIN:VEVENT",
         f"UID:{uid}",
         f"DTSTAMP:{_stamp()}"]
    if timed:
        s, e = timed
        L += [f"DTSTART:{s.strftime('%Y%m%dT%H%M%S')}",
              f"DTEND:{e.strftime('%Y%m%dT%H%M%S')}"]
    else:
        end = d + timedelta(days=1)
        L += [f"DTSTART;VALUE=DATE:{_date_lit(d)}",
              f"DTEND;VALUE=DATE:{_date_lit(end)}"]
    L += [f"SUMMARY:{_esc(summary)}"]
    if description:
        L.append(f"DESCRIPTION:{_esc(description)}")
    L.append(f"CATEGORIES:{_esc(categories)}")
    L.append("END:VEVENT")
    return L


def build_ics(plan: dict, curriculum=None, weeks: int = 26, path=None) -> str:
    """计划+错题复习 → ICS 文本。weeks 控制复习事件往前排多久（默认半年）。

    事件三类：逐日学习任务（全天）、模考（定点 2.5h 块）、错题复习到期日（全天）。
    考试日只在 profile 明确给出时才出事件，不硬编码。
    """
    from datetime import date
    store._stamp_reset = getattr(store, "_stamp_reset", None) or None  # noqa: B018
    global STAMP
    STAMP = None                      # 每次导出统一重新取 DTSTAMP
    lines = ["BEGIN:VCALENDAR",
             f"PRODID:{PRODID}",
             "VERSION:2.0",
             "CALSCALE:GREGORIAN",
             "X-WR-CALNAME:基金从业备考"]
    profile = plan.get("profile") or {}
    horizon = store.today() + timedelta(days=max(7, int(weeks) * 7))
    seen_uids = set()

    def add_event(uid, summary, d, **kw):
        if uid in seen_uids:
            return
        seen_uids.add(uid)
        lines.extend(_vevent(uid, summary, d, **kw))

    # 1) 计划逐日任务（全天事件；休息日跳过）
    for day in plan.get("days") or []:
        d = store.parse_date(day.get("date"))
        if not d or d > horizon:
            continue
        tasks = [t for t in (day.get("tasks") or []) if t.get("type") != "rest"]
        if not tasks:
            continue
        phase = day.get("phase", "")
        if len(tasks) == 1 and tasks[0].get("type") == "mock":
            t = tasks[0]
            start = datetime.combine(d, datetime.min.time()).replace(hour=9)
            add_event(f"exam-mock-{d.isoformat()}", f"【模考】{t.get('note', '')}", d,
                      timed=(start, start + timedelta(hours=2.5)),
                      description="在技能里出卷与交卷：cli.py mock " + t.get("subject", ""),
                      categories="FUNDEXAM-模考")
            continue
        # 同一天多任务合并成一个全天事件，标题取前两个任务
        titles = [t.get("title") or t.get("note")
                  or planner_mod.TYPE_LABEL.get(t["type"], t["type"]) for t in tasks]
        title = "；".join(titles[:2]) + (f" 等 {len(titles)} 项" if len(titles) > 2 else "")
        add_event(f"exam-day-{d.isoformat()}", f"【{phase}】{title}", d,
                  description="当日详情：cli.py today --date " + d.isoformat(),
                  categories="FUNDEXAM-学习日")

    # 2) 错题复习到期日（全天事件，过去到期的记在今天）
    if curriculum is not None:
        entries = [e for e in review.all_entries()
                   if e.get("status") == "open" and e.get("next_review")]
        due_by_date = {}
        for e in entries:
            nxt = store.parse_date(e["next_review"])
            if not nxt or nxt > horizon:
                continue
            key = max(nxt, store.today())      # 已过期的都记在今天，别让日历翻旧账
            due_by_date.setdefault(key, []).append(e)
        for d, rows in sorted(due_by_date.items()):
            add_event(f"exam-review-{d.isoformat()}",
                      f"【错题复习】{len(rows)} 题到期", d,
                      description="重练出题：cli.py review --retest",
                      categories="FUNDEXAM-复习")
    # 3) 考试日事件（profile 明确给出才出）
    exam = store.parse_date(profile.get("exam_date"))
    if exam:
        exam_start = datetime.combine(exam, datetime.min.time()).replace(hour=9)
        add_event(f"exam-day-exam-{exam.isoformat()}", "【考试】基金从业资格考试", exam,
                  timed=(exam_start, exam_start + timedelta(hours=2)),
                  description="科目与场次以协会当次公告与准考证为准",
                  categories="FUNDEXAM-考试")
    lines.append("END:VCALENDAR")
    out = "\r\n".join(lines) + "\r\n"
    if path:
        from pathlib import Path
        Path(path).write_text(out, encoding="utf-8", newline="")
        out_path = str(path)
    return out