# -*- coding: utf-8 -*-
"""统一基金投顾分析编排层 (v12.8)

把项目里分散的四大能力编排成一条贯通的数据链：

1. 基金分析 ``analyze_fund``
   基本信息(product_screener) + 业绩表现(perf_*) + 风险指标(perf_metrics)。
2. 组合分析 ``analyze_portfolio``
   收益 / 波动 / 回撤 / 相关性矩阵 + 持仓穿透(portfolio_xray)。
3. 资产配置 ``allocate``
   SAA / 下滑曲线 / 核心卫星 + 风险平价与均值方差优化接线 + 适当性校验。
4. 智能投顾 ``advise``
   归一化"用户风险偏好 + 目标" -> 配置 -> 组合现状 -> 建议，消费前面各模块输出。

一键端到端 ``full_advisory`` 把 1→2→3→4 串起来；各函数既能独立用，也能协同用。
v12.8 补齐"最后一公里"：业绩行带同类中位/排名/样本量（对齐 SKILL 能力边界承诺）、
组合文本报告的穿透行不再裸打列表、``format_allocation_report``/``format_full_report``
让 allocate/full 的文本模式露出全链而非只有 SAA JSON 或最后一段建议、
CLI ``--goal`` 与 MCP ``goal_json`` 把金额型目标真正接进 advise/full。

设计原则（与项目现有风格一致）：
- 纯标准库、离线、只读 ``data/``，不联网、不写业务数据；
- 诚实降级：无净值序列时风险指标/相关性给出 ``degraded`` 标记与近似口径，
  绝不用 0 冒充缺失、不编造精确夏普；
- 统一口径：风险词表（五档 + 中英别名 + C1-C5）与持仓结构（code/fund_code、
  权重百分数/小数）在本层归一，下游模块不再各自猜测。
"""
from __future__ import annotations

import sys
import math
import statistics
from pathlib import Path
from datetime import datetime, date, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

