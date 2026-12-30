# -*- coding: utf-8 -*-
"""
组合X光透视引擎（v10.5）— 穿透基金组合，基于最新披露的报告期
十大重仓做集中度与分散化诊断。纯标准库、离线可跑。
报告期文案由 fund_advisor_paths.data_quarter_display() 从数据 meta 反查，
不锁死在某一个季度（v12.2 起支持 2026Q3 及之后的每个季度）。

能力：
  - 个股穿透：客户各基金按权重合成"穿透持股"，输出 Top 持仓 + 可见口径 HHI
  - 基金间重叠：两两基金十大重仓股重叠度（交集个数 / Jaccard）
  - 经理/公司集中度：同一基金经理 / 同一基金公司占组合比例 → 单点依赖警报
  - 风格/行业暴露：按经理库投资风格与行业标签聚合组合暴露
  - 多样化评分（0-100）+ 分级警示 + 中文可执行建议

诚实声明（输出中如实标注）：
  - 穿透仅基于各基金前十大重仓（可见重仓口径），实际持仓更分散；
  - 未命中持仓库的基金列入 unmatched，不参与穿透聚合。
"""
from __future__ import annotations

import sys
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional

_SCRIPTS = Path(__file__).resolve().parents[1]
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from fund_advisor_paths import (  # noqa: E402
    data_asof,
    data_quarter_display,
    load_json_data,
    normalize_holdings,
)

__all__ = ["xray_portfolio", "format_xray_report"]


def _fallback_asof(data_dir=None) -> str:
    """持仓库 meta 缺 asof 时的兜底报告期文案（跟着数据/披露法规走，不写死季度）。"""
    q = data_quarter_display(data_dir)
    d = data_asof(data_dir)
    return f"{d}（{q}）" if d and q else (d or q or "最新披露报告期")


def _fund_weight(f: Dict, total_known: float) -> float:
    """单基金组合权重：显式 weight > amount 占比 > 等权（在已匹配基金内）"""
    w = f.get("weight")
    if isinstance(w, (int, float)) and w > 0:
        return float(w) / 100.0 if w > 1 else float(w)  # 40 → 0.4；0.4 → 0.4
    amt = f.get("amount")
    if isinstance(amt, (int, float)) and amt > 0 and total_known > 0:
        return float(amt) / total_known
    return -1.0  # 交由调用方等权分配


