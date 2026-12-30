#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""农业风险预警工具（risk_alert.py · 农业经营模块）

v2.3 适配：复用本 skill 的 state.py。告警经 _to_alert 写 alerts 表
（进入老板"按时推进任务"待办），同时写 risk_log 留审计。

核心能力：
- 天气灾害预警
- 病虫害高发期提醒
- 价格异常监控
- 现金流断裂预警
- 食品安全检查

一人公司特别关注：现金流 > 病虫害 > 天气 > 价格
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
from typing import List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config as cfg
from state import append, read


def _num(v) -> float:
    """安全转 float,容忍 None/字符串/非法值。"""
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _cny(v) -> float:
    """兼容 finance 表里的 {cny: x} 与裸数字两种写法。"""
    return _num(v.get("cny", 0) if isinstance(v, dict) else v)


def _check_inputs_from_state() -> tuple[float, float, float, list[str]]:
    """从 finance / plantation_log 读取综合检查输入(无数据时返回 0/空)。"""
    cash = burn = revenue = 0.0
    fin = read("finance")
    if isinstance(fin, dict):
        cash = _cny(fin.get("cash_balance"))
        burn = _cny(fin.get("monthly_budget"))
        revenue = _cny((fin.get("income_summary") or {}).get("this_month_cny")
                       if isinstance(fin.get("income_summary"), dict) else 0)
    crops = []
    for row in read("plantation_log") or []:
        if isinstance(row, dict):
            crop = row.get("crop") or row.get("product") or row.get("name")
            if crop and crop not in crops:
                crops.append(crop)
    return cash, burn, revenue, crops


# ============================================================
# 风险等级
# ============================================================

RISK_LEVELS = ["info", "warning", "urgent"]


@dataclass
class RiskAlert:
    level: str              # info / warning / urgent
    category: str           # weather / pest / price / cashflow / quality / safety
    title: str
    description: str
    action: str
    created_at: str = ""


# ============================================================
# 病虫害高发期速查
# ============================================================

PEST_CALENDAR = {
    "水稻": {
        5: "稻飞虱高发,监测叶背虫量",
        7: "稻纵卷叶螟、二化螟高发,田水管理",
        8: "稻瘟病高发,抽穗期药剂防治",
    },
    "小麦": {
        4: "赤霉病高发,抽穗期药剂防治",
        5: "蚜虫、吸浆虫高发",
        10: "秋苗期锈病监测",
    },
    "番茄": {
        6: "晚疫病高发,阴雨天预防",
        7: "青枯病、根结线虫高发,轮作",
        8: "病毒病、白粉虱高发",
    },
    "白菜": {
        9: "菜青虫、蚜虫高发",
        10: "软腐病高发,排水降湿",
    },
    "苹果": {
        4: "花期冻害预警",
        6: "轮纹病、炭疽病高发",
        7: "桃小食心虫高发",
    },
}


# ============================================================
# 现金流断裂预警
# ============================================================

def check_cashflow_risk(current_cash: float, monthly_burn: float,
                         monthly_revenue: float) -> Optional[RiskAlert]:
    """检查现金流风险。"""
    if monthly_burn <= 0:
        return None
    months_runway = (current_cash + monthly_revenue * 3) / monthly_burn
    urgent = cfg.FARM_RISK_THRESHOLDS["cashflow_runway_urgent_months"]
    warning = cfg.FARM_RISK_THRESHOLDS["cashflow_runway_warning_months"]

    if months_runway < urgent:
        return RiskAlert(
            level="urgent",
            category="cashflow",
            title="现金流断裂预警",
            description=f"现金 {current_cash:,.0f} 元,月支出 {monthly_burn:,.0f} 元,月收入 {monthly_revenue:,.0f} 元,资金可维持 {months_runway:.1f} 个月",
            action="立即:1) 催收应收账款 2) 延期非紧急支出 3) 考虑小额贷款 4) 砍掉亏损项目",
        )
    if months_runway < warning:
        return RiskAlert(
            level="warning",
            category="cashflow",
            title="现金流紧张",
            description=f"资金可维持 {months_runway:.1f} 个月,需密切关注",
            action="建议:1) 加大销售回款 2) 评估延期支出 3) 准备备用资金",
        )
    return RiskAlert(
        level="info",
        category="cashflow",
        title="现金流正常",
        description=f"资金可维持 {months_runway:.1f} 个月",
        action="保持当前运营节奏,持续关注",
    )


# ============================================================
# 价格异常预警
# ============================================================

