# -*- coding: utf-8 -*-
"""astro_ephemeris.py — 星历引擎（纯标准库，离线计算太阳/月亮/行星视黄经）

算法来源与精度：
  - 太阳：VSOP87 截断式（《Astronomical Algorithms》Meeus 第25章），误差 < 0.01°
  - 月亮：Meeus 第47章主项截断（13 个主摄动项），误差 < 0.3°（星座判定 30°/宫足够；
    距星座边界 < 0.6° 时 chart.py 会给出“边界提示”）
  - 行星：JPL 开普勒根数表（Keplerian Elements for Approximate Positions of the
    Major Planets，J2000 根数+世纪变率）→ 日心坐标 → 地心黄经，再叠加一般岁差
    与章动主项换算到"回归年分点（equinox of date）"，与太阳/月亮/宫位同框；
    内行星误差 < 1°，外行星 < 2°（300 年区间内），满足星座/宫位/相位级分析
  - 上升/中天：GMST 恒星时 + 黄赤交角标准式
所有角度返回 [0, 360) 度。逆行判定：比较 jd±0.5 天黄经差。
"""
from __future__ import annotations

import datetime
import math
import sys

sys.dont_write_bytecode = True

DEG = math.pi / 180.0
J2000 = 2451545.0
GREGORIAN_CUTOVER = (1582, 10, 15)   # 格里历启用日：之前按儒略历
GREGORIAN_CUTOVER = (1582, 10, 15)   # 格里历颁布日；之前按儒略历计算
P_GENERAL = 1.3969711                 # 一般岁差：度/儒略世纪（J2000 → 当回归年）

PLANETS = ['Sun', 'Moon', 'Mercury', 'Venus', 'Mars',
           'Jupiter', 'Saturn', 'Uranus', 'Neptune', 'Pluto']

PLANET_CN = {'Sun': '太阳', 'Moon': '月亮', 'Mercury': '水星', 'Venus': '金星',
             'Mars': '火星', 'Jupiter': '木星', 'Saturn': '土星',
             'Uranus': '天王星', 'Neptune': '海王星', 'Pluto': '冥王星'}

# JPL 开普勒根数：a(AU), e, i(°), L(平黄经°), ϖ(近日点黄经°), Ω(升交点黄经°)
# + 每儒略世纪变率。EM Bary = 地月质心（用于地心换算）。
_KEPLER = {
    'EMBary': ((1.00000261, 0.01671123, -0.00001531, 100.46457166, 102.93768193, 0.0),
               (0.00000562, -0.00004392, -0.01294668, 35999.37244981, 0.32327364, 0.0)),
    'Mercury': ((0.38709927, 0.20563593, 7.00497902, 252.25032350, 77.45779628, 48.33076593),
                (0.00000037, 0.00001906, -0.00594749, 149472.67411175, 0.16047689, -0.12534081)),
    'Venus': ((0.72333566, 0.00677672, 3.39467605, 181.97909950, 131.60246718, 76.67984255),
              (0.00000390, -0.00004107, -0.00078890, 58517.81538729, 0.00268329, -0.27769418)),
    'Mars': ((1.52371034, 0.09339410, 1.84969142, -4.55343205, -23.94362959, 49.55953891),
             (0.00001847, 0.00007882, -0.00813131, 19140.30268499, 0.44441088, -0.29257343)),
    'Jupiter': ((5.20288700, 0.04838624, 1.30439695, 34.39644051, 14.72847983, 100.47390909),
                (-0.00011607, -0.00013253, -0.00183714, 3034.74612775, 0.21252668, 0.20469106)),
    'Saturn': ((9.53667594, 0.05386179, 2.48599187, 49.95424423, 92.59887831, 113.66242448),
               (-0.00125060, -0.00050991, 0.00193609, 1222.49362201, -0.41897216, -0.28867794)),
    'Uranus': ((19.18916464, 0.04725744, 0.77263783, 313.23810451, 170.95427630, 74.01692503),
               (-0.00196176, -0.00004397, -0.00242939, 428.48202785, 0.40805281, 0.04240589)),
    'Neptune': ((30.06992276, 0.00859048, 1.77004347, -55.12002969, 44.96476227, 131.78422574),
                (0.00026291, 0.00005105, 0.00035372, 218.45945325, -0.32241464, -0.00508664)),
    'Pluto': ((39.48211675, 0.24882730, 17.14001206, 238.92903833, 224.06891629, 110.30393684),
              (-0.00031596, 0.00005170, 0.00004818, 145.20780515, -0.04062942, -0.01183482)),
}


def norm360(x: float) -> float:
    return x % 360.0


def ang_diff(a: float, b: float) -> float:
    """a-b 的最小有向角差，落在 (-180, 180]。"""
    d = (a - b) % 360.0
    if d > 180.0:
        d -= 360.0
    return d


