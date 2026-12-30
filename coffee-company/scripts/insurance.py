#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""政策性农业保险助手(insurance.py)

- recommend: 根据 company_state 的作物/养殖结构,推荐可投保的政策性保险
- quote:     按面积/头数测算保额、总保费、财政补贴、自缴保费
- list:      列出保险目录
- log:       把投保测算写入 subsidy_log(category=保险)

⚠️ 保额、费率、财政补贴比例各地不同,以当地农业农村局/承保机构当年条款为准。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

import config
import state


def _matches(plan_target: str, name: str) -> bool:
    aliases = config.INSURANCE_TARGET_ALIASES.get(plan_target, (plan_target,))
    return any(name == a or a in name for a in aliases)


def quote(plan_name: str, quantity: float) -> dict:
    """测算单个保险方案。quantity 单位见 scheme['unit']。"""
    if plan_name not in config.INSURANCE_PLANS:
        raise ValueError(f"未知保险: {plan_name}（可选: {', '.join(config.INSURANCE_PLANS)}）")
    plan = config.INSURANCE_PLANS[plan_name]
    quantity = float(quantity)
    if quantity < 0:
        raise ValueError("数量不能为负")
    coverage = plan["coverage_per_unit_cny"] * quantity
    premium = coverage * plan["premium_rate"]
    gov = premium * plan["gov_subsidy_rate"]
    return {
        "plan": plan_name,
        "category": plan["category"],
        "quantity": quantity,
        "unit": plan["unit"],
        "coverage_per_unit_cny": plan["coverage_per_unit_cny"],
        "coverage_cny": round(coverage, 2),
        "premium_rate": plan["premium_rate"],
        "premium_cny": round(premium, 2),
        "gov_subsidy_rate": plan["gov_subsidy_rate"],
        "gov_subsidy_cny": round(gov, 2),
        "self_paid_cny": round(premium - gov, 2),
        "risks": plan["risks"],
        "materials": plan["materials"],
    }


def recommend(crops: dict[str, float] | None = None,
              livestock: dict[str, float] | None = None) -> list[dict]:
    """按作物面积(亩)和养殖存栏(头/只)推荐保险,按自缴保费从低到高排序。"""
    crops = crops or {}
    livestock = livestock or {}
    out = []
    for plan_name, plan in config.INSURANCE_PLANS.items():
        qty = 0.0
        matched = []
        if plan["category"] == "种植":
            for crop, area in crops.items():
                if _matches(plan["target"], crop):
                    qty += float(area)
                    matched.append(crop)
        else:
            for species, head in livestock.items():
                if _matches(plan["target"], species):
                    qty += float(head)
                    matched.append(species)
        if qty > 0:
            q = quote(plan_name, qty)
            q["matched"] = sorted(set(matched))
            out.append(q)
    out.sort(key=lambda x: x["self_paid_cny"])
    return out


def recommend_from_memory() -> list[dict]:
    """从 company_state / plantation_log / livestock_log 汇总种养结构后推荐。"""
    crops: dict[str, float] = {}
    livestock: dict[str, float] = {}

    company = state.read("company_state")
    for p in company.get("products", []) if isinstance(company, dict) else []:
        if isinstance(p, str):
            crops.setdefault(p, 0.0)

    for row in state.read("plantation_log"):
        if isinstance(row, dict) and row.get("type") == "crop":
            crop = row.get("crop", "")
            if crop:
                crops[crop] = crops.get(crop, 0.0) + float(row.get("area_mu", 0) or 0)

    for row in state.read("livestock_log"):
        if isinstance(row, dict) and row.get("type") == "livestock":
            sp = row.get("species", "")
            if sp:
                livestock[sp] = livestock.get(sp, 0.0) + float(row.get("count_head", 0) or 0)

    crops = {k: v for k, v in crops.items() if v > 0}
    livestock = {k: v for k, v in livestock.items() if v > 0}
    if not crops and not livestock:
        return []
    return recommend(crops, livestock)


def format_recommendation(items: list[dict]) -> str:
    if not items:
        return ("# 🛡️ 农业保险建议\n\n未从 memory 读到种植面积或养殖存栏。"
                "请先录入 plantation_log / livestock_log,或用 --crop 水稻:10 指定。")
    lines = [
        "# 🛡️ 农业保险建议",
        f"*生成时间: {datetime.now():%Y-%m-%d %H:%M}*",
        "",
        "| 保险 | 标的 | 数量 | 保额 | 总保费 | 财政补贴 | 自缴 |",
        "|------|------|------|------|--------|----------|------|",
    ]
    for q in items:
        lines.append(
            f"| {q['plan']} | {'/'.join(q['matched'])} | {q['quantity']:.0f}{q['unit']} | "
            f"¥{q['coverage_cny']:,.0f} | ¥{q['premium_cny']:,.0f} | "
            f"¥{q['gov_subsidy_cny']:,.0f} | **¥{q['self_paid_cny']:,.0f}** |"
        )
    total_self = sum(q["self_paid_cny"] for q in items)
    total_cov = sum(q["coverage_cny"] for q in items)
    lines += [
        "",
        f"**合计保额 ¥{total_cov:,.0f} · 自缴保费 ¥{total_self:,.0f}**",
        "",
        "## 投保建议",
        "",
    ]
    for q in items[:5]:
        lines.append(f"- **{q['plan']}** 覆盖 {'/'.join(q['risks'])};材料:{'、'.join(q['materials'][:3])}…")
    lines += ["", f"> ⚠️ {config.INSURANCE_DISCLAIMER}"]
    return "\n".join(lines)


