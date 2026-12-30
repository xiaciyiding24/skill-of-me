# -*- coding: utf-8 -*-
"""test_swisseph_golden.py — 与 Swiss Ephemeris 的对照锚点。

本仓库的引擎是纯标准库近似解，宫位/黄经是否"对"没法自证：拿天文台级开源
实现 Swiss Ephemeris（swehouse.c 的 Placidus + 完整 VSOP87/ELM 星历）当基准，
在同一样本网格上逐宫头、逐行星比对。未安装 pyswisseph 时整体跳过，不影响
技能本体的零依赖运行。

换算法（test_degraded_matches_se）：SE 在拱极区同样抛错，两端都退化才算一致。
"""
import sys

import pytest

sys.dont_write_bytecode = True

swe = pytest.importorskip('swisseph', reason='需 pip install pyswisseph')

import astro_chart as chart  # noqa: E402
import astro_ephemeris as ep  # noqa: E402

MAX_CUSP_DEG = 0.05      # 实测最大偏差 0.008°
MAX_ASCMC_DEG = 0.05     # 实测 ASC/MC 偏差 ~0.003°
MAX_PLANET_DEG = 0.5     # 实测最大 0.25°（土星 2100），JPL 简化根数的固有极限

# 采样网格：赤道/回归线/中纬/高纬/南半球/极北
SITES = [
    ('equator', 0.0, 116.4),
    ('tropic', 23.44, 116.4),
    ('Beijing', 39.9042, 116.4074),
    ('Harbin', 45.8038, 126.5349),
    ('London', 51.5, -0.13),
    ('StPetersburg', 60.0, 30.0),
    ('Urumqi', 43.8256, 87.6168),
    ('Sydney', -33.87, 151.2),
    ('Reykjavik', 64.1, -21.9),
    ('Tromso', 69.65, 18.9),
]

TIMES = [
    (1900, 1, 1, 0.0),
    (1958, 7, 4, 9.25),
    (1990, 5, 20, 6.5),
    (2000, 1, 1, 12.0),
    (2026, 9, 2, 4.0),
    (2100, 6, 15, 18.0),
]


def _ang_gap(a, b):
    return abs(((a - b + 180.0) % 360.0) - 180.0)


def _se_houses(year, month, day, hour, lat, lon):
    jd_se = swe.julday(year, month, day, hour)
    cusps, ascmc = swe.houses_ex(jd_se, lat, lon, b'P')
    return list(cusps), ascmc


class TestTimeFrame:
    @pytest.mark.parametrize('y,m,d,h', TIMES)
    def test_julian_day_matches_se(self, y, m, d, h):
        assert abs(ep.julian_day(y, m, d, h) - swe.julday(y, m, d, h)) < 1e-6

    def test_gmst_matches_se(self):
        # SE 的 sidtime 返回小时，×15 即度
        jd = swe.julday(2026, 9, 2, 4.0)
        assert _ang_gap(ep.gmst(jd), swe.sidtime(jd) * 15.0) < 0.02


class TestPlanets:
    @pytest.mark.parametrize('y,m,d,h', TIMES)
    def test_longitudes_within_tolerance(self, y, m, d, h):
        jd_se = swe.julday(y, m, d, h)
        jd = ep.julian_day(y, m, d, h)
        for name in ep.PLANETS:
            se = swe.calc_ut(jd_se, getattr(swe, {
                'Sun': 'SUN', 'Moon': 'MOON', 'Mercury': 'MERCURY',
                'Venus': 'VENUS', 'Mars': 'MARS', 'Jupiter': 'JUPITER',
                'Saturn': 'SATURN', 'Uranus': 'URANUS', 'Neptune': 'NEPTUNE',
                'Pluto': 'PLUTO'}[name]), swe.FLG_TROPICAL)[0][0]
            assert _ang_gap(se, ep.planet_longitude(name, jd)) <= MAX_PLANET_DEG, \
                f'{name} @ {y}-{m:02d}-{d:02d}'

    def test_retrograde_matches_se(self):
        # 逆行是评分方向性最强的属性，逐日扫 2026 全年比对。
        # 留 stations 容差：我们是 ±0.5 天差分，SE 是瞬时导数，换向当天必然打架。
        jd0 = swe.julday(2026, 1, 1, 0.0)
        mismatch = []
        for i in range(366):
            for name in ('Mercury', 'Venus', 'Mars', 'Jupiter', 'Saturn'):
                speed = swe.calc_ut(jd0 + i, getattr(swe, name.upper()),
                                   swe.FLG_SPEED)[0][3]
                if abs(speed) < 0.02:      # 驻点附近不比对
                    continue
                se_retro = speed < 0
                if se_retro != ep.is_retrograde(name, ep.julian_day(2026, 1, 1) + i):
                    mismatch.append((i, name, speed))
        assert not mismatch, f'逆行判定与 SE 不一致: {mismatch[:5]}'


class TestPlacidus:
    @pytest.mark.parametrize('tag,lat,lon', SITES)
    @pytest.mark.parametrize('y,m,d,h', TIMES)
    def test_cusps_match_se(self, tag, lat, lon, y, m, d, h):
        jd = ep.julian_day(y, m, d, h)
        ours = chart.houses_placidus(jd, lat, lon)
        try:
            se, _ascmc = _se_houses(y, m, d, h, lat, lon)
            se_failed = False
        except Exception:
            se_failed = True
        if se_failed:
            # SE 在拱极区直接报错，我们也必须退化（而不是给出错误宫头）
            assert ours is None, f'{tag} 应退化为整宫制'
            return
        assert ours is not None, f'{tag} 不该退化'
        for i, (want, got) in enumerate(zip(se, ours), 1):
            assert _ang_gap(want, got) <= MAX_CUSP_DEG, \
                f'{tag} H{i} @ {y}-{m:02d}-{d:02d}: SE {want:.3f} vs {got:.3f}'

    @pytest.mark.parametrize('tag,lat,lon', SITES[:9])
    def test_asc_mc_match_se(self, tag, lat, lon):
        jd_se = swe.julday(1990, 5, 20, 6.5)
        _c, ascmc = _se_houses(1990, 5, 20, 6.5, lat, lon)
        jd = ep.julian_day(1990, 5, 20, 6.5)
        assert _ang_gap(ascmc[0], ep.asc_longitude(jd, lat, lon)) <= MAX_ASCMC_DEG, tag
        assert _ang_gap(ascmc[1], ep.mc_longitude(jd, lon)) <= MAX_ASCMC_DEG, tag

    def test_regression_lower_quadrant_sign(self):
        """历史缺陷：2/3 宫把半弧取负，Reykjavik 一度偏 62°。此处钉住不再回退。"""
        jd = ep.julian_day(1990, 5, 20, 6.5)
        se, _ = _se_houses(1990, 5, 20, 6.5, 64.1, -21.9)
        ours = chart.houses_placidus(jd, 64.1, -21.9)
        assert _ang_gap(se[1], ours[1]) < 1.0, 'H2 又跑偏了'
        assert _ang_gap(se[2], ours[2]) < 1.0, 'H3 又跑偏了'
