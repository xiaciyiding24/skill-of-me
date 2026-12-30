# -*- coding: utf-8 -*-
"""test_v120_mcp_bridge.py — v12.0.0 外部 MCP 数据接入回归测试（全离线）

覆盖：
  1. 环境变量配置加载（FUND_ADVISOR_EXTERNAL_MCP_*）
  2. 数据源持久化存储（add/remove/list/损坏文件重置）
  3. ExternalMCPSession JSON-RPC 协议（FakePopen 打桩：发现/调用/重连/断开）
  4. QueryCache（TTL/LRU/统计/清空）
  5. 类别路由（nav/fund/macro/index/news/rating 关键词匹配 + hint 精选）
  6. 结果归一化与摄取（extract_payload/normalize_nav_records/ingest_nav/快照留痕）
  7. MCPDataBridge（连接/查询/缓存命中/健康度冷却/未配置降级）
  8. mcp_server v12.0 新工具（7 个）注册与直接调用 + 工具数 77
  9. CLI main() 冒烟
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections import deque
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from data_collection import mcp_data_bridge as mdb  # noqa: E402
from fund_advisor_paths import skill_version  # noqa: E402


# ---------------------------------------------------------------- Fake MCP
FAKE_TOOLS = [
    {"name": "fund_nav_query", "description": "查询基金净值历史",
     "inputSchema": {"type": "object"}},
    {"name": "get_macro_cpi", "description": "宏观 CPI 数据", "inputSchema": {}},
    {"name": "fund_profile", "description": "基金档案信息", "inputSchema": {}},
    {"name": "market_index_quote", "description": "指数实时行情", "inputSchema": {}},
    {"name": "news_search", "description": "财经新闻搜索", "inputSchema": {}},
]

NAV_PAYLOAD = {"data": [{"date": "2026-09-30", "nav": 1.234, "acc_nav": 2.5},
                         {"date": "2026-09-29", "nav": 1.230}]}


class _FakeStdin:
    """收到请求立即生成响应放入队列（同步模拟 stdio JSON-RPC）。"""

    def __init__(self, queue: deque, scenario: str = "ok"):
        self.queue = queue
        self.scenario = scenario
        self.requests = []

    def write(self, data: bytes):
        req = json.loads(data.decode("utf-8"))
        self.requests.append(req)
        rid = req.get("id")
        method = req.get("method")
        if self.scenario == "init_error" and method == "initialize":
            resp = {"jsonrpc": "2.0", "id": rid,
                    "error": {"code": -32603, "message": "boom"}}
        elif self.scenario == "no_tools" and method == "tools/list":
            resp = {"jsonrpc": "2.0", "id": rid, "result": {"tools": []}}
        elif method == "initialize":
            resp = {"jsonrpc": "2.0", "id": rid,
                    "result": {"protocolVersion": "2024-11-05",
                               "serverInfo": {"name": "fake-mcp"}}}
        elif method == "tools/list":
            resp = {"jsonrpc": "2.0", "id": rid,
                    "result": {"tools": FAKE_TOOLS}}
        elif method == "tools/call":
            name = (req.get("params") or {}).get("name", "")
            if name == "fund_nav_query":
                payload = NAV_PAYLOAD
            elif name == "get_macro_cpi":
                payload = {"cpi": 0.4, "month": "2026-09"}
            else:
                payload = {"echo": name,
                           "args": (req.get("params") or {}).get("arguments")}
            resp = {"jsonrpc": "2.0", "id": rid,
                    "result": {"content": [
                        {"type": "text",
                         "text": json.dumps(payload, ensure_ascii=False)}],
                        "isError": False}}
        else:
            resp = {"jsonrpc": "2.0", "id": rid, "result": {}}
        self.queue.append(json.dumps(resp, ensure_ascii=False).encode("utf-8")
                          + b"\n")

    def flush(self):
        pass


class _FakeStdout:
    def __init__(self, queue: deque):
        self.queue = queue

    def readline(self):
        if self.queue:
            return self.queue.popleft()
        return b""


class FakePopen:
    """假子进程：scenario 控制握手行为；poll_alive 控制存活。"""
    scenario = "ok"

    def __init__(self, *args, **kwargs):
        self.queue: deque = deque()
        self.stdin = _FakeStdin(self.queue, self.scenario)
        self.stdout = _FakeStdout(self.queue)
        self.poll_alive = None  # None = 存活
        self.terminated = False

    def poll(self):
        return self.poll_alive

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.terminated = True

    def wait(self, timeout=None):
        return 0


@pytest.fixture
def fake_popen(monkeypatch):
    """打桩 subprocess.Popen 与 time.sleep，返回 FakePopen 类。"""
    FakePopen.scenario = "ok"
    monkeypatch.setattr(mdb.subprocess, "Popen", FakePopen)
    monkeypatch.setattr(mdb.time, "sleep", lambda s: None)
    return FakePopen


@pytest.fixture
def clean_env(monkeypatch):
    """清空外部 MCP 相关环境变量（配置/默认名/凭证透传前缀）。"""
    monkeypatch.delenv(mdb.ENV_COMMAND, raising=False)
    monkeypatch.delenv(mdb.ENV_NAME, raising=False)
    for k in [k for k in os.environ if k.startswith(mdb.ENV_PREFIX)]:
        monkeypatch.delenv(k, raising=False)
    return monkeypatch


# ---------------------------------------------------------------- 1. 配置
def test_load_config_unconfigured(clean_env):
    cfg = mdb.load_external_mcp_config()
    assert cfg["configured"] is False
    assert cfg["name"] == mdb.DEFAULT_NAME


def test_load_config_from_env(monkeypatch):
    monkeypatch.setenv(mdb.ENV_COMMAND, "npx -y fake-mcp")
    monkeypatch.setenv(mdb.ENV_NAME, "测试源")
    monkeypatch.setenv(mdb.ENV_PREFIX + "API_TOKEN", "secret")
    cfg = mdb.load_external_mcp_config()
    assert cfg["configured"] is True
    assert cfg["command"] == "npx -y fake-mcp"
    assert cfg["name"] == "测试源"
    assert cfg["env"] == {"API_TOKEN": "secret"}


# ---------------------------------------------------------------- 2. 数据源存储
def test_add_source_new(tmp_path):
    r = mdb.add_source("源A", "python server_a.py", data_dir=tmp_path)
    assert r["ok"] and r["action"] == "added"
    state = mdb.load_sources(tmp_path)
    assert state["sources"][0]["name"] == "源A"


def test_add_source_updates_existing(tmp_path):
    mdb.add_source("源A", "cmd1", data_dir=tmp_path)
    r = mdb.add_source("源A", "cmd2", data_dir=tmp_path)
    assert r["ok"] and r["action"] == "updated"
    assert mdb.load_sources(tmp_path)["sources"][0]["command"] == "cmd2"
    assert len(mdb.load_sources(tmp_path)["sources"]) == 1


def test_add_source_validation(tmp_path):
    assert mdb.add_source("", "cmd", data_dir=tmp_path)["ok"] is False
    assert mdb.add_source("名", "", data_dir=tmp_path)["ok"] is False


def test_remove_source(tmp_path):
    mdb.add_source("源A", "cmd1", data_dir=tmp_path)
    assert mdb.remove_source("源A", data_dir=tmp_path)["ok"] is True
    assert mdb.load_sources(tmp_path)["sources"] == []
    r = mdb.remove_source("不存在", data_dir=tmp_path)
    assert r["ok"] is False and "不存在" in r["error"]


def test_list_sources_includes_env(tmp_path, monkeypatch):
    mdb.add_source("源A", "cmd1", data_dir=tmp_path)
    monkeypatch.setenv(mdb.ENV_COMMAND, "env-cmd")
    monkeypatch.setenv(mdb.ENV_NAME, "环境源")
    names = {s["name"]: s["origin"] for s in mdb.list_sources(tmp_path)}
    assert names == {"源A": "config", "环境源": "env"}
    # 同名去重：config 优先
    mdb.add_source("环境源", "cmd-x", data_dir=tmp_path)
    origins = [s["origin"] for s in mdb.list_sources(tmp_path)
               if s["name"] == "环境源"]
    assert origins == ["config"]


def test_load_sources_corrupt_file_resets(tmp_path):
    (tmp_path / mdb.SOURCES_FILE).write_text("{bad json", encoding="utf-8")
    assert mdb.load_sources(tmp_path) == {"sources": [], "updated": ""}


# ---------------------------------------------------------------- 3. 会话协议
def test_session_connect_discovers_tools(fake_popen):
    s = mdb.ExternalMCPSession("fake-cmd", name="t")
    assert s.connect() is True
    assert s.available
    assert {t.name for t in s.tools} == {t["name"] for t in FAKE_TOOLS}


def test_session_connect_init_error(fake_popen):
    fake_popen.scenario = "init_error"
    s = mdb.ExternalMCPSession("fake-cmd", name="t")
    assert s.connect() is False
    assert not s.available


def test_session_call_tool_payload(fake_popen):
    s = mdb.ExternalMCPSession("fake-cmd", name="t")
    s.connect()
    resp = s.call_tool("fund_nav_query", {"fund_code": "001924"})
    assert "error" not in resp
    payload = mdb.extract_payload(resp)
    assert payload["data"][0]["nav"] == 1.234


def test_session_call_tool_reconnect(fake_popen):
    s = mdb.ExternalMCPSession("fake-cmd", name="t")
    s.connect()
    s._process.poll_alive = 1  # 模拟进程死亡
    assert not s.available
    resp = s.call_tool("get_macro_cpi", {})
    assert "error" not in resp  # 自动重连成功
    assert s.available


def test_session_disconnect(fake_popen):
    s = mdb.ExternalMCPSession("fake-cmd", name="t")
    s.connect()
    proc = s._process
    s.disconnect()
    assert proc.terminated
    assert s._process is None and s.tools == []


def test_session_send_when_unavailable():
    s = mdb.ExternalMCPSession("fake-cmd", name="t")
    resp = s._send("tools/list", {})
    assert "error" in resp


# ---------------------------------------------------------------- 4. 缓存
def test_cache_roundtrip():
    c = mdb.QueryCache()
    c.set("k", {"v": 1})
    assert c.get("k") == {"v": 1}
    assert c.get("missing") is None


def test_cache_ttl_expiry():
    c = mdb.QueryCache()
    c.set("k", 1, ttl=-1)  # 立即过期
    assert c.get("k") is None


def test_cache_lru_eviction():
    c = mdb.QueryCache(max_size=3)
    for i in range(5):
        c.set(f"k{i}", i)
    assert c.stats()["size"] == 3


def test_cache_stats_and_clear():
    c = mdb.QueryCache()
    c.set("k", 1)
    c.get("k")
    c.get("nope")
    st = c.stats()
    assert st["hits"] == 1 and st["misses"] == 1 and st["hit_rate"] == 0.5
    c.clear()
    assert c.stats()["size"] == 0 and c.stats()["hits"] == 0


# ---------------------------------------------------------------- 5. 类别路由
def _tools():
    return [mdb.ExternalMCPTool(name=t["name"], description=t["description"],
                                input_schema=t.get("inputSchema", {}))
            for t in FAKE_TOOLS]


def test_match_tools_for_category():
    names = {t.name for t in mdb.match_tools_for_category(_tools(), "nav")}
    assert "fund_nav_query" in names
    assert mdb.match_tools_for_category(_tools(), "unknown_cat") == []


def test_match_macro_index_news():
    names = {t.name for t in mdb.match_tools_for_category(_tools(), "macro")}
    assert "get_macro_cpi" in names
    names = {t.name for t in mdb.match_tools_for_category(_tools(), "index")}
    assert "market_index_quote" in names
    names = {t.name for t in mdb.match_tools_for_category(_tools(), "news")}
    assert "news_search" in names


def test_pick_best_tool_hint():
    t = mdb.pick_best_tool(_tools(), "fund", hint="profile")
    assert t is not None and t.name == "fund_profile"
    assert mdb.pick_best_tool(_tools(), "rating") is None  # 无评级工具


# ---------------------------------------------------------------- 6. 归一化/摄取
def test_extract_payload_content_text_json():
    resp = {"result": {"content": [{"type": "text", "text": '{"a": 1}'}]}}
    assert mdb.extract_payload(resp) == {"a": 1}


def test_extract_payload_plain_text():
    resp = {"result": {"content": [{"type": "text", "text": "纯文本"}]}}
    assert mdb.extract_payload(resp) == "纯文本"


def test_extract_payload_bare():
    assert mdb.extract_payload({"result": {"x": 2}}) == {"x": 2}


def test_normalize_nav_records_aliases():
    recs = mdb.normalize_nav_records(
        {"list": [{"fsrqt": "2026-09-30", "dwjz": "1.5", "ljz": "3.2"}]})
    assert recs == [{"date": "2026-09-30", "nav": 1.5, "acc_nav": 3.2}]


def test_normalize_nav_records_skips_invalid():
    recs = mdb.normalize_nav_records(
        [{"date": "2026-09-30", "nav": "abc"}, {"nav": 1.2}, "junk",
         {"date": "2026-09-29", "nav": 1.1}])
    assert recs == [{"date": "2026-09-29", "nav": 1.1}]


def test_ingest_nav_writes_cache_and_provenance(tmp_path, monkeypatch):
    stored = {}

    class FakeNavCache:
        def store_nav_batch(self, code, records):
            stored["code"] = code
            stored["n"] = len(records)
            return len(records)

    import data_collection.nav_cache as nav_mod
    monkeypatch.setattr(nav_mod, "get_nav_cache", lambda: FakeNavCache())
    r = mdb.ingest_nav("001924", NAV_PAYLOAD, "测试源", data_dir=tmp_path)
    assert r["ok"] and r["stored"] == 2 and stored["code"] == "001924"
    log = json.loads((tmp_path / mdb.INGESTED_FILE).read_text(encoding="utf-8"))
    assert log["entries"][-1]["kind"] == "nav"
    assert log["entries"][-1]["source"] == "测试源"


def test_ingest_nav_no_records(tmp_path):
    r = mdb.ingest_nav("001924", {"foo": "bar"}, "s", data_dir=tmp_path)
    assert r["ok"] is False and r["stored"] == 0


def test_snapshot_ingest_provenance(tmp_path):
    r = mdb.snapshot_ingest("macro", "cpi", {"cpi": 0.4}, "s",
                            data_dir=tmp_path)
    assert r["ok"] and r["bytes"] > 0
    log = json.loads((tmp_path / mdb.INGESTED_FILE).read_text(encoding="utf-8"))
    assert log["entries"][-1]["kind"] == "macro"


def test_ingested_log_capped_at_200(tmp_path):
    for i in range(205):
        mdb.snapshot_ingest("macro", f"k{i}", {"i": i}, "s", data_dir=tmp_path)
    log = json.loads((tmp_path / mdb.INGESTED_FILE).read_text(encoding="utf-8"))
    assert len(log["entries"]) == 200


# ---------------------------------------------------------------- 7. 桥接器
def test_bridge_connect_and_query(fake_popen, tmp_path):
    b = mdb.MCPDataBridge(data_dir=tmp_path)
    r = b.connect("fake", "fake-cmd")
    assert r["ok"] and r["tools"] == len(FAKE_TOOLS)
    q = b.query("nav", {"fund_code": "001924"})
    assert q["ok"] and q["matched_tool"] == "fund_nav_query"
    assert q["payload"]["data"][0]["nav"] == 1.234
    b.disconnect()


def test_bridge_query_unknown_category_tool(fake_popen, tmp_path):
    b = mdb.MCPDataBridge(data_dir=tmp_path)
    b.connect("fake", "fake-cmd")
    q = b.query("rating")
    assert q["ok"] is False and "rating" in q["error"]
    assert "available_tools" in q
    b.disconnect()


def test_bridge_call_tool_cache(fake_popen, tmp_path):
    b = mdb.MCPDataBridge(data_dir=tmp_path)
    b.connect("fake", "fake-cmd")
    r1 = b.call_tool("get_macro_cpi", {})
    r2 = b.call_tool("get_macro_cpi", {})
    assert r1["cached"] is False and r2["cached"] is True
    assert b.cache.stats()["hits"] == 1
    b.disconnect()


def test_bridge_fetch_fund_nav_ingest(fake_popen, tmp_path, monkeypatch):
    class FakeNavCache:
        def store_nav_batch(self, code, records):
            return len(records)

    import data_collection.nav_cache as nav_mod
    monkeypatch.setattr(nav_mod, "get_nav_cache", lambda: FakeNavCache())
    b = mdb.MCPDataBridge(data_dir=tmp_path)
    b.connect("fake", "fake-cmd")
    r = b.fetch_fund_nav("001924")
    assert r["ok"] and r["ingest"]["stored"] == 2
    b.disconnect()


def test_bridge_fetch_fund_nav_bad_code(tmp_path):
    b = mdb.MCPDataBridge(data_dir=tmp_path)
    r = b.fetch_fund_nav("abc")
    assert r["ok"] is False and "不合法" in r["error"]


def test_bridge_connect_unregistered(tmp_path, clean_env):
    b = mdb.MCPDataBridge(data_dir=tmp_path)
    r = b.connect("没注册")
    assert r["ok"] is False


def test_bridge_auto_connect_unconfigured(tmp_path, clean_env):
    b = mdb.MCPDataBridge(data_dir=tmp_path)
    r = b.auto_connect()
    assert r["ok"] is False and r["configured"] is False


def test_bridge_connect_uses_registered_source(fake_popen, tmp_path):
    mdb.add_source("源A", "fake-cmd", data_dir=tmp_path)
    b = mdb.MCPDataBridge(data_dir=tmp_path)
    r = b.connect("源A")
    assert r["ok"] and r["name"] == "源A"
    b.disconnect()


def test_bridge_health_cooldown(tmp_path):
    b = mdb.MCPDataBridge(data_dir=tmp_path)
    for _ in range(3):
        b._mark_health("源A", connected=False, error="fail")
    assert b.in_cooldown("源A") is True
    h = b.health()
    assert isinstance(h["sources"], list) and "cache" in h
    # 成功后清零
    b._mark_health("源A", connected=True, success=True)
    assert b.in_cooldown("源A") is False


def test_bridge_list_tools_no_session(tmp_path, clean_env):
    b = mdb.MCPDataBridge(data_dir=tmp_path)
    r = b.list_tools()
    assert r["ok"] is False


def test_singleton_get_reset(tmp_path):
    b1 = mdb.get_bridge(tmp_path)
    assert mdb.get_bridge(tmp_path) is b1
    mdb.reset_bridge()
    assert mdb.get_bridge(tmp_path) is not b1
    mdb.reset_bridge()


def test_self_check(tmp_path):
    sc = mdb.self_check(tmp_path)
    assert sc["version"] == f"v{skill_version()}" and sc["MCPDataBridge"] == "OK"
    assert sc["env_vars"]["command"] == mdb.ENV_COMMAND


def test_client_info_version():
    # 版本只认 _meta.json 一处真值，代码里不再写死（防版本链漂移）
    assert mdb.ExternalMCPSession.CLIENT_INFO["version"] == skill_version()


# ---------------------------------------------------------------- 8. CLI
def test_cli_check(tmp_path, capsys):
    assert mdb.main(["check"]) == 0
    out = capsys.readouterr().out
    # 版本随 _meta.json 反查，升级版本时不必再改这条断言
    assert f"v{skill_version()}" in out


def test_cli_add_list_remove(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(mdb, "DATA_DIR", tmp_path)
    assert mdb.main(["add", "源A", "fake-cmd"]) == 0
    assert mdb.main(["list"]) == 0
    out = capsys.readouterr().out
    assert "源A" in out
    assert mdb.main(["remove", "源A"]) == 0
    assert mdb.load_sources(tmp_path)["sources"] == []


# ---------------------------------------------------------------- 9. mcp_server
def _require_server():
    import mcp_server
    if not hasattr(mcp_server, "server"):
        pytest.skip("mcp 包未安装，server 对象不可用")
    return mcp_server


def test_mcp_v120_tools_registered():
    mcp_server = _require_server()
    tools = set(mcp_server.server._tool_manager._tools.keys())
    new = {"mcp_source_add", "mcp_source_list", "mcp_source_remove",
           "mcp_source_connect", "mcp_query", "mcp_fetch_fund_nav",
           "get_mcp_data_health"}
    assert new <= tools
    # v12.3: 工具只会增不会减，这里守住"不回退 + 声明数与实际注册数一致"，
    # 精确总数由 tests/test_v122_docs.py 的发布闸对账，避免每次加工具都要改历史用例。
    assert mcp_server.TOOL_COUNT >= 77
    assert len(tools) == mcp_server.TOOL_COUNT


def test_mcp_source_tools_roundtrip(tmp_path, monkeypatch):
    mcp_server = _require_server()
    monkeypatch.setattr(mdb, "DATA_DIR", tmp_path)
    mdb.reset_bridge()  # 单例 data_dir 构造时固化，先重置指向 tmp
    msg = mcp_server.mcp_source_add("源A", "fake-cmd")
    assert "已注册" in msg
    listing = mcp_server.mcp_source_list()
    assert "源A" in listing
    msg = mcp_server.mcp_source_remove("源A")
    assert "已移除" in msg
    msg = mcp_server.mcp_source_remove("源A")
    assert "❌" in msg
    mdb.reset_bridge()


def test_mcp_source_add_validation():
    mcp_server = _require_server()
    assert "❌" in mcp_server.mcp_source_add("", "")


def test_mcp_query_bad_category():
    mcp_server = _require_server()
    assert "❌" in mcp_server.mcp_query("crypto")


def test_mcp_query_bad_json():
    mcp_server = _require_server()
    assert "❌" in mcp_server.mcp_query("nav", arguments_json="{bad")


def test_mcp_fetch_fund_nav_bad_code():
    mcp_server = _require_server()
    assert "❌" in mcp_server.mcp_fetch_fund_nav("12")


def test_mcp_source_connect_unconfigured(clean_env, tmp_path, monkeypatch):
    mcp_server = _require_server()
    monkeypatch.setattr(mdb, "DATA_DIR", tmp_path)
    mdb.reset_bridge()
    msg = mcp_server.mcp_source_connect()
    assert "❌" in msg
    mdb.reset_bridge()


def test_get_mcp_data_health_dict(tmp_path, monkeypatch):
    mcp_server = _require_server()
    monkeypatch.setattr(mdb, "DATA_DIR", tmp_path)
    mdb.reset_bridge()
    h = mcp_server.get_mcp_data_health()
    assert isinstance(h, dict)
    assert "sources" in h and "cache" in h and "self_check" in h
    mdb.reset_bridge()