def xray_portfolio(funds: List[Dict], data_dir=None) -> Dict:
    """组合X光透视。

    Args:
        funds: [{"code": "001924", "weight": 40, "amount": 40000}, ...]
               weight（百分比或小数）优先于 amount；两者皆缺省时已匹配基金等权。
        data_dir: 自定义数据目录（默认 skill data/）
    Returns:
        dict: matched/unmatched/penetration(top持股+HHI)/overlap/manager_concentration/
              company_concentration/style_exposure/sector_exposure/diversification/
              warnings/suggestions/asof/disclaimer
    """
    if not funds:
        return {"degraded": True, "note": "未提供基金列表", "warnings": [], "suggestions": []}

    # ── 加载持仓库（最新披露报告期重仓）与经理库 ────────────────
    try:
        if data_dir:
            data = load_json_data(str(Path(data_dir) / "holdings_database.json"))
        else:
            data = load_json_data("holdings_database.json")
        rows = normalize_holdings(data)
        asof = ((data.get("m") or data.get("meta") or {}).get("asof")) \
            or _fallback_asof(data_dir)
    except Exception:
        rows, asof = [], _fallback_asof(data_dir)
    if not rows:
        return {"degraded": True, "note": "持仓库为空/占位，请先运行 scripts/update_data.py full",
                "warnings": [], "suggestions": []}

    styles: Dict[str, Dict] = {}
    try:
        mgr = load_json_data("fund_managers_distilled.json")
        for it in (mgr.get("items") or []):
            nm = (it.get("name") or "").strip()
            if nm:
                styles[nm] = {
                    "style": it.get("investment_style") or "",
                    "sectors": it.get("sectors") or [],
                }
    except Exception:
        pass

    # 持仓库按基金分组
    by_fund: Dict[str, Dict] = {}
    for r in rows:
        by_fund.setdefault(r["fund_code"], {
            "fund_name": r["fund_name"], "manager": r["manager_name"],
            "company": r["company_name"], "stocks": [],
        })
        try:
            w = float(r.get("weight") or 0)
        except (TypeError, ValueError):
            w = 0.0
        by_fund[r["fund_code"]]["stocks"].append((r["stock_code"], r["stock_name"], w))

    # ── 匹配客户基金 ────────────────────────────────────────
    matched: List[Dict] = []
    unmatched: List[str] = []
    for f in funds:
        code = str(f.get("code", "")).strip().zfill(6)
        info = by_fund.get(code)
        if info:
            matched.append({"input": f, "code": code, **info})
        else:
            unmatched.append(code)

    if not matched:
        return {"degraded": True,
                "note": "所查基金均不在持仓库（仅收录经理现任基金重仓），无法穿透",
                "unmatched": unmatched, "warnings": [], "suggestions": []}

    total_amount = sum(float(f.get("amount") or 0) for f in (x["input"] for x in matched)
                       if isinstance(f.get("amount"), (int, float)))
    n = len(matched)
    for m in matched:
        w = _fund_weight(m["input"], total_amount)
        if w < 0:
            w = 1.0 / n
        m["w"] = min(max(w, 0.0), 1.0)
    wsum = sum(m["w"] for m in matched)
    if wsum <= 0:
        for m in matched:
            m["w"] = 1.0 / n
    elif abs(wsum - 1.0) > 1e-6:
        for m in matched:
            m["w"] /= wsum

    # ── 1. 个股穿透（可见重仓口径） ─────────────────────────
    stock_agg: Dict[str, Dict] = {}
    for m in matched:
        for sc, sn, sw in m["stocks"]:
            eff = m["w"] * sw / 100.0  # 组合口径有效占比
            d = stock_agg.setdefault(sc, {"name": sn, "eff": 0.0, "funds": []})
            d["eff"] += eff
            d["funds"].append(m["code"])
    top_stocks = sorted(
        ({"code": c, "name": d["name"], "portfolio_pct": round(d["eff"] * 100, 2),
          "held_by": sorted(set(d["funds"]))} for c, d in stock_agg.items()),
        key=lambda x: -x["portfolio_pct"])
    visible_coverage = sum(
        m["w"] * sum(sw for _, _, sw in m["stocks"]) / 100.0 for m in matched)
    stock_hhi = sum((t["portfolio_pct"] / 100.0) ** 2 for t in top_stocks)

    # ── 2. 基金间重仓重叠 ──────────────────────────────────
    overlaps = []
    for i in range(n):
        for j in range(i + 1, n):
            a = {sc for sc, _, _ in matched[i]["stocks"]}
            b = {sc for sc, _, _ in matched[j]["stocks"]}
            inter = a & b
            union = a | b
            overlaps.append({
                "pair": [matched[i]["code"], matched[j]["code"]],
                "common": len(inter),
                "jaccard": round(len(inter) / len(union), 3) if union else 0.0,
                "names": sorted({sn for sc, sn, _ in matched[i]["stocks"] if sc in inter})[:5],
            })
    overlaps.sort(key=lambda x: (-x["common"], -x["jaccard"]))
    mean_overlap = sum(o["jaccard"] for o in overlaps) / len(overlaps) if overlaps else 0.0

    # ── 3. 经理 / 公司集中度 ────────────────────────────────
    def _concentrate(key: str) -> Dict:
        acc: Dict[str, float] = {}
        for m in matched:
            k = (m.get(key) or "未知").strip()
            acc[k] = acc.get(k, 0.0) + m["w"]
        return {k: round(v, 4) for k, v in sorted(acc.items(), key=lambda x: -x[1])}

    manager_conc = _concentrate("manager")
    company_conc = _concentrate("company")

    # ── 4. 风格 / 行业暴露 ──────────────────────────────────
    style_exp: Dict[str, float] = {}
    sector_exp: Dict[str, float] = {}
    for m in matched:
        info = styles.get((m["manager"] or "").strip(), {})
        st = info.get("style") or "未知风格"
        style_exp[st] = style_exp.get(st, 0.0) + m["w"]
        for sec in (info.get("sectors") or [])[:6]:
            sector_exp[sec] = sector_exp.get(sec, 0.0) + m["w"]
    style_exposure = {k: round(v, 4) for k, v in sorted(style_exp.items(), key=lambda x: -x[1])}
    sector_exposure = {k: round(v, 4) for k, v in
                       sorted(sector_exp.items(), key=lambda x: -x[1])[:8]}

    # ── 5. 多样化评分（可解释扣分制） ────────────────────────
    warnings: List[str] = []
    suggestions: List[str] = []
    score = 100.0
    # 5a. 个股集中度：HHI 0.02（约 50 只等效）为佳，0.10（10 只等效）记满分
    hhi_pen = min(35.0, max(0.0, (stock_hhi - 0.02) / 0.08 * 35.0))
    score -= hhi_pen
    if stock_hhi > 0.04:
        warnings.append(f"穿透后个股集中度偏高（可见口径 HHI={stock_hhi:.3f}，"
                        f"等效独立持股约 {int(round(1 / max(stock_hhi, 1e-9)))} 只）")
        top1 = top_stocks[0] if top_stocks else None
        if top1 and top1["portfolio_pct"] >= 5:
            suggestions.append(f"重仓股 {top1['name']} 穿透后占组合 {top1['portfolio_pct']:.1f}%，"
                               "考虑替换部分持仓以稀释单一个股敞口")
    # 5b. 基金间重叠
    ovl_pen = min(20.0, mean_overlap * 60.0)
    score -= ovl_pen
    if overlaps and overlaps[0]["common"] >= 5:
        o = overlaps[0]
        shared = "、".join(o["names"][:3]) or "多只重仓股"
        warnings.append(f"基金 {o['pair'][0]} 与 {o['pair'][1]} 十大重仓重叠 {o['common']} 只"
                        f"（如 {shared}），两仓实为接近的重复暴露")
        suggestions.append(f"{o['pair'][0]} 与 {o['pair'][1]} 重叠度高，二选一或替换其一即可"
                           "降低伪分散")
    # 5c. 经理/公司单点依赖
    mgr_pen = comp_pen = 0.0
    if manager_conc:
        tm, wm = next(iter(manager_conc.items()))
        if wm >= 0.5:
            mgr_pen = 15.0
            warnings.append(f"组合 {wm*100:.0f}% 仓位出自同一基金经理（{tm}），经理个人是该组合最大单点风险")
            suggestions.append(f"将 {tm} 管理的产品降至组合 40% 以内，或补入其他经理的产品")
        elif wm >= 0.35:
            mgr_pen = 8.0
            warnings.append(f"组合 {wm*100:.0f}% 仓位集中于经理 {tm}，需关注其离任/风格漂移信号（可用跟仓监控）")
    if company_conc:
        tc, wc = next(iter(company_conc.items()))
        if wc >= 0.6:
            comp_pen = 10.0
            warnings.append(f"组合 {wc*100:.0f}% 仓位属同一家公司（{tc}），公司层面的投研/合规风险未分散")
            suggestions.append(f"跨公司分散：将 {tc} 占比降至 50% 以下")
    score -= mgr_pen + comp_pen
    # 5d. 基金数量
    if n == 1:
        score -= 20.0
        warnings.append("组合仅 1 只基金，无分散可言")
    elif n == 2:
        score -= 8.0
    score = round(min(100.0, max(0.0, score)), 1)
    if score >= 80:
        level = "分散良好"
    elif score >= 60:
        level = "基本分散"
    elif score >= 40:
        level = "集中度偏高"
    else:
        level = "高度集中"
    if not suggestions:
        suggestions.append("组合集中度可接受，按既定再平衡纪律（±5% 偏离触发）定期检视即可")

    return {
        "degraded": False,
        "asof": asof,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "matched_funds": [{"code": m["code"], "name": m["fund_name"], "weight": round(m["w"], 4),
                           "manager": m["manager"], "company": m["company"]} for m in matched],
        "unmatched": unmatched,
        "penetration": {
            "top_stocks": top_stocks[:10],
            "stock_hhi_visible": round(stock_hhi, 4),
            "visible_coverage_pct": round(visible_coverage * 100, 1),
            "note": f"仅基于各基金前十大重仓（可见仓位约 {visible_coverage*100:.0f}%），"
                    "实际持仓更分散；HHI 为可见口径",
        },
        "overlap": {"pairs_top": overlaps[:5], "mean_jaccard": round(mean_overlap, 3),
                    "pair_count": len(overlaps)},
        "manager_concentration": manager_conc,
        "company_concentration": company_conc,
        "style_exposure": style_exposure,
        "sector_exposure": sector_exposure,
        "diversification": {"score": score, "level": level,
                            "deductions": {"stock_hhi": round(hhi_pen, 1),
                                           "overlap": round(ovl_pen, 1),
                                           "manager": mgr_pen, "company": comp_pen}},
        "warnings": warnings,
        "suggestions": suggestions,
        "disclaimer": "⚠️ X光透视基于公开披露的十大重仓（可见口径），仅供学习参考，不构成投资建议",
    }


