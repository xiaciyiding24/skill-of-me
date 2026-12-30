#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""推进日历生成 + 待办提醒。

generate_calendar_md: 生成 Markdown 推进日历表。
check_pending_todos:  扫描 alerts.json 未完成待办,返回需老板推进的任务清单(按时推进任务机制)。
"""
from __future__ import annotations
import sys
from datetime import datetime, date
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _THIS_DIR.parent / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import config
from . import _common


def generate_calendar_md(
    title: str,
    milestones: list[dict],
    output_path: Path | None = None,
) -> Path:
    """生成 Markdown 推进日历(.md,替代 .ics)。

    milestones 每项:{date, task, owner}
    """
    if output_path is None:
        output_path = config.OUTPUTS_DIR / f"calendar_{_common.safe_filename(title)}_{datetime.now().strftime('%Y%m%d')}.md"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        f"# 📅 推进日历 - {title}",
        "",
        f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        "| 日期 | 任务 | 负责人 | 状态 |",
        "|------|------|--------|------|",
    ]
    for m in milestones:
        date_str = m.get("date", "?")
        task = m.get("task", "待办")
        owner = m.get("owner", "?")
        status = m.get("status", "☐ 待办")
        lines.append(f"| {date_str} | {task} | {owner} | {status} |")
    lines += ["", "> 提示:老板 Agent 每次启动会调用 check_pending_todos 检查到期/逾期任务并提醒。"]
    output_path.write_text("\n".join(lines), encoding="utf-8")
    return output_path


def check_pending_todos(lookahead_days: int = 3, as_of: date | None = None) -> dict:
    """扫描 alerts.json 中未完成的待办,分类为:今日到期/即将到期/已逾期。

    老板 Agent 启动时调用本函数,实现"按时推进任务"提醒机制。
    as_of 可指定基准日(晨报回看/测试用),默认今天。
    返回:{"overdue": [...], "due_today": [...], "upcoming": [...], "summary": "..."}
    """
    alerts = _common.read_memory("alerts")
    today = as_of or date.today()
    overdue, due_today, upcoming = [], [], []

    for a in alerts:
        if not isinstance(a, dict):
            continue
        if a.get("resolved"):
            continue
        due_str = a.get("due", "")
        if not due_str:
            continue
        # 解析 due 日期(支持 YYYY-MM-DD 或含"前"的描述)
        due_date = _parse_due_date(due_str, ref=today)
        if due_date is None:
            continue
        item = {
            "title": a.get("title", ""),
            "detail": a.get("detail", ""),
            "source": a.get("source", ""),
            "level": a.get("level", "info"),
            "due": due_str,
        }
        if due_date < today:
            item["days_overdue"] = (today - due_date).days
            overdue.append(item)
        elif due_date == today:
            due_today.append(item)
        elif (due_date - today).days <= lookahead_days:
            item["days_until_due"] = (due_date - today).days
            upcoming.append(item)

    summary_parts = []
    if overdue:
        summary_parts.append(f"🚨 {len(overdue)} 项逾期")
    if due_today:
        summary_parts.append(f"⏰ {len(due_today)} 项今日到期")
    if upcoming:
        summary_parts.append(f"📅 {len(upcoming)} 项即将到期")
    summary = "、".join(summary_parts) if summary_parts else "✅ 无到期/逾期待办"

    return {
        "overdue": overdue,
        "due_today": due_today,
        "upcoming": upcoming,
        "summary": summary,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }


def _parse_due_date(due_str: str, ref: date | None = None) -> date | None:
    """从 due 字段解析日期。

    支持:YYYY-MM-DD / YYYY-MM-DD HH:MM / ISO 时间戳 /
    '8月20日前' / '8/20 前' / '8-20 前' 等描述。
    修复:v2.3 兼容带时间/ISO 格式(否则待办从老板简报中消失)。
    """
    import re
    s = due_str.strip()
    ref = ref or date.today()

    # 1) ISO 解析(兼容 "2026-08-11"、"2026-08-11 14:00"、"2026-08-11T14:00:00")
    for cand in (s, s.replace(" ", "T")):
        try:
            return datetime.fromisoformat(cand).date()
        except ValueError:
            continue

    # 2) 年月日齐全的格式
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue

    # 3) 无年份月日:显式补年份,避免 strptime 的 1900 歧义与 3.15 行为变更;
    #    跨年时自动顺延到下一年,避免年底把 "1-5" 误判为逾期。
    def _resolve_yearless(month: int, day: int) -> date | None:
        candidates = []
        for year in range(ref.year, ref.year + 5):  # 最多向后找 4 年,兼容 2-29 闰日
            try:
                candidates.append(date(year, month, day))
            except ValueError:
                continue
        return next((d for d in candidates if d >= ref),
                    candidates[-1] if candidates else None)

    m = re.fullmatch(r"(\d{1,2})[-/](\d{1,2})", s)
    if m:
        return _resolve_yearless(int(m.group(1)), int(m.group(2)))

    # 4) 含月/日 的描述:如 "8月20日前"、"8/20 前签署"、"8-20 前"
    m = re.search(r"(\d{1,2})[月/\-](\d{1,2})", s)
    if m:
        return _resolve_yearless(int(m.group(1)), int(m.group(2)))
    return None


def format_todo_briefing(result: dict) -> str:
    """把 check_pending_todos 的结果格式化为老板可读的简报。"""
    lines = [f"## 📋 待办推进简报  ({result['checked_at']})", "", f"**{result['summary']}**", ""]
    if result["overdue"]:
        lines.append("### 🚨 已逾期")
        for it in result["overdue"]:
            lines.append(f"- [{it['source']}] {it['title']} (逾期 {it['days_overdue']} 天,due {it['due']})")
        lines.append("")
    if result["due_today"]:
        lines.append("### ⏰ 今日到期")
        for it in result["due_today"]:
            lines.append(f"- [{it['source']}] {it['title']} (due {it['due']})")
        lines.append("")
    if result["upcoming"]:
        lines.append("### 📅 即将到期")
        for it in result["upcoming"]:
            lines.append(f"- [{it['source']}] {it['title']} ({it['days_until_due']} 天后,due {it['due']})")
        lines.append("")
    if not (result["overdue"] or result["due_today"] or result["upcoming"]):
        lines.append("无到期/逾期待办,可推进其他工作。")
    return "\n".join(lines)
