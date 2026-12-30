#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""循环农业自动化计算模块（circular_agriculture.py · v3.1 新增）

种养结合循环农业的自动化计算与优化建议：
- 种植副产品→养殖饲料转化率计算
- 养殖副产品→种植有机肥转化率计算
- 循环农业模式推荐与收益估算
- 错峰用工优化建议

核心理念：种植+养殖不是两个独立模块，而是互相降本增效的循环系统
"""
from __future__ import annotations

import sys as _sys
_sys.dont_write_bytecode = True

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Dict, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config as cfg
from state import read


# ============================================================
# 数据模型
# ============================================================

@dataclass
class WasteToFeed:
    """种植副产品→养殖饲料转化"""
    source_crop: str           # 来源作物
    waste_type: str            # 废弃物类型（秸秆/麸皮/饼粕/果渣/菜叶）
    waste_kg_per_mu: float     # 每亩产出废弃物（kg）
    feed_conversion_rate: float # 转化率（0-1）
    feed_type: str             # 饲料类型（粗饲料/精饲料/青贮饲料）
    suitable_livestock: List[str] = field(default_factory=list)  # 适合饲喂的畜禽


@dataclass
class ManureToFertilizer:
    """养殖副产品→种植有机肥转化"""
    source_livestock: str      # 来源畜禽
    manure_type: str           # 粪肥类型（鲜粪/干粪/沼液/沼渣）
    manure_kg_per_head_day: float  # 每头每日产粪量（kg）
    nitrogen_pct: float        # 氮含量（%）
    phosphorus_pct: float      # 磷含量（%）
    potassium_pct: float       # 钾含量（%）
    compost_days: int          # 沤肥天数
    mu_per_head_year: float    # 每头粪肥可供应的亩数/年


@dataclass
class CircularMode:
    """循环农业模式"""
    name: str
    description: str
    min_area_mu: float
    max_area_mu: float
    investment_cny: tuple      # (最低, 最高)
    annual_profit_cny: tuple   # (最低, 最高)
    components: List[str]      # 组成要素
    synergy_effects: List[str] # 协同效应


# ============================================================
# 种植副产品→饲料数据
# ============================================================

WASTE_TO_FEED_DATA = {
    "水稻_秸秆": WasteToFeed(
        source_crop="水稻", waste_type="秸秆",
        waste_kg_per_mu=500, feed_conversion_rate=0.6,
        feed_type="粗饲料", suitable_livestock=["肉牛", "生猪"],
    ),
    "小麦_秸秆": WasteToFeed(
        source_crop="小麦", waste_type="秸秆",
        waste_kg_per_mu=400, feed_conversion_rate=0.5,
        feed_type="粗饲料", suitable_livestock=["肉牛", "生猪"],
    ),
    "玉米_秸秆": WasteToFeed(
        source_crop="玉米", waste_type="秸秆",
        waste_kg_per_mu=600, feed_conversion_rate=0.7,
        feed_type="青贮饲料", suitable_livestock=["肉牛", "生猪"],
    ),
    "玉米_麸皮": WasteToFeed(
        source_crop="玉米", waste_type="麸皮",
        waste_kg_per_mu=50, feed_conversion_rate=0.9,
        feed_type="精饲料", suitable_livestock=["蛋鸡", "肉鸡", "生猪"],
    ),
    "大豆_饼粕": WasteToFeed(
        source_crop="大豆", waste_type="饼粕",
        waste_kg_per_mu=80, feed_conversion_rate=0.95,
        feed_type="蛋白饲料", suitable_livestock=["蛋鸡", "肉鸡", "生猪", "肉牛"],
    ),
    "番茄_果渣": WasteToFeed(
        source_crop="番茄", waste_type="果渣",
        waste_kg_per_mu=300, feed_conversion_rate=0.4,
        feed_type="青贮饲料", suitable_livestock=["生猪"],
    ),
    "草莓_菜叶": WasteToFeed(
        source_crop="草莓", waste_type="菜叶",
        waste_kg_per_mu=200, feed_conversion_rate=0.5,
        feed_type="青饲料", suitable_livestock=["蛋鸡", "肉鸡"],
    ),
}


# ============================================================
# 养殖副产品→有机肥数据
# ============================================================

MANURE_TO_FERTILIZER_DATA = {
    "肉鸡": ManureToFertilizer(
        source_livestock="肉鸡", manure_type="鲜粪",
        manure_kg_per_head_day=0.12, nitrogen_pct=1.6,
        phosphorus_pct=1.5, potassium_pct=0.8,
        compost_days=30, mu_per_head_year=0.02,
    ),
    "蛋鸡": ManureToFertilizer(
        source_livestock="蛋鸡", manure_type="鲜粪",
        manure_kg_per_head_day=0.15, nitrogen_pct=1.8,
        phosphorus_pct=1.6, potassium_pct=0.9,
        compost_days=30, mu_per_head_year=0.025,
    ),
    "生猪": ManureToFertilizer(
        source_livestock="生猪", manure_type="鲜粪",
        manure_kg_per_head_day=3.0, nitrogen_pct=0.6,
        phosphorus_pct=0.4, potassium_pct=0.4,
        compost_days=60, mu_per_head_year=0.5,
    ),
    "肉牛": ManureToFertilizer(
        source_livestock="肉牛", manure_type="鲜粪",
        manure_kg_per_head_day=15.0, nitrogen_pct=0.4,
        phosphorus_pct=0.2, potassium_pct=0.3,
        compost_days=90, mu_per_head_year=2.0,
    ),
}


# ============================================================
# 循环农业经典模式
# ============================================================

CIRCULAR_MODES = [
    CircularMode(
        name="稻田养鱼",
        description="水稻田中养殖鲤鱼/鲫鱼，鱼吃害虫杂草，鱼粪肥田",
        min_area_mu=5, max_area_mu=10,
        investment_cny=(5000, 15000),
        annual_profit_cny=(10000, 30000),
        components=["水稻", "鲤鱼/鲫鱼"],
        synergy_effects=["鱼吃害虫减少农药", "鱼粪肥田减少化肥", "一水两用一田双收"],
    ),
    CircularMode(
        name="稻田养鸭",
        description="水稻田中放养鸭子，鸭吃害虫杂草，鸭粪肥田",
        min_area_mu=5, max_area_mu=10,
        investment_cny=(3000, 8000),
        annual_profit_cny=(10000, 20000),
        components=["水稻", "鸭子"],
        synergy_effects=["鸭吃害虫减少农药", "鸭粪肥田减少化肥", "鸭子除草减少人工"],
    ),
    CircularMode(
        name="林下养鸡",
        description="果园/林地放养土鸡，鸡吃虫除草，鸡粪肥林",
        min_area_mu=5, max_area_mu=20,
        investment_cny=(10000, 30000),
        annual_profit_cny=(20000, 50000),
        components=["果树/林木", "土鸡"],
        synergy_effects=["鸡吃害虫减少农药", "鸡粪肥林减少化肥", "林下空间充分利用"],
    ),
    CircularMode(
        name="蔬菜大棚+猪圈",
        description="大棚蔬菜与猪圈相邻，猪粪发酵产沼气，沼液沼渣种菜",
        min_area_mu=1, max_area_mu=3,
        investment_cny=(50000, 150000),
        annual_profit_cny=(30000, 80000),
        components=["蔬菜大棚", "生猪", "沼气池"],
        synergy_effects=["猪粪发酵产沼气", "沼液沼渣有机肥", "冬季大棚保温"],
    ),
    CircularMode(
        name="果园+蜜蜂",
        description="果园养蜂，蜜蜂授粉提高坐果率，蜂蜜增收",
        min_area_mu=5, max_area_mu=10,
        investment_cny=(10000, 30000),
        annual_profit_cny=(20000, 40000),
        components=["苹果/梨/桃", "蜜蜂"],
        synergy_effects=["蜜蜂授粉提高坐果率20-30%", "蜂蜜增收", "减少人工授粉成本"],
    ),
    CircularMode(
        name="鱼塘+莲藕",
        description="鱼塘种植莲藕，莲藕净化水质，鱼粪肥藕",
        min_area_mu=3, max_area_mu=10,
        investment_cny=(10000, 30000),
        annual_profit_cny=(20000, 50000),
        components=["莲藕", "草鱼/鲤鱼"],
        synergy_effects=["莲藕净化水质", "鱼粪肥藕", "一水两用"],
    ),
]


# ============================================================
# 计算函数
# ============================================================

def calc_waste_to_feed(crop: str, area_mu: float) -> Dict:
    """计算某作物副产品可转化为的饲料量
    
    Args:
        crop: 作物名称
        area_mu: 种植面积（亩）
    
    Returns:
        各类副产品的饲料转化结果
    """
    results = []
    for key, data in WASTE_TO_FEED_DATA.items():
        if data.source_crop == crop:
            waste_total = data.waste_kg_per_mu * area_mu
            feed_total = waste_total * data.feed_conversion_rate
            results.append({
                "waste_type": data.waste_type,
                "waste_total_kg": round(waste_total, 1),
                "feed_type": data.feed_type,
                "feed_total_kg": round(feed_total, 1),
                "suitable_livestock": data.suitable_livestock,
                "feed_value_cny": round(feed_total * 2.5, 2),  # 按均价2.5元/kg估算
            })
    
    return {
        "crop": crop,
        "area_mu": area_mu,
        "waste_outputs": results,
        "total_feed_kg": sum(r["feed_total_kg"] for r in results),
        "total_feed_value_cny": sum(r["feed_value_cny"] for r in results),
    }


def calc_manure_to_fertilizer(livestock: str, count_head: int, days: int = 365) -> Dict:
    """计算养殖粪肥可供应的有机肥
    
    Args:
        livestock: 畜禽名称
        count_head: 存栏数量
        days: 计算天数（默认一年）
    
    Returns:
        粪肥产出与可供应面积
    """
    if livestock not in MANURE_TO_FERTILIZER_DATA:
        return {"error": f"不支持的畜禽: {livestock}"}
    
    data = MANURE_TO_FERTILIZER_DATA[livestock]
    manure_total = data.manure_kg_per_head_day * count_head * days
    compost_total = manure_total * 0.7  # 沤肥后重量减少30%
    
    # 按每亩施用1000kg有机肥计算
    mu_supplied = compost_total / 1000
    
    # 养分含量估算
    n_kg = compost_total * data.nitrogen_pct / 100
    p_kg = compost_total * data.phosphorus_pct / 100
    k_kg = compost_total * data.potassium_pct / 100
    
    # 替代化肥价值（按尿素2.5元/kg、复合肥3.5元/kg估算）
    fertilizer_value = n_kg * 2.5 * 2.5 + (p_kg + k_kg) * 3.5  # 尿素含氮46%，简化计算
    
    return {
        "livestock": livestock,
        "count_head": count_head,
        "days": days,
        "manure_total_kg": round(manure_total, 1),
        "compost_total_kg": round(compost_total, 1),
        "nutrients": {
            "nitrogen_kg": round(n_kg, 1),
            "phosphorus_kg": round(p_kg, 1),
            "potassium_kg": round(k_kg, 1),
        },
        "mu_supplied": round(mu_supplied, 1),
        "fertilizer_value_cny": round(fertilizer_value, 2),
        "compost_days": data.compost_days,
    }


def recommend_circular_mode(area_mu: float, budget_cny: float, 
                           has_cropland: bool = True, 
                           has_livestock: bool = False) -> List[Dict]:
    """根据条件推荐循环农业模式
    
    Args:
        area_mu: 可用面积（亩）
        budget_cny: 预算（元）
        has_cropland: 是否有耕地
        has_livestock: 是否已有养殖
    
    Returns:
        推荐的模式列表（按预期收益排序）
    """
    recommendations = []
    
    for mode in CIRCULAR_MODES:
        # 面积筛选
        if area_mu < mode.min_area_mu:
            continue
        
        # 预算筛选
        if budget_cny < mode.investment_cny[0]:
            continue
        
        # 计算匹配度得分
        score = 0
        
        # 面积匹配度（越大越好，但不要过大）
        effective_area = min(area_mu, mode.max_area_mu)
        area_score = effective_area / mode.max_area_mu * 30
        score += area_score
        
        # 预算匹配度
        budget_ratio = budget_cny / mode.investment_cny[1]
        budget_score = min(budget_ratio * 20, 20)
        score += budget_score
        
        # 预期收益
        profit_score = mode.annual_profit_cny[1] / 10000 * 10  # 每万元收益10分
        score += profit_score
        
        recommendations.append({
            "mode": mode.name,
            "description": mode.description,
            "required_area_mu": f"{mode.min_area_mu}-{mode.max_area_mu}",
            "investment_cny": f"{mode.investment_cny[0]:,}-{mode.investment_cny[1]:,}",
            "annual_profit_cny": f"{mode.annual_profit_cny[0]:,}-{mode.annual_profit_cny[1]:,}",
            "components": mode.components,
            "synergy_effects": mode.synergy_effects,
            "match_score": round(score, 1),
            "effective_area_mu": effective_area,
        })
    
    # 按匹配度排序
    recommendations.sort(key=lambda x: x["match_score"], reverse=True)
    return recommendations


def calc_synergy_benefit(crops: List[Dict], livestock: List[Dict]) -> Dict:
    """计算种养结合的协同效益
    
    Args:
        crops: 种植作物列表 [{"crop": "水稻", "area_mu": 5}, ...]
        livestock: 养殖列表 [{"species": "生猪", "count_head": 20}, ...]
    
    Returns:
        协同效益汇总
    """
    # 种植副产品→饲料
    total_feed_from_waste = 0
    total_feed_value = 0
    waste_details = []
    
    for crop_info in crops:
        result = calc_waste_to_feed(crop_info["crop"], crop_info["area_mu"])
        total_feed_from_waste += result["total_feed_kg"]
        total_feed_value += result["total_feed_value_cny"]
        if result["waste_outputs"]:
            waste_details.append(result)
    
    # 养殖粪肥→有机肥
    total_manure = 0
    total_fertilizer_value = 0
    total_mu_supplied = 0
    manure_details = []
    
    for livestock_info in livestock:
        result = calc_manure_to_fertilizer(livestock_info["species"], livestock_info["count_head"])
        if "error" not in result:
            total_manure += result["compost_total_kg"]
            total_fertilizer_value += result["fertilizer_value_cny"]
            total_mu_supplied += result["mu_supplied"]
            manure_details.append(result)
    
    # 种植总面积
    total_crop_area = sum(c.get("area_mu", 0) for c in crops)
    
    # 有机肥自给率
    self_sufficiency = min(total_mu_supplied / total_crop_area * 100, 100) if total_crop_area > 0 else 0
    
    return {
        "waste_to_feed": {
            "total_feed_kg": round(total_feed_from_waste, 1),
            "total_feed_value_cny": round(total_feed_value, 2),
            "details": waste_details,
        },
        "manure_to_fertilizer": {
            "total_compost_kg": round(total_manure, 1),
            "total_fertilizer_value_cny": round(total_fertilizer_value, 2),
            "mu_supplied": round(total_mu_supplied, 1),
            "details": manure_details,
        },
        "synergy_summary": {
            "total_crop_area_mu": total_crop_area,
            "organic_fertilizer_self_sufficiency_pct": round(self_sufficiency, 1),
            "annual_savings_cny": round(total_feed_value + total_fertilizer_value, 2),
            "recommendations": _generate_synergy_recommendations(
                total_crop_area, len(livestock), self_sufficiency
            ),
        },
    }


def _generate_synergy_recommendations(crop_area: float, livestock_count: int, 
                                      self_sufficiency: float) -> List[str]:
    """生成协同效应建议"""
    recommendations = []
    
    if crop_area == 0:
        recommendations.append("暂无种植数据，建议先规划种植地块")
    elif livestock_count == 0:
        recommendations.append("暂无养殖数据，建议考虑引入养殖实现循环农业")
    else:
        if self_sufficiency < 50:
            recommendations.append("有机肥自给率偏低，可考虑扩大养殖规模或增加堆肥设施")
        elif self_sufficiency < 80:
            recommendations.append("有机肥自给率良好，继续优化粪肥收集与沤肥流程")
        else:
            recommendations.append("有机肥自给率优秀，可考虑向周边农户出售多余有机肥")
        
        if crop_area >= 10 and livestock_count >= 2:
            recommendations.append("种养规模较大，建议建立秸秆收储与饲料加工一体化设施")
        
        recommendations.append("建议错峰用工：春季种植为主，夏秋季种养并行，冬季加工销售为主")
    
    return recommendations


def calc_labor_schedule(crops: List[Dict], livestock: List[Dict]) -> Dict:
    """计算错峰用工安排
    
    Args:
        crops: 种植作物列表
        livestock: 养殖列表
    
    Returns:
        各月用工需求与建议
    """
    # 简化模型：按月统计用工需求
    monthly_labor = {m: {"planting": 0, "livestock": 0, "processing": 0} for m in range(1, 13)}
    
    # 种植用工（简化：每亩每月用工天数）
    planting_calendar = {
        "水稻": {3: 2, 4: 3, 5: 2, 6: 1, 7: 1, 8: 1, 9: 3, 10: 2},
        "小麦": {10: 2, 11: 2, 3: 1, 4: 1, 5: 1, 6: 3},
        "玉米": {4: 2, 5: 3, 6: 1, 7: 1, 8: 1, 9: 3},
        "番茄": {3: 2, 4: 3, 5: 2, 6: 2, 7: 2, 8: 2, 9: 2, 10: 1},
        "大白菜": {8: 2, 9: 3, 10: 2, 11: 1},
    }
    
    for crop_info in crops:
        crop = crop_info.get("crop", "")
        area = crop_info.get("area_mu", 0)
        calendar = planting_calendar.get(crop, {})
        for month, days_per_mu in calendar.items():
            monthly_labor[month]["planting"] += days_per_mu * area
    
    # 养殖用工（简化：每月固定用工）
    for livestock_info in livestock:
        species = livestock_info.get("species", "")
        count = livestock_info.get("count_head", 0)
        
        # 简化：每100头/只每月用工天数
        labor_per_100 = {"肉鸡": 5, "蛋鸡": 8, "生猪": 10, "肉牛": 12, "草鱼": 3}
        base_labor = labor_per_100.get(species, 5) * count / 100
        
        for month in range(1, 13):
            monthly_labor[month]["livestock"] += base_labor
    
    # 加工销售用工（冬季为主）
    for month in [11, 12, 1, 2]:
        monthly_labor[month]["processing"] = 5  # 假设冬季加工销售每月5天
    
    # 计算总用工与峰值
    total_labor = {}
    peak_month = 1
    peak_total = 0
    
    for month, labor in monthly_labor.items():
        total = labor["planting"] + labor["livestock"] + labor["processing"]
        total_labor[month] = {
            "total_days": round(total, 1),
            "planting_days": round(labor["planting"], 1),
            "livestock_days": round(labor["livestock"], 1),
            "processing_days": round(labor["processing"], 1),
        }
        if total > peak_total:
            peak_total = total
            peak_month = month
    
    return {
        "monthly_labor": total_labor,
        "peak_month": peak_month,
        "peak_days": round(peak_total, 1),
        "suggestions": _generate_labor_suggestions(total_labor),
    }


def _generate_labor_suggestions(monthly_labor: Dict) -> List[str]:
    """生成用工建议"""
    suggestions = []
    
    # 找出用工高峰月份
    high_labor_months = []
    for month, labor in monthly_labor.items():
        if labor["total_days"] > 20:
            high_labor_months.append(month)
    
    if high_labor_months:
        months_str = "、".join([f"{m}月" for m in high_labor_months])
        suggestions.append(f"用工高峰在{months_str}，建议提前招聘季节工")
    
    # 检查是否有用工低谷
    low_labor_months = []
    for month, labor in monthly_labor.items():
        if labor["total_days"] < 5:
            low_labor_months.append(month)
    
    if low_labor_months:
        months_str = "、".join([f"{m}月" for m in low_labor_months])
        suggestions.append(f"{months_str}用工较少，可安排设备维护或培训学习")
    
    suggestions.append("建议一人公司控制长期工≤2人，季节工≤5人")
    
    return suggestions


# ============================================================
# CLI
# ============================================================

def main():
    import argparse
    
    parser = argparse.ArgumentParser(description="循环农业自动化计算工具")
    sub = parser.add_subparsers(dest="cmd")
    
    p_waste = sub.add_parser("waste", help="计算种植副产品→饲料")
    p_waste.add_argument("crop", help="作物名称")
    p_waste.add_argument("area_mu", type=float, help="种植面积（亩）")
    
    p_manure = sub.add_parser("manure", help="计算养殖粪肥→有机肥")
    p_manure.add_argument("livestock", help="畜禽名称")
    p_manure.add_argument("count_head", type=int, help="存栏数量")
    p_manure.add_argument("--days", type=int, default=365, help="计算天数")
    
    p_recommend = sub.add_parser("recommend", help="推荐循环农业模式")
    p_recommend.add_argument("area_mu", type=float, help="可用面积（亩）")
    p_recommend.add_argument("budget_cny", type=float, help="预算（元）")
    p_recommend.add_argument("--has-livestock", action="store_true", help="已有养殖")
    
    p_synergy = sub.add_parser("synergy", help="计算种养协同效益")
    p_synergy.add_argument("crops_json", help='种植作物JSON: [{"crop":"水稻","area_mu":5}]')
    p_synergy.add_argument("livestock_json", help='养殖JSON: [{"species":"生猪","count_head":20}]')
    
    args = parser.parse_args()
    
    if args.cmd == "waste":
        result = calc_waste_to_feed(args.crop, args.area_mu)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    
    elif args.cmd == "manure":
        result = calc_manure_to_fertilizer(args.livestock, args.count_head, args.days)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    
    elif args.cmd == "recommend":
        recommendations = recommend_circular_mode(args.area_mu, args.budget_cny, 
                                                 has_livestock=args.has_livestock)
        if recommendations:
            print("推荐循环农业模式：\n")
            for i, rec in enumerate(recommendations[:3], 1):
                print(f"{i}. {rec['mode']}（匹配度: {rec['match_score']}分）")
                print(f"   {rec['description']}")
                print(f"   面积需求: {rec['required_area_mu']}亩")
                print(f"   投资: ¥{rec['investment_cny']}")
                print(f"   年收益: ¥{rec['annual_profit_cny']}")
                print(f"   协同效应: {', '.join(rec['synergy_effects'])}")
                print()
        else:
            print("暂无符合条件的推荐模式，请调整面积或预算")
    
    elif args.cmd == "synergy":
        try:
            crops = json.loads(args.crops_json)
            livestock = json.loads(args.livestock_json)
            result = calc_synergy_benefit(crops, livestock)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        except json.JSONDecodeError as e:
            print(f"JSON解析错误: {e}")
            return 1
    
    else:
        parser.print_help()
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
