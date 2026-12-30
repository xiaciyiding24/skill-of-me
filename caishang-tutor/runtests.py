# -*- coding: utf-8 -*-
"""测试入口：PYTHONDONTWRITEBYTECODE + pytest + 结束清 __pycache__（保证交付无二进制残留）。

用法：python runtests.py
"""
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable

if __name__ == '__main__':
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    rc = subprocess.call([PY, '-m', 'pytest', 'tests', '-q'], cwd=ROOT, env=env)
    for d, _sub, _files in os.walk(ROOT):
        if os.path.basename(d) == '__pycache__':
            shutil.rmtree(d, ignore_errors=True)
    sys.exit(rc)
