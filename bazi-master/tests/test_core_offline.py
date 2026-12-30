# -*- coding: utf-8 -*-
"""核心深挖测试（离线确定性规则的全矩阵/归纳/边界用例）。

覆盖：五鼠遁/五虎遁经典锚点、时支边界、节气月跨年、六十甲子归纳、
评分分档边界、命卦五黄归位、八宅全矩阵、玄空飞星满盘校验、
旬空六甲旬全表、坐向解析、历法往返、日柱锚、报告落盘与确定性。
"""
import datetime as _dt
import re
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bazi"))

import pillar as P          # noqa: E402
import calendar_cn as C     # noqa: E402
import elements as E        # noqa: E402
import dayun as D           # noqa: E402
import fortune as F         # noqa: E402
import fengshui as FS       # noqa: E402
import analysis as A        # noqa: E402
import report as R          # noqa: E402


def make_chart(**kw):
    ch = P.build_chart("李工", kw.pop("gender", "male"), 1990, 8, 15, 7, 30,
                       city_name=kw.pop("city", "济南"), **kw)
    return ch, A.analyze(ch)


class TestPillarAnchors(unittest.TestCase):
    def test_four_pillars_anchor(self):
        """锚点命盘：1990-08-15 07:30 济南 男 → 庚午/甲申/壬子/甲辰。"""
        ch, _ = make_chart()
        self.assertEqual(ch.gz_names, ["庚午", "甲申", "壬子", "甲辰"])

    def test_wu_shu_dun_heads(self):
        """五鼠遁五组起首：甲己甲/乙庚丙/丙辛戊/丁壬庚/戊癸壬。"""
        for day_gan, zi_gan in ((0, 0), (5, 0), (1, 2), (6, 2), (2, 4),
                                (7, 4), (3, 6), (8, 6), (4, 8), (9, 8)):
            self.assertEqual(P.wu_shu_dun(day_gan, 0), zi_gan, day_gan)
        # 壬日辰时 → 甲辰（锚点命盘时柱）
        self.assertEqual(C.GAN[P.wu_shu_dun(8, 4)], "甲")

    def test_wu_hu_dun_heads(self):
        """五虎遁：甲己丙首/乙庚戊头/丙辛庚起/丁壬壬流/戊癸甲寅。"""
        for year_gan, yin_gan in ((0, 2), (5, 2), (1, 4), (6, 4), (2, 6),
                                  (7, 6), (3, 8), (8, 8), (4, 0), (9, 0)):
            self.assertEqual(P.wu_hu_dun(year_gan, 2), yin_gan, year_gan)
        # 庚年(6)申月 → 甲申（锚点命盘月柱）
        self.assertEqual(C.GAN[P.wu_hu_dun(6, 8)] + C.ZHI[8], "甲申")

    def test_hour_zhi_index_bounds(self):
        cases = {23: 0, 0: 0, 1: 1, 2: 1, 3: 2, 12: 6, 21: 11, 22: 11}
        for h, exp in cases.items():
            self.assertEqual(P.hour_zhi_index(h), exp, h)


class TestGzPlus(unittest.TestCase):
    def test_identity_and_step60(self):
        for i in range(60):
            g, z = i % 10, i % 12
            self.assertEqual(D._gz_plus(g, z, 0), (g, z), i)
            self.assertEqual(D._gz_plus(g, z, 60), (g, z), i)
            self.assertEqual(D._gz_plus(g, z, -60), (g, z), i)

    def test_step1_matches_jiazi_cycle(self):
        """顺数1位必须是六十甲子的下一位（60步全归纳）。"""
        for i in range(60):
            g, z = i % 10, i % 12
            j = (i + 1) % 60
            self.assertEqual(D._gz_plus(g, z, 1), (j % 10, j % 12), i)
            j = (i - 1) % 60
            self.assertEqual(D._gz_plus(g, z, -1), (j % 10, j % 12), i)


