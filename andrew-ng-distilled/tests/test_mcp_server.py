# -*- coding: utf-8 -*-
"""MCP Server 测试：注册表完整性、build_server 工具数、stdout 静默、优雅降级、自检。"""
import asyncio
import pytest

import mcp_server as m


def test_registry_count():
    assert m.TOOL_COUNT == 9
    assert len(m.TOOL_DEFS) == len(m.TOOL_NAMES) == 9
    assert len(set(m.TOOL_NAMES)) == 9, "工具名重复"


def test_registry_names_match_functions():
    for name, fn in m.TOOL_DEFS:
        assert callable(fn)
        assert fn.__doc__, f"{name} 缺 docstring"


def test_self_check_shape():
    sc = m.self_check()
    assert sc["version"] == m.VERSION
    assert sc["tool_count"] == m.TOOL_COUNT
    assert sc["tools"] == m.TOOL_NAMES
    assert all(v == "ok" for v in sc["module_import"].values())
    assert sc["knowledge_integrity"]["ok"] is True


def test_build_server_registers_all_tools():
    pytest.importorskip("mcp")
    server = m.build_server()
    tools = asyncio.run(server.list_tools())
    assert len(tools) == m.TOOL_COUNT
    assert {t.name for t in tools} == set(m.TOOL_NAMES)


def test_ask_andrew_returns_text():
    out = m.ask_andrew("梯度下降怎么理解")
    assert isinstance(out, str) and out.strip()


def test_get_topic_and_boundaries():
    assert m.list_topics()
    assert m.get_topic("agent_patterns")
    assert m.get_topic("__nope__") == {}
    assert m.get_capability_boundaries().strip()
    assert m.get_faq().strip()
    assert m.get_trigger_guide().strip()


def test_get_agent_pattern_valid_and_invalid():
    for pid in ["reflection", "tool_use", "planning", "multi_agent"]:
        d = m.get_agent_pattern(pid)
        assert "code_example" in d and "concept" in d
    bad = m.get_agent_pattern("zzz")
    assert bad.get("ok") is False
    assert "hint" in bad


def test_andrew_say_tool():
    out = m.andrew_say("intro", topic="强化学习")
    assert isinstance(out, str) and out.strip()


def test_tools_keep_stdout_silent(capsys):
    """委托调用不得向 stdout 泄漏底层 print（stdio MCP 通道保护）。"""
    m.ask_andrew("Agent 设计模式")
    m.get_agent_pattern("reflection")
    m.verify_knowledge_integrity()
    captured = capsys.readouterr()
    assert captured.out == ""
