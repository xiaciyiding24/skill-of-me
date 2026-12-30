# -*- coding: utf-8 -*-
"""大运/预测/风水/语音解析测试。"""
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bazi"))

import pillar as P          # noqa: E402
import analysis as A        # noqa: E402
import dayun as D           # noqa: E402
import fortune as F         # noqa: E402
import fengshui as FS       # noqa: E402


def make_chart(gender="male", year=1990, month=8, day=15, hour=7, minute=30,
               city="济南", **kw):
    ch = P.build_chart("t", gender, year, month, day, hour, minute,
                       city_name=city, **kw)
    return ch, A.analyze(ch)


class TestDayun(unittest.TestCase):
    def test_direction(self):
        # 庚午年（阳）男 → 顺排；女 → 逆排
        ch, _ = make_chart("male")
        self.assertTrue(D.calc_qiyun(ch)["forward"])
        ch2, _ = make_chart("female")
        self.assertFalse(D.calc_qiyun(ch2)["forward"])
        # 乙丑年（阴）男 → 逆排
        ch3, _ = make_chart("male", year=1985, month=2, day=15, hour=10)
        self.assertFalse(D.calc_qiyun(ch3)["forward"])

    def test_qiyun_value(self):
        ch, _ = make_chart()      # 距白露23.93天 ÷3 = 7.98年 → 8岁
        qy = D.calc_qiyun(ch)
        self.assertEqual((qy["years"], qy["months"]), (8, 0))

    def test_first_dayun(self):
        ch, _ = make_chart()      # 月柱甲申 顺排第一步 = 乙酉
        _qy, runs = D.calc_dayun(ch)
        self.assertEqual(runs[0]["name"], "乙酉")
        self.assertEqual(runs[0]["age"], (8, 17))
        self.assertEqual(runs[1]["name"], "丙戌")

    def test_liunian_liuyue(self):
        self.assertEqual(D.liunian_name(1990), "庚午")
        self.assertEqual(D.liunian_name(2026), "丙午")
        ly = D.liuyue_of(2026)     # 丙年五虎遁：庚寅起首
        self.assertEqual(ly[1]["name"], "庚寅")
        self.assertEqual(ly[0]["name"], "辛丑")
        self.assertEqual(len(ly), 12)


class TestFortune(unittest.TestCase):
    def test_deterministic(self):
        ch, ann = make_chart()
        runs = D.calc_dayun(ch)[1]
        e1 = F.year_entry(ch, ann, 2026, runs)
        e2 = F.year_entry(ch, ann, 2026, runs)
        self.assertEqual(e1["scores"], e2["scores"])
        self.assertEqual(e1["reasons"], e2["reasons"])

    def test_score_bounds_and_total(self):
        ch, ann = make_chart()
        runs = D.calc_dayun(ch)[1]
        for y in range(2026, 2056):
            e = F.year_entry(ch, ann, y, runs)
            for d, v in e["scores"].items():
                self.assertTrue(5 <= v <= 95, (y, d, v))
            avg = sum(e["scores"][d] for d in ("wealth", "career",
                                               "marriage", "children")) / 4
            self.assertEqual(e["total"], int(avg))

    def test_bijie_marker(self):
        """流年干为比劫 → 必有夺财标记。壬子日主：2032壬子年（壬=比肩）。"""
        ch, ann = make_chart()
        runs = D.calc_dayun(ch)[1]
        e = F.year_entry(ch, ann, 2032, runs)
        self.assertTrue(any("比劫夺财" in m for m in e["markers"]))

    def test_monthly_detail(self):
        ch, ann = make_chart()
        runs = D.calc_dayun(ch)[1]
        y = F.current_year_detail(ch, ann, runs, 2026)
        self.assertEqual(len(y["months"]), 12)
        for m in y["months"]:
            self.assertTrue(5 <= m["scores"]["wealth"] <= 95)

    def test_life_report(self):
        ch, ann = make_chart()
        life = F.life_report(ch, ann)
        self.assertEqual(len(life["stages"]), 11)
        self.assertTrue(life["nodes"])
        self.assertEqual(len(life["highs"]), 5)
        self.assertEqual(len(life["lows"]), 5)

    def test_key_years_and_advice(self):
        ch, ann = make_chart()
        ky = F.key_years(ch, ann, "marriage")
        for k in ky:
            self.assertTrue(2026 <= k["year"] <= 2055)
        adv = F.advice(ch, ann)
        self.assertIn(adv["use_wx"], ann["yongshen"]["favor"])
        self.assertTrue(adv["colors"] and adv["direction"] and
                        adv["numbers"] and adv["industries"])


