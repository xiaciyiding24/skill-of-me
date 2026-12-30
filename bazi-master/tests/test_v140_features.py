# -*- coding: utf-8 -*-
"""v1.4.0 新增能力测试：推演准确率增强 / 风水增强 / 大白话 / 模糊推演 / 语音增强。"""
import datetime
import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT / "bazi", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import pillar as P          # noqa: E402
import analysis as A        # noqa: E402
import elements as E        # noqa: E402
import dayun as D           # noqa: E402
import fortune as F         # noqa: E402
import fengshui as FS       # noqa: E402
import fuzzy as FZ          # noqa: E402
import plain as PL          # noqa: E402


def make_chart():
    ch = P.build_chart("李工", "male", 1990, 8, 15, 7, 30, city_name="济南")
    return ch, A.analyze(ch)


class TestElementsV140(unittest.TestCase):
    def test_gan_he_pair(self):
        self.assertEqual(E.gan_he_pair(0, 5), "土")   # 甲己
        self.assertEqual(E.gan_he_pair(8, 3), "木")   # 丁壬（乱序亦可）
        self.assertIsNone(E.gan_he_pair(0, 1))

    def test_gan_he_hua(self):
        # 甲己合土，丑月（土月）引化为合化
        self.assertEqual(E.gan_he_hua(0, 5, 1), ("土", True))
        # 甲己合土，寅月木旺不化
        self.assertEqual(E.gan_he_hua(0, 5, 2), ("土", False))
        self.assertIsNone(E.gan_he_hua(0, 2, 1))

    def test_tian_ke_di_chong_bidirectional(self):
        self.assertTrue(E.is_tian_ke_di_chong(6, 6, 0, 0))    # 庚午 vs 甲子
        self.assertTrue(E.is_tian_ke_di_chong(2, 6, 8, 0))    # 丙午 vs 壬子（壬克丙）
        self.assertFalse(E.is_tian_ke_di_chong(0, 6, 5, 0))   # 甲午 vs 己子（合而非克）
        self.assertFalse(E.is_tian_ke_di_chong(0, 1, 6, 0))   # 干克支不冲

    def test_tian_yue_de_tables(self):
        self.assertEqual(E.TIAN_DE[2], ("干", 3))    # 寅月天德在丁
        self.assertEqual(E.TIAN_DE[0], ("支", 5))    # 子月天德在巳
        self.assertEqual(E.YUE_DE[8], 8)             # 申月月德壬
        self.assertEqual(E.YUE_DE[5], 6)             # 巳月月德庚


class TestAnalysisV140(unittest.TestCase):
    def test_yue_de_in_shensha(self):
        """1990-08-15（申月）壬日主：月德壬在日干。"""
        _, ann = make_chart()
        self.assertIn("月德", ann["shen_sha"])

    def test_climate_detect(self):
        _, ann = make_chart()
        self.assertTrue(ann["climate"])
        # 冬生必寒
        ch = P.build_chart("冬", "male", 1990, 12, 20, 12, 0, city_name="北京")
        ann2 = A.analyze(ch)
        self.assertTrue(any("寒" in t for t in ann2["climate"]))
        # 夏生燥热
        ch = P.build_chart("夏", "female", 1990, 7, 20, 12, 0, city_name="北京")
        ann3 = A.analyze(ch)
        self.assertTrue(any("燥热" in t for t in ann3["climate"]))

    def test_pattern_combo_notes(self):
        """庚午/甲申/壬子/甲辰：食神+七杀 → 食神制杀断语。"""
        _, ann = make_chart()
        self.assertTrue(any("食神制杀" in n for n in ann["pattern"]["notes"]))


