#!/usr/bin/env python3
"""Unit tests for scripts/check_draft.py (standard library only).

Run from the skill directory:
  py -m unittest discover -s evals -p "test_*.py" -v
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("check_draft", ROOT / "scripts" / "check_draft.py")
assert _spec and _spec.loader
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)

BODY = (
    "2026年12月10日，某市医保局发布通知，明确自下月起执行门诊用药取药新安排，"
    "首批定点药店和适用药品范围同步公布，参保居民可凭有效处方购药。"
)
GENERIC_TITLE = "某市发布门诊取药新安排"


def review(title=GENERIC_TITLE, body=BODY, **kwargs):
    return checker.check(title, body, **kwargs)


def codes(issues, level):
    return [item["code"] for item in issues if item["level"] == level]


class CountsMixin:
    def assert_counts_consistent(self, result):
        stats, issues, errs, warns, infos = result
        self.assertEqual(errs, len(codes(issues, "ERROR")))
        self.assertEqual(warns, len(codes(issues, "WARN")))
        self.assertEqual(infos, len(codes(issues, "INFO")))
        self.assertEqual(len(issues), errs + warns + infos)


class MarkdownParsingTests(unittest.TestCase):
    def test_extract_title_modes(self):
        self.assertEqual(checker.extract("# 标题甲\n\n## 小节\n\n正文。"), ("标题甲", "\n## 小节\n\n正文。"))
        self.assertEqual(checker.extract("## 小节甲\n\n正文。"), ("", "## 小节甲\n\n正文。"))
        self.assertEqual(checker.extract("第一行标题\n正文。"), ("第一行标题", "正文。"))
        self.assertEqual(checker.extract("# 旧题\n\n正文。", "新题"), ("新题", "\n正文。"))
        self.assertEqual(checker.extract("同题\n正文。", "同题"), ("同题", "正文。"))
        self.assertEqual(checker.extract("不同的纯文本首行\n正文。", "指定标题"), ("指定标题", "不同的纯文本首行\n正文。"))
        self.assertEqual(checker.extract("\n\n# 甲\n正文"), ("甲", "正文"))
        self.assertEqual(checker.extract(""), ("", ""))
        self.assertEqual(checker.extract("", "补的标题"), ("补的标题", ""))

    def test_markdown_headings_plain_subhead_and_markup(self):
        body = (
            "## 一、政策边界\n\n"
            "这是第一段正文，写清楚政策适用范围与生效时间。\n\n"
            "### 二、支付口径\n\n"
            "这是第二段正文，**加粗**与[链接](https://example.test/a)还有" + chr(96) + "代码" + chr(96) + "，<b>标签</b>去掉。\n\n"
            "短小标题\n\n"
            "- 列表项一，保留。\n"
            "1. 列表项二，保留。\n\n"
            "> 引用行加逗号，保留。\n\n"
            "| 指标 | 数值 |\n"
            "| --- | ---: |\n"
            "| 营收 | 10亿元 |\n"
        )
        paras, subs = checker.clean_md(body)
        self.assertEqual(subs, ["一、政策边界", "二、支付口径", "短小标题"])
        self.assertEqual(paras, [
            "这是第一段正文，写清楚政策适用范围与生效时间。",
            "这是第二段正文，加粗与链接还有代码，标签去掉。",
            "列表项一，保留。",
            "列表项二，保留。",
            "引用行加逗号，保留。",
            "指标，数值",
            "营收，10亿元",
        ])

    def test_short_paragraph_with_full_stop_is_not_a_subhead(self):
        text = "适用范围有限。\n\n这幅图说明了门店数量变化。\n\n数据来源：公司年报"
        paras, subs = checker.clean_md(text)
        self.assertEqual(subs, [])
        self.assertEqual(len(paras), 3)

    def test_bullet_not_mistaken_for_subhead(self):
        paras, subs = checker.clean_md("- 政策要点\n- 实施时间")
        self.assertEqual(subs, [])
        self.assertEqual(paras, ["政策要点", "实施时间"])


class DefaultsAndLengthTests(CountsMixin, unittest.TestCase):
    def test_outlet_and_type_omitted_reported_once(self):
        result = review()
        stats, issues, errs, warns, infos = result
        self.assert_counts_consistent(result)
        ic = codes(issues, "INFO")
        self.assertEqual(ic.count("I_NOOUTLET"), 1)
        self.assertEqual(ic.count("I_NOTYPE"), 1)
        self.assertEqual((stats["outlet"], stats["type"]), ("未指定", "未指定"))
        self.assertIsNone(stats["outlet_code"])
        self.assertIsNone(stats["type_code"])
        self.assertIsNone(stats["sample_reference"])
        self.assertIsNone(stats["target_length"])
        self.assertEqual(stats["cjk_chars"], checker.chinese_len(BODY))

    def test_explicit_outlet_and_type_suppress_missing_info(self):
        result = review(outlet="cn", typ="b")
        stats, issues, errs, warns, infos = result
        self.assert_counts_consistent(result)
        ic = codes(issues, "INFO")
        self.assertNotIn("I_NOOUTLET", ic)
        self.assertNotIn("I_NOTYPE", ic)
        self.assertEqual(stats["outlet"], "上海证券报")
        self.assertEqual(stats["type"], "B 政策·宏观解读")
        self.assertEqual(stats["sample_reference"]["n"], 74)
        self.assertEqual(stats["cjk_chars"], checker.chinese_len(BODY))

    def test_parse_length(self):
        for text, want in (
            ("900-1300", (900, 1300)), ("900~1300", (900, 1300)),
            ("700 至 1000", (700, 1000)), ("700–1000", (700, 1000)),
            ("857", (857, 857)),
        ):
            self.assertEqual(checker._parse_length(text), want, text)
        for text in ("", "abc", "0", "0-100", "1300-900", "900-", "-900", "1.5-2"):
            with self.assertRaises(argparse.ArgumentTypeError, msg=text):
                checker._parse_length(text)

    def test_target_length_warns_below_and_above_without_changing_cjk(self):
        title, body = checker.extract((ROOT / "evals" / "fixtures" / "good_cn.md").read_text(encoding="utf-8"))
        stats, issues, errs, warns, infos = checker.check(title, body, "cn", "b", (900, 1300))
        self.assertEqual(stats["cjk_chars"], 849)
        self.assertEqual(errs, 0)
        target = [i for i in issues if i["code"] == "W_LEN_TARGET"]
        self.assertEqual(len(target), 1)
        self.assertIn("低于目标", target[0]["message"])
        self.assertIn("差 51", target[0]["message"])
        self.assertEqual(stats["target_length"], {"min": 900, "max": 1300, "scope": "cjk"})

        stats, issues, errs, warns, infos = checker.check(title, body, "cn", "b", (100, 300))
        target = [i for i in issues if i["code"] == "W_LEN_TARGET"]
        self.assertEqual(len(target), 1)
        self.assertIn("高于目标", target[0]["message"])
        self.assertIn("超 549", target[0]["message"])

        stats, issues, errs, warns, infos = checker.check(title, body, "cn", "b", (800, 900))
        self.assertNotIn("W_LEN_TARGET", codes(issues, "WARN"))
        self.assertEqual(errs, 0)
        self.assertEqual(stats["target_length"], {"min": 800, "max": 900, "scope": "cjk"})


class RedlineContextTests(CountsMixin, unittest.TestCase):
    def test_title_redline_is_error(self):
        result = review(title="某基金宣称稳赚不赔", typ="h")
        _, issues, errs, warns, infos = result
        self.assert_counts_consistent(result)
        ec = codes(issues, "ERROR")
        self.assertIn("E_TITLE_PROMISE", ec)
        self.assertNotIn("E_INVEST_PROMISE", ec)
        msg = next(i["message"] for i in issues if i["code"] == "E_TITLE_PROMISE")
        self.assertIn("稳赚不赔", msg)

    def test_body_unquoted_hits_deduplicated_longest_first(self):
        result = review(body=BODY + "有基金广告宣称保本保收益、稳赚不赔。", typ="c")
        _, issues, errs, warns, infos = result
        self.assert_counts_consistent(result)
        ec = codes(issues, "ERROR")
        self.assertEqual(ec.count("E_INVEST_PROMISE"), 2)
        msgs = [i["message"] for i in issues if i["code"] == "E_INVEST_PROMISE"]
        self.assertTrue(any("保本保收益" in m for m in msgs))
        self.assertTrue(any("稳赚不赔" in m for m in msgs))
        self.assertFalse(any("“保本”" in m for m in msgs))
        self.assertNotIn("W_INVEST_PROMISE_CTX", codes(issues, "WARN"))

    def test_quoted_body_hit_is_warn_only_with_context(self):
        result = review(body=BODY + "有基金客服在通话中称“保本保收益”。", typ="h")
        _, issues, errs, warns, infos = result
        self.assert_counts_consistent(result)
        self.assertNotIn("E_INVEST_PROMISE", codes(issues, "ERROR"))
        wc = codes(issues, "WARN")
        self.assertIn("W_INVEST_PROMISE_CTX", wc)
        msg = next(i["message"] for i in issues if i["code"] == "W_INVEST_PROMISE_CTX")
        self.assertIn("引号内", msg)

    def test_negation_downgraded_but_next_sentence_not(self):
        result = review(body=BODY + "监管部门明确禁止承诺保本保收益的行为。", typ="h")
        _, issues, errs, warns, infos = result
        self.assert_counts_consistent(result)
        self.assertNotIn("E_INVEST_PROMISE", codes(issues, "ERROR"))
        self.assertIn("W_INVEST_PROMISE_CTX", codes(issues, "WARN"))

        result = review(body=BODY + "监管部门禁止夸大宣传。某广告仍宣称保本保收益。", typ="h")
        _, issues, errs, warns, infos = result
        self.assert_counts_consistent(result)
        self.assertEqual(codes(issues, "ERROR").count("E_INVEST_PROMISE"), 1)

    def test_unbalanced_quote_stays_error(self):
        result = review(body=BODY + "广告喊出“稳赚不赔。", typ="h")
        _, issues, errs, warns, infos = result
        self.assert_counts_consistent(result)
        self.assertEqual(codes(issues, "ERROR").count("E_INVEST_PROMISE"), 1)

    def test_quoted_title_is_warn_not_error(self):
        result = review(title="“稳赚不赔”的理财话术被点名", typ="h")
        _, issues, errs, warns, infos = result
        self.assert_counts_consistent(result)
        self.assertNotIn("E_TITLE_PROMISE", codes(issues, "ERROR"))
        self.assertIn("W_TITLE_PROMISE_CTX", codes(issues, "WARN"))


class NumberAndTitleTests(CountsMixin, unittest.TestCase):
    def test_fullwidth_and_thousands_are_normalized_for_title_check(self):
        title = "１２只基金规模增１，０００万元"
        body = BODY + "数据显示，12只基金合计规模达到1000万元。"
        result = review(title=title, body=body, outlet="fund", typ="f")
        stats, issues, errs, warns, infos = result
        self.assert_counts_consistent(result)
        self.assertNotIn("E_TITLE_NUM", codes(issues, "ERROR"))
        self.assertIn("W_FULLWIDTH_DIGIT", codes(issues, "WARN"))
        self.assertEqual(stats["title_numbers"], 6)

    def test_title_number_must_match_at_digit_boundary(self):
        result = review(title="规模3亿元的产品", body=BODY + "同类规模为30亿元，另有3.5亿元产品。", outlet="fund", typ="c")
        _, issues, errs, warns, infos = result
        self.assert_counts_consistent(result)
        ec = codes(issues, "ERROR")
        self.assertIn("E_TITLE_NUM", ec)
        msg = next(i["message"] for i in issues if i["code"] == "E_TITLE_NUM")
        self.assertIn("“3”", msg)

    def test_decimal_percent_title_matches_same_unit_only(self):
        result = review(title="规模增长3.5%", body=BODY + "该产品规模同比增长约3.5％。", outlet="fund", typ="f")
        _, issues, *_ = result
        self.assertNotIn("E_TITLE_NUM", codes(issues, "ERROR"))

        result = review(title="规模增长3.5%", body=BODY + "该产品规模同比提高3.5个百分点。", outlet="fund", typ="f")
        _, issues, *_ = result
        self.assertEqual(codes(issues, "ERROR").count("E_TITLE_NUM"), 1)

    def test_normalize_and_pattern_helpers(self):
        self.assertEqual(checker.normalize_numbers("１，２３４．５％"), "1234.5%")
        self.assertEqual(checker.normalize_numbers("3，5只"), "3,5只")
        pat = checker._num_pattern("3")
        for text in ("30只", "3.5亿元", "13只", "2.30%", "43"):
            self.assertIsNone(re.search(pat, text), text)
        for text in ("3%", "3倍", "为3只基金", "约3。"):
            self.assertIsNotNone(re.search(pat, text), text)


class StyleSignalTests(unittest.TestCase):
    def test_lead_fact_checks_first_two_sentences_only(self):
        abs1 = "市场近期围绕相关产品的讨论有所增加，不同参与者的看法尚未完全一致。"
        abs2 = "后续走向仍需观察更多材料才能判断，短期分歧尚未明显收敛。"
        fact = "12月10日公布的数据显示，相关产品规模为500亿元。"
        _, issues, *_ = review(body=abs1 + fact + abs2 * 3)
        self.assertNotIn("W_LEAD_FACT", codes(issues, "WARN"))
        _, issues, *_ = review(body=abs1 + abs2 + fact * 3)
        self.assertIn("W_LEAD_FACT", codes(issues, "WARN"))

    def test_undecodable_file_exits_2_without_traceback(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad_encoding.bin"
            bad.write_bytes(b"\xff\xfe\x81\xff")
            env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "check_draft.py"), str(bad), "--json"],
                capture_output=True, text=True, encoding="utf-8", env=env,
            )
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertIn("无法解码稿件", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    def test_induce_word_skipped_when_negated_in_same_clause(self):
        _, issues, *_ = review(body=BODY + "有博主表示，投资者应当满仓操作。")
        self.assertIn("W_INDUCE", codes(issues, "WARN"))
        _, issues, *_ = review(body=BODY + "分析师提醒投资者不要满仓操作。")
        self.assertNotIn("W_INDUCE", codes(issues, "WARN"))

    def test_title_click_severity_by_outlet(self):
        for outlet, want_info, want_warn in (("fund", True, False), ("cs", False, True),
                                             ("cn", False, True), (None, True, False)):
            result = review(title="重磅新品发布", outlet=outlet, typ="c")
            _, issues, *_ = result
            self.assertEqual("I_CLICK" in codes(issues, "INFO"), want_info, outlet)
            self.assertEqual("W_TITLE_CLICK" in codes(issues, "WARN"), want_warn, outlet)


class FixtureRegressionTests(CountsMixin, unittest.TestCase):
    def test_good_fixture(self):
        title, body = checker.extract((ROOT / "evals" / "fixtures" / "good_cn.md").read_text(encoding="utf-8"))
        result = checker.check(title, body, "cn", "b")
        stats, issues, errs, warns, infos = result
        self.assert_counts_consistent(result)
        self.assertEqual((errs, warns, infos), (0, 0, 1))
        self.assertEqual((stats["cjk_chars"], stats["paragraphs"], stats["subhead_count"]), (849, 11, 3))
        self.assertEqual(codes(issues, "INFO"), ["I_LONG60"])

    def test_bad_fixture(self):
        title, body = checker.extract((ROOT / "evals" / "fixtures" / "bad_clickbait.md").read_text(encoding="utf-8"))
        result = checker.check(title, body, "fund", "c")
        stats, issues, errs, warns, infos = result
        self.assert_counts_consistent(result)
        self.assertEqual((errs, warns, infos), (6, 8, 2))
        ec = codes(issues, "ERROR")
        self.assertEqual(ec.count("E_INVEST_PROMISE"), 3)
        self.assertEqual(ec.count("E_TITLE_PROMISE"), 1)
        self.assertIn("E_PLACEHOLDER", ec)
        self.assertIn("E_TITLE_NUM", ec)


if __name__ == "__main__":
    unittest.main()
