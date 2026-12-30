# -*- coding: utf-8 -*-
"""astro_chart.py — 本命星盘：星座判定、Placidus 宫位、相位、元素/模式量化分布

占星体系：西洋热带黄道（tropical zodiac），宫位默认 Placidus（高纬度退化
为整宫制并标注）。相位容许度：合 8°/冲 8°/刑 6°/拱 6°/六合 4°。
距星座边界 < 0.6° 时给出“边界提示”（出生时间误差可能改变星座归属）。
Placidus 宫位算法按 Swiss Ephemeris `CalcH` 的半弧三分法实现，两者在中高
纬度对齐到 0.01° 以内。
"""
from __future__ import annotations

import math
import sys

sys.dont_write_bytecode = True

import astro_ephemeris as ep  # noqa: E402

DEG = math.pi / 180.0

SIGNS = ['白羊座', '金牛座', '双子座', '巨蟹座', '狮子座', '处女座',
         '天秤座', '天蝎座', '射手座', '摩羯座', '水瓶座', '双鱼座']

SIGN_ELEMENT = {'白羊座': '火', '狮子座': '火', '射手座': '火',
                '金牛座': '土', '处女座': '土', '摩羯座': '土',
                '双子座': '风', '天秤座': '风', '水瓶座': '风',
                '巨蟹座': '水', '天蝎座': '水', '双鱼座': '水'}
SIGN_MODE = {'白羊座': '基本', '巨蟹座': '基本', '天秤座': '基本', '摩羯座': '基本',
             '金牛座': '固定', '狮子座': '固定', '天蝎座': '固定', '水瓶座': '固定',
             '双子座': '变动', '处女座': '变动', '射手座': '变动', '双鱼座': '变动'}
SIGN_RULER = {'白羊座': 'Mars', '金牛座': 'Venus', '双子座': 'Mercury',
              '巨蟹座': 'Moon', '狮子座': 'Sun', '处女座': 'Mercury',
              '天秤座': 'Venus', '天蝎座': 'Pluto', '射手座': 'Jupiter',
              '摩羯座': 'Saturn', '水瓶座': 'Uranus', '双鱼座': 'Neptune'}

# 相位：角度 → (中文名, 容许度, 符号)
ASPECTS = {0: ('合相', 8.0, '☌'), 60: ('六合', 4.0, '⚹'), 90: ('刑相', 6.0, '□'),
           120: ('拱相', 6.0, '△'), 180: ('对冲', 8.0, '☍')}

POINTS_EXTRA = ['ASC', 'MC']      # 参与相位判定的虚点
CUSP_WARN_DEG = 0.6               # 星座边界提示阈值


