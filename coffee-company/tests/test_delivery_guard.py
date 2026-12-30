# -*- coding: utf-8 -*-
"""交付守卫测试:断言 skill 包内零二进制/缓存残留。

平台上传禁止 .pyc/__pycache__/.pytest_cache 等二进制产物。
本测试在每次全量运行时兜底:一旦某个执行入口(测试/CLI 直跑/IDE)
生成了缓存残留,下次测试立即失败,防止带病发布。
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True


def test_no_pycache_dirs():
    """包内不得存在 __pycache__ 目录。"""
    leftovers = [p for p in BASE.rglob("__pycache__") if p.is_dir()]
    assert leftovers == [], f"发现 __pycache__ 残留: {leftovers}"


def test_no_pyc_files():
    """包内不得存在 .pyc/.pyo 字节码文件。"""
    leftovers = list(BASE.rglob("*.pyc")) + list(BASE.rglob("*.pyo"))
    assert leftovers == [], f"发现字节码残留: {leftovers}"


def test_no_pytest_cache_dir():
    """包内不得存在 .pytest_cache 目录(已用 -p no:cacheprovider 禁用)。"""
    assert not (BASE / ".pytest_cache").exists()


def test_no_binary_artifacts():
    """包内不得存在常见二进制产物扩展名。"""
    exts = ("*.zip", "*.db", "*.sqlite", "*.png", "*.jpg",
            "*.docx", "*.xlsx", "*.pdf", "*.pptx", "*.eml")
    leftovers = []
    for ext in exts:
        leftovers.extend(BASE.rglob(ext))
    assert leftovers == [], f"发现二进制产物残留: {leftovers}"