class TestMonthInfo(unittest.TestCase):
    def test_cross_year_boundary(self):
        """2025 小寒≈1月5日：4日仍属子月（上年大雪后），6日入丑月。"""
        idx_a, zhi_a = C.month_info_at(_dt.datetime(2025, 1, 4, 12, 0))
        self.assertEqual((idx_a, zhi_a), (22, 0))      # 大雪 → 子月
        idx_b, zhi_b = C.month_info_at(_dt.datetime(2025, 1, 6, 12, 0))
        self.assertEqual((idx_b, zhi_b), (0, 1))       # 小寒 → 丑月

    def test_jie_list_full_and_sorted(self):
        js = C.jie_list(2024)
        self.assertEqual(len(js), 12)
        self.assertEqual(sorted(j[1] for j in js), [j[1] for j in js])
        self.assertEqual({j[0] for j in js}, set(C.JIE_IDX))


class TestBandStars(unittest.TestCase):
    def test_band_edges(self):
        cases = {100: "顺畅", 80: "顺畅", 79: "较顺", 65: "较顺", 64: "平稳",
                 45: "平稳", 44: "起伏", 30: "起伏", 29: "低迷", 0: "低迷"}
        for s, exp in cases.items():
            self.assertEqual(F.band(s), exp, s)

    def test_stars_bounds(self):
        for s in (0, 5, 20, 50, 80, 100):
            self.assertTrue(1 <= F.stars(s) <= 5, s)
        self.assertEqual(F.stars(0), 1)
        self.assertEqual(F.stars(100), 5)
        self.assertLessEqual(F.stars(20), F.stars(80))


class TestMingGua(unittest.TestCase):
    def test_male5_as_kun(self):
        """1950 男：数字根6 → 11-6=5 → 男五作坤。"""
        mg = FS.ming_gua(1950, "male")
        self.assertEqual((mg["number"], mg["name"]), (2, "坤"))
        self.assertIn("男五作坤", mg["formula"])

    def test_female5_as_gen(self):
        """1990 女：数字根1 → 1+4=5 → 女五作艮。"""
        mg = FS.ming_gua(1990, "female")
        self.assertEqual((mg["number"], mg["name"]), (8, "艮"))
        self.assertIn("女五作艮", mg["formula"])

    def test_groups_consistent(self):
        for y in range(1920, 2030):
            for g, sex in (("东四命", "male"), ("西四命", "female")):
                mg = FS.ming_gua(y, sex)
                self.assertIn(mg["number"], FS.EAST_FOUR | FS.WEST_FOUR)
                self.assertEqual(mg["group"],
                                 "东四命" if mg["number"] in FS.EAST_FOUR
                                 else "西四命", (y, sex))


class TestDayouNian(unittest.TestCase):
    def test_full_matrix_eight_seats(self):
        """八宅全矩阵：每宅 8 宫齐全、坐山伏位、七星各现一次。"""
        for seat in FS.RING:
            dyn = FS.dayou_nian(seat)
            self.assertEqual(set(dyn), set(FS.RING), seat)
            self.assertEqual(dyn[seat]["star_char"], "伏", seat)
            chars = [v["star_char"] for v in dyn.values()]
            self.assertEqual(sorted(chars), sorted("伏生天延绝五六祸"), seat)


class TestXuankong(unittest.TestCase):
    def test_zi_shan_wu_xiang_p9_prosperous(self):
        """九运子山午向 = 旺山旺向（模块文档锚点）。"""
        xk = FS.xuankong_chart("子", "午", 9)
        self.assertIn("旺山旺向", xk["verdict"])

    def test_full_pan_1_to_9(self):
        """山/向/运三盘：中宫+八宫各 1-9 恰好一次。"""
        for seat, face in (("子", "午"), ("卯", "酉"), ("乾", "巽"),
                           ("艮", "坤")):
            xk = FS.xuankong_chart(seat, face, 9)
            yuns = [xk["yun_center"]] + [p["yun"] for p in
                                          xk["palaces"].values()]
            ms = [xk["m_center"]] + [p["mountain"] for p in
                                      xk["palaces"].values()]
            ws = [xk["w_center"]] + [p["water"] for p in
                                      xk["palaces"].values()]
            for arr, tag in ((yuns, "运"), (ms, "山"), (ws, "向")):
                self.assertEqual(sorted(arr), list(range(1, 10)),
                                 (seat, face, tag))


