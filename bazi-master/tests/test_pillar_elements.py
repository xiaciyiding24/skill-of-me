# -*- coding: utf-8 -*-
"""排盘层 + 知识库层锚点测试。"""
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bazi"))

import pillar as P          # noqa: E402
import elements as E        # noqa: E402
import analysis as A        # noqa: E402


def gz_seq(g, z):
    return (6 * g - 5 * z) % 60


class TestChart(unittest.TestCase):
    def test_known_chart(self):
        """1990-08-15 07:30 济南（真太阳时 07:14）→ 庚午 甲申 壬子 甲辰。
        该例经 sxtwl×lunar_python 双库验证。"""
        ch = P.build_chart("李工", "male", 1990, 8, 15, 7, 30,
                           city_name="济南")
        self.assertEqual(ch.gz_names, ["庚午", "甲申", "壬子", "甲辰"])
        self.assertEqual(ch.lunar, (1990, 6, 25, False))
        self.assertEqual(ch.true_solar_dt.hour, 7)
        self.assertEqual(ch.true_solar_dt.minute, 14)

    def test_lichun_boundary(self):
        """2024立春 16:26 前后年柱切换 癸卯→甲辰。"""
        before = P.build_chart("t", "male", 2024, 2, 4, 16, 0, city_name="北京")
        after = P.build_chart("t", "male", 2024, 2, 4, 17, 0, city_name="北京")
        self.assertEqual(before.gz_names[0], "癸卯")
        self.assertEqual(after.gz_names[0], "甲辰")
        self.assertEqual(before.gz_names[1], "乙丑")
        self.assertEqual(after.gz_names[1], "丙寅")

    def test_zishi_schools(self):
        """23:30 出生：子初派日柱进一天；夜子时派日柱不换、时柱取次日五鼠遁。"""
        mid = P.build_chart("t", "male", 1990, 8, 15, 23, 30,
                            city_name="北京", zishi="midnight",
                            use_true_solar=False)
        night = P.build_chart("t", "male", 1990, 8, 15, 23, 30,
                              city_name="北京", zishi="night",
                              use_true_solar=False)
        self.assertEqual(mid.gz_names[2], "癸丑")     # 壬子次日
        self.assertEqual(mid.gz_names[3][1], "子")
        self.assertEqual(night.gz_names[2], "壬子")   # 日柱不换
        self.assertEqual(night.gz_names[3], "壬子")   # 次日癸丑，五鼠遁"壬子是真途"

    def test_true_solar_offset(self):
        """乌鲁木齐东经87.6°，钟面时间与真太阳时差约 -2小时。"""
        ch = P.build_chart("t", "male", 1990, 8, 15, 12, 0,
                           city_name="乌鲁木齐")
        corr = ch.solar_note["total_corr_min"]
        self.assertLess(corr, -100)
        self.assertGreater(corr, -140)

    def test_boundary_warning(self):
        ch = P.build_chart("t", "male", 2024, 2, 4, 16, 10, city_name="北京")
        self.assertTrue(any("临界" in w for w in ch.warnings))

    def test_lunar_input_leap(self):
        ch = P.build_chart("t", "male", 2020, 4, 15, 10, 0,
                           calendar="lunar", leap=True, city_name="北京")
        self.assertEqual(ch.birth_local.strftime("%Y-%m-%d"), "2020-06-06")


class TestElements(unittest.TestCase):
    def test_ten_gods_full(self):
        dm = 0  # 甲
        expect = ["比肩", "劫财", "食神", "伤官", "偏财", "正财", "七杀",
                  "正官", "偏印", "正印"]
        for g in range(10):
            self.assertEqual(E.ten_god(dm, g), expect[g])

    def test_na_yin_anchors(self):
        for nm, exp in [("庚午", "路旁土"), ("甲申", "井泉水"),
                        ("壬子", "桑柘木"), ("甲辰", "覆灯火"),
                        ("戊戌", "平地木"), ("癸亥", "大海水")]:
            g = "甲乙丙丁戊己庚辛壬癸".index(nm[0])
            z = "子丑寅卯辰巳午未申酉戌亥".index(nm[1])
            self.assertEqual(E.na_yin(gz_seq(g, z)), exp, nm)

    def test_chang_sheng_anchors(self):
        self.assertEqual(E.chang_sheng(0, 11), "长生")  # 甲长生在亥
        self.assertEqual(E.chang_sheng(0, 3), "帝旺")   # 甲帝旺在卯
        self.assertEqual(E.chang_sheng(1, 6), "长生")   # 乙长生在午
        self.assertEqual(E.chang_sheng(8, 0), "帝旺")   # 壬帝旺在子
        self.assertEqual(E.chang_sheng(0, 7), "墓")     # 甲墓在未

    def test_xunkong(self):
        self.assertEqual(E.xunkong(0), (10, 11))   # 甲子旬空戌亥
        self.assertEqual(E.xunkong(50), (0, 1))    # 甲寅旬空子丑

    def test_relations(self):
        self.assertIn("六冲", E.zhi_relation(0, 6))
        self.assertIn("六合", E.zhi_relation(0, 1))
        self.assertIn("相害", E.zhi_relation(0, 7))
        self.assertEqual(E.zhi_sanhe([8, 0, 4]), ("水", "申子辰"))
        self.assertEqual(E.zhi_sanhui([2, 3, 4]), "木")
        self.assertEqual(E.zhi_sanxing([2, 5, 8]), (2, 5, 8))
        self.assertEqual(E.zhi_banhe(8, 0), "水")

    def test_gz_plus(self):
        import dayun as D
        self.assertEqual(D._gz_plus(0, 0, 1), (1, 1))    # 甲子+1=乙丑
        self.assertEqual(D._gz_plus(0, 0, -1), (9, 11))  # 甲子-1=癸亥


class TestAnalysis(unittest.TestCase):
    def _ann(self, **kw):
        ch = P.build_chart("李工", "male", 1990, 8, 15, 7, 30,
                           city_name="济南", **kw)
        return ch, A.analyze(ch)

    def test_strength_case(self):
        ch, ann = self._ann()
        self.assertEqual(ann["strength"]["label"], "身强")
        self.assertEqual(ann["pattern"]["name"], "偏印格")
        self.assertEqual(ann["yongshen"]["use"], "木")
        self.assertNotIn(ann["yongshen"]["use"], ann["yongshen"]["unfavor"])
        self.assertFalse(set(ann["yongshen"]["favor"])
                         & set(ann["yongshen"]["unfavor"]))

    def test_deterministic(self):
        _, a1 = self._ann()
        _, a2 = self._ann()
        self.assertEqual(a1["strength"], a2["strength"])
        self.assertEqual(a1["shen_sha"].keys(), a2["shen_sha"].keys())

    def test_shen_sha_case(self):
        _, ann = self._ann()
        ss = ann["shen_sha"]
        self.assertTrue(ss["羊刃"]["at"] == ["子"])    # 壬刃在子
        self.assertIn("驿马", ss)
        self.assertIn("华盖", ss)

    def test_weak_case(self):
        """冬生戊土例（双库验证：甲子 丙子 戊子 戊午）→ 子月财旺失令，
        应判弱侧，用神取印比（火/土）。"""
        ch = P.build_chart("t", "male", 1984, 12, 20, 12, 0,
                           city_name="北京", use_true_solar=False)
        self.assertEqual(ch.gz_names, ["甲子", "丙子", "戊子", "戊午"])
        ann = A.analyze(ch)
        self.assertIn(ann["strength"]["label"], ("身弱", "偏弱"))
        y = ann["yongshen"]
        self.assertIn(y["use"], ("火", "土"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
