# -*- coding: utf-8 -*-
"""产品筛选/排行/对比引擎（v12.3，纯离线、零依赖）。

数据来自 ``data/fund_products.json``：v12.3 起该文件带有
``nav / perf_1d ... perf_since / purchase_fee / risk_level`` 等列，
本模块只读不写、不联网，回答三类问题：

- 筛选：同类里"近1年收益 > 20%、申购费 <= 0.15%、风险等级 R4"有哪些？
- 排行：每个类型近1年/近3年收益前 N 是谁，同类中位数多少？
- 对比/详情：几只基金逐周期比高下，某只基金在同类里的分位。

诚实体检原则：没有业绩数据的基金不参与业绩筛选（``require_perf=True`` 时直接排除），
分位数只在"有该周期数据"的同类样本内计算，样本量一并返回，不拿 0 冒充缺失。
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import math
import re
import statistics
from bisect import bisect_right
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

_SCRIPTS = Path(__file__).resolve().parents[1]
_ROOT = _SCRIPTS.parent
for _p in (str(_ROOT), str(_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from fund_advisor_paths import DATA_DIR, load_json_data  # noqa: E402

PERF_PERIODS = ["perf_1d", "perf_1w", "perf_1m", "perf_3m", "perf_6m",
                "perf_1y", "perf_2y", "perf_3y", "perf_ytd", "perf_since"]
PERIOD_LABELS = {
    "perf_1d": "近1日", "perf_1w": "近1周", "perf_1m": "近1月",
    "perf_3m": "近3月", "perf_6m": "近6月", "perf_1y": "近1年",
    "perf_2y": "近2年", "perf_3y": "近3年", "perf_ytd": "今年来",
    "perf_since": "成立来",
}
RISK_LABELS = {"R1": "低风险", "R2": "中低风险", "R3": "中风险",
               "R4": "中高风险", "R5": "高风险"}
#: 筛选结果里每行返回的字段
RESULT_FIELDS = ["code", "name", "type", "risk_level", "nav", "nav_date",
                 "perf_1m", "perf_3m", "perf_6m", "perf_1y", "perf_3y",
                 "perf_ytd", "perf_since", "purchase_fee"]


def load_products(data_dir: Optional[Path] = None) -> Dict[str, Any]:
    """读取产品目录，返回 {'rows': [...], 'meta': {...}}。

    v12.9 起默认库走 LRU 缓存：产品表是全库最大表（单次全量解码约 0.12s），
    旧实现 detail/find_product/_data_asof 各自 use_cache=False 重读，一次
    hub fund 要解码 3 遍。缓存按文件 mtime 失效，刷新后不会读到旧数据；
    显式 data_dir（测试/多实例）保持绕过缓存，与 load_json_from 约定一致。
    """
    path = Path(data_dir or DATA_DIR) / "fund_products.json"
    data = load_json_data(str(path), use_cache=data_dir is None)
    return {"rows": data.get("items", []), "meta": data.get("meta", {}) or {}}


# v12.9 代码→行索引：find_product 原为每次线性扫描 2.8 万行。按 rows 对象身份
# 缓存索引，数据对象更换（缓存失效/测试临时库）即重建；强引用 rows 防 id 复用，
# LRU 上限 4 条防测试场景无限增长。
_INDEX_CACHE: "OrderedDict[int, tuple]" = OrderedDict()
_INDEX_CACHE_MAX = 4


def _code_index(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    key = id(rows)
    hit = _INDEX_CACHE.get(key)
    if hit is not None and hit[0] is rows:
        _INDEX_CACHE.move_to_end(key)
        return hit[1]
    idx: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        c = re.sub(r"\D", "", str(row.get("code", ""))).zfill(6)[:6]
        if c and c not in idx:  # 保留首个命中，与原线性扫描语义一致
            idx[c] = row
    _INDEX_CACHE[key] = (rows, idx)
    _INDEX_CACHE.move_to_end(key)
    while len(_INDEX_CACHE) > _INDEX_CACHE_MAX:
        _INDEX_CACHE.popitem(last=False)
    return idx


def _num(value: Any) -> Optional[float]:
    """数值化；None/''/'-'/'0.15%' 之类都能处理，缺失返回 None。"""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    text = str(value).strip().replace("%", "").replace(",", "")
    if text in ("", "-", "--", "---", "null", "None"):
        return None
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _type_matches(row_type: Optional[str], wanted: Optional[str]) -> bool:
    """类型前缀匹配：'股票' 命中 '股票型'，'混合型-偏股' 精确命中自身。"""
    if not wanted:
        return True
    return str(row_type or "").startswith(wanted)


def _peer_pool(rows: Sequence[Dict[str, Any]], fund_type: Optional[str],
               period: Optional[str] = None) -> List[Dict[str, Any]]:
    """同类样本池；给了 period 就只要该周期有数的。"""
    pool = [r for r in rows if _type_matches(r.get("type"), fund_type)]
    if period:
        pool = [r for r in pool if _num(r.get(period)) is not None]
    return pool


def stats_of(values: Sequence[float]) -> Dict[str, Any]:
    """一组数的分布摘要；空输入返回 count=0，非有限值不参与统计。"""
    vals = sorted(float(v) for v in values
                  if v is not None and _num(v) is not None)
    if not vals:
        return {"count": 0}

    def _pick(q: float) -> float:
        idx = min(len(vals) - 1, max(0, int(round(q * (len(vals) - 1)))))
        return round(vals[idx], 2)

    return {
        "count": len(vals),
        "min": round(vals[0], 2),
        "p25": _pick(0.25),
        "median": round(statistics.median(vals), 2),
        "p75": _pick(0.75),
        "max": round(vals[-1], 2),
        "mean": round(statistics.fmean(vals), 2),
    }


def percentile_rank(values: Sequence[float], value: Optional[float]) -> Optional[float]:
    """value 在 values 中的分位（0-100，越小越差）；样本为空返回 None。"""
    if value is None or _num(value) is None:
        return None
    vals = [float(v) for v in values if v is not None and _num(v) is not None]
    if not vals:
        return None
    below = sum(1 for v in vals if v <= float(value))
    return round(below / len(vals) * 100, 1)


def screen(fund_type: Optional[str] = None,
           min_perf_1y: Optional[float] = None,
           min_perf_3y: Optional[float] = None,
           min_perf_ytd: Optional[float] = None,
           max_fee: Optional[float] = None,
           risk_level: Optional[str] = None,
           keyword: Optional[str] = None,
           sort_by: str = "perf_1y",
           descending: bool = True,
           limit: int = 20,
           require_perf: bool = True,
           data_dir: Optional[Path] = None) -> Dict[str, Any]:
    """按收益/费率/风险/关键词筛选基金，并给出同类分位。

    Returns:
        {"filters":..., "matched": n, "results": [...], "peer_stats": {...},
         "data_as_of": "YYYY-MM-DD"}
    """
    loaded = load_products(data_dir)
    rows = loaded["rows"]
    period = sort_by if sort_by in PERF_PERIODS else "perf_1y"

    pool = [r for r in rows if _type_matches(r.get("type"), fund_type)]
    if require_perf:
        pool = [r for r in pool if _num(r.get(period)) is not None]

    thresholds = [("perf_1y", min_perf_1y), ("perf_3y", min_perf_3y),
                  ("perf_ytd", min_perf_ytd)]
    passed: List[Dict[str, Any]] = []
    for row in pool:
        ok = True
        for field, threshold in thresholds:
            if threshold is None:
                continue
            value = _num(row.get(field))
            if value is None or value < float(threshold):
                ok = False
                break
        if not ok:
            continue
        if max_fee is not None:
            fee = _num(row.get("purchase_fee"))
            if fee is None or fee > float(max_fee):
                continue
        if risk_level and str(row.get("risk_level") or "") != str(risk_level):
            continue
        if keyword:
            haystack = f"{row.get('code', '')}{row.get('name', '')}{row.get('pinyin', '')}"
            if keyword not in haystack:
                continue
        passed.append(row)

    peer_values: List[float] = []
    for r in pool:
        v = _num(r.get(period))
        if v is not None:
            peer_values.append(v)
    peer_sorted = sorted(peer_values)

    def _sort_key(row: Dict[str, Any]):
        value = _num(row.get(period))
        return (value is None, -value if descending and value is not None else
                value if value is not None else 0.0, str(row.get("code")))

    passed.sort(key=_sort_key)

    results: List[Dict[str, Any]] = []
    for row in passed[:max(0, int(limit))]:
        item = {field: row.get(field) for field in RESULT_FIELDS}
        v = _num(row.get(period))
        # v12.9 分位复用已排序同类样本：原实现每个结果行都重建全样本列表
        item["percentile_1y"] = (round(bisect_right(peer_sorted, v) / len(peer_sorted) * 100, 1)
                                 if v is not None and peer_sorted else None)
        results.append(item)

    return {
        "filters": {
            "fund_type": fund_type or "", "min_perf_1y": min_perf_1y,
            "min_perf_3y": min_perf_3y, "min_perf_ytd": min_perf_ytd,
            "max_fee": max_fee, "risk_level": risk_level or "",
            "keyword": keyword or "", "sort_by": period, "descending": descending,
            "limit": limit,
        },
        "matched": len(passed),
        "peer_count": len(pool),
        "peer_stats": stats_of(peer_values),
        "results": results,
        "data_as_of": loaded["meta"].get("perf_updated"),
    }


def rank_by_type(period: str = "perf_1y", top_n: int = 5, min_count: int = 3,
                 data_dir: Optional[Path] = None) -> Dict[str, Any]:
    """按类型分桶排行：每桶 Top N + 桶内中位数/样本量。"""
    period = period if period in PERF_PERIODS else "perf_1y"
    loaded = load_products(data_dir)
    buckets: Dict[str, List[Dict[str, Any]]] = {}
    for row in loaded["rows"]:
        value = _num(row.get(period))
        if value is None:
            continue
        key = str(row.get("type") or "未分类")
        buckets.setdefault(key, []).append(row)

    ranking: Dict[str, Any] = {}
    for key, rows in buckets.items():
        if len(rows) < max(1, int(min_count)):
            continue
        rows_sorted = sorted(
            rows, key=lambda r: (-(_num(r.get(period)) or 0.0), str(r.get("code"))))
        ranking[key] = {
            "count": len(rows),
            "median": round(statistics.median([_num(r.get(period)) for r in rows]), 2),
            "top": [{field: r.get(field) for field in
                     ("code", "name", "risk_level", period, "purchase_fee")}
                    for r in rows_sorted[:max(0, int(top_n))]],
        }
    return {
        "period": period,
        "period_label": PERIOD_LABELS.get(period, period),
        "types": dict(sorted(ranking.items(), key=lambda kv: -kv[1]["count"])),
        "data_as_of": loaded["meta"].get("perf_updated"),
    }


def find_product(code: str, data_dir: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """按 6 位代码取产品行。"""
    wanted = re.sub(r"\D", "", str(code)).zfill(6)[:6]
    loaded = load_products(data_dir)
    return _code_index(loaded["rows"]).get(wanted)


def detail(code: str, data_dir: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """单只基金详情：基础档案 + 各周期收益 + 同类分位与排名。"""
    loaded = load_products(data_dir)
    row = find_product(code, data_dir)
    if row is None:
        return None
    peers = _peer_pool(loaded["rows"], row.get("type"))

    periods: Dict[str, Any] = {}
    for field in PERF_PERIODS:
        value = _num(row.get(field))
        # v12.9 单遍取样 + 一次排序，排名/分位用二分：与原逐行双 _num +
        # 全样本扫描完全等价（rank=1+大于value的个数；分位=≤value占比），只省重复遍历
        values: List[float] = []
        for r in peers:
            v = _num(r.get(field))
            if v is not None:
                values.append(v)
        values.sort()
        n = len(values)
        rank = None
        percentile = None
        if value is not None and n:
            le = bisect_right(values, value)  # ≤ value 的样本数
            rank = 1 + (n - le)
            percentile = round(le / n * 100, 1)
        periods[field] = {
            "label": PERIOD_LABELS[field],
            "value": value,
            "peer_median": round(statistics.median(values), 2) if n else None,
            "peer_count": n,
            "percentile": percentile,
            "rank": rank,
        }

    return {
        "code": str(row.get("code", "")).zfill(6),
        "name": row.get("name", ""),
        "type": row.get("type", ""),
        "risk_level": row.get("risk_level"),
        "risk_label": RISK_LABELS.get(str(row.get("risk_level") or ""), ""),
        "nav": _num(row.get("nav")),
        "nav_date": row.get("nav_date"),
        "inception_date": row.get("inception_date"),
        "manager": row.get("manager"),
        "scale": row.get("scale"),
        "management_fee": row.get("management_fee"),
        "purchase_fee": row.get("purchase_fee"),
        "benchmark": row.get("benchmark"),
        "periods": periods,
        "peer_total": len(peers),
        "data_as_of": loaded["meta"].get("perf_updated"),
    }


def compare(codes: Sequence[str], periods: Optional[Sequence[str]] = None,
            data_dir: Optional[Path] = None) -> Dict[str, Any]:
    """多只基金逐周期对比，并标出每个周期的领先者。"""
    period_list = [p for p in (periods or ["perf_1m", "perf_3m", "perf_6m",
                                           "perf_1y", "perf_3y", "perf_ytd"])
                   if p in PERF_PERIODS]
    funds: List[Dict[str, Any]] = []
    for code in codes:
        row = find_product(code, data_dir)
        if row is None:
            funds.append({"code": re.sub(r"\D", "", str(code)).zfill(6),
                          "error": "未找到该基金"})
            continue
        item = {"code": str(row.get("code", "")).zfill(6), "name": row.get("name", ""),
                "type": row.get("type", ""), "risk_level": row.get("risk_level"),
                "nav": _num(row.get("nav")), "nav_date": row.get("nav_date"),
                "purchase_fee": row.get("purchase_fee")}
        for field in period_list:
            item[field] = _num(row.get(field))
        funds.append(item)

    leaders: Dict[str, Optional[str]] = {}
    for field in period_list:
        best_code, best_value = None, None
        for item in funds:
            value = item.get(field)
            if value is None:
                continue
            if best_value is None or value > best_value:
                best_code, best_value = item["code"], value
        leaders[field] = best_code

    return {"periods": {p: PERIOD_LABELS[p] for p in period_list},
            "funds": funds, "leaders": leaders}


# ==================== 文本输出 ====================

def _pct(value: Any) -> str:
    num = _num(value)
    return "—" if num is None else f"{num:+.2f}%"


def _fee(value: Any) -> str:
    num = _num(value)
    return "—" if num is None else f"{num:.2f}%"


def format_screen(result: Dict[str, Any]) -> str:
    """筛选结果的文本版（给 CLI 与 LLM 直接读）。"""
    stats = result.get("peer_stats") or {}
    lines = [f"产品筛选 · 命中 {result.get('matched', 0)} 只"
             f"（同类样本 {result.get('peer_count', 0)} 只，数据截至 {result.get('data_as_of') or '未知'}）"]
    if stats.get("count"):
        lines.append(f"同类{PERIOD_LABELS.get(result['filters']['sort_by'], '')}分布："
                     f"中位 {stats['median']:+.2f}% · 25%分位 {stats['p25']:+.2f}% · "
                     f"75%分位 {stats['p75']:+.2f}%")
    if not result.get("results"):
        lines.append("没有符合条件的基金。可放宽收益门槛、去掉费率/风险限制，或改用其它类型。")
        return "\n".join(lines)
    lines.append("排名  代码    名称                     类型            风险  近1年    近3年    今年来   申购费")
    for idx, item in enumerate(result["results"], 1):
        name = str(item.get("name") or "")[:22].ljust(22)
        ftype = str(item.get("type") or "")[:12].ljust(12)
        lines.append(f"{idx:>3}   {item.get('code')}  {name}  {ftype}  "
                     f"{item.get('risk_level') or '—':<4}  {_pct(item.get('perf_1y')):>8}  "
                     f"{_pct(item.get('perf_3y')):>8}  {_pct(item.get('perf_ytd')):>8}  "
                     f"{_fee(item.get('purchase_fee')):>7}")
    return "\n".join(lines)


def format_rank(result: Dict[str, Any]) -> str:
    """分类型排行榜的文本版。"""
    lines = [f"同类排行 · {result.get('period_label')}"
             f"（数据截至 {result.get('data_as_of') or '未知'}）"]
    if not result.get("types"):
        lines.append("没有可排行的数据。")
        return "\n".join(lines)
    for ftype, bucket in result["types"].items():
        lines.append(f"\n【{ftype}】样本 {bucket['count']} 只 · 同类中位 {bucket['median']:+.2f}%")
        for idx, item in enumerate(bucket["top"], 1):
            lines.append(f"  {idx}. {item.get('code')} {item.get('name')} "
                         f"{_pct(item.get(result.get('period')))}"
                         f"（{item.get('risk_level') or '—'}，申购费 {_fee(item.get('purchase_fee'))}）")
    return "\n".join(lines)


def format_detail(info: Dict[str, Any]) -> str:
    """单只基金详情的文本版。"""
    if not info:
        return "未找到该基金。"
    lines = [f"【{info['name']}】{info['code']}  {info.get('type') or '—'}"
             f"  {info.get('risk_level') or '—'} {info.get('risk_label') or ''}".rstrip()]
    head = []
    if info.get("nav") is not None:
        head.append(f"单位净值 {info['nav']:.4f}（{info.get('nav_date') or '—'}）")
    if info.get("manager"):
        head.append(f"经理 {info['manager']}")
    if info.get("scale"):
        head.append(f"规模 {info['scale']} 亿")
    if info.get("purchase_fee"):
        head.append(f"申购费 {info['purchase_fee']}")
    if head:
        lines.append("  " + " · ".join(head))
    lines.append(f"  同类样本 {info.get('peer_total', 0)} 只，数据截至 {info.get('data_as_of') or '未知'}")
    lines.append("  周期     收益        同类中位    同类排名   分位")
    for field, item in info["periods"].items():
        if item["value"] is None:
            continue
        rank = f"{item['rank']}/{item['peer_count']}" if item.get("rank") else "—"
        pct = f"{item['percentile']:.0f}%" if item.get("percentile") is not None else "—"
        lines.append(f"  {item['label']:<6} {_pct(item['value']):>9} "
                     f"{_pct(item['peer_median']):>10} {rank:>9} {pct:>7}")
    if all(item["value"] is None for item in info["periods"].values()):
        lines.append("  该基金暂无业绩数据（未进入全市场排行样本），不做收益排名。")
    return "\n".join(lines)


def format_compare(result: Dict[str, Any]) -> str:
    """多基金对比的文本版。"""
    funds = result.get("funds", [])
    if not funds:
        return "没有可对比的基金。"
    lines = ["基金对比"]
    for item in funds:
        if item.get("error"):
            lines.append(f"  {item['code']}  {item['error']}")
            continue
        lines.append(f"  {item['code']} {item['name']}（{item.get('type') or '—'}，"
                     f"{item.get('risk_level') or '—'}）")
    periods = result.get("periods", {})
    if not periods:
        return "\n".join(lines)
    lines.append("")
    lines.append("周期    " + "".join(f"{f['code']:>12}" for f in funds if not f.get("error")))
    for field, label in periods.items():
        row = f"{label:<6}" + "".join(f"{_pct(f.get(field)):>12}" for f in funds if not f.get("error"))
        leaders = result.get("leaders", {})
        if leaders.get(field):
            row += f"   领先 {leaders[field]}"
        lines.append(row)
    return "\n".join(lines)


# ==================== CLI ====================

def main(argv: Optional[List[str]] = None) -> int:
    """python -m fund_advisor products screen|rank|compare|detail"""
    parser = argparse.ArgumentParser(prog="fund_advisor products",
                                     description="产品筛选/排行/对比（v12.3，离线）")
    sub = parser.add_subparsers(dest="cmd")

    p = sub.add_parser("screen", help="按收益/费率/风险筛选")
    p.add_argument("--type", dest="fund_type", default="", help="类型前缀，如 股票 / 债券型 / 混合型-偏股")
    p.add_argument("--min-1y", type=float, default=None, help="近1年收益下限(%%)")
    p.add_argument("--min-3y", type=float, default=None, help="近3年收益下限(%%)")
    p.add_argument("--min-ytd", type=float, default=None, help="今年来收益下限(%%)")
    p.add_argument("--max-fee", type=float, default=None, help="申购费率上限(%%)")
    p.add_argument("--risk", default="", help="风险等级 R1-R5")
    p.add_argument("--keyword", default="", help="代码/名称/拼音关键词")
    p.add_argument("--sort", default="perf_1y", help="排序周期 perf_1m/3m/6m/1y/3y/ytd/since")
    p.add_argument("--asc", action="store_true", help="升序")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("rank", help="分类型排行")
    p.add_argument("--period", default="perf_1y")
    p.add_argument("--top", type=int, default=5)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("compare", help="多只基金对比")
    p.add_argument("codes", nargs="+")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("detail", help="单只基金详情")
    p.add_argument("code")
    p.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    if args.cmd == "screen":
        result = screen(fund_type=args.fund_type or None,
                        min_perf_1y=args.min_1y, min_perf_3y=args.min_3y,
                        min_perf_ytd=args.min_ytd, max_fee=args.max_fee,
                        risk_level=args.risk or None,
                        keyword=args.keyword or None,
                        sort_by=args.sort, descending=not args.asc,
                        limit=args.limit)
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json
              else format_screen(result))
    elif args.cmd == "rank":
        result = rank_by_type(period=args.period, top_n=args.top)
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json
              else format_rank(result))
    elif args.cmd == "compare":
        result = compare(args.codes)
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json
              else format_compare(result))
    elif args.cmd == "detail":
        info = detail(args.code)
        if info is None:
            print("未找到该基金。")
            return 1
        print(json.dumps(info, ensure_ascii=False, indent=2) if args.json
              else format_detail(info))
    else:
        parser.print_help()
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
