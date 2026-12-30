#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wuzhai-finance 测试运行器（v2.3 新增）

本 skill 是纯 Markdown 知识库，无 Python 业务代码。
测试聚焦内容质量：YAML frontmatter 格式 / 数据一致性 / 引用有效性 / 结构完整性。

用法：
  python run_tests.py            # 运行全部测试
  python run_tests.py --quick    # 只跑核心 frontmatter 测试
"""
import os
import subprocess
import sys
from pathlib import Path

# v2.3：禁用 .pyc 生成（避免上传/打包时混入二进制）
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

ROOT = Path(__file__).resolve().parent


def _cleanup_pyc():
    """测试后兜底清理 .pyc + .pytest_cache"""
    import shutil
    for pyc in ROOT.rglob("*.pyc"):
        try:
            pyc.unlink()
        except OSError:
            pass
    for cache_dir in sorted(ROOT.rglob("__pycache__"), reverse=True):
        try:
            if cache_dir.is_dir() and not any(cache_dir.iterdir()):
                cache_dir.rmdir()
        except OSError:
            pass
    for pytest_cache in ROOT.rglob(".pytest_cache"):
        try:
            shutil.rmtree(pytest_cache)
        except OSError:
            pass


def main():
    args = sys.argv[1:]
    if "--quick" in args:
        target = "tests/test_frontmatter.py"
    else:
        target = "tests/"

    cmd = [sys.executable, "-m", "pytest", target, "-v", "--tb=short"]
    rc = subprocess.call(cmd, cwd=str(ROOT))
    _cleanup_pyc()
    sys.exit(rc)


if __name__ == "__main__":
    main()