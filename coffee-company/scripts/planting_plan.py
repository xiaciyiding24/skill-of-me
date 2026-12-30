#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""农作物种植规划工具(planting_plan.py · 农业经营模块)

复用 state.py。plantation_log 为 LIST 表,type=crop 的地块以 plot_id
upsert;计划包含播种日期、预计收获日期与状态,供晨报/报表直接消费。

核心能力：
- 24 节气农事日历
- 轮作规划（同块地不连种同科）
- 农资预算（种子/化肥/农药）
- 成本估算（分品种）
"""
from __future__ import annotations

import sys as _sys
_sys.dont_write_bytecode = True

import argparse
import json
import sys
from pathlib import Path
from dataclasses import dataclass, asdict
from datetime import date, timedelta
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config as cfg
from state import upsert_list


# ============================================================
# 数据：常见作物参数
# ============================================================

CROPS = {
    "水稻": {"family": "禾本科", "growing_days": 120, "seeding_per_mu_kg": 4.0,
            "yield_kg_per_mu": 550, "price_cny_per_kg": 3.0,
            "fertilizer_per_mu_cny": 200, "pesticide_per_mu_cny": 100,
            "season": ["春稻", "中稻", "晚稻"]},
    "小麦": {"family": "禾本科", "growing_days": 200, "seeding_per_mu_kg": 12.0,
            "yield_kg_per_mu": 400, "price_cny_per_kg": 2.4,
            "fertilizer_per_mu_cny": 180, "pesticide_per_mu_cny": 80,
            "season": ["冬小麦"]},
    "玉米": {"family": "禾本科", "growing_days": 100, "seeding_per_mu_kg": 3.0,
            "yield_kg_per_mu": 550, "price_cny_per_kg": 2.2,
            "fertilizer_per_mu_cny": 180, "pesticide_per_mu_cny": 80,
            "season": ["春玉米", "夏玉米"]},
    "大白菜": {"family": "十字花科", "growing_days": 80, "seeding_per_mu_g": 200,
              "yield_kg_per_mu": 5500, "price_cny_per_kg": 1.5,
              "fertilizer_per_mu_cny": 250, "pesticide_per_mu_cny": 150,
              "season": ["秋白菜"]},
    "番茄": {"family": "茄科", "growing_days": 130, "seeding_per_mu_g": 30,
            "yield_kg_per_mu": 5500, "price_cny_per_kg": 3.5,
            "fertilizer_per_mu_cny": 350, "pesticide_per_mu_cny": 200,
            "season": ["春夏", "夏秋"]},
    "黄瓜": {"family": "葫芦科", "growing_days": 90, "seeding_per_mu_g": 150,
            "yield_kg_per_mu": 5000, "price_cny_per_kg": 3.0,
            "fertilizer_per_mu_cny": 320, "pesticide_per_mu_cny": 180,
            "season": ["春夏", "夏秋"]},
    "苹果": {"family": "蔷薇科", "growing_days": 1825, "seeding_per_mu": 50,  # 株/亩(果苗)
            "seedling_price_cny": 8.0,  # 元/株(嫁接苗)
            "yield_kg_per_mu": 2200, "price_cny_per_kg": 6.0,
            "fertilizer_per_mu_cny": 400, "pesticide_per_mu_cny": 300,
            "season": ["多年生"]},
    "草莓": {"family": "蔷薇科", "growing_days": 120, "seeding_per_mu": 8000,
            "seedling_price_cny": 0.5,  # 元/株(脱毒苗)
            "yield_kg_per_mu": 2000, "price_cny_per_kg": 15.0,
            "fertilizer_per_mu_cny": 500, "pesticide_per_mu_cny": 200,
            "season": ["冬春"]},
}


# ============================================================
# 24 节气农事日历
# ============================================================

SOLAR_TERM_AGRI = {
    "立春": ["春耕备耕", "设施大棚开始育苗"],
    "雨水": ["越冬作物追肥", "早春蔬菜播种"],
    "惊蛰": ["春耕开始", "果树萌芽前修剪"],
    "春分": ["早稻播种", "小麦追肥"],
    "清明": ["早稻插秧", "果树花前追肥"],
    "谷雨": ["中稻播种", "蔬菜移栽", "春玉米播种"],
    "立夏": ["夏玉米播种", "早稻追肥", "果树疏果"],
    "小满": ["小麦灌浆期管理", "蔬菜追肥"],
    "芒种": ["夏种高峰", "麦收准备", "晚稻播种"],
    "夏至": ["夏玉米中耕", "蔬菜浇水抗旱", "果树套袋"],
    "小暑": ["早稻孕穗期管理", "蔬菜病虫害防治"],
    "大暑": ["高温抗旱", "蔬菜遮阳网", "果园生草"],
    "立秋": ["秋玉米播种", "蔬菜秋季育苗", "果树采前管理"],
    "处暑": ["中稻抽穗期管理", "蔬菜定植", "秋施基肥准备"],
    "白露": ["秋收准备", "中稻收获", "蔬菜秋季播种"],
    "秋分": ["秋收高峰", "秋种开始", "冬小麦播种"],
    "寒露": ["秋收扫尾", "晚稻收获", "秋菜管理"],
    "霜降": ["秋收结束", "果树采收", "越冬准备"],
    "立冬": ["越冬作物播种", "设施大棚保温", "果树防寒"],
    "小雪": ["设施大棚管理", "果园冬季修剪", "畜禽防寒"],
    "大雪": ["设施大棚加温", "果园冬灌", "畜禽保暖"],
    "冬至": ["深冬管理", "畜禽越冬", "设施保温"],
    "小寒": ["设施保温", "畜禽防寒", "冬储检查"],
    "大寒": ["春节前销售高峰准备", "春耕备耕开始", "畜禽出栏"],
}


# ============================================================
# 24 节气查询
# ============================================================

def get_solar_term_tasks(term: str) -> list[str]:
    """获取某节气的农事任务。"""
    return SOLAR_TERM_AGRI.get(term, ["暂无建议"])


def generate_full_calendar() -> str:
    """生成完整 24 节气农事日历。"""
    lines = ["# 24 节气农事日历", ""]
    for term in cfg.SOLAR_TERMS:
        tasks = get_solar_term_tasks(term)
        lines.append(f"## {term}")
        for t in tasks:
            lines.append(f"- {t}")
        lines.append("")
    return "\n".join(lines)


# ============================================================
# 轮作规划
# ============================================================

ROTATION_RULES = {
    "禾本科": ["豆科", "十字花科", "茄科", "葫芦科"],
    "豆科": ["禾本科", "十字花科", "茄科"],
    "十字花科": ["禾本科", "豆科", "茄科"],
    "茄科": ["禾本科", "豆科", "十字花科"],
    "葫芦科": ["禾本科", "豆科", "十字花科"],
    "蔷薇科": ["禾本科", "豆科", "十字花科"],
}


def suggest_rotation(plot_id: str, last_crop: str) -> list[str]:
    """根据上茬作物推荐下茬。"""
    if last_crop not in CROPS:
        return list(CROPS.keys())[:3]
    last_family = CROPS[last_crop]["family"]
    candidates = []
    for crop, info in CROPS.items():
        if crop == last_crop:
            continue
        family = info["family"]
        score = 2 if family != last_family else 0
        candidates.append((crop, score))
    candidates.sort(key=lambda x: -x[1])
    return [c[0] for c in candidates[:3]]


# ============================================================
# 农资预算
# ============================================================

@dataclass
class BudgetItem:
    category: str        # 种子/化肥/农药/工具/人工
    name: str
    quantity: float
    unit: str
    unit_price_cny: float
    total_cny: float


def calc_input_budget(crop: str, area_mu: float) -> list[BudgetItem]:
    """计算某作物某面积的农资预算。"""
    if crop not in CROPS:
        raise ValueError(f"未知作物: {crop}")

    info = CROPS[crop]
    items = []

    # 种子/种苗（按作物用量的单位区分：kg / g / 株）
    if "seeding_per_mu_kg" in info:
        seed_qty = info["seeding_per_mu_kg"] * area_mu      # kg
        seed_unit, seed_price = "kg", 80.0                  # 元/kg 通用种子
    elif "seeding_per_mu_g" in info:
        seed_qty = info["seeding_per_mu_g"] / 1000 * area_mu  # g → kg
        seed_unit, seed_price = "kg", 80.0
    else:
        # 果树/草莓等按"株"计量的种苗
        seed_qty = info.get("seeding_per_mu", 0) * area_mu   # 株
        seed_unit, seed_price = "株", info.get("seedling_price_cny", 1.0)
    items.append(BudgetItem(
        category="种子", name=f"{crop}种子/种苗",
        quantity=round(seed_qty, 2), unit=seed_unit,
        unit_price_cny=seed_price,
        total_cny=round(seed_qty * seed_price, 2)
    ))

    # 化肥
    items.append(BudgetItem(
        category="化肥", name="复合肥+尿素",
        quantity=round(area_mu, 2), unit="亩",
        unit_price_cny=info["fertilizer_per_mu_cny"],
        total_cny=round(area_mu * info["fertilizer_per_mu_cny"], 2)
    ))

    # 农药
    items.append(BudgetItem(
        category="农药", name="杀虫剂+杀菌剂",
        quantity=round(area_mu, 2), unit="亩",
        unit_price_cny=info["pesticide_per_mu_cny"],
        total_cny=round(area_mu * info["pesticide_per_mu_cny"], 2)
    ))

    # 工具/水电折旧
    items.append(BudgetItem(
        category="工具折旧", name="农机+水电",
        quantity=round(area_mu, 2), unit="亩",
        unit_price_cny=100.0,
        total_cny=round(area_mu * 100.0, 2)
    ))

    return items


def estimate_revenue(crop: str, area_mu: float) -> dict:
    """估算某作物的预期收入。"""
    if crop not in CROPS:
        raise ValueError(f"未知作物: {crop}")
    info = CROPS[crop]
    yield_kg = info["yield_kg_per_mu"] * area_mu
    revenue = yield_kg * info["price_cny_per_kg"]
    return {
        "crop": crop,
        "area_mu": area_mu,
        "expected_yield_kg": yield_kg,
        "price_cny_per_kg": info["price_cny_per_kg"],
        "expected_revenue_cny": round(revenue, 2),
    }


# ============================================================
# 地块规划
# ============================================================

def plan_plot(plot_id: str, area_mu: float, crop: str,
              last_crop: Optional[str] = None,
              planting_date: Optional[str] = None) -> dict:
    """生成单地块的完整种植计划。

    默认按今天播种推算 expected_harvest_date;已有播种日期可显式传入。
    """
    if crop not in CROPS:
        raise ValueError(f"未知作物: {crop}")

    budget_items = calc_input_budget(crop, area_mu)
    input_total = sum(item.total_cny for item in budget_items)
    revenue = estimate_revenue(crop, area_mu)

    labor_cost = area_mu * cfg.PLANTING_COST_PER_MU["labor_cny"]
    land_cost = area_mu * cfg.PLANTING_COST_PER_MU["land_cny"]
    total_cost = input_total + labor_cost + land_cost
    net_profit = revenue["expected_revenue_cny"] - total_cost

    plant_date = planting_date or date.today().isoformat()
    try:
        harvest_date = (date.fromisoformat(plant_date)
                        + timedelta(days=int(CROPS[crop]["growing_days"]))).isoformat()
    except ValueError:
        raise ValueError(f"非法播种日期:{plant_date},应为 YYYY-MM-DD")

    plan = {
        "plot_id": plot_id,
        "type": "crop",
        "crop": crop,
        "area_mu": area_mu,
        "planting_date": plant_date,
        "growing_days": CROPS[crop]["growing_days"],
        "expected_harvest_date": harvest_date,
        "status": "growing" if plant_date <= date.today().isoformat() else "planned",
        "budget": [asdict(item) for item in budget_items],
        "input_total_cny": round(input_total, 2),
        "labor_cost_cny": labor_cost,
        "land_cost_cny": land_cost,
        "total_cost_cny": round(total_cost, 2),
        **revenue,
        "expected_net_profit_cny": round(net_profit, 2),
        "roi_pct": round(net_profit / total_cost * 100, 1) if total_cost > 0 else 0,
    }

    if last_crop:
        plan["last_crop"] = last_crop
        plan["rotation_recommendation"] = suggest_rotation(plot_id, last_crop)

    return plan


def save_plot(plan: dict) -> None:
    """把地块计划写入 plantation_log（upsert_list，按 plot_id）。"""
    upsert_list("plantation_log", "plot_id", plan)


# ============================================================
# CLI
# ============================================================

def main():
    parser = argparse.ArgumentParser(description="农作物种植规划工具")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("calendar", help="生成 24 节气农事日历")
    sub.add_parser("crops", help="列出支持的所有作物")

    p_term = sub.add_parser("term", help="查询节气农事")
    p_term.add_argument("name")

    p_rotate = sub.add_parser("rotate", help="推荐轮作")
    p_rotate.add_argument("last_crop")

    p_plan = sub.add_parser("plan", help="生成单地块种植计划")
    p_plan.add_argument("plot_id")
    p_plan.add_argument("crop")
    p_plan.add_argument("--area", type=float, default=1.0, help="面积(亩)")
    p_plan.add_argument("--last-crop", help="上茬作物")
    p_plan.add_argument("--planting-date", help="播种日期 YYYY-MM-DD,默认今天")

    p_save = sub.add_parser("save", help="保存计划到 memory")
    p_save.add_argument("plan_json", help='JSON 字符串或 @file.json')

    args = parser.parse_args()

    if args.cmd == "calendar":
        print(generate_full_calendar())
    elif args.cmd == "crops":
        print("支持的作物:")
        for crop, info in CROPS.items():
            print(f"  - {crop} ({info['family']}, {info['growing_days']} 天, 亩产 {info['yield_kg_per_mu']} kg)")
    elif args.cmd == "term":
        tasks = get_solar_term_tasks(args.name)
        print(f"## {args.name}")
        for t in tasks:
            print(f"- {t}")
    elif args.cmd == "rotate":
        recs = suggest_rotation("plot_1", args.last_crop)
        print(f"{args.last_crop} 后推荐轮作:")
        for r in recs:
            print(f"  → {r}")
    elif args.cmd == "plan":
        try:
            plan = plan_plot(args.plot_id, args.area, args.crop, args.last_crop,
                             planting_date=args.planting_date)
        except ValueError as e:
            print(f"错误: {e}")
            return 1
        print(json.dumps(plan, ensure_ascii=False, indent=2))
    elif args.cmd == "save":
        plan_str = args.plan_json
        if plan_str.startswith("@"):
            with open(plan_str[1:], "r", encoding="utf-8") as f:
                plan_str = f.read()
        try:
            plan = json.loads(plan_str)
            save_plot(plan)
            print(f"✓ 已保存到 plantation_log.{plan.get('plot_id')} (type=crop)")
        except (json.JSONDecodeError, KeyError) as e:
            print(f"错误: {e}")
            return 1
    else:
        parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