class TestFortuneV140(unittest.TestCase):
    def test_liunian_he_rizhu(self):
        """2027丁未：丁（正财）合壬日主，男命婚缘标志。"""
        ch, ann = make_chart()
        runs = D.calc_dayun(ch)[1]
        e = F.year_entry(ch, ann, 2027, runs)
        joined = "；".join(e["reasons"]["marriage"])
        self.assertIn("来合日主", joined)

    def test_fanyin_fixed(self):
        """反吟修正：2026丙午 vs 壬子日柱 为天克地冲（旧逻辑+5误判为合）。"""
        ch, ann = make_chart()
        runs = D.calc_dayun(ch)[1]
        e = F.year_entry(ch, ann, 2026, runs)
        self.assertTrue(any("反吟" in m for m in e["markers"]))

    def test_yuanyang_he(self):
        """2022壬寅 × 丁亥大运（2018-2027）= 岁运天合地合。"""
        ch, ann = make_chart()
        runs = D.calc_dayun(ch)[1]
        run = next(r for r in runs if r["name"] == "丁亥")
        self.assertEqual(run["year"], (2018, 2027))
        e = F.year_entry(ch, ann, 2022, runs, run=run)
        self.assertTrue(any("天合地合" in m for m in e["markers"]))

    def test_xunkong_discount(self):
        """壬子日旬空寅卯：2022壬寅年临空亡，吉凶打折+标志。"""
        ch, ann = make_chart()
        runs = D.calc_dayun(ch)[1]
        e = F.year_entry(ch, ann, 2022, runs)
        self.assertTrue(any("旬空" in m for m in e["markers"]))

    def test_bu_sanxing(self):
        """流年补三刑：命局寅巳齐（1993寅月巳日），申年凑齐寅巳申。"""
        base = datetime.date(1993, 2, 10)
        ch = None
        for i in range(30):
            d = base + datetime.timedelta(days=i)
            c = P.build_chart("试", "male", d.year, d.month, d.day, 12, 0,
                              city_name="北京")
            if c.pillars[2].zhi == 5:      # 巳日
                ch = c
                break
        self.assertIsNotNone(ch)
        self.assertEqual(ch.pillars[1].zhi, 2)   # 寅月
        ann = A.analyze(ch)
        r = F.score_period(ch, ann, 0, 8)        # 申年
        self.assertTrue(any("三刑会齐" in m for m in r["markers"]))

    def test_bu_sanhe(self):
        """流年补三合：命局寅午（火局两支），戌年补全。"""
        base = datetime.date(1993, 2, 10)
        ch = None
        for i in range(30):
            d = base + datetime.timedelta(days=i)
            c = P.build_chart("试", "male", d.year, d.month, d.day, 12, 0,
                              city_name="北京")
            if c.pillars[2].zhi == 5:
                ch = c
                break
        ann = A.analyze(ch)
        self.assertIn(6, ann["branches"])        # 午时
        r = F.score_period(ch, ann, 0, 10)       # 戌年
        self.assertTrue(any("三合" in m and "补全" in m for m in r["markers"]))

    def test_key_years_confidence(self):
        ch, ann = make_chart()
        ks = F.key_years(chart=ch, ann=ann, kind="marriage", base_year=2026)
        for k in ks:
            self.assertIn(k["confidence"], ("高", "中", "低"))
            self.assertGreaterEqual(k["signals"], 1)


