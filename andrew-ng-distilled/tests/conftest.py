# -*- coding: utf-8 -*-
"""pytest 配置：按文件路径把技能模块预加载进 sys.modules。

技能根目录含 __init__.py（相对导入），若把它加入 sys.path，pytest 会尝试把它当作
父包导入 → "attempted relative import with no known parent package"。因此这里改用
importlib 按文件路径直接加载各扁平模块（knowledge/andrew_style/... 本身无相对导入），
注册到 sys.modules，测试里的 `import knowledge` 等即可命中缓存，绕开包推导。
"""
import importlib.util
import sys
from pathlib import Path

sys.dont_write_bytecode = True

SKILL_ROOT = Path(__file__).resolve().parent.parent


def _load(mod_name: str, filename: str):
    if mod_name in sys.modules:
        return sys.modules[mod_name]
    spec = importlib.util.spec_from_file_location(mod_name, SKILL_ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


for _name, _file in [
    ("knowledge", "knowledge.py"),
    ("andrew_style", "andrew_style.py"),
    ("agent_patterns_detail", "agent_patterns_detail.py"),
    ("mcp_server", "mcp_server.py"),
]:
    _load(_name, _file)
