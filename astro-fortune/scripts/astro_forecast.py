# -*- coding: utf-8 -*-
"""astro_forecast.py — 行运推演引擎：未来 1天/1周/1月/半年/全年 量化运势

时段策略：
  day       采样 3 点（0/12/24h），含行运月亮（每日情绪节拍）+ 快速行星
  week      采样 4 点，含月亮（2.5 天/宫换座）+ 快速行星
  month     采样 8 点，剔月亮（过快无月度意义），含太阳换座事件
  half_year 采样 14 点，社会行星（木/土）+ 外行星 + 太阳，重宫位行运
  year      采样 26 点，外行星（天/海/冥）长波 + 木土年度主题 + 太阳回归

关键事件：逐采样点检测“最紧相位”（orb_factor ≥ 0.55），输出行运事件时间线；
换座/过宫事件按天级步长沿窗口扫描，捕获窗口内的全部往返（不止首尾差异）。
时段与事件日期按调用方时区（默认 UTC+8）取当地零点起算，不再混用 UT。
"""
from __future__ import annotations

import datetime
import sys

sys.dont_write_bytecode = True

import astro_ephemeris as ep  # noqa: E402
from astro_chart import SIGNS, house_of, sign_of  # noqa: E402
from astro_knowledge import (DOMAIN_LABELS, PERIOD_ADVICE,  # noqa: E402
                             TRANSIT_THEMES)
import astro_scoring as scoring  # noqa: E402

PERIODS = {'day': {'days': 1, 'samples': 3, 'label': '今日运势'},
           'week': {'days': 7, 'samples': 4, 'label': '本周运势'},
           'month': {'days': 30, 'samples': 8, 'label': '本月运势'},
           'half_year': {'days': 182, 'samples': 14, 'label': '未来半年运势'},
           'year': {'days': 365, 'samples': 26, 'label': '全年运势'}}

# 各时段参与行运的星（月亮只进 day/week）
PERIOD_MOVERS = {
    'day': ['Sun', 'Moon', 'Mercury', 'Venus', 'Mars',
            'Jupiter', 'Saturn', 'Uranus', 'Neptune', 'Pluto'],
    'week': ['Sun', 'Moon', 'Mercury', 'Venus', 'Mars',
             'Jupiter', 'Saturn', 'Uranus', 'Neptune', 'Pluto'],
    'month': ['Sun', 'Mercury', 'Venus', 'Mars',
              'Jupiter', 'Saturn', 'Uranus', 'Neptune', 'Pluto'],
    'half_year': ['Sun', 'Mars', 'Jupiter', 'Saturn', 'Uranus', 'Neptune', 'Pluto'],
    'year': ['Sun', 'Mars', 'Jupiter', 'Saturn', 'Uranus', 'Neptune', 'Pluto'],
}

FAST = ('Sun', 'Moon', 'Mercury', 'Venus', 'Mars')
SLOW = ('Jupiter', 'Saturn', 'Uranus', 'Neptune', 'Pluto')

# 进入"关键事件"时间线的最低容许度系数（与 SKILL.md 口径一致）
KEY_EVENT_MIN_ORB = 0.55
DEFAULT_TZ_HOURS = 8.0        # 中国标准时间；调用方可覆盖
# 换座扫描步长（天）：月亮 2.5 天一宫，其余取半日/一日足够捕获往返
SIGN_SCAN_STEP = {'Moon': 0.1, 'Sun': 0.5, 'Mercury': 0.5,
                  'Venus': 0.5, 'Mars': 0.5}
HOUSE_SCAN_STEP = 1.0         # 过宫扫描步长（天）


def julian_to_local_date(jd_ut: float, tz_hours: float = DEFAULT_TZ_HOURS):
    """UT 儒略日 → 当地 (year, month, day)。"""
    return ep.julian_to_date(jd_ut + tz_hours / 24.0)[:3]


def local_midnight_jd(date: datetime.date, tz_hours: float = DEFAULT_TZ_HOURS):
    """当地 00:00 对应的 UT 儒略日。"""
    return ep.julian_day(date.year, date.month, date.day, -tz_hours)


