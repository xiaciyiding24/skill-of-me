# -*- coding: utf-8 -*-
"""test_cities.py — 城市库与夏令时。"""
import sys

import pytest

sys.dont_write_bytecode = True

import astro_cities as cities  # noqa: E402


class TestNormalize:
    def test_exact(self):
        assert cities.normalize_city('北京') == '北京'

    def test_suffix(self):
        assert cities.normalize_city('北京市') == '北京'
        assert cities.normalize_city('广州市') == '广州'

    def test_spaces(self):
        assert cities.normalize_city(' 上海 ') == '上海'

    def test_prefix_match(self):
        assert cities.normalize_city('北京朝阳区') == '北京'
        assert cities.normalize_city('深圳南山') == '深圳'

    def test_unknown_passthrough(self):
        assert cities.normalize_city('火星基地') == '火星基地'

    def test_province_level_names(self):
        """「吉林省」是省，不能被前缀匹配成吉林市（中心差 300km，上升点差 1°+）。"""
        assert cities.normalize_city('吉林省') == '吉林省'
        assert cities.normalize_city('河北省') == '河北省'
        assert cities.normalize_city('内蒙古自治区') == '内蒙古自治区'
        assert cities.normalize_city('新疆维吾尔自治区') == '新疆维吾尔自治区'
        # 但省级全称里指城市本身的（港澳）仍要落到城市
        assert cities.normalize_city('香港特别行政区') == '香港'
        assert cities.normalize_city('澳门特别行政区') == '澳门'
        assert cities.lookup('吉林省') is None
        assert cities.lookup('吉林市')['city'] == '吉林'

    def test_empty(self):
        assert cities.normalize_city('') == ''


class TestLookup:
    def test_hit(self):
        r = cities.lookup('杭州')
        assert r and abs(r['lat'] - 30.2741) < 0.01 and abs(r['lon'] - 120.1551) < 0.01
        assert r['province'] == '浙江'

    def test_alias_flag(self):
        assert cities.lookup('杭州市')['matched'] is True
        assert cities.lookup('杭州')['matched'] is False

    def test_miss(self):
        assert cities.lookup('半人马座α') is None

    def test_coverage(self):
        # 至少覆盖全部省会级城市 + 直辖市
        for c in ['北京', '上海', '天津', '重庆', '广州', '成都', '拉萨',
                  '乌鲁木齐', '哈尔滨', '海口', '香港', '澳门', '台北']:
            assert c in cities.CITIES

    def test_coordinates_valid(self):
        for name, (lat, lon, prov) in cities.CITIES.items():
            assert -90 <= lat <= 90, name
            assert -180 <= lon <= 180, name
            assert prov, name


class TestDST:
    @pytest.mark.parametrize('d,hour,expect', [
        ('1986-05-04', 1.5, False),    # 起算日凌晨 2 点才拨快
        ('1986-05-04', 2.5, True),
        ('1986-09-14', 1.5, True),     # 结束日凌晨 2 点即还原
        ('1986-09-14', 2.5, False),
        ('1986-09-15', None, False),
        ('1990-06-01', None, True),
        ('1990-04-14', None, False),   # 1990 年 4 月 15 日才进入夏令时
        ('1990-04-15', 1.5, False),
        ('1990-04-15', 2.0, True),
        ('1991-09-15', 1.5, True),
        ('1991-09-16', None, False),
        ('1992-06-01', None, False),
        ('1985-06-01', None, False),
        ('2026-08-01', None, False),
    ])
    def test_windows(self, d, hour, expect):
        assert cities.is_dst(d, hour) is expect

    def test_offset(self):
        assert cities.utc_offset_hours('1990-07-01') == 9.0
        assert cities.utc_offset_hours('1990-01-01') == 8.0
        assert cities.utc_offset_hours('1990-07-01', use_dst=False) == 8.0
        assert cities.utc_offset_hours('2026-01-01') == 8.0

    def test_switch_intraday(self):
        """同一天里 01:00 与 03:00 的时差必须能区分出来。"""
        assert cities.utc_offset_hours('1990-04-15', hour=1.0) == 8.0
        assert cities.utc_offset_hours('1990-04-15', hour=3.0) == 9.0
        assert cities.utc_offset_hours('1990-09-16', hour=1.0) == 9.0
        assert cities.utc_offset_hours('1990-09-16', hour=3.0) == 8.0

    def test_bad_input(self):
        assert cities.is_dst('') is False
        assert cities.is_dst(None) is False
        assert cities.is_dst('2026-13-45') is False
        assert cities.is_dst('not-a-date') is False
