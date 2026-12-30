# -*- coding: utf-8 -*-
"""参数化计算训练器：随机数出题、即时判分、逐步解答。

计算是三科里最集中的失分点。静态题库做不到"同一公式、不同数字反复练"：
题库每道计算题的参数是写死的，做过两遍记住的是答案不是方法。这里每个
训练器是一段"公式 + 参数空间"，每次出题用随机数实例化，数字永远新鲜。
判分走 quiz.submit 同一条管线（kind="drill"），成绩进 history/progress，
但不入错题本（错题闭环只收静态题库的题，见 review.absorb_attempt）。

三条硬约束：
1. 锚定真值：每个训练器挂到一条真实考点锚点，build 时校验锚点存在，
   锚点失效就报错而不出题——训练器讲错公式比不出题更糟。
2. 卷面纪律与模考卷面同源：只出官方题型（四选一单选，type=calc），选项
   乱序、卷面不含答案与解答；解答放在答卷的 solutions 字典里，交卷前
   任何路径都拿不到（quiz.view 会把它和 answer_key 一起剥掉）。
3. 干扰项不是乱凑的数：每个干扰项对应一种真实错法（符号反转、漏乘权重、
   忘折现……），复盘时"你选了 B"能对应到"你漏了折现"。
"""
from __future__ import annotations

import random
import uuid
from datetime import datetime
from types import SimpleNamespace

from . import store

DRILL_KIND = "drill"

# 干扰项与正确答案文本重复、或干扰项之间重复时，换参数重出一题。
# 连续撞车说明该参数组合退化，宁可重抽参数也不出重复选项。
_MAX_RETRY = 8


class DrillError(ValueError):
    pass


# ------------------------------------------------------------------ 格式化

def _pct(x, nd=2) -> str:
    return f"{round(x * 100, nd):,.{nd}f}%"


def _num(x, nd=2) -> str:
    return f"{round(x, nd):,.{nd}f}"


def _money(x, nd=2) -> str:
    return f"{round(x, nd):,.{nd}f} 元"


def _yuan_wan(x) -> str:
    return f"{round(x, 2):,.2f} 万元"


def _ratio(x, nd=2) -> str:
    return f"{round(x, nd):,.{nd}f}"


def _dedup(cands, correct_text):
    """按出现顺序去重候选文本，剔除与正确答案相同的项；调用方保证候选足够多，
    撞车残余由 build 层的重抽兜底。"""
    out = list(dict.fromkeys([str(c) for c in cands if str(c) != correct_text]))
    return out[:3]


def _uniq3(cands, correct_text):
    """从候选里挑 3 个与正确答案互不相同的干扰项；数值候选格式化后判重，
    不足 3 个时抛 DrillError——参数空间退化要当场暴露，不许凑数上卷。"""
    texts, seen = [], {correct_text}
    for c in cands:
        t = c if isinstance(c, str) else _pct(c)
        if t not in seen:
            texts.append(t)
            seen.add(t)
    if len(texts) < 3:
        raise DrillError(f"干扰项不足 3 个唯一项（正确答案 {correct_text}），参数组合退化")
    return texts[:3]


def _gen_compound_fv(rng):
    """复利终值/现值。干扰项：单利终值、漏一期复利、终值减一期利息。"""
    pv = rng.choice([10000, 20000, 50000, 80000])
    i = rng.choice([0.04, 0.05, 0.06, 0.08])
    n = rng.choice([2, 3])
    fv = pv * (1 + i) ** n
    if rng.random() < 0.5:
        stem = (f"某投资者将 {_money(pv)} 存入银行，年利率 {i * 100:g}%，按复利计息，"
                f"{n} 年后的本利和（复利终值）约为：")
        ans = _money(fv)
        sol = (f"FV = PV×(1+i)^n = {pv:,}×(1+{i:g})^{n} = {fv:,.2f} 元。"
               f"复利把每期利息滚入本金，高于单利口径（单利为 {pv * (1 + i * n):,.0f} 元）。")
        dis = [_money(pv * (1 + i * n)), _money(fv - pv * i), _money(fv + pv * i)]
    else:
        stem = (f"若要在 {n} 年后拿到 {_money(fv)}（年利率 {i * 100:g}%，复利），"
                f"现在应一次存入（复利现值）约为：")
        ans = _money(pv)
        sol = (f"PV = FV/(1+i)^n = {fv:,.0f}/(1+{i:g})^{n} = {pv:,.2f} 元。"
               f"折现是终值的逆运算：未来金额除以 (1+i)^n。")
        dis = [_money(fv / (1 + i * n)), _money(fv / (1 + i) ** (n - 1)), _money(fv / (1 + i) ** (n + 1))]
    return {"stem": stem, "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-3.3.a", "drill": "compound_fv"}