def julian_day(year: int, month: int, day: int, hour: float = 0.0) -> float:
    """公历 → 儒略日（UT）。

    非法日期（2 月 30 日、月份越界…）抛 ValueError；1582-10-15 之前按儒略历
    （格里历当年还没颁布，用格里高利修正项会凭空造出 10 天偏差）。
    """
    year, month, day = int(year), int(month), int(day)
    if not 1 <= month <= 12:
        raise ValueError(f'非法月份 {month}')
    if not 1 <= day <= 31:
        raise ValueError(f'非法日期 {day}')
    datetime.date(year, month, day)          # 统一校验月内天数
    y, m = year, month
    if m <= 2:
        y, m = y - 1, m + 12
    if (year, month, day) < GREGORIAN_CUTOVER:
        b = 0.0
    else:
        a = y // 100
        b = 2 - a + a // 4
    jd = (int(365.25 * (y + 4716)) + int(30.6001 * (m + 1)) + day + b - 1524.5)
    return jd + hour / 24.0


def julian_to_date(jd: float):
    """儒略日 → (year, month, day, hour_float)（UT，测试/调试用）。"""
    z = int(jd + 0.5)
    f = (jd + 0.5) - z
    if z >= 2299161:
        alpha = int((z - 1867216.25) / 36524.25)
        a = z + 1 + alpha - alpha // 4
    else:
        a = z
    b = a + 1524
    c = int((b - 122.1) / 365.25)
    d = int(365.25 * c)
    e = int((b - d) / 30.6001)
    day = b - d - int(30.6001 * e) + f
    month = e - 1 if e < 14 else e - 13
    year = c - 4716 if month > 2 else c - 4715
    dd = int(day)
    hour = (day - dd) * 24.0
    return year, month, dd, hour


def _centuries(jd: float) -> float:
    return (jd - J2000) / 36525.0


def obliquity(jd: float) -> float:
    """黄赤交角（度，含章动主项修正）。"""
    t = _centuries(jd)
    eps = (23.4392911 - 0.0130042 * t - 1.64e-7 * t * t + 5.04e-7 * t ** 3)
    omega = 125.04 - 1934.136 * t
    return eps + 0.00256 * math.cos(omega * DEG)


def sun_longitude(jd: float) -> float:
    """太阳视黄经（度）。"""
    t = _centuries(jd)
    l0 = norm360(280.46646 + 36000.76983 * t + 0.0003032 * t * t)
    m = norm360(357.52911 + 35999.05029 * t - 0.0001537 * t * t)
    c = ((1.914602 - 0.004817 * t - 0.000014 * t * t) * math.sin(m * DEG)
         + (0.019993 - 0.000101 * t) * math.sin(2 * m * DEG)
         + 0.000289 * math.sin(3 * m * DEG))
    omega = 125.04 - 1934.136 * t
    return norm360(l0 + c - 0.00569 - 0.00478 * math.sin(omega * DEG))


def moon_longitude(jd: float) -> float:
    """月亮黄经（度，13 主项截断）。"""
    t = _centuries(jd)
    lp = norm360(218.3164477 + 481267.88123421 * t - 0.0015786 * t ** 2
                 + t ** 3 / 538841.0 - t ** 4 / 65194000.0)
    d = norm360(297.8501921 + 445267.1114034 * t - 0.0018819 * t ** 2
                + t ** 3 / 545868.0 - t ** 4 / 113065000.0)
    m = norm360(357.5291092 + 35999.0502909 * t - 0.0001536 * t ** 2
                + t ** 3 / 24490000.0)
    mp = norm360(134.9633964 + 477198.8675055 * t + 0.0087414 * t ** 2
                 + t ** 3 / 69699.0 - t ** 4 / 14712000.0)
    f = norm360(93.2720950 + 483202.0175233 * t - 0.0036539 * t ** 2
                - t ** 3 / 3526000.0 + t ** 4 / 863310000.0)
    lon = (lp
           + 6.288774 * math.sin(mp * DEG)
           + 1.274027 * math.sin((2 * d - mp) * DEG)
           + 0.658314 * math.sin(2 * d * DEG)
           + 0.213618 * math.sin(2 * mp * DEG)
           - 0.185116 * math.sin(m * DEG)
           - 0.114332 * math.sin(2 * f * DEG)
           + 0.058793 * math.sin((2 * d - 2 * mp) * DEG)
           + 0.057066 * math.sin((2 * d - m - mp) * DEG)
           + 0.053322 * math.sin((2 * d + mp) * DEG)
           + 0.045758 * math.sin((2 * d - m) * DEG)
           - 0.040923 * math.sin((mp - m) * DEG)
           - 0.034720 * math.sin(d * DEG)
           - 0.030383 * math.sin((m + mp) * DEG))
    return norm360(lon)


