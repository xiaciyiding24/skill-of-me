#!/usr/bin/env python3
"""pytest 会话级防护：禁止字节码 + 会话前后清理缓存残留

说明：pytest 会通过 importlib 为 conftest/测试模块强制写 .pyc（绕过
sys.dont_write_bytecode），因此采用「启动清历史 + 结束清本次」双清理，
保证交付包内零 __pycache__/.pytest_cache 残留。
"""
import os
import shutil
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True

# 会话开始时间戳：供交付守卫测试区分会话内被强制生成的产物与历史残留
SESSION_START_TIME = time.time()
os.environ["WNS_SESSION_START"] = str(SESSION_START_TIME)

_SKILL_ROOT = Path(__file__).resolve().parent.parent


def _clean_caches():
    for _p in list(_SKILL_ROOT.rglob("__pycache__")) + list(_SKILL_ROOT.rglob(".pytest_cache")):
        if _p.is_dir():
            shutil.rmtree(_p, ignore_errors=True)


# 启动清理：收集用例前先清掉上次运行遗留的历史缓存
_clean_caches()


def pytest_sessionfinish(session, exitstatus):
    """会话结束清理：本次运行被强制生成的缓存也一并移除"""
    _clean_caches()