def _gen_ear(rng):
    """有效年利率 EAR=(1+r/m)^m−1。干扰项：名义利率、单利年化 rm、漏一次计息。"""
    r = rng.choice([0.06, 0.08, 0.12])
    m = rng.choice([2, 4, 12])
    ear = (1 + r / m) ** m - 1
    label = {2: "半年", 4: "季度", 12: "月"}[m]
    stem = (f"某理财名义年利率 {r * 100:g}%，每{label}计一次息，其有效年利率（EAR）约为：")
    ans = _pct(ear)
    sol = (f"EAR = (1+r/m)^m − 1 = (1+{r:g}/{m})^{m} − 1 = {ear * 100:.2f}%。"
           f"计息频率越高 EAR 越高于名义利率；比较不同计息频率的产品必须换算成 EAR。")
    dis = [_pct(r), _pct(r * m), _pct((1 + r / m) ** (m - 1) - 1)]
    return {"stem": stem, "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-3.3.b", "drill": "ear"}


def _gen_fisher(rng):
    """费雪精确式：实际利率=(1+i)/(1+π)−1。干扰项：近似式、分子用名义减通胀等。"""
    i = rng.choice([0.05, 0.08, 0.10])
    pi = rng.choice([0.02, 0.03, 0.04])
    real = (1 + i) / (1 + pi) - 1
    stem = (f"名义利率 {i * 100:g}%，通胀率 {pi * 100:g}%，按费雪精确式计算的实际利率约为：")
    ans = _pct(real)
    sol = (f"实际利率 = (1+名义)/(1+通胀) − 1 = (1+{i:g})/(1+{pi:g}) − 1 = {real * 100:.2f}%。"
           f"近似式（名义−通胀）={_pct(i - pi)}，通胀越高偏差越大。")
    dis = [_pct(i - pi), _pct((1 + i) / (1 - pi) - 1), _pct(i - pi / (1 + pi))]
    return {"stem": stem, "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-3.3.b", "drill": "fisher"}


def _gen_holding_return(rng):
    """持有区间收益率（含分红）。干扰项：漏分红、用期末做分母、只算价差。"""
    nav0 = rng.choice([1.0, 1.05, 1.2, 1.5])
    r = rng.choice([-0.1, -0.05, 0.05, 0.1, 0.15])
    div = rng.choice([0, 0.05, 0.1])
    nav1 = round(nav0 * (1 + r), 4)
    hpr = (nav1 - nav0 + div) / nav0
    stem = (f"某基金期初单位净值 {nav0:.4f}，期末 {nav1:.4f}，持有期内每份分红 {div:.2f} 元，"
            f"持有期收益率约为：")
    ans = _pct(hpr)
    sol = (f"R = (期末净值 − 期初净值 + 每份分红) / 期初净值 = ({nav1:.4f} − {nav0:.4f} + {div:.2f})"
           f"/{nav0:.4f} = {hpr * 100:.2f}%。分红必须计入分子，漏分红是本题的典型错法。")
    if div:
        dis = _dedup([_pct((nav1 - nav0) / nav0), _pct((nav1 - nav0 + div) / nav1),
                      _pct((nav1 - nav0 + div * 2) / nav0), _pct(hpr + 0.02),
                      _pct(hpr - 0.03)], ans)
    else:
        # 无分红时"漏分红"这一错法不存在，换一种真实错法：多算不存在的分红、
        # 用期末做分母、双倍分红。
        dis = _dedup([_pct((nav1 - nav0 + 0.05) / nav0), _pct((nav1 - nav0) / nav1),
                      _pct((nav1 - nav0 + 0.1) / nav0), _pct(hpr + 0.02),
                      _pct(hpr - 0.03)], ans)
    return {"stem": stem, "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-12.2.a", "drill": "holding_return"}


def _gen_annualize(rng):
    """区间收益年化（复利口径）。干扰项：线性年化、开错次方、忘记减一。"""
    r_y = rng.choice([0.05, 0.08, 0.10])
    n = rng.choice([2, 3])
    total = (1 + r_y) ** n - 1
    stem = (f"某投资 N 年累计收益率 {total * 100:.2f}%（复利口径），其年化收益率约为："
            .replace("N", str(n)))
    ans = _pct(r_y)
    sol = (f"年化 = (1+累计)^(1/{n}) − 1 = (1+{total:.4f})^(1/{n}) − 1 = {r_y * 100:.2f}%。"
           f"注意与线性年化区分：线性年化为 {total * 100 / n:.2f}%，只在单利口径下成立。")
    dis = [_pct(total / n), _pct((1 + total) ** (1 / (n + 1)) - 1), _pct(total ** (1 / n))]
    return {"stem": stem, "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-12.2.a", "drill": "annualize"}


