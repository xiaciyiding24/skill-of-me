#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""state IO utility(一人农业公司 skill)。
All agents share memory/ JSON files via these helpers.

统一 IO 层:所有脚本(payroll/dashboard/seed/meeting/crm/notify)必须复用本模块,
不得各自重写 JSON 读取逻辑。

Supports:
  COFFEE_MEMORY_DIR env var to override memory location.
  CLI: read | append | upsert | check | health | ls | show | query | query-one
"""
from __future__ import annotations
import json, os, sys, tempfile
sys.dont_write_bytecode = True
from datetime import datetime
from pathlib import Path
from typing import Any

# 复用 config.py 的路径常量(避免重复定义)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config

MEMORY_DIR = config.MEMORY_DIR
MEMORY_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# 表注册:dict 表 vs list 表
# 新增 3 张表:customers(客户邮箱/联系)/email_log(邮件发送日志)/asr_cache(转写缓存)
# v2.3 新增 6 张农业表:market_prices/livestock_log/subsidy_log/risk_log/brand_assets
#                     (LIST) + season_calendar(DICT)
# ---------------------------------------------------------------------------
DICT_TABLES = {
    "company_state", "rnd_pipeline", "sales_pipeline",
    "finance", "marketing_log", "season_calendar", "inventory",
}

LIST_TABLES = {
    "employees", "weather_log", "plantation_log",
    "qc_records", "alerts", "meetings", "contracts", "meeting_kb",
    "customers", "email_log", "asr_cache",
    "market_prices", "livestock_log", "subsidy_log", "risk_log",
    "brand_assets",
}

VALID_TABLES = DICT_TABLES | LIST_TABLES


def _path(table: str) -> Path:
    if table not in VALID_TABLES:
        raise ValueError(f"unknown table: {table} (valid: {sorted(VALID_TABLES)})")
    return MEMORY_DIR / f"{table}.json"


def read(table: str) -> Any:
    """读取整张表。缺失时 list 表返回 [],dict 表返回 {}。"""
    p = _path(table)
    if not p.exists():
        return [] if table in LIST_TABLES else {}
    with p.open("r", encoding="utf-8") as f:
        return json.load(f)


def write(table: str, data: Any) -> None:
    """原子写入:同目录唯一临时文件 + os.replace,避免并发写互相覆盖。"""
    p = _path(table)
    fd, tmp = tempfile.mkstemp(prefix=p.name + ".", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def append(table: str, record: dict) -> None:
    """向 list 表追加一条记录,自动补 ts 字段。"""
    rec = dict(record)
    rec.setdefault("ts", datetime.now().isoformat(timespec="seconds"))
    data = read(table)
    if not isinstance(data, list):
        raise TypeError(f"{table} is not a list-table")
    data.append(rec)
    write(table, data)


def batch_append(table: str, records: list[dict]) -> None:
    """批量追加(共用一个时间戳)。"""
    data = read(table)
    if not isinstance(data, list):
        raise TypeError(f"{table} is not a list-table")
    ts = datetime.now().isoformat(timespec="seconds")
    for r in records:
        rec = dict(r)
        rec.setdefault("ts", ts)
        data.append(rec)
    write(table, data)


def _deep_merge(base: dict, overlay: dict) -> dict:
    """递归合并 dict:overlay 的值覆盖 base,嵌套 dict 继续合并。"""
    result = dict(base)
    for k, v in overlay.items():
        if k in result and isinstance(result[k], dict) and isinstance(v, dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = v
    return result


def upsert(table: str, key: str, record: dict) -> None:
    """深度合并 upsert(嵌套 dict 递归合并,而非浅覆盖)。"""
    data = read(table)
    if not isinstance(data, dict):
        raise TypeError(f"{table} is not a dict-table")
    existing = data.get(key, {})
    data[key] = _deep_merge(existing, record)
    write(table, data)


def upsert_list(table: str, key_field: str, record: dict) -> bool:
    """list 表的 upsert:按 key_field 匹配,存在则深度合并更新,不存在则追加。
    返回 True=新建,False=更新。"""
    data = read(table)
    if not isinstance(data, list):
        raise TypeError(f"{table} is not a list-table")
    key_val = record.get(key_field)
    for i, item in enumerate(data):
        if item.get(key_field) == key_val:
            data[i] = _deep_merge(item, record)
            write(table, data)
            return False
    # 不存在,追加
    rec = dict(record)
    rec.setdefault("ts", datetime.now().isoformat(timespec="seconds"))
    data.append(rec)
    write(table, data)
    return True


def query(table: str, **filters) -> list:
    """按字段等值筛选 list 表,返回所有匹配记录。"""
    data = read(table)
    if not isinstance(data, list):
        return []
    results = data
    for k, v in filters.items():
        results = [r for r in results if r.get(k) == v]
    return results


def query_one(table: str, **filters) -> dict | None:
    """按字段等值筛选,返回首条匹配记录(无匹配返回 None)。"""
    results = query(table, **filters)
    return results[0] if results else None


def check() -> dict:
    status = {}
    for tbl in sorted(VALID_TABLES):
        p = _path(tbl)
        if not p.exists():
            status[tbl] = "missing"
        else:
            try:
                with p.open("r", encoding="utf-8") as f:
                    json.load(f)
                status[tbl] = "ok"
            except Exception:
                status[tbl] = "corrupt"
    return status


def health() -> dict:
    info = {"ok": 0, "missing": 0, "rows": 0, "alerts": []}
    st = check()
    for tbl, s in st.items():
        if s == "ok":
            info["ok"] += 1
            data = read(tbl)
            if isinstance(data, list):
                info["rows"] += len(data)
        else:
            info["missing"] += 1
            info["alerts"].append(f"{tbl}: {s}")
    company = read("company_state")
    if not isinstance(company, dict) or not isinstance(company.get("company"), dict) \
            or not company["company"].get("name"):
        info["alerts"].append("company_state: missing company name")
    finance = read("finance")
    if not isinstance(finance, dict) or not finance.get("cash_balance"):
        info["alerts"].append("finance: missing cash_balance")
    return info


def show(table: str, last_n: int = 5) -> None:
    data = read(table)
    if isinstance(data, list):
        for r in data[-last_n:]:
            print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(data, ensure_ascii=False, indent=2))


def cli():
    if len(sys.argv) < 2:
        print(__doc__)
        print(f"Memory dir: {MEMORY_DIR}")
        print("Commands: read | append | upsert | upsert-list | check | health | ls | show | query | query-one")
        return

    cmd = sys.argv[1]
    tbl = sys.argv[2] if len(sys.argv) > 2 else None

    if cmd == "read" and tbl:
        show(tbl)
    elif cmd == "show" and tbl:
        n = int(sys.argv[3]) if len(sys.argv) > 3 else 5
        show(tbl, n)
    elif cmd == "append" and tbl and len(sys.argv) > 3:
        append(tbl, json.loads(sys.argv[3]))
        print(f"appended to {tbl}")
    elif cmd == "upsert" and tbl and len(sys.argv) > 4:
        upsert(tbl, sys.argv[3], json.loads(sys.argv[4]))
        print(f"upserted {sys.argv[3]} in {tbl}")
    elif cmd == "upsert-list" and tbl and len(sys.argv) > 4:
        created = upsert_list(tbl, sys.argv[3], json.loads(sys.argv[4]))
        print(f"{'created' if created else 'updated'} {sys.argv[3]} in {tbl}")
    elif cmd == "check":
        st = check()
        for tbl, s in sorted(st.items()):
            print(f"{tbl:<20} {s}")
    elif cmd == "health":
        h = health()
        print(f"Tables OK: {h['ok']} | Missing: {h['missing']} | Rows: {h['rows']}")
        if h["alerts"]:
            print("Alerts:")
            for a in h["alerts"]:
                print(f"  - {a}")
    elif cmd == "ls":
        for t in sorted(VALID_TABLES):
            p = _path(t)
            size = p.stat().st_size if p.exists() else 0
            kind = "list" if t in LIST_TABLES else "dict"
            print(f"{t:<20} {'OK' if p.exists() else 'MISSING':>7}  {size:>6}B  [{kind}]")
    elif cmd == "query" and tbl:
        filters = {}
        for a in sys.argv[3:]:
            if "=" in a:
                k, v = a.split("=", 1)
                filters[k] = v
        results = query(tbl, **filters)
        for r in results:
            print(json.dumps(r, ensure_ascii=False, indent=2))
        print(f"\n{len(results)} result(s)")
    elif cmd == "query-one" and tbl:
        filters = {}
        for a in sys.argv[3:]:
            if "=" in a:
                k, v = a.split("=", 1)
                filters[k] = v
        r = query_one(tbl, **filters)
        if r:
            print(json.dumps(r, ensure_ascii=False, indent=2))
        else:
            print("not found")
    else:
        print(__doc__)


if __name__ == "__main__":
    cli()
