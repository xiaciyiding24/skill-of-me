# -*- coding: utf-8 -*-
"""MCP stdio 服务测试：子进程端到端（协议帧真进真出）+ 进程内单元。

子进程测试是硬要求：只测进程内 handle_message 会漏掉协议帧发不出去、
stdout 被日志污染一类的致命问题。
"""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT / "bazi", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import mcp_server as M  # noqa: E402


def _frame(obj):
    return json.dumps(obj, ensure_ascii=False)


class TestMcpSubprocess(unittest.TestCase):
    """真子进程 + 真 stdio：工具调用走完整协议链路。"""

    def _run(self, frames):
        env = {k: v for k, v in os.environ.items()
               if k not in ("PYTHONHOME", "PYTHONPATH", "PYTHONEXECUTABLE")}
        env.update({"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"})
        proc = subprocess.run(
            [os.environ.get("BAZI_TEST_PYTHON", sys.executable),
             str(ROOT / "scripts" / "mcp_server.py")],
            input="\n".join(frames) + "\n", capture_output=True, text=True,
            encoding="utf-8", timeout=180, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc

    def test_stdio_end_to_end(self):
        frames = [
            _frame({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2024-11-05",
                               "capabilities": {},
                               "clientInfo": {"name": "bazi-test", "version": "1"}}}),
            _frame({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            _frame({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
            _frame({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                    "params": {"name": "paipan",
                               "arguments": {"gender": "male",
                                             "birth": "1990-08-15 07:30",
                                             "city": "济南"}}}),
            _frame({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                    "params": {"name": "selfcheck", "arguments": {}}}),
        ]
        proc = self._run(frames)

        # stdout 必须是纯协议帧：逐行 JSON，4 个响应（通知不回复）
        out_lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        self.assertEqual(len(out_lines), 4, proc.stdout)
        responses = [json.loads(ln) for ln in out_lines]
        self.assertEqual([r["id"] for r in responses], [1, 2, 3, 4])

        # initialize
        init = responses[0]["result"]
        self.assertEqual(init["serverInfo"]["name"], "bazi-master")
        self.assertEqual(init["serverInfo"]["version"], M.SERVER_VERSION)
        self.assertIn("tools", init["capabilities"])

        # tools/list：工具齐全且 schema 完整
        tools = responses[1]["result"]["tools"]
        names = [t["name"] for t in tools]
        self.assertEqual(len(tools), 12)
        for expect in ("paipan", "fuzzy_paipan", "dayun", "liunian",
                       "forecast", "key_years", "zodiac_compat", "residence",
                       "fengshui", "explain_term", "references", "selfcheck"):
            self.assertIn(expect, names)
        for t in tools:
            self.assertIn("inputSchema", t)
            self.assertIn("description", t)

        # paipan：端到端排盘结果与引擎锚点一致
        paipan = responses[2]["result"]
        self.assertFalse(paipan["isError"])
        payload = json.loads(paipan["content"][0]["text"])
        self.assertEqual([p["gz"] for p in payload["chart"]["pillars"]],
                         ["庚午", "甲申", "壬子", "甲辰"])
        self.assertEqual(payload["chart"]["day_master"], "壬")
        self.assertEqual(payload["analysis"]["strength"]["label"], "身强")
        self.assertEqual(payload["analysis"]["yongshen"]["use"], "木")

        # selfcheck
        check = json.loads(responses[3]["result"]["content"][0]["text"])
        self.assertTrue(check["ok"])
        self.assertEqual(check["version"], M.SERVER_VERSION)

        # 启动日志只允许出现在 stderr
        self.assertIn("启动", proc.stderr)
        self.assertNotIn("启动", proc.stdout)

    def test_tool_error_is_isError_not_crash(self):
        frames = [
            _frame({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": "paipan",
                               "arguments": {"gender": "male", "birth": ""}}}),
            _frame({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                    "params": {"name": "paipan",
                               "arguments": {"gender": "male",
                                             "birth": "1990-08-15"}}}),
            _frame({"jsonrpc": "2.0", "id": 3, "method": "tools/list"}),
        ]
        proc = self._run(frames)
        responses = [json.loads(ln) for ln in proc.stdout.splitlines()
                     if ln.strip()]
        self.assertEqual(len(responses), 3)
        self.assertTrue(responses[0]["result"]["isError"])
        self.assertIn("birth", responses[0]["result"]["content"][0]["text"])
        # 缺时辰：提示改用模糊推演工具
        self.assertTrue(responses[1]["result"]["isError"])
        self.assertIn("fuzzy_paipan", responses[1]["result"]["content"][0]["text"])
        # 服务未中断
        self.assertEqual(len(responses[2]["result"]["tools"]), 12)


class TestMcpInProcess(unittest.TestCase):
    def test_handshake_and_dispatch(self):
        r = M.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(r["result"]["protocolVersion"], "2024-11-05")
        self.assertIsNone(M.handle_message(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertEqual(
            M.handle_message({"jsonrpc": "2.0", "id": 2,
                              "method": "ping"})["result"], {})
        r = M.handle_message({"jsonrpc": "2.0", "id": 3,
                              "method": "tools/list"})
        self.assertEqual(len(r["result"]["tools"]), 12)
        r = M.handle_message({"jsonrpc": "2.0", "id": 4, "method": "nope"})
        self.assertEqual(r["error"]["code"], -32601)

    def test_unknown_tool_and_bad_args(self):
        with self.assertRaises(ValueError):
            M.call_tool("no_such_tool", {})
        with self.assertRaises(ValueError):
            M.call_tool("paipan", {"birth": "1990-08-15 07:30",
                                   "gender": "x"})
        with self.assertRaises(ValueError):
            M.call_tool("fengshui", {"birth": "1990-08-15 07:30",
                                     "gender": "male", "sitting": ""})

    def test_tools_return_json_text(self):
        text = M.call_tool("liunian", {"birth": "1990-08-15 07:30",
                                       "gender": "male", "city": "济南",
                                       "year": 2026})
        payload = json.loads(text)
        self.assertEqual(payload["year"], 2026)
        self.assertEqual(len(payload["months"]), 12)

        text = M.call_tool("explain_term", {"term": "用神"})
        self.assertIn("用神", text)
        self.assertEqual(M.call_tool("explain_term", {"term": "不存在词"}),
                         M.call_tool("explain_term", {"term": "不存在词"}))
        self.assertIn("未收录", M.call_tool("explain_term", {"term": "不存在词"}))

        text = M.call_tool("zodiac_compat", {"birth": "1990-08-15 07:30",
                                             "gender": "male",
                                             "zodiacs": "羊,鼠"})
        payload = json.loads(text)
        self.assertEqual(len(payload["check"]["items"]), 2)

        text = M.call_tool("references", {})
        self.assertIn("design.md", text)


if __name__ == "__main__":
    unittest.main()