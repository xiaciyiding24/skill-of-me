# -*- coding: utf-8 -*-
"""v1.2.0 修复回归测试（6 处缺陷的针对性用例）。

覆盖：
1. _cn_num_to_int '二十/三十' 曾被十覆盖为 10 → 农历二十/三十日错排到初十；
2. report 三处应期行 `add(X) or 兜底` 优先级缺陷 → 空应期时兜底文案被静默丢弃；
3. fortune._run_at 起运前年份误返末步大运；
4. fengshui.current_period 1984-2043 之外年份恒错（2044 应为 1 运）；
5. bazi_voice.parse_gender 中英混排 \\b 失效 + female 含 male 子串顺序；
6. ask_birth 仅女命生效的农历覆写死代码已移除（解析器本身已处理）。
"""
import datetime as _dt
import importlib.util
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bazi"))

import pillar as P          # noqa: E402
import analysis as A        # noqa: E402
import calendar_cn as C     # noqa: E402
import dayun as D           # noqa: E402
import fortune as F         # noqa: E402
import fengshui as FS       # noqa: E402
import report as R          # noqa: E402


def _load_voice():
    spec = importlib.util.spec_from_file_location(
        "bazi_voice_v120", ROOT / "scripts" / "bazi_voice.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["bazi_voice_v120"] = mod
    spec.loader.exec_module(mod)
    return mod


def make_chart(**kw):
    ch = P.build_chart("t", kw.pop("gender", "male"), 1990, 8, 15, 7, 30,
                       city_name=kw.pop("city", "济南"), **kw)
    return ch, A.analyze(ch)


class TestCnNumFix(unittest.TestCase):
    def test_twenties_thirties(self):
        cases = {"二十": 20, "三十": 30, "廿五": 25, "十五": 15,
                 "初三": 3, "十": 10, "廿九": 29, "三十二": 32,
                 "十八": 18, "一": 1, "25": 25}
        for s, exp in cases.items():
            self.assertEqual(P._cn_num_to_int(s), exp, s)

    def test_lunar_day30_end_to_end(self):
        """'农历1990年腊月三十子时' → 日=30，且落到 1991-02-14（除夕）。"""
        r = P.parse_birth_text("农历1990年腊月三十子时")
        self.assertEqual((r["day"], r["hour"], r["calendar"]), (30, 0, "lunar"))
        self.assertEqual(r["missing"], [])
        sd = C.lunar_to_solar(r["year"], r["month"], r["day"], r["leap"])
        self.assertEqual(sd, _dt.date(1991, 2, 14))
        ch = P.build_chart("t", "male", r["year"], r["month"], r["day"],
                           r["hour"], r["minute"], calendar="lunar",
                           leap=r["leap"], city_name="北京")
        self.assertEqual(ch.birth_local.date(), _dt.date(1991, 2, 14))

    def test_lunar_day20_leap(self):
        """README 样例口径：'1995年闰八月二十 22:30' → 日=20（曾误为 10）。"""
        r = P.parse_birth_text("1995年闰八月二十 22:30")
        self.assertEqual((r["year"], r["month"], r["day"]), (1995, 8, 20))
        self.assertEqual((r["hour"], r["minute"]), (22, 30))
        self.assertTrue(r["leap"])
        sd = C.lunar_to_solar(1995, 8, 20, True)
        self.assertEqual(sd, _dt.date(1995, 10, 14))


class TestRunAtFix(unittest.TestCase):
    def test_before_qiyun_returns_none(self):
        ch, ann = make_chart()          # 8岁起运 → 首步大运 1998 起
        _qy, runs = D.calc_dayun(ch)
        self.assertEqual(runs[0]["year"][0], 1998)
        for y in range(1990, 1998):
            self.assertIsNone(F._run_at(runs, y), y)
        self.assertEqual(F._run_at(runs, 1998), runs[0])
        self.assertEqual(F._run_at(runs, 2200), runs[-1])
        self.assertIsNone(F._run_at([], 2020))

    def test_year_entry_pre_qiyun(self):
        """起运前年份评分不崩溃、不走大运分支、分值有界。"""
        ch, ann = make_chart()
        runs = D.calc_dayun(ch)[1]
        e = F.year_entry(ch, ann, 1992, runs)
        for d, v in e["scores"].items():
            self.assertTrue(5 <= v <= 95, (d, v))
        self.assertFalse(any("岁运并临" in m for m in e["markers"]))


class TestPeriodFix(unittest.TestCase):
    def test_period_formula(self):
        cases = {1864: 1, 1883: 1, 1884: 2, 1900: 2, 1965: 6, 1983: 6,
                 1984: 7, 2003: 7, 2004: 8, 2023: 8, 2024: 9, 2043: 9,
                 2044: 1, 2063: 1, 2064: 2}
        for y, exp in cases.items():
            self.assertEqual(FS.current_period(y), exp, y)

    def test_house_report_now_period(self):
        ch, _ = make_chart()
        fr = FS.house_report(ch, "坐北朝南", "济南")
        self.assertEqual(fr["period"], FS.current_period(_dt.datetime.now().year))


class TestReportFallbackFix(unittest.TestCase):
    def test_empty_key_years_fallback(self):
        """key_years 为空时，报告必须出现兜底文案（旧版被 `or` 优先级吞掉）。"""
        ch, ann = make_chart()
        orig = F.key_years
        F.key_years = lambda *a, **k: []
        try:
            md = R.md_report(ch, ann, ranges=("life",))
        finally:
            F.key_years = orig
        self.assertIn("近30年无明显婚恋应期标志", md)
        self.assertIn("近30年无明显添丁应期标志", md)
        self.assertIn("近30年无驿马冲动标志", md)

    def test_nonempty_key_years_lists_years(self):
        ch, ann = make_chart()
        md = R.md_report(ch, ann, ranges=("life",))
        line = next(l for l in md.split("\n") if l.startswith("**婚恋应期**"))
        self.assertGreater(len(line), len("**婚恋应期**："))


class TestVoiceGenderFix(unittest.TestCase):
    def test_mixed_cn_en_gender(self):
        mod = _load_voice()
        self.assertEqual(mod.parse_gender("我是female"), "female")
        self.assertEqual(mod.parse_gender("female"), "female")
        self.assertEqual(mod.parse_gender("我是male"), "male")
        self.assertEqual(mod.parse_gender("male"), "male")
        self.assertEqual(mod.parse_gender("男的"), "male")
        self.assertIsNone(mod.parse_gender("保密"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
