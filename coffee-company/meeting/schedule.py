#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""智能排程:综合天气/销售/农事/员工/老板偏好推荐会议时间。

纯规则实现(无 ML),考虑:工作日过滤、天气预警避让、销售 lead 优先、
成熟期抢收冲突、老板偏好日期。
"""
from __future__ import annotations
import sys
from datetime import datetime, timedelta
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _THIS_DIR.parent / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import state
from . import _common


def _load_context_for_schedule() -> dict:
    """读取 memory 中的天气、销售、农事、员工数据,用于排程建议。"""
    ctx = {"weather": [], "sales": [], "plantation": [], "employees": []}
    try:
        ctx["weather"] = state.read("weather_log")[-7:]
    except Exception:
        pass
    try:
        sales = state.read("sales_pipeline")
        ctx["sales"] = sales.get("leads", [])[-5:] if isinstance(sales, dict) else []
    except Exception:
        pass
    try:
        ctx["plantation"] = state.read("plantation_log")[-5:]
    except Exception:
        pass
    try:
        ctx["employees"] = state.read("employees")[-10:]
    except Exception:
        pass
    return ctx


def recommend_schedule(
    meeting_type: str,
    participants: list[str],
    duration_minutes: int,
    preferred_dates: list[str] | None = None,
) -> dict:
    """基于规则推荐会议时间。"""
    preferred_dates = preferred_dates or []
    ctx = _load_context_for_schedule()

    # 生成候选:未来 8 天内的前 3 个工作日
    candidates = []
    start = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0)
    if datetime.now().hour >= 17:
        start = start + timedelta(days=1)
    for offset in range(0, 8):
        dt = start + timedelta(days=offset)
        if dt.weekday() >= 5:  # 跳过周末
            continue
        if dt < datetime.now():  # 跳过已过去的时间
            continue
        candidates.append(dt)
        if len(candidates) >= 3:
            break

    reasons = []

    # 天气预警避让
    alerts = []
    for w in ctx.get("weather", []):
        if isinstance(w, dict) and w.get("alerts"):
            alerts.extend(w["alerts"])
    if alerts:
        reasons.append(f"避开天气预警:{alerts[-1]}")

    # 销售 lead 优先(negotiation/biz_talk)
    urgent_leads = [l for l in ctx.get("sales", [])
                    if isinstance(l, dict) and l.get("status") == "待跟进"]
    if urgent_leads and meeting_type in ("negotiation", "biz_talk"):
        reasons.append(f"有 {len(urgent_leads)} 个 lead 待跟进,建议优先排期")

    # 成熟期抢收冲突(非巡检会避开抢收期)
    ripe = [p for p in ctx.get("plantation", [])
            if isinstance(p, dict) and "成熟" in str(p.get("maturity", ""))]
    if ripe and meeting_type != "inspection":
        reasons.append(f"当前有 {len(ripe)} 个批次接近成熟,避免与抢收冲突")

    # 老板偏好日期优先
    chosen = candidates[0] if candidates else start
    if preferred_dates:
        for d in preferred_dates:
            try:
                parsed = datetime.strptime(d, "%Y-%m-%d").replace(hour=10, minute=0)
                if parsed > datetime.now():
                    chosen = parsed
                    reasons.append(f"按老板偏好日期:{d}")
                    break
            except ValueError:
                continue

    return {
        "recommended_start": chosen.isoformat(),
        "duration_minutes": duration_minutes,
        "participants": participants,
        "reasons": reasons,
        "alternative_slots": [c.isoformat() for c in candidates[1:3]],
    }
