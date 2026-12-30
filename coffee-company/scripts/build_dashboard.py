#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Compatibility shim. Use ``python dashboard.py`` instead.

旧入口保留为兼容入口(部分 README/reference 仍引用 build_dashboard.py)。
真实逻辑已迁移至 dashboard.py:
  - 复用 state.read(旧版自己写 read_json,白名单与 state.py 重复维护)
  - ¥ 符号正确显示(旧版用 Y 代替)
  - 复用 config.FINANCE_THRESHOLDS / REPORTS_DIR
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

from dashboard import main

if __name__ == "__main__":
    main()