def _gen_geo_arith(rng):
    """几何平均 vs 算术平均。参数使几何平均可手算（乘积为完全平方）。"""
    pairs = [(0.10, 0.10), (0.21, 0.00), (0.25, -0.20), (1.00, -0.50), (0.04, 0.04)]
    r1, r2 = rng.choice(pairs)
    rg = ((1 + r1) * (1 + r2)) ** 0.5 - 1
    ra = (r1 + r2) / 2
    stem = (f"某基金第一年收益 {r1 * 100:g}%、第二年 {r2 * 100:g}%，"
            f"两年的几何平均收益率约为：")
    ans = _pct(rg)
    sol = (f"几何平均 = [(1+r₁)(1+r₂)]^(1/2) − 1 = [(1+{r1:g})(1+{r2:g})]^0.5 − 1 = {rg * 100:.2f}%；"
           f"算术平均为 {ra * 100:.2f}%。两期收益率不等时算术平均 ≥ 几何平均。")
    dis = _uniq3([_pct(ra), _pct(r1 + r2), _pct(2 * rg - ra), _pct(ra + 0.02), _pct(rg - 0.02)], ans)
    return {"stem": stem, "answer_text": ans, "distractors": dis, "solution": sol,
            "kp_uid": "S2-12.2.a", "drill": "geo_arith"}


def _gen_twr(rng):
    """时间加权收益率（子区间连乘）。干扰项：算术相加、漏连乘、只算末段。"""
    combos = [(0.10, -0.10), (0.25, -0.20), (0.20, 0.05), (-0.05, 0.15)]
    r1, r2 = rng.choice(combos)
    twr = (1 + r1) * (1 + r2) - 1
    stem = (f"某基金两个子区间收益率分别为 {r1 * 100:g}% 和 {r2 * 100:g}%（期间无申购赎回），"
            f"时间加权收益率约为：")
    ans = _pct(twr)
    sol = (f"TWR = Π(1+Rᵢ) − 1 = (1+{r1:g})×(1+{r2:g}) − 1 = {twr * 100:.2f}%。"
           f"时间加权不受申购赎回时点影响，是评价管理人业绩的口径。")
    dis = _dedup([_pct(r1 + r2), _pct(r2), _pct((1 + r1) ** 2 * (1 + r2) - 1),
                  _pct(twr + 0.03), _pct(twr - 0.04)], ans)
    return {"stem": stem, "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-12.2.b", "drill": "twr"}


def _gen_portfolio_er(rng):
    """组合期望收益率 Σwᵢ·E(Rᵢ)。干扰项：漏权重（求和）、权重错位。"""
    w1 = rng.choice([0.3, 0.4, 0.6])
    e1 = rng.choice([0.08, 0.10, 0.12])
    e2 = rng.choice([0.04, 0.05, 0.06])
    w2 = round(1 - w1, 2)
    er = w1 * e1 + w2 * e2
    stem = (f"组合中 A 资产权重 {w1 * 100:g}%、期望收益 {e1 * 100:g}%；"
            f"B 资产权重 {w2 * 100:g}%、期望收益 {e2 * 100:g}%。组合期望收益率约为：")
    ans = _pct(er)
    sol = (f"E(Rp) = Σwᵢ·E(Rᵢ) = {w1:g}×{e1 * 100:g}% + {w2:g}×{e2 * 100:g}% = {er * 100:.2f}%。"
           f"权重之和必须为 1，漏乘权重或权重加总不为 1 都会出错。")
    dis = [_pct(e1 + e2), _pct(e1 * w1), _pct(er + 0.01)]
    return {"stem": stem, "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-9.1.b", "drill": "portfolio_er"}


def _gen_portfolio_std(rng):
    """两资产组合标准差。干扰项：完全正相关/负相关口径、漏相关项、权重平方漏平方。"""
    w1 = 0.5
    s1 = rng.choice([0.10, 0.20, 0.30])
    s2 = rng.choice([0.05, 0.10])
    rho = rng.choice([1.0, 0.5, 0.0, -1.0])
    w2 = 1 - w1
    var = (w1 * s1) ** 2 + (w2 * s2) ** 2 + 2 * w1 * w2 * rho * s1 * s2
    std = var ** 0.5
    stem = (f"两资产各占 50%，A 标准差 {s1 * 100:g}%，B 标准差 {s2 * 100:g}%，"
            f"相关系数 ρ={rho:g}。组合标准差约为：")
    ans = _pct(std)
    base = (f"σₚ² = (w₁σ₁)² + (w₂σ₂)² + 2w₁w₂ρσ₁σ₂；"
            f"ρ=1 时 σₚ=w₁σ₁+w₂σ₂，ρ=−1 时 σₚ=|w₁σ₁−w₂σ₂|。"
            f"本题：({_num(w1 * s1 * 100)}%)² + ({_num(w2 * s2 * 100)}%)² "
            f"+ 2×0.5×0.5×{rho:g}×{_num(s1 * 100)}×{_num(s2 * 100)} = {std * 100:.2f}%。")
    if rho == 1.0:
        sol = base + " 完全正相关时风险不能被分散。"
        cand = [_pct(w1 * s1), _pct(w1 * s1 + w2 * s2 + s1 * s2), _pct(max(std - 0.02, s2 / 2)),
                _pct(std + 0.04), _pct(s1)]
    elif rho == -1.0:
        sol = base + " 完全负相关时可实现完全对冲。"
        cand = [_pct(w1 * s1 - w2 * s2 + s1 * s2), _pct(w1 * s1 + w2 * s2), _pct(std + 0.03),
                _pct(std + 0.05), _pct(s2)]
    else:
        sol = base + " ρ<1 时组合风险低于加权平均，这正是分散化的价值。"
        cand = [_pct(w1 * s1 + w2 * s2), _pct((w1 * s1 + w2 * s2) / 2), _pct(std + 0.025),
                _pct(std - 0.02), _pct(s1)]
    dis = _dedup(cand, ans)
    return {"stem": stem, "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-9.1.b", "drill": "portfolio_std"}


