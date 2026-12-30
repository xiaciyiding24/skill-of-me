#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""农业专用报表生成模块(agri_reports.py · v4.1)

生成:
- 种植进度报告(地块/生长/预计收获)
- 养殖批次报告(存栏/出栏/成本收益)
- 农产品库存报告(类别/批次/临期)
- 农业成本收益分析(按 period 或 date 过滤)
- 循环农业效益报告(复用 circular_agriculture 计算)

支持 Markdown 输出。
"""
from __future__ import annotations

import sys as _sys
_sys.dont_write_bytecode = True

import sys
from datetime import datetime, date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import circular_agriculture
import config as cfg
import finance
import inventory
from state import read


def _num(v, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _date(s) -> date | None:
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def _crop_units(plots: list[dict]) -> list[dict]:
    return [{"crop": p.get("crop", ""), "area_mu": _num(p.get("area_mu"))}
            for p in plots]


def _livestock_units(batches: list[dict]) -> list[dict]:
    return [{"species": b.get("species", ""),
             "count_head": int(_num(b.get("survive_head") or b.get("count_head")))}
            for b in batches]


def planting_progress_report() -> str:
    """种植进度:地块状态、生长天数、预计收获。"""
    plots = [p for p in read("plantation_log")
             if isinstance(p, dict) and p.get("type") == "crop"]
    if not plots:
        return "# 🌱 种植进度报告\n\n暂无种植数据"

    today = date.today()
    lines = [
        "# 🌱 种植进度报告",
        f"*生成时间: {today.isoformat()}*",
        "",
        "## 地块概览",
        "",
        "| 地块 | 作物 | 面积(亩) | 播种日期 | 生长天数 | 预计收获 | 状态 |",
        "|------|------|----------|----------|----------|----------|------|",
    ]

    total_area = 0.0
    for plot in sorted(plots, key=lambda x: str(x.get("plot_id", ""))):
        crop = plot.get("crop", "未知")
        area = _num(plot.get("area_mu"))
        total_area += area
        planting_date = str(plot.get("planting_date", ""))[:10]
        grow_days = 0
        pd = _date(planting_date)
        if pd:
            grow_days = max((today - pd).days, 0)

        harvest_date = str(plot.get("expected_harvest_date", ""))[:10]
        if not harvest_date and pd:
            harvest_date = (pd + timedelta(days=int(_num(plot.get("growing_days"), 120)))).isoformat()
        if not harvest_date:
            harvest_date = "待定"

        status = "生长中"
        if plot.get("status") in ("harvested", "done", "closed"):
            status = "已收获"
        else:
            hd = _date(harvest_date)
            if hd:
                days_left = (hd - today).days
                if days_left < 0:
                    status = "待收获"
                elif days_left < 7:
                    status = "即将收获"
                elif days_left < 30:
                    status = "生长后期"

        lines.append(f"| {plot.get('plot_id', '未知')} | {crop} | {area:.1f} | "
                     f"{planting_date or '-'} | {grow_days or '-'} | {harvest_date} | {status} |")

    lines += ["", f"**总面积: {total_area:.1f} 亩**", "", "## 农事提醒", ""]
    month_tasks = {
        1: ["设施保温", "畜禽防寒", "冬储检查"],
        2: ["春耕备耕", "设施大棚开始育苗"],
        3: ["春耕开始", "果树萌芽前修剪"],
        4: ["早稻插秧", "蔬菜移栽", "春玉米播种"],
        5: ["夏玉米播种", "早稻追肥", "果树疏果"],
        6: ["夏种高峰", "麦收准备", "晚稻播种"],
        7: ["早稻孕穗期管理", "蔬菜病虫害防治"],
        8: ["秋玉米播种", "蔬菜秋季育苗", "果树采前管理"],
        9: ["秋收准备", "中稻收获", "蔬菜秋季播种"],
        10: ["秋收高峰", "秋种开始", "冬小麦播种"],
        11: ["秋收结束", "果树采收", "越冬准备"],
        12: ["越冬作物播种", "设施大棚保温", "果树防寒"],
    }
    for task in month_tasks.get(today.month, []):
        lines.append(f"- {task}")

    upcoming = [p for p in plots
                if (hd := _date(p.get("expected_harvest_date"))) and 0 <= (hd - today).days <= 7]
    if upcoming:
        lines += ["", "### 7 天内待采收"]
        for p in upcoming:
            lines.append(f"- {p.get('crop', '')} / {p.get('plot_id', '')},"
                         f"{_num(p.get('area_mu')):.1f} 亩 → {p.get('expected_harvest_date', '')}")
    return "\n".join(lines)


def livestock_batch_report() -> str:
    """养殖批次:存栏、预计出栏、成本收益。"""
    batches = [b for b in read("livestock_log")
               if isinstance(b, dict) and b.get("type") == "livestock"]
    if not batches:
        return "# 🐔 养殖批次报告\n\n暂无养殖数据"

    today = date.today()
    lines = [
        "# 🐔 养殖批次报告",
        f"*生成时间: {today.isoformat()}*",
        "",
        "## 批次概览",
        "",
        "| 批次 | 品种 | 存栏 | 进场日期 | 预计出栏 | 饲料成本 | 预计收入 | 状态 |",
        "|------|------|------|----------|----------|----------|----------|------|",
    ]

    total_head = 0
    total_revenue = 0.0
    total_feed = 0.0
    for batch in sorted(batches, key=lambda x: str(x.get("start_date", ""))):
        count = int(_num(batch.get("count_head")))
        total_head += count
        revenue = _num(batch.get("estimated_revenue_cny"))
        total_revenue += revenue
        feed_cost = _num(batch.get("feed_cost_cny"))
        total_feed += feed_cost
        slaughter_date = str(batch.get("expected_slaughter_date", ""))[:10]

        status = "养殖中"
        if batch.get("status") in ("sold", "done", "closed"):
            status = "已出栏"
        else:
            sd = _date(slaughter_date)
            if sd:
                days_left = (sd - today).days
                if days_left < 0:
                    status = "待出栏"
                elif days_left < 7:
                    status = "即将出栏"
                elif days_left < 30:
                    status = "育肥后期"

        lines.append(f"| {batch.get('batch_id', '未知')} | {batch.get('species', '未知')} | "
                     f"{count} | {batch.get('start_date', '')} | {slaughter_date} | "
                     f"¥{feed_cost:,.0f} | ¥{revenue:,.0f} | {status} |")

    lines += [
        "",
        f"**总存栏: {total_head} 头(只/尾)**",
        f"**预计总收入: ¥{total_revenue:,.0f}**",
        f"**饲料成本合计: ¥{total_feed:,.0f}**",
        "",
        "## 养殖建议",
        "",
    ]

    species_counts: dict[str, int] = {}
    for batch in batches:
        species = batch.get("species", "")
        species_counts[species] = species_counts.get(species, 0) + int(_num(batch.get("count_head")))
    tips = {
        "肉鸡": "注意通风降温,45 天出栏周期",
        "蛋鸡": "保持光照 16 小时,产蛋期营养补充",
        "生猪": "定期消毒,注意非洲猪瘟防控",
        "肉牛": "青贮饲料为主,育肥期补充精料",
        "草鱼": "监测水质,合理控制投喂密度",
    }
    for species, count in species_counts.items():
        lines.append(f"- {species}({count}):{tips.get(species, '按品种饲养规范执行')}")
    return "\n".join(lines)


def inventory_report() -> str:
    """农产品库存:类别汇总、批次明细、临期提醒。"""
    summary = inventory.stock_summary()
    batches = inventory.list_batches()
    if not batches:
        return "# 📦 农产品库存报告\n\n暂无库存数据"

    today = date.today()
    lines = [
        "# 📦 农产品库存报告",
        f"*生成时间: {today.isoformat()}*",
        "",
        "## 库存概览",
        "",
    ]
    for cat, qty in sorted(summary["by_category"].items(), key=lambda x: -x[1]):
        lines.append(f"- {cat}: {qty:,.1f} kg")
    lines += [
        "",
        f"**总库存: {summary['total_quantity_kg']:,.1f} kg"
        f"({summary['active_batches']} 个在库批次)**",
        "",
        "## 批次明细",
        "",
        "| 产品 | 批次 | 类别 | 数量 | 单位 | 入库日期 | 保质期至 | 状态 |",
        "|------|------|------|------|------|----------|----------|------|",
    ]

    for batch in sorted(batches, key=lambda x: (str(x.get("category", "")), str(x.get("product", "")))):
        expiry = str(batch.get("expiry_date", ""))[:10]
        status = "正常"
        exp = _date(expiry)
        if exp:
            days_left = (exp - today).days
            if days_left < 0:
                status = "已过期"
            elif days_left <= 7:
                status = "即将过期"
            elif days_left <= 30:
                status = "临期"
        lines.append(f"| {batch.get('product', '未知')} | {batch.get('batch_id', '')} | "
                     f"{batch.get('category', '')} | {_num(batch.get('quantity_kg')):,.1f} | "
                     f"{batch.get('unit', 'kg')} | {batch.get('entry_date', '')} | "
                     f"{expiry or '-'} | {status} |")

    lines += ["", "## 库存提醒", ""]
    if summary["expiring_batches"]:
        for b in summary["expiring_batches"]:
            tag = "已过期" if b["days_left"] < 0 else f"{b['days_left']} 天后到期"
            lines.append(f"- ⚠️ {b['product']} / {b['batch_id']}:{b['quantity_kg']:g}kg({tag})")
        lines.append("- 建议:优先销售、加工或调整饲料配方")
    else:
        lines.append("- ✅ 无 7 天内临期批次")
    if summary["low_stock_batches"]:
        lines.append(f"- 低库存批次:{', '.join(summary['low_stock_batches'])}")
    return "\n".join(lines)


def cost_benefit_analysis(period: str = None) -> str:
    """农业成本收益分析。period 为 YYYY-MM,默认当月。"""
    period = period or date.today().strftime("%Y-%m")

    transactions = read("finance")
    if not isinstance(transactions, dict):
        transactions = {}
    txns = [t for t in transactions.get("transactions", []) if isinstance(t, dict)]

    agri_revenue = [t for t in txns
                    if t.get("type") == "收入" and finance.in_period(t, period)
                    and (t.get("channel") in cfg.AGRI_REVENUE_CHANNELS
                         or t.get("category") in cfg.AGRI_REVENUE_CHANNELS)]
    agri_expense = [t for t in txns
                    if t.get("type") == "支出" and finance.in_period(t, period)
                    and t.get("category") in cfg.AGRI_EXPENSE_CATEGORIES]

    revenue_by_product: dict[str, float] = {}
    for r in agri_revenue:
        product = r.get("product", "其他")
        revenue_by_product[product] = revenue_by_product.get(product, 0) + _num(r.get("amount_cny"))

    expense_by_category: dict[str, float] = {}
    for e in agri_expense:
        category = e.get("category", "其他")
        expense_by_category[category] = expense_by_category.get(category, 0) + _num(e.get("amount_cny"))

    total_revenue = round(sum(revenue_by_product.values()), 2)
    total_expense = round(sum(expense_by_category.values()), 2)
    profit = round(total_revenue - total_expense, 2)

    lines = [
        "# 📊 农业成本收益分析",
        f"*分析期间: {period}*",
        "",
    ]
    if not agri_revenue and not agri_expense:
        lines.append(f"当期({period})无农业收支记录。请用 `finance.py add-revenue/add-expense` 录入。")
        return "\n".join(lines)

    lines += ["## 收入明细", "", "| 产品 | 收入(元) | 占比 |", "|------|----------|------|"]
    for product, amount in sorted(revenue_by_product.items(), key=lambda x: -x[1]):
        ratio = amount / total_revenue * 100 if total_revenue > 0 else 0
        lines.append(f"| {product} | {amount:,.0f} | {ratio:.1f}% |")
    lines += ["", f"**总收入: ¥{total_revenue:,.0f}**", ""]

    lines += ["## 支出明细", "", "| 类别 | 支出(元) | 占比 |", "|------|----------|------|"]
    for category, amount in sorted(expense_by_category.items(), key=lambda x: -x[1]):
        ratio = amount / total_expense * 100 if total_expense > 0 else 0
        lines.append(f"| {category} | {amount:,.0f} | {ratio:.1f}% |")
    lines += ["", f"**总支出: ¥{total_expense:,.0f}**", ""]

    margin = profit / total_revenue * 100 if total_revenue > 0 else 0
    lines += [
        "## 收益分析",
        "",
        f"- **净利润: ¥{profit:,.0f}**",
        f"- **利润率: {margin:.1f}%**",
        "",
        "## 建议",
        "",
    ]

    if profit < 0:
        lines += [
            "- ⚠️ 当期亏损:",
            "  - 复核农资采购价与饲料配方,压缩非必要支出",
            "  - 优化销售渠道,提高售价或销量",
            "  - 评估深加工/分级销售提高附加值",
        ]
    elif margin < cfg.FINANCE_THRESHOLDS["profit_margin_low_pct"]:
        lines += [
            "- ⚠️ 利润率偏低:",
            "  - 提高高附加值产品占比",
            "  - 优化农资采购,降低生产成本",
            "  - 发展循环农业,利用副产品增收",
        ]
    else:
        lines += [
            "- ✅ 盈利良好:",
            "  - 保持现有经营策略",
            "  - 适当扩大优势品种规模",
            "  - 储备资金应对市场波动",
        ]
    return "\n".join(lines)


def circular_agriculture_report() -> str:
    """循环农业效益:直接复用 circular_agriculture.calc_synergy_benefit。"""
    plots = [p for p in read("plantation_log")
             if isinstance(p, dict) and p.get("type") == "crop"]
    batches = [b for b in read("livestock_log")
               if isinstance(b, dict) and b.get("type") == "livestock"]
    if not plots and not batches:
        return "# ♻️ 循环农业效益报告\n\n暂无种养数据,无法生成循环农业报告"

    lines = [
        "# ♻️ 循环农业效益报告",
        f"*生成时间: {date.today().isoformat()}*",
        "",
        "## 种养概况",
        "",
    ]
    total_area = sum(_num(p.get("area_mu")) for p in plots)
    total_head = sum(int(_num(b.get("survive_head") or b.get("count_head"))) for b in batches)
    if plots:
        lines.append(f"- 种植:{len(plots)} 地块 / {total_area:.1f} 亩 / "
                     f"{'、'.join(sorted({p.get('crop', '') for p in plots}))}")
    if batches:
        lines.append(f"- 养殖:{len(batches)} 批次 / {total_head} 头(只) / "
                     f"{'、'.join(sorted({b.get('species', '') for b in batches}))}")
    lines.append("")

    result = circular_agriculture.calc_synergy_benefit(
        _crop_units(plots), _livestock_units(batches))
    waste = result["waste_to_feed"]
    manure = result["manure_to_fertilizer"]
    summary = result["synergy_summary"]

    lines += ["## 种植副产品 → 养殖饲料", ""]
    if waste["details"]:
        for item in waste["details"]:
            for out in item["waste_outputs"]:
                lines.append(f"- {item['crop']}({item['area_mu']:g} 亩):"
                             f"{out['waste_type']} {out['waste_total_kg']:,.0f}kg → "
                             f"{out['feed_type']} {out['feed_total_kg']:,.0f}kg")
        lines.append(f"- **合计饲料 {waste['total_feed_kg']:,.0f}kg,"
                     f"替代价值 ¥{waste['total_feed_value_cny']:,.0f}**")
    else:
        lines.append("- 当前作物没有可计算的秸秆/副产品饲料转化数据")
    lines.append("")

    lines += ["## 养殖粪肥 → 种植有机肥", ""]
    if manure["details"]:
        for item in manure["details"]:
            lines.append(f"- {item['livestock']}({item['count_head']} 头/只):"
                         f"沤肥 {item['compost_total_kg']:,.0f}kg,"
                         f"可供 {item['mu_supplied']:g} 亩")
        lines.append(f"- **合计有机肥 {manure['total_compost_kg']:,.0f}kg,"
                     f"替代价值 ¥{manure['total_fertilizer_value_cny']:,.0f}**")
    else:
        lines.append("- 当前养殖品种没有可计算的粪肥转化数据")
    lines.append("")

    lines += [
        "## 循环农业总效益",
        "",
        f"- 饲料替代价值: ¥{waste['total_feed_value_cny']:,.0f}",
        f"- 化肥替代价值: ¥{manure['total_fertilizer_value_cny']:,.0f}",
        f"- 有机肥自给率: {summary['organic_fertilizer_self_sufficiency_pct']:.1f}%",
        f"- **年化节省(估算): ¥{summary['annual_savings_cny']:,.0f}**",
        "",
        "## 优化建议",
        "",
    ]
    for tip in summary["recommendations"]:
        lines.append(f"- {tip}")
    return "\n".join(lines)


# ============================================================
# CLI
# ============================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(description="农业专用报表生成工具")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("planting", help="种植进度报告")
    sub.add_parser("livestock", help="养殖批次报告")
    sub.add_parser("inventory", help="农产品库存报告")

    p_cost = sub.add_parser("cost", help="农业成本收益分析")
    p_cost.add_argument("--period", help="分析期间(YYYY-MM)")

    sub.add_parser("circular", help="循环农业效益报告")

    args = parser.parse_args()

    if args.cmd == "planting":
        print(planting_progress_report())
    elif args.cmd == "livestock":
        print(livestock_batch_report())
    elif args.cmd == "inventory":
        print(inventory_report())
    elif args.cmd == "cost":
        print(cost_benefit_analysis(args.period))
    elif args.cmd == "circular":
        print(circular_agriculture_report())
    else:
        parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
