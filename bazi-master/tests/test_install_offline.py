# -*- coding: utf-8 -*-
"""v1.3.0 离线安装器回归测试（平台无法直装时的本地安装通道）。

覆盖：--list/--dry-run 零副作用、--target 真实落盘与缓存排除、
--force 覆盖、--pack 打包到包外且拒绝包内产物。
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
INSTALLER = ROOT / "scripts" / "install.py"


def _load():
    spec = importlib.util.spec_from_file_location("bazi_install_v130",
                                                  INSTALLER)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["bazi_install_v130"] = mod
    spec.loader.exec_module(mod)
    return mod


class TestInstallerReadonly(unittest.TestCase):
    def test_list_and_dry_run(self):
        for args in (["--list"], ["--dry-run"]):
            rc = _load().main(args)
            self.assertEqual(rc, 0, args)

    def test_version_from_meta(self):
        meta = json.loads((Path(__file__).resolve().parent.parent / "_meta.json")
                          .read_text(encoding="utf-8"))
        self.assertEqual(_load().read_version(), meta["version"])

    def test_source_tree_clean(self):
        """安装器的拷贝清单必须不含缓存/字节码。"""
        mod = _load()
        for _src, rel in mod.iter_source_files():
            self.assertNotIn("__pycache__", rel.parts)
            self.assertNotIn(".pytest_cache", rel.parts)
            self.assertNotIn(rel.suffix, {".pyc", ".pyo"})
        rels = {str(rel) for _s, rel in mod.iter_source_files()}
        self.assertIn("SKILL.md", rels)
        self.assertIn(str(Path("tests") / "runtests.py"), rels)


class TestInstallerTarget(unittest.TestCase):
    def test_install_to_target(self):
        mod = _load()
        with tempfile.TemporaryDirectory() as td:
            rc = mod.main(["--target", td, "--no-test"])
            self.assertEqual(rc, 0)
            dest = Path(td) / "bazi-master"
            self.assertTrue((dest / "SKILL.md").exists())
            self.assertTrue((dest / "tests" / "runtests.py").exists())
            self.assertTrue((dest / "bazi" / "pillar.py").exists())
            self.assertEqual(list(dest.rglob("__pycache__")), [])
            self.assertEqual(list(dest.rglob("*.pyc")), [])
            # 再次安装：无 --force 拒绝（rc=2），有 --force 覆盖（rc=0）
            self.assertEqual(mod.main(["--target", td, "--no-test"]), 2)
            self.assertEqual(mod.main(["--target", td, "--force",
                                       "--no-test"]), 0)

    def test_installed_runs_selftest(self):
        """真实演练：安装后目标内 runtests 全绿（用包内解释器子进程）。"""
        if os.environ.get("BAZI_INSTALL_NESTED"):
            self.skipTest("安装自验嵌套层，跳过防递归")
        with tempfile.TemporaryDirectory() as td:
            env = {k: v for k, v in os.environ.items()
                   if k not in ("PYTHONHOME", "PYTHONPATH", "PYTHONEXECUTABLE")}
            r = subprocess.run([os.environ.get("BAZI_TEST_PYTHON", sys.executable),
                                str(INSTALLER), "--target", td],
                               capture_output=True, text=True, timeout=600, env=env)
            self.assertEqual(r.returncode, 0, r.stdout[-500:])
            self.assertIn("安装完成", r.stdout)
            self.assertIn("OK", r.stdout)


class TestInstallerPack(unittest.TestCase):
    def test_pack_outside_and_content(self):
        mod = _load()
        with tempfile.TemporaryDirectory() as td:
            zp = Path(td) / "bazi-master-dist.zip"
            rc = mod.main(["--pack", str(zp)])
            self.assertEqual(rc, 0)
            with zipfile.ZipFile(zp) as zf:
                names = zf.namelist()
            self.assertTrue(any(n.endswith("SKILL.md") for n in names))
            self.assertTrue(all(n.startswith("bazi-master/") for n in names))
            self.assertFalse(any(n.endswith((".pyc", ".docx"))
                                 for n in names))

    def test_pack_inside_rejected(self):
        mod = _load()
        with self.assertRaises(SystemExit):
            mod.pack(str(ROOT / "bad.zip"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
