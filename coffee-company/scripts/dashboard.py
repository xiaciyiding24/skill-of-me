#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""农业经营仪表盘(dashboard.py · v4.1)

日/周/月报统一按农业口径:
- 库存按产品类别汇总(农产品/加工品/农资/饲料…)
- 营收按农业渠道识别(config.AGRI_REVENUE_CHANNELS)
- 周报看生产(种植面积/存栏/本周采收出栏)
- 月报看利润、农业收入占比、循环农业节省、现金流 runway

Usage: python dashboard.py [--weekly | --monthly] [--export-md]
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

import circular_agriculture
import config
import finance
import inventory
import state


def _num(v, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _transactions() -> list[dict]:
    finance = state.read("finance")
    if not isinstance(finance, dict):
        return []
    return [t for t in finance.get("transactions", []) if isinstance(t, dict)]


def _date_of(t: dict) -> str:
    return str(t.get("date", ""))[:10]


def _in_period(t: dict, period: str) -> bool:
    """period 字段或 date 前缀命中均算,兼容两种录入方式。"""
    return finance.in_period(t, period)


def _sum(rows: list[dict]) -> float:
    return round(sum(_num(t.get("amount_cny")) for t in rows), 2)


def _agri_revenue(rows: list[dict]) -> list[dict]:
    return [t for t in rows
            if t.get("type") == "收入"
            and (t.get("channel") in config.AGRI_REVENUE_CHANNELS
                 or t.get("category") in config.AGRI_REVENUE_CHANNELS)]


def _agri_expense(rows: list[dict]) -> list[dict]:
    return [t for t in rows
            if t.get("type") == "支出"
            and t.get("category") in config.AGRI_EXPENSE_CATEGORIES]


def _active_crops() -> list[dict]:
    return [p for p in state.read("plantation_log")
            if isinstance(p, dict) and p.get("type") == "crop"
            and p.get("status") not in ("harvested", "done", "closed")]


def _active_livestock() -> list[dict]:
    return [b for b in state.read("livestock_log")
            if isinstance(b, dict) and b.get("type") == "livestock"
            and b.get("status") not in ("sold", "done", "closed")]


def _cash() -> dict:
    finance = state.read("finance")
    cash = finance.get("cash_balance", {}) if isinstance(finance, dict) else {}
    return cash if isinstance(cash, dict) else {}


def _overdue_receivables() -> list[dict]:
    finance = state.read("finance")
    if not isinstance(finance, dict):
        return []
    return [r for r in finance.get("receivables", [])
            if isinstance(r, dict) and r.get("status") == "逾期"]


def _active_alerts() -> list[dict]:
    return [a for a in state.read("alerts")
            if isinstance(a, dict) and not a.get("resolved")]


def _runway_text(cash_cny: float, monthly_burn: float) -> str:
    if monthly_burn <= 0:
        return "—"
    months = cash_cny / monthly_burn
    warn = config.FINANCE_THRESHOLDS["runway_months_warning"]
    return f"{months:.1f} 月" + (" ⚠️" if months < warn else "")


def daily_report() -> str:
    company = state.read("company_state")
    name = (company.get("company", {}) if isinstance(company, dict) else {}).get("name", "农业公司")
    today = date.today()
    yesterday = (today - timedelta(days=1)).isoformat()
    period = today.strftime("%Y-%m")

    txns = _transactions()
    cash = _cash()
    stock = inventory.stock_summary(as_of=today)
    week_end = (today + timedelta(days=3)).isoformat()
    harvest = [p for p in _active_crops()
               if today.isoformat() <= str(p.get("expected_harvest_date", ""))[:10] <= week_end]

    lines = [
        f"# 📊 日报 - {today.isoformat()}",
        f"*{name}*",
        "",
        "## 库存",
    ]
    if stock["by_category"]:
        for cat, qty in sorted(stock["by_category"].items(), key=lambda x: -x[1]):
            lines.append(f"- {cat}: {qty:,.1f} kg")
    else:
        lines.append("- 暂无库存记录")
    for b in stock["expiring_batches"][:3]:
        tag = "已过期" if b["days_left"] < 0 else f"{b['days_left']} 天后到期"
        lines.append(f"- ⚠️ {b['product']} / {b['batch_id']} {b['quantity_kg']:g}kg({tag})")

    lines += [
        "",
        "## 现金流",
        f"- 余额: ¥{_num(cash.get('cny')):,.0f}",
        f"- 昨日收入: ¥{_sum([t for t in txns if t.get('type') == '收入' and _date_of(t) == yesterday]):,.0f}",
        f"- 昨日支出: ¥{_sum([t for t in txns if t.get('type') == '支出' and _date_of(t) == yesterday]):,.0f}",
        f"- 本月收入: ¥{_sum([t for t in txns if t.get('type') == '收入' and _in_period(t, period)]):,.0f}",
        f"- 本月支出: ¥{_sum([t for t in txns if t.get('type') == '支出' and _in_period(t, period)]):,.0f}",
        "",
    ]

    if harvest:
        lines.append("## 农事")
        for p in harvest:
            lines.append(f"- 准备采收:{p.get('crop', '')} · {p.get('plot_id', '')} "
                         f"{_num(p.get('area_mu')):.1f} 亩,预计 {p.get('expected_harvest_date', '')}")
        lines.append("")

    overdue = _overdue_receivables()
    if overdue:
        lines.append("## 🚨 逾期应收")
        for r in overdue:
            lines.append(f"- {r.get('buyer', '?')}: ¥{_num(r.get('amount_cny')):,.0f}"
                         f"(逾期 {int(_num(r.get('overdue_days')))} 天)")
        lines.append("")

    alerts = _active_alerts()
    if alerts:
        lines.append("## ⚠️ 活动告警")
        for a in alerts[:10]:
            icon = "🚨" if a.get("level") == "urgent" else "⚠️"
            lines.append(f"- {icon} [{a.get('source', '?')}] {a.get('title', '')}:{a.get('detail', '')}")
        lines.append("")

    lines += ["---", "*Generated by 综合分析 Agent*"]
    return "\n".join(lines)


def weekly_report() -> str:
    today = date.today()
    period = today.strftime("%Y-%m")
    week_start = (today - timedelta(days=today.weekday())).isoformat()
    week_end = today.isoformat()

    txns = _transactions()
    week_txns = [t for t in txns if week_start <= _date_of(t) <= week_end]
    week_income = _sum([t for t in week_txns if t.get("type") == "收入"])
    week_expense = _sum([t for t in week_txns if t.get("type") == "支出"])

    crops = _active_crops()
    livestock = _active_livestock()
    crop_area = sum(_num(p.get("area_mu")) for p in crops)
    head = sum(int(_num(b.get("survive_head") or b.get("count_head"))) for b in livestock)
    harvest = [p for p in crops
               if week_start <= str(p.get("expected_harvest_date", ""))[:10] <= week_end]
    slaughter = [b for b in livestock
                 if week_start <= str(b.get("expected_slaughter_date", ""))[:10] <= week_end]

    cash_cny = _num(_cash().get("cny"))
    month_expense = _sum([t for t in txns if t.get("type") == "支出" and _in_period(t, period)])
    monthly_burn = max(month_expense, week_expense * 4.3, 0)

    lines = [
        f"# 📊 周报 ({week_start} ~ {week_end})",
        "",
        "## 营收",
        f"- 收入: ¥{week_income:,.0f}",
        f"- 支出: ¥{week_expense:,.0f}",
        f"- 净额: ¥{week_income - week_expense:,.0f}",
        "",
        "## 生产",
        f"- 在种地块: {len(crops)} 块 / {crop_area:.1f} 亩",
        f"- 在养批次: {len(livestock)} 批 / {head} 头(只)",
        f"- 本周采收: {len(harvest)} 个地块",
        f"- 本周出栏: {len(slaughter)} 个批次",
        "",
        "## 现金流",
        f"- 现金: ¥{cash_cny:,.0f}",
        f"- 本月支出: ¥{month_expense:,.0f}",
        f"- Runway: {_runway_text(cash_cny, monthly_burn)}",
        "",
        "---",
        "*Generated by 综合分析 Agent*",
    ]
    return "\n".join(lines)


def monthly_report() -> str:
    company = state.read("company_state")
    information = company if isinstance(company, dict) else {}
    company_info = information.get("company", {})
    if not isinstance(company_info, dict):
        company_info = {}
    today = date.today()
    period = today.strftime("%Y-%m")

    txns = _transactions()
    month_txns = [t for t in txns if _in_period(t, period)]
    month_income = _sum([t for t in month_txns if t.get("type") == "收入"])
    month_expense = _sum([t for t in month_txns if t.get("type") == "支出"])
    profit = month_income - month_expense
    margin = profit / month_income * 100 if month_income > 0 else 0

    agri_rev_rows = _agri_revenue(month_txns)
    agri_exp_rows = _agri_expense(month_txns)
    agri_revenue = _sum(agri_rev_rows)
    agri_expense = _sum(agri_exp_rows)
    agri_ratio = agri_revenue / month_income * 100 if month_income > 0 else 0

    crops = _active_crops()
    livestock = _active_livestock()
    crop_area = sum(_num(p.get("area_mu")) for p in crops)
    head = sum(int(_num(b.get("survive_head") or b.get("count_head"))) for b in livestock)
    stock = inventory.stock_summary(as_of=today)

    synergy = None
    if crops or livestock:
        synergy = circular_agriculture.calc_synergy_benefit(
            [{"crop": p.get("crop", ""), "area_mu": _num(p.get("area_mu"))} for p in crops],
            [{"species": b.get("species", ""),
              "count_head": int(_num(b.get("survive_head") or b.get("count_head")))} for b in livestock],
        )

    employees = [e for e in state.read("employees")
                 if isinstance(e, dict) and e.get("status") == "active"]
    per_capita = month_income / len(employees) if employees else 0

    quarterly_goal = information.get("quarterly_goal", {})
    quarterly_target = _num(quarterly_goal.get("revenue_target_cny")) if isinstance(quarterly_goal, dict) else 0
    monthly_target = quarterly_target / 3
    gap_pct = (month_income - monthly_target) / monthly_target * 100 if monthly_target > 0 else 0

    lines = [
        f"# 📊 月报 - {period}",
        f"*{company_info.get('name', '农业公司')}*",
        "",
        "## 💰 营收",
        f"- 总收入: ¥{month_income:,.0f}"
        + (f"(目标 ¥{monthly_target:,.0f},差距 {gap_pct:+.1f}%)" if monthly_target else ""),
        f"- 总支出: ¥{month_expense:,.0f}",
        f"- 净利润: ¥{profit:,.0f}",
        f"- 利润率: {margin:.1f}%",
        "",
        "## 🌱 农业经营",
        f"- 种植: {len(crops)} 地块 / {crop_area:.1f} 亩",
        f"- 养殖: {len(livestock)} 批次 / {head} 头(只)",
        f"- 库存: {stock['total_quantity_kg']:,.1f} kg"
        + (f"(临期 {len(stock['expiring_batches'])} 批)" if stock["expiring_batches"] else ""),
        f"- 农业收入: ¥{agri_revenue:,.0f}(占比 {agri_ratio:.1f}%)",
        f"- 农业支出: ¥{agri_expense:,.0f}",
        f"- 农业毛利(估算): ¥{agri_revenue - agri_expense:,.0f}",
        "",
    ]

    if synergy:
        summary = synergy["synergy_summary"]
        lines += [
            "## ♻️ 循环农业",
            f"- 秸秆/副产品可转化饲料: {synergy['waste_to_feed']['total_feed_kg']:,.0f} kg",
            f"- 粪肥可制有机肥: {synergy['manure_to_fertilizer']['total_compost_kg']:,.0f} kg",
            f"- 有机肥自给率: {summary['organic_fertilizer_self_sufficiency_pct']:.1f}%",
            f"- 年化节省(估算): ¥{summary['annual_savings_cny']:,.0f}",
            "",
        ]

    lines += [
        "## 👥 团队",
        f"- 在职: {len(employees)} 人",
        f"- 人均产值: ¥{per_capita:,.0f}/月",
        "",
        "## 💡 建议",
    ]

    suggestions = []
    if gap_pct < -10:
        suggestions.append("收入低于目标 10%+,加快回款与渠道促销")
    if profit < 0:
        suggestions.append("当月亏损,削减非必要支出并复核农资采购价")
    if month_income > 0 and agri_ratio < config.FINANCE_THRESHOLDS["agri_revenue_ratio_low_pct"]:
        suggestions.append(
            f"农业收入占比 {agri_ratio:.1f}% 偏低(门槛 {config.FINANCE_THRESHOLDS['agri_revenue_ratio_low_pct']}%),"
            "检查销售渠道结构")
    upcoming = [b for b in livestock
                if str(b.get("expected_slaughter_date", ""))[:10]
                and str(b.get("expected_slaughter_date", ""))[:10] <= (today + timedelta(days=30)).isoformat()]
    if upcoming:
        species = "、".join(sorted({b.get("species", "") for b in upcoming}))
        suggestions.append(f"未来 30 天 {len(upcoming)} 个批次出栏({species}),提前锁定收购商")
    if stock["expiring_batches"]:
        names = "、".join(sorted({b["product"] for b in stock["expiring_batches"]}))
        suggestions.append(f"临期库存:{names},优先销售或加工")
    if synergy and synergy["synergy_summary"]["organic_fertilizer_self_sufficiency_pct"] < 50:
        suggestions.append("有机肥自给率偏低,可扩大养殖或增加堆肥设施")
    if not suggestions:
        suggestions.append("各项指标正常,保持节奏")
    lines += [f"- {s}" for s in suggestions]

    lines += ["", "---", "*Generated by 综合分析 Agent*"]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="农业经营仪表盘")
    parser.add_argument("--weekly", "-w", action="store_true", help="周报")
    parser.add_argument("--monthly", "-m", action="store_true", help="月报")
    parser.add_argument("--export-md", "--markdown", action="store_true", help="导出到 reports/")
    args = parser.parse_args()

    if args.monthly:
        mode, report = "monthly", monthly_report()
    elif args.weekly:
        mode, report = "weekly", weekly_report()
    else:
        mode, report = "daily", daily_report()

    print(report)
    if args.export_md:
        out = config.REPORTS_DIR / f"dashboard_{mode}_{date.today().isoformat()}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(report, encoding="utf-8")
        print(f"\nSaved: {out}")


if __name__ == "__main__":
    main()
