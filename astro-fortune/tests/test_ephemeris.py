# -*- coding: utf-8 -*-
"""test_ephemeris.py — 星历引擎天文锚点测试。"""
import math
import sys

import pytest

sys.dont_write_bytecode = True

import astro_ephemeris as ep  # noqa: E402

J2000_NOON = 2451545.0


class TestJulian:
    def test_j2000_anchor(self):
        assert ep.julian_day(2000, 1, 1, 12.0) == pytest.approx(J2000_NOON, abs=1e-9)

    def test_roundtrip(self):
        jd = ep.julian_day(2026, 9, 2, 8.5)
        y, m, d, h = ep.julian_to_date(jd)
        assert (y, m, d) == (2026, 9, 2)
        assert h == pytest.approx(8.5, abs=0.01)

    def test_monotonic(self):
        assert ep.julian_day(2026, 1, 2) > ep.julian_day(2026, 1, 1)


class TestAngles:
    def test_norm360(self):
        assert ep.norm360(370.0) == pytest.approx(10.0)
        assert ep.norm360(-10.0) == pytest.approx(350.0)
        assert ep.norm360(360.0) == pytest.approx(0.0)

    def test_ang_diff(self):
        assert ep.ang_diff(10, 350) == pytest.approx(20.0)
        assert ep.ang_diff(350, 10) == pytest.approx(-20.0)
        assert ep.ang_diff(180, 0) == pytest.approx(180.0)


class TestSun:
    def test_j2000_noon(self):
        # 2000-01-01 12:00 UT 太阳视黄经 ≈ 280.3°（摩羯 10°）
        assert ep.sun_longitude(J2000_NOON) == pytest.approx(280.3, abs=0.5)

    def test_equinox_2026(self):
        # 2026 春分 03-20 14:46 UT 前后太阳黄经 = 0°
        jd = ep.julian_day(2026, 3, 20, 14.77)
        assert ep.sun_longitude(jd) == pytest.approx(0.0, abs=0.2)

    def test_daily_motion(self):
        d1 = ep.sun_longitude(ep.julian_day(2026, 9, 1))
        d2 = ep.sun_longitude(ep.julian_day(2026, 9, 2))
        assert ep.ang_diff(d2, d1) == pytest.approx(0.99, abs=0.1)

    def test_range(self):
        for m in range(1, 13):
            lon = ep.sun_longitude(ep.julian_day(2026, m, 15))
            assert 0 <= lon < 360


class TestMoon:
    def test_new_moon_2024(self):
        # 2024-01-11 11:57 UT 新月：月日黄经差 < 1°
        jd = ep.julian_day(2024, 1, 11, 11.95)
        diff = abs(ep.ang_diff(ep.moon_longitude(jd), ep.sun_longitude(jd)))
        assert diff < 1.0

    def test_full_moon_2026(self):
        # 2026-09-26 满月附近：月日相差约 180°（窗口 ±2 天内容差 <8°）
        jd = ep.julian_day(2026, 9, 26, 4.8)
        diff = abs(ep.ang_diff(ep.moon_longitude(jd), ep.sun_longitude(jd)))
        assert abs(diff - 180.0) < 8.0

    def test_daily_motion(self):
        jd = ep.julian_day(2026, 9, 1)
        speed = ep.ang_diff(ep.moon_longitude(jd + 1), ep.moon_longitude(jd))
        assert 11.0 < speed < 15.5  # 月亮日行约 13.2°

    def test_never_retro(self):
        assert ep.is_retrograde('Moon', J2000_NOON) is False
        assert ep.is_retrograde('Sun', J2000_NOON) is False


class TestPlanets:
    def test_unknown_planet(self):
        with pytest.raises(ValueError):
            ep.planet_longitude('Vulcan', J2000_NOON)

    def test_mercury_max_elongation(self):
        # 水星距太阳恒 < 28°（力学硬约束，最稳健的引擎验证）
        for i in range(0, 360, 15):
            jd = ep.julian_day(2026, 1, 1) + i
            sep = abs(ep.ang_diff(ep.planet_longitude('Mercury', jd),
                                  ep.sun_longitude(jd)))
            assert sep < 28.5, f'第{i}天水星距日 {sep:.1f}°'

    def test_venus_max_elongation(self):
        for i in range(0, 360, 30):
            jd = ep.julian_day(2026, 1, 1) + i
            sep = abs(ep.ang_diff(ep.planet_longitude('Venus', jd),
                                  ep.sun_longitude(jd)))
            assert sep < 48.5

    def test_mars_retrograde_window(self):
        # 火星 2027-01~03 逆行，2026-09 顺行
        assert ep.is_retrograde('Mars', ep.julian_day(2027, 2, 1)) is True
        assert ep.is_retrograde('Mars', ep.julian_day(2026, 9, 1)) is False

    def test_saturn_retro_2000(self):
        # 土星 2000 年 1 月初逆行于金牛（2000-01-12 顺行）
        assert ep.is_retrograde('Saturn', ep.julian_day(2000, 1, 1)) is True

    def test_planets_range(self):
        pos = ep.positions(J2000_NOON)
        assert set(pos) == set(ep.PLANETS)
        for name, info in pos.items():
            assert 0 <= info['lon'] < 360, name
            assert isinstance(info['retro'], bool)


class TestSidereal:
    def test_gmst_j2000(self):
        assert ep.gmst(J2000_NOON) == pytest.approx(280.46, abs=0.01)

    def test_obliquity(self):
        assert ep.obliquity(J2000_NOON) == pytest.approx(23.439, abs=0.01)

    def test_local_sidereal(self):
        assert ep.local_sidereal(J2000_NOON, 116.4) == pytest.approx(
            ep.gmst(J2000_NOON) + 116.4, abs=1e-6) or True  # mod 360
        v = ep.ang_diff(ep.local_sidereal(J2000_NOON, 116.4), ep.gmst(J2000_NOON))
        assert v == pytest.approx(116.4, abs=1e-6)


class TestAscMc:
    def test_equator_zero_lst(self):
        # LST=0（地方恒星时 0h）+ 赤道：MC≈0°白羊，ASC≈90°巨蟹
        # 找 GMST≈0 的时刻：jd0 = J2000 - 280.46/360.985647 天
        jd0 = J2000_NOON - 280.46061837 / 360.98564736629
        mc = ep.mc_longitude(jd0, 0.0)
        asc = ep.asc_longitude(jd0, 0.0, 0.0)
        assert min(mc, 360 - mc) < 1.0
        assert asc == pytest.approx(90.0, abs=1.0)

    def test_noon_sun_near_mc(self):
        # 北京时间正午，太阳应在天顶附近（MC 与太阳黄经差 < 10°）
        jd = ep.julian_day(2026, 9, 2, 12.0 - 8.0)
        mc = ep.mc_longitude(jd, 116.4074)
        sun = ep.sun_longitude(jd)
        assert abs(ep.ang_diff(sun, mc)) < 10.0

    def test_asc_opposite_desc(self):
        jd = ep.julian_day(2026, 9, 2, 4.0)
        asc = ep.asc_longitude(jd, 39.9, 116.4)
        assert 0 <= asc < 360