def natal_points_of(chart: dict) -> dict:
    """本命点全集：十行星 + ASC/MC + 宫头（H1..H12，供领域归集与过宫事件）。"""
    pts = {n: p['lon'] for n, p in chart['planets'].items()}
    if chart.get('asc') is not None:
        pts['ASC'] = chart['asc']
        pts['MC'] = chart['mc']
    if chart.get('houses'):
        for i, c in enumerate(chart['houses'], 1):
            pts[f'H{i}'] = c
    return pts


def _transit_lons(jd: float, movers) -> dict:
    out = {}
    for name in movers:
        if name == 'Sun':
            out[name] = ep.sun_longitude(jd)
        elif name == 'Moon':
            out[name] = ep.moon_longitude(jd)
        else:
            out[name] = ep.planet_longitude(name, jd)
    return out


def _sample_jds(start_jd: float, days: int, samples: int):
    if samples <= 1:
        return [start_jd]
    return [start_jd + days * i / (samples - 1) for i in range(samples)]


def _key_events(all_events, tz_offset=DEFAULT_TZ_HOURS, limit=5):
    """从全部采样事件中筛“最紧相位”事件时间线（去重：同星同点同相位只留最紧一次）。"""
    best = {}
    for jd, events in all_events:
        for e in events:
            if e['orb_factor'] < KEY_EVENT_MIN_ORB:
                continue
            k = (e['transit'], e['natal'], e['name'])
            if k not in best or e['orb_factor'] > best[k][1]['orb_factor']:
                best[k] = (jd, e)
    items = sorted(best.values(), key=lambda t: -t[1]['orb_factor'] * abs(t[1]['value']))[:limit]
    out = []
    for jd, e in items:
        y, m, d = julian_to_local_date(jd, tz_offset)
        direction = '吉' if e['value'] > 0.05 else ('挑战' if e['value'] < -0.05 else '中性')
        out.append({'date': f'{y:04d}-{m:02d}-{d:02d}',
                    'transit': e['transit'], 'transit_cn': TRANSIT_THEMES[e['transit']]['cn'],
                    'natal': e['natal'], 'aspect': e['name'], 'symbol': e['symbol'],
                    'orb': e['orb'], 'direction': direction,
                    'theme': TRANSIT_THEMES[e['transit']]['theme']})
    return out


def _scan_transitions(name, start_jd, end_jd, bucket, step, tol):
    """沿时间轴按 step 天采样 bucket(黄经)，返回每次桶变化的 (进入时刻jd, 前桶, 后桶)。

    只比较首尾两点会漏掉窗口内的往返：太阳全年换 12 次座，若起止恰好同座
    就报 0 次；木星一年内过 2-3 个宫位也只报 1 次。
    """
    out = []
    prev_jd = start_jd
    prev = bucket(_transit_lons(start_jd, [name])[name])
    jd = start_jd
    while jd < end_jd:
        cur_jd = min(end_jd, jd + step)
        cur = bucket(_transit_lons(cur_jd, [name])[name])
        if cur != prev:
            lo, hi = prev_jd, cur_jd
            while hi - lo > tol:
                mid = (lo + hi) / 2.0
                if bucket(_transit_lons(mid, [name])[name]) == prev:
                    lo = mid
                else:
                    hi = mid
            out.append((hi, prev, cur))
            prev = cur
        jd = cur_jd
        prev_jd = cur_jd
    return out


def _house_ingress_events(chart, start_jd, days, tz_offset=DEFAULT_TZ_HOURS):
    """行运慢星（木/土/天/海/冥）在本命盘中的过宫事件（半年/全年档）。"""
    if not chart.get('houses'):
        return []
    cusps = chart['houses']
    out = []
    for name in SLOW:
        for jd, h0, h1 in _scan_transitions(
                name, start_jd, start_jd + days,
                lambda lon: house_of(lon, cusps), HOUSE_SCAN_STEP, 0.5):
            y, m, d = julian_to_local_date(jd, tz_offset)
            out.append({'date': f'{y:04d}-{m:02d}-{d:02d}', 'planet': name,
                        'planet_cn': TRANSIT_THEMES[name]['cn'],
                        'from_house': h0, 'to_house': h1,
                        'theme': TRANSIT_THEMES[name]['theme']})
    return sorted(out, key=lambda e: e['date'])


