#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""meeting 包统一 CLI 入口:11 子命令(create/ppt/analyze/minutes/contract/calendar/schedule/todos/prepare/hint/followup)。

兼容旧 meeting_automation.py 的所有命令与参数。
analyze 新增 --recording(音视频路径):自动调 asr 转写 -> 再分析(无 asr 降级提示)。
prepare/hint/followup 为三阶段辅助(会前准备包/会中实时提示卡/会后跟进),
仅支持 negotiation / biz_talk / interview 三类。
"""
from __future__ import annotations
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _THIS_DIR.parent / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import config
import state
from . import _common, tencent, ppt, analyze, contract, calendar, schedule, reports, assist

# asr 可选导入
try:
    from . import asr as asr_mod
except Exception:
    asr_mod = None


def _parse_datetime(s: str) -> datetime:
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(f"无法解析时间:{s}")


def _safe_json(s, default):
    """安全解析 JSON,失败返回 default(避免非法 JSON 参数直接 traceback)。"""
    try:
        return json.loads(s)
    except (ValueError, TypeError):
        return default


def _add_format_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--format", default="md", choices=["docx", "md", "both"],
        help="输出格式:md(Markdown/文本,默认)、docx(Word)、both(两者,需 python-docx)")


def _out(s: str) -> Path | None:
    """把 --output 参数(可能为空字符串)转为 Path 或 None。"""
    return Path(s) if s else None


# ---------------------------------------------------------------------------
# 子命令实现
# ---------------------------------------------------------------------------
def cmd_create(args: argparse.Namespace) -> None:
    start = _parse_datetime(args.start)
    info = tencent.create_tencent_meeting(
        title=args.title, start_time=start,
        duration_minutes=args.duration,
        attendees=(args.attendees or "").split(",") if args.attendees else [],
        meeting_type=args.type,
    )
    ctx = _safe_json(args.context or "{}", {})
    ctx.setdefault("title", args.title)
    ctx.setdefault("date", start.strftime("%Y-%m-%d"))
    ppt_path = ppt.generate_ppt(args.type, ctx)
    state.append("meetings", {
        "meeting_id": info.get("meeting_id"), "type": args.type, "title": args.title,
        "start_time": start.isoformat(), "duration_minutes": args.duration,
        "join_url": info.get("join_url"), "password": info.get("password"),
        "ppt": str(ppt_path), "status": "scheduled",
        "mock": info.get("mock", True), "note": info.get("note", ""),
    })
    print(json.dumps({
        "meeting_id": info.get("meeting_id"), "join_url": info.get("join_url"),
        "password": info.get("password"), "ppt": str(ppt_path),
        "mock": info.get("mock", True), "note": info.get("note", ""),
    }, ensure_ascii=False, indent=2))


def cmd_ppt(args: argparse.Namespace) -> None:
    ctx = _safe_json(args.context or "{}", {})
    ctx.setdefault("title", args.title or f"{config.MEETING_TYPES.get(args.type, args.type)} 会议")
    path = ppt.generate_ppt(args.type, ctx, output_path=_out(args.output))
    print(json.dumps({"ppt": str(path)}, ensure_ascii=False, indent=2))


def _get_transcript(args) -> str:
    """获取转写文本:优先 --recording(自动 ASR),失败则回退 --transcript。"""
    if args.recording:
        rec_path = Path(args.recording)
        if not rec_path.exists():
            print(f"[WARN] 录制文件不存在:{rec_path},尝试 --transcript", file=sys.stderr)
        elif asr_mod is None:
            print("[WARN] asr 模块不可用(缺依赖),尝试 --transcript;"
                  f"或把转写文本放到 {config.TRANSCRIPTS_DIR}", file=sys.stderr)
        else:
            meeting_id = args.meeting_id or "unknown"
            result = asr_mod.transcribe(str(rec_path), meeting_id=meeting_id)
            if result.get("transcript"):
                return result["transcript"]
            print(f"[WARN] ASR 未返回转写:{result.get('note','')},尝试 --transcript",
                  file=sys.stderr)
    if args.transcript:
        tpath = Path(args.transcript)
        if not tpath.exists():
            raise ValueError(f"转写文件不存在:{tpath}")
        return tpath.read_text(encoding="utf-8")
    raise ValueError("缺少转写来源:请提供 --recording(自动 ASR)或 --transcript(转写文本)")


def cmd_analyze(args: argparse.Namespace) -> None:
    try:
        transcript = _get_transcript(args)
    except ValueError as exc:
        print(f"错误:{exc}", file=sys.stderr)
        raise SystemExit(2)
    ctx = _safe_json(args.context or "{}", {})
    terms = _safe_json(args.terms or "{}", {})
    manual_scores = _safe_json(args.scores, None) if getattr(args, "scores", "") else None
    if manual_scores and args.type != "interview":
        print("[提示] --scores 仅对 interview 生效,本次已忽略", file=sys.stderr)
        manual_scores = None

    # 以 analyze.ANALYZERS 为单一来源,避免新增会议类型时要改两处
    analyzers = dict(analyze.ANALYZERS)
    for label in ("weekly", "monthly", "morning"):
        analyzers[label] = lambda label=label: analyze.analyze_board(
            args.meeting_id, f"{label}会", transcript, ctx, fmt=args.format)
    analyzers["interview"] = lambda: analyze.analyze_interview(
        args.meeting_id, transcript, ctx.get("role", "岗位"), ctx.get("candidate", "候选人"),
        fmt=args.format, scores=manual_scores)
    analyzers["negotiation"] = lambda: analyze.analyze_negotiation(
        args.meeting_id, terms.get("partner", ctx.get("partner", "客户")), transcript, terms, fmt=args.format)
    analyzers["biz_talk"] = lambda: analyze.analyze_biz_talk(
        args.meeting_id, terms.get("partner", ctx.get("partner", "合作方")), transcript, terms, fmt=args.format)
    analyzers["procurement"] = lambda: analyze.analyze_procurement(
        args.meeting_id, terms.get("partner", ctx.get("partner", "供应商")), transcript, terms, fmt=args.format)
    analyzers["board"] = lambda: analyze.analyze_board(
        args.meeting_id, ctx.get("period", "经营会"), transcript, ctx, fmt=args.format)
    analyzers["inspection"] = lambda: analyze.analyze_inspection(
        args.meeting_id, ctx.get("batch", "未指定"), transcript, ctx, fmt=args.format)
    analyzers["emergency"] = lambda: analyze.analyze_emergency(
        args.meeting_id, ctx.get("alert", "灾害预警"), transcript, ctx, fmt=args.format)
    analyzer = analyzers.get(args.type)
    if not analyzer:
        raise ValueError(f"不支持的会议类型:{args.type}")
    result = analyzer()
    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_minutes(args: argparse.Namespace) -> None:
    ctx = _safe_json(args.context or "{}", {})
    paths = reports.generate_minutes(
        partner=ctx.get("partner", "会议"), attendees=ctx.get("attendees", []),
        agreements=ctx.get("agreements", []), unresolved=ctx.get("unresolved", []),
        todos=ctx.get("todos", []), decisions=ctx.get("decisions", []),
        risks=ctx.get("risks", []),
        output_path=_out(args.output), fmt=args.format)
    print(json.dumps({"minutes": paths}, ensure_ascii=False, indent=2))


def cmd_contract(args: argparse.Namespace) -> None:
    terms = _safe_json(args.terms or "{}", {})
    paths = contract.generate_contract(
        args.partner, terms,
        output_path=_out(args.output),
        procurement=args.procurement, fmt=args.format)
    print(json.dumps({"contract": paths}, ensure_ascii=False, indent=2))


def cmd_calendar(args: argparse.Namespace) -> None:
    milestones = _safe_json(args.milestones or "[]", [])
    path = calendar.generate_calendar_md(args.title, milestones, output_path=_out(args.output))
    print(json.dumps({"calendar": str(path)}, ensure_ascii=False, indent=2))


def cmd_schedule(args: argparse.Namespace) -> None:
    result = schedule.recommend_schedule(
        args.type,
        (args.participants or "").split(",") if args.participants else [],
        args.duration,
        (args.preferred or "").split(",") if args.preferred else None,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_todos(args: argparse.Namespace) -> None:
    """新增子命令:检查待办推进(老板启动时用)。"""
    result = calendar.check_pending_todos(lookahead_days=args.lookahead)
    if args.briefing:
        print(calendar.format_todo_briefing(result))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_prepare(args: argparse.Namespace) -> None:
    """会前准备包(谈判预案/商务洽谈预案/面试准备包)。"""
    ctx = _safe_json(args.context or "{}", {})
    result = assist.prepare(args.type, ctx, output_path=_out(args.output))
    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_hint(args: argparse.Namespace) -> None:
    """会中实时提示卡:读转写片段(文件或 stdin '-'),规则引擎输出提示卡。"""
    if args.transcript == "-":
        transcript = sys.stdin.read()
    elif args.transcript:
        tpath = Path(args.transcript)
        transcript = tpath.read_text(encoding="utf-8") if tpath.exists() else ""
    else:
        transcript = ""
    ctx = _safe_json(args.context or "{}", {})
    result = assist.hint(args.type, transcript, ctx)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(result["card"])


def cmd_followup(args: argparse.Namespace) -> None:
    """会后跟进:跟进节奏写 alerts + 谈判复盘 / 候选人对比与草稿。"""
    ctx = _safe_json(args.context or "{}", {})
    result = assist.followup(args.type, ctx, meeting_id=args.meeting_id or "")
    if result.get("defaulted"):
        print("[提示] 未提供 grade,默认按 B 级,可用 --context 指定 grade", file=sys.stderr)
    print(json.dumps(result, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="一人农业公司 · 会议协同工具箱(meeting 包)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    type_choices = list(config.MEETING_TYPES.keys())

    p_create = sub.add_parser("create", help="创建腾讯会议 + 生成 PPT")
    p_create.add_argument("--type", required=True, choices=type_choices)
    p_create.add_argument("--title", required=True)
    p_create.add_argument("--start", required=True, help="YYYY-MM-DD HH:MM")
    p_create.add_argument("--duration", type=int, default=60)
    p_create.add_argument("--attendees", default="")
    p_create.add_argument("--context", default="{}", help="JSON 上下文,用于生成 PPT")
    p_create.set_defaults(func=cmd_create)

    p_ppt = sub.add_parser("ppt", help="生成 PPT")
    p_ppt.add_argument("--type", required=True, choices=type_choices)
    p_ppt.add_argument("--title", default="")
    p_ppt.add_argument("--context", default="{}")
    p_ppt.add_argument("--output", default="")
    p_ppt.set_defaults(func=cmd_ppt)

    p_analyze = sub.add_parser("analyze", help="分析会议录制(支持 --recording 自动 ASR 或 --transcript 现成文本)")
    p_analyze.add_argument("--type", required=True, choices=type_choices)
    p_analyze.add_argument("--meeting-id", required=True)
    p_analyze.add_argument("--transcript", default="", help="现成转写文本文件路径")
    p_analyze.add_argument("--recording", default="", help="音视频录制文件路径(自动 ASR,优先于 --transcript)")
    p_analyze.add_argument("--context", default="{}")
    p_analyze.add_argument("--terms", default="{}")
    p_analyze.add_argument("--scores", default="",
                           help='人工评分覆盖(JSON,仅 interview 生效),如 \'{"实操表现":5}\'')
    _add_format_arg(p_analyze)
    p_analyze.set_defaults(func=cmd_analyze)

    p_minutes = sub.add_parser("minutes", help="生成会议纪要")
    p_minutes.add_argument("--context", required=True)
    p_minutes.add_argument("--output", default="")
    _add_format_arg(p_minutes)
    p_minutes.set_defaults(func=cmd_minutes)

    p_contract = sub.add_parser("contract", help="生成合同草稿(ima 优先 + 本地模板)")
    p_contract.add_argument("--partner", required=True)
    p_contract.add_argument("--terms", default="{}")
    p_contract.add_argument("--output", default="")
    p_contract.add_argument("--procurement", action="store_true", help="生成采购合同")
    _add_format_arg(p_contract)
    p_contract.set_defaults(func=cmd_contract)

    p_cal = sub.add_parser("calendar", help="生成推进日历")
    p_cal.add_argument("--title", required=True)
    p_cal.add_argument("--milestones", required=True)
    p_cal.add_argument("--output", default="")
    p_cal.set_defaults(func=cmd_calendar)

    p_schedule = sub.add_parser("schedule", help="智能排程推荐")
    p_schedule.add_argument("--type", required=True, choices=type_choices)
    p_schedule.add_argument("--participants", default="")
    p_schedule.add_argument("--duration", type=int, default=60)
    p_schedule.add_argument("--preferred", default="", help="偏好日期,逗号分隔 YYYY-MM-DD")
    p_schedule.set_defaults(func=cmd_schedule)

    p_todos = sub.add_parser("todos", help="检查待办推进(老板启动时用)")
    p_todos.add_argument("--lookahead", type=int, default=3, help="提前几天提醒")
    p_todos.add_argument("--briefing", action="store_true", help="输出可读简报(默认 JSON)")
    p_todos.set_defaults(func=cmd_todos)

    assist_types = ["negotiation", "biz_talk", "interview"]

    p_prepare = sub.add_parser("prepare", help="会前准备包(谈判预案/商务洽谈预案/面试准备包)")
    p_prepare.add_argument("--type", required=True, choices=assist_types)
    p_prepare.add_argument("--context", default="{}", help="JSON 上下文(见 assist.py)")
    p_prepare.add_argument("--output", default="")
    p_prepare.set_defaults(func=cmd_prepare)

    p_hint = sub.add_parser("hint", help="会中实时提示卡(DISC/异议/信号/红线)")
    p_hint.add_argument("--type", required=True, choices=assist_types)
    p_hint.add_argument("--context", default="{}")
    p_hint.add_argument("--transcript", default="", help="转写片段文件路径,'-' 表示从 stdin 读")
    p_hint.add_argument("--json", action="store_true", help="输出机读 JSON(默认人读提示卡)")
    p_hint.set_defaults(func=cmd_hint)

    p_followup = sub.add_parser("followup", help="会后跟进(节奏 alerts + 复盘/候选人对比)")
    p_followup.add_argument("--type", required=True, choices=assist_types)
    p_followup.add_argument("--meeting-id", default="")
    p_followup.add_argument("--context", default="{}")
    p_followup.set_defaults(func=cmd_followup)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
