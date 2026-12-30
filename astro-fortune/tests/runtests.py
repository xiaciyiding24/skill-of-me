# -*- coding: utf-8 -*-
"""一键测试入口（禁 pyc：PYTHONDONTWRITEBYTECODE + dont_write_bytecode）。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import pytest

if __name__ == '__main__':
    raise SystemExit(pytest.main([ROOT, '-p', 'no:cacheprovider',
                                  '--tb=short', '-q']))
