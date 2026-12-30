# -*- coding: utf-8 -*-
"""pytest 会话基建：字节码防护 + 历史缓存清理 + 统一导入路径。

防线（与交付守卫配套）：
1. sys.dont_write_bytecode 从源头禁止 .pyc 生成；
2. 收集前清理历史 __pycache__/.pytest_cache 残留；
3. 预置 bazi/ 与 scripts/ 到 sys.path，测试内可直接 import pillar 等。
"""
import os
import shutil
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True


def ensure_test_python() -> str:
    """给需要子进程的研究测试挑一个可用的解释器。

    部分桌面软件自带的内嵌 Python（如 LibreOffice 的 python-core-*）在 Windows
    上 CreateProcess 会被拒绝，导致 subprocess 测试报 WinError 5；此时改用系统
    `py` 启动器。正常发行版不受影响。
    """
    key = "BAZI_TEST_PYTHON"
    if os.environ.get(key):
        return os.environ[key]
    exe = sys.executable
    low = exe.lower()
    if "libreoffice" in low or "python-core-" in low:
        launcher = shutil.which("py")
        if launcher:
            os.environ[key] = launcher
            return launcher
    os.environ[key] = exe
    return exe


ensure_test_python()

# 会话开始时间戳：交付守卫用它过滤会话内被强制生成的产物，会话末清理兜底。
os.environ["BAZI_SESSION_START"] = repr(time.time())

ROOT = Path(__file__).resolve().parent
for _p in (ROOT / "bazi", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

for _pat in ("__pycache__", ".pytest_cache"):
    for _p in ROOT.rglob(_pat):
        if _p.is_dir():
            shutil.rmtree(_p, ignore_errors=True)


def pytest_sessionfinish(session, exitstatus):
    """会话结束后再扫一遍：兜底清理会话内被强制生成的字节码/缓存。"""
    for _pat in ("__pycache__", ".pytest_cache"):
        for _p in ROOT.rglob(_pat):
            if _p.is_dir():
                shutil.rmtree(_p, ignore_errors=True)