class TestFengshuiV140(unittest.TestCase):
    def test_mountain_of_degree(self):
        self.assertEqual(FS.mountain_of_degree(0)[0], "子")
        self.assertEqual(FS.mountain_of_degree(180)[0], "午")
        self.assertEqual(FS.mountain_of_degree(355)[0], "子")
        self.assertEqual(FS.mountain_of_degree(355)[2], 5.0)   # 偏5°
        self.assertEqual(FS.mountain_of_degree(90)[0], "卯")

    def test_parse_sitting_degree(self):
        r = FS.parse_sitting("坐0度朝180度")
        self.assertEqual((r["seat"], r["facing"]), ("子", "午"))
        self.assertEqual(r["level"], "mountain")
        r2 = FS.parse_sitting("坐355度朝175度")
        self.assertIn("jian", r2)                # 偏5°>4.5° → 兼向
        r3 = FS.parse_sitting("朝182度")
        self.assertEqual((r3["seat"], r3["facing"]), ("子", "午"))

    def test_parse_sitting_jian_text(self):
        r = FS.parse_sitting("坐子山午向兼壬丙")
        self.assertEqual((r["seat"], r["facing"]), ("子", "午"))
        self.assertIn("兼", r["jian"])

    def test_tigua_chart(self):
        tg = FS.xuankong_chart_tigua("子", "午", 9)
        self.assertTrue(tg["tigua"])
        self.assertEqual(len(tg["palaces"]), 8)
        self.assertEqual(tg["m_center"], 3)      # 子→禄存3
        self.assertEqual(tg["w_center"], 9)      # 午→右弼9
        # 八宫山星各异，取遍除中宫外全部星数
        ms = sorted(v["mountain"] for v in tg["palaces"].values())
        self.assertEqual(ms, sorted(set(range(1, 10)) - {tg["m_center"]}))

    def test_annual_star(self):
        self.assertEqual(FS.annual_star(2026), 1)   # 一白
        self.assertEqual(FS.annual_star(2025), 2)   # 二黑
        self.assertEqual(FS.annual_star(2024), 3)   # 三碧
        yl = FS.year_overlay(2026)
        self.assertEqual(yl["star"], 1)
        self.assertIn(yl["wuhuang_dir"], FS.GUA_DIR.values())
        self.assertEqual(yl["tai_sui_dir"], "南")   # 2026丙午太岁在午=南

    def test_house_report_refined(self):
        ch, _ = make_chart()
        fr = FS.house_report(ch, "坐北朝南", "济南")
        self.assertIn("命宅相配", fr["match"])
        self.assertGreaterEqual(fr["match_score"], 80)   # 坎命坎宅重合4方
        self.assertTrue(fr["match_detail"])
        self.assertIn("annual", fr)
        self.assertIsNone(fr["tigua"])                  # 无兼向不起替卦
        fr2 = FS.house_report(ch, "坐子山午向兼壬丙", "济南")
        self.assertIsNotNone(fr2["tigua"])
        self.assertTrue(fr2["tigua"]["tigua"])


class TestPlainV140(unittest.TestCase):
    def test_term_table(self):
        for t in ("日主", "用神", "忌神", "大运", "流年", "红鸾", "太岁"):
            self.assertIn(t, PL.TERM_PLAIN)
        self.assertIn("调和元素", PL.TERM_PLAIN["用神"])

    def test_plain_overview(self):
        ch, ann = make_chart()
        s = PL.plain_overview(ch, ann)
        self.assertIn("壬", s)
        self.assertIn("调和元素", s)
        self.assertIn("大白话", s)

    def test_plain_year(self):
        ch, ann = make_chart()
        runs = D.calc_dayun(ch)[1]
        e = F.current_year_detail(ch, ann, runs, 2026)
        s = PL.plain_year(e)
        self.assertIn("2026", s)
        self.assertIn("分", s)

    def test_md_section(self):
        ch, ann = make_chart()
        L = PL.md_plain_section(ch, ann)
        self.assertTrue(any("大白话解读" in x for x in L))
        self.assertTrue(any("术语对照" in x for x in L))

    def test_plain_fengshui(self):
        ch, _ = make_chart()
        fr = FS.house_report(ch, "坐北朝南", "济南")
        s = PL.plain_fengshui(fr)
        self.assertIn("坎卦", s)
        self.assertIn("方位", s)