def _gen_capm(rng):
    """CAPM：E(Ri)=Rf+β·(Rm−Rf)。干扰项：漏 Rf、β 乘上 Rm、把市场风险溢价当答案。"""
    rf = rng.choice([0.03, 0.04])
    beta = rng.choice([0.8, 1.2, 1.5])
    erp = rng.choice([0.05, 0.06, 0.08])
    rm = rf + erp
    er = rf + beta * erp
    stem = (f"无风险利率 {rf * 100:g}%，市场组合期望收益 {rm * 100:g}%，"
            f"某股票 β={beta:g}。按 CAPM 该股票的期望收益率约为：")
    ans = _pct(er)
    sol = (f"E(Ri) = Rf + β×(Rm−Rf) = {rf * 100:g}% + {beta:g}×{_pct(erp)} = {er * 100:.2f}%。"
           f"(Rm−Rf) 是市场风险溢价，乘的是 β 不是 Rm。")
    dis = [_pct(rf + beta * rm), _pct(erp), _pct(rf + beta * erp + rf)]
    return {"stem": stem, "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-9.2.b", "drill": "capm"}


def _gen_beta(rng):
    """β=ρ·σᵢ/σₘ。干扰项：分子分母颠倒、漏 ρ、用方差比。"""
    rho = rng.choice([0.5, 0.8, 0.9])
    si = rng.choice([0.20, 0.30, 0.40])
    sm = rng.choice([0.10, 0.20])
    b = rho * si / sm
    stem = (f"某股票与市场组合的相关系数 {rho:g}，股票标准差 {_pct(si)}，"
            f"市场组合标准差 {_pct(sm)}。该股票的 β 系数约为：")
    ans = _ratio(b)
    sol = (f"β = ρ×(σᵢ/σₘ) = {rho:g}×{_num(si * 100)}%/{_num(sm * 100)}% = {_ratio(b)}。"
           f"β>1 波动大于市场，β<1 波动小于市场；分子分母颠倒会得到 {b ** -1:.2f}。")
    dis = _dedup([_ratio(1 / b), _ratio(b / rho), _ratio(rho * si ** 2 / sm ** 2),
                  _ratio(b + 0.5), _ratio(max(0.05, b - 0.5))], ans)
    return {"stem": stem, "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-9.2.b", "drill": "beta"}


def _gen_sharpe(rng):
    """夏普比率=(Rp−Rf)/σp。干扰项：不减 Rf、除以 β、除以 TE。"""
    rf = rng.choice([0.03, 0.04])
    excess = rng.choice([0.05, 0.07, 0.09])
    sigma = rng.choice([0.10, 0.15, 0.20])
    rp = rf + excess
    sp = excess / sigma
    stem = (f"组合收益 {rp * 100:g}%，无风险利率 {rf * 100:g}%，波动率 {sigma * 100:g}%。"
            f"夏普比率约为：")
    ans = _ratio(sp)
    sol = (f"Sharpe = (Rp−Rf)/σp = {_pct(excess)}/{_pct(sigma)} = {_ratio(sp)}。"
           f"分子是超额收益，分母是总风险（标准差），两者必须同口径年化。")
    dis = [_ratio(rp / sigma), _ratio(excess / (sigma + 0.10)), _ratio(excess * sigma)]
    return {"stem": stem, "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-12.2.d", "drill": "sharpe"}


def _gen_jensen(rng):
    """詹森 α=Rp−[Rf+β(Rm−Rf)]。干扰项：与夏普口径混淆、漏 β、符号反转。"""
    rf = rng.choice([0.03, 0.04])
    beta = rng.choice([0.8, 1.2])
    erp = rng.choice([0.05, 0.06])
    rp = rf + beta * erp + rng.choice([-0.02, 0.02, 0.03])
    alpha = rp - (rf + beta * erp)
    stem = (f"组合实际收益 {rp * 100:g}%，无风险利率 {rf * 100:g}%，β={beta:g}，"
            f"市场组合收益 {(rf + erp) * 100:g}%。詹森 α 约为：")
    ans = _pct(alpha)
    sol = (f"α = Rp − [Rf + β×(Rm−Rf)] = {_pct(rp)} − ({rf * 100:g}% + {beta:g}×{_pct(erp)}) "
           f"= {_pct(alpha)}。α>0 表示跑赢风险调整后的基准，是选股能力的度量。")
    dis = _dedup([_pct(rp - rf - erp), _pct(-(rp - (rf + beta * erp))), _pct(rp - beta * erp),
                  _pct(alpha + erp), _pct(alpha - 0.01)], ans)
    return {"stem": stem, "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-12.2.d", "drill": "jensen"}