def check_price_anomaly(product: str, current_price: float,
                         normal_min: float, normal_max: float) -> Optional[RiskAlert]:
    """检查价格异常。

    未提供区间边界(<=0)时跳过对应方向检查,避免除零。
    """
    crash = cfg.FARM_RISK_THRESHOLDS["price_crash_factor"]
    spike = cfg.FARM_RISK_THRESHOLDS["price_spike_factor"]
    if normal_min > 0 and current_price < normal_min * crash:
        return RiskAlert(
            level="warning",
            category="price",
            title=f"{product} 价格异常下跌",
            description=f"当前 {current_price:.2f} 元/kg, 低于正常区间下限 {normal_min:.2f} (跌幅 {(normal_min-current_price)/normal_min*100:.1f}%)",
            action="1) 检查是否市场崩盘 2) 暂缓出货,等价格修复 3) 评估转加工/转饲料",
        )
    if normal_max > 0 and current_price > normal_max * spike:
        return RiskAlert(
            level="info",
            category="price",
            title=f"{product} 价格异常上涨",
            description=f"当前 {current_price:.2f} 元/kg, 高于正常区间上限 {normal_max:.2f} (涨幅 {(current_price-normal_max)/normal_max*100:.1f}%)",
            action="抓住高价窗口,加快出货 + 评估下季扩产",
        )
    return None


# ============================================================
# 病虫害高发期提醒
# ============================================================

def pest_alert(crop: str, current_month: int) -> Optional[RiskAlert]:
    """根据当前月份和作物,提示病虫害高发期。"""
    if crop not in PEST_CALENDAR:
        return None
    monthly = PEST_CALENDAR[crop]
    if current_month not in monthly:
        return None
    return RiskAlert(
        level="warning",
        category="pest",
        title=f"{crop} - {current_month} 月病虫害预警",
        description=monthly[current_month],
        action="1) 加强田间监测 2) 准备对口农药 3) 必要时咨询当地植保站",
    )


# ============================================================
# 食品安全检查
# ============================================================

def check_pesticide_safety(last_spray_date: str, pesticide_type: str,
                          harvest_date: str) -> dict:
    """检查农药安全间隔期是否满足。"""
    last = datetime.fromisoformat(last_spray_date)
    harvest = datetime.fromisoformat(harvest_date)
    elapsed = (harvest - last).days
    required = cfg.PESTICIDE_INTERVAL.get(pesticide_type, 14)

    return {
        "safe": elapsed >= required,
        "days_elapsed": elapsed,
        "required_days": required,
        "message": (f"已过 {elapsed} 天,需要 {required} 天 → "
                    f"{'✓ 安全可收获' if elapsed >= required else '✗ 未到期,不能收获!'}"),
    }


def check_veterinary_withdrawal(last_treat_date: str, drug_type: str,
                                sale_date: str) -> dict:
    """检查兽药休药期是否满足。"""
    last = datetime.fromisoformat(last_treat_date)
    sale = datetime.fromisoformat(sale_date)
    elapsed = (sale - last).days
    required = cfg.VETERINARY_WITHDRAWAL.get(drug_type, 7)

    return {
        "safe": elapsed >= required,
        "days_elapsed": elapsed,
        "required_days": required,
        "message": (f"已过 {elapsed} 天,需要 {required} 天 → "
                    f"{'✓ 安全可上市' if elapsed >= required else '✗ 未过休药期,严禁上市!'}"),
    }


# ============================================================
# 综合检查
# ============================================================

def check_all(current_cash: float = 0, monthly_burn: float = 0,
              monthly_revenue: float = 0, crops: Optional[list] = None,
              current_month: Optional[int] = None,
              price_checks: Optional[list] = None) -> List[RiskAlert]:
    """综合检查所有风险。"""
    alerts: List[RiskAlert] = []
    if monthly_burn > 0:
        cash_alert = check_cashflow_risk(current_cash, monthly_burn, monthly_revenue)
        if cash_alert:
            alerts.append(cash_alert)

    if crops and current_month:
        for crop in crops:
            pest = pest_alert(crop, current_month)
            if pest:
                alerts.append(pest)

    for pc in (price_checks or []):
        alert = check_price_anomaly(
            pc.get("product", ""),
            pc.get("current_price", 0),
            pc.get("normal_min", 0),
            pc.get("normal_max", 0),
        )
        if alert:
            alerts.append(alert)

    return alerts


# ============================================================
# 接入农业告警/风险管线
# ============================================================

def _to_alert(a: RiskAlert) -> dict:
    """RiskAlert → alerts 表记录（level 仅 urgent|info）。"""
    return {
        "level": "urgent" if a.level == "urgent" else "info",
        "source": "农业风险",
        "title": a.title,
        "detail": a.description,
        "action": a.action,
        "due": "",
        "resolved": False,
    }


def _log_risk(a: RiskAlert) -> None:
    """RiskAlert → risk_log 审计记录。"""
    append("risk_log", {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "category": a.category,
        "level": a.level,
        "title": a.title,
        "description": a.description,
        "action": a.action,
        "status": "open",
    })


def log_alerts(alerts: List[RiskAlert]) -> int:
    """把一批 RiskAlert 写入 alerts + risk_log。返回写入条数。"""
    for a in alerts:
        append("alerts", _to_alert(a))
        _log_risk(a)
    return len(alerts)


# ============================================================
# CLI
# ============================================================