class TestFengshui(unittest.TestCase):
    def test_ming_gua_anchors(self):
        for y, g, exp_name, exp_grp in [
                (1990, "male", "坎", "东四命"), (1990, "female", "艮", "西四命"),
                (2024, "male", "震", "东四命"), (1985, "male", "乾", "西四命"),
                (2000, "male", "离", "东四命"), (1984, "female", "艮", "西四命")]:
            r = FS.ming_gua(y, g)
            self.assertEqual((r["name"], r["group"]), (exp_name, exp_grp), y)

    def test_shengqi_pairs_all8(self):
        """生气（贪狼）成对：乾兑 坎巽 艮坤 震离。八宅全矩阵验证。"""
        pairs = {"乾": "兑", "兑": "乾", "坎": "巽", "巽": "坎",
                 "艮": "坤", "坤": "艮", "震": "离", "离": "震"}
        for seat, exp in pairs.items():
            dyn = FS.dayou_nian(seat)
            self.assertEqual(dyn[exp]["name"], "生气", seat)
            self.assertEqual(dyn[seat]["name"], "伏位", seat)

    def test_yannian_pairs_all8(self):
        """延年（武曲）成对：乾坤 艮兑 坎离 震巽。"""
        pairs = {"乾": "坤", "坤": "乾", "艮": "兑", "兑": "艮",
                 "坎": "离", "离": "坎", "震": "巽", "巽": "震"}
        for seat, exp in pairs.items():
            dyn = FS.dayou_nian(seat)
            if seat == "巽":
                exp = "震"
            self.assertEqual(dyn[exp]["name"], "延年", seat)

    def test_jueming_pairs(self):
        """绝命（破军）成对：乾离 坎坤 艮巽 震兑。"""
        pairs = {"乾": "离", "离": "乾", "坎": "坤", "坤": "坎",
                 "艮": "巽", "巽": "艮", "震": "兑", "兑": "震"}
        for seat, exp in pairs.items():
            dyn = FS.dayou_nian(seat)
            self.assertEqual(dyn[exp]["name"], "绝命", seat)

    def test_xuankong_ziwu(self):
        """九运子山午向、午山子向均为旺山旺向（与公开星盘一致）。"""
        a = FS.xuankong_chart("子", "午", 9)
        b = FS.xuankong_chart("午", "子", 9)
        self.assertIn("旺山旺向", a["verdict"])
        self.assertIn("旺山旺向", b["verdict"])
        self.assertEqual(a["palaces"]["坎"]["mountain"], 9)   # 山星9到坐
        self.assertEqual(a["palaces"]["离"]["water"], 9)     # 向星9到向
        # 运盘：9入中 → 乾1 兑2 艮3 离4 坎5 坤6 震7 巽8
        expect_yun = {"乾": 1, "兑": 2, "艮": 3, "离": 4,
                      "坎": 5, "坤": 6, "震": 7, "巽": 8}
        for g, v in expect_yun.items():
            self.assertEqual(a["palaces"][g]["yun"], v, g)

    def test_xuankong_yin_yang_fly(self):
        """阴阳顺逆抽查：九运壬山丙向。坐壬（坎宫地元阳），坐宫运盘5，
        5入中按壬阳顺飞：中5 乾6 兑7 艮8 离9 坎1 → 山星1到坎。"""
        xk = FS.xuankong_chart("壬", "丙", 9)
        self.assertEqual(xk["palaces"]["坎"]["mountain"], 1)

    def test_parse_sitting(self):
        cases = [("坐北朝南", "坎", "离"), ("坐子向午", "子", "午"),
                 ("大门朝东", "兑", "震"), ("朝西南", "艮", "坤"),
                 ("坐子山午向", "子", "午")]
        for t, seat, facing in cases:
            r = FS.parse_sitting(t)
            self.assertEqual((r["seat"], r["facing"]), (seat, facing), t)
        self.assertIsNone(FS.parse_sitting("随便说的"))

    def test_house_report(self):
        ch, _ = make_chart()
        fr = FS.house_report(ch, "坐北朝南", "济南")
        self.assertEqual(fr["ming_gua"]["name"], "坎")
        self.assertEqual(fr["house_group"], "东四宅")
        self.assertIn("命宅相配", fr["match"])
        self.assertTrue(fr["tips"])
        self.assertIsNotNone(fr["xuankong"])
        self.assertEqual(fr["period"], 9)


class TestVoiceParser(unittest.TestCase):
    def test_parse_birth(self):
        cases = [
            ("1990年8月15日早上7点半",
             dict(year=1990, month=8, day=15, hour=7, minute=30)),
            ("1990-08-15 07:30", dict(year=1990, month=8, day=15,
                                      hour=7, minute=30)),
            ("农历一九九〇年六月廿五子时",
             dict(year=1990, month=6, day=25, hour=0, minute=0)),
            ("1990年腊月初三", dict(year=1990, month=12, day=3)),
            ("2020年闰四月十五", dict(year=2020, month=4, day=15)),
            ("1990年8月15日晚上11点",
             dict(year=1990, month=8, day=15, hour=23, minute=0)),
            ("1985年正月十五中午12点",
             dict(year=1985, month=1, day=15, hour=12, minute=0)),
        ]
        for text, exp in cases:
            r = P.parse_birth_text(text)
            for k, v in exp.items():
                self.assertEqual(r[k], v, f"{text} → {k}={r[k]} 应为 {v}")
            if "hour" in exp:
                self.assertEqual(r["missing"], [], text)
            else:
                # 未给时辰：缺时标记（供语音追问），默认按午时
                self.assertEqual(r["missing"], ["hour"], text)
                self.assertEqual(r["hour"], 12, text)
        r = P.parse_birth_text("农历1990年六月廿五")
        self.assertEqual(r["calendar"], "lunar")
        r = P.parse_birth_text("2020年闰四月十五")
        self.assertTrue(r["leap"])

    def test_gender_range_yesno(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "bazi_voice", ROOT / "scripts" / "bazi_voice.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["bazi_voice"] = mod
        spec.loader.exec_module(mod)
        self.assertEqual(mod.parse_gender("我是男的"), "male")
        self.assertEqual(mod.parse_gender("女"), "female")
        self.assertIsNone(mod.parse_gender("不知道"))
        self.assertEqual(mod.parse_range("想看近三年"), "3y")
        self.assertEqual(mod.parse_range("一生"), "life")
        self.assertTrue(mod.parse_yes_no("要，坐北朝南"))
        self.assertFalse(mod.parse_yes_no("不用了"))
        self.assertIsNone(mod.parse_yes_no("嗯嗯嗯"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