def _kepler_elements(name: str, jd: float):
    (a0, e0, i0, l0, p0, o0), (da, de, di, dl, dp, do) = _KEPLER[name]
    t = _centuries(jd)
    return (a0 + da * t, e0 + de * t, i0 + di * t,
            norm360(l0 + dl * t), norm360(p0 + dp * t), norm360(o0 + do * t))


def _solve_kepler(m_rad: float, e: float) -> float:
    """解开普勒方程 E - e·sinE = M（牛顿迭代）。"""
    en = m_rad + e * math.sin(m_rad)
    for _ in range(12):
        den = 1 - e * math.cos(en)
        if abs(den) < 1e-12:
            break
        de = (en - e * math.sin(en) - m_rad) / den
        en -= de
        if abs(de) < 1e-10:
            break
    return en


def _heliocentric_xyz(name: str, jd: float):
    """行星日心黄道直角坐标（AU）。"""
    a, e, inc, L, p, om = _kepler_elements(name, jd)
    m = norm360(L - p) * DEG
    en = _solve_kepler(m, e)
    xp = a * (math.cos(en) - e)
    yp = a * math.sqrt(max(1e-12, 1 - e * e)) * math.sin(en)
    v = math.atan2(yp, xp)              # 真近点角
    r = math.hypot(xp, yp)
    w = (p - om) * DEG                  # 近日点幅角
    cw, sw = math.cos(w + v), math.sin(w + v)
    co, so = math.cos(om * DEG), math.sin(om * DEG)
    ci = math.cos(inc * DEG)
    x = r * (co * cw - so * sw * ci)
    y = r * (so * cw + co * sw * ci)
    z = r * sw * math.sin(inc * DEG)
    return x, y, z


def _nutation_longitude(t: float) -> float:
    """章动在黄经上的主项 Δψ（度）。"""
    omega = 125.04 - 1934.136 * t
    return -0.00478 * math.sin(omega * DEG)


def planet_longitude(name: str, jd: float) -> float:
    """行星地心视黄经（度）。name ∈ _KEPLER（不含 EMBary）。"""
    if name == 'Sun':
        return sun_longitude(jd)
    if name == 'Moon':
        return moon_longitude(jd)
    if name not in _KEPLER or name == 'EMBary':
        raise ValueError(f'未知行星 {name}')
    x, y, _z = _heliocentric_xyz(name, jd)
    ex, ey, _ez = _heliocentric_xyz('EMBary', jd)
    t = _centuries(jd)
    # JPL 根数表定标在 J2000 分点，绕黄极旋转 (P_GENERAL·t + Δψ) 才落到
    # "当回归年"黄道系——与太阳/月亮/宫位同一参考框，否则 1900 年前后生人
    # 的行星整体偏移 ~1.4°/世纪。
    geo = math.degrees(math.atan2(y - ey, x - ex))
    return norm360(geo + P_GENERAL * t + _nutation_longitude(t))


def is_retrograde(name: str, jd: float) -> bool:
    """逆行判定：jd+0.5 天黄经较 jd-0.5 天回退。太阳/月亮恒顺行。"""
    if name in ('Sun', 'Moon'):
        return False
    return ang_diff(planet_longitude(name, jd + 0.5),
                    planet_longitude(name, jd - 0.5)) < 0


def positions(jd: float, names=None) -> dict:
    """所有行星地心黄经 + 逆行标记：{name: {'lon','retro'}}。"""
    out = {}
    for n in (names or PLANETS):
        out[n] = {'lon': planet_longitude(n, jd) if n not in ('Sun', 'Moon')
                  else (sun_longitude(jd) if n == 'Sun' else moon_longitude(jd)),
                  'retro': is_retrograde(n, jd)}
    return out


def gmst(jd: float) -> float:
    """格林尼治平恒星时（度）。"""
    t = _centuries(jd)
    return norm360(280.46061837 + 360.98564736629 * (jd - J2000)
                   + 0.000387933 * t * t - t ** 3 / 38710000.0)


def local_sidereal(jd: float, lon_east: float) -> float:
    """地方恒星时（度）。lon_east 东经为正。"""
    return norm360(gmst(jd) + lon_east)


def mc_longitude(jd: float, lon_east: float) -> float:
    """中天（MC）黄经。"""
    theta = local_sidereal(jd, lon_east) * DEG
    eps = obliquity(jd) * DEG
    return norm360(math.degrees(math.atan2(math.sin(theta),
                                           math.cos(theta) * math.cos(eps))))


def asc_longitude(jd: float, lat: float, lon_east: float) -> float:
    """上升点（ASC）黄经。λ = atan2(cos θ, -(sin θ·cos ε + tan φ·sin ε))。"""
    theta = local_sidereal(jd, lon_east) * DEG
    eps = obliquity(jd) * DEG
    phi = lat * DEG
    den = -(math.sin(theta) * math.cos(eps) + math.tan(phi) * math.sin(eps))
    return norm360(math.degrees(math.atan2(math.cos(theta), den)))
