#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""农业补贴申报辅助（subsidy.py · 农业经营模块）

适配：复用本 skill 的 state.py（subsidy_log 为 LIST 表，append 自动补 ts）。

核心能力：
- 政策匹配：按经营类型推荐可申报补贴
- 补贴清单：列出常见补贴 + 金额基准
- 材料清单：逐项核对申报材料
- 补贴估算：按面积/头数估算申报金额

注意：各省政策不同，实际以当地农业农村局当年文件为准。
"""
from __future__ import annotations

import sys as _sys
_sys.dont_write_bytecode = True

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config as cfg
from state import append


# ============================================================
# 补贴目录（name → 说明/类别/材料/估算方式）
# ============================================================

SUBSIDIES = {
    "耕地地力保护补贴": {
        "category": "种植",
        "amount_note": f"{cfg.SUBSIDY_BENCHMARKS['耕地地力保护'][0]}-{cfg.SUBSIDY_BENCHMARKS['耕地地力保护'][1]} 元/亩",
        "estimate_per_unit": cfg.SUBSIDY_BENCHMARKS["耕地地力保护"][0],  # 按亩
        "unit": "亩",
        "materials": ["土地承包经营权证", "身份证", "一卡通/存折", "种植面积确认表"],
        "note": "普惠性补贴，有地即补，直接打款",
    },
    "种粮补贴_水稻": {
        "category": "种植",
        "amount_note": f"{cfg.SUBSIDY_BENCHMARKS['种粮直补_水稻'][0]}-{cfg.SUBSIDY_BENCHMARKS['种粮直补_水稻'][1]} 元/亩",
        "estimate_per_unit": cfg.SUBSIDY_BENCHMARKS["种粮直补_水稻"][0],
        "unit": "亩",
        "materials": ["耕地确权证", "水稻种植面积申报表", "身份证", "一卡通"],
        "note": "种水稻即补，按当年核实的实际种植面积",
    },
    "种粮补贴_小麦": {
        "category": "种植",
        "amount_note": f"{cfg.SUBSIDY_BENCHMARKS['种粮直补_小麦'][0]}-{cfg.SUBSIDY_BENCHMARKS['种粮直补_小麦'][1]} 元/亩",
        "estimate_per_unit": cfg.SUBSIDY_BENCHMARKS["种粮直补_小麦"][0],
        "unit": "亩",
        "materials": ["耕地确权证", "小麦种植面积申报表", "身份证", "一卡通"],
        "note": "冬小麦收获前核实面积",
    },
    "种粮补贴_玉米": {
        "category": "种植",
        "amount_note": f"{cfg.SUBSIDY_BENCHMARKS['种粮直补_玉米'][0]}-{cfg.SUBSIDY_BENCHMARKS['种粮直补_玉米'][1]} 元/亩",
        "estimate_per_unit": cfg.SUBSIDY_BENCHMARKS["种粮直补_玉米"][0],
        "unit": "亩",
        "materials": ["耕地确权证", "玉米种植面积申报表", "身份证", "一卡通"],
        "note": "夏玉米秋收前核实",
    },
    "能繁母猪保险": {
        "category": "养殖",
        "amount_note": f"{cfg.SUBSIDY_BENCHMARKS['能繁母猪保险']} 元/头保额",
        "estimate_per_unit": cfg.SUBSIDY_BENCHMARKS["能繁母猪保险"],
        "unit": "头",
        "materials": ["动物防疫合格证", "能繁母猪佩戴耳标清单", "养殖档案", "身份证"],
        "note": "政策性保险，保费财政补贴 80%，病死理赔",
    },
    "育肥猪保险": {
        "category": "养殖",
        "amount_note": f"{cfg.SUBSIDY_BENCHMARKS['育肥猪保险']} 元/头保额",
        "estimate_per_unit": cfg.SUBSIDY_BENCHMARKS["育肥猪保险"],
        "unit": "头",
        "materials": ["动物防疫合格证", "育肥猪清单", "养殖档案"],
        "note": "政策性保险，保费财政补贴约 80%",
    },
    "水稻保险": {
        "category": "种植",
        "amount_note": f"{cfg.SUBSIDY_BENCHMARKS['水稻保险']} 元/亩保额",
        "estimate_per_unit": cfg.SUBSIDY_BENCHMARKS["水稻保险"],
        "unit": "亩",
        "materials": ["土地承包经营权证", "水稻种植面积", "身份证"],
        "note": "政策性保险，受灾赔付",
    },
    "小麦保险": {
        "category": "种植",
        "amount_note": f"{cfg.SUBSIDY_BENCHMARKS['小麦保险']} 元/亩保额",
        "estimate_per_unit": cfg.SUBSIDY_BENCHMARKS["小麦保险"],
        "unit": "亩",
        "materials": ["土地承包经营权证", "小麦种植面积", "身份证"],
        "note": "政策性保险，受灾赔付",
    },
    "玉米保险": {
        "category": "种植",
        "amount_note": f"{cfg.INSURANCE_PLANS['玉米种植险']['coverage_per_unit_cny']} 元/亩保额",
        "estimate_per_unit": cfg.INSURANCE_PLANS["玉米种植险"]["coverage_per_unit_cny"],
        "unit": "亩",
        "materials": list(cfg.INSURANCE_PLANS["玉米种植险"]["materials"]),
        "note": "政策性保险，费率与财政补贴以当地条款为准",
    },
    "家禽保险": {
        "category": "养殖",
        "amount_note": f"{cfg.INSURANCE_PLANS['家禽养殖险']['coverage_per_unit_cny']} 元/只保额",
        "estimate_per_unit": cfg.INSURANCE_PLANS["家禽养殖险"]["coverage_per_unit_cny"],
        "unit": "只",
        "materials": list(cfg.INSURANCE_PLANS["家禽养殖险"]["materials"]),
        "note": "政策性保险，费率与财政补贴以当地条款为准",
    },
    "肉牛保险": {
        "category": "养殖",
        "amount_note": f"{cfg.INSURANCE_PLANS['肉牛养殖险']['coverage_per_unit_cny']} 元/头保额",
        "estimate_per_unit": cfg.INSURANCE_PLANS["肉牛养殖险"]["coverage_per_unit_cny"],
        "unit": "头",
        "materials": list(cfg.INSURANCE_PLANS["肉牛养殖险"]["materials"]),
        "note": "政策性保险，费率与财政补贴以当地条款为准",
    },
    "农机购置补贴": {
        "category": "农机",
        "amount_note": "按机型目录定额补贴（国补+省补）",
        "estimate_per_unit": None,
        "unit": "台",
        "materials": ["购机发票", "农机出厂合格证", "身份证", "农机具购置补贴申请表"],
        "note": "在农机购置补贴目录内的机具可申报",
    },
    "特色产业补贴": {
        "category": "种植",
        "amount_note": "按当地产业规划（中药材/食用菌/特色水果等）",
        "estimate_per_unit": None,
        "unit": "项目",
        "materials": ["项目实施方案", "营业执照/家庭农场证", "投入票据", "村委证明"],
        "note": "各地政策差异大，需关注农业农村局申报通知",
    },
}


# ============================================================
# 政策匹配
# ============================================================

def match(crops: list = None, livestock: list = None, has_machinery: bool = False,
          business_type: str = "") -> list:
    """按经营内容推荐可申报补贴(作物/畜禽逐项对应保险,不跨品种误配)。"""
    hits = []
    crops = [c for c in (crops or []) if c]
    livestock = [l for l in (livestock or []) if l]

    grain_insurance = {"水稻": "水稻保险", "小麦": "小麦保险", "玉米": "玉米保险"}
    for crop in crops:
        if crop in grain_insurance:
            hits.append(f"种粮补贴_{crop}")
            hits.append(grain_insurance[crop])
    if any(c in grain_insurance for c in crops):
        hits.append("耕地地力保护补贴")

    if "生猪" in livestock:
        hits.append("能繁母猪保险")
        hits.append("育肥猪保险")
    if any(sp in ("肉鸡", "蛋鸡", "鸡", "鸭", "鹅", "家禽") for sp in livestock):
        hits.append("家禽保险")
    if "肉牛" in livestock:
        hits.append("肉牛保险")

    if has_machinery or "农机" in business_type:
        hits.append("农机购置补贴")

    if any(c in ("番茄", "黄瓜", "草莓", "苹果", "中药材", "食用菌") for c in crops):
        hits.append("特色产业补贴")

    return list(dict.fromkeys(hits))


# ============================================================
# 补贴清单 / 材料清单 / 估算
# ============================================================

def list_all() -> list:
    """全部补贴目录。"""
    return [
        {"name": k, **v}
        for k, v in SUBSIDIES.items()
    ]


def checklist(name: str) -> dict:
    """某补贴的材料清单。"""
    if name not in SUBSIDIES:
        raise ValueError(f"未知补贴: {name}（可选: {', '.join(SUBSIDIES)}）")
    return SUBSIDIES[name]


def estimate(name: str, quantity: float) -> dict:
    """按数量估算补贴金额。"""
    if name not in SUBSIDIES:
        raise ValueError(f"未知补贴: {name}")
    info = SUBSIDIES[name]
    per = info.get("estimate_per_unit")
    if per is None:
        return {"name": name, "quantity": quantity, "estimate_cny": None,
                "note": info["amount_note"] + "（需按项目实际核定）"}
    return {
        "name": name, "quantity": quantity, "unit": info["unit"],
        "per_unit_cny": per,
        "estimate_cny": round(per * quantity, 2),
        "note": info["amount_note"],
    }


def log_application(name: str, quantity: float, amount_cny: float, status: str = "申报中"):
    """记录一次补贴申报到 subsidy_log。"""
    rec = {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "subsidy": name,
        "quantity": quantity,
        "amount_cny": amount_cny,
        "status": status,
    }
    append("subsidy_log", rec)
    return rec


# ============================================================
# CLI
# ============================================================

def main():
    parser = argparse.ArgumentParser(description="农业补贴申报辅助")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("list", help="列出全部补贴")

    p_match = sub.add_parser("match", help="按经营内容匹配补贴")
    p_match.add_argument("--crops", nargs="*", default=[], help="作物，如 水稻 番茄")
    p_match.add_argument("--livestock", nargs="*", default=[], help="养殖，如 生猪 蛋鸡")
    p_match.add_argument("--machinery", action="store_true", help="有农机")
    p_match.add_argument("--type", default="", help="经营类型描述")

    p_check = sub.add_parser("checklist", help="某补贴的材料清单")
    p_check.add_argument("name")

    p_est = sub.add_parser("estimate", help="估算补贴金额")
    p_est.add_argument("name")
    p_est.add_argument("quantity", type=float)

    args = parser.parse_args()

    if args.cmd == "list":
        for s in list_all():
            print(f"- **{s['name']}** [{s['category']}] {s['amount_note']}")
    elif args.cmd == "match":
        hits = match(args.crops, args.livestock, args.machinery, args.type)
        if not hits:
            print("未匹配到常见补贴，建议咨询当地农业农村局")
            return 0
        print("匹配到的补贴:")
        for h in hits:
            print(f"  → {h}（{SUBSIDIES[h]['amount_note']}）")
    elif args.cmd == "checklist":
        try:
            info = checklist(args.name)
        except ValueError as e:
            print(f"错误: {e}")
            return 1
        print(f"# {args.name}")
        print(f"- 类别: {info['category']}")
        print(f"- 金额: {info['amount_note']}")
        print(f"- 说明: {info['note']}")
        print("\n## 申报材料")
        for i, m in enumerate(info["materials"], 1):
            print(f"{i}. {m}")
    elif args.cmd == "estimate":
        try:
            r = estimate(args.name, args.quantity)
        except ValueError as e:
            print(f"错误: {e}")
            return 1
        if r["estimate_cny"] is None:
            print(f"{r['name']}: {r['note']}")
        else:
            print(f"{r['name']} × {r['quantity']} {r['unit']}"
                  f" → 预计 {r['estimate_cny']:,.2f} 元（{r['note']}）")
    else:
        parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