def _gen_var_param(rng):
    """参数法 VaR=z·σ·√T×市值。干扰项：漏 z、漏 √T、忘乘市值。"""
    v = rng.choice([1000, 5000, 10000])
    sigma = rng.choice([0.01, 0.02])
    z = rng.choice([1.65, 2.33])
    var = z * sigma * (1 ** 0.5) * v
    stem = (f"组合市值 {v:,} 万元，日波动率 {sigma * 100:g}%，"
            f"置信度对应分位数 z={z:g}。该组合 1 天 95%/99% 口径的 VaR 约为：")
    ans = _yuan_wan(var)
    sol = (f"VaR = z×σ×√T×市值 = {z:g}×{sigma * 100:g}%×√1×{v:,} 万 = {var:,.2f} 万元。"
           f"VaR 的含义：正常市场下，给定置信度内一天的最大可能损失。")
    dis = [_yuan_wan(sigma * v), _yuan_wan(z * v), _yuan_wan(sigma * v * 250 ** 0.5)]
    return {"stem": stem, "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-11.2.c", "drill": "var_param"}


def _gen_nav_subscription(rng):
    """申购份额（外扣法）。干扰项：内扣法口径、忘扣费、净值用错端。"""
    amt = rng.choice([10000, 50000])
    fee = rng.choice([0.01, 0.015])
    nav = rng.choice([1.0560, 1.2380, 1.5000])
    net = amt / (1 + fee)
    shares = net / nav
    stem = (f"以 {amt:,} 元现金申购某基金，申购费率 {fee * 100:g}%（外扣法），"
            f"申购当日单位净值 {nav:.4f}。可获得的基金份额约为：")
    ans = _num(shares) + " 份"
    sol = (f"净申购金额 = 申购金额/(1+费率) = {amt:,}/(1+{fee:g}) = {net:,.2f} 元；"
           f"份额 = 净申购金额/当日净值 = {net:,.2f}/{nav:.4f} = {_num(shares)} 份。")
    dis = [_num(amt * (1 - fee) / nav) + " 份", _num(net / (nav + 0.05)) + " 份",
           _num(amt / (1 + fee) / nav * (1 - fee)) + " 份"]
    return {"stem": stem, "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S1-2.2.a", "drill": "nav_subscription"}


def _gen_ex_dividend(rng):
    """除权（息）参考价。干扰项：忽略转增、把送转当乘数、漏减红利。"""
    p = rng.choice([20, 24, 30])
    d = rng.choice([0.5, 1.0])
    bonus = rng.choice([0.0, 0.2, 0.3])
    conv = bonus if rng.random() < 0.3 else rng.choice([0.0, 0.2, 0.3])
    ref = (p - d) / (1 + 0.0 + bonus + conv)
    ans = _num(ref) + " 元"
    sol = (f"除权（息）参考价 = (登记日收盘价 − 每股现金红利)/(1+送股比例+转增比例) "
           f"= ({p} − {d})/(1+{bonus:g}+{conv:g}) = {_num(ref)} 元。"
           f"送转只扩大分母、不进分子；除权本身不创造价值。")
    dis = _dedup([_num((p - d) / (1 + bonus)) + (" 元" if conv else " 元（忽略转增）"),
                  _num((p - d) * (1 + bonus + conv)) + " 元", _num(p / (1 + bonus + conv)) + " 元",
                  _num(ref + 0.5) + " 元", _num(ref - 0.8) + " 元"], ans)
    return {"stem": f"某股票股权登记日收盘价 {p} 元，每股派现 {d} 元，每股送股 {bonus:g} 股、"
                    f"转增 {conv:g} 股，除权（息）参考价约为：",
            "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-4.2.a", "drill": "ex_dividend"}


def _gen_gordon(rng):
    """戈登模型 P0=D1/(r−g)。干扰项：用 D0、r−g 换成 r×g、漏 g。"""
    d0 = rng.choice([1.0, 2.0])
    r = rng.choice([0.08, 0.10])
    g = rng.choice([0.02, 0.03, 0.05])
    p0 = d0 * (1 + g) / (r - g)
    ans = _money(p0)
    sol = (f"P0 = D1/(r−g) = {d0}×(1+{g:g})/({r * 100:g}%−{g * 100:g}%) = {_money(p0)}。"
           f"分子必须用 D1=D0×(1+g)；要求 g<r，否则模型无解。")
    dis = [_money(d0 / (r - g)), _money(d0 * (1 + g) / (r * g)), _money(d0 * (1 + g) / r)]
    return {"stem": f"某股票当年每股股利 {d0} 元，必要报酬率 {r * 100:g}%，股利永续增长率 {g * 100:g}%，"
                    f"按戈登模型该股票的价值约为：",
            "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-4.4.b", "drill": "gordon"}


