"""conftest.py — 把 scripts/ 加入 sys.path，让 import 能工作"""
import sys
import tempfile
sys.dont_write_bytecode = True
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# === v10.4 交付守卫：启动时清理历史 __pycache__ 残留（交付包禁二进制）===
import shutil
for _pc in ROOT.rglob("__pycache__"):
    try:
        shutil.rmtree(_pc)
    except OSError:
        pass

SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

# === 净值缓存不出源码树 ===
# NavCache 单例默认落在 data/nav_cache.db，测试把它建出来后会污染真实缓存，
# 也让发布闸（clean.py --check）的二进制清理有东西删不掉。指向临时目录即可两清。
import data_collection.nav_cache as _nav_cache

_nav_cache.CACHE_DB_PATH = Path(tempfile.gettempdir()) / "fund_advisor_test_nav_cache.db"
_nav_cache._cache_instance = None
