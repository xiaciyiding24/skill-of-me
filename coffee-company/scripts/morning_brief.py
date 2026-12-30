#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日晨报(morning_brief.py)· 一人农业公司经营闭环入口

把分散在各表/各 Agent 的信息聚合成老板早上 5 分钟能读完的一页:
天气与灾害预警、逾期/今日待办、今日会议、农事节点(采收/出栏)、
保险待办、行情异动、现金流与应收。

Usage:
  python morning_brief.py                      # 今日晨报(天气走 mock/和风)
  python morning_brief.py --mock               # 强制模拟天气(离线)
  python morning_brief.py --no-weather         # 完全跳过天气
  python morning_brief.py --json               # 机器可读
  python morning_brief.py --export-md          # 落盘 reports/brief_YYYY-MM-DD.md
  python morning_brief.py --date 2026-10-21 --lookahead 14
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
_ROOT_DIR = _THIS_DIR.parent
for _p in (str(_THIS_DIR), str(_ROOT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
sys.dont_write_bytecode = True

import config
import state
import market_analysis
import weather
from meeting import calendar as meeting_calendar

WEEKDAYS_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------

def _num(v, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _parse_date(s: str | None) -> date:
    if not s:
        return date.today()
    return date.fromisoformat(s)


def _date_of(rec: dict) -> str:
    """记录日期:优先 date,其次 start_time/entry_date。"""
    for key in ("date", "start_time", "entry_date", "created_at"):
        v = rec.get(key)
        if v:
            return str(v)[:10]
    return ""


def _days_until(target: str, as_of: date) -> int | None:
    if not target:
        return None
    try:
        return (date.fromisoformat(str(target)[:10]) - as_of).days
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# 各信息源采集
# ---------------------------------------------------------------------------

def collect_weather(force_mock: bool = False, days: int = 2) -> dict:
    try:
        data = weather.load_forecast(days=days, force_mock=force_mock)
    except Exception as exc:
        return {"ok": False, "error": str(exc), "daily": [], "alerts": [], "advice": []}
    return {"ok": True, **data}


def collect_todos(as_of: date, lookahead_days: int = 3) -> dict:
    return meeting_calendar.check_pending_todos(lookahead_days=lookahead_days, as_of=as_of)


def collect_meetings(as_of: date) -> list[dict]:
    out = []
    for m in state.read("meetings"):
        if not isinstance(m, dict):
            continue
        if _date_of(m) != as_of.isoformat():
            continue
        out.append({
            "meeting_id": m.get("meeting_id", ""),
            "type": m.get("type", ""),
            "title": m.get("title", m.get("type", "会议")),
            "start_time": m.get("start_time", ""),
            "status": m.get("status", ""),
        })
    out.sort(key=lambda x: x.get("start_time", ""))
    return out


def collect_farm_tasks(as_of: date, lookahead_days: int = 7) -> dict:
    harvest, slaughter = [], []
    for p in state.read("plantation_log"):
        if not isinstance(p, dict) or p.get("type") != "crop":
            continue
        if p.get("status") in ("harvested", "done", "closed"):
            continue
        due = p.get("expected_harvest_date") or p.get("harvest_date") or ""
        delta = _days_until(due, as_of)
        if delta is None or not (0 <= delta <= lookahead_days):
            continue
        harvest.append({
            "plot_id": p.get("plot_id", ""),
            "crop": p.get("crop", ""),
            "area_mu": _num(p.get("area_mu")),
            "expected_harvest_date": str(due)[:10],
            "days_until": delta,
        })
    for b in state.read("livestock_log"):
        if not isinstance(b, dict) or b.get("type") != "livestock":
            continue
        if b.get("status") in ("sold", "closed", "done"):
            continue
        due = b.get("expected_slaughter_date", "")
        delta = _days_until(due, as_of)
        if delta is None or not (0 <= delta <= lookahead_days):
            continue
        slaughter.append({
            "batch_id": b.get("batch_id", ""),
            "species": b.get("species", ""),
            "survive_head": b.get("survive_head", b.get("count_head", 0)),
            "expected_slaughter_date": str(due)[:10],
            "days_until": delta,
        })
    harvest.sort(key=lambda x: x["expected_harvest_date"])
    slaughter.sort(key=lambda x: x["expected_slaughter_date"])
    return {"harvest": harvest, "slaughter": slaughter}


def collect_insurance() -> list[dict]:
    rows = []
    for r in state.read("subsidy_log"):
        if not isinstance(r, dict) or r.get("category") != "保险":
            continue
        if r.get("status") in ("已投保", "已理赔", "closed"):
            continue
        rows.append({
            "plan": r.get("plan") or r.get("subsidy") or r.get("item", ""),
            "quantity": r.get("quantity", 0),
            "premium_self_cny": _num(r.get("premium_self_cny")),
            "status": r.get("status", ""),
            "date": r.get("date", ""),
        })
    return rows[-5:]


def collect_market(as_of: date, lookback_days: int = 7) -> dict:
    prices = market_analysis._load_prices()
    latest: dict[str, dict] = {}
    for p in prices:
        if p.date and p.date > as_of.isoformat():
            continue
        if p.product not in latest or p.date > latest[p.product]["date"]:
            latest[p.product] = {
                "product": p.product,
                "date": p.date,
                "wholesale_cny": p.wholesale_cny,
                "retail_cny": p.retail_cny,
                "origin": p.origin,
            }
    since = (as_of - timedelta(days=lookback_days)).isoformat()
    anomalies = [a for a in market_analysis.detect_anomalies(prices)
                 if a.get("date", "") >= since]
    return {
        "latest": sorted(latest.values(), key=lambda x: x["product"]),
        "anomalies": anomalies[:5],
    }


def collect_finance(as_of: date) -> dict:
    finance = state.read("finance")
    if not isinstance(finance, dict):
        finance = {}
    transactions = finance.get("transactions", [])
    month_start = as_of.replace(day=1).isoformat()
    yesterday = (as_of - timedelta(days=1)).isoformat()

    def total(kind: str, start: str, end: str) -> float:
        return round(sum(_num(t.get("amount_cny")) for t in transactions
                         if isinstance(t, dict) and t.get("type") == kind
                         and start <= _date_of(t) <= end), 2)

    cash = finance.get("cash_balance", {}) if isinstance(finance.get("cash_balance"), dict) else {}
    overdue = [r for r in finance.get("receivables", [])
               if isinstance(r, dict) and r.get("status") == "逾期"]
    return {
        "cash_cny": _num(cash.get("cny")),
        "yesterday_income_cny": total("收入", yesterday, yesterday),
        "yesterday_expense_cny": total("支出", yesterday, yesterday),
        "month_income_cny": total("收入", month_start, as_of.isoformat()),
        "month_expense_cny": total("支出", month_start, as_of.isoformat()),
        "overdue": [{
            "buyer": r.get("buyer", "?"),
            "amount_cny": _num(r.get("amount_cny")),
            "overdue_days": int(_num(r.get("overdue_days"))),
        } for r in overdue],
    }


def collect_alerts(as_of: date) -> list[dict]:
    out = []
    for a in state.read("alerts"):
        if not isinstance(a, dict) or a.get("resolved"):
            continue
        out.append({
            "level": a.get("level", "info"),
            "source": a.get("source", ""),
            "title": a.get("title", ""),
            "detail": a.get("detail", ""),
            "due": a.get("due", ""),
        })
    out.sort(key=lambda x: (x["level"] != "urgent", x["title"]))
    return out


# ---------------------------------------------------------------------------
# 聚合 & 渲染
# ---------------------------------------------------------------------------

def collect(report_date: date | None = None, include_weather: bool = True,
            force_mock: bool = False, lookahead_days: int = 7) -> dict:
    as_of = report_date or date.today()
    company = state.read("company_state")
    info = company.get("company", {}) if isinstance(company, dict) else {}

    weather_data = collect_weather(force_mock=force_mock) if include_weather else None
    todos = collect_todos(as_of)
    meetings = collect_meetings(as_of)
    farm = collect_farm_tasks(as_of, lookahead_days)
    finance = collect_finance(as_of)
    market = collect_market(as_of)
    alerts = collect_alerts(as_of)
    insurance = collect_insurance()

    urgent_weather = [a for a in (weather_data or {}).get("alerts", [])
                      if a.get("level") == "urgent"]
    urgent_alerts = [a for a in alerts if a.get("level") == "urgent"]
    priorities = []

    def _add(kind: str, title: str, action: str) -> None:
        if title and not any(title in p["title"] or p["title"] in title for p in priorities):
            priorities.append({"kind": kind, "title": title, "action": action})

    for a in urgent_weather:
        _add("weather", a["title"], a.get("action", ""))
    for a in urgent_alerts:
        _add("alert", a["title"], a.get("detail", ""))
    for t in todos.get("overdue", []):
        _add("todo", f"逾期:{t['title']}",
             f"逾期 {t['days_overdue']} 天,due {t['due']}")
    for t in todos.get("due_today", []):
        _add("todo", f"今日到期:{t['title']}", f"due {t['due']}")
    priorities = priorities[:6]

    return {
        "date": as_of.isoformat(),
        "weekday": WEEKDAYS_CN[as_of.weekday()],
        "company": info.get("name", "一人农业公司"),
        "region": info.get("region", ""),
        "weather": weather_data,
        "todos": todos,
        "meetings": meetings,
        "farm": farm,
        "insurance": insurance,
        "market": market,
        "finance": finance,
        "alerts": alerts,
        "priorities": priorities,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }


def _fmt_weather(brief: dict, lines: list[str]) -> None:
    w = brief.get("weather")
    if not w:
        return
    lines.append("## 🌦️ 天气")
    if not w.get("ok"):
        lines.append(f"- ⚠️ 天气获取失败:{w.get('error', '未知错误')}")
        lines.append("")
        return
    src = "和风" if w.get("source") == "qweather" else "模拟数据"
    lines.append(f"*{w.get('region', brief.get('region', '本地'))} · 数据源:{src}*")
    lines.append("")
    for d in w.get("daily", [])[:2]:
        lines.append(
            f"- **{d.get('date', '')}** {d.get('text', '')} "
            f"{_num(d.get('t_min')):.0f}~{_num(d.get('t_max')):.0f}°C,"
            f"降雨 {_num(d.get('rainfall_mm')):.0f}mm,风力 {int(_num(d.get('wind_level')))} 级"
        )
    for a in w.get("alerts", [])[:4]:
        icon = "🚨" if a.get("level") == "urgent" else "⚠️"
        lines.append(f"- {icon} **{a.get('title', '')}** → {a.get('action', '')}")
    if not w.get("alerts"):
        lines.append("- ✅ 未来 48 小时无灾害性天气预警")
    lines.append("")


def _fmt_priorities(brief: dict, lines: list[str]) -> None:
    items = brief.get("priorities", [])
    lines.append("## 🚨 今日优先")
    if not items:
        lines.append("- 无紧急事项,按计划推进。")
    for it in items:
        lines.append(f"- **{it['title']}** → {it.get('action', '')}")
    lines.append("")


def _fmt_todos(brief: dict, lines: list[str]) -> None:
    todos = brief.get("todos", {})
    lines.append("## 📋 待办推进")
    lines.append(f"**{todos.get('summary', '')}**")
    lines.append("")
    for section, key in (("已逾期", "overdue"), ("今日到期", "due_today"), ("即将到期", "upcoming")):
        rows = todos.get(key, [])
        if not rows:
            continue
        lines.append(f"### {section}")
        for t in rows:
            extra = (f"逾期 {t['days_overdue']} 天" if key == "overdue"
                     else (f"{t['days_until_due']} 天后" if key == "upcoming" else ""))
            suffix = f"({extra},due {t['due']})" if extra else f"(due {t['due']})"
            lines.append(f"- [{t.get('source', '')}] {t.get('title', '')} {suffix}")
        lines.append("")
    if not any(todos.get(k) for k in ("overdue", "due_today", "upcoming")):
        lines.append("- 无到期/逾期待办。")
        lines.append("")


def _fmt_meetings(brief: dict, lines: list[str]) -> None:
    lines.append("## 📅 今日会议")
    meetings = brief.get("meetings", [])
    if not meetings:
        lines.append("- 今日无会议。")
        lines.append("")
        return
    for m in meetings:
        start = str(m.get("start_time", ""))[11:16] or "待定"
        lines.append(f"- **{start}** [{m.get('type', '')}] {m.get('title', '')} ({m.get('status', '')})")
    lines.append("")


def _fmt_farm(brief: dict, lines: list[str]) -> None:
    farm = brief.get("farm", {})
    lines.append("## 🌱 农事节点")
    harvest = farm.get("harvest", [])
    slaughter = farm.get("slaughter", [])
    if not harvest and not slaughter:
        lines.append("- 未来 7 天无采收/出栏节点。")
    for h in harvest:
        lines.append(f"- 采收:{h['crop']} · {h['plot_id']} · {h['area_mu']:.1f} 亩,"
                     f"{h['expected_harvest_date']}(还有 {h['days_until']} 天)")
    for s in slaughter:
        unit = "只" if s["species"] in ("肉鸡", "蛋鸡") else ("尾" if s["species"] == "草鱼" else "头")
        lines.append(f"- 出栏:{s['species']} · {s['batch_id']} · {s['survive_head']} {unit},"
                     f"{s['expected_slaughter_date']}(还有 {s['days_until']} 天)")
    insurance = brief.get("insurance", [])
    if insurance:
        lines.append("")
        lines.append("### 保险待办")
        for p in insurance:
            lines.append(f"- {p['plan']} × {p['quantity']}({p.get('status', '')}),"
                         f"自缴 ¥{p['premium_self_cny']:,.0f}")
    lines.append("")


def _fmt_market(brief: dict, lines: list[str]) -> None:
    market = brief.get("market", {})
    lines.append("## 💹 行情")
    latest = market.get("latest", [])
    if not latest:
        lines.append("- 暂无行情数据(用 `market_analysis.py input` 录入)。")
    else:
        for p in latest[:6]:
            lines.append(f"- {p['product']}:批发 ¥{p['wholesale_cny']:.2f}/kg"
                         f" · 零售 ¥{p['retail_cny']:.2f}/kg({p['date']})")
    for a in market.get("anomalies", []):
        sign = "↑" if a["change_pct"] > 0 else "↓"
        lines.append(f"- ⚠️ {a['product']} {sign} {a['change_pct']:+.1f}%"
                     f"({a['prev_cny']} → {a['curr_cny']} 元/kg,{a['date']})")
    lines.append("")


def _fmt_finance(brief: dict, lines: list[str]) -> None:
    f = brief.get("finance", {})
    lines.append("## 💰 现金流")
    lines.append(f"- 现金余额:¥{f.get('cash_cny', 0):,.0f}")
    lines.append(f"- 昨日:收入 ¥{f.get('yesterday_income_cny', 0):,.0f} / "
                 f"支出 ¥{f.get('yesterday_expense_cny', 0):,.0f}")
    lines.append(f"- 本月:收入 ¥{f.get('month_income_cny', 0):,.0f} / "
                 f"支出 ¥{f.get('month_expense_cny', 0):,.0f}")
    for r in f.get("overdue", []):
        lines.append(f"- 🚨 逾期应收:{r['buyer']} ¥{r['amount_cny']:,.0f}"
                     f"(逾期 {r['overdue_days']} 天)")
    lines.append("")


def _fmt_alerts(brief: dict, lines: list[str]) -> None:
    alerts = brief.get("alerts", [])
    if not alerts:
        return
    lines.append("## ⚠️ 活动中告警")
    for a in alerts[:8]:
        icon = "🚨" if a.get("level") == "urgent" else "⚠️"
        lines.append(f"- {icon} [{a.get('source', '')}] {a.get('title', '')}:{a.get('detail', '')}")
    lines.append("")


def render_markdown(brief: dict) -> str:
    lines = [
        f"# 🌅 晨报 · {brief['date']} {brief['weekday']}",
        f"*{brief.get('company', '')}"
        + (f" · {brief['region']}" if brief.get("region") else "")
        + f" · 生成于 {brief.get('generated_at', '')[:16].replace('T', ' ')}*",
        "",
        "> **今日速览**:"
        f"{len(brief.get('priorities', []))} 项优先事项 / "
        f"{len(brief.get('meetings', []))} 场会议 / "
        f"{len(brief.get('farm', {}).get('harvest', [])) + len(brief.get('farm', {}).get('slaughter', []))} 个农事节点",
        "",
    ]
    _fmt_priorities(brief, lines)
    _fmt_weather(brief, lines)
    _fmt_todos(brief, lines)
    _fmt_meetings(brief, lines)
    _fmt_farm(brief, lines)
    _fmt_market(brief, lines)
    _fmt_finance(brief, lines)
    _fmt_alerts(brief, lines)
    lines += ["---", "*Generated by 综合分析 Agent · morning_brief.py*"]
    return "\n".join(lines)


def export_markdown(brief: dict, out_path: Path | None = None) -> Path:
    path = out_path or (config.REPORTS_DIR / f"brief_{brief['date']}.md")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_markdown(brief), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="每日晨报(聚合天气/待办/会议/农事/行情/现金流)")
    parser.add_argument("--date", help="报告日期 YYYY-MM-DD,默认今天")
    parser.add_argument("--no-weather", action="store_true", help="跳过天气(离线/无网络)")
    parser.add_argument("--mock", action="store_true", help="强制使用模拟天气")
    parser.add_argument("--lookahead", type=int, default=7, help="农事节点前瞻天数")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--export-md", action="store_true", help="导出到 reports/")
    parser.add_argument("--out", help="自定义导出路径(.md)")
    args = parser.parse_args()

    try:
        report_date = _parse_date(args.date)
    except ValueError:
        parser.error(f"非法日期:{args.date},应为 YYYY-MM-DD")

    brief = collect(
        report_date=report_date,
        include_weather=not args.no_weather,
        force_mock=args.mock,
        lookahead_days=args.lookahead,
    )

    if args.json:
        print(json.dumps(brief, ensure_ascii=False, indent=2))
    else:
        print(render_markdown(brief))

    if args.export_md or args.out:
        out = export_markdown(brief, Path(args.out) if args.out else None)
        if not args.json:
            print(f"\n📝 已导出:{out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
