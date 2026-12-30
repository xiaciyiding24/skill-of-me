# -*- coding: utf-8 -*-
"""
组合增强引擎（v10.2）— 组合构建/优化/再平衡方案，纯标准库零依赖。

提供：
  - 收益矩阵 → 协方差矩阵 / 均值向量（纯 Python）
  - 均值方差优化（Frank-Wolfe，与 v7 asset_allocator 互补：直接吃收益矩阵）
  - 最大夏普权重 / 风险平价权重 / 等权基线
  - evaluate_portfolio：组合年化/波动/夏普/最大回撤
  - efficient_frontier：有效前沿采样
  - rebalance_plan：当前权重 → 目标权重 的调仓动作清单 + 成本 + 回本周期
  - quick_optimize / format_optimize_report 一站式

输入约定：
  returns_matrix: List[List[float]]，每行一个资产、每列一期（日/周/月均可），
  长度 >= 3；不足时各函数诚实降级（返回 degraded 标记），不编造。
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence

__all__ = [
    "mean_vector", "cov_matrix", "ann_factor_guess",
    "mean_variance_optimize", "max_sharpe_weights", "risk_parity_weights",
    "equal_weights", "evaluate_portfolio", "efficient_frontier",
    "rebalance_plan", "quick_optimize", "format_optimize_report",
]


def _finite_number(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def _valid_weights(weights: Sequence[float], n: int) -> bool:
    return (len(weights) == n and all(_finite_number(w) and w >= 0 for w in weights)
            and abs(sum(weights) - 1.0) < 1e-6)


# ── 基础统计 ──────────────────────────────────────────────

def mean_vector(returns_matrix: Sequence[Sequence[float]]) -> List[float]:
    return [sum(r) / len(r) if r else 0.0 for r in returns_matrix]


def cov_matrix(returns_matrix: Sequence[Sequence[float]]) -> List[List[float]]:
    n = len(returns_matrix)
    means = mean_vector(returns_matrix)
    cov = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i, n):
            ri, rj = returns_matrix[i], returns_matrix[j]
            m = min(len(ri), len(rj))
            if m < 2:
                cov[i][j] = cov[j][i] = 0.0
                continue
            s = sum((ri[k] - means[i]) * (rj[k] - means[j]) for k in range(m))
            cov[i][j] = cov[j][i] = s / (m - 1)
    return cov


def ann_factor_guess(n_periods_hint: Optional[int] = None) -> float:
    """年化因子猜测：未给定时按月度 12 期（与组合检视默认一致）"""
    return float(n_periods_hint) if n_periods_hint and n_periods_hint > 0 else 12.0


def _valid_matrix(returns_matrix: Sequence[Sequence[float]], min_len: int = 3):
    # 尾部不齐允许：各函数内部经 _truncate 取最短列；非有限值直接判无效。
    if not returns_matrix:
        return False
    for row in returns_matrix:
        if not isinstance(row, (list, tuple)) or len(row) < min_len:
            return False
        if not all(_finite_number(v) for v in row):
            return False
    return True


def _truncate(returns_matrix: Sequence[Sequence[float]]):
    m = min(len(r) for r in returns_matrix)
    return [list(r[:m]) for r in returns_matrix]


def _simplex_project(v: List[float]) -> List[float]:
    """投影到单纯形（权重和 1、非负）"""
    n = len(v)
    u = sorted(v, reverse=True)
    css, rho = 0.0, 0
    for j in range(n):
        css += u[j]
        if u[j] + (1.0 - css) / (j + 1) > 0:
            rho = j
    theta = (1.0 - sum(u[: rho + 1])) / (rho + 1)
    return [max(x + theta, 0.0) for x in v]


def _capped_simplex_project(v: List[float], cap: float) -> List[float]:
    """投影到封顶单纯形 {w: sum(w)=1, 0<=w_i<=cap}（v10.5，二分 θ：w_i=clip(v_i+θ)）。

    cap < 1/n 时无解，自动放宽到 1/n；cap >= 1 时等价于普通单纯形投影。
    """
    n = len(v)
    if n == 0:
        return []
    floor_cap = 1.0 / n
    if cap < floor_cap:
        cap = floor_cap
    if cap >= 1.0:
        return _simplex_project(v)
    lo, hi = min(v) - 1.0, max(v) + 1.0
    for _ in range(80):
        mid = (lo + hi) / 2.0
        s = sum(min(max(x + mid, 0.0), cap) for x in v)
        if s > 1.0:
            hi = mid
        else:
            lo = mid
    w = [min(max(x + (lo + hi) / 2.0, 0.0), cap) for x in v]
    # 数值残差（<1e-9）补到未触顶的最大项
    diff = 1.0 - sum(w)
    if abs(diff) > 0:
        idx = min(range(n), key=lambda i: w[i]) if diff > 0 else max(range(n), key=lambda i: w[i])
        w[idx] = max(min(w[idx] + diff, cap), 0.0)
    return w


def _normalize_cap(max_weight: Optional[float], n: int) -> float:
    """max_weight 入参清洗：None/≥1 → 不封顶；非法 → 不封顶。"""
    if max_weight is None:
        return 1.0
    try:
        cap = float(max_weight)
    except (TypeError, ValueError, OverflowError):
        return 1.0
    if not math.isfinite(cap) or cap >= 1.0:
        return 1.0
    if cap <= 0:
        return 1.0
    return max(cap, 1.0 / n)


def _port_stats(w: List[float], mu: List[float], cov: List[List[float]], ann: float):
    ret = sum(w[i] * mu[i] for i in range(len(w)))
    var = sum(w[i] * w[j] * cov[i][j]
              for i in range(len(w)) for j in range(len(w)))
    var = max(var, 0.0)
    vol = math.sqrt(var)
    ret_a, vol_a = ret * ann, vol * math.sqrt(ann)
    sharpe = ret_a / vol_a if vol_a > 1e-12 else 0.0
    return ret_a, vol_a, sharpe


# ── 优化器 ──────────────────────────────────────────────

def mean_variance_optimize(returns_matrix: Sequence[Sequence[float]],
                           risk_aversion: float = 2.0,
                           ann_periods: Optional[int] = None,
                           iters: int = 300,
                           max_weight: Optional[float] = None) -> Dict:
    """均值方差优化（Frank-Wolfe）：max mu'w - (λ/2) w'Σw，单纯形约束。

    v10.5: max_weight（0<c<1）时投影到封顶单纯形，单资产权重不超过该上限；
    默认 None 行为与旧版一致（仅非负与和为 1）。
    返回 {weights, ann_return, ann_vol, sharpe, method, degraded}。
    """
    if not _valid_matrix(returns_matrix):
        return {"weights": [], "ann_return": 0.0, "ann_vol": 0.0, "sharpe": 0.0,
                "method": "mvo", "degraded": True, "note": "收益样本不足（需 ≥3 期）"}
    rm = _truncate(returns_matrix)
    ann = ann_factor_guess(ann_periods)
    mu = mean_vector(rm)
    cov = cov_matrix(rm)
    n = len(mu)
    cap = _normalize_cap(max_weight, n)
    project = (lambda x: _capped_simplex_project(x, cap)) if cap < 1.0 else _simplex_project
    w = [1.0 / n] * n
    lam = max(risk_aversion, 0.01)
    for k in range(1, iters + 1):
        # 梯度 ∇f = μ - λΣw；Frank-Wolfe 方向 = 单纯形上梯度最大坐标的顶点
        gw = [mu[i] - lam * sum(cov[i][j] * w[j] for j in range(n)) for i in range(n)]
        s = max(range(n), key=lambda i: gw[i])
        target = [0.0] * n
        target[s] = 1.0
        step = 2.0 / (k + 2.0)
        w = project([w[i] + step * (target[i] - w[i]) for i in range(n)])
    w = project(w)
    ret_a, vol_a, sharpe = _port_stats(w, mu, cov, ann)
    result = {"weights": w, "ann_return": ret_a, "ann_vol": vol_a, "sharpe": sharpe,
              "method": "mvo", "degraded": False}
    if cap < 1.0:
        result["max_weight_cap"] = round(cap, 4)
    return result


def max_sharpe_weights(returns_matrix: Sequence[Sequence[float]],
                       ann_periods: Optional[int] = None,
                       iters: int = 400,
                       max_weight: Optional[float] = None) -> Dict:
    """最大夏普：Frank-Wolfe 变体 + 多起点，纯单纯形约束（v10.5 支持 max_weight 封顶）"""
    if not _valid_matrix(returns_matrix):
        return {"weights": [], "ann_return": 0.0, "ann_vol": 0.0, "sharpe": 0.0,
                "method": "max_sharpe", "degraded": True, "note": "收益样本不足（需 ≥3 期）"}
    rm = _truncate(returns_matrix)
    ann = ann_factor_guess(ann_periods)
    mu = mean_vector(rm)
    cov = cov_matrix(rm)
    n = len(mu)
    cap = _normalize_cap(max_weight, n)
    project = (lambda x: _capped_simplex_project(x, cap)) if cap < 1.0 else _simplex_project
    best_w, best_sharpe = [1.0 / n] * n, -1e18
    for start in ([1.0 / n] * n,) + tuple(
            [1.0 if i == s else 0.0 for i in range(n)] for s in range(min(n, 4))):
        w = list(start)
        for k in range(1, iters + 1):
            pr, _, _ = _port_stats(w, mu, cov, 1.0)  # 期间口径
            pv = math.sqrt(max(sum(w[i] * w[j] * cov[i][j]
                                   for i in range(n) for j in range(n)), 1e-18))
            # 夏普对 w 的伪梯度（Lo-MacKinlay 一阶近似）
            gw = [mu[i] / pv - pr * sum(cov[i][j] * w[j] for j in range(n)) / pv ** 3
                  for i in range(n)]
            s = max(range(n), key=lambda i: gw[i])
            target = [0.0] * n
            target[s] = 1.0
            step = 2.0 / (k + 2.0)
            w = project([w[i] + step * (target[i] - w[i]) for i in range(n)])
        _, _, sh = _port_stats(w, mu, cov, ann)
        if sh > best_sharpe:
            best_sharpe, best_w = sh, w
    ret_a, vol_a, sharpe = _port_stats(best_w, mu, cov, ann)
    result = {"weights": best_w, "ann_return": ret_a, "ann_vol": vol_a, "sharpe": sharpe,
              "method": "max_sharpe", "degraded": False}
    if cap < 1.0:
        result["max_weight_cap"] = round(cap, 4)
    return result


def risk_parity_weights(cov: Sequence[Sequence[float]], iters: int = 200) -> List[float]:
    """风险平价：每个资产对组合波动贡献相等（迭代法）"""
    if not isinstance(cov, (list, tuple)):
        raise ValueError("cov 须为有限的方阵")
    n = len(cov)
    if n == 0:
        return []
    if (len(cov) != n
            or any(not isinstance(row, (list, tuple)) or len(row) != n for row in cov)
            or not all(_finite_number(v) for row in cov for v in row)):
        raise ValueError("cov 须为有限的方阵")
    w = [1.0 / n] * n
    for _ in range(iters):
        sig_w = [sum(cov[i][j] * w[j] for j in range(n)) for i in range(n)]
        port_var = sum(w[i] * sig_w[i] for i in range(n))
        if port_var <= 1e-18:
            break
        vol = math.sqrt(port_var)
        inv_rc = [vol / max(sig_w[i], 1e-18) for i in range(n)]
        total = sum(inv_rc)
        w = [x / total for x in inv_rc]
    return w


def equal_weights(n: int) -> List[float]:
    return [1.0 / n] * n if n > 0 else []


def evaluate_portfolio(weights: Sequence[float],
                       returns_matrix: Sequence[Sequence[float]],
                       ann_periods: Optional[int] = None) -> Dict:
    """组合评价：年化收益/波动/夏普 + 历史最大回撤（按权重合成净值）"""
    if not _valid_matrix(returns_matrix) or not _valid_weights(weights, len(returns_matrix)):
        return {"degraded": True, "note": "收益样本不足、权重维度不匹配或权重非法"}
    rm = _truncate(returns_matrix)
    ann = ann_factor_guess(ann_periods)
    mu, cov = mean_vector(rm), cov_matrix(rm)
    w = list(weights)
    ret_a, vol_a, sharpe = _port_stats(w, mu, cov, ann)
    # 合成净值序列 → 最大回撤
    m = len(rm[0])
    nav, peak, max_dd = 1.0, 1.0, 0.0
    for t in range(m):
        pr = sum(w[i] * rm[i][t] for i in range(len(w)))
        nav *= 1.0 + pr
        peak = max(peak, nav)
        if peak > 0:
            max_dd = min(max_dd, nav / peak - 1.0)
    return {"ann_return": ret_a, "ann_vol": vol_a, "sharpe": sharpe,
            "max_drawdown": max_dd, "degraded": False}


def efficient_frontier(returns_matrix: Sequence[Sequence[float]],
                       points: int = 5, ann_periods: Optional[int] = None) -> List[Dict]:
    """有效前沿采样：risk_aversion 从 0.5 → 8 扫描"""
    if not _valid_matrix(returns_matrix):
        return []
    out = []
    for i in range(max(points, 2)):
        lam = 0.5 * (8.0 / 0.5) ** (i / (max(points, 2) - 1))
        r = mean_variance_optimize(returns_matrix, risk_aversion=lam,
                                   ann_periods=ann_periods, iters=200)
        out.append({"risk_aversion": round(lam, 3),
                    "ann_return": r["ann_return"], "ann_vol": r["ann_vol"],
                    "sharpe": r["sharpe"], "weights": r["weights"]})
    return out


# ── 再平衡方案 ──────────────────────────────────────────────

def rebalance_plan(codes: Sequence[str],
                   current_weights: Sequence[float],
                   target_weights: Sequence[float],
                   total_amount: float = 0.0,
                   threshold_pct: float = 1.0,
                   fee_rate: float = 0.001) -> Dict:
    """当前权重 → 目标权重 的调仓清单。

    - 偏离绝对值 < threshold_pct（百分点）的不动
    - 输出每笔动作（买入/卖出/金额/权重变化）、总换手、费用、预期效果
    """
    n = len(codes)
    if n == 0 or len(current_weights) != n or len(target_weights) != n:
        return {"degraded": True, "note": "代码与权重维度不一致", "actions": []}
    if not _valid_weights(current_weights, n) or not _valid_weights(target_weights, n):
        return {"degraded": True, "note": "权重须为非负有限数且和为 1", "actions": []}
    if (not _finite_number(total_amount) or total_amount < 0
            or not _finite_number(threshold_pct) or threshold_pct < 0
            or not _finite_number(fee_rate) or not 0 <= fee_rate <= 1):
        return {"degraded": True, "note": "金额、阈值或费率参数非法", "actions": []}
    actions = []
    for i in range(n):
        delta = (target_weights[i] - current_weights[i]) * 100.0
        if abs(delta) < threshold_pct:
            continue
        amt = total_amount * (target_weights[i] - current_weights[i]) if total_amount else 0.0
        actions.append({
            "code": codes[i],
            "side": "买入" if delta > 0 else "卖出",
            "from_pct": round(current_weights[i] * 100, 2),
            "to_pct": round(target_weights[i] * 100, 2),
            "delta_pct": round(delta, 2),
            "amount": round(amt, 2),
            "fee": round(abs(amt) * fee_rate, 2),
        })
    turnover = sum(abs(a["delta_pct"]) for a in actions) / 100.0
    total_fee = round(sum(a["fee"] for a in actions), 2)
    breakeven = None
    if total_amount and total_fee:
        # 粗估：费用 / (组合金额 × 0.5% 年化改善假设) → 月；如实标注假设
        breakeven = round(total_fee / (total_amount * 0.005) * 12, 1)
    return {
        "actions": actions,
        "turnover": round(turnover, 4),
        "total_fee": total_fee,
        "fee_rate": fee_rate,
        "breakeven_months_estimate": breakeven,
        "breakeven_note": "假设调仓带来 0.5%/年 改善（粗估，仅供参考）" if breakeven else "",
        "degraded": False,
    }


# ── 一站式 ──────────────────────────────────────────────

def quick_optimize(returns_matrix: Sequence[Sequence[float]],
                   method: str = "mvo",
                   ann_periods: Optional[int] = None,
                   max_weight: Optional[float] = None, **kw) -> Dict:
    """一站式组合优化。method: mvo / max_sharpe / risk_parity / equal

    v10.5: max_weight（0<c<1）为单资产权重上限（封顶单纯形投影），仅对
    mvo / max_sharpe 生效；默认 None 与旧版行为一致。
    """
    m = (method or "mvo").lower()
    if m in ("mvo", "mean_variance"):
        return mean_variance_optimize(returns_matrix, ann_periods=ann_periods,
                                      max_weight=max_weight, **kw)
    if m in ("sharpe", "max_sharpe"):
        return max_sharpe_weights(returns_matrix, ann_periods=ann_periods,
                                  max_weight=max_weight)
    if m in ("risk_parity", "rp"):
        if not _valid_matrix(returns_matrix):
            return {"weights": [], "method": "risk_parity", "degraded": True,
                    "note": "收益样本不足（需 ≥3 期）"}
        rm = _truncate(returns_matrix)
        ann = ann_factor_guess(ann_periods)
        w = risk_parity_weights(cov_matrix(rm))
        ret_a, vol_a, sharpe = _port_stats(w, mean_vector(rm), cov_matrix(rm), ann)
        return {"weights": w, "ann_return": ret_a, "ann_vol": vol_a, "sharpe": sharpe,
                "method": "risk_parity", "degraded": False}
    n = len(returns_matrix) if returns_matrix else 0
    w = equal_weights(n)
    if not _valid_matrix(returns_matrix):
        return {"weights": w, "method": "equal", "degraded": True,
                "note": "收益样本不足（需 ≥3 期）"}
    rm = _truncate(returns_matrix)
    ann = ann_factor_guess(ann_periods)
    ret_a, vol_a, sharpe = _port_stats(w, mean_vector(rm), cov_matrix(rm), ann)
    return {"weights": w, "ann_return": ret_a, "ann_vol": vol_a, "sharpe": sharpe,
            "method": "equal", "degraded": False}


def format_optimize_report(result: Dict, codes: Optional[Sequence[str]] = None) -> str:
    """中文可读报告"""
    if result.get("degraded"):
        return f"⚠️ 组合优化降级：{result.get('note', '数据不足')}"
    lines = ["📊 组合优化结果（%s）" % result.get("method", ""),
             f"年化收益 {result['ann_return'] * 100:.2f}% | 年化波动 {result['ann_vol'] * 100:.2f}% | "
             f"夏普 {result['sharpe']:.2f}"]
    ws = result.get("weights", [])
    for i, w in enumerate(ws):
        if w < 1e-4:
            continue
        label = codes[i] if codes and i < len(codes) else f"资产{i + 1}"
        lines.append(f"  · {label}: {w * 100:.1f}%")
    lines.append("⚠️ 仅供学习参考，不构成投资建议")
    return "\n".join(lines)