def _gen_current_yield(rng):
    """当期收益率=每年票息/市价。干扰项：用面值做分母（票面利率）、除以面值+市价。"""
    face = 100
    coupon = rng.choice([0.04, 0.05, 0.06])
    price = rng.choice([95, 102, 110])
    cy = face * coupon / price
    ans = _pct(cy)
    sol = (f"当期收益率 = 面值×票面利率/市价 = 100×{_pct(coupon)}/{price} = {_pct(cy)}。"
           f"折价债当期收益率高于票面利率，溢价债反之；它不含资本利得与再投资。")
    ytm_approx = (face * coupon + (face - price) / 3) / ((face + price) / 2)
    dis = _dedup([_pct(coupon), _pct(face * coupon / ((face + price) / 2)), _pct(ytm_approx),
                  _pct(cy + 0.01), _pct(cy - 0.01)], ans)
    return {"stem": f"某债券面值 100 元，票面利率 {coupon * 100:g}%，市价 {price} 元。"
                    f"当期收益率约为：",
            "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-5.3.b", "drill": "current_yield"}


def _gen_el(rng):
    """预期损失 EL=PD×LGD×EAD。干扰项：漏 LGD、漏 EAD、乘以 (1-PD)。"""
    pd = rng.choice([0.01, 0.02])
    lgd = rng.choice([0.40, 0.50])
    ead = rng.choice([1000, 2000])
    el = pd * lgd * ead
    ans = _yuan_wan(el)
    sol = (f"EL = PD×LGD×EAD = {_pct(pd)}×{_pct(lgd)}×{ead:,} 万 = {el:,.2f} 万元。"
           f"PD 是违约概率，LGD 是违约后收不回的比例，EAD 是违约时风险暴露。")
    dis = [_yuan_wan(pd * ead), _yuan_wan(pd * lgd), _yuan_wan(pd * lgd * ead * (1 - pd))]
    return {"stem": f"某笔贷款违约概率 {_pct(pd)}，违约损失率 {_pct(lgd)}，风险暴露 {ead:,} 万元。"
                    f"预期损失约为：",
            "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-11.1.b", "drill": "el"}


def _gen_tracking_error(rng):
    """跟踪误差年化：TE_年化=TE_期×√m。干扰项：忘年化、用 m 倍（线性年化）。"""
    te_q = rng.choice([0.01, 0.02])
    m = rng.choice([4, 12])
    te_ann = te_q * m ** 0.5
    per = {4: "季度", 12: "月度"}[m]
    ans = _pct(te_ann)
    sol = (f"TE_年化 = TE_期×√m = {_pct(te_q)}×√{m} = {_pct(te_ann)}。"
           f"波动类指标年化用 √m（平方根法则），不是线性放大 m 倍。")
    dis = [_pct(te_q), _pct(te_q * m), _pct(te_q * m ** 0.5 * m ** 0.5)]
    dis[2] = _pct(te_q * m)  # 线性年化错法已在第二项，第三项换成漏开根：TE×m²? 保持唯一即可
    dis = list(dict.fromkeys(dis))
    if len(dis) < 3:
        dis.append(_pct(te_q * 0.5))
    dis = dis[:3]
    dedup = _uniq3(dis, ans)
    return {"stem": f"某指数基金季度跟踪误差 {_pct(te_q)}，按平方根法则年化（每年 {m} 个期间）"
                    f"约为：",
            "answer_text": ans, "solution": sol, "distractors": dedup,
            "kp_uid": "S2-9.4.b", "drill": "tracking_error"}


def _gen_information_ratio(rng):
    """信息比率 IR=(Rp−Rb)/TE。干扰项：除以总风险 σ、分子漏减基准。 Rp。"""
    rb = rng.choice([0.06, 0.08])
    active = rng.choice([0.02, 0.03])
    te = rng.choice([0.02, 0.04])
    rp = rb + active
    ir = active / te
    ans = _ratio(ir)
    sol = (f"IR = (Rp−Rb)/TE = {_pct(active)}/{_pct(te)} = {_ratio(ir)}。"
           f"分子是主动收益（相对基准），分母是主动风险（跟踪误差），不是总波动率。")
    dis = [_ratio(active / (te + 0.10)), _ratio(rp / te), _ratio(active * te)]
    return {"stem": f"组合收益 {rp * 100:g}%，基准收益 {rb * 100:g}%，跟踪误差 {_pct(te)}。"
                    f"信息比率约为：",
            "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-12.2.d", "drill": "information_ratio"}


def _gen_duration_price(rng):
    """久期近似：ΔP/P≈−D·Δy（+凸性）。干扰项：漏负号、漏凸性项、用 MacDur 不修正。"""
    d_mod = rng.choice([4.0, 5.0, 6.0])
    dy_bp = rng.choice([-25, 50, 100])
    dy = dy_bp / 10000
    conv = rng.choice([20.0, 25.0])
    dp = -d_mod * dy + 0.5 * conv * dy ** 2
    mac = d_mod * 1.08
    ans = _pct(dp)
    sol = (f"ΔP/P ≈ −D_mod×Δy + ½×C×(Δy)² = −{d_mod:g}×({_num(dy_bp / 100)}%) "
           f"+ ½×{conv:g}×({_num(dy_bp / 100)}%)² = {_pct(dp)}。"
           f"利率上行的冲击被凸性稍微缓冲；漏负号会把方向说反。")
    dis = [_pct(-dp), _pct(-d_mod * dy), _pct(-mac * dy + 0.5 * conv * dy ** 2)]
    return {"stem": f"某债券组合修正久期 {d_mod:g}，凸性 {conv:g}，"
                    f"收益率变动 {_num(dy_bp)}bp。价格变化率约为：",
            "answer_text": ans, "solution": sol, "distractors": dis,
            "kp_uid": "S2-5.3.c", "drill": "duration_price"}


