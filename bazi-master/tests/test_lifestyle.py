# -*- coding: utf-8 -*-
"""生活方式层测试：穿搭/饰品/属相配对/禁忌/居住方位。"""
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bazi"))

import pillar as P          # noqa: E402
import analysis as A        # noqa: E402
import lifestyle as LST     # noqa: E402
import cities as CT         # noqa: E402


def make_chart(**kw):
    ch = P.build_chart("t", kw.pop("gender", "male"), 1990, 8, 15, 7, 30,
                       city_name=kw.pop("city", "济南"), **kw)
    return ch, A.analyze(ch)


class TestClothingAccessory(unittest.TestCase):
    def test_clothing_by_yongshen(self):
        ch, ann = make_chart()          # 用神木
        cl = LST.clothing_report(ch, ann)
        self.assertEqual(cl["main"]["wx"], "木")
        self.assertIn("绿", cl["main"]["colors"])
        self.assertTrue(any("黑" in a["colors"] or "蓝" in a["colors"]
                            for a in cl["avoid"]))       # 忌水=黑蓝

    def test_accessory_taboo_animals(self):
        ch, ann = make_chart()          # 属马
        ac = LST.accessory_report(ch, ann)
        animals = " ".join(ac["taboo_animals"])
        self.assertIn("鼠", animals)    # 午子六冲
        self.assertIn("牛", animals)    # 午丑相害
        self.assertIn("马", animals)    # 午自刑


class TestZodiac(unittest.TestCase):
    def test_liuhe_pair(self):
        rels, score = LST.pair_relations(0, 1)     # 子丑六合（且丑土克子水）
        self.assertIn("六合", rels)
        self.assertEqual(LST.pair_rating(score), "上等（传统认为契合度高）")

    def test_liuchong_pair(self):
        rels, score = LST.pair_relations(0, 6)     # 子午六冲+水克火
        self.assertIn("六冲", rels)
        self.assertEqual(LST.pair_rating(score), "下等（传统视为相冲，相处宜多沟通磨合）")

    def test_zixing(self):
        rels, score = LST.pair_relations(6, 6)     # 午午自刑
        self.assertIn("自刑", rels)
        self.assertLess(score, 0)

    def test_sanhui_group(self):
        """虎马狗三合局齐 → 上等和合。"""
        g = LST.group_compat([2, 6, 10])
        self.assertTrue(any("虎马狗" in t for t in g["trios"]))
        self.assertIn("上等", g["rating"])

    def test_clash_group(self):
        g = LST.group_compat([0, 6])               # 鼠马六冲
        self.assertTrue(g["clashes"])
        self.assertNotIn("上等", g["rating"])

    def test_user_zodiac_table(self):
        ch, ann = make_chart()                     # 属马
        zu = LST.zodiac_for_user(ch)
        self.assertEqual(zu["self"], "马")
        best_names = [t["b"] for t in zu["top"]]
        self.assertIn("羊", best_names)            # 六合
        self.assertIn("虎", best_names)            # 三合
        self.assertIn("狗", best_names)
        self.assertEqual(zu["worst"][0]["b"], "鼠")  # 六冲最凶
        self.assertEqual(len(zu["table"]), 12)
        # 配偶宫子：六合=丑 三合=申辰
        self.assertEqual(set(zu["spouse_palace_best"]), {"牛", "龙", "猴"})

    def test_all_144_pairs_sane(self):
        for a in range(12):
            for b in range(12):
                rels, score = LST.pair_relations(a, b)
                # 寅申既六冲又三刑又相克，可低至-7.5；六合相生最高+5
                self.assertTrue(-8 <= score <= 6, (a, b, score))
                self.assertTrue(rels or a != b)


class TestTaboos(unittest.TestCase):
    def test_taisui(self):
        ch, ann = make_chart()                     # 属马；2026丙午=值太岁，2032壬子=冲太岁
        tb = LST.taboos(ch, ann)
        kinds = {t["year"]: t["kind"] for t in tb["tai_sui"]}
        self.assertIn("值太岁", kinds.get(2026, ""))
        self.assertIn("冲太岁", kinds.get(2032, ""))
        self.assertEqual(len(tb["items"]), 6)

    def test_taboo_colors_match_unfavor(self):
        ch, ann = make_chart()
        import elements as E
        tb = LST.taboos(ch, ann)
        color_item = next(i for i in tb["items"] if i["kind"] == "颜色")
        for w in ann["yongshen"]["unfavor"]:
            self.assertIn(E.WX_COLOR[w].split("、")[0], color_item["text"])


class TestResidence(unittest.TestCase):
    def test_bearing_anchors(self):
        cases = [("北京", "上海", "东南"), ("北京", "广州", "南"),
                 ("济南", "上海", "东南"), ("成都", "西安", "东北"),
                 ("北京", "哈尔滨", "东北"), ("上海", "成都", "西")]
        for a, b, exp in cases:
            ca, cb = CT.find_city(a), CT.find_city(b)
            d = LST.bearing_deg(ca["lat"], ca["lon"], cb["lat"], cb["lon"])
            self.assertEqual(LST.dir_of_bearing(d), exp, f"{a}→{b} {d:.1f}°")

    def test_dir_sectors(self):
        for deg, exp in [(0, "北"), (90, "东"), (180, "南"), (270, "西"),
                        (45, "东北"), (135, "东南"), (225, "西南"),
                        (315, "西北"), (359, "北"), (22.4, "北"), (22.6, "东北")]:
            self.assertEqual(LST.dir_of_bearing(deg), exp, deg)

    def test_residence_report(self):
        ch, ann = make_chart()      # 用神木喜火 → 东东南南；忌水金 → 北西西北
        rd = LST.residence_report(ch, ann, "济南", "上海")
        self.assertEqual(set(rd["favor_dirs"]) >= {"东", "南"}, True)
        self.assertTrue(set(rd["avoid_dirs"]) >= {"北", "西"})
        self.assertEqual(rd["target"]["dir"], "东南")
        self.assertIn("宜选方位", rd["target"]["verdict"])
        self.assertIn("东", rd["rec_cities"])
        self.assertIn("上海", rd["rec_cities"]["东"])
        # 命卦坎（东四命）：个人吉方北东南东南
        self.assertEqual(set(rd["personal"]["good"]), {"北", "东", "东南", "南"})

    def test_residence_avoid_target(self):
        ch, ann = make_chart()      # 忌水 → 北方为忌：哈尔滨在济南北方
        rd = LST.residence_report(ch, ann, "济南", "哈尔滨")
        self.assertIn("慎选方位", rd["target"]["verdict"])


class TestReportIntegration(unittest.TestCase):
    def test_md_has_lifestyle_sections(self):
        import report as R
        ch, ann = make_chart()
        md = R.md_report(ch, ann, ranges=("year",),
                         target_city="上海", zodiac_check=["羊", "鼠"])
        for title in ("## 十、五行穿搭与饰品", "## 十一、生肖关系分析",
                      "## 十二、传统民俗提示", "## 十三、居住方位推算"):
            self.assertIn(title, md)
        self.assertIn("属羊", md)
        self.assertIn("多人同处", md)
        self.assertIn("方位角", md)


if __name__ == "__main__":
    unittest.main(verbosity=2)