def format_xray_report(result: Dict) -> str:
    """中文可读 X 光报告"""
    if result.get("degraded"):
        return f"⚠️ 组合X光降级：{result.get('note', '数据不足')}"
    lines = [f"🩻 组合X光透视  |  报告期 {result.get('asof', '')}  |  {result['generated_at']}",
             "=" * 60]
    div = result["diversification"]
    lines.append(f"【多样化评分】{div['score']}/100（{div['level']}）")
    pen = result["matched_funds"]
    lines.append(f"【参与穿透基金】{len(pen)} 只"
                 + (f"（未匹配 {len(result['unmatched'])} 只: {','.join(result['unmatched'][:5])}）"
                    if result.get("unmatched") else ""))
    for m in pen:
        lines.append(f"  · {m['code']} {m['name']} {m['weight']*100:.0f}%（{m['manager']}）")
    pt = result["penetration"]
    lines.append(f"【穿透持股 TOP】可见口径 HHI={pt['stock_hhi_visible']}")
    for s in pt["top_stocks"][:5]:
        lines.append(f"  · {s['name']}: 组合口径 {s['portfolio_pct']}%（{len(s['held_by'])} 只基金持有）")
    ov = result["overlap"]
    if ov["pairs_top"]:
        lines.append("【基金间重叠】")
        for o in ov["pairs_top"][:3]:
            if o["common"]:
                lines.append(f"  · {o['pair'][0]} ↔ {o['pair'][1]}: 重叠 {o['common']} 只")
    if result["manager_concentration"]:
        lines.append("【经理集中度】" + "；".join(
            f"{k} {v*100:.0f}%" for k, v in list(result["manager_concentration"].items())[:3]))
    if result["style_exposure"]:
        lines.append("【风格暴露】" + "；".join(
            f"{k} {v*100:.0f}%" for k, v in list(result["style_exposure"].items())[:4]))
    for w in result["warnings"]:
        lines.append(f"⚠️ {w}")
    lines.append("【建议】")
    for i, s in enumerate(result["suggestions"], 1):
        lines.append(f"  {i}. {s}")
    lines.append(result["disclaimer"])
    return "\n".join(lines)


if __name__ == "__main__":
    import json as _json
    demo = xray_portfolio([{"code": "001924"}, {"code": "110022"}])
    print(format_xray_report(demo))
