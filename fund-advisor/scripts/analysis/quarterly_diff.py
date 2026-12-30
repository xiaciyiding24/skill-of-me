# -*- coding: utf-8 -*-
"""季度环比引擎（v12.2）— 用两季重仓快照与两期定报观点做"变化分析"。

X 光透视看的是"某一季长什么样"，本模块回答的是"这一季经理们动了什么"：

  - cross_fund_moves     全市场群体动作：哪些个股被最多基金新进/增持/减持/退出
  - portfolio_drift      组合层面环比：穿透后个股敞口迁移、集中度变化、换手估算、重叠变化
  - manager_activity     单基金/单经理动作：复用跟仓 diff，汇总经理级调仓画像
  - sentiment_shift      观点迁移：上一季 vs 本季的情绪净分与主题热度变化
  - quarterly_review     一站式打包（可带组合），输出结构化结果 + 中文报告

零依赖、离线可跑，只吃 data/holdings_history/*.json 与 data/manager_views.json。

诚实边界（输出内如实标注）：
  - 十大重仓是"披露口径"而非全部持仓，换手/集中度是可见口径的下限估计；
  - 快照只覆盖被采集的基金（规模优先），群体动作是样本内统计，不代表全市场；
  - 两季快照缺失或同季时相关接口诚实返回 degraded，不编造对比。
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from fund_advisor_paths import DATA_DIR, load_json_from, normalize_holdings  # noqa: E402
from analysis.market_pulse import _score_text, _hit_topics  # noqa: E402

__all__ = ['quarters_available', 'resolve_pair', 'cross_fund_moves', 'portfolio_drift',
           'manager_activity', 'sentiment_shift', 'quarterly_review',
           'format_quarterly_report']

DISCLAIMER = ('基于已披露定期报告的十大重仓口径（占净值比例），为可见样本内的变化统计，'
              '非全市场持仓、非投资建议。')


def _zfill6(code: Any) -> str:
    return str(code or '').zfill(6)


def _history_dir(data_dir=None) -> Path:
    return (Path(data_dir) if data_dir else DATA_DIR) / 'holdings_history'


def quarters_available(data_dir=None) -> List[str]:
    """已归档的持仓季度（升序）"""
    hdir = _history_dir(data_dir)
    if not hdir.exists():
        return []
    return sorted(p.stem for p in hdir.glob('*.json') if p.stem)


def resolve_pair(prev: Optional[str] = None, curr: Optional[str] = None,
                 data_dir=None) -> tuple:
    """确定对比的两个季度：缺省取最新两季；不足两季返回 (None, 最新)。"""
    qs = quarters_available(data_dir)
    curr = curr or (qs[-1] if qs else '')
    if prev:
        return prev, curr
    if len(qs) >= 2 and qs[-1] == curr:
        return qs[-2], curr
    if len(qs) >= 2:
        idx = qs.index(curr) if curr in qs else len(qs) - 1
        return (qs[idx - 1], curr) if idx >= 1 else (None, curr)
    return None, curr


def load_quarter_rows(quarter: str, data_dir=None) -> List[Dict[str, Any]]:
    """读取某季度快照并归一化为股票级明细行"""
    path = _history_dir(data_dir) / f'{quarter}.json'
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (json.JSONDecodeError, OSError, ValueError):
        return []
    return normalize_holdings(data)


def _fund_view(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """行 → {fund_code: {stock_code: {name, weight}}}"""
    out: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for r in rows:
        fc = _zfill6(r.get('fund_code'))
        sc = _zfill6(r.get('stock_code'))
        if not fc or not sc:
            continue
        out.setdefault(fc, {})[sc] = {
            'name': r.get('stock_name') or sc,
            'weight': float(r.get('weight') or 0.0),
            'fund_name': r.get('fund_name', ''),
        }
    return out


# ── 1. 群体动作 ────────────────────────────────────────────────
def cross_fund_moves(prev: Optional[str] = None, curr: Optional[str] = None,
                     min_funds: int = 3, limit: int = 15, data_dir=None) -> Dict[str, Any]:
    """两季快照间，被最多基金增持/减持/新进/退出的个股（经理群体的方向感）。

    每只个股统计：持有家数变化、平均占净值比变化、新进/退出家数。
    """
    q_prev, q_curr = resolve_pair(prev, curr, data_dir)
    if not q_curr or not q_prev:
        return {'degraded': True, 'quarters': [q_prev, q_curr],
                'note': '只有一个季度快照，无法做群体环比（下一季刷新后自动可用）'}

    prev_rows = load_quarter_rows(q_prev, data_dir)
    curr_rows = load_quarter_rows(q_curr, data_dir)
    prev_map, curr_map = _fund_view(prev_rows), _fund_view(curr_rows)
    if not prev_map or not curr_map:
        return {'degraded': True, 'quarters': [q_prev, q_curr],
                'note': '快照解析为空，无法对比'}

    stats: Dict[str, Dict[str, Any]] = {}
    names: Dict[str, str] = {}
    for fc, stocks in curr_map.items():
        for sc, s in stocks.items():
            st = stats.setdefault(sc, {'funds_curr': 0, 'funds_prev': 0,
                                       'sum_curr': 0.0, 'sum_prev': 0.0,
                                       'new_funds': 0, 'exit_funds': 0,
                                       'up_funds': 0, 'down_funds': 0})
            st['funds_curr'] += 1
            st['sum_curr'] += s['weight']
            names[sc] = s['name']
            prev_stock = prev_map.get(fc, {}).get(sc)
            if prev_stock is None:
                st['new_funds'] += 1
            else:
                if s['weight'] > prev_stock['weight'] + 0.01:
                    st['up_funds'] += 1
                elif s['weight'] < prev_stock['weight'] - 0.01:
                    st['down_funds'] += 1
    for fc, stocks in prev_map.items():
        for sc, s in stocks.items():
            st = stats.setdefault(sc, {'funds_curr': 0, 'funds_prev': 0,
                                       'sum_curr': 0.0, 'sum_prev': 0.0,
                                       'new_funds': 0, 'exit_funds': 0,
                                       'up_funds': 0, 'down_funds': 0})
            st['funds_prev'] += 1
            st['sum_prev'] += s['weight']
            names.setdefault(sc, s['name'])
            if fc not in curr_map or sc not in curr_map[fc]:
                st['exit_funds'] += 1

    items = []
    for sc, st in stats.items():
        avg_prev = st['sum_prev'] / st['funds_prev'] if st['funds_prev'] else 0.0
        avg_curr = st['sum_curr'] / st['funds_curr'] if st['funds_curr'] else 0.0
        items.append({
            'stock_code': sc, 'stock_name': names.get(sc, sc),
            'funds_prev': st['funds_prev'], 'funds_curr': st['funds_curr'],
            'fund_delta': st['funds_curr'] - st['funds_prev'],
            'avg_weight_prev': round(avg_prev, 2), 'avg_weight_curr': round(avg_curr, 2),
            'avg_weight_delta': round(avg_curr - avg_prev, 2),
            'new_funds': st['new_funds'], 'exit_funds': st['exit_funds'],
            'up_funds': st['up_funds'], 'down_funds': st['down_funds'],
        })

    broad = [x for x in items if max(x['funds_prev'], x['funds_curr']) >= min_funds]
    accumulating = sorted(broad, key=lambda x: (-x['avg_weight_delta'], -x['fund_delta']))[:limit]
    distributing = sorted(broad, key=lambda x: (x['avg_weight_delta'], x['fund_delta']))[:limit]
    fresh = sorted([x for x in items if x['funds_prev'] == 0],
                   key=lambda x: (-x['funds_curr'], -x['avg_weight_curr']))[:limit]
    dropped = sorted([x for x in items if x['funds_curr'] == 0],
                     key=lambda x: (-x['funds_prev'], -x['avg_weight_prev']))[:limit]

    return {
        'degraded': False,
        'quarters': [q_prev, q_curr],
        'sample': {'funds_prev': len(prev_map), 'funds_curr': len(curr_map),
                   'stocks': len(items)},
        'min_funds': min_funds,
        'accumulating': accumulating,
        'distributing': distributing,
        'new_entries': fresh,
        'exits': dropped,
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'disclaimer': DISCLAIMER,
    }


# ── 2. 组合环比 ────────────────────────────────────────────────
def _portfolio_weights(funds: List[Dict[str, Any]]) -> Dict[str, float]:
    """[{code, weight|amount}] → {code: 归一化占比}（未知代码不参与）"""
    out: Dict[str, float] = {}
    for f in funds or []:
        code = _zfill6(f.get('code') or f.get('fund_code'))
        if not code:
            continue
        raw = f.get('weight')
        if raw is None:
            raw = f.get('amount')
        try:
            val = float(raw or 0)
        except (TypeError, ValueError):
            val = 0.0
        out[code] = out.get(code, 0.0) + val
    total = sum(out.values())
    if total <= 0:
        return {}
    return {k: v / total for k, v in out.items()}


def _exposure(weights: Dict[str, float], fund_stocks: Dict[str, Dict[str, Dict[str, Any]]]):
    """组合权重 × 基金内占净值比 → 个股穿透敞口（占组合 %）"""
    expo: Dict[str, Dict[str, Any]] = {}
    matched: List[str] = []
    missing: List[str] = []
    for fc, w in weights.items():
        stocks = fund_stocks.get(fc)
        if not stocks:
            missing.append(fc)
            continue
        matched.append(fc)
        for sc, s in stocks.items():
            e = expo.setdefault(sc, {'stock_code': sc, 'stock_name': s['name'],
                                      'exposure': 0.0, 'funds': 0})
            e['exposure'] += w * s['weight'] / 100.0 * 100.0
            e['funds'] += 1
    for e in expo.values():
        e['exposure'] = round(e['exposure'], 3)
    return expo, matched, missing


def _hhi(exposures: Dict[str, Dict[str, Any]]) -> float:
    """可见口径持仓集中度（HHI，0-10000），按穿透敞口占比平方×10000"""
    total = sum(e['exposure'] for e in exposures.values())
    if total <= 0:
        return 0.0
    return round(sum((e['exposure'] / total) ** 2 for e in exposures.values()) * 10000, 1)


def portfolio_drift(funds: List[Dict[str, Any]], prev: Optional[str] = None,
                    curr: Optional[str] = None, data_dir=None) -> Dict[str, Any]:
    """组合穿透后的季度迁移：个股敞口增减、集中度变化、重仓换手、基金间重叠变化。"""
    weights = _portfolio_weights(funds)
    if not weights:
        return {'degraded': True, 'note': '组合为空或权重全为 0，无法做环比'}
    q_prev, q_curr = resolve_pair(prev, curr, data_dir)
    if not q_prev:
        return {'degraded': True, 'quarters': [q_prev, q_curr],
                'note': '缺少上一季快照，只能给当期透视'}

    prev_map = _fund_view(load_quarter_rows(q_prev, data_dir))
    curr_map = _fund_view(load_quarter_rows(q_curr, data_dir))
    expo_prev, matched, missing = _exposure(weights, prev_map)
    expo_curr, _, _ = _exposure(weights, curr_map)

    codes = set(expo_prev) | set(expo_curr)
    lines = []
    for sc in codes:
        p = expo_prev.get(sc, {}).get('exposure', 0.0)
        c = expo_curr.get(sc, {}).get('exposure', 0.0)
        if abs(c - p) < 0.01:
            continue
        lines.append({
            'stock_code': sc,
            'stock_name': (expo_curr.get(sc) or expo_prev.get(sc))['stock_name'],
            'exposure_prev': round(p, 3), 'exposure_curr': round(c, 3),
            'delta': round(c - p, 3),
            'status': '新进' if p == 0 else ('退出' if c == 0 else
                                            ('增持' if c > p else '减持')),
        })
    lines.sort(key=lambda x: -abs(x['delta']))

    added = {x['stock_code'] for x in lines if x['status'] == '新进'}
    removed = {x['stock_code'] for x in lines if x['status'] == '退出'}
    held = set(expo_prev) & set(expo_curr)
    turnover = round((len(added) + len(removed)) / max(len(codes), 1), 3)

    hhi_prev, hcurr = _hhi(expo_prev), _hhi(expo_curr)
    overlap_prev = _pairwise_overlap(weights, prev_map)
    overlap_curr = _pairwise_overlap(weights, curr_map)

    return {
        'degraded': False,
        'quarters': [q_prev, q_curr],
        'funds_matched': matched,
        'funds_missing_snapshot': missing,
        'moves': lines[:20],
        'counts': {'added': len(added), 'removed': len(removed),
                   'increased': sum(1 for x in lines if x['status'] == '增持'),
                   'decreased': sum(1 for x in lines if x['status'] == '减持')},
        'visible_turnover': turnover,
        'hhi': {'prev': hhi_prev, 'curr': hcurr, 'delta': round(hcurr - hhi_prev, 1)},
        'overlap': {'prev': overlap_prev, 'curr': overlap_curr,
                    'delta': round(overlap_curr - overlap_prev, 3)},
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'disclaimer': DISCLAIMER,
    }


def _pairwise_overlap(weights: Dict[str, float],
                      fund_stocks: Dict[str, Dict[str, Dict[str, Any]]]) -> float:
    """组合内两两基金的重仓股重叠度（共有股票数 / 两者股票数并集，加权取均值）"""
    codes = [fc for fc in weights if fc in fund_stocks]
    if len(codes) < 2:
        return 0.0
    pairs = []
    for i in range(len(codes)):
        for j in range(i + 1, len(codes)):
            a, b = set(fund_stocks[codes[i]]), set(fund_stocks[codes[j]])
            union = a | b
            if not union:
                continue
            w = (weights[codes[i]] + weights[codes[j]]) / 2
            pairs.append((len(a & b) / len(union), w))
    if not pairs:
        return 0.0
    tot_w = sum(w for _, w in pairs) or 1.0
    return round(sum(v * w for v, w in pairs) / tot_w, 3)


# ── 3. 经理/基金动作 ───────────────────────────────────────────
def manager_activity(fund_codes: Optional[List[str]] = None,
                     manager_name: Optional[str] = None,
                     prev: Optional[str] = None, curr: Optional[str] = None,
                     limit: int = 12, data_dir=None) -> Dict[str, Any]:
    """按基金（可按经理名筛选）汇总两季重仓变动，并聚成经理级调仓画像。"""
    q_prev, q_curr = resolve_pair(prev, curr, data_dir)
    if not q_prev:
        return {'degraded': True, 'quarters': [q_prev, q_curr],
                'note': '缺少上一季快照，暂无法对比（本季已建立基线）'}
    prev_map = _fund_view(load_quarter_rows(q_prev, data_dir))
    curr_map = _fund_view(load_quarter_rows(q_curr, data_dir))
    rows = load_quarter_rows(q_curr, data_dir)
    fund_meta: Dict[str, Dict[str, str]] = {}
    for r in rows:
        fc = _zfill6(r.get('fund_code'))
        fund_meta.setdefault(fc, {'fund_name': r.get('fund_name', ''),
                                  'manager_name': r.get('manager_name', ''),
                                  'company_name': r.get('company_name', '')})

    targets = list(fund_codes or [])
    targets = [_zfill6(c) for c in targets if _zfill6(c)]
    if manager_name:
        key = str(manager_name).strip()
        targets += [fc for fc, meta in fund_meta.items() if key in (meta['manager_name'] or '')]
    if not targets:
        targets = list(curr_map.keys())
    seen, uniq = set(), []
    for c in targets:
        if c not in seen:
            seen.add(c)
            uniq.append(c)

    per_fund = []
    for fc in uniq:
        p, c = prev_map.get(fc, {}), curr_map.get(fc, {})
        if not c:
            continue
        added = [sc for sc in c if sc not in p]
        removed = [sc for sc in p if sc not in c]
        increased, decreased = [], []
        for sc in set(p) & set(c):
            d = c[sc]['weight'] - p[sc]['weight']
            if d > 0.01:
                increased.append({'stock_code': sc, 'stock_name': c[sc]['name'],
                                  'prev': round(p[sc]['weight'], 2),
                                  'curr': round(c[sc]['weight'], 2),
                                  'delta': round(d, 2)})
            elif d < -0.01:
                decreased.append({'stock_code': sc, 'stock_name': c[sc]['name'],
                                  'prev': round(p[sc]['weight'], 2),
                                  'curr': round(c[sc]['weight'], 2),
                                  'delta': round(d, 2)})
        per_fund.append({
            'fund_code': fc,
            'fund_name': fund_meta.get(fc, {}).get('fund_name', ''),
            'manager_name': fund_meta.get(fc, {}).get('manager_name', ''),
            'company_name': fund_meta.get(fc, {}).get('company_name', ''),
            'added': [{'stock_code': sc, 'stock_name': c[sc]['name'],
                       'weight': round(c[sc]['weight'], 2)} for sc in added],
            'removed': [{'stock_code': sc, 'stock_name': p[sc]['name'],
                         'prev_weight': round(p[sc]['weight'], 2)} for sc in removed],
            'increased': sorted(increased, key=lambda x: -x['delta'])[:5],
            'decreased': sorted(decreased, key=lambda x: x['delta'])[:5],
            'turnover': round((len(added) + len(removed)) / max(len(p) + len(c), 1), 3),
            'prev_covered': bool(p),
            'signal': _activity_signal(len(added), len(removed),
                                       len(increased), len(decreased)),
        })

    # 上一季没有该基金披露记录的，added 会等于全部重仓、turnover 恒为 100%——那是采集
    # 覆盖问题而不是经理动作。这类基金不进换手排名与经理均值，只做计数披露。
    covered = [f for f in per_fund if f['prev_covered']]
    funds_without_prev = len(per_fund) - len(covered)
    covered.sort(key=lambda x: -x['turnover'])
    by_manager: Dict[str, Dict[str, Any]] = {}
    for f in covered:
        name = f['manager_name'] or '未知经理'
        agg = by_manager.setdefault(name, {'manager_name': name,
                                           'company_name': f['company_name'],
                                           'funds': 0, 'turnover_sum': 0.0,
                                           'added': 0, 'removed': 0,
                                           'increased': 0, 'decreased': 0})
        agg['funds'] += 1
        agg['turnover_sum'] += f['turnover']
        agg['added'] += len(f['added'])
        agg['removed'] += len(f['removed'])
        agg['increased'] += len(f['increased'])
        agg['decreased'] += len(f['decreased'])
    managers = []
    for agg in by_manager.values():
        agg['avg_turnover'] = round(agg.pop('turnover_sum') / max(agg['funds'], 1), 3)
        managers.append(agg)
    managers.sort(key=lambda x: -x['avg_turnover'])

    return {
        'degraded': False,
        'quarters': [q_prev, q_curr],
        'funds_compared': len(covered),
        'funds_without_prev': funds_without_prev,
        'active_funds': covered[:limit],
        'most_active_managers': managers[:limit],
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'disclaimer': DISCLAIMER,
    }


def _activity_signal(added: int, removed: int, increased: int, decreased: int) -> str:
    """按十大重仓的可见动作给出定性标签（只做描述，不做买卖指令）"""
    out_moves = added + removed
    if out_moves >= 5 and increased > decreased:
        return '大幅换仓且整体加仓'
    if out_moves >= 5 and decreased > increased:
        return '大幅换仓且整体减档'
    if out_moves >= 5:
        return '大幅换仓（结构切换）'
    if increased > decreased + 1:
        return '温和增持'
    if decreased > increased + 1:
        return '温和减持'
    return '基本维持'


# ── 4. 观点迁移 ────────────────────────────────────────────────
def sentiment_shift(data_dir=None) -> Dict[str, Any]:
    """定报观点库按报告期分组：情绪净分与主题热度的季度迁移。"""
    try:
        d = load_json_from(data_dir, 'manager_views.json')
    except Exception:
        d = {}
    views = (d or {}).get('views') or []
    meta = (d or {}).get('meta') or {}
    if not views:
        return {'degraded': True, 'note': '观点库为空，请先运行 view_collector.py'}

    groups: Dict[str, List[Dict[str, Any]]] = {}
    for v in views:
        q = str(v.get('quarter') or '未知')
        groups.setdefault(q, []).append(v)
    order = sorted(groups, reverse=True)

    per_quarter = []
    for q in order:
        rows = groups[q]
        scores = [_score_text(f"{r.get('views', '')} {r.get('outlook', '')}") for r in rows]
        topic_hits: Dict[str, int] = {}
        for r in rows:
            for t in _hit_topics(f"{r.get('views', '')} {r.get('outlook', '')}"):
                topic_hits[t] = topic_hits.get(t, 0) + 1
        n = len(rows)
        positive = sum(1 for s in scores if s > 0)
        cautious = sum(1 for s in scores if s < 0)
        per_quarter.append({
            'quarter': q,
            'views': n,
            'avg_score': round(sum(scores) / n, 2) if n else 0.0,
            'positive_pct': round(positive / n * 100, 1) if n else 0.0,
            'cautious_pct': round(cautious / n * 100, 1) if n else 0.0,
            'top_topics': [t for t, _c in sorted(topic_hits.items(),
                                                 key=lambda kv: -kv[1])[:6]],
            'topic_hits': topic_hits,
        })

    delta = {}
    if len(per_quarter) >= 2:
        curr, prev = per_quarter[0], per_quarter[1]
        rising = [t for t in curr['top_topics']
                  if curr['topic_hits'].get(t, 0) > prev['topic_hits'].get(t, 0)]
        fading = [t for t in prev['top_topics']
                  if curr['topic_hits'].get(t, 0) < prev['topic_hits'].get(t, 0)]
        delta = {
            'from': prev['quarter'], 'to': curr['quarter'],
            'score_delta': round(curr['avg_score'] - prev['avg_score'], 2),
            'cautious_pct_delta': round(curr['cautious_pct'] - prev['cautious_pct'], 1),
            'topics_rising': rising, 'topics_fading': fading,
        }
    return {
        'degraded': False,
        'target_quarter': meta.get('target_quarter', ''),
        'quarters': [p['quarter'] for p in per_quarter],
        'by_quarter': per_quarter[:6],
        'delta': delta,
        'note': '' if delta else '观点库目前只有一个报告期，迁移对比待下一季刷新',
        'disclaimer': '词典法定性聚合，样本为被采集经理（规模优先），不构成走势预测。',
    }


# ── 5. 一站式回顾 ─────────────────────────────────────────────
def quarterly_review(funds: Optional[List[Dict[str, Any]]] = None,
                     fund_codes: Optional[List[str]] = None,
                     manager_name: Optional[str] = None,
                     data_dir=None) -> Dict[str, Any]:
    """市场群体动作 +（可选）组合环比 +（可选）经理动作 + 观点迁移。"""
    out: Dict[str, Any] = {
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'market_moves': cross_fund_moves(data_dir=data_dir),
        'view_shift': sentiment_shift(data_dir),
    }
    if funds:
        out['portfolio'] = portfolio_drift(funds, data_dir=data_dir)
    if fund_codes or manager_name:
        out['manager_activity'] = manager_activity(fund_codes=fund_codes,
                                                   manager_name=manager_name,
                                                   data_dir=data_dir)
    quarters = out['market_moves'].get('quarters') or []
    out['quarters'] = quarters
    out['disclaimer'] = DISCLAIMER
    return out


def _pct(x: float) -> str:
    return f'{x:+.2f}' if isinstance(x, (int, float)) else str(x)


def format_quarterly_report(result: Dict[str, Any]) -> str:
    """中文可读版季度环比报告"""
    lines: List[str] = []
    qs = result.get('quarters') or []
    lines.append('════ 季度环比回顾 ════')
    if len(qs) == 2 and all(qs):
        lines.append(f'对比区间: {qs[0]} → {qs[1]}')
    elif qs and qs[-1]:
        lines.append(f'当期报告期: {qs[-1]}（上一季快照尚未积累，环比待下季刷新）')

    moves = result.get('market_moves') or {}
    if moves and moves.get('degraded'):
        lines.append(f'· 群体动作：{moves.get("note", "不可用")}')
    elif moves:
        sample = moves.get('sample', {})
        lines.append(f'· 样本：{sample.get("funds_curr", 0)} 只基金重仓 / '
                     f'{sample.get("stocks", 0)} 只个股')
        if moves.get('accumulating'):
            top = ', '.join(f"{x['stock_name']}({_pct(x['avg_weight_delta'])}pp/"
                            f"{x['funds_curr']}家)" for x in moves['accumulating'][:5])
            lines.append(f'  经理整体加仓: {top}')
        if moves.get('distributing'):
            top = ', '.join(f"{x['stock_name']}({_pct(x['avg_weight_delta'])}pp/"
                            f"{x['funds_curr']}家)" for x in moves['distributing'][:5])
            lines.append(f'  经理整体减仓: {top}')
        if moves.get('new_entries'):
            lines.append('  新面孔(家数): ' + ', '.join(
                f"{x['stock_name']}({x['funds_curr']}家)" for x in moves['new_entries'][:5]))
        if moves.get('exits'):
            lines.append('  被剔除(家数): ' + ', '.join(
                f"{x['stock_name']}({x['funds_prev']}家)" for x in moves['exits'][:5]))

    shift = result.get('view_shift') or {}
    if shift and shift.get('degraded'):
        lines.append(f'· 观点迁移：{shift.get("note", "不可用")}')
    elif shift:
        by_q = shift.get('by_quarter') or []
        if by_q:
            cur = by_q[0]
            lines.append(f'· 观点迁移：{cur["quarter"]} 共 {cur["views"]} 条，'
                         f'平均情绪净分 {cur["avg_score"]}，谨慎占比 {cur["cautious_pct"]}%')
        d = shift.get('delta') or {}
        if d:
            lines.append(f'  {d["from"]}→{d["to"]}：情绪净分 {d["score_delta"]:+.2f}，'
                         f'谨慎占比 {d["cautious_pct_delta"]:+.1f}pp')
            if d.get('topics_rising'):
                lines.append('  热度上升主题: ' + '、'.join(d['topics_rising'][:5]))
            if d.get('topics_fading'):
                lines.append('  热度退潮主题: ' + '、'.join(d['topics_fading'][:5]))
        elif shift.get('note'):
            lines.append(f'  {shift["note"]}')

    drift = result.get('portfolio') or {}
    if drift:
        if drift.get('degraded'):
            lines.append(f'· 组合环比：{drift.get("note", "不可用")}')
        else:
            c = drift.get('counts', {})
            lines.append(f'· 组合环比：穿透 {len(drift.get("funds_matched", []))} 只基金，'
                         f'新进 {c.get("added", 0)} / 退出 {c.get("removed", 0)} / '
                         f'增持 {c.get("increased", 0)} / 减持 {c.get("decreased", 0)}，'
                         f'可见换手 {drift.get("visible_turnover", 0):.0%}')
            h = drift.get('hhi', {})
            lines.append(f'  集中度 HHI：{h.get("prev")} → {h.get("curr")}'
                         f'（{h.get("delta", 0):+}）；'
                         f'基金间重叠 {drift.get("overlap", {}).get("prev")} → '
                         f'{drift.get("overlap", {}).get("curr")}')
            if drift.get('moves'):
                top = ', '.join(f"{x['stock_name']}{x['delta']:+.2f}pp({x['status']})"
                                for x in drift['moves'][:5])
                lines.append(f'  最大变动：{top}')
            if drift.get('funds_missing_snapshot'):
                lines.append(f'  无当期重仓披露：{"、".join(drift["funds_missing_snapshot"])}')

    act = result.get('manager_activity') or {}
    if act:
        if act.get('degraded'):
            lines.append(f'· 经理动作：{act.get("note", "不可用")}')
        else:
            lines.append(f'· 经理动作：对比 {act.get("funds_compared", 0)} 只基金'
                         + (f'（另有 {act["funds_without_prev"]} 只缺上一季记录，'
                            f'不进取换手排名）' if act.get('funds_without_prev') else ''))
            if not (act.get('most_active_managers') or []):
                lines.append('  两季都有披露的基金为 0 只，无可比的换手结果')
            for m in (act.get('most_active_managers') or [])[:5]:
                lines.append(f'  {m["manager_name"]}（{m["company_name"]}）：'
                             f'{m["funds"]} 只，平均换手 {m["avg_turnover"]:.0%}，'
                             f'新进 {m["added"]} 退出 {m["removed"]}')
            for f in (act.get('active_funds') or [])[:5]:
                lines.append(f'  {f["fund_name"]}({f["fund_code"]})：{f["signal"]}，'
                             f'换手 {f["turnover"]:.0%}')

    lines.append(f'⚠️ {result.get("disclaimer") or DISCLAIMER}')
    if result.get('generated_at'):
        lines.append(f'生成时间：{result["generated_at"]}')
    return '\n'.join(lines)


def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description='季度持仓环比与观点迁移分析（离线）')
    parser.add_argument('command', nargs='?', default='review',
                        choices=['review', 'moves', 'drift', 'activity', 'sentiment'],
                        help='分析类型（默认 review）')
    parser.add_argument('--funds', default=None,
                        help='组合 JSON，如 [{"code":"001924","weight":60}] 或 code:weight,code:weight')
    parser.add_argument('--codes', default=None, help='基金代码列表（逗号分隔）')
    parser.add_argument('--manager', default=None, help='经理姓名（模糊匹配）')
    parser.add_argument('--limit', type=int, default=15, help='榜单长度')
    parser.add_argument('--json', action='store_true', help='输出 JSON')
    args = parser.parse_args(argv)

    def _emit(json_payload: Any, report: Dict[str, Any]) -> int:
        """统一出口：--json 出该分析的结构化结果，否则出中文报告。

        各分析函数自带 quarters/generated_at/disclaimer，报告层不再重复盖时间戳，
        免得同一份输出里出现两个"生成时间"。
        """
        if args.json:
            print(json.dumps(json_payload, ensure_ascii=False, indent=2))
        else:
            print(format_quarterly_report(report))
        return 0

    # CLI 全程显式带上数据目录：既是默认口径，也让测试可把 DATA_DIR 换到临时目录
    dd = DATA_DIR

    if args.command == 'moves':
        payload = cross_fund_moves(limit=args.limit, data_dir=dd)
        return _emit(payload, {'market_moves': payload})
    if args.command == 'sentiment':
        payload = sentiment_shift(dd)
        # by_quarter 是降序（最新在前），报告要读成"上一季 → 本季"
        qs = payload.get('quarters') or []
        pair = [qs[1], qs[0]] if len(qs) >= 2 else qs[:1]
        return _emit(payload, {'view_shift': payload,
                               'quarters': pair,
                               'generated_at': payload.get('generated_at', '')})
    if args.command == 'drift':
        payload = portfolio_drift(_parse_funds(args.funds), data_dir=dd)
        return _emit(payload, {'portfolio': payload,
                               'quarters': payload.get('quarters', []),
                               'generated_at': payload.get('generated_at', ''),
                               'disclaimer': DISCLAIMER})
    if args.command == 'activity':
        payload = manager_activity(fund_codes=_split_codes(args.codes),
                                   manager_name=args.manager, limit=args.limit,
                                   data_dir=dd)
        return _emit(payload, {'manager_activity': payload,
                               'quarters': payload.get('quarters', []),
                               'generated_at': payload.get('generated_at', ''),
                               'disclaimer': DISCLAIMER})
    review = quarterly_review(funds=_parse_funds(args.funds),
                              fund_codes=_split_codes(args.codes),
                              manager_name=args.manager,
                              data_dir=dd)
    return _emit(review, review)


def _split_codes(raw) -> Optional[List[str]]:
    if not raw:
        return None
    return [c.strip() for c in str(raw).split(',') if c.strip()]


def _parse_funds(raw) -> Optional[List[Dict[str, Any]]]:
    """支持 JSON 数组或 'code:weight,code:weight' 简写"""
    if not raw:
        return None
    text = str(raw).strip()
    if text.startswith('[') or text.startswith('{'):
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return None
        if isinstance(data, dict):
            data = data.get('funds') or []
        return [{'code': f.get('code') or f.get('fund_code'),
                 'weight': f.get('weight') or f.get('amount') or 0} for f in data]
    out = []
    for part in text.split(','):
        if ':' not in part:
            continue
        code, _, w = part.partition(':')
        try:
            weight = float(w)
        except ValueError:
            weight = 0.0
        out.append({'code': code.strip(), 'weight': weight})
    return out or None


if __name__ == '__main__':
    sys.exit(main())

# LOGGING_AND_COMMENTS_DECISIONS:
# - 不写日志：库模块；CLI 用 print 输出报告（运维脚本需要人读）。
# - 注释保留：十大重仓=披露口径下限、样本非全市场、'q'/'d' 逐基金报告期来源、重叠度算法口径。
