# -*- coding: utf-8 -*-
"""astro_scoring.py — 量化评分模型

模型：行运相位事件 → 加权原始分 → tanh 归一化 0-100 分
  原始分 = Σ 行运星权重 × 相位性质分 × 容许度系数 × 本命点领域归集
  相位性质分：拱 +0.9 / 六合 +0.6 / 合 ±(行运星吉凶度) / 刑 -0.6 / 冲 -0.7
  容许度系数：1 - orb/max_orb（入相位越紧权重越高）
  归一化：score = 50 + 50·tanh(raw/3)（饱和防极端，零事件 = 50 中性）
置信度：|score| 最大的 5 个事件的平均容许度系数决定（上限 0.95）。
时段合并先对原始分取均值再做归一化，避免 tanh 压平多批次差异。
"""
from __future__ import annotations

import math
import sys

sys.dont_write_bytecode = True

import astro_ephemeris as ep  # noqa: E402
from astro_chart import ASPECTS  # noqa: E402
from astro_knowledge import DOMAIN_LABELS, DOMAIN_POINTS, TRANSIT_THEMES  # noqa: E402

# 相位性质基础分（合相另行按行运星吉凶度）
ASPECT_NATURE = {'拱相': 0.9, '六合': 0.6, '刑相': -0.6, '对冲': -0.7}

CONFIDENCE_SLOPE = 0.55   # 平均容许度系数 1.0 → 置信度 0.40+0.55=0.95（上限）

RATING_BANDS = [
    (80, '极佳', '🌟'), (65, '顺遂', '✨'), (50, '平稳', '🌤'),
    (35, '波动', '🌧'), (0, '需谨慎', '⛈'),
]


def rating_of(score: float):
    """0-100 分 → (档位, 图标)。"""
    for low, label, icon in RATING_BANDS:
        if score >= low:
            return label, icon
    return '需谨慎', '⛈'


def aspect_value(transit_planet: str, aspect_name: str) -> float:
    """单相位性质分：合相按行运星吉凶度（木星+1.0…土星-0.9）。"""
    if aspect_name == '合相':
        return 0.7 * TRANSIT_THEMES.get(transit_planet, {}).get('benefic', 0.0)
    return ASPECT_NATURE.get(aspect_name, 0.0)


def transit_aspects(transit_lons: dict, natal_points: dict,
                    movers=None):
    """行运盘 × 本命点 → 相位事件列表。

    movers: 参与判定的行运星（默认全部传入星）。
    返回 [{'transit','natal','name','angle','orb','orb_factor','value','weight',
           'score','sign'}]，score = weight × value × orb_factor。
    """
    movers = movers or list(transit_lons.keys())
    events = []
    for tp in movers:
        if tp not in transit_lons:
            continue
        for np_, nl in natal_points.items():
            sep = abs(ep.ang_diff(transit_lons[tp], nl))
            for ang, (nm, orb_max, sym) in ASPECTS.items():
                orb = abs(sep - ang)
                if orb > orb_max:
                    continue
                of = 1 - orb / orb_max
                w = TRANSIT_THEMES.get(tp, {}).get('weight', 0.5)
                v = aspect_value(tp, nm)
                events.append({'transit': tp, 'natal': np_, 'name': nm,
                               'symbol': sym, 'angle': ang,
                               'orb': round(orb, 2), 'orb_factor': round(of, 3),
                               'value': v, 'weight': w,
                               'score': round(w * v * of, 4)})
                break
    events.sort(key=lambda e: -abs(e['score']))
    return events


def aggregate_domains(events, natal_point_names=None):
    """事件 → 六领域原始分 + overall。

    领域归集：事件的本命点 ∈ DOMAIN_POINTS[领域] → 计入该领域；
    overall 为全部事件原始分之和。
    """
    raw = {d: 0.0 for d in DOMAIN_LABELS}
    counts = {d: 0 for d in DOMAIN_LABELS}
    for e in events:
        for d in DOMAIN_LABELS:
            if e['natal'] in DOMAIN_POINTS[d]:
                raw[d] += e['score']
                counts[d] += 1
    overall = sum(e['score'] for e in events)
    return {'raw': raw, 'counts': counts, 'overall_raw': overall,
            'n_events': len(events)}


def normalize(raw: float) -> int:
    """tanh 归一化到 0-100。"""
    return int(round(50 + 50 * math.tanh(raw / 3.0)))


def confidence(events) -> float:
    """置信度 0.40-0.95：由"驱动评分的那几个事件有多紧"决定。

    按紧密事件的**数量**累加会在十来个个相位后恒顶 0.95（时段之间失去区分
    度）；这里改取 |score| 最大的 5 个事件的平均容许度系数，信号越紧越可信。
    没有 score 的事件（合盘交叉相位）按 orb_factor 排序。
    """
    if not events:
        return 0.40
    top = sorted(events, key=lambda e: -abs(e.get('score', e['orb_factor'])))[:5]
    mean_of = sum(e['orb_factor'] for e in top) / len(top)
    return round(min(0.95, 0.40 + CONFIDENCE_SLOPE * mean_of), 2)


def score_events(events):
    """一站式：事件列表 → {domains:{领域:{'score','rating','icon','n','raw'}},
    overall, overall_rating, overall_raw, confidence}。"""
    agg = aggregate_domains(events)
    domains = {}
    for d in DOMAIN_LABELS:
        raw = agg['raw'][d]
        s = normalize(raw)
        label, icon = rating_of(s)
        domains[d] = {'score': s, 'rating': label, 'icon': icon,
                      'n': agg['counts'][d], 'raw': raw}
    ov = normalize(agg['overall_raw'])
    label, icon = rating_of(ov)
    return {'domains': domains, 'overall': ov, 'overall_rating': label,
            'overall_icon': icon, 'overall_raw': agg['overall_raw'],
            'confidence': confidence(events),
            'n_events': agg['n_events']}


def merge_event_batches(batches):
    """多采样批次合并（时段运势用）。

    先对**原始分**取均值再归一化：tanh 是凹/凸混合曲线，对各批已归一的
    0-100 分再取平均会把强信号批次压平（全年档曾因此所有领域挤在 38-45）。
    """
    if not batches:
        return score_events([])
    if len(batches) == 1:
        b = batches[0]
        out = dict(b)
        out['domains'] = {d: dict(v) for d, v in b['domains'].items()}
        return out
    n = len(batches)
    out = {'domains': {}, 'n_events': sum(b['n_events'] for b in batches)}
    for d in DOMAIN_LABELS:
        raw = sum(b['domains'][d]['raw'] for b in batches) / n
        s = normalize(raw)
        label, icon = rating_of(s)
        out['domains'][d] = {'score': s, 'rating': label, 'icon': icon,
                             'n': sum(b['domains'][d]['n'] for b in batches),
                             'raw': raw}
    ov_raw = sum(b['overall_raw'] for b in batches) / n
    ov = normalize(ov_raw)
    label, icon = rating_of(ov)
    out['overall'] = ov
    out['overall_raw'] = ov_raw
    out['overall_rating'] = label
    out['overall_icon'] = icon
    out['confidence'] = round(sum(b['confidence'] for b in batches) / n, 2)
    return out
