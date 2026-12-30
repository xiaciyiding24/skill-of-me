# -*- coding: utf-8 -*-
"""交付守卫：确保交付物零字节码残留、二进制产物收口、版本一致。

防线说明：
- conftest / 三个脚本均已 `sys.dont_write_bytecode = True`；
- pytest 可能无视该标志强制写字节码，故守卫用会话时间戳
  （BAZI_SESSION_START，conftest 注入）过滤"本次会话内生成"的产物，
  会话末 conftest.pytest_sessionfinish 再兜底清理；
- 上传平台禁止二进制文件（v1.2.0 起 .docx 样例已移除），
  包内不得出现任何二进制交付产物；样例仅保留 .md。
"""
import json
import os
import re
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent

SESSION_START = float(os.environ.get("BAZI_SESSION_START", "0") or 0)

BYTECODE_NAMES = ("__pycache__", ".pytest_cache")
BYTECODE_EXTS = {".pyc", ".pyo"}

# 二进制交付产物：上传平台禁止二进制文件，包内一律不得出现（无白名单）
BINARY_EXTS = {".docx", ".xlsx", ".pptx", ".zip", ".rar", ".7z",
               ".db", ".sqlite", ".sqlite3", ".pkl", ".npy"}


def _pre_session(path):
    """产物是否为会话之前残留（会话内被强制生成的不算残留）。"""
    try:
        return path.stat().st_mtime < SESSION_START - 1
    except OSError:
        return False


class TestNoBytecodeDelivery(unittest.TestCase):
    def test_no_bytecode_dirs(self):
        bad = []
        for pat in BYTECODE_NAMES:
            for p in ROOT.rglob(pat):
                if _pre_session(p):
                    bad.append(str(p.relative_to(ROOT)))
        self.assertEqual(bad, [], "交付物中存在历史字节码/缓存残留")

    def test_no_pyc_files(self):
        bad = []
        for ext in BYTECODE_EXTS:
            for p in ROOT.rglob(f"*{ext}"):
                if _pre_session(p):
                    bad.append(str(p.relative_to(ROOT)))
        self.assertEqual(bad, [], "交付物中存在历史 .pyc/.pyo 残留")

    def test_scripts_have_bytecode_guard(self):
        """三个入口脚本必须在头部显式声明字节码防护。"""
        for name in ("bazi_cli.py", "bazi_voice.py", "build_data.py"):
            src = (ROOT / "scripts" / name).read_text(encoding="utf-8")
            self.assertIn("sys.dont_write_bytecode = True", src, name)

    def test_conftest_has_cleanup(self):
        src = (ROOT / "conftest.py").read_text(encoding="utf-8")
        self.assertIn("sys.dont_write_bytecode = True", src)
        self.assertIn("pytest_sessionfinish", src)


class TestVersionConsistency(unittest.TestCase):
    def test_version_files_agree(self):
        """版本唯一来源为 _meta.json（上传平台拒收无扩展名 VERSION 文件）。"""
        meta_path = ROOT / "_meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        ver = meta.get("version")
        self.assertIsNotNone(ver, "_meta.json 缺 version 字段")
        self.assertRegex(ver, r"^\d+\.\d+\.\d+$")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"v{ver}", readme, "README 标题未同步当前版本")

    def test_no_forbidden_files(self):
        """上传平台拒收的文件类型不得出现在包内（无扩展名/二进制）。"""
        forbidden = [p for p in ROOT.rglob("VERSION") if p.is_file()]
        self.assertEqual([str(p.relative_to(ROOT)) for p in forbidden], [],
                         "包内存在 VERSION 无扩展名文件（上传会被拒绝）")
        bad = []
        for ext in BINARY_EXTS:
            for p in ROOT.rglob(f"*{ext}"):
                bad.append(str(p.relative_to(ROOT)))
        self.assertEqual(bad, [], "包内出现二进制交付产物（上传会被拒绝）")

    def test_required_files_exist(self):
        for rel in ("SKILL.md", "README.md", "_meta.json",
                    ".codebuddy-plugin/plugin.json", "agents/bazi-master.md",
                    "requirements.txt", "pytest.ini", "conftest.py",
                    "tests/runtests.py", "scripts/bazi_cli.py",
                    "scripts/bazi_voice.py", "scripts/mcp_server.py",
                    "scripts/install.py", "bazi/consistency.py",
                    "references/design.md", "examples"):
            self.assertTrue((ROOT / rel).exists(), f"缺失交付文件: {rel}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
