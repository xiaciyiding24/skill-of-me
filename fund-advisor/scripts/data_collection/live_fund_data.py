# -*- coding: utf-8 -*-
"""基金实时估值 / 官方净值客户端 (v12.1, 零依赖)。

数据源：天天基金（东方财富）
  - 盘中估值: fundgz.1234567.com.cn/js/{code}.js
  - 官方净值历史: api.fund.eastmoney.com/f10/lsjz

原则：
  - 盘中估值 ≠ 官方净值，字段和 quality 明确区分；
  - 每个响应带 source / fetched_at / url / warnings；
  - 网络失败抛出 DataFetchError 或返回空，不伪造净值；
  - 仅使用标准库 urllib。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True

_SCRIPTS = Path(__file__).resolve().parents[1]
_ROOT = _SCRIPTS.parent
for _p in (str(_ROOT), str(_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from fund_advisor_paths import DATA_DIR
except Exception:  # pragma: no cover
    from scripts.fund_advisor_paths import DATA_DIR

ESTIMATE_URL = "https://fundgz.1234567.com.cn/js/{code}.js"
NAV_HISTORY_URL = "https://api.fund.eastmoney.com/f10/lsjz"
FUND_PAGE_URL = "https://fund.eastmoney.com/{code}.html"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) fund-advisor/12.1"


class DataFetchError(RuntimeError):
    """可预期的基金数据获取错误。"""


def _http_get(url: str, referer: str = "https://fund.eastmoney.com/",
              timeout: float = 10.0, max_bytes: int = 8 * 1024 * 1024) -> str:
    headers = {"User-Agent": USER_AGENT, "Referer": referer,
               "Accept": "application/json,text/javascript,text/plain,*/*"}
    last_error: Optional[Exception] = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read(max_bytes + 1)
                if len(body) > max_bytes:
                    raise DataFetchError("响应超过大小上限")
                for encoding in ("utf-8-sig", "utf-8", "gb18030"):
                    try:
                        return body.decode(encoding)
                    except UnicodeDecodeError:
                        continue
                return body.decode("utf-8", errors="replace")
        except Exception as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(0.4 * (2 ** attempt))
    raise DataFetchError(str(last_error)[:240])


def _clean_code(code: str) -> str:
    c = re.sub(r"\D", "", str(code or ""))
    if len(c) != 6:
        raise ValueError(f"基金代码应为 6 位数字，收到: {code!r}")
    return c

def _safe_float(value: Any) -> Optional[float]:
    try:
        if value in (None, "", "-", "--", "null"):
            return None
        num = float(str(value).replace(",", "").replace("%", ""))
        return num if num == num and abs(num) != float("inf") else None
    except (TypeError, ValueError):
        return None


def parse_estimate_js(text: str, code: str = "") -> Dict[str, Any]:
    """解析 jsonpgz({...}) 或裸 JSON。"""
    text = (text or "").strip()
    match = re.search(r"jsonpgz\s*\((.*)\)\s*;?\s*$", text, re.S)
    payload_text = match.group(1) if match else text
    try:
        payload = json.loads(payload_text)
    except Exception as exc:
        raise DataFetchError(f"估值 JSON 解析失败: {str(exc)[:120]}") from exc
    if not isinstance(payload, dict):
        raise DataFetchError("估值响应不是对象")
    fund_code = str(payload.get("fundcode") or code)
    official_nav = _safe_float(payload.get("dwjz"))
    estimated_nav = _safe_float(payload.get("gsz"))
    estimate_pct = _safe_float(payload.get("gszzl"))
    warnings: List[str] = []
    if estimated_nav is None:
        warnings.append("估值缺失或不在交易时段")
    if official_nav is None:
        warnings.append("官方净值字段缺失")
    return {
        "code": fund_code,
        "name": str(payload.get("name") or ""),
        "official_nav": official_nav,
        "nav_date": str(payload.get("jzrq") or ""),
        "estimated_nav": estimated_nav,
        "estimate_pct": estimate_pct,
        "estimate_time": str(payload.get("gztime") or ""),
        "quality": "estimated" if estimated_nav is not None else "official_delayed",
        "source": "天天基金 fundgz",
        "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "warnings": warnings + (["盘中估值为第三方估算，不是官方净值"] if estimated_nav is not None else []),
    }


def parse_fund_page(text: str, code: str = "") -> Dict[str, Any]:
    """从基金详情页解析最近官方净值；若页面含有效估值也一并提取。"""
    html = text or ""
    name = ""
    m = re.search(r'<title>\s*([^<(（]{1,50})[\(（]', html)
    if m:
        name = m.group(1).strip()
    if not name:
        m = re.search(r'fundDetail-tit[^>]*>\s*(?:<div[^>]*>)?\s*([^<]{1,40})\s*<span', html)
        if m:
            name = m.group(1).strip()
    official_nav = None
    nav_date = ""
    daily_pct = None
    m = re.search(r'单位净值</a>(?:</span>)?\s*\(\s*(?:</span>)?'
                  r'(\d{4}-\d{2}-\d{2}).{0,500}?'
                  r'ui-font-large[^>]*>([0-9.]+)</span>'
                  r'(?:.{0,200}?ui-font-middle[^>]*>([+-]?[0-9.]+)%</span>)?',
                  html, re.S)
    if m:
        nav_date, official_nav, daily_pct = m.group(1), _safe_float(m.group(2)), _safe_float(m.group(3))
    estimated_nav = None
    estimate_pct = None
    estimate_time = ""
    m = re.search(r'id="gz_gsz">([0-9.]+)</span>', html)
    if m:
        estimated_nav = _safe_float(m.group(1))
        m2 = re.search(r'id="gz_gszzl">([+-]?[0-9.]+)%', html)
        if m2:
            estimate_pct = _safe_float(m2.group(1))
        m3 = re.search(r'id="gz_gztime">\(([^)]+)\)', html)
        if m3:
            estimate_time = m3.group(1)
    if official_nav is None and estimated_nav is None:
        raise DataFetchError("基金详情页未找到净值")
    warnings = []
    if estimated_nav is None:
        warnings.append("详情页未提供有效盘中估值（可能已收盘/接口停用）")
    return {
        "code": code,
        "name": name,
        "official_nav": official_nav,
        "nav_date": nav_date,
        "estimated_nav": estimated_nav,
        "estimate_pct": estimate_pct,
        "estimate_time": estimate_time,
        "quality": "estimated" if estimated_nav is not None else "official_delayed",
        "source": "天天基金 fund page",
        "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "warnings": warnings,
    }


def fetch_estimate(code: str, timeout: float = 10.0) -> Dict[str, Any]:
    """获取基金盘中估值；估值接口不可用时回退解析详情页官方净值。"""
    clean = _clean_code(code)
    url = ESTIMATE_URL.format(code=clean) + f"?rt={int(time.time() * 1000)}"
    try:
        text = _http_get(url, referer=f"https://fund.eastmoney.com/{clean}.html",
                         timeout=timeout)
        result = parse_estimate_js(text, clean)
        result["url"] = url
        return result
    except Exception as first_exc:
        page_url = FUND_PAGE_URL.format(code=clean)
        try:
            html = _http_get(page_url, referer=page_url, timeout=timeout)
            result = parse_fund_page(html, clean)
            result["url"] = page_url
            result["warnings"].append(f"估值接口不可用，已回退官方净值页: {str(first_exc)[:100]}")
            return result
        except Exception as second_exc:
            raise DataFetchError(
                f"估值与详情页均不可用: {str(first_exc)[:100]} / {str(second_exc)[:100]}")



def parse_nav_history(payload: Any, code: str = "") -> List[Dict[str, Any]]:
    """解析东财 LSJZ 响应，返回按日期升序的官方净值。"""
    if not isinstance(payload, dict):
        return []
    data = payload.get("Data") if isinstance(payload.get("Data"), dict) else payload.get("data")
    rows = data.get("LSJZList") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    out: List[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        date = str(row.get("FSRQ") or "").strip()
        nav = _safe_float(row.get("DWJZ"))
        if not date or nav is None or nav <= 0:
            continue
        out.append({
            "date": date,
            "nav": nav,
            "acc_nav": _safe_float(row.get("LJJZ")),
            "daily_pct": _safe_float(row.get("JZZZL")),
            "source": "天天基金 LSJZ",
        })
    out.sort(key=lambda x: x["date"])
    return out


def fetch_nav_history(code: str, days: int = 120, timeout: float = 12.0) -> List[Dict[str, Any]]:
    """获取官方历史净值（按日期升序）。"""
    clean = _clean_code(code)
    params = urllib.parse.urlencode({
        "fundCode": clean, "pageIndex": 1, "pageSize": max(1, int(days)),
        "startDate": "", "endDate": "",
    })
    url = f"{NAV_HISTORY_URL}?{params}"
    text = _http_get(url, referer=f"https://fundf10.eastmoney.com/jjjz_{clean}.html",
                     timeout=timeout)
    try:
        payload = json.loads(text)
    except Exception as exc:
        raise DataFetchError(f"净值历史 JSON 解析失败: {str(exc)[:120]}") from exc
    rows = parse_nav_history(payload, clean)
    if not rows:
        warnings = ((payload.get("Data") or {}).get("LSJZList")
                    if isinstance(payload, dict) else None)
        if warnings in ([], None):
            raise DataFetchError("官方净值历史为空（基金代码可能不存在或接口暂不可用）")
    return rows

def fetch_fund_snapshot(code: str, days: int = 30, include_history: bool = False,
                        timeout: float = 12.0) -> Dict[str, Any]:
    """组合估值与官方净值；任一失败均保留另一部分并明确 warnings。"""
    snapshot: Dict[str, Any] = {"code": _clean_code(code), "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                "warnings": []}
    try:
        snapshot.update(fetch_estimate(code, timeout=timeout))
    except Exception as exc:
        snapshot["estimate_error"] = str(exc)[:200]
        snapshot["warnings"].append("盘中估值获取失败")
    try:
        history = fetch_nav_history(code, days=days, timeout=timeout)
        if history:
            latest = history[-1]
            snapshot.setdefault("official_nav", latest.get("nav"))
            snapshot.setdefault("nav_date", latest.get("date"))
            snapshot["latest_official"] = latest
            snapshot["history_count"] = len(history)
            if include_history:
                snapshot["history"] = history
    except Exception as exc:
        snapshot["history_error"] = str(exc)[:200]
        snapshot["warnings"].append("官方净值历史获取失败")
    return snapshot


def refresh_nav_cache(codes: List[str], days: int = 120, data_dir: Optional[Path] = None,
                      timeout: float = 12.0) -> Dict[str, Any]:
    """把官方净值历史写入 nav_cache，并写溯源文件。"""
    try:
        from data_collection.nav_cache import get_nav_cache
    except Exception:  # pragma: no cover
        from nav_cache import get_nav_cache
    cache = get_nav_cache()
    base = Path(data_dir) if data_dir else DATA_DIR
    lineage_path = base / "live_nav_ingested.json"
    try:
        lineage = json.loads(lineage_path.read_text(encoding="utf-8"))
    except Exception:
        lineage = {"schema": "fund-advisor/live-nav-lineage@1", "items": []}
    results = []
    for code in codes:
        clean = _clean_code(code)
        try:
            records = fetch_nav_history(clean, days=days, timeout=timeout)
            stored = cache.store_nav_batch(clean, records)
            item = {
                "code": clean, "records_fetched": len(records), "records_stored": stored,
                "first_date": records[0]["date"] if records else "",
                "last_date": records[-1]["date"] if records else "",
                "source": "天天基金 LSJZ",
                "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "url": f"https://fundf10.eastmoney.com/jjjz_{clean}.html",
                "quality": "official_delayed",
                "error": "",
            }
        except Exception as exc:
            item = {"code": clean, "records_fetched": 0, "records_stored": 0,
                    "source": "天天基金 LSJZ", "quality": "unavailable",
                    "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "error": str(exc)[:200]}
        results.append(item)
        lineage.setdefault("items", []).append(item)
    lineage["items"] = lineage.get("items", [])[-200:]
    lineage["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    base.mkdir(parents=True, exist_ok=True)
    lineage_path.write_text(json.dumps(lineage, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"status": "ok", "items": results, "lineage_path": str(lineage_path),
            "cache_stats": cache.get_stats()}

def format_quote(data: Dict[str, Any]) -> str:
    lines = [f"{data.get('name') or data.get('code')} ({data.get('code')})",
             f"官方净值: {data.get('official_nav', '—')} @ {data.get('nav_date') or '—'}",
             f"盘中估值: {data.get('estimated_nav', '—')} ({data.get('estimate_pct', '—')}%) @ {data.get('estimate_time') or '—'}",
             f"质量: {data.get('quality', 'unknown')} | 来源: {data.get('source', '')}",
             f"抓取: {data.get('fetched_at', '')}"]
    for warning in data.get("warnings", []):
        lines.append(f"⚠️ {warning}")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="基金实时估值/官方净值（天天基金，零依赖）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    q = sub.add_parser("quote", help="实时估值 + 最近官方净值")
    q.add_argument("code")
    q.add_argument("--days", type=int, default=10)
    q.add_argument("--json", action="store_true")

    h = sub.add_parser("history", help="官方历史净值")
    h.add_argument("code")
    h.add_argument("--days", type=int, default=60)
    h.add_argument("--json", action="store_true")

    r = sub.add_parser("refresh", help="拉取净值并写入 nav_cache")
    r.add_argument("codes", nargs="+")
    r.add_argument("--days", type=int, default=120)
    r.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "quote":
            data = fetch_fund_snapshot(args.code, days=args.days)
            print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else format_quote(data))
            return 0 if data.get("official_nav") or data.get("estimated_nav") else 3
        if args.cmd == "history":
            rows = fetch_nav_history(args.code, days=args.days)
            if args.json:
                print(json.dumps({"code": args.code, "records": rows}, ensure_ascii=False, indent=2))
            else:
                print(f"{args.code}: {len(rows)} 条，{rows[0]['date']} ~ {rows[-1]['date']}")
                for row in rows[-5:]:
                    print(f"  {row['date']}  nav={row['nav']}  daily={row.get('daily_pct')}")
            return 0
        if args.cmd == "refresh":
            result = refresh_nav_cache(args.codes, days=args.days)
            print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else
                  f"已刷新 {len(result['items'])} 只；lineage={result['lineage_path']}")
            return 0 if any(x.get("records_stored") for x in result["items"]) else 3
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)[:240]}, ensure_ascii=False))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
