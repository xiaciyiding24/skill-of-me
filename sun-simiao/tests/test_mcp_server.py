# -*- coding: utf-8 -*-
"""MCP Server 测试：真实子进程 stdio 端到端（协议帧收发）+ 进程内工具逻辑。

教训锚点：stdio server 必须做子进程端到端测试——只测进程内 handle_request
会漏掉协议帧发不出去的致命 bug；stdout 改道不能放导入期。
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "mcp_server.py"
sys.path.insert(0, str(ROOT / "scripts"))
import mcp_server as ms  # noqa: E402


def _frame(method, params=None, rid=None):
    msg = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        msg["params"] = params
    if rid is not None:
        msg["id"] = rid
    return json.dumps(msg, ensure_ascii=False)


def _call_tool(name, args=None):
    return _frame("tools/call", {"name": name, "arguments": args or {}}, rid=99)


def _talk(lines_input, env=None):
    """真正启动子进程，喂协议帧，收集 stdout 各行。

    部分受限环境（沙箱 / 嵌入式 Python）禁止创建子进程，此时跳过端到端用例，
    而不是把环境限制误报为 MCP 协议 bug。进程内用例仍全部执行。
    """
    try:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT)],
            input="\n".join(lines_input) + "\n",
            capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, **(env or {})}, timeout=60,
        )
    except (PermissionError, OSError) as exc:
        pytest.skip(f"当前环境不允许启动子进程，跳过 stdio 端到端测试：{exc}")
    frames = []
    for ln in proc.stdout.splitlines():
        if ln.strip():
            frames.append(json.loads(ln))  # 非 JSON 行会抛错 => stdout 污染即失败
    return frames, proc


# ------------------------------------------------------------------ 子进程端到端
def test_subprocess_handshake_and_tools_list():
    frames, proc = _talk([
        _frame("initialize", {"protocolVersion": ms.PROTOCOL_VERSION,
                              "capabilities": {}, "clientInfo": {"name": "pytest"}}, rid=1),
        _frame("notifications/initialized"),
        _frame("tools/list", {}, rid=2),
    ])
    assert proc.returncode == 0
    assert frames[0]["id"] == 1
    assert frames[0]["result"]["serverInfo"]["name"] == "sun-simiao"
    tools = frames[1]["result"]["tools"]
    assert len(tools) == len(ms.TOOLS) >= 12
    names = {t["name"] for t in tools}
    assert {"kb_search", "lookup_formula", "get_triage", "scale_score", "record_log"} <= names
    for t in tools:
        assert t["description"] and t["inputSchema"]["type"] == "object"


def test_subprocess_tool_calls_stream():
    frames, _ = _talk([
        _call_tool("kb_search", {"query": "华法林"}),
        _call_tool("get_triage"),
        _call_tool("route_symptoms", {"text": "失眠心慌"}),
        _call_tool("scale_score", {"name": "PHQ-2", "answers": [3, 2]}),
        _call_tool("不存在工具"),
    ])
    assert len(frames) == 5
    texts = [f["result"]["content"][0]["text"] for f in frames]
    assert "丹参" in texts[0]
    assert "120" in texts[1]
    assert "10-heart-system.md" in texts[2]
    assert "阳性" in texts[3]
    assert frames[4]["result"]["isError"] is True


def test_subprocess_record_tools_do_not_pollute_stdout(tmp_path):
    env = {"SUNSIMIAO_RECORDS_DIR": str(tmp_path / "records")}
    frames, _ = _talk([
        _call_tool("record_new", {"who": "测试者", "sex": "F", "birth": "1970"}),
        _call_tool("record_log", {"who": "测试者", "symptoms": "咳嗽3天", "review": "3d"}),
        _call_tool("record_list"),
        _call_tool("record_review", {"who": "测试者", "last": 2}),
    ], env=env)
    assert len(frames) == 4  # consult_record 的 print 全部被捕获进 result，不外泄
    assert "已建档" in frames[0]["result"]["content"][0]["text"]
    assert "已记录第 1 次接诊" in frames[1]["result"]["content"][0]["text"]
    assert "测试者" in frames[2]["result"]["content"][0]["text"]
    assert "咳嗽3天" in frames[3]["result"]["content"][0]["text"]
    assert (tmp_path / "records" / "测试者.json").is_file()


def test_subprocess_bad_json_and_unknown_method():
    frames, proc = _talk([
        "not-a-json-line",
        _frame("some/unknown", {}, rid=7),
        _frame("ping", {}, rid=8),
    ])
    assert proc.returncode == 0
    assert frames[0]["error"]["code"] == -32700
    assert frames[1]["error"]["code"] == -32601
    assert frames[2]["id"] == 8 and "result" in frames[2]


# ------------------------------------------------------------------ 进程内逻辑
def test_kb_list_and_read():
    listing = ms.kb_list()
    assert "01-inquiry-protocol.md" in listing and "26-consult-checklists.md" in listing
    body = ms.kb_read_file("02-safety-triage.md", keyword="120")
    assert "120" in body
    assert "不存在" in ms.kb_read_file("99-nope.md")
    assert "未出现" in ms.kb_read_file("02-safety-triage.md", keyword="zzzz不是词")
    full = ms.kb_read_file("24-constitution.md")
    assert full.startswith("24-constitution.md（")


def test_kb_search_empty_and_miss():
    assert "不能为空" in ms.kb_search("")
    assert "未直接命中" in ms.kb_search("zzzzqqqq不存在的词")


def test_lookup_herb_formula():
    assert "发汗解表" in ms.lookup_herb("麻黄")
    assert "未收录" in ms.lookup_herb("zzzz草")
    assert "请提供中药名" in ms.lookup_herb("")
    r = ms.lookup_formula("麻黄汤")
    assert "伤寒论" in r and "麻黄9" in r
    miss = ms.lookup_formula("宇宙无敌汤")
    assert "不编造" in miss or "未确证" in miss


def test_route_symptoms():
    assert "09" in ms.route_symptoms("胃痛 反酸")
    assert "必读 01 问诊协议" in ms.route_symptoms("")
    assert "未匹配" in ms.route_symptoms("ZZZ")


def test_check_interactions():
    assert "出血" in ms.check_interactions("华法林, 丹参")
    assert "请提供" in ms.check_interactions("")
    assert "不代表安全" in ms.check_interactions("zzzz新药")


# ------------------------------------------------------------------ v1.4.0 安全核查
@pytest.mark.parametrize("text,level", [
    ("突发胸痛伴大汗及左肩放射", "L3"),
    ("一侧肢体无力、口角歪斜、言语含糊", "L3"),
    ("血压190/130伴头痛", "L3"),
    ("孕妇出现阴道出血", "L3"),
    ("<3月婴儿发热38.5℃拒奶", "L3"),
    ("发热已经4天不退", "L2"),
    ("心率168次/分", "L2"),
    ("6个月内体重下降8%", "L2"),
    ("最近有点咳嗽，无发热胸痛", "L1"),
])
def test_scan_red_flags_levels(text, level):
    out = ms.scan_red_flags(text)
    assert f"分级：{level}" in out, out
    assert "阴性不代表安全" in out


def test_scan_red_flags_empty():
    assert "请提供主诉原文" in ms.scan_red_flags("")


@pytest.mark.parametrize("herbs,expect", [
    ("甘草, 甘遂", "甘草反甘遂"),
    ("川乌, 法半夏", "十八反"),
    ("藜芦, 赤芍", "藜芦反"),
    ("人参, 五灵脂", "十九畏"),
    ("丁香, 郁金", "丁香畏郁金"),
])
def test_check_herb_compatibility_hits(herbs, expect):
    out = ms.check_herb_compatibility(herbs)
    assert expect in out, out
    assert "执业中医师" in out


def test_check_herb_compatibility_miss_and_empty():
    assert "未命中所提交" in ms.check_herb_compatibility("茯苓, 生姜, 大枣")
    assert "请提供方药名单" in ms.check_herb_compatibility("")
    assert "请提供方药名单" in ms.check_herb_compatibility([])


def test_check_pregnancy_safety_from_kb():
    out = ms.check_pregnancy_safety("大黄, 麻黄")
    assert "禁用 1" in out and "慎用 1" in out, out
    assert "05-materia-medica.md:" in out  # 必须带知识库行号出处
    assert "未标注≠安全" in out


def test_check_pregnancy_safety_unknown_herb():
    out = ms.check_pregnancy_safety("宇宙无敌草")
    assert "未收录 1" in out, out
    assert "请提供中药名单" in ms.check_pregnancy_safety("")


def test_new_safety_tools_registered():
    names = {t["name"] for t in ms.TOOLS}
    assert {"scan_red_flags", "check_herb_compatibility", "check_pregnancy_safety"} <= names
    assert len(names) == len(ms.TOOLS) == 17
    for name in ("scan_red_flags", "check_herb_compatibility", "check_pregnancy_safety"):
        text, is_err = ms.call_tool(name, {"text" if name == "scan_red_flags" else "herbs": ""})
        assert is_err is False
        assert "请提供" in text


@pytest.mark.parametrize("name,answers,expect", [
    ("PHQ-2", [2, 2], "总分 4"),
    ("GAD-2", [0, 1], "阴性"),
    ("NRS", [7], "需就诊"),
    ("STOP-BANG", [1, 1, 0, 1, 0, 1, 0, 0], "总分 4"),
])
def test_scale_score_ok(name, answers, expect):
    out = ms.scale_score(name, answers)
    assert expect in out, out
    assert "初筛" in out


def test_scale_score_bad_input():
    assert "暂不支持" in ms.scale_score("MMSE", [1])
    assert "数组" in ms.scale_score("PHQ-2", None)
    assert "整数" in ms.scale_score("PHQ-2", ["a", "b"])
    assert "只收到" in ms.scale_score("PHQ-2", [1])


def test_handle_request_contract():
    init = ms.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init["result"]["protocolVersion"] == ms.PROTOCOL_VERSION
    assert ms.handle_request({"jsonrpc": "2.0", "method": "notifications/cancelled"}) is None
    noid = ms.handle_request({"jsonrpc": "2.0", "method": "unknown"})
    assert noid is None  # 无 id 的非通知未知方法不发错误（避免回环）


def test_call_tool_exception_becomes_error_text():
    text, is_err = ms.call_tool("kb_read_file", {"name": {"bad": "dict"}})
    assert is_err or "不存在" in text  # 不向外抛，协议循环不断