def log_policy(plan_name: str, quantity: float, status: str = "待投保") -> dict:
    """把投保方案写入 subsidy_log(category=保险),便于后续到账/续保跟踪。"""
    q = quote(plan_name, quantity)
    rec = {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "category": "保险",
        "plan": plan_name,
        "subsidy": plan_name,
        "quantity": quantity,
        "unit": q["unit"],
        "coverage_cny": q["coverage_cny"],
        "premium_cny": q["premium_cny"],
        "gov_subsidy_cny": q["gov_subsidy_cny"],
        "premium_self_cny": q["self_paid_cny"],
        "amount_cny": q["coverage_cny"],
        "status": status,
    }
    state.append("subsidy_log", rec)
    return rec


def _parse_pairs(values: list[str] | None) -> dict[str, float]:
    out: dict[str, float] = {}
    for raw in values or []:
        if ":" not in raw:
            continue
        name, qty = raw.split(":", 1)
        try:
            out[name.strip()] = out.get(name.strip(), 0.0) + float(qty)
        except ValueError:
            continue
    return out


def main():
    parser = argparse.ArgumentParser(description="政策性农业保险助手")
    sub = parser.add_subparsers(dest="cmd")

    p_rec = sub.add_parser("recommend", help="推荐保险(默认从 memory 读种养结构)")
    p_rec.add_argument("--crop", action="append", help="作物:面积,如 水稻:10,可重复")
    p_rec.add_argument("--livestock", action="append", help="品种:存栏,如 生猪:20,可重复")
    p_rec.add_argument("--json", action="store_true")

    p_q = sub.add_parser("quote", help="测算单个保险")
    p_q.add_argument("plan")
    p_q.add_argument("quantity", type=float)
    p_q.add_argument("--json", action="store_true")

    sub.add_parser("list", help="列出保险目录")

    p_log = sub.add_parser("log", help="记录投保方案到 subsidy_log")
    p_log.add_argument("plan")
    p_log.add_argument("quantity", type=float)
    p_log.add_argument("--status", default="待投保")

    args = parser.parse_args()

    if args.cmd == "list":
        for name, plan in config.INSURANCE_PLANS.items():
            print(f"- **{name}** [{plan['category']}/{plan['target']}] "
                  f"{plan['coverage_per_unit_cny']} 元/{plan['unit']}, "
                  f"费率 {plan['premium_rate']*100:.0f}%, 财政补贴 {plan['gov_subsidy_rate']*100:.0f}%")
        print(f"\n> {config.INSURANCE_DISCLAIMER}")
    elif args.cmd == "quote":
        try:
            r = quote(args.plan, args.quantity)
        except ValueError as e:
            print(f"错误: {e}")
            return 1
        if args.json:
            print(json.dumps(r, ensure_ascii=False, indent=2))
        else:
            print(f"# {r['plan']}")
            print(f"- 标的: {r['quantity']:.0f} {r['unit']}")
            print(f"- 保额: ¥{r['coverage_cny']:,.0f}")
            print(f"- 总保费: ¥{r['premium_cny']:,.0f} (费率 {r['premium_rate']*100:.1f}%)")
            print(f"- 财政补贴: ¥{r['gov_subsidy_cny']:,.0f} ({r['gov_subsidy_rate']*100:.0f}%)")
            print(f"- **自缴: ¥{r['self_paid_cny']:,.0f}**")
            print(f"- 覆盖风险: {'、'.join(r['risks'])}")
            print(f"- 材料: {'、'.join(r['materials'])}")
            print(f"\n> ⚠️ {config.INSURANCE_DISCLAIMER}")
    elif args.cmd == "log":
        try:
            r = log_policy(args.plan, args.quantity, args.status)
        except ValueError as e:
            print(f"错误: {e}")
            return 1
        print(f"📝 已写入 subsidy_log: {r['subsidy']} {r['quantity']:.0f}{r['unit']} ({r['status']})")
    else:
        crops = _parse_pairs(getattr(args, "crop", None))
        livestock = _parse_pairs(getattr(args, "livestock", None))
        items = recommend(crops, livestock) if (crops or livestock) else recommend_from_memory()
        if getattr(args, "json", False):
            print(json.dumps(items, ensure_ascii=False, indent=2))
        else:
            print(format_recommendation(items))
    return 0


if __name__ == "__main__":
    sys.exit(main())
