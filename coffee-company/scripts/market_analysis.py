#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""农产品行情分析工具（market_analysis.py · 农业经营模块）

v2.3 适配：复用本 skill 的 state.py（market_prices 为 LIST 表，
append 自动补 ts），从 one-person-farm 合并。

核心能力：
- 趋势分析（同环比）
- 多品种对比
- 价格预测（基于历史均值+季节性）
- 异常检测（涨跌幅超阈值）

数据源：用户输入 / akshare / 一亩田（CLI 自由接入）
"""
from __future__ import annotations

import sys as _sys
_sys.dont_write_bytecode = True

import argparse
import json
import sys
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean, stdev

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config as cfg
from state import read, append


@dataclass
class PricePoint:
    """单条价格数据。"""
    date: str           # YYYY-MM-DD
    product: str        # 品种
    origin: str         # 产地
    wholesale_cny: float    # 批发价 元/kg
    retail_cny: float       # 零售价 元/kg
    trend: str = ""        # 趋势描述


# ============================================================
# memory 读写（适配 LIST 表）
# ============================================================

def _num(v, default: float = 0.0) -> float:
    """安全转 float，容忍字符串/缺失。"""
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _to_point(rec: dict) -> PricePoint:
    """dict → PricePoint。容忍残缺记录（缺字段用默认值，不崩溃）。"""
    return PricePoint(
        date=rec.get("date", ""),
        product=rec.get("product", ""),
        origin=rec.get("origin", "未知"),
        wholesale_cny=_num(rec.get("wholesale_cny")),
        retail_cny=_num(rec.get("retail_cny")),
        trend=rec.get("trend", ""),
    )


def _load_prices() -> list[PricePoint]:
    """从 market_prices LIST 表读全部行情（容错残缺记录）。"""
    return [_to_point(r) for r in read("market_prices")]


# ============================================================
# 趋势分析
# ============================================================

def compute_yoy_pct(current: float, year_ago: float) -> float:
    """同比涨跌幅（%）。"""
    if year_ago == 0:
        return 0.0
    return (current - year_ago) / year_ago * 100


def compute_mom_pct(current: float, month_ago: float) -> float:
    """环比涨跌幅（%）。"""
    if month_ago == 0:
        return 0.0
    return (current - month_ago) / month_ago * 100


def analyze_trend(prices: list[float]) -> str:
    """根据近期价格序列判断趋势。"""
    if len(prices) < 4:
        return "数据不足"
    n = len(prices)
    recent_3 = prices[-3:]
    avg_3 = mean(recent_3)
    if n >= 6:
        prev = prices[-6:-3]
    else:
        prev = prices[: n - 3]  # 4-5 个点时用前半段对比
    avg_prev = mean(prev)
    if avg_3 > avg_prev * 1.05:
        return "↑ 上涨"
    elif avg_3 < avg_prev * 0.95:
        return "↓ 下跌"
    else:
        return "→ 平稳"


# ============================================================
# 季节性预测
# ============================================================

def _month_of(p: PricePoint) -> int | None:
    """安全取日期月份,残缺记录(缺/坏 date)直接跳过而不崩溃。"""
    try:
        return datetime.fromisoformat(str(p.date)).month
    except (ValueError, TypeError):
        return None


def predict_seasonal(historical: list[PricePoint], target_month: int) -> dict:
    """基于历史同期数据预测。"""
    same_month = [
        p.wholesale_cny for p in historical
        if _month_of(p) == target_month
    ]
    if not same_month:
        return {"error": f"没有 {target_month} 月的历史数据"}

    avg = mean(same_month)
    std = stdev(same_month) if len(same_month) >= 2 else 0
    # 首值为 0(残缺记录默认值)时不算趋势,避免除零崩溃
    trend = ((same_month[-1] - same_month[0]) / same_month[0] * 100
             if len(same_month) >= 2 and same_month[0] else 0)

    return {
        "target_month": target_month,
        "sample_count": len(same_month),
        "predicted_wholesale_cny": round(avg, 2),
        "std_deviation": round(std, 2),
        "confidence_range": [round(avg - std, 2), round(avg + std, 2)],
        "historical_trend_pct": round(trend, 2),
    }


# ============================================================
# 多品种对比
# ============================================================

def compare_products(latest_prices: list[PricePoint]) -> list[dict]:
    """对比多个品种的当前价格和趋势。"""
    return [
        {
            "product": p.product,
            "wholesale_cny": p.wholesale_cny,
            "retail_cny": p.retail_cny,
            "spread_cny": round(p.retail_cny - p.wholesale_cny, 2),
            "spread_pct": round((p.retail_cny - p.wholesale_cny) / p.wholesale_cny * 100, 1)
                          if p.wholesale_cny > 0 else 0,
            "date": p.date,
        }
        for p in latest_prices
    ]


# ============================================================
# 异常检测
# ============================================================

ANOMALY_THRESHOLD_PCT = cfg.FARM_RISK_THRESHOLDS["price_anomaly_pct"]  # 单日涨跌超阈值


def detect_anomalies(prices: list[PricePoint]) -> list[dict]:
    """检测异常波动（单日涨跌幅超阈值）。"""
    anomalies = []
    by_product: dict[str, list[PricePoint]] = {}
    for p in prices:
        by_product.setdefault(p.product, []).append(p)
    for product, ps in by_product.items():
        ps.sort(key=lambda x: x.date)
        for i in range(1, len(ps)):
            prev, curr = ps[i - 1], ps[i]
            if prev.wholesale_cny == 0:
                continue
            change_pct = (curr.wholesale_cny - prev.wholesale_cny) / prev.wholesale_cny * 100
            if abs(change_pct) >= ANOMALY_THRESHOLD_PCT:
                anomalies.append({
                    "product": product,
                    "date": curr.date,
                    "prev_cny": prev.wholesale_cny,
                    "curr_cny": curr.wholesale_cny,
                    "change_pct": round(change_pct, 2),
                    "alert_level": "urgent" if abs(change_pct) >= 25 else "warning",
                })
    return anomalies


# ============================================================
# 价格报告生成
# ============================================================

def generate_daily_report(prices: list[PricePoint]) -> str:
    """生成每日行情报告（Markdown）。"""
    if not prices:
        return "# 行情日报\n\n暂无数据"

    by_product: dict[str, list[PricePoint]] = {}
    for p in prices:
        by_product.setdefault(p.product, []).append(p)

    lines = [
        f"# 行情日报 {datetime.now():%Y-%m-%d}",
        "",
        "## 主要品种价格",
        "",
        "| 品种 | 今日批发 | 今日零售 | 产地 | 日期 |",
        "|------|---------|---------|------|------|",
    ]
    latest = []
    for product, ps in by_product.items():
        ps.sort(key=lambda x: x.date, reverse=True)
        if ps:
            latest.append(ps[0])
    latest.sort(key=lambda x: x.product)
    for p in latest:
        lines.append(
            f"| {p.product} | {p.wholesale_cny:.2f} | {p.retail_cny:.2f} | "
            f"{p.origin} | {p.date} |"
        )

    anomalies = detect_anomalies(prices)
    if anomalies:
        lines.extend(["", "## ⚠ 异常波动", ""])
        for a in anomalies:
            sign = "↑" if a["change_pct"] > 0 else "↓"
            lines.append(
                f"- **{a['product']}** {a['date']}: {sign} {a['change_pct']:+.1f}% "
                f"({a['prev_cny']} → {a['curr_cny']}) [{a['alert_level']}]"
            )

    lines.extend(["", "## 操作建议", ""])
    for p in latest:
        trend = analyze_trend([pp.wholesale_cny for pp in by_product[p.product][-6:]])
        lines.append(f"- **{p.product}**({trend}):关注后续 7 天走势")

    return "\n".join(lines)


# ============================================================
# CLI
# ============================================================

def main():
    parser = argparse.ArgumentParser(description="农产品行情分析工具")
    sub = parser.add_subparsers(dest="cmd")

    p_input = sub.add_parser("input", help="录入价格数据")
    p_input.add_argument("data_json", help='JSON: {"product": "...", "wholesale_cny": 4.5, "retail_cny": 6.0, "origin": "山东"}')

    p_trend = sub.add_parser("trend", help="查看趋势")
    p_trend.add_argument("product")

    p_predict = sub.add_parser("predict", help="预测某月价格")
    p_predict.add_argument("product")
    p_predict.add_argument("month", type=int)

    sub.add_parser("report", help="生成日报")
    sub.add_parser("anomalies", help="异常检测")

    args = parser.parse_args()

    if args.cmd == "input":
        try:
            d = json.loads(args.data_json)
            point = PricePoint(
                date=datetime.now().strftime("%Y-%m-%d"),
                product=d["product"],
                origin=d.get("origin", "本地"),
                wholesale_cny=d["wholesale_cny"],
                retail_cny=d.get("retail_cny", d["wholesale_cny"] * 1.5),
            )
            append("market_prices", asdict(point))
            print(f"✓ 已记录: {point.product} 批发 {point.wholesale_cny} 元/kg")
        except (json.JSONDecodeError, KeyError) as e:
            print(f"错误: {e}")
            return 1

    elif args.cmd == "trend":
        all_prices = _load_prices()
        product_prices = [p for p in all_prices if p.product == args.product]
        if not product_prices:
            print(f"无 {args.product} 数据")
            return 0
        product_prices.sort(key=lambda x: x.date)
        prices = [p.wholesale_cny for p in product_prices]
        trend = analyze_trend(prices)
        mom = compute_mom_pct(prices[-1], prices[-30]) if len(prices) >= 30 else 0
        print(f"{args.product}: 最新 {prices[-1]} 元/kg, 趋势 {trend}, 30日环比 {mom:+.1f}%")

    elif args.cmd == "predict":
        product_prices = [p for p in _load_prices() if p.product == args.product]
        result = predict_seasonal(product_prices, args.month)
        print(json.dumps(result, ensure_ascii=False, indent=2))

    elif args.cmd == "report":
        print(generate_daily_report(_load_prices()))

    elif args.cmd == "anomalies":
        anomalies = detect_anomalies(_load_prices())
        print(json.dumps(anomalies, ensure_ascii=False, indent=2))

    else:
        parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
