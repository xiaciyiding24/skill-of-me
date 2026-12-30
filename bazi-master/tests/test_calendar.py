# -*- coding: utf-8 -*-
"""历法层锚点测试（数据经 sxtwl×lunar_python 双库交叉验证后锁死）。"""
import datetime as _dt
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bazi"))

import calendar_cn as C  # noqa: E402


class TestLunar(unittest.TestCase):
    def test_anchors(self):
        cases = [
            ((2024, 2, 10), (2024, 1, 1, False)),   # 2024春节
            ((1949, 10, 1), (1949, 8, 10, False)),
            ((2000, 1, 1), (1999, 11, 25, False)),
            ((2020, 6, 6), (2020, 4, 15, True)),    # 闰四月十五
            ((2057, 9, 28), (2057, 9, 1, False)),   # 朔日争议裁定锚点
        ]
        for (gy, gm, gd), expect in cases:
            self.assertEqual(C.solar_to_lunar(_dt.date(gy, gm, gd)), expect)

    def test_roundtrip(self):
        for args in [(2020, 4, 15, True), (2024, 1, 1, False),
                     (1990, 6, 25, False), (2033, 11, 1, True)]:
            sd = C.lunar_to_solar(*args)
            self.assertEqual(C.solar_to_lunar(sd), args)

    def test_invalid_lunar(self):
        with self.assertRaises(C.CalendarError):
            C.lunar_to_solar(2023, 2, 31)      # 无三十一日
        with self.assertRaises(C.CalendarError):
            C.lunar_to_solar(2024, 4, 15, True)  # 2024无闰四月
        with self.assertRaises(C.CalendarError):
            C.solar_to_lunar(_dt.date(1899, 12, 31))

    def test_coverage_1900_2100(self):
        self.assertEqual(len(C.LUNAR_YEARS), 201)
        for y in (1900, 1950, 2000, 2057, 2100):
            self.assertIn(y, C.LUNAR_YEARS)


class TestSolarTerms(unittest.TestCase):
    def test_anchors(self):
        self.assertEqual(C.term_datetime(2024, 2),
                         _dt.datetime(2024, 2, 4, 16, 26))    # 立春
        self.assertEqual(C.term_datetime(2024, 23),
                         _dt.datetime(2024, 12, 21, 17, 20))  # 冬至
        self.assertEqual(C.term_datetime(2020, 0).month, 1)   # 小寒

    def test_table_complete(self):
        self.assertEqual(len(C.TERMS), 201)
        for y in (1900, 1984, 2008, 2062, 2100):
            self.assertEqual(len(C.terms_of_year(y)), 24)

    def test_month_info_boundary(self):
        # 立春 2024-02-04 16:26 前后月支切换 丑→寅
        before = C.month_info_at(_dt.datetime(2024, 2, 4, 16, 0))
        after = C.month_info_at(_dt.datetime(2024, 2, 4, 17, 0))
        self.assertEqual(before, (0, 1))     # 小寒节 → 丑月
        self.assertEqual(after, (2, 2))      # 立春节 → 寅月

    def test_neighbor_jie(self):
        p, n = C.neighbor_jie(_dt.datetime(1990, 8, 15, 7, 30))
        self.assertEqual(p, _dt.datetime(1990, 8, 8, 2, 45))   # 立秋
        self.assertEqual(n, _dt.datetime(1990, 9, 8, 5, 37))   # 白露


class TestGZ(unittest.TestCase):
    def test_day_anchor(self):
        self.assertEqual(C.gz_name(C.day_gz_index(_dt.date(1949, 10, 1))), "甲子")
        self.assertEqual(C.gz_name(C.day_gz_index(_dt.date(2000, 1, 1))), "戊午")
        self.assertEqual(C.gz_name(C.day_gz_index(_dt.date(2026, 8, 30))), "丙子")

    def test_year_gz(self):
        self.assertEqual(C.gz_name(C.year_gz_index_by_solaryear(1984)), "甲子")
        self.assertEqual(C.gz_name(C.year_gz_index_by_solaryear(2024)), "甲辰")

    def test_winter_solstice_in_month11(self):
        # 冬月铁律抽样：冬至所在月必为冬月
        for y in (1900, 1960, 2033, 2100):
            t = C.term_datetime(y, 23)
            ly, lm, _ld, _leap = C.solar_to_lunar(t.date())
            self.assertEqual(lm, 11, f"{y}冬至应落冬月，实为{lm}月")


if __name__ == "__main__":
    unittest.main(verbosity=2)