def sign_of(lon: float):
    """黄经 → {'sign','deg','sign_index','cusp_warning'}。"""
    lon = ep.norm360(lon)
    idx = int(lon // 30) % 12
    deg = lon - idx * 30
    warn = deg < CUSP_WARN_DEG or deg > 30 - CUSP_WARN_DEG
    return {'sign': SIGNS[idx], 'deg': deg, 'sign_index': idx,
            'cusp_warning': warn}


def _placidus_cusp(ramc_deg: float, offset_deg: float, frac: float,
                   eps: float, lat: float):
    """Placidus 单宫头迭代求解：半弧的 frac 倍投到赤经上。

    地平上下两个半球都用 `h0 + frac·ascensio`——RAMC 偏移量（30/60/120/150）
    已经带了下半球的对称性，再翻符号会把 2/3 宫推出正确解（对照瑞士星历表
    最大偏差 62°）。高纬度拱极区（|tanφ·tanδ| ≥ 1）抛 ArithmeticError。
    """
    h0 = (ramc_deg + offset_deg) * DEG
    x = h0                                    # RA 初值
    for _ in range(60):
        lam = math.atan2(math.sin(x), math.cos(x) * math.cos(eps))
        dec = math.asin(max(-1.0, min(1.0, math.sin(eps) * math.sin(lam))))
        v = math.tan(lat) * math.tan(dec)
        if abs(v) >= 1.0:
            raise ArithmeticError('circumpolar')
        ad = math.asin(v)
        x_new = h0 + frac * ad
        if abs(ep.ang_diff(math.degrees(x_new), math.degrees(x))) < 1e-9:
            x = x_new
            break
        x = x_new
    return ep.norm360(math.degrees(
        math.atan2(math.sin(x), math.cos(x) * math.cos(eps))))


def _cusps_cyclically_monotonic(cusps) -> bool:
    """十二段宫头跨度和恒为 360°；顺序一旦颠倒就会跳到 720° 以上。"""
    total = sum(ep.norm360(cusps[(i + 1) % 12] - cusps[i]) for i in range(12))
    return abs(total - 360.0) < 1e-6


def houses_placidus(jd: float, lat: float, lon_east: float):
    """Placidus 十二宫头黄经 [1..12]。高纬度退化 → None。"""
    eps = ep.obliquity(jd) * DEG
    phi = lat * DEG
    if abs(abs(lat) - 90.0) < 1e-9:
        return None
    ramc = ep.local_sidereal(jd, lon_east)
    mc = ep.mc_longitude(jd, lon_east)
    asc = ep.asc_longitude(jd, lat, lon_east)
    try:
        c11 = _placidus_cusp(ramc, 30.0, 1 / 3, eps, phi)
        c12 = _placidus_cusp(ramc, 60.0, 2 / 3, eps, phi)
        c2 = _placidus_cusp(ramc, 120.0, 2 / 3, eps, phi)
        c3 = _placidus_cusp(ramc, 150.0, 1 / 3, eps, phi)
    except ArithmeticError:
        return None
    cusps = [asc, c2, c3,
             ep.norm360(mc + 180.0), ep.norm360(c11 + 180.0),
             ep.norm360(c12 + 180.0), ep.norm360(asc + 180.0),
             ep.norm360(c2 + 180.0), ep.norm360(c3 + 180.0),
             mc, c11, c12]
    return cusps if _cusps_cyclically_monotonic(cusps) else None


def houses_equal(asc: float):
    """整宫制退化：以上升点为 1 宫头，每宫 30°。"""
    return [ep.norm360(asc + 30.0 * i) for i in range(12)]


def house_of(lon: float, cusps) -> int:
    """黄经落于第几宫（1-12）：按宫头间弧段判定。零跨度的宫（被截取）跳过。"""
    for i in range(12):
        a = cusps[i]
        b = cusps[(i + 1) % 12]
        span = ep.norm360(b - a)
        if ep.norm360(lon - a) < span:
            return i + 1
    return 12


def find_aspects(points: dict, names=None):
    """points: {名: lon} → [{p1,p2,angle,name,symbol,orb,orb_factor}]，按容许度内命中。"""
    items = list(points.items())
    if names:
        allow = set(names)
        items = [(n, l) for n, l in items if n in allow]
    out = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            (n1, l1), (n2, l2) = items[i], items[j]
            sep = abs(ep.ang_diff(l1, l2))
            for ang, (nm, orb_max, sym) in ASPECTS.items():
                orb = abs(sep - ang)
                if orb <= orb_max:
                    out.append({'p1': n1, 'p2': n2, 'angle': ang, 'name': nm,
                                'symbol': sym, 'orb': round(orb, 2),
                                'orb_factor': round(1 - orb / orb_max, 3)})
                    break
    out.sort(key=lambda a: -a['orb_factor'])
    return out


def element_mode_balance(planets: dict):
    """十行星星座 → 元素/模式量化分布（加权：日月 1.0，水金火 0.8，木土 0.6，外三 0.5）。

    返回 {'element': {火:{'weight','pct','planets'},...}, 'mode': {...},
          'dominant_element','lacking_element','dominant_mode','lacking_mode'}。
    """
    wmap = {'Sun': 1.0, 'Moon': 1.0, 'Mercury': 0.8, 'Venus': 0.8, 'Mars': 0.8,
            'Jupiter': 0.6, 'Saturn': 0.6, 'Uranus': 0.5, 'Neptune': 0.5,
            'Pluto': 0.5}
    elements = {e: {'weight': 0.0, 'planets': []} for e in ('火', '土', '风', '水')}
    modes = {m: {'weight': 0.0, 'planets': []} for m in ('基本', '固定', '变动')}
    total = 0.0
    for name, info in planets.items():
        s = info['sign']
        w = wmap.get(name, 0.5)
        elements[SIGN_ELEMENT[s]]['weight'] += w
        elements[SIGN_ELEMENT[s]]['planets'].append(name)
        modes[SIGN_MODE[s]]['weight'] += w
        modes[SIGN_MODE[s]]['planets'].append(name)
        total += w
    for grp in (elements, modes):
        for k in grp:
            grp[k]['pct'] = round(100.0 * grp[k]['weight'] / total, 1) if total else 0.0
    def _dom(g):
        return max(g, key=lambda k: g[k]['weight'])

    def _lack(g):
        return min(g, key=lambda k: g[k]['weight'])
    return {'element': elements, 'mode': modes,
            'dominant_element': _dom(elements), 'lacking_element': _lack(elements),
            'dominant_mode': _dom(modes), 'lacking_mode': _lack(modes)}


def natal_chart(jd_ut: float, lat: float, lon_east: float,
                birth_time_known: bool = True):
    """本命盘主入口。

    jd_ut: 出生时刻儒略日（UT，需调用方完成时区/夏令时换算）
    birth_time_known=False：未知出生时辰 → 上升/宫位缺失（按中午 12:00 排，
    月亮可能 ±6° 偏差，报告须标注）。

    返回 {'planets': {名:{'lon','sign','deg','retro','house','cusp_warning'}},
          'houses': [12宫头], 'house_system', 'asc','mc','aspects',
          'balance', 'time_known'}。
    """
    planets = {}
    for name in ep.PLANETS:
        lon = (ep.sun_longitude(jd_ut) if name == 'Sun'
               else ep.moon_longitude(jd_ut) if name == 'Moon'
               else ep.planet_longitude(name, jd_ut))
        s = sign_of(lon)
        planets[name] = {'lon': round(lon, 2), 'sign': s['sign'],
                         'deg': round(s['deg'], 2), 'retro': ep.is_retrograde(name, jd_ut),
                         'house': None, 'cusp_warning': s['cusp_warning']}

    system = 'Placidus'
    if birth_time_known:
        cusps = houses_placidus(jd_ut, lat, lon_east)
        if cusps is None:
            system = 'Equal(高纬度退化)'
            cusps = houses_equal(ep.asc_longitude(jd_ut, lat, lon_east))
        asc, mc = cusps[0], cusps[9]
        for name in planets:
            planets[name]['house'] = house_of(planets[name]['lon'], cusps)
    else:
        system = '未知时辰(宫位不可用)'
        cusps = None
        asc = mc = None

    pts = {n: p['lon'] for n, p in planets.items()}
    if asc is not None:
        pts['ASC'], pts['MC'] = asc, mc
    aspects = find_aspects(pts)

    return {'planets': planets, 'houses': cusps, 'house_system': system,
            'asc': round(asc, 2) if asc is not None else None,
            'asc_sign': sign_of(asc)['sign'] if asc is not None else None,
            'mc': round(mc, 2) if mc is not None else None,
            'mc_sign': sign_of(mc)['sign'] if mc is not None else None,
            'aspects': aspects,
            'balance': element_mode_balance(planets),
            'time_known': birth_time_known}