class TestXunkong(unittest.TestCase):
    def test_six_jia_xun_table(self):
        """六甲旬空全表：甲子戌亥/甲戌申酉/甲申午未/甲午辰巳/甲辰寅卯/甲寅子丑。"""
        exp = {0: (10, 11), 10: (8, 9), 20: (6, 7),
               30: (4, 5), 40: (2, 3), 50: (0, 1)}
        for gz, want in exp.items():
            self.assertEqual(E.xunkong(gz), want, gz)


class TestParseSitting(unittest.TestCase):
    def test_variants(self):
        a = FS.parse_sitting("坐北朝南")
        self.assertEqual((a["seat"], a["facing"], a["level"]),
                         ("坎", "离", "gua"))
        b = FS.parse_sitting("坐子向午")
        self.assertEqual((b["seat"], b["facing"], b["level"]),
                         ("子", "午", "mountain"))
        c = FS.parse_sitting("大门朝东")
        self.assertEqual((c["seat"], c["facing"]), ("兑", "震"))
        self.assertIsNone(FS.parse_sitting(""))


class TestCalendarRoundTrip(unittest.TestCase):
    def test_roundtrip_samples(self):
        for y, m, d, lp in ((1990, 6, 25, False), (1995, 8, 20, True),
                            (2000, 1, 1, False), (2033, 11, 29, False)):
            sd = C.lunar_to_solar(y, m, d, lp)
            self.assertEqual(C.solar_to_lunar(sd), (y, m, d, lp), (y, m, d))

    def test_range_bounds(self):
        self.assertEqual(C.solar_to_lunar(_dt.date(1900, 1, 31)),
                         (1900, 1, 1, False))
        with self.assertRaises(C.CalendarError):
            C.solar_to_lunar(_dt.date(1900, 1, 30))
        with self.assertRaises(C.CalendarError):
            C.solar_to_lunar(_dt.date(2101, 1, 1))


class TestDayGzAnchor(unittest.TestCase):
    def test_anchor_1949(self):
        self.assertEqual(C.day_gz_index(_dt.date(1949, 10, 1)), 0)   # 甲子
        self.assertEqual(C.gz_name(C.day_gz_index(_dt.date(1949, 10, 2))),
                         "乙丑")
        self.assertEqual(C.gz_name(C.day_gz_index(_dt.date(1949, 11, 29))),
                         "癸亥")   # 锚后 59 天

    def test_gz_index_of_round(self):
        for i in range(60):
            self.assertEqual(C.gz_index_of(C.gz_name(i)), i)


class TestSaveReports(unittest.TestCase):
    def test_save_to_tmp(self):
        import tempfile
        ch, ann = make_chart()
        with tempfile.TemporaryDirectory() as td:
            md_p, dx_p = R.save_reports(ch, ann, out_dir=td)
            self.assertTrue(md_p.exists())
            self.assertTrue(md_p.read_text(encoding="utf-8").startswith("# "))
            if dx_p is not None:      # python-docx 缺省时降级为纯 md 交付
                self.assertTrue(dx_p.exists())
                self.assertGreater(dx_p.stat().st_size, 1000)

    def test_md_deterministic(self):
        """同盘两次生成报告，除时间戳行外逐字一致。"""
        ch, ann = make_chart()
        strip = lambda md: [l for l in md.split("\n")
                            if not l.startswith("> 生成时间")]
        self.assertEqual(strip(R.md_report(ch, ann, ranges=("10y", "life"))),
                         strip(R.md_report(ch, ann, ranges=("10y", "life"))))


if __name__ == "__main__":
    unittest.main(verbosity=2)
