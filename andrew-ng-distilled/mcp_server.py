#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
andrew-ng-distilled MCP Server (stdio)
======================================
把吴恩达 AI 教学蒸馏知识库（knowledge / andrew_style / agent_patterns_detail）
封装为 MCP 工具，供支持 Model Context Protocol 的 agent 直接以工具形式调用。

设计原则
--------
- 纯标准库、零密钥、零外部依赖：知识库与风格引擎全是本地 Python 模块，无需网络或
  API Key；导入即可用。
- 懒加载：每个工具在函数体内 import 对应模块，单个模块异常只影响该工具。
- stdout 静默：stdio MCP 通道占用 stdout，所有委托调用一律用 _silent() 捕获，
  只回传结构化结果。

启动
----
    python mcp_server.py            # 以 stdio 协议启动 MCP Server
    python mcp_server.py check      # 自检（不依赖 mcp 包）
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True

SKILL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SKILL_DIR))

VERSION = "2.9.0"


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------
@contextlib.contextmanager
def _silent():
    """委托调用底层模块时吞掉其 print 输出（stdio MCP 通道保护）。"""
    buf = io.StringIO()
    old_out, old_err = sys.stdout, sys.stderr
    sys.stdout = sys.stderr = buf
    try:
        yield buf
    finally:
        sys.stdout, sys.stderr = old_out, old_err


# ---------------------------------------------------------------------------
# MCP 工具
# ---------------------------------------------------------------------------
def ask_andrew(query: str) -> str:
    """用吴恩达的教学风格回答关于 ML/DL/Agent/Data-Centric/2025-2026 最新动态的问题。

    Args:
        query: 用户问题，中英文均可，例如"吴恩达怎么解释梯度下降？""Agent 四种设计模式"
    """
    import knowledge
    with _silent():
        return knowledge.get_andrew_response(query)


def list_topics() -> list:
    """列出知识库全部可深入探索的主题（id + 名称），用于导航。"""
    import knowledge
    with _silent():
        return knowledge.get_all_topics()


def get_topic(topic_id: str) -> dict:
    """按主题 id 获取完整内容。可选 id：profile / ml_basics / deep_learning /
    agent_patterns / data_centric / applications / agent_deep / 2025_2026 / timeline。

    Args:
        topic_id: 主题标识，未知 id 返回空 dict
    """
    import knowledge
    with _silent():
        return knowledge.get_topic(topic_id)


def get_capability_boundaries() -> str:
    """返回本 Skill 的能力边界说明（擅长什么 / 不擅长什么 / 边界场景）。"""
    import knowledge
    with _silent():
        return knowledge.get_capability_info()


def get_faq() -> str:
    """返回常见问题 FAQ（触发、代码运行、风格、覆盖范围等）。"""
    import knowledge
    with _silent():
        return knowledge.get_faq_info()


def get_trigger_guide() -> str:
    """返回触发关键词速查表（中英文触发词全覆盖）。"""
    import knowledge
    with _silent():
        return knowledge.get_trigger_guide()


def andrew_say(
    content_type: str,
    topic: str = "",
    complex: str = "",
    simple: str = "",
    analogy: str = "",
    summary: str = "",
) -> str:
    """生成一段吴恩达风格话术（不改内容只套风格）。

    Args:
        content_type: intro | explain | encourage | humor | closing | catchphrase | advice | aside
        topic: 话题名（intro/encourage/closing/catchphrase 用）
        complex: 复杂概念名（explain 用）
        simple: 简化解释（explain 用）
        analogy: 类比（explain 用）
        summary: 总结（closing 用）
    """
    import andrew_style
    kwargs = {}
    if topic:
        kwargs["topic"] = topic
    if complex:
        kwargs["complex"] = complex
    if simple:
        kwargs["simple"] = simple
    if analogy:
        kwargs["analogy"] = analogy
    if summary:
        kwargs["summary"] = summary
    with _silent():
        return andrew_style.andrew_say(content_type, **kwargs)


_PATTERN_MAP = {
    "reflection": "REFLECTION_PATTERN",
    "tool_use": "TOOL_USE_PATTERN",
    "planning": "PLANNING_PATTERN",
    "multi_agent": "MULTI_AGENT_PATTERN",
}


def get_agent_pattern(pattern_id: str) -> dict:
    """获取 AI Agent 四大设计模式之一的详解（概念/架构/代码示例/适用场景）。

    Args:
        pattern_id: reflection | tool_use | planning | multi_agent
    """
    import agent_patterns_detail as ap
    attr = _PATTERN_MAP.get((pattern_id or "").strip().lower())
    if not attr:
        return {"error": f"未知模式 '{pattern_id}'",
                "ok": False,
                "hint": "可选：reflection / tool_use / planning / multi_agent"}
    with _silent():
        return dict(getattr(ap, attr))


def verify_knowledge_integrity() -> dict:
    """自检：匹配器引用的每个知识键是否存在且非空、每个 topic 是否可取到内容。
    返回 {ok, checked_sections, checked_topics, missing_keys, empty_keys, topic_gaps}。"""
    import knowledge
    with _silent():
        return knowledge.verify_knowledge_integrity()


# ---------------------------------------------------------------------------
# 注册表
# ---------------------------------------------------------------------------
TOOL_DEFS = [
    ("ask_andrew", ask_andrew),
    ("list_topics", list_topics),
    ("get_topic", get_topic),
    ("get_capability_boundaries", get_capability_boundaries),
    ("get_faq", get_faq),
    ("get_trigger_guide", get_trigger_guide),
    ("andrew_say", andrew_say),
    ("get_agent_pattern", get_agent_pattern),
    ("verify_knowledge_integrity", verify_knowledge_integrity),
]

TOOL_NAMES = [name for name, _ in TOOL_DEFS]
TOOL_COUNT = len(TOOL_DEFS)


def build_server():
    """创建并返回已注册全部工具的 FastMCP server。mcp 包缺失时抛 ImportError。"""
    from mcp.server.fastmcp import FastMCP
    server = FastMCP("andrew-ng-distilled")
    for name, fn in TOOL_DEFS:
        server.add_tool(fn, name=name,
                        description=(fn.__doc__ or name).strip().splitlines()[0])
    return server


def self_check() -> dict:
    """不依赖 mcp 包的自检：工具数量、底层模块可导入性、知识完整性。"""
    result = {"version": VERSION, "tool_count": TOOL_COUNT, "tools": TOOL_NAMES,
              "mcp_available": False, "module_import": {}, "knowledge_integrity": {}}
    try:
        import mcp  # noqa: F401
        from mcp.server.fastmcp import FastMCP  # noqa: F401
        result["mcp_available"] = True
    except ImportError:
        result["mcp_available"] = False
    for mod in ("knowledge", "andrew_style", "agent_patterns_detail"):
        try:
            __import__(mod)
            result["module_import"][mod] = "ok"
        except Exception as e:  # noqa: BLE001
            result["module_import"][mod] = f"FAIL: {e}"
    try:
        import knowledge
        with _silent():
            result["knowledge_integrity"] = knowledge.verify_knowledge_integrity()
    except Exception as e:  # noqa: BLE001
        result["knowledge_integrity"] = {"error": str(e)}
    return result


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("check", "--check", "-c"):
        print(json.dumps(self_check(), ensure_ascii=False, indent=2))
        return 0
    try:
        server = build_server()
    except ImportError:
        print("需要 mcp 包：pip install mcp", file=sys.stderr)
        print(json.dumps(self_check(), ensure_ascii=False, indent=2))
        return 2
    server.run()  # stdio transport
    return 0


if __name__ == "__main__":
    sys.exit(main())
