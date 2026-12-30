# -*- coding: utf-8 -*-
"""astro.chart：星座/宫位/相位/元素模式 单测。"""
import pytest
import astro_chart as chart_mod


class TestSignOf:
    def test_boundaries(self):
        assert chart_mod.sign_of(0.0)['sign'] == '白羊座'
        assert chart_mod.sign_of(29.999)['sign'] == '白羊座'
        assert chart_mod.sign_of(30.0)['sign'] == '金牛座'
        assert chart_mod.sign_of(359.9)['sign'] == '双鱼座'

    def test_deg_and_index(self):
        r = chart_mod.sign_of(45.5)
        assert r['sign'] == '金牛座'
        assert abs(r['deg'] - 15.5) < 1e-9
        assert r['sign_index'] == 1

    def test_cusp_warning(self):
        assert chart_mod.sign_of(0.3)['cusp_warning'] is True
        assert chart_mod.sign_of(29.99)['cusp_warning'] is True
        assert chart_mod.sign_of(29.0)['cusp_warning'] is False
        assert chart_mod.sign_of(15.0)['cusp_warning'] is False

    def test_sign_maps(self):
        assert len(chart_mod.SIGNS) == 12
        assert set(chart_mod.SIGN_ELEMENT.values()) <= {'火', '土', '风', '水'}
        assert set(chart_mod.SIGN_MODE.values()) <= {'基本', '固定', '变动'}
        assert chart_mod.SIGN_ELEMENT['白羊座'] == '火'
        assert chart_mod.SIGN_MODE['双鱼座'] == '变动'


class TestFindAspects:
    def test_exact_square(self):
        r = chart_mod.find_aspects({'A': 0.0, 'B': 93.0})
        assert len(r) == 1
        a = r[0]
        assert a['name'] == '刑相'
        assert a['angle'] == 90
        assert abs(a['orb'] - 3.0) < 1e-9
        assert abs(a['orb_factor'] - 0.5) < 1e-9
        assert a['p1'] == 'A' and a['p2'] == 'B'

    def test_conjunction_and_sort(self):
        r = chart_mod.find_aspects({'A': 0.0, 'B': 95.0, 'C': 100.0})
        assert len(r) == 2
        assert r[0]['orb_factor'] > r[1]['orb_factor']
        assert r[0]['name'] == '合相'
        assert r[1]['name'] == '刑相'

    def test_opposition(self):
        r = chart_mod.find_aspects({'A': 10.0, 'B': 188.0})
        assert len(r) == 1
        assert r[0]['name'] == '对冲'
        assert abs(r[0]['orb_factor'] - 0.75) < 1e-9

    def test_no_aspect(self):
        assert chart_mod.find_aspects({'A': 0.0, 'B': 45.0}) == []


class TestElementMode:
    def test_tiny_case(self):
        bal = chart_mod.element_mode_balance({
            'Sun': {'sign': '白羊座'}, 'Moon': {'sign': '摩羯座'}})
        assert bal['element']['火']['pct'] == 50.0
        assert bal['element']['土']['pct'] == 50.0
        assert bal['element']['火']['weight'] == 1.0
        assert bal['element']['火']['planets'] == ['Sun']
        assert bal['mode']['基本']['pct'] == 100.0
        assert bal['dominant_mode'] == '基本'
        assert bal['lacking_element'] in ('风', '水')

    def test_weights(self):
        bal = chart_mod.element_mode_balance({
            'Sun': {'sign': '白羊座'},
            'Mercury': {'sign': '狮子座'},
            'Jupiter': {'sign': '射手座'},
            'Uranus': {'sign': '金牛座'},
        })
        assert abs(bal['element']['火']['weight'] - 2.4) < 1e-9
        assert abs(bal['element']['火']['pct'] - round(100 * 2.4 / 2.9, 1)) < 0.05
        assert bal['dominant_element'] == '火'


class TestHouses:
    def test_placidus_anchors(self, demo_chart):
        h = demo_chart['houses']
        assert len(h) == 12
        assert abs(h[0] - demo_chart['asc']) < 0.01
        assert abs(h[9] - demo_chart['mc']) < 0.01

    def test_house_of(self, demo_chart):
        h = demo_chart['houses']
        lon = (demo_chart['asc'] + 2.0) % 360
        assert chart_mod.house_of(lon, demo_chart['houses']) == 1

    def test_houses_equal(self):
        h = chart_mod.houses_equal(100.0)
        assert len(h) == 12
        assert abs(h[0] - 100.0) < 1e-9
        assert abs(h[3] - 190.0) < 1e-9
        assert abs((h[11] + 30) % 360 - h[0]) < 1e-9


class TestNatalChart:
    def test_demo_anchors(self, demo_chart):
        c = demo_chart
        assert c['planets']['Sun']['sign'] == '金牛座'
        assert abs(c['planets']['Sun']['deg'] - 29.0) < 0.05
        assert c['planets']['Sun']['cusp_warning'] is False
        assert c['planets']['Moon']['sign'] == '双鱼座'
        assert c['planets']['Moon']['cusp_warning'] is True
        assert c['asc_sign'] == '天秤座'
        assert c['mc_sign'] == '巨蟹座'
        assert c['house_system'] == 'Placidus'
        # 太阳 58.99°、H9 宫头 58.01°（与 Swiss Ephemeris 一致）→ 9 宫
        assert c['planets']['Sun']['house'] == 9
        assert c['planets']['Moon']['house'] == 6
        assert len(c['aspects']) == 19
        assert c['time_known'] is True

    def test_demo_balance(self, demo_chart):
        bal = demo_chart['balance']
        assert bal['dominant_element'] == '土'
        assert bal['lacking_element'] == '风'
        total_pct = sum(v['pct'] for v in bal['element'].values())
        assert abs(total_pct - 100.0) < 0.5

    def test_no_time(self, demo_jd):
        c = chart_mod.natal_chart(demo_jd, 39.9042, 116.4074,
                                  birth_time_known=False)
        assert c['asc'] is None and c['mc'] is None
        assert c['asc_sign'] is None
        assert c['house_system'] == '未知时辰(宫位不可用)'
        assert c['houses'] is None
        assert c['planets']['Sun']['sign'] == '金牛座'
        assert c['planets']['Sun']['house'] is None

    def test_high_latitude_fallback(self, demo_jd):
        c = chart_mod.natal_chart(demo_jd, 80.0, 116.4074)
        assert c['house_system'] == 'Equal(高纬度退化)'
        assert c['asc'] is not None
        h = c['houses']
        for i in range(12):
            gap = (h[(i + 1) % 12] - h[i]) % 360
            assert abs(gap - 30.0) < 1e-6
