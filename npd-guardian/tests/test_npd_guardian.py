# -*- coding: utf-8 -*-
"""npd-guardian v1.1.0 测试套件（纯标准库 unittest）。

运行：python -m unittest discover -s tests -v
覆盖三层：①三个脚本的核心判读逻辑；②技能包结构合规（SKILL.md frontmatter 八项必填、
@references/@templates 引用可达、脚本齐备）；③脚本 CLI 退出码。
"""
import io
import os
import re
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))

import pattern_detector  # noqa: E402
import recovery_tracker  # noqa: E402
import risk_triage  # noqa: E402


class PatternDetectorTest(unittest.TestCase):
    def test_gaslighting_hit(self):
        res = pattern_detector.detect("我没说过，你记错了，你太敏感了")
        names = [r["pattern"] for r in res]
        self.assertIn("煤气灯效应", names)

    def test_devaluation_hit(self):
        res = pattern_detector.detect("你就是个废物，就你这水平还想去面试")
        names = [r["pattern"] for r in res]
        self.assertIn("贬低打压", names)

    def test_neutral_text_no_hit(self):
        self.assertEqual(pattern_detector.detect("今天天气不错，晚上一起吃饭吗"), [])

    def test_risk_hint_on_threat(self):
        res = pattern_detector.detect("你再说一句试试，我毁掉你")
        hints = [r["risk_hint"] for r in res]
        self.assertTrue(any(h for h in hints))

    def test_sorted_by_count(self):
        res = pattern_detector.detect("废物 废物 废物 你太敏感")
        self.assertEqual(res[0]["pattern"], "贬低打压")

    def test_no_duplicate_pattern_entries(self):
        res = pattern_detector.detect("你太敏感了，你记错了，你想多了")
        names = [r["pattern"] for r in res]
        self.assertEqual(len(names), len(set(names)))


class RiskTriageTest(unittest.TestCase):
    def test_red_on_death_threat(self):
        level, ev, advice = risk_triage.triage("你再这样我们就同归于尽")
        self.assertEqual(level, "红")

    def test_red_on_selfharm(self):
        level, ev, advice = risk_triage.triage("我真的不想活了")
        self.assertEqual(level, "红")

    def test_orange_on_exposure_threat(self):
        level, ev, advice = risk_triage.triage("你敢走，我就把你聊天记录曝光")
        self.assertEqual(level, "橙")

    def test_yellow_on_devaluation(self):
        level, ev, advice = risk_triage.triage("你就是个废物")
        self.assertEqual(level, "黄")

    def test_green_on_neutral(self):
        level, ev, advice = risk_triage.triage("周末去爬山吗？")
        self.assertEqual(level, "绿")

    def test_red_overrides_orange(self):
        level, _, _ = risk_triage.triage("我要曝光你，然后我们同归于尽")
        self.assertEqual(level, "红")


class RecoveryTrackerTest(unittest.TestCase):
    def test_parse_ok(self):
        self.assertEqual(recovery_tracker.parse_scores(["6", "5", "4", "6", "5", "5"]),
                         [6, 5, 4, 6, 5, 5])

    def test_parse_wrong_count(self):
        self.assertRaises(ValueError, recovery_tracker.parse_scores, ["1", "2"])

    def test_parse_out_of_range(self):
        self.assertRaises(ValueError, recovery_tracker.parse_scores, ["11", "5", "5", "5", "5", "5"])

    def test_summary_low_score_refers_help(self):
        s = recovery_tracker.summarize([3, 4, 5, 3, 5, 4])
        self.assertIn("专业帮助", s)

    def test_summary_good_pushes_forward(self):
        s = recovery_tracker.summarize([7, 7, 6, 7, 6, 7])
        self.assertIn("推进", s)

    def test_summary_names_six_items(self):
        s = recovery_tracker.summarize([5, 5, 5, 5, 5, 5])
        for item in recovery_tracker.ITEMS:
            self.assertIn(item, s)


class CliExitCodeTest(unittest.TestCase):
    def test_no_input_returns_usage_code(self):
        old = sys.stdin
        sys.stdin = io.StringIO("")
        try:
            self.assertEqual(pattern_detector.main(), 2)
            self.assertEqual(risk_triage.main(), 2)
            self.assertEqual(recovery_tracker.main(), 2)
        finally:
            sys.stdin = old


class SkillPackageTest(unittest.TestCase):
    """WorkBuddy skill 包结构合规检查。"""

    REQUIRED = ["name", "display_name", "display_name_en", "description",
                "description_zh", "description_en", "version", "author"]

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(BASE, "SKILL.md"), encoding="utf-8") as f:
            cls.text = f.read()
        m = re.match(r"^---\n(.*?)\n---\n", cls.text, re.S)
        assert m, "SKILL.md 缺少 YAML frontmatter"
        cls.front = m.group(1)
        cls.body = cls.text[m.end():]
        cls.keys = set(re.findall(r"(?m)^([A-Za-z][A-Za-z0-9_-]*):", cls.front))

    def test_root_files_exist(self):
        # README.md 非规范必备，专家包内可能不随技能目录分发，故不参与断言
        for rel in ["SKILL.md",
                    "scripts/pattern_detector.py",
                    "scripts/risk_triage.py",
                    "scripts/recovery_tracker.py"]:
            self.assertTrue(os.path.isfile(os.path.join(BASE, rel)), rel)

    def test_required_frontmatter_fields(self):
        missing = [k for k in self.REQUIRED if k not in self.keys]
        self.assertEqual(missing, [], "缺少必填字段：%s" % missing)

    def test_name_matches_folder(self):
        name = re.search(r"(?m)^name:\s*(\S+)", self.front).group(1)
        self.assertEqual(name, os.path.basename(BASE))

    def test_semver(self):
        ver = re.search(r"(?m)^version:\s*(\S+)", self.front).group(1)
        self.assertRegex(ver, r"^\d+\.\d+\.\d+$")

    def test_bilingual_examples_paired(self):
        self.assertIn("examples_zh", self.keys)
        self.assertIn("examples_en", self.keys)

    def test_body_is_step_oriented(self):
        self.assertTrue(self.body.lstrip().startswith("# "))
        self.assertIn("第 0 步", self.body)

    def test_references_resolvable(self):
        refs = set(re.findall(r"@(references/[^\s）)]+\.md)", self.body))
        self.assertGreaterEqual(len(refs), 6, refs)
        for rel in refs:
            self.assertTrue(os.path.isfile(os.path.join(BASE, rel)), rel)

    def test_templates_resolvable(self):
        tpls = set(re.findall(r"@(templates/[^\s）)]+\.md)", self.body))
        self.assertGreaterEqual(len(tpls), 3, tpls)
        for rel in tpls:
            self.assertTrue(os.path.isfile(os.path.join(BASE, rel)), rel)

    def test_all_reference_files_indexed(self):
        indexed = set(os.path.basename(p) for p in
                      re.findall(r"@(references/[^\s）)]+\.md)", self.body))
        on_disk = set(f for f in os.listdir(os.path.join(BASE, "references"))
                      if f.endswith(".md"))
        self.assertEqual(on_disk - indexed, set(), "未被引用的 references")


if __name__ == "__main__":
    unittest.main()