class TestFuzzyV140(unittest.TestCase):
    def test_candidate_shichens(self):
        self.assertEqual(FZ.candidate_shichens("上午"), [5, 6])
        self.assertEqual(FZ.candidate_shichens("晚上"), [10, 11])
        self.assertEqual(FZ.candidate_shichens("半夜"), [0])
        self.assertEqual(FZ.candidate_shichens("辰时"), [4])
        self.assertIsNone(FZ.candidate_shichens("不知道"))
        self.assertIsNone(FZ.candidate_shichens(""))

    def test_parse_events(self):
        ev = FZ.parse_events("2018年结婚，2020生子，2022年破财")
        self.assertEqual(len(ev), 3)
        self.assertEqual(ev[0], (2018, "结婚", ("marriage", "+")))
        self.assertEqual(ev[2][2], ("wealth", "-"))
        self.assertEqual(FZ.parse_events("没有"), [])

    def test_fuzzy_report_12(self):
        fz = FZ.fuzzy_report("测", "male", 1990, 8, 15, city_name="济南")
        self.assertEqual(fz["n"], 12)
        labels = [c["label"] for c in fz["candidates"]]
        self.assertEqual(len(set(labels)), 12)
        # 日柱与时辰无关，12盘日柱一致
        self.assertEqual(len({c["day_gz"] for c in fz["candidates"]}), 1)
        st = fz["stable"]
        self.assertTrue(st["definite"] or st["likely"] or st["divergent"])

    def test_fuzzy_period_narrows(self):
        fz = FZ.fuzzy_report("测", "male", 1990, 8, 15, city_name="济南",
                             period_text="上午")
        self.assertEqual(fz["n"], 2)

    def test_fuzzy_days(self):
        fz = FZ.fuzzy_report("测", "female", 1995, 9, 14, calendar="solar",
                             city_name="成都", days=[14, 15], hour=8)
        self.assertEqual(fz["n"], 2)
        self.assertEqual({c["day"] for c in fz["candidates"]}, {14, 15})

    def test_reverse_verify_sorted(self):
        fz = FZ.fuzzy_report("测", "female", 1995, 9, 14, city_name="成都",
                             events_text="2019年结婚，2021年生子")
        self.assertIsNotNone(fz["ranking"])
        hits = [r["hits"] for r in fz["ranking"]]
        self.assertEqual(hits, sorted(hits, reverse=True))
        self.assertTrue(all(0 <= h <= 2 for h in hits))
        self.assertEqual(fz["ranking"][0]["rank"], 1)

    def test_fuzzy_deterministic(self):
        a = FZ.fuzzy_report("测", "male", 1990, 8, 15, city_name="济南",
                            period_text="下午", events_text="2018年升职")
        b = FZ.fuzzy_report("测", "male", 1990, 8, 15, city_name="济南",
                            period_text="下午", events_text="2018年升职")
        self.assertEqual([r["hits"] for r in a["ranking"]],
                         [r["hits"] for r in b["ranking"]])
        self.assertEqual(a["confidence"], b["confidence"])

    def test_md_fuzzy_section(self):
        fz = FZ.fuzzy_report("测", "male", 1990, 8, 15, city_name="济南",
                             events_text="2018年结婚")
        L = FZ.md_fuzzy_section(fz)
        joined = "\n".join(L)
        self.assertIn("模糊推演", joined)
        self.assertIn("大事反推校时", joined)


class TestPillarV140(unittest.TestCase):
    def test_two_digit_year_spoken(self):
        r = P.parse_birth_text("九零年八月十五早上七点")
        self.assertEqual(r["year"], 1990)
        r = P.parse_birth_text("零五年三月十二")
        self.assertEqual(r["year"], 2005)
        r = P.parse_birth_text("85年8月15日")
        self.assertEqual(r["year"], 1985)

    def test_bare_day_with_punct(self):
        r = P.parse_birth_text("农历1995年八月二十，时辰不知道")
        self.assertEqual(r["day"], 20)
        self.assertEqual(r["missing"], ["hour"])
        self.assertEqual(r["calendar"], "lunar")


class TestVoiceV140(unittest.TestCase):
    def _load_voice(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "bazi_voice", ROOT / "scripts" / "bazi_voice.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["bazi_voice"] = mod
        spec.loader.exec_module(mod)
        return mod

    def test_demo_script_runs(self):
        mod = self._load_voice()
        buf = io.StringIO()
        with redirect_stdout(buf):
            mod.run(demo=True, tts=False)
        out = buf.getvalue()
        self.assertIn("大白话", out)
        self.assertIn("调和元素", out)
        self.assertIn("再见", out)

    def test_demo_fuzzy_runs(self):
        mod = self._load_voice()
        buf = io.StringIO()
        with redirect_stdout(buf):
            mod.run(demo=True, tts=False, demo_script=mod.DEMO_SCRIPT_FUZZY)
        out = buf.getvalue()
        self.assertIn("模糊推演", out)
        self.assertIn("种可能", out)
        self.assertIn("再见", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
