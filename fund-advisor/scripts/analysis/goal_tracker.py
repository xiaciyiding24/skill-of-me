# -*- coding: utf-8 -*-
"""
投资目标跟踪引擎（v10.2）— 目标管理/达成概率/里程碑/止盈止损纪律，纯标准库零依赖。

提供：
  - required_annualized_return：当前市值 → 目标金额 所需年化
  - probability_of_success：对数正态解析式达成概率（不联网、确定性）
  - build_milestones：等距里程碑 + 当前状态（领先/落后）
  - drawdown_guard：净值序列止盈/止损纪律信号（只提醒不操作）
  - GoalTracker：多目标管理 + 可选 JSON 持久化（tests 用 tmp 目录）
  - quick_goal_report / format_goal_report 一站式

所有函数接受显式输入，数据缺失诚实降级（degraded=True），不编造收益。
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, asdict
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence

__all__ = [
    "Goal", "required_annualized_return", "probability_of_success",
    "build_milestones", "drawdown_guard", "GoalTracker",
    "quick_goal_report", "format_goal_report",
]


@dataclass
class Goal:
    name: str = "投资目标"
    target_amount: float = 1_000_000.0
    current_amount: float = 0.0
    start_date: str = ""      # YYYY-MM-DD，缺省取今天
    deadline: str = ""        # YYYY-MM-DD，必填
    note: str = ""


# ── 纯函数 ──────────────────────────────────────────────

def _finite_number(value) -> bool:
    """True only for finite real numbers; bool is not accepted as an amount."""
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def _parse_date(s: str) -> Optional[date]:
    try:
        return datetime.strptime(s.strip(), "%Y-%m-%d").date()
    except (ValueError, AttributeError):
        return None


def _years_between(start: Optional[date], deadline: Optional[date]) -> float:
    if not start or not deadline or deadline <= start:
        return 0.0
    return (deadline - start).days / 365.25


def required_annualized_return(current: float, target: float, years: float) -> Optional[float]:
    """所需年化收益率；输入非法、期限<=0 或结果超出浮点范围时返回 None。"""
    if not all(_finite_number(v) for v in (current, target, years)):
        return None
    if current <= 0 or target <= 0 or years <= 0:
        return None
    if target <= current:
        return 0.0
    # 用对数域避免 target/current 先溢出；expm1 提升小收益率精度。
    log_growth = (math.log(target) - math.log(current)) / years
    try:
        result = math.expm1(log_growth)
    except OverflowError:
        return None
    return result if math.isfinite(result) else None


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def probability_of_success(current: float, target: float, years: float,
                           mu: float, sigma: float) -> Optional[float]:
    """对数正态解析式达成概率：P(S_T >= target)。

    ln(S_T/S_0) ~ N((mu - σ²/2)T, σ²T)。参数非法或中间结果非有限时返回 None。
    """
    if not all(_finite_number(v) for v in (current, target, years, mu, sigma)):
        return None
    if current <= 0 or target <= 0 or years <= 0 or sigma < 0:
        return None
    if target <= current:
        return 1.0
    log_gap = math.log(target) - math.log(current)
    try:
        drift = (mu - 0.5 * sigma ** 2) * years
        vol = sigma * math.sqrt(years)
    except OverflowError:
        return None
    if not math.isfinite(drift) or not math.isfinite(vol):
        return None
    if vol <= 1e-12:  # 零波动：确定性，改用对数比较避免 exp 溢出
        return 1.0 if log_gap <= mu * years else 0.0
    z = (log_gap - drift) / vol
    if z == float("inf"):
        return 0.0
    if z == float("-inf"):
        return 1.0
    return 1.0 - _norm_cdf(z)


def build_milestones(goal: Goal, steps: int = 4) -> List[Dict]:
    """等距里程碑（按复利路径插值目标金额），标注当前领先/落后"""
    start = _parse_date(goal.start_date) or date.today()
    end = _parse_date(goal.deadline)
    if not end or end <= start or steps < 1:
        return []
    years = _years_between(start, end)
    req = required_annualized_return(goal.current_amount, goal.target_amount, years)
    if req is None:
        return []
    out = []
    for i in range(1, steps + 1):
        frac = i / steps
        t = years * frac
        val = goal.current_amount * (1.0 + req) ** t if req > -1 else goal.current_amount
        d = date.fromordinal(start.toordinal() + int((end - start).days * frac))
        status = "未到"
        if d <= date.today():
            status = "领先" if goal.current_amount >= val else "落后"
        out.append({"step": i, "date": d.strftime("%Y-%m-%d"),
                    "expected_value": round(val, 2), "status": status})
    return out


def drawdown_guard(nav_series: Sequence[float],
                   take_profit_pct: float = 20.0,
                   stop_loss_pct: float = -15.0,
                   cost_basis: Optional[float] = None) -> Dict:
    """止盈止损纪律信号（只提醒，不自动操作）。

    返回 {signal, gain_pct, from_peak_pct, actions, degraded}。
    """
    if not nav_series or len(nav_series) < 2:
        return {"signal": "数据不足", "degraded": True, "actions": []}
    if not all(_finite_number(v) and v > 0 for v in nav_series):
        return {"signal": "数据不足", "degraded": True, "actions": [],
                "note": "净值序列含非有限值或非正数"}
    if not _finite_number(take_profit_pct) or not _finite_number(stop_loss_pct):
        return {"signal": "数据不足", "degraded": True, "actions": [],
                "note": "止盈止损阈值须为有限数值"}
    if cost_basis is not None and (not _finite_number(cost_basis) or cost_basis <= 0):
        return {"signal": "数据不足", "degraded": True, "actions": [],
                "note": "成本基线须为正数"}
    base = cost_basis if cost_basis and cost_basis > 0 else nav_series[0]
    last = nav_series[-1]
    gain = (last / base - 1.0) * 100.0 if base > 0 else 0.0
    peak = max(nav_series)
    from_peak = (last / peak - 1.0) * 100.0 if peak > 0 else 0.0
    actions = []
    signal = "持有"
    if gain >= take_profit_pct:
        signal = "止盈提醒"
        actions.append(f"累计收益 {gain:.1f}% 已达止盈线 {take_profit_pct:.0f}%，建议分批止盈锁定收益")
    elif gain <= stop_loss_pct:
        signal = "止损提醒"
        actions.append(f"累计收益 {gain:.1f}% 已触及止损线 {stop_loss_pct:.0f}%，建议评估是否止损")
    elif from_peak <= -10.0:
        signal = "回撤关注"
        actions.append(f"距高点回撤 {from_peak:.1f}%，建议检视持仓逻辑是否变化")
    return {"signal": signal, "gain_pct": round(gain, 2),
            "from_peak_pct": round(from_peak, 2), "actions": actions,
            "degraded": False}


# ── 多目标管理器 ──────────────────────────────────────────────

class GoalTracker:
    """多目标管理。persist_path 为 None 时纯内存（测试友好）"""

    def __init__(self, persist_path: Optional[Path] = None):
        self.persist_path = Path(persist_path) if persist_path else None
        self.goals: List[Goal] = []
        if self.persist_path and self.persist_path.exists():
            try:
                raw = json.loads(self.persist_path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict) or not isinstance(raw.get("goals", []), list):
                    raise ValueError("goals 须为列表")
                self.goals = [Goal(**g) for g in raw.get("goals", [])
                              if isinstance(g, dict)]
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                self.goals = []

    def _save(self):
        if self.persist_path:
            self.persist_path.parent.mkdir(parents=True, exist_ok=True)
            self.persist_path.write_text(
                json.dumps({"goals": [asdict(g) for g in self.goals]},
                           ensure_ascii=False, indent=1),
                encoding="utf-8")

    def add_goal(self, goal: Goal) -> bool:
        if not isinstance(goal, Goal) or not goal.deadline or _parse_date(goal.deadline) is None:
            return False
        if (not _finite_number(goal.target_amount) or goal.target_amount <= 0
                or not _finite_number(goal.current_amount) or goal.current_amount < 0):
            return False
        self.goals = [g for g in self.goals if g.name != goal.name]
        self.goals.append(goal)
        self._save()
        return True

    def update_progress(self, name: str, current_amount: float) -> bool:
        if not _finite_number(current_amount) or current_amount < 0:
            return False
        for g in self.goals:
            if g.name == name:
                g.current_amount = current_amount
                self._save()
                return True
        return False

    def remove_goal(self, name: str) -> bool:
        before = len(self.goals)
        self.goals = [g for g in self.goals if g.name != name]
        if len(self.goals) != before:
            self._save()
            return True
        return False

    def report(self, name: str, mu: float = 0.06, sigma: float = 0.15) -> Dict:
        """单目标体检：进度/所需年化/达成概率/里程碑"""
        g = next((x for x in self.goals if x.name == name), None)
        if g is None:
            return {"degraded": True, "note": f"未找到目标「{name}」"}
        return quick_goal_report(g, mu=mu, sigma=sigma)

    def list_goals(self) -> List[Dict]:
        return [asdict(g) for g in self.goals]


# ── 一站式 ──────────────────────────────────────────────

def quick_goal_report(goal: Goal, mu: float = 0.06, sigma: float = 0.15) -> Dict:
    """单目标一站式报告（达成概率默认假设 6% 年化/15% 波动，如实标注）"""
    start = _parse_date(goal.start_date) or date.today()
    end = _parse_date(goal.deadline)
    if not end:
        return {"degraded": True, "note": "缺少合法的截止日期（YYYY-MM-DD）"}
    if (not _finite_number(goal.target_amount) or goal.target_amount <= 0
            or not _finite_number(goal.current_amount) or goal.current_amount < 0):
        return {"degraded": True, "note": "目标金额须为正数，当前金额须为非负有限数"}
    if end <= start:
        return {"degraded": True, "note": "截止日期必须晚于开始日期"}
    if end <= date.today():
        return {"degraded": True, "note": "截止日期已过，请更新目标期限"}
    years = _years_between(start, end)
    req = required_annualized_return(goal.current_amount, goal.target_amount, years)
    prob = probability_of_success(goal.current_amount, goal.target_amount, years, mu, sigma)
    progress = (goal.current_amount / goal.target_amount
                if goal.target_amount > 0 else 0.0)
    gap = max(goal.target_amount - goal.current_amount, 0.0)
    return {
        "name": goal.name,
        "progress": round(min(progress, 1.0), 4),
        "gap": round(gap, 2),
        "years_left": round(years, 2),
        "required_annualized": round(req, 4) if req is not None else None,
        "probability_of_success": round(prob, 4) if prob is not None else None,
        "probability_assumption": f"mu={mu:.1%}, sigma={sigma:.1%}",
        "milestones": build_milestones(goal),
        "feasible": (req is not None and req < 0.5),  # 所需年化 >50% 视为不切实际
        "degraded": False,
    }


def format_goal_report(rep: Dict) -> str:
    if rep.get("degraded"):
        return f"⚠️ 目标跟踪降级：{rep.get('note', '数据不足')}"
    lines = [f"🎯 目标「{rep['name']}」进度 {rep['progress'] * 100:.1f}%"]
    lines.append(f"缺口 {rep['gap']:,.0f} 元 | 剩余 {rep['years_left']:.1f} 年")
    if rep["required_annualized"] is not None:
        lines.append(f"所需年化 {rep['required_annualized'] * 100:.1f}%")
    if rep["probability_of_success"] is not None:
        lines.append(f"达成概率约 {rep['probability_of_success'] * 100:.0f}%"
                     f"（假设 {rep['probability_assumption']}）")
    if not rep.get("feasible", True):
        lines.append("⚠️ 所需年化过高，建议提高投入或延长期限")
    for ms in rep.get("milestones", [])[:4]:
        lines.append(f"  · {ms['date']} 应达 {ms['expected_value']:,.0f}（{ms['status']}）")
    lines.append("⚠️ 仅供学习参考，不构成投资建议")
    return "\n".join(lines)
