# -*- coding: utf-8 -*-
"""v2.1.0 一致性闸回归：版本/文档路径/工具/参数/交付卫生漂移都要被抓到。"""
from __future__ import annotations

import json
import re
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "bazi") not in sys.path:
    sys.path.insert(0, str(ROOT / "bazi"))

import consistency as CS  # noqa: E402

FILES = [
    "SKILL.md", "README.md", "_meta.json", ".codebuddy-plugin/plugin.json",
    "bazi/__init__.py", "bazi/cities.py", "bazi/analysis.py",
    "bazi/lunar_table.py", "bazi/solar_terms.py", "bazi/calendar_cn.py",
    "scripts/mcp_server.py", "scripts/bazi_cli.py", "scripts/build_data.py",
    "agents/bazi-master.md", "references/design.md",
]


def fixture_root(tmp_path: Path) -> Path:
    base = tmp_path / "skill"
    for rel in FILES:
        src, dst = ROOT / rel, base / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return base


def failing(report, name):
    return [c for c in report["checks"] if c["name"] == name and not c["ok"]]


class TestConsistencyCleanTree(unittest.TestCase):
    def test_shipped_tree_passes(self):
        report = CS.check(ROOT)
        self.assertTrue(report["ok"],
                        json.dumps([c for c in report["checks"] if not c["ok"]],
                                   ensure_ascii=False, indent=2))
        self.assertEqual(report["passed"], len(report["checks"]))

    def test_selfcheck_includes_consistency(self):
        import selfcheck as SC
        report = SC.run_selfcheck()
        names = [c["name"] for c in report["checks"]]
        self.assertIn("跨文件一致性", names)
        item = next(c for c in report["checks"] if c["name"] == "跨文件一致性")
        self.assertTrue(item["ok"], item["detail"])

    def test_summary_format(self):
        text = CS.format_summary(CS.check(ROOT))
        self.assertIn("一致性校验: 通过", text)
        self.assertIn("[OK] 版本链一致", text)


class TestDriftDetection(unittest.TestCase):
    def setUp(self):
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.base = fixture_root(Path(self._tmp.name))

    def tearDown(self):
        self._tmp.cleanup()

    def test_version_drift(self):
        p = self.base / "README.md"
        p.write_text(re.sub(r"^#.*?\bv[\d.]+", "# 四柱文化研究助手（bazi-master）v9.9.9",
                            p.read_text(encoding="utf-8"), count=1, flags=re.M),
                     encoding="utf-8")
        self.assertTrue(failing(CS.check(self.base), "版本链一致"))

    def test_doc_script_path_drift(self):
        p = self.base / "README.md"
        p.write_text(p.read_text(encoding="utf-8")
                     + "\npython scripts/never_exists.py\n", encoding="utf-8")
        self.assertTrue(failing(CS.check(self.base), "文档命令路径存在"))

    def test_cli_arg_doc_drift(self):
        p = self.base / "README.md"
        text = p.read_text(encoding="utf-8").replace("`--fuzzy`", "`--oldflag`")
        p.write_text(text, encoding="utf-8")
        self.assertTrue(failing(CS.check(self.base), "CLI 参数双向对齐"))

    def test_mcp_tool_doc_drift(self):
        p = self.base / "SKILL.md"
        p.write_text(p.read_text(encoding="utf-8").replace("`selfcheck`", "`no_such_tool`"),
                     encoding="utf-8")
        self.assertTrue(failing(CS.check(self.base), "MCP 工具清单一致"))

    def test_delivery_hygiene_drift(self):
        import os
        p = self.base / "bazi" / "evil.pyc"
        p.write_bytes(b"binary")
        os.utime(p, (1, 1))  # 绕过"本次会话新生成缓存"的豁免
        self.assertTrue(failing(CS.check(self.base), "交付卫生"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
