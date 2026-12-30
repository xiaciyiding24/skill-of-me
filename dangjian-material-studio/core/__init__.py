# -*- coding: utf-8 -*-
"""core 包：把技能根目录挂到 sys.path，让 cli / mcp_server / tests 三种入口都能直接 import。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