def _sign_ingress_events(start_jd, days, movers, tz_offset=DEFAULT_TZ_HOURS):
    """行运星换星座事件（月档及以上标注太阳换座，周/日档标月亮换座）。"""
    watch = [m for m in movers if (m == 'Moon' or m in FAST)]
    out = []
    for name in watch:
        step = SIGN_SCAN_STEP.get(name, 1.0)
        for jd, s0, s1 in _scan_transitions(
                name, start_jd, start_jd + days,
                lambda lon: sign_of(lon)['sign_index'], step, 0.1):
            y, m, d = julian_to_local_date(jd, tz_offset)
            out.append({'date': f'{y:04d}-{m:02d}-{d:02d}', 'planet': name,
                        'planet_cn': TRANSIT_THEMES[name]['cn'],
                        'from_sign': SIGNS[s0], 'to_sign': SIGNS[s1],
                        'theme': TRANSIT_THEMES[name]['theme']})
    return sorted(out, key=lambda e: e['date'])


def forecast(chart: dict, period: str, start_date: datetime.date = None,
             tz_offset: float = DEFAULT_TZ_HOURS):
    """主入口：本命盘 + 时段 → 量化运势。

    tz_offset：起算与事件日期所用的时区偏移（小时，默认 +8）。行运窗口按
    **当地零点**取 JD，避免"北京的正午被当成 UTC 零点"导致整段日期错位一天。

    返回 {'period','label','date_range','scores','key_events','ingress',
          'sign_ingress','advice','movers'}。
    """
    if period not in PERIODS:
        raise ValueError(f'未知时段 {period}，支持：{"/".join(PERIODS)}')
    cfg = PERIODS[period]
    start_date = start_date or datetime.date.today()
    start_jd = local_midnight_jd(start_date, tz_offset)
    movers = PERIOD_MOVERS[period]
    npts = natal_points_of(chart)

    # 领域归集只用“本命行星+ASC/MC”（宫头不参与相位计分，防事件爆炸稀释区分度）
    score_pts = {k: v for k, v in npts.items() if not k.startswith('H')}

    batches = []
    all_events = []
    for jd in _sample_jds(start_jd, cfg['days'], cfg['samples']):
        tl = _transit_lons(jd, movers)
        events = scoring.transit_aspects(tl, score_pts, movers)
        batches.append(scoring.score_events(events))
        all_events.append((jd, events))
    scores = scoring.merge_event_batches(batches)
    if not chart.get('time_known', True):
        # 时辰未知：月亮可能 ±6°、宫位/上升缺失 → 置信度打折并在建议中声明
        scores['confidence'] = round(scores['confidence'] * 0.8, 2)
        scores['time_unknown'] = True

    ey, em, ed = julian_to_local_date(start_jd + cfg['days'], tz_offset)
    result = {
        'period': period,
        'label': cfg['label'],
        'date_range': (f'{start_date.isoformat()} ~ '
                       f'{ey:04d}-{em:02d}-{ed:02d}'),
        'scores': scores,
        'key_events': _key_events(all_events, tz_offset),
        'advice': PERIOD_ADVICE[period],
        'movers': [TRANSIT_THEMES[m]['cn'] for m in movers],
    }
    if period in ('half_year', 'year'):
        result['ingress'] = _house_ingress_events(chart, start_jd, cfg['days'],
                                                  tz_offset)
    else:
        result['ingress'] = []
    if period in ('day', 'week', 'month'):
        result['sign_ingress'] = _sign_ingress_events(start_jd, cfg['days'],
                                                      movers, tz_offset)
    else:
        result['sign_ingress'] = _sign_ingress_events(
            start_jd, cfg['days'], ['Sun'], tz_offset)
    return result


def forecast_all(chart: dict, start_date: datetime.date = None,
                 periods=('day', 'week', 'month', 'half_year', 'year'),
                 tz_offset: float = DEFAULT_TZ_HOURS):
    """一次生成全部时段。"""
    return {p: forecast(chart, p, start_date, tz_offset) for p in periods}