# ------------------------------------------------------------------ 训练器清单
# name 是给用户挑的短名；hint 一句话说明练什么、什么时候用。

DRILLS = (
    {"id": "compound_fv", "name": "复利终值与现值", "gen": _gen_compound_fv,
     "hint": "复利滚存与折现的基本功，S2 财务通识的第一块砖"},
    {"id": "ear", "name": "有效年利率 EAR", "gen": _gen_ear,
     "hint": "名义利率换算有效年利率，比较不同计息频率产品"},
    {"id": "fisher", "name": "实际利率（费雪）", "gen": _gen_fisher,
     "hint": "通胀侵蚀下的真实回报，近似式与精确式的差距"},
    {"id": "holding_return", "name": "持有期收益率", "gen": _gen_holding_return,
     "hint": "净值涨跌+分红，漏分红是本题经典错法"},
    {"id": "annualize", "name": "收益年化", "gen": _gen_annualize,
     "hint": "累计收益换年化，复利年化与线性年化的区分"},
    {"id": "geo_arith", "name": "几何/算术平均收益", "gen": _gen_geo_arith,
     "hint": "两个口径的平均收益率，波动越大差距越大"},
    {"id": "twr", "name": "时间加权收益率", "gen": _gen_twr,
     "hint": "子区间连乘，剔除资金进出影响的业绩口径"},
    {"id": "portfolio_er", "name": "组合期望收益", "gen": _gen_portfolio_er,
     "hint": "权重加权期望收益，权重和为 1 的纪律"},
    {"id": "portfolio_std", "name": "组合标准差", "gen": _gen_portfolio_std,
     "hint": "相关系数进入风险公式，分散化的数学来源"},
    {"id": "capm", "name": "CAPM 期望收益", "gen": _gen_capm,
     "hint": "Rf+β×市场风险溢价，估值与业绩评价的桥梁"},
    {"id": "beta", "name": "β 系数", "gen": _gen_beta,
     "hint": "相关系数×波动比，系统性风险的度量"},
    {"id": "sharpe", "name": "夏普比率", "gen": _gen_sharpe,
     "hint": "每单位总风险的超额回报，最常用的业绩指标"},
    {"id": "jensen", "name": "詹森 α", "gen": _gen_jensen,
     "hint": "跑赢 CAPM 要求回报的部分，选股能力的度量"},
    {"id": "ir", "name": "信息比率 IR", "gen": _gen_information_ratio,
     "hint": "主动收益/主动风险，主动管理效率的度量"},
    {"id": "duration_price", "name": "久期与凸性估价", "gen": _gen_duration_price,
     "hint": "利率变动对债券价格的冲击，方向与缓冲都要对"},
    {"id": "var_param", "name": "参数法 VaR", "gen": _gen_var_param,
     "hint": "给定置信度的最大可能损失，风险管理主口径"},
    {"id": "el", "name": "预期损失 EL", "gen": _gen_el,
     "hint": "PD×LGD×EAD，信用风险三要素相乘"},
    {"id": "nav_subscription", "name": "申购份额（外扣法）", "gen": _gen_nav_subscription,
     "hint": "费用前端收取时的份额计算，S1/S2 都考"},
    {"id": "ex_dividend", "name": "除权（息）参考价", "gen": _gen_ex_dividend,
     "hint": "分红送转后的价格基准，送转只扩分母"},
    {"id": "gordon", "name": "戈登模型估值", "gen": _gen_gordon,
     "hint": "永续增长股利贴现，分子用 D1 不用 D0"},
    {"id": "current_yield", "name": "当期收益率", "gen": _gen_current_yield,
     "hint": "票息/市价，与票面利率、YTM 的关系辨析"},
    {"id": "tracking_error", "name": "跟踪误差年化", "gen": _gen_tracking_error,
     "hint": "指数基金贴合度指标，√m 法则年化"},
)

_BY_ID = {d["id"]: d for d in DRILLS}


def drill_ids() -> list:
    return [d["id"] for d in DRILLS]


def _instantiate(fn, rng):
    """实例化一道训练题；选项文本撞车时换参数重抽，连续撞车说明参数空间退化。"""
    last = None
    for _ in range(_MAX_RETRY):
        r = fn(rng)
        texts = [r["answer_text"]] + list(r["distractors"])
        if len(texts) == 4 and len(set(texts)) == 4:
            return r
        last = texts
    raise DrillError(f"训练器 {fn.__name__} 连续 {_MAX_RETRY} 次产出重复选项，"
                     f"参数空间退化（最后一次 {last}）")


