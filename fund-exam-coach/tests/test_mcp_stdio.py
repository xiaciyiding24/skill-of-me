# -*- coding: utf-8 -*-
"""MCP stdio 服务的端到端协议测试。

必须在**子进程**里测：进程内直接调 handle_request() 只能证明函数返回了对的
dict，证明不了响应帧真的落到了 stdout。历史上这类 bug 表现为"客户端连上了但
永远收不到回复"，而进程内测试全绿。这里额外断言两件事：

* stdout 的每一行都是合法 JSON 帧（有人往里 print 就会破）；
* 诊断信息只出现在 stderr，且没有 traceback。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "mcp_server.py"


class Server:
    def __init__(self, data_dir: Path):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                   FUNDEXAM_DATA_DIR=str(data_dir))
        self.p = subprocess.Popen([sys.executable, "-X", "utf8", str(SERVER)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, env=env, text=True,
                                  encoding="utf-8", bufsize=1)
        self._n = 0

    def rpc(self, method, params=None, expect_frame=True):
        self._n += 1
        mid = self._n
        msg = {"jsonrpc": "2.0", "id": mid, "method": method}
        if params is not None:
            msg["params"] = params
        self.p.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
        self.p.stdin.flush()
        if not expect_frame:
            return None
        return self.read()

    def read(self):
        line = self.p.stdout.readline()
        assert line, f"子进程没有回帧；stderr=\n{self.p.stderr.read()}"
        return json.loads(line)

    def call(self, tool, arguments=None):
        r = self.rpc("tools/call", {"name": tool, "arguments": arguments or {}})
        assert "error" not in r, r["error"]
        return r["result"]

    def raw(self, text):
        self.p.stdin.write(text + "\n")
        self.p.stdin.flush()

    def close(self):
        self.p.stdin.close()
        return self.p.wait(timeout=30)


@pytest.fixture()
def server():
    d = Path(tempfile.mkdtemp(prefix="fundexam-mcp-"))
    s = Server(d)
    yield s
    import shutil
    code = s.close()
    shutil.rmtree(d, ignore_errors=True)
    assert code == 0, f"退出码 {code}"
    err = s.p.stderr.read()
    assert "Traceback" not in err, err[-800:]


def test_initialize_announces_tools_capability(server):
    r = server.rpc("initialize", {"protocolVersion": "2024-11-05",
                                  "capabilities": {},
                                  "clientInfo": {"name": "pytest"}})
    res = r["result"]
    assert res["serverInfo"]["name"] == "fund-exam-coach"
    assert res["serverInfo"]["version"]
    assert "tools" in res["capabilities"]
    assert server.rpc("notifications/initialized", expect_frame=False) is None


def test_tools_list_every_tool_has_a_usable_schema(server):
    tools = server.rpc("tools/list")["result"]["tools"]
    assert len(tools) >= 15
    names = {t["name"] for t in tools}
    assert {"exam_plan", "exam_today", "exam_quiz", "exam_submit", "exam_report",
            "exam_review", "exam_docs", "exam_kb_export", "exam_status"} <= names
    for t in tools:
        assert t["description"] and len(t["description"]) > 20, t["name"]
        assert t["inputSchema"]["type"] == "object"
        assert set(t["inputSchema"]["required"]) <= set(t["inputSchema"]["properties"])


def test_full_journey_over_stdio(server):
    """排课 → 今日 → 出卷 → 交卷 → 成绩单，全走协议帧。"""
    intro = server.call("exam_intro")
    assert not intro["isError"] and "岗位" in intro["content"][0]["text"]

    plan = server.call("exam_plan", {"role": "sales_public", "start": "2026-10-15",
                                     "exam": "2026-11-28", "minutes": 90,
                                     "days_per_week": 6})
    assert not plan["isError"], plan["content"][0]["text"]
    days = plan["structuredContent"]["data"]["days"]
    assert len(days) > 20
    assert days[0]["date"] == "2026-10-15", "开始日期本身必须是第一个学习日"

    today = server.call("exam_today", {"date": "2026-10-15"})
    assert not today["isError"]
    assert today["structuredContent"]["data"]["tasks"]

    quiz_res = server.call("exam_quiz", {"chapter": "S1-C01", "size": 6})
    data = quiz_res["structuredContent"]["data"]
    aid, paper = data["attempt_id"], data["paper"]
    assert paper["questions"], "卷面必须有题"
    assert "answer_key" not in json.dumps(paper), "出卷帧不能把答案带给模型"

    n = len(paper["questions"])
    sub = server.call("exam_submit", {"attempt_id": aid,
                                      "answers": " ".join(f"{i + 1}=A" for i in range(n)),
                                      "seconds": 600})
    assert not sub["isError"], sub["content"][0]["text"]
    card = sub["structuredContent"]["data"]["card"]
    assert card["total"] == n and card["next_action"]

    rep = server.call("exam_report", {"attempt_id": aid, "fmt": "docx"})
    doc = Path(rep["structuredContent"]["data"]["document"])
    assert doc.is_file() and doc.stat().st_size > 1000
    assert server.call("exam_status")["structuredContent"]["data"]["errorbook"]["total"] >= 0


def test_business_failure_returns_iserror_not_a_crash(server):
    r = server.call("exam_review", {"mode": "retest", "limit": 5})
    assert r["isError"] is True, "空错题本要如实说，不能假装成功"
    assert "错题本" in r["content"][0]["text"]

    missing = server.call("exam_submit", {"answers": "1=A"})
    assert missing["isError"] is True

    bad = server.call("exam_eligibility_check", {"facts": "{不是 JSON"})
    assert bad["isError"] is True


def test_protocol_errors_still_get_frames(server):
    r = server.rpc("tools/call", {"name": "exam_no_such_tool", "arguments": {}})
    assert r["error"]["code"] == -32602
    r2 = server.rpc("resources/list")
    assert r2["error"]["code"] == -32601
    server.raw("这行不是 JSON")
    assert server.read()["error"]["code"] == -32700


def test_stdout_carries_only_frames(server):
    """一次都不读，把全部响应攒着看：混进一行调试就当场露馅。"""
    reqs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2024-11-05", "capabilities": {}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "exam_content_check", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
         "params": {"name": "exam_data_location", "arguments": {}}},
        {"jsonrpc": "2.0", "method": "notifications/cancelled",
         "params": {"requestId": "3", "reason": ""}},
    ]
    for m in reqs:
        server.p.stdin.write(json.dumps(m, ensure_ascii=False) + "\n")
    server.p.stdin.flush()
    server.p.stdin.close()
    out = server.p.stdout.read()
    server.p.wait(timeout=30)
    lines = [l for l in out.splitlines() if l.strip()]
    assert len(lines) == 4, f"6 条消息应有 4 帧（2 条通知不回帧），实到 {len(lines)} 行"
    frames = [json.loads(l) for l in lines]          # 任何一行不是 JSON 就是协议事故
    assert [f.get("id") for f in frames] == [1, 2, 3, 4]
    assert frames[2]["result"]["structuredContent"]["data"]["chapters"] == 35
