"""兼容包：把根目录 fund_advisor_bootstrap 的自检函数重新导出。

包装层允许测试/调用方 monkeypatch ``fund_advisor.fund_advisor_bootstrap.DATA_DIR``，
并同步到根模块，避免函数绑定旧全局变量。
"""
import sys
sys.dont_write_bytecode = True

import fund_advisor_bootstrap as _impl

DATA_DIR = _impl.DATA_DIR
DATA_FILES = _impl.DATA_FILES
NEW_MODULES = _impl.NEW_MODULES
_check_python = _impl._check_python


def _check_data():
    previous = _impl.DATA_DIR
    _impl.DATA_DIR = DATA_DIR
    try:
        return _impl._check_data()
    finally:
        _impl.DATA_DIR = previous


def run_check(verbose: bool = True) -> bool:
    previous = _impl.DATA_DIR
    _impl.DATA_DIR = DATA_DIR
    try:
        return _impl.run_check(verbose=verbose)
    finally:
        _impl.DATA_DIR = previous


__all__ = ["DATA_DIR", "DATA_FILES", "NEW_MODULES", "_check_data", "_check_python", "run_check"]