_SCRIPTS = Path(__file__).resolve().parents[1]
_ROOT = _SCRIPTS.parent
for _p in (str(_ROOT), str(_SCRIPTS), str(_SCRIPTS / "data_collection")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from fund_advisor_paths import DATA_DIR, load_json_data  # noqa: E402
from analysis import perf_metrics as pm  # noqa: E402
from analysis import product_screener as ps  # noqa: E402
from analysis import portfolio_xray as px  # noqa: E402
from analysis import asset_allocator as aa  # noqa: E402
from analysis import goal_tracker as gt  # noqa: E402

__all__ = [
    "normalize_risk_level", "normalize_holdings", "correlation_matrix",
    "analyze_fund", "analyze_portfolio", "allocate", "advise", "full_advisory",
    "format_fund_report", "format_portfolio_report", "format_advice",
    "format_allocation_report", "format_full_report",
]

VERSION = "12.9.1"
# 显式权重已占满 100% 又混入"仅金额"行时，权重无法反推金额占比，按此比例预留
MIXED_AMOUNT_RESERVE = 15.0
DISCLAIMER = ("⚠️ 本工具为量化模型辅助研究输出，不构成投资建议；"
              "基金有风险，投资须谨慎，请结合自身情况独立决策。")


def _finite_number(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def _clean_nav_series(series: Optional[Sequence[float]]) -> List[float]:
    """保留有限正净值；非法值跳过，避免异常传播到指标层。"""
    out: List[float] = []
    for value in (series or []):
        if value is None or isinstance(value, bool):
            continue
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(number) and number > 0:
            out.append(number)
    return out

# ── 统一口径：风险词表 ──────────────────────────────────────────
RISK_LEVELS = aa.RISK_LEVELS  # 保守/稳健/平衡/成长/进取（五档，唯一事实源）
# v12.8 起统一词表下沉到 asset_allocator 作为唯一事实源，hub 保持 re-export
# 兼容（v12.7 的调用方与测试不受影响）；dca_planner / fund_quant_analyzer /
# portfolio_recommender_v2 也从这里取，不再各自维护旧词表。
normalize_risk_level = aa.normalize_risk_level


# ── 统一口径：持仓结构 ──────────────────────────────────────────
def _code_of(row: Dict) -> str:
    raw = row.get("code", row.get("fund_code", row.get("fundCode", "")))
    digits = "".join(ch for ch in str(raw) if ch.isdigit())
    return digits.zfill(6)[:6] if digits else ""


def normalize_holdings(holdings: Optional[Sequence[Dict]], data_dir=None) -> List[Dict]:
    """统一持仓结构 -> ``[{code, name, weight, amount}]``（weight 为 0-100 百分数）。

    兼容 code/fund_code、weight(0-100 或 0-1)、amount。无显式权重时按
    amount 占比，再退化为等权；有权重但未归一时按比例放大到 100%。
    显式权重与"仅金额"行混用时，先按权重缺口（100 - 已知权重）补给金额行，
    权重已占满 100% 才退回 ``MIXED_AMOUNT_RESERVE`` 的约定预留。
    非有限数值与布尔值不参与计算；重复代码合并，避免相关性矩阵键冲突。
    """
    rows: List[Dict] = []
    for h in (holdings or []):
        if not isinstance(h, dict):
            continue
        code = _code_of(h)
        if not code:
            continue
        w = h.get("weight", h.get("weight_pct"))
        had_weight = "weight" in h or "weight_pct" in h
        weight: Optional[float] = None
        if _finite_number(w) and w > 0:
            weight = float(w) * 100.0 if w <= 1.0 else float(w)
        raw_amount = h.get("amount")
        had_amount = "amount" in h
        amount = (float(raw_amount)
                  if _finite_number(raw_amount) and raw_amount > 0 else None)
        # 显式提供但非法的权重/金额不参与计算；两者都非法的记录直接跳过。
        # 完全未提供权重与金额的 code-only 记录仍保留，沿用旧的等权兜底。
        if weight is None and amount is None and (had_weight or had_amount):
            continue
        rows.append({"code": code, "name": str(h.get("name", h.get("fund_name", "")) or ""),
                     "weight": weight, "amount": amount})
    if not rows:
        return []
    known = sum(r["weight"] for r in rows if r["weight"] is not None)
    if known <= 0:
        amt_rows = [r for r in rows if r["amount"] is not None]
        if len(amt_rows) == len(rows):
            tot = sum(r["amount"] for r in rows)
            for r in rows:
                r["weight"] = round(r["amount"] / tot * 100.0, 4)
        else:
            share = 100.0 / len(rows)
            for r in rows:
                r["weight"] = round(share, 4)
    else:
        missing = [r for r in rows if r["weight"] is None]
        if missing:
            # 显式权重 + 仅有金额者混合：权重未占满 100% 时，缺口按金额/等权补给缺失行
            remaining = round(100.0 - known, 4)
            if remaining <= 0:
                # 权重已 ≥100%，无法从权重反推金额行占比，按约定预留
                remaining = MIXED_AMOUNT_RESERVE
                for r in rows:
                    if r["weight"] is not None:
                        r["weight"] = round(r["weight"] / known * (100.0 - remaining), 4)
            miss_amt_rows = [r for r in missing if r["amount"] is not None]
            miss_no_amt = [r for r in missing if r["amount"] is None]
            if miss_amt_rows:
                # 先给无金额的缺失行保留等权份额，剩余再按金额比例分配，
                # 避免“金额行拿满剩余 + 无金额行再等分”导致总权重超过 100%。
                no_amt_share = remaining / len(missing) if miss_no_amt else 0.0
                for r in miss_no_amt:
                    r["weight"] = round(no_amt_share, 4)
                amount_pool = remaining - no_amt_share * len(miss_no_amt)
                total_amount = sum(r["amount"] for r in miss_amt_rows)
                for r in miss_amt_rows:
                    r["weight"] = round(amount_pool * r["amount"] / total_amount, 4)
            else:
                for r in missing:
                    r["weight"] = round(remaining / len(missing), 4)
        else:
            for r in rows:
                r["weight"] = round(r["weight"] / known * 100.0, 4)

    merged: Dict[str, Dict] = {}
    for row in rows:
        current = merged.get(row["code"])
        if current is None:
            merged[row["code"]] = row
            continue
        current["weight"] = round(current["weight"] + row["weight"], 4)
        if row["amount"] is not None:
            current["amount"] = round((current["amount"] or 0.0) + row["amount"], 4)
        if not current["name"] and row["name"]:
            current["name"] = row["name"]
    rows = list(merged.values())
    diff = round(100.0 - sum(r["weight"] for r in rows), 4)
    if abs(diff) > 1e-6:
        max(rows, key=lambda r: r["weight"])["weight"] = round(
            max(rows, key=lambda r: r["weight"])["weight"] + diff, 4)
    return rows


# ── 相关性：有净值用 Pearson，无净值按基金类型近似 ────────────────
def _asset_class(row: Dict) -> str:
    text = " ".join(str(row.get(k, "")) for k in ("type", "name", "fund_name")).lower()
    for key in ("货币", "短债", "现金"):
        if key in text:
            return "货基/短债"
    if "债券" in text or "纯债" in text:
        return "纯债"
    if "固收" in text:
        return "固收+"
    if "qdii" in text or "海外" in text or "纳斯达克" in text:
        return "海外/另类"
    if "黄金" in text or "商品" in text:
        return "海外/另类"
    if "股票" in text or "指数" in text or "etf" in text:
        return "股基"
    if "混合" in text:
        return "混合"
    return "其他"


def _prior_corr(a: str, b: str) -> float:
    if a == b:
        return 0.85 if a in ("股基", "混合") else (0.7 if a in ("固收+", "纯债") else 0.2)
    if "货基" in a or "货基" in b:
        return 0.02
    pair = frozenset((a, b))
    table = {
        frozenset(("股基", "混合")): 0.78,
        frozenset(("股基", "固收+")): 0.35,
        frozenset(("股基", "纯债")): 0.08,
        frozenset(("股基", "海外/另类")): 0.55,
        frozenset(("混合", "固收+")): 0.45,
        frozenset(("混合", "纯债")): 0.12,
        frozenset(("纯债", "固收+")): 0.55,
        frozenset(("纯债", "海外/另类")): 0.08,
    }
    return table.get(pair, 0.30)


def _to_returns(nav: Sequence[float]) -> List[float]:
    vals = _clean_nav_series(nav)
    return [vals[i] / vals[i - 1] - 1.0 for i in range(1, len(vals))] if len(vals) >= 2 else []


def _pearson(x: Sequence[float], y: Sequence[float]) -> Optional[float]:
    n = min(len(x), len(y))
    if n < 3:
        return None
    xs, ys = list(x[:n]), list(y[:n])
    if not all(math.isfinite(v) for v in xs + ys):
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    cov = sum((xs[i] - mx) * (ys[i] - my) for i in range(n))
    vx = sum((v - mx) ** 2 for v in xs)
    vy = sum((v - my) ** 2 for v in ys)
    if vx <= 1e-15 or vy <= 1e-15:
        return None
    return max(-1.0, min(1.0, cov / math.sqrt(vx * vy)))


def correlation_matrix(holdings: Sequence[Dict],
                       nav_map: Optional[Dict[str, Sequence[float]]] = None,
                       data_dir=None) -> Dict[str, Any]:
    """组合收益相关性矩阵。

    ``nav_map`` 为 ``{code: [净值序列]}``；有序列时用 Pearson 精确计算，
    否则按资产类别先验估计（比"一律 0.5"更有信息量），两种口径都如实标注。
    """
    rows = normalize_holdings(holdings, data_dir=data_dir)
    # 降级相关性依赖基金类型：原始持仓常只给 code，按 code 回查产品库补齐 type
    for r in rows:
        if _asset_class(r) == "其他":
            prod = ps.find_product(r["code"], data_dir=data_dir) or {}
            r["type"] = prod.get("type", "")
            if not r.get("name"):
                r["name"] = prod.get("name", "")
    codes = [r["code"] for r in rows]
    labels = [r.get("name") or r["code"] for r in rows]
    n = len(codes)
    if n == 0:
        return {"degraded": True, "note": "未提供持仓", "matrix": [], "codes": []}
    nav_map = nav_map or {}
    rets: Dict[str, List[float]] = {}
    for c in codes:
        seq = nav_map.get(c) or nav_map.get(str(c))
        r = _to_returns(seq) if seq else []
        if len(r) >= 3:
            rets[c] = r
    method = "pearson" if len(rets) >= 2 else "asset_class_prior"
    matrix: List[List[Optional[float]]] = [[1.0 if i == j else None for j in range(n)]
                                           for i in range(n)]
    high: List[Dict] = []
    for i in range(n):
        for j in range(i + 1, n):
            ci, cj = codes[i], codes[j]
            if ci in rets and cj in rets:
                v = _pearson(rets[ci], rets[cj])
            else:
                v = None
            if v is None:
                v = round(_prior_corr(_asset_class(rows[i]), _asset_class(rows[j])), 3)
            matrix[i][j] = matrix[j][i] = v
            if v >= 0.85:
                high.append({"a": labels[i], "b": labels[j], "corr": v})
    upper = [matrix[i][j] for i in range(n) for j in range(i + 1, n)
             if matrix[i][j] is not None]
    avg = round(sum(upper) / len(upper), 3) if upper else None
    return {
        "degraded": method == "asset_class_prior",
        "method": method,
        "codes": codes,
        "labels": labels,
        "matrix": matrix,
        "average_correlation": avg,
        "high_corr_pairs": high,
        "diversification_ratio": round(1 - avg, 3) if avg is not None else None,
        "note": ("基于净值序列的 Pearson 相关性"
                 if method == "pearson" else
                 "缺少多只基金净值序列，相关性按资产类别先验估计（非实测），仅供分散化粗判"),
    }


def _data_asof(data_dir=None) -> str:
    try:
        # v12.9 只取 meta 不该每次全量解码产品大表：默认库走 LRU（mtime 失效），
        # 显式目录（测试/多实例）保持绕过缓存。
        meta = load_json_data(str(Path(data_dir or DATA_DIR) / "fund_products.json"),
                              use_cache=data_dir is None).get("meta", {})
        return str(meta.get("perf_updated") or meta.get("updated") or "")
    except Exception:
        return ""


# ── 功能 1：基金分析（基本信息 + 业绩表现 + 风险指标）────────────
def analyze_fund(code: str, nav_series: Optional[Sequence[float]] = None,
                 data_dir=None) -> Dict[str, Any]:
    """单基金三维度完整分析。

    ``nav_series`` 为净值时间序列时给出精确风险指标（夏普/索提诺/回撤/卡玛）；
    未提供时基于产品库的区间收益 + R1-R5 风险等级诚实降级，不编造精确数值。
    """
    info = ps.detail(str(code), data_dir=data_dir)
    if info is None:
        return {"degraded": True, "code": str(code),
                "note": "未找到该产品记录", "asof": _data_asof(data_dir)}
    perf = info.get("periods", {})
    result: Dict[str, Any] = {
        "code": info["code"], "name": info["name"], "type": info["type"],
        "basic": {
            "risk_level": info.get("risk_level"), "risk_label": info.get("risk_label"),
            "nav": info.get("nav"), "nav_date": info.get("nav_date"),
        },
        "performance": {
            k: {"label": v.get("label"), "value": v.get("value"),
                "peer_median": v.get("peer_median"), "peer_count": v.get("peer_count"),
                "rank": v.get("rank"), "percentile": v.get("percentile")}
            for k, v in perf.items()
        },
        "asof": _data_asof(data_dir),
        "disclaimer": DISCLAIMER,
    }
    raw_navs = list(nav_series or [])
    navs = _clean_nav_series(raw_navs)
    nav_invalid = len(navs) != len(raw_navs)
    if len(navs) >= 2:
        result["risk_metrics"] = pm.compute_all_metrics(navs)
        result["risk_metrics_source"] = "nav_series"
        result["degraded"] = nav_invalid
        if nav_invalid:
            result["warnings"] = ["净值序列含非法值，已跳过；指标基于清洗后的样本"]
    else:
        vals = [v["value"] for v in perf.values() if v.get("value") is not None]
        result["risk_metrics"] = {
            "degraded": True,
            "note": ("未提供净值序列，无法精确计算夏普/索提诺/最大回撤/卡玛；"
                     "以下为基于已披露区间收益与风险等级的定性描述"),
            "risk_level": info.get("risk_level"),
            "risk_label": info.get("risk_label"),
            "positive_periods": sum(1 for v in vals if v > 0),
            "total_periods": len(vals),
            "best_period": max(vals) if vals else None,
            "worst_period": min(vals) if vals else None,
            "period_spread": round(max(vals) - min(vals), 2) if vals else None,
        }
        result["risk_metrics_source"] = "period_returns_proxy"
        result["degraded"] = True
    return result


def format_fund_report(result: Dict) -> str:
    if result.get("degraded") and "未找到" in str(result.get("note", "")):
        return f"未找到基金 {result.get('code')} 的产品记录。"
    b = result["basic"]
    lines = [f"【基金分析】{result['name']}（{result['code']}）",
             f"类型 {result['type']} | 风险 {b.get('risk_level')} {b.get('risk_label', '')}",
             f"最新净值 {b.get('nav')}（{b.get('nav_date') or '—'}）"]
    lines.append("业绩表现（区间收益 / 同类中位 / 同类排名 / 分位；分位越大越好）：")
    for k, v in result["performance"].items():
        if v.get("value") is None:
            continue
        med = f"{v['peer_median']}%" if v.get("peer_median") is not None else "—"
        rank = (f"{v['rank']}/{v['peer_count']}"
                if v.get("rank") is not None and v.get("peer_count") else "—")
        pct = f"{v['percentile']:.0f}%" if v.get("percentile") is not None else "—"
        lines.append(f"  · {v['label']}: {v['value']}% | 中位 {med} | 排名 {rank} | 分位 {pct}")
    rm = result.get("risk_metrics", {})
    if rm.get("degraded"):
        lines.append(f"风险指标：{rm.get('note')}")
        lines.append(f"  风险等级 {rm.get('risk_level')}；区间最好 {rm.get('best_period')}% / "
                     f"最差 {rm.get('worst_period')}%")
    else:
        lines.append("风险指标（基于净值序列）：")
        lines.append(f"  年化收益 {rm.get('annualized')}% | 年化波动 {rm.get('volatility')}% | "
                     f"夏普 {rm.get('sharpe')} | 索提诺 {rm.get('sortino')}")
        lines.append(f"  最大回撤 {rm.get('max_drawdown')}% | 卡玛 {rm.get('calmar')}")
    lines.append(f"数据截至 {result.get('asof') or '未知'}")
    lines.append(result["disclaimer"])
    return "\n".join(lines)


# ── 功能 2：组合分析（收益/波动/回撤/相关性 + 穿透）───────────────
def analyze_portfolio(holdings: Sequence[Dict],
                      nav_map: Optional[Dict[str, Sequence[float]]] = None,
                      benchmark_nav: Optional[Sequence[float]] = None,
                      data_dir=None) -> Dict[str, Any]:
    """组合多维度评估：收益 + 波动 + 回撤 + 相关性 + 持仓穿透。

    ``nav_map`` 提供各基金净值序列时可合成组合净值，给出精确指标与相关性；
    否则用产品库区间收益做收益近似，波动/回撤/相关性标注降级口径。
    """
    rows = normalize_holdings(holdings, data_dir)
    result: Dict[str, Any] = {
        "holdings": rows, "asof": _data_asof(data_dir), "disclaimer": DISCLAIMER,
    }
    if not rows:
        result.update({"degraded": True, "note": "未提供有效持仓", "warnings": []})
        return result

    # 相关性（有 nav_map 走精确 Pearson，否则资产类别先验）
    result["correlation"] = correlation_matrix(rows, nav_map, data_dir=data_dir)

    # 收益/波动/回撤：优先合成组合净值序列
    nav_map = nav_map or {}
    raw_aligned = [nav_map.get(r["code"]) or nav_map.get(str(r["code"])) for r in rows]
    aligned = [_clean_nav_series(seq) for seq in raw_aligned]
    nav_invalid = any(len(raw or []) != len(clean)
                      for raw, clean in zip(raw_aligned, aligned))
    raw_benchmark = list(benchmark_nav) if benchmark_nav else []
    clean_benchmark = _clean_nav_series(raw_benchmark) if raw_benchmark else None
    if raw_benchmark and len(clean_benchmark or []) != len(raw_benchmark):
        nav_invalid = True
    if all(aligned):
        min_len = min(len(s) for s in aligned)
        if min_len >= 2:
            weights = [r["weight"] / 100.0 for r in rows]
            port_nav = [sum(weights[i] * (aligned[i][t] / aligned[i][0])
                            for i in range(len(rows))) for t in range(min_len)]
            metrics = pm.compute_all_metrics(port_nav, clean_benchmark)
            result["metrics"] = metrics
            result["metrics_source"] = "synthesized_nav"
            result["degraded"] = nav_invalid
            if nav_invalid:
                result["warnings"] = ["部分净值或基准数据非法，已跳过；指标基于清洗后的样本"]
        else:
            result.update({"metrics": None, "degraded": True,
                           "note": "净值序列不足 2 点，跳过指标计算"})
    else:
        # 降级：用各基金近1年区间收益按权重近似组合近1年收益
        perf: Dict[str, Optional[float]] = {}
        for r in rows:
            p = ps.find_product(r["code"], data_dir) or {}
            v = ps._num(p.get("perf_1y"))
            perf[r["code"]] = v
        covered = [r for r in rows if perf.get(r["code"]) is not None]
        if covered:
            cov_w = sum(r["weight"] for r in covered)
            approx = sum(r["weight"] * perf[r["code"]] for r in covered) / cov_w
            result["metrics"] = {
                "degraded": True,
                "approx_1y_return": round(approx, 2),
                "coverage_pct": round(cov_w, 1),
                "note": ("未提供净值序列，仅用近1年区间收益按权重近似组合收益；"
                         "年化波动/夏普/回撤等指标需提供 nav_map 后计算"),
            }
        else:
            result["metrics"] = {"degraded": True, "approx_1y_return": None,
                                 "note": "持仓基金均无业绩数据，无法给出收益估计"}
        result["metrics_source"] = "period_returns_proxy"
        result["degraded"] = True

    # 持仓穿透（X 光）：复用现有引擎，统一 code/weight 口径
    try:
        xr = px.xray_portfolio([{"code": r["code"], "weight": r["weight"]} for r in rows],
                               data_dir=data_dir)
        result["penetration"] = xr
    except Exception as exc:  # pragma: no cover - 穿透为增强维度，失败不影响主指标
        result["penetration"] = {"degraded": True, "note": f"穿透分析不可用: {exc}"}
    return result


def format_portfolio_report(result: Dict) -> str:
    lines = ["【组合分析】"]
    lines.append("持仓：" + "、".join(
        f"{r.get('name') or r['code']}({r['code']}) {r['weight']:.1f}%"
        for r in result.get("holdings", [])) or "（空）")
    m = result.get("metrics") or {}
    if m.get("degraded"):
        lines.append(f"收益：{m.get('note', '数据不足')}")
        if m.get("approx_1y_return") is not None:
            lines.append(f"  近1年收益（近似）约 {m['approx_1y_return']}%"
                         f"（覆盖权重 {m.get('coverage_pct')}%）")
    else:
        lines.append(f"收益：区间 {m.get('total_return')}% / 年化 {m.get('annualized')}%")
        lines.append(f"风险：年化波动 {m.get('volatility')}% | 最大回撤 {m.get('max_drawdown')}% | "
                     f"夏普 {m.get('sharpe')} | 索提诺 {m.get('sortino')}")
        if m.get("information_ratio") is not None:
            lines.append(f"相对基准：超额 {m.get('excess_return')}% | IR {m.get('information_ratio')} | "
                         f"Beta {m.get('beta')} | Alpha {m.get('alpha')}%")
    c = result.get("correlation", {})
    lines.append(f"相关性：{c.get('note', '—')}")
    if c.get("average_correlation") is not None:
        lines.append(f"  平均相关 {c['average_correlation']} / 分散比率 {c.get('diversification_ratio')}"
                     f" | 高相关对 {len(c.get('high_corr_pairs', []))}")
    xr = result.get("penetration", {})
    if xr and not xr.get("degraded"):
        matched = xr.get("matched_funds") or []
        unmatched = xr.get("unmatched") or []
        div = xr.get("diversification") or {}
        seg = f"穿透：识别 {len(matched)} 只"
        if unmatched:
            seg += f"（未匹配 {len(unmatched)} 只: {','.join(str(u) for u in unmatched[:5])}）"
        if isinstance(div, dict) and div.get("score") is not None:
            seg += f"；多样化评分 {div['score']}/100（{div.get('level', '')}）"
        seg += "；集中度/重叠度见结构化输出"
        lines.append(seg)
    lines.append(f"数据截至 {result.get('asof') or '未知'}")
    lines.append(result["disclaimer"])
    return "\n".join(lines)


# ── 功能 3：资产配置（SAA + 优化接线 + 适当性）───────────────────
def allocate(amount: float, answers: Optional[List[int]] = None,
             risk_level: str = "", horizon_years: float = 3.0, goal: str = "",
             funds: Optional[List[Dict]] = None,
             optimize: str = "", vols: Optional[List[float]] = None,
             corr: Optional[List[List[float]]] = None,
             expected_returns: Optional[List[float]] = None,
             market_view: Optional[Dict] = None, apply_tilt: bool = False,
             data_dir=None) -> Dict[str, Any]:
    """资产配置方案：规则 SAA + 可选优化 + 适当性。

    ``risk_level`` 经统一词表归一；``optimize`` 取 ``equal_risk`` /
    ``risk_parity`` / ``mean_variance`` 时，把项目里原本"孤立"的优化器接入，
    输出 ``optimization`` 字段（含优化权重与说明）。优化所需参数缺失、维度不一致
    或数值非法时明确降级，不假装已优化。
    """
    if not _finite_number(amount) or amount < 0:
        return {"error": "amount 须为非负有限数"}
    if not _finite_number(horizon_years) or horizon_years < 0:
        return {"error": "horizon_years 须为非负有限数"}
    level, recognized = normalize_risk_level(risk_level, default="平衡型")
    if answers and not risk_level:
        # 问卷优先由 asset_allocator 自行打分，这里不强行覆盖
        level = ""
    plan = aa.build_allocation_plan(
        amount, answers=answers, risk_level=level, horizon_years=horizon_years,
        goal=goal, funds=funds, market_view=market_view, apply_tilt=apply_tilt)
    if "error" in plan:
        return plan
    plan["normalized_risk_level"] = (aa.RISK_LEVELS.index(level) + 1) if level else None
    plan["risk_level_recognized"] = recognized if risk_level else True
    plan["asof"] = _data_asof(data_dir)

    opt = (optimize or "").strip().lower()
    assets = list(plan.get("saa", {}).keys())
    n_assets = len(assets)

    def _degraded(method: str, note: str) -> Dict:
        return {"applied": False, "method": method, "note": note}

    def _applied(method: str, weights: List[float], note: str) -> Dict:
        return {"applied": True, "method": method, "assets": assets,
                "weights": [round(x, 4) for x in weights],
                "weights_pct": {a: round(x * 100, 2) for a, x in zip(assets, weights)},
                "note": note}

    if not opt or opt in ("none", "rule", "saa"):
        plan["optimization"] = _degraded(
            "rule_based_saa", "使用规则化 SAA；如需优化请指定 optimize 并提供 vols/corr")
    elif opt in ("equal_risk", "risk_parity"):
        if not vols:
            plan["optimization"] = _degraded(
                opt, "风险平价需要 vols（各类资产年化波动率），未提供，未优化")
        elif len(vols) != n_assets:
            plan["optimization"] = _degraded(
                opt, f"vols 维度 {len(vols)} 与资产类别数 {n_assets} 不一致，未优化")
        else:
            try:
                weights = aa.optimize_equal_risk(vols, corr)
            except ValueError as exc:
                plan["optimization"] = _degraded(opt, f"风险平价参数非法：{exc}，未优化")
            else:
                plan["optimization"] = _applied(
                    opt, weights, "风险平价权重按资产类别给出，可与规则 SAA 对比参考")
    elif opt == "mean_variance":
        if not vols or corr is None:
            plan["optimization"] = _degraded(
                opt, "均值方差需要 vols 与 corr，未提供，未优化")
        elif (not isinstance(corr, (list, tuple)) or len(vols) != n_assets
              or len(corr) != n_assets
              or any(not isinstance(row, (list, tuple)) or len(row) != n_assets for row in corr)):
            plan["optimization"] = _degraded(
                opt, f"vols/corr 维度须与资产类别数 {n_assets} 一致，未优化")
        elif expected_returns is not None and len(expected_returns) != n_assets:
            plan["optimization"] = _degraded(
                opt, f"expected_returns 维度 {len(expected_returns)} 与资产类别数 {n_assets} 不一致，未优化")
        else:
            try:
                # optimize_mean_variance 接收协方差而非相关系数，必须做 D·corr·D 转换。
                cov = [[float(corr[i][j]) * float(vols[i]) * float(vols[j])
                        for j in range(n_assets)] for i in range(n_assets)]
                proxy = expected_returns or [1.0 / max(1e-6, float(v)) for v in vols]
                weights = aa.optimize_mean_variance(proxy, cov)
            except (TypeError, ValueError, OverflowError) as exc:
                plan["optimization"] = _degraded(opt, f"均值方差参数非法：{exc}，未优化")
            else:
                note = "均值方差优化（corr 已转换为协方差）"
                if expected_returns is None:
                    note += "；预期收益未提供时用波动率倒数作代理，结果仅供对照"
                plan["optimization"] = _applied(opt, weights, note)
    else:
        plan["optimization"] = _degraded(
            opt, f"暂不支持的优化方法: {opt}（可选 equal_risk/risk_parity/mean_variance）")
    return plan


# ── 功能 4：智能投顾（风险偏好 + 目标 -> 配置 -> 组合 -> 建议）──────
def advise(risk_level: str = "", answers: Optional[List[int]] = None,
           amount: float = 0.0, horizon_years: float = 3.0, goal_scene: str = "",
           goal: Optional[Dict] = None, holdings: Optional[Sequence[Dict]] = None,
           nav_map: Optional[Dict[str, Sequence[float]]] = None,
           mu: float = 0.06, sigma: float = 0.15,
           data_dir=None) -> Dict[str, Any]:
    """智能投顾建议：消费归一化风险偏好与目标，串联配置/组合/目标跟踪。

    ``goal`` 为金额型目标 ``{name, target_amount, current_amount, deadline}``；
    ``goal_scene`` 为配置场景（养老/教育/购房/现金）。二者可同时给：目标跟踪
    结果会进入建议正文，场景进入 SAA。建议只给纪律性提示，不代替用户决策。
    """
    level, recognized = normalize_risk_level(risk_level, default="平衡型")
    questionnaire_error = ""
    if answers and not risk_level:
        scored = aa.score_risk_questionnaire(answers)
        if "error" in scored:
            questionnaire_error = scored["error"]
            level, recognized = "平衡型", False
        else:
            level = scored.get("risk_level", "平衡型")
            recognized = True

    result: Dict[str, Any] = {
        "risk_profile": {"input": risk_level, "normalized": level, "recognized": recognized,
                         "desc": aa.RISK_LEVEL_DESC.get(level, "")},
        "asof": _data_asof(data_dir), "disclaimer": DISCLAIMER,
        "suggestions": [], "warnings": [],
    }
    if not recognized and risk_level:
        result["warnings"].append(f"风险偏好「{risk_level}」无法识别，已按「{level}」处理")
    if questionnaire_error:
        result["warnings"].append(f"风险问卷无效：{questionnaire_error}；已按平衡型处理")

    # 4.1 配置：消费风险偏好 + 目标场景
    result["allocation"] = allocate(amount, risk_level=level, horizon_years=horizon_years,
                                    goal=goal_scene, data_dir=data_dir)
    if "error" in result["allocation"]:
        result["warnings"].append(result["allocation"]["error"])
        return result

    # 4.2 组合现状：若给持仓，消费组合分析结果
    if holdings:
        result["portfolio"] = analyze_portfolio(holdings, nav_map=nav_map, data_dir=data_dir)

    # 4.3 目标跟踪：金额型目标
    if goal is not None:
        if not isinstance(goal, dict):
            result["goal_report"] = {"degraded": True, "note": "goal 须为字典"}
        else:
            try:
                g = gt.Goal(
                    name=str(goal.get("name", "投资目标")),
                    target_amount=float(goal.get("target_amount", 0) or 0),
                    current_amount=float(goal.get("current_amount", 0) or 0),
                    start_date=str(goal.get("start_date", "") or ""),
                    deadline=str(goal.get("deadline", "") or ""),
                )
            except (TypeError, ValueError, OverflowError):
                result["goal_report"] = {
                    "degraded": True, "note": "目标金额须为有限数值"}
            else:
                result["goal_report"] = gt.quick_goal_report(g, mu=mu, sigma=sigma)
        if result["goal_report"].get("degraded"):
            result["warnings"].append(
                f"目标跟踪降级：{result['goal_report'].get('note', '数据不足')}")

    # 4.4 汇总纪律性建议（只描述与提示，不给具体买卖指令）
    saa = result["allocation"].get("saa", {})
    equity = sum(saa.get(k, {}).get("pct", 0) for k in ("股基", "混合"))
    result["suggestions"].append(
        f"按{level}风险偏好与{horizon_years:.0f}年期限，权益类（股基+混合）中枢约 {equity}%，"
        "以此作为长期目标配置。")
    result["suggestions"].append("按季度检视，偏离目标配置 ±5% 触发再平衡；不在短期波动中追涨杀跌。")
    port = result.get("portfolio")
    if port and not port.get("degraded"):
        corr = port.get("correlation", {})
        if corr.get("high_corr_pairs"):
            result["warnings"].append(
                f"组合中有 {len(corr['high_corr_pairs'])} 对高相关基金（≥0.85），分散化收益有限，"
                "可考虑用相关性更低的资产类别替换。")
        if port.get("metrics", {}).get("max_drawdown") is not None:
            dd = port["metrics"]["max_drawdown"]
            result["suggestions"].append(f"组合历史最大回撤约 {dd}%，请确认自身能承受同等量级浮亏。")
    elif port:
        result["warnings"].append("缺少净值序列，组合波动/回撤未做精确评估；补齐历史净值后再定仓位。")
    gr = result.get("goal_report")
    if gr and not gr.get("degraded"):
        if gr.get("required_annualized") is not None:
            probability = gr.get("probability_of_success")
            prob_text = f"{probability * 100:.0f}%" if probability is not None else "无法估计"
            result["suggestions"].append(
                f"目标所需年化约 {gr['required_annualized'] * 100:.1f}%，"
                f"达成概率约 {prob_text}"
                f"（假设 {gr.get('probability_assumption', '')}）。")
        if not gr.get("feasible", True):
            result["warnings"].append("目标所需收益过高，建议提高投入、延长期限或下调目标金额。")
    # 适当性：配置方案里的校验结果汇总
    bad = [s for s in result["allocation"].get("suitability", []) if not s.get("match")]
    if bad:
        result["warnings"].append(f"有 {len(bad)} 只基金超出风险承受能力，不应主动推介。")
    return result


def format_advice(result: Dict) -> str:
    p = result["risk_profile"]
    lines = [f"【智能投顾建议】风险偏好 {p['normalized']}（{p['desc']}）"]
    lines.append("建议：")
    for s in result.get("suggestions", []):
        lines.append(f"  · {s}")
    if result.get("warnings"):
        lines.append("提示：")
        for w in result["warnings"]:
            lines.append(f"  ⚠ {w}")
    gr = result.get("goal_report")
    if gr and not gr.get("degraded"):
        lines.append(f"目标「{gr['name']}」进度 {gr['progress'] * 100:.1f}%，"
                     f"剩余 {gr['years_left']:.1f} 年，缺口 {gr['gap']:,.0f} 元")
    lines.append(f"数据截至 {result.get('asof') or '未知'}")
    lines.append(result["disclaimer"])
    return "\n".join(lines)


def format_allocation_report(plan: Dict) -> str:
    """配置方案的中文可读报告：SAA + 核心-卫星 + 优化接线 + 适当性，替代裸 SAA JSON。"""
    if "error" in plan:
        return f"配置失败：{plan.get('error')}"
    lines = [f"【资产配置】金额 {plan.get('amount', 0):,.0f} 元"
             + (f"（风险等级 {plan['normalized_risk_level']}·"
                f"{'已识别' if plan.get('risk_level_recognized') else '回落默认'}）"
                if plan.get("normalized_risk_level") else "（未识别风险等级，按平衡型处理）")]
    saa = plan.get("saa") or {}
    if saa:
        lines.append("战略配置（SAA）：")
        for cat, item in saa.items():
            pct = item.get("pct", 0) if isinstance(item, dict) else item
            amt = item.get("amount", 0) if isinstance(item, dict) else 0
            if pct:
                lines.append(f"  · {cat} {pct}%（{amt:,.0f} 元）")
    cs = plan.get("core_satellite") or {}
    if isinstance(cs, dict) and cs.get("core"):
        c, s = cs["core"] or {}, cs.get("satellite") or {}
        lines.append(f"核心-卫星：核心 {c.get('ratio', 0) * 100:.0f}%（{c.get('amount', 0):,.0f} 元，"
                     f"{len(c.get('建议类型') or [])} 类压舱石）"
                     f" / 卫星 {s.get('ratio', 0) * 100:.0f}%（{s.get('amount', 0):,.0f} 元"
                     + (f"，{s.get('cap_note')}" if s.get("cap_note") else "")
                     + "）；建议类型明细见结构化输出")
    gp = plan.get("glide_path")
    if gp:
        head = "、".join(f"第{p.get('year', i)}年权益{p.get('equity_pct', '?')}%"
                         for i, p in enumerate(gp))
        lines.append(f"下滑曲线：{head}")
    opt = plan.get("optimization") or {}
    if opt:
        if opt.get("applied"):
            lines.append(f"优化权重（{opt.get('method')}）："
                         + "、".join(f"{a} {p}%" for a, p in (opt.get("weights_pct") or {}).items()))
        else:
            lines.append(f"优化：未启用（{opt.get('note', '')}）")
    bad = [s for s in (plan.get("suitability") or []) if not s.get("match")]
    total = len(plan.get("suitability") or [])
    if total:
        lines.append(f"适当性校验：{total - len(bad)}/{total} 只匹配"
                     + (f"；{len(bad)} 只超出风险承受能力，不应主动推介" if bad else ""))
    lines.append(f"数据截至 {plan.get('asof') or '未知'}")
    lines.append(DISCLAIMER)
    return "\n".join(lines)


def format_full_report(report: Dict) -> str:
    """端到端编排的中文可读报告：基金层 → 组合层 → 配置层 → 建议层，一条链全展示。

    各层只在给了输入时出现（没给 --funds 就没有基金段）；文本模式不再只露出最后一层。
    """
    sections: List[str] = []
    for code, fr in (report.get("funds") or {}).items():
        sections.append(format_fund_report(fr))
    if report.get("portfolio"):
        sections.append(format_portfolio_report(report["portfolio"]))
    advice = report.get("advice") or {}
    plan = advice.get("allocation") or {}
    if plan:
        sections.append(format_allocation_report(plan))
    sections.append(format_advice(advice))
    return "\n\n".join(s for s in sections if s)


# ── 端到端编排 ───────────────────────────────────────────────────
def full_advisory(risk_level: str = "", answers: Optional[List[int]] = None,
                  amount: float = 0.0, horizon_years: float = 3.0,
                  goal_scene: str = "", goal: Optional[Dict] = None,
                  holdings: Optional[Sequence[Dict]] = None,
                  nav_map: Optional[Dict[str, Sequence[float]]] = None,
                  fund_codes: Optional[Sequence[str]] = None,
                  data_dir=None) -> Dict[str, Any]:
    """端到端投顾：基金分析→组合分析→资产配置→投顾建议，数据贯通。

    ``fund_codes`` 可选，给出时对候选基金逐只做三维度分析，供建议层参考。
    """
    report: Dict[str, Any] = {"version": VERSION, "generated_at": datetime.now().isoformat(timespec="seconds")}
    if fund_codes:
        report["funds"] = {str(c): analyze_fund(c, data_dir=data_dir)
                           for c in dict.fromkeys(str(code) for code in fund_codes)}
    if holdings:
        report["portfolio"] = analyze_portfolio(holdings, nav_map=nav_map, data_dir=data_dir)
    report["advice"] = advise(risk_level=risk_level, answers=answers, amount=amount,
                              horizon_years=horizon_years, goal_scene=goal_scene, goal=goal,
                              holdings=holdings, nav_map=nav_map, data_dir=data_dir)
    # 数据新鲜度：贯通到顶层
    report["asof"] = report["advice"].get("asof", "")
    report["disclaimer"] = DISCLAIMER
    return report


# ── CLI ──────────────────────────────────────────────────────────
def _parse_goal_arg(text: str, horizon_years: float) -> Tuple[str, Optional[Dict]]:
    """``--goal`` 三种写法 -> (goal_scene, goal_dict)。

    1. 纯数字（``1000000``）→ 金额型目标，截止日期按 ``--years`` 从今天起算；
    2. ``名称:目标金额:当前金额:截止日``（冒号或中文冒号分隔，后两段可省）→ 完整目标；
    3. 其他（``养老``）→ 配置场景词，行为与 v12.7 一致。
    """
    import re
    t = (text or "").strip()
    if not t:
        return "", None

    def _deadline_from_years() -> str:
        if not _finite_number(horizon_years) or horizon_years <= 0:
            raise ValueError("生成目标截止日期要求 horizon_years 为正的有限数")
        try:
            return (date.today() + timedelta(days=round(horizon_years * 365.25))).isoformat()
        except (OverflowError, ValueError) as exc:
            raise ValueError("horizon_years 超出可计算范围") from exc

    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", t):
        target = float(t)
        if not math.isfinite(target) or target <= 0:
            raise ValueError("目标金额须为正的有限数")
        return "", {"name": "投资目标", "target_amount": target,
                    "deadline": _deadline_from_years()}
    if ":" in t or "：" in t:
        parts = [p.strip() for p in re.split(r"[:：]", t)]
        if len(parts) > 4:
            raise ValueError("目标格式须为 名称:目标金额:当前金额:截止日")
        try:
            target = float(parts[1]) if len(parts) > 1 and parts[1] else 0.0
            current = float(parts[2]) if len(parts) > 2 and parts[2] else 0.0
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("目标金额与当前金额须为有限数值") from exc
        if not math.isfinite(target) or target <= 0:
            raise ValueError("目标金额须为正的有限数")
        if not math.isfinite(current) or current < 0:
            raise ValueError("当前金额须为非负有限数")
        deadline = parts[3] if len(parts) > 3 and parts[3] else _deadline_from_years()
        try:
            datetime.strptime(deadline, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("截止日期格式须为 YYYY-MM-DD") from exc
        return "", {"name": parts[0] or "投资目标", "target_amount": target,
                    "current_amount": current, "deadline": deadline}
    return t, None  # 场景词（养老/教育/购房/现金）


def main(argv: Optional[Sequence[str]] = None) -> int:
    import argparse
    import json
    ap = argparse.ArgumentParser(description="统一基金投顾分析（v12.9.1）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("fund", help="单基金三维度分析")
    p1.add_argument("code")
    p1.add_argument("--json", action="store_true")

    p2 = sub.add_parser("portfolio", help="组合多维评估")
    p2.add_argument("holdings", help='JSON: [{"code":"001924","weight":40}]')
    p2.add_argument("--json", action="store_true")

    p3 = sub.add_parser("allocate", help="资产配置")
    p3.add_argument("--amount", type=float, default=0)
    p3.add_argument("--risk", default="")
    p3.add_argument("--years", type=float, default=3)
    p3.add_argument("--goal", default="", help="目标场景：养老/教育/购房/现金")
    p3.add_argument("--optimize", default="")
    p3.add_argument("--json", action="store_true")

    goal_help = ("金额型目标或场景：纯数字=目标金额（如 1000000，截止日按 --years 起算）；"
                 "名称:目标:当前:截止日=完整目标（如 购房:1000000:200000:2031-12-31）；"
                 "养老/教育/购房/现金=配置场景")
    p4 = sub.add_parser("advise", help="智能投顾建议")
    p4.add_argument("--risk", default="")
    p4.add_argument("--amount", type=float, default=0)
    p4.add_argument("--years", type=float, default=3)
    p4.add_argument("--goal", default="", help=goal_help)
    p4.add_argument("--holdings", default="")
    p4.add_argument("--json", action="store_true")

    p5 = sub.add_parser("full", help="端到端编排")
    p5.add_argument("--risk", default="")
    p5.add_argument("--amount", type=float, default=0)
    p5.add_argument("--years", type=float, default=3)
    p5.add_argument("--goal", default="", help=goal_help)
    p5.add_argument("--holdings", default="")
    p5.add_argument("--funds", default="")
    p5.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)
    try:
        if args.cmd == "fund":
            r = analyze_fund(args.code)
            print(json.dumps(r, ensure_ascii=False, indent=2) if args.json else format_fund_report(r))
        elif args.cmd == "portfolio":
            r = analyze_portfolio(json.loads(args.holdings))
            print(json.dumps(r, ensure_ascii=False, indent=2) if args.json else format_portfolio_report(r))
        elif args.cmd == "allocate":
            r = allocate(args.amount, risk_level=args.risk, horizon_years=args.years,
                         goal=args.goal, optimize=args.optimize)
            print(json.dumps(r, ensure_ascii=False, indent=2) if args.json else
                  format_allocation_report(r))
        elif args.cmd in ("advise", "full"):
            holds = json.loads(args.holdings) if getattr(args, "holdings", "") else None
            goal_scene, goal_dict = _parse_goal_arg(args.goal, args.years)
            if args.cmd == "advise":
                r = advise(risk_level=args.risk, amount=args.amount,
                           horizon_years=args.years, goal_scene=goal_scene,
                           goal=goal_dict, holdings=holds)
                print(json.dumps(r, ensure_ascii=False, indent=2) if args.json else format_advice(r))
            else:
                codes = [c for c in args.funds.split(",") if c.strip()] if args.funds else None
                r = full_advisory(risk_level=args.risk, amount=args.amount,
                                  horizon_years=args.years, goal_scene=goal_scene,
                                  goal=goal_dict, holdings=holds, fund_codes=codes)
                print(json.dumps(r, ensure_ascii=False, indent=2) if args.json else
                      format_full_report(r))
        return 0
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
