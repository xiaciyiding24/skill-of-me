#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""养殖规划工具(livestock_plan.py · 农业经营模块)

复用 state.py。livestock_log 为 LIST 表,批次以 batch_id upsert;
计划包含预计出栏日期、饲料成本、收入与净利,供晨报/报表直接消费。

核心能力：
- 品种选择（适合当地/抗病/市场需求）
- 批次排程（购入 → 育雏育成 → 出栏/繁殖）
- 饲料预算（自配/外购，按料肉比/料蛋比估算）
- 出栏预测（体重 + 日期 + 收入）
"""
from __future__ import annotations

import sys as _sys
_sys.dont_write_bytecode = True

import argparse
import json
import sys
from dataclasses import dataclass, asdict
from datetime import datetime, date, timedelta
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config as cfg
from state import upsert_list


# ============================================================
# 品种参数（kg / 元 / 天）
# ============================================================

SPECIES = {
    "肉鸡": {
        "family": "家禽", "growth_days": 45,
        "slaughter_weight_kg": (2.0, 3.0),
        "feed_conversion": 1.8,          # 料肉比
        "survival_rate": (0.95, 0.98),
        "feed_per_head_day_kg": 0.11,    # 平均日采食
        "feed_price_cny_per_kg": 3.5,    # 全价料
        "price_cny_per_kg": 9.0,         # 出栏收购价
    },
    "蛋鸡": {
        "family": "家禽", "growth_days": 120,   # 育雏+育成到开产
        "body_weight_kg": 1.8,                  # 成鸡体重（不按体重出栏）
        "laying_rate": (0.70, 0.90),
        "egg_feed_conversion": (2.2, 2.5),      # 料蛋比
        "survival_rate": (0.90, 0.95),
        "feed_per_head_day_kg": 0.12,
        "feed_price_cny_per_kg": 3.5,
        "egg_price_cny_per_kg": 8.0,
    },
    "生猪": {
        "family": "家畜", "growth_days": 150,
        "slaughter_weight_kg": (110, 130),
        "feed_conversion": (2.8, 3.2),   # 料肉比
        "survival_rate": (0.95, 0.97),
        "feed_per_head_day_kg": 2.8,     # 中后期日采食
        "feed_price_cny_per_kg": 5.0,    # 浓缩料+玉米
        "price_cny_per_kg": 16.0,
    },
    "肉牛": {
        "family": "家畜", "growth_days": 540,    # 18-24 个月
        "slaughter_weight_kg": (450, 600),
        "feed_conversion": (6.0, 8.0),
        "survival_rate": (0.96, 0.98),
        "feed_per_head_day_kg": 10.0,
        "feed_price_cny_per_kg": 2.2,    # 青贮+精料均价
        "price_cny_per_kg": 34.0,
    },
    "草鱼": {
        "family": "水产", "growth_days": 180,
        "slaughter_weight_kg": (1.5, 2.5),
        "feed_conversion": (1.5, 1.8),
        "survival_rate": (0.85, 0.92),
        "feed_per_head_day_kg": 0.05,
        "feed_price_cny_per_kg": 4.5,
        "price_cny_per_kg": 12.0,
    },
}

DEFAULT_SPECIES = ["肉鸡", "蛋鸡", "生猪", "肉牛", "草鱼"]


def get_species_list() -> list:
    """支持品种清单。"""
    return DEFAULT_SPECIES


# ============================================================
# 批次排程
# ============================================================

def plan_batch(species: str, count_head: int, start_date: str,
               market_price_cny: Optional[float] = None) -> dict:
    """生成一个养殖批次的完整计划。"""
    if species not in SPECIES:
        raise ValueError(f"未知品种: {species}（可选: {', '.join(SPECIES)}）")
    info = SPECIES[species]
    start = datetime.fromisoformat(start_date)
    growth = info["growth_days"]
    end_date = (start + timedelta(days=growth)).date()

    # 存活率区间取中间值（保守估算）
    s_lo, s_hi = info["survival_rate"]
    survive = round(count_head * (s_lo + s_hi) / 2)

    # 单只体重：商品禽畜按出栏体重区间取中值；蛋鸡用成鸡体重
    if "slaughter_weight_kg" in info:
        w_lo, w_hi = info["slaughter_weight_kg"]
        avg_weight = (w_lo + w_hi) / 2
    else:
        avg_weight = info.get("body_weight_kg", 0)

    # 饲料量:按存活个体计;蛋鸡覆盖育雏育成 + 300 天产蛋期
    egg_kg = 0.0
    if species == "蛋鸡":
        lay_days = 300
        feed_kg = survive * info["feed_per_head_day_kg"] * (growth + lay_days)
        lay_rate = sum(info["laying_rate"]) / 2
        egg_kg = survive * lay_days * 0.06 * lay_rate
        revenue = egg_kg * info["egg_price_cny_per_kg"]
        main_output = f"鸡蛋约 {round(egg_kg)} kg（产蛋期 {lay_days} 天）"
    elif species == "肉牛":
        feed_kg = survive * info["feed_per_head_day_kg"] * growth
        price = market_price_cny or info["price_cny_per_kg"]
        revenue = survive * avg_weight * price
        main_output = f"出栏 {survive} 头 × {avg_weight:.0f} kg"
    else:
        conversion = info["feed_conversion"]
        if isinstance(conversion, tuple):
            conversion = sum(conversion) / 2
        feed_kg = survive * avg_weight * conversion
        price = market_price_cny or info["price_cny_per_kg"]
        revenue = survive * avg_weight * price
        main_output = f"出栏 {survive} 头/只/尾 × {avg_weight:.0f} kg"

    feed_cost = feed_kg * info["feed_price_cny_per_kg"]

    net = revenue - feed_cost

    return {
        "species": species,
        "batch_id": f"{species[:2]}{start_date.replace('-', '')}",
        "type": "livestock",
        "status": "active",
        "count_head": count_head,
        "start_date": start_date,
        "growth_days": growth,
        "expected_slaughter_date": end_date.isoformat(),
        "survive_head": survive,
        "avg_weight_kg": round(avg_weight, 1),
        "main_output": main_output,
        "feed_kg": round(feed_kg, 1),
        "feed_cost_cny": round(feed_cost, 2),
        "estimated_revenue_cny": round(revenue, 2),
        "estimated_net_cny": round(net, 2),
        **({"egg_kg": round(egg_kg, 1)} if species == "蛋鸡" else {}),
    }


# ============================================================
# 饲料预算（分月）
# ============================================================

def feed_budget(species: str, count_head: int, start_date: str,
                months: int = 3) -> dict:
    """分月饲料用量与成本预算(只覆盖实际养殖周期内的天数)。"""
    if species not in SPECIES:
        raise ValueError(f"未知品种: {species}")
    info = SPECIES[species]
    start = datetime.fromisoformat(start_date)
    daily_kg = count_head * info["feed_per_head_day_kg"]
    growth_end = start.date() + timedelta(days=info["growth_days"] - 1)
    rows = []
    cursor = start.date().replace(day=1)
    for _ in range(months):
        next_month = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
        month_end = next_month - timedelta(days=1)
        overlap_start = max(cursor, start.date())
        overlap_end = min(month_end, growth_end)
        days = (overlap_end - overlap_start).days + 1 if overlap_end >= overlap_start else 0
        if days > 0:
            kg = daily_kg * days
            rows.append({
                "month": cursor.strftime("%Y-%m"),
                "days": days,
                "feed_kg": round(kg, 1),
                "feed_cost_cny": round(kg * info["feed_price_cny_per_kg"], 2),
            })
        cursor = next_month
        if cursor > growth_end:
            break
    return {
        "species": species,
        "count_head": count_head,
        "growth_days": info["growth_days"],
        "daily_feed_kg": round(daily_kg, 1),
        "monthly_rows": rows,
        "total_feed_cost_cny": round(sum(r["feed_cost_cny"] for r in rows), 2),
        "note": "预算只计入养殖周期内天数;超出周期的月份不再计饲料。",
    }


# ============================================================
# 出栏预测
# ============================================================

def project_slaughter(species: str, count_head: int, start_date: str,
                      actual_feed_kg: Optional[float] = None) -> dict:
    """出栏/开产预测：日期、体重、料肉比/料蛋比健康度。"""
    plan = plan_batch(species, count_head, start_date)
    info = SPECIES[species]

    if species == "蛋鸡":
        conv_key = "egg_feed_conversion"   # 料蛋比
        conv_label = "料蛋比"
    else:
        conv_key = "feed_conversion"       # 料肉比
        conv_label = "料肉比"
    conversion = info[conv_key]
    if isinstance(conversion, tuple):
        conv_note = f"参考 {conversion[0]}-{conversion[1]}"
    else:
        conv_note = f"参考 {conversion}"

    expected_feed = plan["feed_kg"]
    healthy = True
    if actual_feed_kg is not None:
        if species == "蛋鸡":
            base = max(float(plan.get("egg_kg") or 0), 1e-6)
        else:
            base = max(plan["survive_head"] * plan["avg_weight_kg"], 1e-6)
        actual_conv = actual_feed_kg / base
        cap = max(conversion) if isinstance(conversion, tuple) else conversion * 1.1
        healthy = actual_conv <= cap
        conv_note += f"，实际{conv_label} {actual_conv:.2f}（{'健康' if healthy else '偏高，检查饲料浪费/疫病'}）"

    return {
        "species": species,
        "output_type": "开产" if species == "蛋鸡" else "出栏",
        "expected_slaughter_date": plan["expected_slaughter_date"],
        "expected_weight_kg": plan["avg_weight_kg"],
        "expected_feed_kg": expected_feed,
        "conversion_note": conv_note,
        "feed_healthy": healthy,
    }


# ============================================================
# 保存批次到 memory
# ============================================================

def save_batch(batch: dict):
    """将批次计划写入 livestock_log（upsert_list，按 batch_id）。"""
    batch.setdefault("type", "livestock")
    upsert_list("livestock_log", "batch_id", batch)
    return batch["batch_id"]


# ============================================================
# CLI
# ============================================================

def main():
    parser = argparse.ArgumentParser(description="养殖规划工具")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("species", help="列出支持的品种")

    p_batch = sub.add_parser("batch", help="生成批次计划")
    p_batch.add_argument("species")
    p_batch.add_argument("count_head", type=int)
    p_batch.add_argument("start_date", help="进场日期 YYYY-MM-DD")
    p_batch.add_argument("--price", type=float, help="预期出栏价 元/kg")
    p_batch.add_argument("--save", action="store_true", help="保存到 livestock_log")

    p_feed = sub.add_parser("feed", help="分月饲料预算")
    p_feed.add_argument("species")
    p_feed.add_argument("count_head", type=int)
    p_feed.add_argument("start_date")
    p_feed.add_argument("--months", type=int, default=3)

    p_sched = sub.add_parser("schedule", help="出栏预测")
    p_sched.add_argument("species")
    p_sched.add_argument("count_head", type=int)
    p_sched.add_argument("start_date")
    p_sched.add_argument("--actual-feed-kg", type=float, help="实际饲料总用量")

    args = parser.parse_args()

    if args.cmd == "species":
        print("支持品种:")
        for s in DEFAULT_SPECIES:
            info = SPECIES[s]
            print(f"  - {s}（{info['family']}，{info['growth_days']} 天）")
    elif args.cmd == "batch":
        try:
            plan = plan_batch(args.species, args.count_head, args.start_date,
                              market_price_cny=args.price)
        except ValueError as e:
            print(f"错误: {e}")
            return 1
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        if args.save:
            save_batch(plan)
            print(f"✓ 已保存 livestock_log.{plan['batch_id']}")
    elif args.cmd == "feed":
        try:
            b = feed_budget(args.species, args.count_head, args.start_date, args.months)
        except ValueError as e:
            print(f"错误: {e}")
            return 1
        print(f"# {b['species']} × {b['count_head']} 饲料预算")
        print(f"日均采食: {b['daily_feed_kg']} kg\n")
        for r in b["monthly_rows"]:
            print(f"- {r['month']}: {r['feed_kg']} kg → {r['feed_cost_cny']:,.2f} 元")
        print(f"\n合计: {b['total_feed_cost_cny']:,.2f} 元")
    elif args.cmd == "schedule":
        try:
            r = project_slaughter(args.species, args.count_head, args.start_date,
                                  actual_feed_kg=args.actual_feed_kg)
        except ValueError as e:
            print(f"错误: {e}")
            return 1
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
