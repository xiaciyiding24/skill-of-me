# 禁止生成 .pyc 字节码缓存（平台禁止上传二进制文件）
import os
import shutil
import sys
import time
from pathlib import Path

# 环境变量优先于 sys.dont_write_bytecode，是 Python 启动阶段最稳的拦截
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
# 进程级防写（兼容被 cli 脚本直接运行时）
sys.dont_write_bytecode = True

# 会话开始时间戳：供交付守卫测试过滤"本次会话内被强制生成"的字节码（见 test_v212.py）
SESSION_START_TIME = time.time()
os.environ["CIA_SESSION_START"] = str(SESSION_START_TIME)

# 启动清理：收集前先清掉上次运行遗留的历史缓存（与 wuzhai-finance / coffee-company 同款防线）
_SKILL_ROOT = Path(__file__).resolve().parent.parent
for _p in list(_SKILL_ROOT.rglob("__pycache__")) + list(_SKILL_ROOT.rglob(".pytest_cache")):
    if _p.is_dir():
        shutil.rmtree(_p, ignore_errors=True)


# ----------------------------------------------------------------------------
# 测试结束自动清理 hook
# ----------------------------------------------------------------------------
# 背景：pytest 内部用 importlib._bootstrap_external._write_pycs_to_dir 强制
# 写字节码，绕过了 sys.dont_write_bytecode / PYTHONDONTWRITEBYTECODE；
# .pytest_cache 也由 pytest 自带 plugin 强写，-p no:cacheprovider 也不生效。
# 因此治本不可能，只能在跑完测试的瞬间物理清理。
# ----------------------------------------------------------------------------
def pytest_sessionfinish(session, exitstatus):
    """pytest 跑完自动清理 .pytest_cache + 所有 __pycache__，保证上传门禁干净。"""
    import shutil
    from pathlib import Path

    root = Path(session.config.rootdir)
    cleaned = 0

    for p in root.rglob(".pytest_cache"):
        if p.is_dir() and p.is_relative_to(root):  # type: ignore[attr-defined]
            shutil.rmtree(p, ignore_errors=True)
            cleaned += 1

    for p in root.rglob("__pycache__"):
        if p.is_dir() and p.is_relative_to(root):  # type: ignore[attr-defined]
            shutil.rmtree(p, ignore_errors=True)
            cleaned += 1

    if cleaned:
        sys.stderr.write(f"[conftest] session 后清理了 {cleaned} 个缓存目录\n")
