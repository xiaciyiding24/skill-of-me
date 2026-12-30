# -*- coding: utf-8 -*-
"""产品业绩数据采集与合并（v12.3）。

背景
----
产品目录 ``fund_products.json`` 长期只有 code/name/type/pinyin/update 五个可用列，
而 ``db_format._PRODUCT_COLS`` 里早就预留了 ``perf_1m ... perf_since / rating``，
却没有任何数据源去填。结果是"筛选高收益基金""同类排行""产品对比"这类能力
只能靠调用方临场现抓，离线问不出来。本模块用东方财富公开排行接口
(``rankhandler.aspx``) 一次性取到全市场开放式基金的净值、10 个周期收益与费率，
合并回产品目录。

数据源字段位置（25 列，按真实响应逐列核对过）
--------------------------------------------
0 代码 / 1 简称 / 2 拼音 / 3 净值日期 / 4 单位净值 / 5 累计净值 /
6 日增长率 / 7 近1周 / 8 近1月 / 9 近3月 / 10 近6月 / 11 近1年 /
12 近2年 / 13 近3年 / 14 今年来 / 15 成立来 / 16 成立日期 /
17-18 申购状态与区间收益 / 19 原申购费率 / 20 现申购费率 / 21-24 其他

设计要点
--------
- 拿不到数据时**不写盘**，如实返回 degraded；空值一律写 None，绝不填 0 冒充数据。
- 合并而非覆盖：产品目录已有的 name/type/manager 等档案列原样保留。
- ``risk_level`` 的历史值其实是"风险收益特征"长文（v10 档案采集写入），
  这里把长文搬到 ``risk_return_profile``，``risk_level`` 改为按类型的 R1-R5 等级。
- 写盘走"临时文件 + os.replace"并留一份 ``.bak``，中途失败不会留下半个 JSON。
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

_SCRIPTS = Path(__file__).resolve().parents[1]
_ROOT = _SCRIPTS.parent
for _p in (str(_ROOT), str(_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from fund_advisor_paths import DATA_DIR, load_json_data  # noqa: E402
from db_format import to_columnar  # noqa: E402

RANK_URL = "https://fund.eastmoney.com/data/rankhandler.aspx"
_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Referer": "https://fund.eastmoney.com/data/fundranking.html",
}

#: 采集列（追加在产品目录原有列之后）
METRIC_COLUMNS = [
    "risk_return_profile",
    "nav", "nav_date",
    "perf_1d", "perf_1w", "perf_1m", "perf_3m", "perf_6m",
    "perf_1y", "perf_2y", "perf_3y", "perf_ytd", "perf_since",
    "purchase_fee",
    "perf_source", "perf_updated",
]

#: 收益周期列（由短到长，供筛选器排序/展示复用）
PERF_PERIODS = ["perf_1d", "perf_1w", "perf_1m", "perf_3m", "perf_6m",
                "perf_1y", "perf_2y", "perf_3y", "perf_ytd", "perf_since"]

#: 周期列 → 中文标签
PERIOD_LABELS = {
    "perf_1d": "近1日", "perf_1w": "近1周", "perf_1m": "近1月",
    "perf_3m": "近3月", "perf_6m": "近6月", "perf_1y": "近1年",
    "perf_2y": "近2年", "perf_3y": "近3年", "perf_ytd": "今年来",
    "perf_since": "成立来",
}

#: 类型 → 标准化风险等级（前缀匹配，顺序敏感：先具体后笼统）
_RISK_BY_TYPE = [
    ("货币", "R1"),
    ("理财", "R2"),
    ("固收", "R2"),
    ("指数型-固收", "R2"),
    ("债券型-长债", "R2"),
    ("债券型-中短债", "R2"),
    ("债券型-纯债", "R2"),
    ("债券型-混合一级", "R3"),
    ("债券型-混合二级", "R3"),
    ("债券型-可转债", "R3"),
    ("混合型-偏债", "R3"),
    ("FOF-稳健", "R3"),
    ("混合型-灵活", "R4"),
    ("混合型-平衡", "R4"),
    ("混合型-偏股", "R4"),
    ("FOF", "R4"),
    ("QDII", "R4"),
    ("股票型", "R5"),
    ("指数型-股票", "R5"),
]

#: R 等级 → 中文说明
RISK_LABELS = {"R1": "低风险", "R2": "中低风险", "R3": "中风险",
               "R4": "中高风险", "R5": "高风险"}


def derive_risk_level(fund_type: Optional[str]) -> Optional[str]:
    """按产品类型推导标准化风险等级。

    类型缺失返回 None（不猜）；未知类型落到 R3。
    """
    t = (fund_type or "").strip()
    if not t:
        return None
    for prefix, level in _RISK_BY_TYPE:
        if t.startswith(prefix):
            return level
    return "R3"


def _to_float(value: Any) -> Optional[float]:
    """容错数值转换：空串/'-'/'--' 一律 None，不把缺失当 0。"""
    if value is None:
        return None
    text = str(value).strip().replace("%", "").replace(",", "")
    if text in ("", "-", "--", "---", "null", "None"):
        return None
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def parse_rank_row(raw: str) -> Optional[Dict[str, Any]]:
    """解析排行接口的一行（25 列），返回标准化指标字典。

    非法行（代码不是 6 位数字、列数不足）返回 None，由调用方跳过。
    """
    if not raw:
        return None
    parts = str(raw).split(",")
    if len(parts) < 17:
        return None
    code = parts[0].strip()
    if not re.fullmatch(r"\d{6}", code):
        return None
    row: Dict[str, Any] = {
        "code": code,
        "name": parts[1].strip(),
        "nav_date": parts[3].strip() or None,
        "nav": _to_float(parts[4]),
        "acc_nav": _to_float(parts[5]),
        "perf_1d": _to_float(parts[6]),
        "perf_1w": _to_float(parts[7]),
        "perf_1m": _to_float(parts[8]),
        "perf_3m": _to_float(parts[9]),
        "perf_6m": _to_float(parts[10]),
        "perf_1y": _to_float(parts[11]),
        "perf_2y": _to_float(parts[12]),
        "perf_3y": _to_float(parts[13]),
        "perf_ytd": _to_float(parts[14]),
        "perf_since": _to_float(parts[15]),
        "inception_date": parts[16].strip() or None,
        "purchase_fee": None,
    }
    # 费率列历史上有微调，按"百分号出现顺序"兜底：第 1 个原费率，第 2 个现费率
    fees = [p.strip() for p in parts[17:] if p.strip().endswith("%")]
    if len(fees) >= 2:
        row["purchase_fee"] = fees[1] or None
    elif fees:
        row["purchase_fee"] = fees[0] or None
    return row


def fetch_rank_page(page: int = 1, page_size: int = 2000,
                    timeout: int = 25) -> Tuple[List[str], Dict[str, Any]]:
    """抓取一页排行原始行，返回 (rows, page_meta)。

    page_meta 形如 ``{"all_records": 20678, "all_pages": 11}``。
    """
    today = datetime.now()
    try:
        start = today.replace(year=today.year - 1)
    except ValueError:  # 2/29 落到非闰年
        start = today.replace(year=today.year - 1, day=28)
    params = {
        "op": "ph", "dt": "kf", "ft": "all", "rs": "", "gs": "0",
        "sc": "1nzf", "st": "desc",
        "sd": start.strftime("%Y-%m-%d"), "ed": today.strftime("%Y-%m-%d"),
        "qdii": "", "tabSubtype": ",,,,,", "pi": str(page), "pn": str(page_size),
        "dx": "1", "v": f"{time.time():.6f}",
    }
    try:
        import requests  # type: ignore
        resp = requests.get(RANK_URL, params=params, headers=_HEADERS, timeout=timeout)
        resp.raise_for_status()
        text = resp.text
    except ImportError:  # pragma: no cover - 无 requests 时退回标准库
        from urllib.parse import urlencode
        from urllib.request import Request, urlopen
        req = Request(RANK_URL + "?" + urlencode(params), headers=_HEADERS)
        with urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8", errors="replace")

    match = re.search(r"datas:\[(.*?)\],allRecords:", text, re.S)
    if not match:
        raise ValueError(f"排行接口返回格式异常（第 {page} 页，{len(text)} 字节）")
    rows = json.loads("[" + match.group(1) + "]")
    all_records = re.search(r"allRecords:(\d+)", text)
    all_pages = re.search(r"allPages:(\d+)", text)
    return rows, {
        "all_records": int(all_records.group(1)) if all_records else len(rows),
        "all_pages": int(all_pages.group(1)) if all_pages else 1,
    }


def fetch_all(page_size: int = 2000, max_pages: Optional[int] = None,
              sleep_seconds: float = 0.4, retries: int = 3,
              verbose: bool = False) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """翻页抓取全量排行：逐页重试 + 指数退避，单页最终失败只记录不中断。

    返回 (按代码去重后的指标列表, fetch_meta)。
    """
    parsed: Dict[str, Dict[str, Any]] = {}
    first_rows, meta = fetch_rank_page(1, page_size)
    pages = meta.get("all_pages") or 1
    if max_pages:
        pages = min(pages, max_pages)
    errors: List[str] = []

    def _consume(rows: Iterable[str]) -> None:
        for raw in rows:
            item = parse_rank_row(raw)
            if item:
                parsed[item["code"]] = item

    _consume(first_rows)
    for page in range(2, pages + 1):
        time.sleep(max(0.0, sleep_seconds))
        for attempt in range(1, retries + 1):
            try:
                rows, _ = fetch_rank_page(page, page_size)
                _consume(rows)
                break
            except Exception as exc:  # 网络抖动：退避后重试
                if attempt >= retries:
                    errors.append(f"page {page}: {str(exc)[:120]}")
                else:
                    time.sleep(sleep_seconds * (2 ** attempt))
        if verbose:
            print(f"  page {page}/{pages} 累计 {len(parsed)} 只", file=sys.stderr)

    return list(parsed.values()), {
        "pages_fetched": pages - len(errors),
        "pages_failed": len(errors),
        "errors": errors[:5],
        "all_records": meta.get("all_records"),
    }


def _atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
    """原子写盘：临时文件 + os.replace。

    形态交给 :func:`fund_advisor_paths.write_json_data` 判定——分发版把产品表存成
    文本信封（9 MB 明文 → 1.5 MB，否则一次刷新就把整包撑回 17 MB 越过上限），
    写入侧不跟着走就会把明文落回去。信封态下不留明文也不留 .bak：原子性靠的是
    tmp + os.replace，两份 9 MB 的副本会把压下去的体积又顶回去。
    """
    from fund_advisor_paths import write_json_data

    bak = path.with_name(path.name + ".bak")
    write_json_data(path, payload, pack=None, indent=None)
    bak.unlink(missing_ok=True)


def merge_into_products(metrics: List[Dict[str, Any]], data_dir: Optional[Path] = None,
                        dry_run: bool = False) -> Dict[str, Any]:
    """把业绩指标合并进 fund_products.json（保留原有全部列与行数）。"""
    data_dir = Path(data_dir or DATA_DIR)
    path = data_dir / "fund_products.json"
    products = load_json_data(str(path), use_cache=False)
    rows: List[Dict[str, Any]] = products.get("items", [])
    meta: Dict[str, Any] = products.get("meta", {}) or {}
    if not rows:
        return {"status": "failed", "error": "产品目录为空或无法解码", "written": False}

    by_code = {m["code"]: m for m in metrics if m.get("code")}
    today = datetime.now().strftime("%Y-%m-%d")
    original_count = len(rows)

    # 列顺序：沿用原文件列序（解码时 dict 保持列序），再补齐缺失指标列
    columns: List[str] = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    for col in METRIC_COLUMNS:
        if col not in columns:
            columns.append(col)

    hit = 0
    for row in rows:
        code = str(row.get("code", "")).zfill(6)
        # 历史 risk_level 实为"风险收益特征"长文 → 迁移到独立列
        legacy = row.get("risk_level")
        if legacy and not re.fullmatch(r"R[1-5]", str(legacy).strip()):
            if not row.get("risk_return_profile"):
                row["risk_return_profile"] = legacy
            row["risk_level"] = None
        derived = derive_risk_level(row.get("type"))
        if derived:
            row["risk_level"] = derived

        metric = by_code.get(code)
        if not metric:
            continue
        hit += 1
        for col in ("nav", "nav_date", "perf_1d", "perf_1w", "perf_1m", "perf_3m",
                    "perf_6m", "perf_1y", "perf_2y", "perf_3y", "perf_ytd",
                    "perf_since", "purchase_fee"):
            row[col] = metric.get(col)
        if not row.get("inception_date") and metric.get("inception_date"):
            row["inception_date"] = metric["inception_date"]
        row["perf_source"] = "eastmoney-rankhandler"
        row["perf_updated"] = today

    new_meta = dict(meta)
    new_meta.update({
        "type": "products",
        "updated": today,
        "count": len(rows),
        "columns": columns,
        "perf_source": "eastmoney-rankhandler",
        "perf_updated": today,
        "perf_count": hit,
        "perf_coverage_pct": round(hit / len(rows) * 100, 2) if rows else 0.0,
    })

    summary: Dict[str, Any] = {
        "status": "ok" if hit else "degraded",
        "products": len(rows),
        "matched": hit,
        "coverage_pct": new_meta["perf_coverage_pct"],
        "columns": len(columns),
        "dry_run": dry_run,
        "path": str(path),
        "written": False,
    }
    if dry_run or not hit:
        return summary

    # 写前自检：行数不能变、每行必须有 code
    if len(rows) != original_count or any(not r.get("code") for r in rows):
        summary.update({"status": "failed", "error": "合并后行数/主键校验失败，已放弃写盘"})
        return summary

    _atomic_write_json(path, to_columnar(rows, columns, new_meta))
    summary["written"] = True
    from fund_advisor_paths import _disk_form_is_packed
    summary["stored_as"] = "json.envelope" if _disk_form_is_packed(path) else "json"
    return summary


def coverage_report(data_dir: Optional[Path] = None) -> Dict[str, Any]:
    """统计业绩列覆盖率（不联网），供 ``--check`` 与质量审计使用。"""
    data_dir = Path(data_dir or DATA_DIR)
    products = load_json_data(str(data_dir / "fund_products.json"), use_cache=False)
    rows = products.get("items", [])
    total = len(rows)

    def _has(row: Dict[str, Any], col: str) -> bool:
        return row.get(col) not in (None, "", "-")

    by_type: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        bucket = str(row.get("type") or "未分类").split("-")[0]
        agg = by_type.setdefault(bucket, {"count": 0, "perf_1y": 0, "nav": 0})
        agg["count"] += 1
        if _has(row, "perf_1y"):
            agg["perf_1y"] += 1
        if _has(row, "nav"):
            agg["nav"] += 1
    for agg in by_type.values():
        agg["perf_1y_pct"] = (round(agg["perf_1y"] / agg["count"] * 100, 1)
                              if agg["count"] else 0.0)

    with_perf_1y = sum(1 for r in rows if _has(r, "perf_1y"))
    return {
        "products": total,
        "with_nav": sum(1 for r in rows if _has(r, "nav")),
        "with_perf_1y": with_perf_1y,
        "with_risk_level": sum(1 for r in rows
                               if re.fullmatch(r"R[1-5]", str(r.get("risk_level") or ""))),
        "coverage_perf_1y_pct": round(with_perf_1y / total * 100, 2) if total else 0.0,
        "by_type": dict(sorted(by_type.items(), key=lambda kv: -kv[1]["count"])),
        "perf_updated": (products.get("meta", {}) or {}).get("perf_updated"),
    }


def refresh(page_size: int = 2000, max_pages: Optional[int] = None,
            dry_run: bool = False, verbose: bool = False) -> Dict[str, Any]:
    """抓取 → 合并 → 回写；抓取失败不破坏现有数据。"""
    started = time.time()
    try:
        metrics, fetch_meta = fetch_all(page_size=page_size, max_pages=max_pages,
                                        verbose=verbose)
    except Exception as exc:
        return {"status": "failed", "error": f"抓取失败: {str(exc)[:200]}",
                "written": False, "elapsed_s": round(time.time() - started, 1)}
    if not metrics:
        return {"status": "failed", "error": "抓取结果为空，未写盘", "written": False,
                "elapsed_s": round(time.time() - started, 1)}
    merged = merge_into_products(metrics, dry_run=dry_run)
    merged.update({"fetch": fetch_meta, "elapsed_s": round(time.time() - started, 1)})
    return merged


def main(argv: Optional[List[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="产品业绩数据采集/合并 (v12.3)")
    parser.add_argument("--check", action="store_true", help="只统计当前覆盖率，不联网")
    parser.add_argument("--dry-run", action="store_true", help="抓取并合并但不写盘")
    parser.add_argument("--pages", type=int, default=None, help="最多抓取页数（调试用）")
    parser.add_argument("--page-size", type=int, default=2000, help="每页条数")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出")
    parser.add_argument("--verbose", action="store_true", help="打印翻页进度")
    args = parser.parse_args(argv)

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    result = coverage_report() if args.check else refresh(
        page_size=args.page_size, max_pages=args.pages,
        dry_run=args.dry_run, verbose=args.verbose)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.check:
        return 0
    return 0 if result.get("status") in ("ok", "degraded") else 1


if __name__ == "__main__":
    raise SystemExit(main())
