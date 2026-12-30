#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""会议分析流水线:从转写文本抽取决策/行动/风险 -> 生成报告/纪要/合同/日历 -> 写库 + 知识库沉淀。

10 个 analyze_* 函数对应 10 类会议分析路径(另有 weekly/monthly/morning 复用 board 分析)。
抽取策略:关键词规则(默认) + LLM 辅助(可选,预留接口)。
"""
from __future__ import annotations
import sys
from datetime import datetime
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _THIS_DIR.parent / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import state
from . import _common, reports, contract, calendar, scorecard


# ---------------------------------------------------------------------------
# 决策/行动/风险抽取
# ---------------------------------------------------------------------------
_DECISION_KEYWORDS = ("决定", "确定", "定为", "采用", "通过", "同意", "首批", "单价", "签约", "发货", "敲定", "确认")
_ACTION_KEYWORDS = ("需要", "待办", "负责", "务必", "之前完成", "前寄出", "前签署", "前发货", "安排", "跟进", "推进")
_RISK_KEYWORDS = ("风险", "不足", "缺乏", "未接触", "可能", "隐患", "延期", "逾期", "担心", "不确定")


def _extract_decisions_actions_risks(transcript: str, meeting_type: str) -> tuple[list, list, list]:
    """从转写文本抽取决策/行动/风险。关键词规则版。

    按会议类型微调关键词权重:
      - interview: 侧重录取/试用/培训相关决策
      - procurement: 侧重采购量/单价/交货相关决策
      - emergency: 风险一律标 urgent
    LLM 辅助升级路径:若配置了 OPENAI_API_KEY 等,可改用 LLM 抽取(预留)。
    """
    decisions, actions, risks = [], [], []
    lines = [l.strip() for l in transcript.splitlines() if l.strip()]

    # 按会议类型追加领域关键词
    type_keywords = {
        "interview": ("录用", "试用", "到岗", "入职"),
        "negotiation": ("单价", "首批", "折扣", "签约"),
        "procurement": ("采购", "交货", "账期", "付款"),
        "emergency": ("撤离", "加固", "抢收", "停工"),
    }
    extra_decision_kw = type_keywords.get(meeting_type, ())

    for line in lines:
        low = line.lower()
        if any(k in low for k in _DECISION_KEYWORDS) or any(k in low for k in extra_decision_kw):
            decisions.append(line)
        if any(k in low for k in _ACTION_KEYWORDS):
            actions.append(line)
        if any(k in low for k in _RISK_KEYWORDS):
            risks.append(line)

    decisions = list(dict.fromkeys(decisions))[:10]
    actions = list(dict.fromkeys(actions))[:10]
    risks = list(dict.fromkeys(risks))[:10]

    if not decisions:
        decisions = ["本次未明确提取到决策"]
    if not risks:
        risks = ["本次未明确提取到风险"]
    return decisions, actions, risks


def _alert_from_todo(todo: dict, meeting_type: str, prefix: str = "") -> None:
    """从待办 dict 追加 alert。"""
    _common.append_alert(
        level="info",
        agent=_common.owner_of(meeting_type),
        msg=f"{prefix}{todo.get('date', '')} | {todo.get('task', '')} | 负责人:{todo.get('owner', '')}",
        due=todo.get("date", ""),
        title=todo.get("task", "")[:40],
    )


# ---------------------------------------------------------------------------
# 10 个 analyze_* 函数
# ---------------------------------------------------------------------------
def analyze_interview(meeting_id, transcript, role, candidate, fmt="md", scores=None) -> dict:
    """面试分析:评分改由 scorecard 启发式计算(支持 scores 人工覆盖),不再硬编码。"""
    decisions, actions, risks = _extract_decisions_actions_risks(transcript, "interview")
    result = scorecard.score_interview(transcript, role=role, override=scores)
    flat_scores = {dim: info["score"] for dim, info in result.items()}
    evidence = {dim: info["evidence"] for dim, info in result.items()}

    ranked = sorted(result.items(), key=lambda kv: kv[1]["score"], reverse=True)
    hi_dim, hi_info = ranked[0]
    lo_dim, lo_info = ranked[-1]
    summary = (f"候选人 {candidate} 面试:{hi_dim}最强({hi_info['score']}/5),"
               f"{lo_dim}相对偏弱({lo_info['score']}/5);详见证据句。")
    if not any(k in transcript for k in ("采收", "饲喂", "防疫", "田间", "大棚", "养殖")):
        risks.append("一线操作细节未在面试中充分展开,建议安排 1 周跟岗验证")

    avg = round(sum(flat_scores.values()) / len(flat_scores), 2)
    if avg >= 4.0:
        recommendation = f"🟢 建议录用(启发式均分 {avg}/5),试用期 2 个月"
    elif avg >= 3.2:
        recommendation = f"🟡 建议复试或带条件录用(启发式均分 {avg}/5)"
    else:
        recommendation = f"🔴 建议不录用(启发式均分 {avg}/5)"

    note = "⚠️ 启发式评分仅供参考,请老板结合录制复核"
    paths = reports.generate_interview_report(
        candidate, role, flat_scores, summary, recommendation, risks,
        fmt=fmt, evidence=evidence, note=note)

    state.append("meetings", {
        "meeting_id": meeting_id, "type": "interview",
        "candidate": candidate, "role": role,
        "status": "analyzed", "report": paths,
    })
    _common.append_alert("info", "HR",
                         f"面试报告已生成:{candidate}({role}),请确认是否录用",
                         title=f"面试报告:{candidate}")
    _common.write_meeting_kb(
        meeting_id, "interview", _common.today_str(),
        decisions=[f"面试 {candidate}({role})"],
        actions=[{"task": f"确认是否录用 {candidate}", "owner": "老板", "due": "待定", "status": "pending"}],
        risks=risks, people=[candidate], tags=["HR", "面试"],
    )
    return paths


def analyze_negotiation(meeting_id, partner, transcript, terms, fmt="md") -> dict:
    decisions, actions, risks = _extract_decisions_actions_risks(transcript, "negotiation")
    agreements = [
        f"首批采购 {terms.get('quantity','100')}kg {terms.get('sku','当前批次')}",
        f"单价 ¥ {terms.get('price_cny','420')}/kg",
    ]
    if decisions[0].startswith("本次未"):
        decisions = agreements
    unresolved = terms.get("unresolved", [])
    todos = terms.get("todos", [])
    minutes_paths = reports.generate_minutes(
        partner, ["我方", partner], agreements, unresolved, todos,
        decisions=decisions, risks=risks, fmt=fmt)
    contract_paths = contract.generate_contract(partner, terms, fmt=fmt)
    cal_path = calendar.generate_calendar_md(f"{partner} 合作推进", todos)

    state.append("meetings", {
        "meeting_id": meeting_id, "type": "negotiation", "partner": partner,
        "status": "closed", "minutes": minutes_paths,
        "contract": contract_paths, "calendar": str(cal_path),
    })
    for t in todos:
        _alert_from_todo(t, "negotiation")
    _common.write_meeting_kb(
        meeting_id, "negotiation", _common.today_str(),
        decisions=decisions, actions=todos, risks=risks,
        people=[partner], tags=["销售", "合同"],
    )
    return {"minutes": minutes_paths, "contract": contract_paths, "calendar": str(cal_path)}


def analyze_biz_talk(meeting_id, partner, transcript, terms, fmt="md") -> dict:
    """商务洽谈分析:纪要 + MOU 草稿 + 推进日历,todos 逐条写 alerts。"""
    decisions, actions, risks = _extract_decisions_actions_risks(transcript, "biz_talk")
    agreements = terms.get("agreements", [f"合作模式:{terms.get('model', '待定')}"])
    unresolved = terms.get("unresolved", [])
    # 兼容待办里的 due 键:统一补成日历/alerts 使用的 date 键
    todos = [{**t, "date": t.get("date") or t.get("due", "")} for t in terms.get("todos", [])]
    minutes_paths = reports.generate_minutes(
        partner, ["我方", partner], agreements, unresolved, todos,
        decisions=decisions, risks=risks, fmt=fmt)
    mou_paths = reports.generate_mou_draft(partner, terms, fmt=fmt)
    cal_path = calendar.generate_calendar_md(f"{partner} 商务洽谈推进", todos)

    state.append("meetings", {
        "meeting_id": meeting_id, "type": "biz_talk", "partner": partner,
        "status": "closed", "minutes": minutes_paths,
        "mou": mou_paths, "calendar": str(cal_path),
    })
    for t in todos:
        _alert_from_todo(t, "biz_talk")
    _common.write_meeting_kb(
        meeting_id, "biz_talk", _common.today_str(),
        decisions=decisions, actions=todos, risks=risks,
        people=[partner], tags=["销售", "商务洽谈"],
    )
    return {"minutes": minutes_paths, "mou": mou_paths, "calendar": str(cal_path)}


def analyze_procurement(meeting_id, partner, transcript, terms, fmt="md") -> dict:
    decisions, actions, risks = _extract_decisions_actions_risks(transcript, "procurement")
    agreements = [
        f"采购物资:{terms.get('sku','???')}",
        f"单价:¥ {terms.get('price_cny','???')}",
        f"数量:{terms.get('quantity','???')}",
    ]
    if decisions[0].startswith("本次未"):
        decisions = agreements
    todos = terms.get("todos", [])
    minutes_paths = reports.generate_minutes(
        partner, ["我方", partner], agreements, [], todos,
        decisions=decisions, risks=risks, fmt=fmt)
    contract_paths = contract.generate_contract(partner, terms, procurement=True, fmt=fmt)
    cal_path = calendar.generate_calendar_md(f"{partner} 采购推进", todos)

    state.append("meetings", {
        "meeting_id": meeting_id, "type": "procurement", "partner": partner,
        "status": "closed", "minutes": minutes_paths,
        "contract": contract_paths, "calendar": str(cal_path),
    })
    _common.write_meeting_kb(
        meeting_id, "procurement", _common.today_str(),
        decisions=decisions, actions=todos, risks=risks,
        people=[partner], tags=["采购", "合同"],
    )
    return {"minutes": minutes_paths, "contract": contract_paths, "calendar": str(cal_path)}


def analyze_board(meeting_id, period, transcript, ctx, fmt="md") -> dict:
    decisions, actions, risks = _extract_decisions_actions_risks(transcript, "board")
    attendees = ctx.get("attendees", ["老板", "综合分析"])
    todos = ctx.get("todos", [])
    minutes_paths = reports.generate_minutes(
        period, attendees, [], [], todos, decisions=decisions, risks=risks, fmt=fmt)
    state.append("meetings", {
        "meeting_id": meeting_id, "type": "board", "period": period,
        "status": "closed", "minutes": minutes_paths,
    })
    for t in todos:
        _alert_from_todo(t, "board")
    _common.write_meeting_kb(
        meeting_id, "board", _common.today_str(),
        decisions=decisions, actions=todos, risks=risks,
        people=attendees, tags=["经营", period],
    )
    return {"minutes": minutes_paths}


def analyze_inspection(meeting_id, batch, transcript, ctx, fmt="md") -> dict:
    checklist = ctx.get("checklist", [])
    actions = ctx.get("actions", [])
    paths = reports.generate_inspection_report(batch, ctx.get("block", ""), checklist, actions, fmt=fmt)
    state.append("meetings", {
        "meeting_id": meeting_id, "type": "inspection", "batch": batch,
        "status": "closed", "report": paths,
    })
    for a in actions:
        _alert_from_todo(a, "inspection")
    _common.write_meeting_kb(
        meeting_id, "inspection", _common.today_str(),
        decisions=[f"完成 {batch} 远程巡检"], actions=actions, risks=[],
        people=ctx.get("attendees", []), tags=["种植", "巡检"],
    )
    return {"report": paths}


def analyze_creative_review(meeting_id, transcript, ctx, fmt="md") -> dict:
    items = ctx.get("items", [])
    paths = reports.generate_creative_review_report(items, fmt=fmt)
    state.append("meetings", {
        "meeting_id": meeting_id, "type": "creative_review",
        "status": "closed", "report": paths,
    })
    for item in items:
        if item.get("verdict") == "modify":
            _common.append_alert("info", _common.owner_of("creative_review"),
                                 f"素材修改:{item.get('name')} 负责人:{item.get('owner')} 截止:{item.get('due')}",
                                 due=item.get("due", ""), title=f"素材修改:{item.get('name')}")
    _common.write_meeting_kb(
        meeting_id, "creative_review", _common.today_str(),
        decisions=[f"{i.get('name')}: {i.get('verdict')}" for i in items],
        actions=[{"task": f"修改 {i.get('name')}", "owner": i.get("owner"),
                  "due": i.get("due"), "status": "pending"} for i in items if i.get("verdict") == "modify"],
        risks=[], people=ctx.get("attendees", []), tags=["营销", "审片"],
    )
    return {"report": paths}


def analyze_rnd_review(meeting_id, transcript, ctx, fmt="md") -> dict:
    skus = ctx.get("skus", [])
    decisions = [f"{s.get('name')}: {s.get('verdict', '待决议')}" for s in skus]
    actions = []
    for s in skus:
        if s.get("verdict") == "通过":
            actions.append({"task": f"推进 {s.get('name')} 上市", "owner": "研发",
                            "due": s.get("launch_date", "待定"), "status": "pending"})
    minutes_paths = reports.generate_minutes(
        "新品研发评审会", ctx.get("attendees", ["研发", "营销", "销售", "老板"]),
        [], [], actions, decisions=decisions, risks=ctx.get("risks", []), fmt=fmt)
    state.append("meetings", {
        "meeting_id": meeting_id, "type": "rnd_review",
        "status": "closed", "minutes": minutes_paths,
    })
    for a in actions:
        _alert_from_todo(a, "rnd_review")
    _common.write_meeting_kb(
        meeting_id, "rnd_review", _common.today_str(),
        decisions=decisions, actions=actions, risks=ctx.get("risks", []),
        people=ctx.get("attendees", []), tags=["研发", "新品"],
    )
    return {"minutes": minutes_paths}


def analyze_emergency(meeting_id, alert, transcript, ctx, fmt="md") -> dict:
    tasks = ctx.get("tasks", [])
    paths = reports.generate_emergency_report(alert, tasks, fmt=fmt)
    state.append("meetings", {
        "meeting_id": meeting_id, "type": "emergency", "alert": alert,
        "status": "closed", "report": paths,
    })
    for t in tasks:
        _common.append_alert("urgent", _common.owner_of("emergency"),
                             f"[应急] {t.get('date','')} | {t.get('task','')} | 负责人:{t.get('owner','')}",
                             due=t.get("date", ""), title=f"[应急]{t.get('task','')[:35]}")
    _common.write_meeting_kb(
        meeting_id, "emergency", _common.today_str(),
        decisions=[f"启动 {alert} 应急响应"], actions=tasks,
        risks=ctx.get("risks", []), people=ctx.get("attendees", []),
        tags=["应急", "天气"],
    )
    return {"report": paths}


def analyze_roadshow(meeting_id, transcript, ctx, fmt="md") -> dict:
    decisions, actions, risks = _extract_decisions_actions_risks(transcript, "roadshow")
    minutes_paths = reports.generate_minutes(
        f"投资人路演 · {ctx.get('purpose','融资')}",
        ctx.get("attendees", ["老板", "投资人"]),
        ctx.get("agreements", []), ctx.get("unresolved", []),
        ctx.get("todos", []), decisions=decisions, risks=risks, fmt=fmt)
    state.append("meetings", {
        "meeting_id": meeting_id, "type": "roadshow",
        "status": "closed", "minutes": minutes_paths,
    })
    _common.write_meeting_kb(
        meeting_id, "roadshow", _common.today_str(),
        decisions=decisions, actions=ctx.get("todos", []), risks=risks,
        people=ctx.get("attendees", []), tags=["融资", "路演"],
    )
    return {"minutes": minutes_paths}


# 类型 -> analyzer 分发表
ANALYZERS = {
    "interview": analyze_interview,
    "negotiation": analyze_negotiation,
    "biz_talk": analyze_biz_talk,
    "procurement": analyze_procurement,
    "board": analyze_board,
    "inspection": analyze_inspection,
    "creative_review": analyze_creative_review,
    "rnd_review": analyze_rnd_review,
    "emergency": analyze_emergency,
    "roadshow": analyze_roadshow,
}
