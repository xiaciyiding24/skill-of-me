#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""农业天气服务(weather.py)· 和风天气 API + 本地 mock 降级

能力:
- 未来 N 天预报(默认 3 天),含温度/降雨/风力/湿度
- 按 config.WEATHER_THRESHOLDS 生成暴雨/霜冻/高温/大风/高湿预警
- 写入 weather_log(按 date+region 去重更新)
- 无 QWEATHER_API_KEY 时自动使用 assets/mock_weather.json,并在输出中标注

Usage:
  python weather.py                      # 3 日预报(有 key 走和风,无 key 用模拟)
  python weather.py --days 7 --json
  python weather.py alert                # 只看预警
  python weather.py log                  # 预报并写入 weather_log
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

import config
import state


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------

def _num(v, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _wind_level(v) -> int:
    """把 '3级' / '3-4' / 3 统一成最大风力等级。"""
    if isinstance(v, (int, float)):
        return int(v)
    s = str(v or "")
    nums = []
    cur = ""
    for ch in s:
        if ch.isdigit():
            cur += ch
        elif cur:
            nums.append(int(cur))
            cur = ""
    if cur:
        nums.append(int(cur))
    return max(nums) if nums else 0


def _company_location() -> dict:
    company = state.read("company_state")
    info = company.get("company", {}) if isinstance(company, dict) else {}
    return {
        "region": info.get("region", "本地"),
        "lat": _num(info.get("lat"), 0.0),
        "lon": _num(info.get("lon"), 0.0),
    }


# ---------------------------------------------------------------------------
# 数据源
# ---------------------------------------------------------------------------

def _http_json(path: str, params: dict) -> dict:
    query = urllib.parse.urlencode(params)
    url = f"{config.WEATHER_API_HOST.rstrip('/')}{path}?{query}"
    req = urllib.request.Request(url, headers={"User-Agent": "agriculture-company-weather/4.0"})
    with urllib.request.urlopen(req, timeout=config.WEATHER_TIMEOUT_S) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_qweather(lat: float, lon: float, days: int = 3) -> dict:
    """调用和风天气 3d/7d 预报 + 实时预警。失败抛异常由上层降级。"""
    if not config.WEATHER_API_KEY:
        raise RuntimeError("QWEATHER_API_KEY 未配置")
    if lat is None or lon is None:
        raise RuntimeError("company_state 缺少经纬度")

    days = max(1, min(int(days), 7))
    path = "/v7/weather/3d" if days <= 3 else "/v7/weather/7d"
    location = f"{lon:.4f},{lat:.4f}"
    data = _http_json(path, {"location": location, "key": config.WEATHER_API_KEY})
    if data.get("code") != "200":
        raise RuntimeError(f"和风天气返回 code={data.get('code')}")

    daily = []
    for d in data.get("daily", [])[:days]:
        daily.append({
            "date": d.get("fxDate", ""),
            "text": d.get("textDay", ""),
            "t_min": _num(d.get("tempMin")),
            "t_max": _num(d.get("tempMax")),
            "rainfall_mm": _num(d.get("precip")),
            "wind_level": _wind_level(d.get("windScaleDay")),
            "wind_desc": d.get("windDirDay", ""),
            "humidity": _num(d.get("humidity")),
        })

    warnings = []
    warning_error = ""
    try:
        wdata = _http_json("/v7/warning/now", {"location": location, "key": config.WEATHER_API_KEY})
        for w in wdata.get("warning", []):
            warnings.append({
                "title": w.get("title", "气象预警"),
                "type": w.get("typeName", ""),
                "severity": w.get("severity", w.get("severityColor", "")),
                "text": w.get("text", ""),
                "start": w.get("startTime", ""),
                "end": w.get("endTime", ""),
            })
    except Exception as exc:
        warning_error = str(exc)

    return {"source": "qweather", "daily": daily, "warnings": warnings,
            "warning_error": warning_error}


def load_mock(days: int = 3) -> dict:
    path = config.ASSETS_DIR / "mock_weather.json"
    raw = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    items = raw.get("forecast_3day", [])
    today = date.today()
    daily = []
    for i, item in enumerate(items[:max(1, days)]):
        daily.append({
            "date": (today + timedelta(days=i)).isoformat(),
            "text": item.get("text", "模拟天气"),
            "t_min": _num(item.get("t_min")),
            "t_max": _num(item.get("t_max")),
            "rainfall_mm": _num(item.get("rainfall_mm")),
            "wind_level": _wind_level(item.get("wind")),
            "wind_desc": item.get("wind", ""),
            "humidity": _num(item.get("humidity"), 65),
            "mock_alert": item.get("alert"),
        })
    return {
        "source": "mock",
        "daily": daily,
        "warnings": [],
        "mock_region": raw.get("region", ""),
        "mock_advice": raw.get("advice", ""),
    }


def load_forecast(region: str | None = None, lat: float | None = None,
                  lon: float | None = None, days: int = 3,
                  force_mock: bool = False) -> dict:
    """统一预报入口:优先真实 API,失败/无 key 自动 mock。"""
    loc = _company_location()
    region = region or loc["region"]
    lat = lat if lat is not None else loc["lat"]
    lon = lon if lon is not None else loc["lon"]

    error = ""
    if not force_mock:
        try:
            data = fetch_qweather(lat, lon, days)
        except Exception as exc:
            error = str(exc)
            data = load_mock(days)
    else:
        data = load_mock(days)

    data.update({"region": region, "lat": lat, "lon": lon, "days": len(data["daily"])})
    data["alerts"] = assess_forecast(data["daily"], data.get("warnings", []))
    data["advice"] = _advice(data["alerts"], data.get("mock_advice", ""))
    if error:
        data["fallback_reason"] = error
    if data.get("warning_error"):
        data["fallback_reason"] = (data.get("fallback_reason", "") + "; "
                                   if data.get("fallback_reason") else "") + \
            f"预警接口失败:{data['warning_error']}"
    return data


# ---------------------------------------------------------------------------
# 预警判定
# ---------------------------------------------------------------------------

def assess_forecast(daily: list[dict], warnings: list[dict] | None = None) -> list[dict]:
    """根据阈值生成天气预警(纯函数,便于测试)。"""
    th = config.WEATHER_THRESHOLDS
    alerts: list[dict] = []

    for d in daily:
        day = d.get("date", "")
        rain = _num(d.get("rainfall_mm"))
        if rain >= th["rainfall_24h_mm_warning"]:
            alerts.append({
                "level": "urgent", "category": "weather", "date": day,
                "title": f"{day} 暴雨预警({rain:.0f}mm)",
                "action": "检查排水沟,抢收成熟作物,加固大棚/畜禽棚舍",
            })
        t_min = _num(d.get("t_min"))
        if t_min <= th["temp_min_frost_c"]:
            alerts.append({
                "level": "urgent" if t_min <= 0 else "warning",
                "category": "weather", "date": day,
                "title": f"{day} 低温霜冻({t_min:.0f}°C)",
                "action": "幼苗覆盖防霜布,畜禽舍保温,暂停早晚灌溉",
            })
        t_max = _num(d.get("t_max"))
        if t_max >= th["temp_max_heat_c"]:
            alerts.append({
                "level": "urgent" if t_max >= th["temp_max_heat_c"] + 3 else "warning",
                "category": "weather", "date": day,
                "title": f"{day} 高温热害({t_max:.0f}°C)",
                "action": "遮阳网,增加滴灌,畜禽舍通风降温,避开中午作业",
            })
        wind = int(_num(d.get("wind_level")))
        if wind >= th["wind_level_warning"]:
            alerts.append({
                "level": "urgent", "category": "weather", "date": day,
                "title": f"{day} 大风预警({wind}级)",
                "action": "加固支架与棚膜,停止登高作业,畜禽归栏",
            })
        humidity = _num(d.get("humidity"))
        if humidity >= th["humidity_high_pct"]:
            alerts.append({
                "level": "warning", "category": "weather", "date": day,
                "title": f"{day} 高湿病害风险({humidity:.0f}%)",
                "action": "加强通风,巡查真菌性病害,必要时预防性用药",
            })
        if d.get("mock_alert"):
            alerts.append({
                "level": "warning", "category": "weather", "date": day,
                "title": f"{day} {d['mock_alert']}",
                "action": "按当地气象部门预警执行防范措施",
            })

    severity_map = {"红色": "urgent", "橙色": "urgent", "黄色": "warning", "蓝色": "info"}
    for w in warnings or []:
        sev = str(w.get("severity", ""))
        alerts.append({
            "level": severity_map.get(sev, "warning"),
            "category": "weather", "date": str(w.get("start", ""))[:10],
            "title": w.get("title", "气象预警"),
            "action": w.get("text", "")[:120] or "关注当地气象部门通知",
        })
    return alerts


def _advice(alerts: list[dict], mock_advice: str = "") -> list[str]:
    if alerts:
        seen, out = set(), []
        for a in alerts:
            if a["action"] not in seen:
                seen.add(a["action"])
                out.append(a["action"])
        return out[:5]
    if mock_advice:
        return [mock_advice]
    return ["天气平稳,按计划安排农事;早晚巡田一次。"]


# ---------------------------------------------------------------------------
# 输出 & 落库
# ---------------------------------------------------------------------------

def format_report(data: dict) -> str:
    src = "和风天气" if data.get("source") == "qweather" else "⚠️ 模拟数据(未配置 QWEATHER_API_KEY)"
    lines = [
        f"# 🌦️ 天气 · {data.get('days', len(data.get('daily', [])))} 日预报({data.get('region', '本地')})",
        f"*数据源: {src} · 生成时间: {datetime.now():%Y-%m-%d %H:%M}*",
        "",
        "| 日期 | 天气 | 温度 | 降雨 | 风力 | 湿度 |",
        "|------|------|------|------|------|------|",
    ]
    for d in data.get("daily", []):
        lines.append(
            f"| {d.get('date','')} | {d.get('text','')} | {d.get('t_min',0):.0f}~{d.get('t_max',0):.0f}°C | "
            f"{d.get('rainfall_mm',0):.0f}mm | {d.get('wind_level',0)}级 | {d.get('humidity',0):.0f}% |"
        )
    alerts = data.get("alerts", [])
    if alerts:
        lines += ["", "## ⚠️ 预警", ""]
        for a in alerts:
            icon = "🚨" if a.get("level") == "urgent" else ("⚠️" if a.get("level") == "warning" else "ℹ️")
            lines.append(f"- {icon} **{a.get('title','')}** → {a.get('action','')}")
    else:
        lines += ["", "## ✅ 无灾害性天气预警", ""]
    lines += ["", "## 🌱 农事建议", ""]
    for a in data.get("advice", []):
        lines.append(f"- {a}")
    return "\n".join(lines)


def write_weather_log(data: dict) -> int:
    """按 date+region 幂等写入 weather_log,返回写入天数。"""
    rows = state.read("weather_log")
    if not isinstance(rows, list):
        rows = []
    ts = datetime.now().isoformat(timespec="seconds")
    by_key = {(r.get("date"), r.get("region")): r for r in rows if isinstance(r, dict)}
    n = 0
    for d in data.get("daily", []):
        rec = {
            "date": d.get("date", ""),
            "region": data.get("region", "本地"),
            "t_min": d.get("t_min", 0),
            "t_max": d.get("t_max", 0),
            "rainfall_mm": d.get("rainfall_mm", 0),
            "wind_level": d.get("wind_level", 0),
            "wind_desc": d.get("wind_desc", ""),
            "humidity": d.get("humidity", 0),
            "alerts": [a["title"] for a in data.get("alerts", [])
                       if a.get("date") == d.get("date")],
            "source": data.get("source", ""),
            "ts": ts,
        }
        key = (rec["date"], rec["region"])
        if key in by_key:
            by_key[key].update(rec)
        else:
            rows.append(rec)
            by_key[key] = rec
        n += 1
    state.write("weather_log", rows)
    return n


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="农业天气服务(和风 API + mock 降级)")
    sub = parser.add_subparsers(dest="cmd")

    p_fc = sub.add_parser("forecast", help="天气预报(默认)")
    p_alert = sub.add_parser("alert", help="只看预警")
    p_log = sub.add_parser("log", help="预报并写入 weather_log")

    for p in (parser, p_fc, p_alert, p_log):
        p.add_argument("--days", type=int, default=None)
        p.add_argument("--region", default=None)
        p.add_argument("--lat", type=float, default=None)
        p.add_argument("--lon", type=float, default=None)
        p.add_argument("--json", action="store_true")
        p.add_argument("--mock", action="store_true", help="强制使用模拟数据")

    args = parser.parse_args()
    cmd = args.cmd or "forecast"
    days = args.days or config.WEATHER_DEFAULT_DAYS

    data = load_forecast(region=args.region, lat=args.lat, lon=args.lon,
                         days=days, force_mock=args.mock)

    if cmd == "log":
        n = write_weather_log(data)
        data["logged_days"] = n

    if getattr(args, "json", False):
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0

    if cmd == "alert":
        alerts = data.get("alerts", [])
        if not alerts:
            print("✅ 未来天气无灾害性预警")
        else:
            for a in alerts:
                icon = "🚨" if a["level"] == "urgent" else "⚠️"
                print(f"{icon} [{a['level']}] {a['title']} → {a['action']}")
        print(f"\n📝 数据源: {data.get('source')} | 区域: {data.get('region')}")
        return 0

    print(format_report(data))
    if cmd == "log":
        print(f"\n📝 已写入 {data.get('logged_days', 0)} 天到 weather_log.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
