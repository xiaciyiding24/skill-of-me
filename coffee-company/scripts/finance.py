#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""农业财务核算工具(finance.py · 农业经营模块)

finance 是固定 schema 的 DICT 表(cash_balance/transactions[]/receivables/...)。
农业收支统一写入 transactions[],用中文 type「收入/支出」,period 字段
(缺失时按 date 前 7 位补)供 dashboard/agri_reports 统一过滤。

核心能力:
- 收入/支出台账(分品种)
- 分品种成本核算
- 利润分析(月)
- 现金流预测
- 农业免税计算
"""
from __future__ import annotations

import sys as _sys
_sys.dont_write_bytecode = True

import argparse
import json
import sys
from dataclasses import dataclass, asdict, field
from datetime import datetime
from pathlib import Path
from typing import List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config as cfg
from state import read, write


# ============================================================
# 数据类
# ============================================================

@dataclass
class RevenueRecord:
    date: str
    customer: str
    product: str
    quantity_kg: float
    unit_price_cny: float
    channel: str              # 批发/零售/餐饮/电商/团购
    amount_cny: float = 0.0

    def __post_init__(self):
        if self.amount_cny == 0:
            self.amount_cny = self.quantity_kg * self.unit_price_cny


@dataclass
class ExpenseRecord:
    date: str
    category: str             # 农资/雇工/包装/物流/土地/设备/其他
    item: str
    amount_cny: float
    supplier: str = ""
    note: str = ""


# ============================================================
# memory 读写（适配 finance 表：transactions[]）
# ============================================================

def _append_transaction(rec: dict) -> None:
    """追加一条收支流水到 finance.transactions[]（type 用中文 收入/支出）。"""
    data = read("finance")
    if not isinstance(data, dict):
        data = {}
    p = period_of(rec)
    if p:
        rec.setdefault("period", p)
    data.setdefault("transactions", []).append(rec)
    write("finance", data)


def period_of(rec: dict) -> str:
    """收支所属期间:优先 period,其次 date 前 7 位。"""
    return rec.get("period") or str(rec.get("date", ""))[:7]


def in_period(rec: dict, period: str) -> bool:
    """兼容只写 date 或只写 period 的历史记录。"""
    return rec.get("period") == period or str(rec.get("date", ""))[:7] == period


def _transactions() -> list[dict]:
    """读取 finance.transactions[]。"""
    data = read("finance")
    if not isinstance(data, dict):
        return []
    return data.get("transactions", [])


def _amt(v) -> float:
    """安全转 float，容忍字符串/缺失/None。"""
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


# ============================================================
# 利润分析
# ============================================================

@dataclass
class ProfitAnalysis:
    period: str
    total_revenue_cny: float = 0.0
    total_expense_cny: float = 0.0
    net_profit_cny: float = 0.0
    gross_margin_pct: float = 0.0
    net_margin_pct: float = 0.0
    by_category: dict = field(default_factory=dict)
    by_product: dict = field(default_factory=dict)


def analyze_period(year: int, month: int) -> ProfitAnalysis:
    """分析指定月份的利润（读 finance.transactions）。"""
    period = f"{year}-{month:02d}"

    revenues: List[dict] = []
    expenses: List[dict] = []
    for v in _transactions():
        if not in_period(v, period):
            continue
        if v.get("type") == "收入":
            revenues.append(v)
        elif v.get("type") == "支出":
            expenses.append(v)

    total_rev = sum(_amt(r.get("amount_cny")) for r in revenues)
    total_exp = sum(_amt(e.get("amount_cny")) for e in expenses)
    net = total_rev - total_exp
    gross_margin = (total_rev - total_exp) / total_rev * 100 if total_rev > 0 else 0
    net_margin = net / total_rev * 100 if total_rev > 0 else 0

    by_cat: dict[str, float] = {}
    for e in expenses:
        cat = e.get("category", "其他")
        by_cat[cat] = by_cat.get(cat, 0) + _amt(e.get("amount_cny"))

    by_prod: dict[str, dict] = {}
    for r in revenues:
        prod = r.get("product", "其他")
        if prod not in by_prod:
            by_prod[prod] = {"revenue": 0, "quantity_kg": 0}
        by_prod[prod]["revenue"] += _amt(r.get("amount_cny"))
        by_prod[prod]["quantity_kg"] += _amt(r.get("quantity_kg"))

    return ProfitAnalysis(
        period=period,
        total_revenue_cny=round(total_rev, 2),
        total_expense_cny=round(total_exp, 2),
        net_profit_cny=round(net, 2),
        gross_margin_pct=round(gross_margin, 1),
        net_margin_pct=round(net_margin, 1),
        by_category={k: round(v, 2) for k, v in by_cat.items()},
        by_product=by_prod,
    )


# ============================================================
# 农业免税计算
# ============================================================

def calculate_tax(monthly_revenue: float, is_agricultural_self_production: bool = True) -> dict:
    """计算月度增值税。

    规则:
    - 农业生产者销售自产农产品:免征增值税
    - 小规模纳税人:月销 10 万以下免征
    - 一般纳税人:税率 9%(鲜活农产品)或 13%(深加工)
    """
    if is_agricultural_self_production and cfg.TAX_FREE_PRODUCT:
        return {
            "vat_cny": 0.0,
            "vat_rate": 0.0,
            "rule": "农业生产者销售自产农产品 → 免征增值税",
            "note": "依据 财税字〔1994〕004 号",
        }
    if monthly_revenue <= cfg.SMALL_BUSINESS_THRESHOLD:
        return {
            "vat_cny": 0.0,
            "vat_rate": 0.0,
            "rule": f"月销售额 ≤ {cfg.SMALL_BUSINESS_THRESHOLD/10000} 万 → 免征",
            "note": "小规模纳税人免税政策",
        }
    vat_rate = 0.09  # 鲜活农产品
    return {
        "vat_cny": round(monthly_revenue * vat_rate, 2),
        "vat_rate": vat_rate,
        "rule": f"一般纳税人 → {vat_rate*100}% 税率",
        "note": "深加工产品按 13%",
    }


# ============================================================
# 现金流预测
# ============================================================

@dataclass
class CashflowForecast:
    months: list
    revenues: list
    expenses: list
    balances: list

    def min_balance(self) -> float:
        return min(self.balances) if self.balances else 0.0

    def is_negative(self) -> bool:
        return self.min_balance() < 0


def forecast_cashflow(start_cash: float, monthly_revenue: float,
                      monthly_expense: float, months: int = 6) -> CashflowForecast:
    """简单线性现金流预测。"""
    rev_list, exp_list, bal_list = [], [], []
    cash = start_cash
    now = datetime.now()
    for i in range(months):
        m = (now.month + i - 1) % 12 + 1
        y = now.year + (now.month + i - 1) // 12
        rev_list.append((f"{y}-{m:02d}", round(monthly_revenue, 2)))
        exp_list.append((f"{y}-{m:02d}", round(monthly_expense, 2)))
        cash += monthly_revenue - monthly_expense
        bal_list.append((f"{y}-{m:02d}", round(cash, 2)))
    return CashflowForecast(
        months=[r[0] for r in rev_list],
        revenues=[r[1] for r in rev_list],
        expenses=[e[1] for e in exp_list],
        balances=[b[1] for b in bal_list],
    )


# ============================================================
# CLI
# ============================================================

def main():
    parser = argparse.ArgumentParser(description="农业财务核算工具")
    sub = parser.add_subparsers(dest="cmd")

    p_add_rev = sub.add_parser("add-revenue", help="录入收入")
    p_add_rev.add_argument("date")
    p_add_rev.add_argument("customer")
    p_add_rev.add_argument("product")
    p_add_rev.add_argument("quantity_kg", type=float)
    p_add_rev.add_argument("unit_price_cny", type=float)
    p_add_rev.add_argument("channel")

    p_add_exp = sub.add_parser("add-expense", help="录入支出")
    p_add_exp.add_argument("date")
    p_add_exp.add_argument("category")
    p_add_exp.add_argument("item")
    p_add_exp.add_argument("amount_cny", type=float)
    p_add_exp.add_argument("--supplier", default="")

    p_analyze = sub.add_parser("analyze", help="分析月度利润")
    p_analyze.add_argument("--year", type=int, default=datetime.now().year)
    p_analyze.add_argument("--month", type=int, default=datetime.now().month)

    p_tax = sub.add_parser("tax", help="计算增值税")
    p_tax.add_argument("monthly_revenue", type=float)
    p_tax.add_argument("--no-self", action="store_true", help="非自产农产品")

    p_forecast = sub.add_parser("forecast", help="现金流预测")
    p_forecast.add_argument("start_cash", type=float)
    p_forecast.add_argument("--revenue", type=float, default=0)
    p_forecast.add_argument("--expense", type=float, default=0)
    p_forecast.add_argument("--months", type=int, default=6)

    args = parser.parse_args()

    if args.cmd == "add-revenue":
        amount = round(args.quantity_kg * args.unit_price_cny, 2)
        rec = {
            "type": "收入",
            "date": args.date,
            "period": args.date[:7],
            "customer": args.customer,
            "product": args.product,
            "quantity_kg": args.quantity_kg,
            "unit_price_cny": args.unit_price_cny,
            "channel": args.channel,
            "amount_cny": amount,
        }
        _append_transaction(rec)
        print(f"✓ 收入: {args.product} {args.quantity_kg}kg × {args.unit_price_cny} = {amount} 元")

    elif args.cmd == "add-expense":
        rec = {
            "type": "支出",
            "date": args.date,
            "period": args.date[:7],
            "category": args.category,
            "item": args.item,
            "amount_cny": args.amount_cny,
            "supplier": args.supplier,
        }
        _append_transaction(rec)
        print(f"✓ 支出: {args.item} {args.amount_cny} 元")

    elif args.cmd == "analyze":
        result = analyze_period(args.year, args.month)
        print(f"# {result.period} 利润分析")
        print(f"\n## 总览")
        print(f"- 收入: {result.total_revenue_cny:,.2f} 元")
        print(f"- 支出: {result.total_expense_cny:,.2f} 元")
        print(f"- 净利润: {result.net_profit_cny:,.2f} 元")
        print(f"- 毛利率: {result.gross_margin_pct}%")
        print(f"- 净利率: {result.net_margin_pct}%")
        if result.by_category:
            print(f"\n## 支出分类")
            for cat, amt in sorted(result.by_category.items(), key=lambda x: -x[1]):
                print(f"- {cat}: {amt:,.2f}")
        if result.by_product:
            print(f"\n## 收入产品")
            for prod, info in sorted(result.by_product.items(), key=lambda x: -x[1]['revenue']):
                print(f"- {prod}: {info['revenue']:,.2f} 元 ({info['quantity_kg']} kg)")

    elif args.cmd == "tax":
        result = calculate_tax(args.monthly_revenue, not args.no_self)
        print(json.dumps(result, ensure_ascii=False, indent=2))

    elif args.cmd == "forecast":
        fc = forecast_cashflow(args.start_cash, args.revenue, args.expense, args.months)
        print("# 现金流预测")
        print(f"期初现金: {args.start_cash:,.2f}")
        print(f"月均收入: {args.revenue:,.2f}")
        print(f"月均支出: {args.expense:,.2f}")
        print("\n| 月份 | 收入 | 支出 | 期末余额 |")
        print("|------|------|------|---------|")
        for i in range(len(fc.months)):
            print(f"| {fc.months[i]} | {fc.revenues[i]:,.2f} | "
                  f"{fc.expenses[i]:,.2f} | {fc.balances[i]:,.2f} |")
        print(f"\n最低余额: {fc.min_balance():,.2f}")
        if fc.is_negative():
            print("⚠️ 现金流预警: 预测期内将出现负数!")
        else:
            print("✓ 现金流健康")

    else:
        parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
