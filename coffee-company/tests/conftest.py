# -*- coding: utf-8 -*-
"""pytest 全局配置。

在收集测试模块之前执行,禁止生成 .pyc(避免 skill 包内二进制文件被平台拒)。
v3.0.1:启动时额外清理历史残留 __pycache__(CLI 直跑/IDE 可能绕过防护)。
"""
import sys
sys.dont_write_bytecode = True

# 清理历史残留的 __pycache__ 目录(pytest 每次启动都保证零残留)
import shutil
from pathlib import Path
for _p in Path(__file__).resolve().parent.parent.rglob("__pycache__"):
    if _p.is_dir():
        shutil.rmtree(_p, ignore_errors=True)
