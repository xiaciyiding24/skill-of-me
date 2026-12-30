# -*- coding: utf-8 -*-
"""基金数据质量审计 (v12.1, 零依赖)。

检查：核心文件存在性、计数、重复键、占位骨架、交叉引用覆盖率、数据新鲜度，
生成 ``data/data_quality.json``。所有缺失/过期信息如实报告，不填充假数据。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

sys.dont_write_bytecode = True

_SCRIPTS = Path(__file__).resolve().parents[1]
_ROOT = _SCRIPTS.parent
for _p in (str(_ROOT), str(_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from fund_advisor_paths import (
        DATA_DIR, is_columnar, _decode_columnar, normalize_holdings, unpack_envelope,
    )
except Exception:  # pragma: no cover
    from scripts.fund_advisor_paths import (
        DATA_DIR, is_columnar, _decode_columnar, normalize_holdings, unpack_envelope,
    )


CORE_FILES = {
    "managers": "fund_managers_distilled.json",
    "products": "fund_products.json",
    "companies": "fund_companies_distilled.json",
    "holdings": "holdings_database.json",
}
OPTIONAL_FILES = {
    "views": "manager_views.json",
    "news": "manager_news.json",
}
MIN_COUNTS = {"managers": 4000, "products": 27000, "companies": 150, "holdings_funds": 100}


def _load_json(path: Path) -> Any:
    """读 JSON（v12.5：分发版大表是同名 .json 里的文本信封，裸读要先还原）。"""
    path = Path(path)
    return unpack_envelope(json.loads(path.read_text(encoding="utf-8")))


def _extract_rows(payload: Any, keys: Iterable[str]) -> List[Dict[str, Any]]:
    """兼容列式/行式/dict-of-lists/裸列表。"""
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if not isinstance(payload, dict):
        return []
    if is_columnar(payload):
        decoded = _decode_columnar(payload)
        for key in tuple(keys) + ("items", "data", "rows"):
            value = decoded.get(key)
            if isinstance(value, list):
                return [x for x in value if isinstance(x, dict)]
        # 有些列式文件用 m 记录行数而列表键名未知：直接按列数组解码。
        fields = payload.get("_f")
        cols = payload.get("c")
        if isinstance(fields, list) and isinstance(cols, list) and cols:
            n = len(cols[0])
            return [{fields[j]: cols[j][i] for j in range(min(len(fields), len(cols)))
                     if i < len(cols[j])} for i in range(n)]
    for key in tuple(keys) + ("items", "data", "rows", "d",
                              "managers", "products", "companies",
                              "holdings", "views", "news", "list"):
        value = payload.get(key)
        if isinstance(value, list):
            return [x for x in value if isinstance(x, dict)]
        if isinstance(value, dict) and key in ("views", "news"):
            rows: List[Dict[str, Any]] = []
            for group, items in value.items():
                if isinstance(items, list):
                    rows.extend(x for x in items if isinstance(x, dict))
            return rows
    return []


def _count_views(payload: Any) -> int:
    if isinstance(payload, list):
        return len(payload)
    if isinstance(payload, dict):
        total = 0
        for key in ("views", "data", "items", "list"):
            if isinstance(payload.get(key), list):
                total += len(payload[key])
        if total:
            return total
        return sum(len(v) for v in payload.values() if isinstance(v, list))
    return 0


def _parse_date(value: Any) -> Optional[datetime]:
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S",
                "%Y/%m/%d", "%Y%m%d"):
        try:
            return datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except Exception:
        return None

def _freshness_for(payload: Any, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    meta = {}
    if isinstance(payload, dict):
        meta = payload.get("m") or payload.get("meta") or {}
    value = None
    for key in ("last_update", "updated", "fetched_at", "data_freshness", "generated_at", "asof"):
        if isinstance(meta, dict) and meta.get(key):
            value = meta.get(key)
            break
    if value is None and rows:
        for key in ("last_updated", "update", "fetched_at", "date"):
            if rows[0].get(key):
                value = rows[0].get(key)
                break
    dt = _parse_date(value)
    days = (datetime.now() - dt).days if dt else None
    if days is None:
        status = "unknown"
    elif days <= 7:
        status = "fresh"
    elif days <= 30:
        status = "aging"
    else:
        status = "stale"
    return {"date": str(value or ""), "days_old": days, "status": status}


def audit(data_dir: Optional[Path] = None, write: bool = True) -> Dict[str, Any]:
    """执行数据质量审计并可选落盘 data_quality.json。"""
    base = Path(data_dir) if data_dir else DATA_DIR
    result: Dict[str, Any] = {
        "schema": "fund-advisor/data-quality@1",
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "data_dir": str(base),
        "status": "unusable",
        "score": 0.0,
        "counts": {},
        "duplicates": {},
        "coverage": {},
        "freshness": {},
        "files": {},
        "issues": [],
    }
    issues: List[Dict[str, str]] = result["issues"]
    payloads: Dict[str, Any] = {}
    rows_by_name: Dict[str, List[Dict[str, Any]]] = {}

    for name, filename in {**CORE_FILES, **OPTIONAL_FILES}.items():
        path = base / filename
        result["files"][name] = {"name": path.name, "exists": path.exists(),
                                 "size_kb": round(path.stat().st_size / 1024, 1)
                                 if path.exists() else 0.0}
        if not path.exists():
            if name in CORE_FILES:
                issues.append({"severity": "error", "code": f"missing_{name}",
                               "message": f"缺少核心数据文件 {filename}"})
            else:
                issues.append({"severity": "info", "code": f"missing_{name}",
                               "message": f"可选增强数据 {filename} 不存在"})
            continue
        try:
            payload = _load_json(path)
            payloads[name] = payload
            rows = _extract_rows(payload, (name, "items"))
            rows_by_name[name] = rows
            result["files"][name]["rows"] = len(rows)
            result["freshness"][name] = _freshness_for(payload, rows)
        except Exception as exc:
            issues.append({"severity": "error", "code": f"parse_{name}",
                           "message": f"{filename} 解析失败: {str(exc)[:160]}"})

    managers = rows_by_name.get("managers", [])
    products = rows_by_name.get("products", [])
    companies = rows_by_name.get("companies", [])
    holdings_rows = normalize_holdings(payloads.get("holdings", {})) if "holdings" in payloads else []
    # 持仓库是 v7.2 的 h/m 紧凑格式，_extract_rows 读不出行；文件行数以归一化结果为准，
    # 否则报告里 files.holdings.rows=0 与 counts.holdings_rows=5929 自相矛盾。
    if "holdings" in result["files"]:
        result["files"]["holdings"]["rows"] = len(holdings_rows)
    holding_funds = {str(r.get("fund_code", "")).zfill(6) for r in holdings_rows if r.get("fund_code")}
    holding_stocks = {str(r.get("stock_code", "")) for r in holdings_rows if r.get("stock_code")}

    manager_ids = {str(r.get("manager_id", "")).strip() for r in managers if r.get("manager_id")}
    product_codes = {str(r.get("code", "")).strip().zfill(6) for r in products if r.get("code")}
    company_names = {str(r.get("name", "")).strip() for r in companies if r.get("name")}
    views_count = _count_views(payloads.get("views", {})) if "views" in payloads else 0
    news_rows = rows_by_name.get("news", [])
    if not news_rows and "news" in payloads and isinstance(payloads["news"], dict):
        news_rows = _extract_rows(payloads["news"], ("news",))

    result["counts"] = {
        "managers": len(managers),
        "managers_unique": len(manager_ids),
        "products": len(products),
        "products_unique": len(product_codes),
        "companies": len(companies),
        "companies_unique": len(company_names),
        "holdings_rows": len(holdings_rows),
        "holdings_funds": len(holding_funds),
        "holdings_stocks": len(holding_stocks),
        "views": views_count,
        "news": len(news_rows),
    }
    result["duplicates"] = {
        "managers": max(0, len(managers) - len(manager_ids)),
        "products": max(0, len(products) - len(product_codes)),
        "companies": max(0, len(companies) - len(company_names)),
    }
    manager_codes = [str(r.get("current_fund_code", "")).strip().zfill(6)
                     for r in managers if r.get("current_fund_code")]
    hit_manager = sum(1 for c in manager_codes if c in product_codes)
    result["coverage"] = {
        "manager_current_fund_in_products_pct": round(hit_manager / len(manager_codes) * 100, 1) if manager_codes else 0.0,
        "holdings_fund_in_products_pct": round(len(holding_funds & product_codes) / len(holding_funds) * 100, 1) if holding_funds else 0.0,
    }

    # ── 评分：文件 30 + 规模 25 + 重复 10 + 交叉覆盖 20 + 新鲜度 15 ──
    core_present = sum(1 for name in CORE_FILES if result["files"].get(name, {}).get("exists"))
    file_score = 30.0 * core_present / len(CORE_FILES)
    count_ratios = [
        (len(managers) / MIN_COUNTS["managers"]),
        (len(products) / MIN_COUNTS["products"]),
        (len(companies) / MIN_COUNTS["companies"]),
        (len(holding_funds) / MIN_COUNTS["holdings_funds"]),
    ]
    count_score = 25.0 * sum(min(1.0, max(0.0, x)) for x in count_ratios) / 4
    dup_penalty = (result["duplicates"]["managers"] + result["duplicates"]["products"])
    duplicate_score = max(0.0, 10.0 - min(10.0, dup_penalty * 0.5))
    coverage_score = 20.0 * (
        result["coverage"]["manager_current_fund_in_products_pct"] / 100 * 0.5
        + result["coverage"]["holdings_fund_in_products_pct"] / 100 * 0.5)
    fresh_components = []
    for name in ("managers", "products", "companies"):
        info = result["freshness"].get(name, {})
        days = info.get("days_old")
        fresh_components.append(0.0 if days is None else max(0.0, 1.0 - days / 90.0))
    freshness_score = 15.0 * sum(fresh_components) / 3
    score = file_score + count_score + duplicate_score + coverage_score + freshness_score
    result["score"] = round(min(100.0, max(0.0, score)), 1)
    result["components"] = {
        "files": round(file_score, 1), "counts": round(count_score, 1),
        "duplicates": round(duplicate_score, 1),
        "coverage": round(coverage_score, 1),
        "freshness": round(freshness_score, 1),
    }

    # ── 问题清单 ──
    for name, minimum in (("managers", MIN_COUNTS["managers"]),
                          ("products", MIN_COUNTS["products"]),
                          ("companies", MIN_COUNTS["companies"])):
        actual = len(rows_by_name.get(name, []))
        if actual < minimum:
            issues.append({"severity": "warn", "code": f"low_{name}",
                           "message": f"{name} 仅 {actual} 条，低于建议阈值 {minimum}"})
    if len(holding_funds) < MIN_COUNTS["holdings_funds"]:
        issues.append({"severity": "warn", "code": "low_holdings",
                       "message": f"持仓基金仅 {len(holding_funds)} 只，低于建议阈值 {MIN_COUNTS['holdings_funds']}"})
    for name, count in result["duplicates"].items():
        if count:
            issues.append({"severity": "warn", "code": f"duplicate_{name}",
                           "message": f"{name} 存在 {count} 个重复主键"})
    for name in ("managers", "products", "companies"):
        info = result["freshness"].get(name, {})
        if info.get("status") == "stale":
            issues.append({"severity": "warn", "code": f"stale_{name}",
                           "message": f"{name} 已 {info.get('days_old')} 天未更新"})
        elif info.get("status") == "unknown":
            issues.append({"severity": "info", "code": f"unknown_date_{name}",
                           "message": f"{name} 缺少可解析的数据日期"})
    if "views" not in payloads:
        issues.append({"severity": "info", "code": "missing_views",
                       "message": "manager_views.json 不存在；经理观点/市场脉搏能力将降级"})
    elif views_count == 0:
        issues.append({"severity": "warn", "code": "empty_views",
                       "message": "manager_views.json 存在但观点数为 0"})
    if "news" not in payloads:
        issues.append({"severity": "info", "code": "missing_news",
                       "message": "manager_news.json 不存在；新闻/经理动态能力将降级"})
    elif not news_rows:
        issues.append({"severity": "warn", "code": "empty_news",
                       "message": "manager_news.json 存在但新闻数为 0"})

    errors = sum(1 for x in issues if x["severity"] == "error")
    if errors or result["score"] < 50:
        result["status"] = "unusable"
    elif result["score"] >= 80:
        result["status"] = "healthy"
    else:
        result["status"] = "degraded"

    if write:
        out = base / "data_quality.json"
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        result["report_path"] = str(out)
    return result

def format_summary(result: Dict[str, Any]) -> str:
    counts = result.get("counts", {})
    lines = [
        f"数据质量: {result.get('status')} | 分数 {result.get('score')}/100",
        f"经理: {counts.get('managers_unique', 0)} | 产品: {counts.get('products_unique', 0)} | "
        f"公司: {counts.get('companies_unique', 0)} | 持仓基金: {counts.get('holdings_funds', 0)}",
        f"观点: {counts.get('views', 0)} | 新闻: {counts.get('news', 0)}",
        f"产品覆盖: 经理基金 {result.get('coverage', {}).get('manager_current_fund_in_products_pct', 0)}% | "
        f"持仓基金 {result.get('coverage', {}).get('holdings_fund_in_products_pct', 0)}%",
    ]
    issues = result.get("issues", [])
    if issues:
        lines.append("问题:")
        for item in issues[:12]:
            lines.append(f"  [{item.get('severity')}] {item.get('message')}")
    if result.get("report_path"):
        lines.append(f"报告: {result['report_path']}")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="fund-advisor 数据质量审计")
    parser.add_argument("--data-dir", default="", help="数据目录，默认 data/")
    parser.add_argument("--json", action="store_true", help="输出完整 JSON")
    parser.add_argument("--no-write", action="store_true", help="不写 data/data_quality.json")
    parser.add_argument("--strict", action="store_true", help="非 healthy 时返回非零退出码")
    args = parser.parse_args(argv)
    result = audit(Path(args.data_dir) if args.data_dir else None, write=not args.no_write)
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else format_summary(result))
    if args.strict and result.get("status") != "healthy":
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
