# -*- coding: utf-8 -*-
"""一键跑全量测试：python tests/runtests.py（无需 pytest）。"""
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from conftest import ensure_test_python  # noqa: E402

ensure_test_python()

if __name__ == "__main__":
    loader = unittest.TestLoader()
    suite = loader.discover(str(ROOT / "tests"),
                            pattern="test_*.py",
                            top_level_dir=str(ROOT / "tests"))
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