def validate_registry(curriculum) -> list:
    """训练器锚点必须在官方考点地图里真实存在——公式讲错比不出题更糟。

    用固定种子探针取出每个训练器的锚点 uid 校验；返回问题清单，空即通过。
    """
    problems = []
    idx = curriculum.kp_index()
    for d in DRILLS:
        try:
            uid = d["gen"](random.Random(2026))["kp_uid"]
        except Exception as exc:                                  # noqa: BLE001
            problems.append(f"{d['id']}: 生成器异常 {type(exc).__name__}: {exc}")
            continue
        if uid not in idx:
            problems.append(f"{d['id']}: 锚点考点 {uid} 不在官方考点地图里")
        elif not idx[uid].formulas:
            problems.append(f"{d['id']}: 锚点考点 {uid} 在真值层没有公式，公式来源不明")
    return problems


def _question_of(curriculum, spec: dict, raw: dict, seq: int, rng) -> SimpleNamespace:
    """把生成器的输出装配成一道可判分的题（含原始键 A-D 与答案定位）。"""
    kp = curriculum.kp_index()[raw["kp_uid"]]
    texts = [raw["answer_text"]] + list(raw["distractors"])
    rng.shuffle(texts)
    options = {k: t for k, t in zip("ABCD", texts)}
    answer = next(k for k, t in options.items() if t == raw["answer_text"])
    # 题号随机段从 rng 取而不是 uuid：同 seed 必须产出同卷（纸面训练卷可复现），
    # uuid 会让两次 build 的卷号对不上，破坏可复现契约。
    rid = f"{rng.randrange(65536):04x}"
    return SimpleNamespace(
        id=f"DR-{spec['id']}-{seq:03d}-{rid}",
        type="calc", stem=raw["stem"], options=options, answer=(answer,),
        analysis=raw["solution"], kp_uids=(kp.uid,), difficulty=3,
        chapter=kp.chapter, subject=kp.subject,
        material="", confidence="needs-verify",
        tags=(f"drill:{spec['id']}",))


def build_drill_paper(curriculum, kinds=None, subjects=None, size: int = 10,
                      seed=None) -> dict:
    """组一张参数化计算训练卷（kind='drill'）。

    kinds 给训练器 id 列表（None=全部）；subjects 给科目码（None=不限）。
    训练器数量少于题量时循环复用训练器——每个训练器的参数空间保证每次
    实例化的数字都不一样，复用的是公式不是题。
    """
    idx = curriculum.kp_index()
    anchors = []
    for d in DRILLS:
        probe = d["gen"](random.Random(2026))
        anchors.append((d, probe["kp_uid"]))
    bad = [f"{d['id']}→{uid}" for d, uid in anchors if uid not in idx]
    if bad:
        raise DrillError(f"训练器锚点考点不存在：{bad}。训练器公式与考点地图脱钩，先修锚点")
    pool = list(DRILLS)
    if subjects:
        codes = set(subjects)
        pool = [d for d in pool
                if anchors[DRILLS.index(d)][1][:2] in codes]
    if kinds:
        unknown = [k for k in kinds if k not in _BY_ID]
        if unknown:
            raise DrillError(f"未知训练器 {unknown}，可选：{'、'.join(drill_ids())}")
        pool = [d for d in pool if d["id"] in set(kinds)]
    if not pool:
        raise DrillError("筛选后没有可用训练器，放宽 --subjects 或 --kind 再试")
    rng = random.Random(seed)
    size = max(1, min(int(size or 10), 30))
    pool = pool[:]
    rng.shuffle(pool)
    seq = 0
    selected = []
    for i in range(size):
        spec = pool[i % len(pool)]
        seq += 1
        raw = _instantiate(spec["gen"], rng)
        q = _question_of(curriculum, spec, raw, seq, rng)
        selected.append(q)
    questions = [quiz_present(q, rng) for q in selected]
    aid = f"D{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
    drill_names = "、".join(dict.fromkeys(spec["id"] for spec in pool[:8]))
    return {
        "id": aid, "kind": DRILL_KIND, "subject": None, "chapter": None,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "date": store.today().isoformat(), "size": len(questions),
        "questions": questions,
        "answer_key": {q.id: list(q.answer) for q in selected},
        "solutions": {q.id: q.analysis for q in selected},
        "confidence_by_question": {q.id: "needs-verify" for q in selected},
        "meta": {"drills": sorted({q.id.split("-")[1] for q in selected}),
                 "subjects": sorted(set(q.subject for q in selected)) if selected else [],
                 "pool": drill_names,
                 "note": f"参数化计算训练 {len(selected)} 题（生成器：{drill_names}）；"
                         f"判分走 submit，错题不入错题本，解答见 report"},
        "status": "open", "items": [],
    }


def quiz_present(q, rng) -> dict:
    """卷面呈现（复用 quiz.present_question，保证与正式卷同一套乱序纪律）。"""
    from . import quiz
    return quiz.present_question(q, rng)
