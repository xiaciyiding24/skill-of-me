# -*- coding: utf-8 -*-
"""版本一致性：SKILL.md frontmatter / plugin.json / __init__ / mcp_server 必须同版。"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _skill_md_version():
    text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    m = re.search(r"^version:\s*([\d.]+)", text, re.M)
    assert m, "SKILL.md frontmatter 无 version"
    return m.group(1)


def _plugin_json_version():
    data = json.loads(
        (ROOT / "expert" / ".codebuddy-plugin" / "plugin.json").read_text(encoding="utf-8"))
    return data["version"]


def test_versions_are_consistent():
    # __init__.py 的 __version__（用正则读取，避免相对导入触发包上下文）
    src = (ROOT / "__init__.py").read_text(encoding="utf-8")
    mv = re.search(r'__version__\s*=\s*"([\d.]+)"', src)
    assert mv, "__init__.py 无 __version__"

    import mcp_server
    plugin_ver = _plugin_json_version()
    expected = _skill_md_version()

    found = {
        "SKILL.md": expected,
        "plugin.json": plugin_ver,
        "__init__.py": mv.group(1),
        "mcp_server.py": mcp_server.VERSION,
    }
    assert set(found.values()) == {expected}, f"版本不一致：{found}"