def main():
    parser = argparse.ArgumentParser(description="农业风险预警工具")
    sub = parser.add_subparsers(dest="cmd")

    p_cash = sub.add_parser("cashflow", help="现金流断裂预警")
    p_cash.add_argument("current_cash", type=float)
    p_cash.add_argument("monthly_burn", type=float)
    p_cash.add_argument("--monthly-revenue", type=float, default=0)

    p_pest = sub.add_parser("pest", help="病虫害高发期提醒")
    p_pest.add_argument("crop")
    p_pest.add_argument("--month", type=int, default=datetime.now().month)

    p_price = sub.add_parser("price", help="价格异常检查")
    p_price.add_argument("product")
    p_price.add_argument("current_price", type=float)
    p_price.add_argument("--min", dest="normal_min", type=float, default=0)
    p_price.add_argument("--max", dest="normal_max", type=float, default=0)

    p_pest_safe = sub.add_parser("pesticide", help="农药安全间隔期检查")
    p_pest_safe.add_argument("pesticide_type")
    p_pest_safe.add_argument("last_spray_date")
    p_pest_safe.add_argument("harvest_date")

    p_vet = sub.add_parser("veterinary", help="兽药休药期检查")
    p_vet.add_argument("drug_type")
    p_vet.add_argument("last_treat_date")
    p_vet.add_argument("sale_date")

    p_check = sub.add_parser("check", help="综合检查(未传参时自动读 finance/plantation_log,写入 alerts/risk_log)")
    p_check.add_argument("--current-cash", type=float, default=None)
    p_check.add_argument("--monthly-burn", type=float, default=None)
    p_check.add_argument("--monthly-revenue", type=float, default=None)
    p_check.add_argument("--crops", nargs="*", default=None)
    p_check.add_argument("--month", type=int, default=datetime.now().month)
    p_check.add_argument("--price-checks", default="[]",
                         help='价格检查 JSON 数组,如 \'[{"product":"番茄","current_price":2,"normal_min":4,"normal_max":6}]\'')

    args = parser.parse_args()

    if args.cmd == "cashflow":
        alert = check_cashflow_risk(args.current_cash, args.monthly_burn, args.monthly_revenue)
        if alert:
            print(f"[{alert.level.upper()}] {alert.title}")
            print(f"  {alert.description}")
            print(f"  行动: {alert.action}")
        else:
            print("现金流健康")

    elif args.cmd == "pest":
        alert = pest_alert(args.crop, args.month)
        if alert:
            print(f"[{alert.level.upper()}] {alert.title}")
            print(f"  {alert.description}")
            print(f"  行动: {alert.action}")
        else:
            print(f"{args.crop} 在 {args.month} 月暂无重大病虫害预警")

    elif args.cmd == "price":
        alert = check_price_anomaly(args.product, args.current_price,
                                    args.normal_min, args.normal_max)
        if alert:
            print(f"[{alert.level.upper()}] {alert.title}")
            print(f"  {alert.description}")
            print(f"  行动: {alert.action}")
        else:
            print(f"{args.product} 当前 {args.current_price:.2f} 元/kg 处于正常区间")

    elif args.cmd == "pesticide":
        try:
            result = check_pesticide_safety(args.last_spray_date, args.pesticide_type, args.harvest_date)
        except ValueError as exc:
            print(f"错误:日期格式应为 YYYY-MM-DD ({exc})", file=sys.stderr)
            return 2
        print(f"农药 {args.pesticide_type}: {result['message']}")

    elif args.cmd == "veterinary":
        try:
            result = check_veterinary_withdrawal(args.last_treat_date, args.drug_type, args.sale_date)
        except ValueError as exc:
            print(f"错误:日期格式应为 YYYY-MM-DD ({exc})", file=sys.stderr)
            return 2
        print(f"兽药 {args.drug_type}: {result['message']}")

    elif args.cmd == "check":
        cash, burn, revenue, crops = _check_inputs_from_state()
        if args.current_cash is not None:
            cash = args.current_cash
        if args.monthly_burn is not None:
            burn = args.monthly_burn
        if args.monthly_revenue is not None:
            revenue = args.monthly_revenue
        if args.crops is not None:
            crops = args.crops
        try:
            price_checks = json.loads(args.price_checks or "[]")
        except ValueError as exc:
            print(f"错误:--price-checks 不是合法 JSON: {exc}", file=sys.stderr)
            return 2
        if not isinstance(price_checks, list):
            print("错误:--price-checks 必须是 JSON 数组", file=sys.stderr)
            return 2
        alerts = check_all(
            current_cash=cash, monthly_burn=burn,
            monthly_revenue=revenue, crops=crops,
            current_month=args.month, price_checks=price_checks,
        )
        if not alerts:
            print("✓ 当前无重大风险预警")
            return 0
        n = log_alerts(alerts)
        print(f"## 风险检查 ({len(alerts)} 项,已写入 alerts + risk_log)")
        for a in alerts:
            print(f"### [{a.level.upper()}] {a.title}")
            print(f"{a.description}")
            print(f"**行动**: {a.action}\n")
        print(f"📝 已写入 {n} 条到 alerts.json / risk_log.json")

    else:
        parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
