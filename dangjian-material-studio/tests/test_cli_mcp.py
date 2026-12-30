# -*- coding: utf-8 -*-
"""CLI 与 MCP Server 是同一扇门：命令清单、参数、返回契约必须两边一致。

文件末尾那两个 stdio 测试不是可选项。进程内直接调 handle_request 测不出
"协议帧根本发不出去"这一类致命 bug（stdout 在导入期被改道、编码走到 GBK、
库里一句 print 打断 JSON 流），必须真的起一个子进程、按管道喂帧才算数。
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import cli
import mcp_server

ROOT = Path(cli.__file__).resolve().parent

CLEAN_TERMS = "要增强政治意识、大局意识、核心意识、看齐意识，坚决维护党中央权威。"


# ------------------------------------------------------------------ 清单对齐
def test_command_lists_agree_on_both_sides():
    assert set(cli.COMMANDS) == set(mcp_server.PARAMS) == set(mcp_server.USAGE), \
        "加命令时必须三处一起加，少一处就是 CLI 能跑、工具里看不见"
    assert len(cli.COMMANDS) >= 20


def test_required_keys_are_declared_in_params():
    for command, keys in mcp_server.REQUIRED.items():
        for k in keys:
            assert k in mcp_server.PARAMS[command], f"{command} 的 required 键 {k} 没在 PARAMS 里"


def test_tool_names_are_valid_and_round_trip():
    names = [t["name"] for t in mcp_server.tool_specs()]
    assert len(names) == len(set(names)) == len(mcp_server.PARAMS)
    for n in names:
        assert n.replace("_", "").isalnum() and n == n.lower()
        assert mcp_server._command(n) in cli.COMMANDS, "工具名要能反查回命令"


def test_every_tool_advertises_the_output_controls():
    for spec in mcp_server.tool_specs():
        props = spec["inputSchema"]["properties"]
        assert "out" in props, f"{spec['name']} 没声明 out，结果太大时客户端没有拿全量的通道"
        assert spec["description"] and len(spec["description"]) > 8
        for key, decl in props.items():
            assert "type" in decl, f"{spec['name']}.{key} 缺 type，客户端没法校验"


_PARAM_USE = re.compile(r"""params\.get\(\s*["'](\w+)["']|_need\(params,\s*["'](\w+)["']""")


def test_params_match_what_the_commands_read():
    """命令实现读到的键必须在 MCP 参数表里声明。

    漏声明的后果不是报错而是工具侧被当成"参数不属于"拒掉，客户端根本没法用那个口子。
    """
    import inspect
    for command, (fn, _help_text) in cli.COMMANDS.items():
        used = {a or b for a, b in _PARAM_USE.findall(inspect.getsource(fn))}
        missing = used - set(mcp_server.PARAMS[command]) - {"out", "raw"}
        assert not missing, f"{command} 读了 {sorted(missing)} 却没在 PARAMS 里声明"


# ------------------------------------------------------------------ _call 校验
def test_unknown_tool_lists_what_exists():
    got = mcp_server._call("no_such_tool", {})
    assert not got["ok"] and "未知工具" in got["error"]
    assert "collect" in got["tools"] and "render" in got["tools"]


def test_stray_param_is_rejected_not_ignored(monkeypatch):
    seen = {}

    def fake(command, params=None):
        seen["args"] = params
        return {"ok": True}

    monkeypatch.setattr(mcp_server.cli, "run", fake)
    got = mcp_server._call("search", {"query": "党纪", "limt": 5})
    assert not got["ok"] and "limt" in str(got["error"])
    assert "query" in got["accepted"] and "out" in got["accepted"]
    assert "args" not in seen, "参数名写错时不该把命令真的跑起来"


def test_none_values_are_dropped_and_defaults_filled(monkeypatch):
    seen = {}

    def fake(command, params=None):
        seen.update({"command": command, "args": params})
        return {"ok": True}

    monkeypatch.setattr(mcp_server.cli, "run", fake)
    mcp_server._call("search", {"query": "党纪", "limit": None, "category": ""})
    assert "limit" not in seen["args"], "显式 null 不该传下去覆盖命令里的默认值"
    assert seen["args"]["category"] == ""
    mcp_server._call("render", {"topic": "党纪学习教育"})
    assert seen["args"]["formats"] == ["pptx", "docx", "pdf", "html"], "render 不给格式要有默认"


@pytest.mark.parametrize(("command", "args", "key", "want"), [
    ("search", {"query": "党纪", "limit": "12"}, "limit", 12),
    ("search", {"query": "党纪", "limit": 12}, "limit", 12),
    ("search", {"query": "党纪", "need_fulltext": "yes"}, "need_fulltext", True),
    ("search", {"query": "党纪", "need_fulltext": "false"}, "need_fulltext", False),
    ("search", {"query": "党纪", "site_ids": "people,12371"}, "site_ids", ["people", "12371"]),
    ("render", {"formats": "pptx、docx"}, "formats", ["pptx", "docx"]),
    ("search", {"query": "党纪", "source_id": 2026}, "source_id", "2026"),
    ("calendar", {"months": "7,8"}, "months", [7, 8]),
])
def test_argument_types_are_normalized(monkeypatch, command, args, key, want):
    seen = {}
    monkeypatch.setattr(mcp_server.cli, "run",
                        lambda c, p=None: seen.update({"args": p}) or {"ok": True})
    got = mcp_server._call(command, args)
    assert got["ok"], got
    assert seen["args"][key] == want, "模型把数字写成字符串很常见，不归一错误会报到别处去"


def test_bad_integer_and_enum_are_rejected_before_running(monkeypatch):
    ran = []
    monkeypatch.setattr(mcp_server.cli, "run",
                        lambda c, p=None: ran.append(c) or {"ok": True})
    got = mcp_server._call("search", {"query": "党纪", "limit": "很多"})
    assert not got["ok"] and "不是整数" in got["error"] and not ran
    got = mcp_server._call("export", {"fmt": "md"})
    assert not got["ok"] and "只支持" in got["error"], "导出格式写错不能悄悄当成 json"
    got = mcp_server._call("kb", {"action": "delete"})
    assert not got["ok"] and "status|search|ingest|moc" in got["error"]


def test_out_writes_full_payload_and_returns_summary(monkeypatch, tmp_path):
    monkeypatch.setattr(mcp_server.cli, "run",
                        lambda c, p=None: {"ok": True, "long": "字" * 5000})
    dst = tmp_path / "全量.json"
    got = mcp_server._call("search", {"query": "党纪", "out": str(dst)})
    assert got["ok"] and Path(got["written"]).is_file()
    body = dst.read_text(encoding="utf-8")
    assert "…(共" not in body and len(body) > 4000, "out 就是截断提示里承诺的全量通道"
    assert "字字字" not in json.dumps(got, ensure_ascii=False), "返回值只留摘要，别把大结果再塞回上下文"
    assert got["bytes"] == len(body.encode("utf-8"))


def test_out_reports_the_commands_own_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(mcp_server.cli, "run",
                        lambda c, p=None: {"ok": False, "error": "库里没有命中"})
    dst = tmp_path / "失败.json"
    got = mcp_server._call("search", {"query": "x", "out": str(dst)})
    assert not got["ok"], "写文件成功不代表命令成功，两者不能混成一个 ok"
    assert got["error"] == "库里没有命中", "全量进了文件，失败原因也得跟着摘要回来"
    assert "库里没有命中" in dst.read_text(encoding="utf-8")


# ------------------------------------------------------------------ cli.run 契约
def test_run_always_returns_a_dict_with_ok():
    got = cli.run("没有这个命令")
    assert isinstance(got, dict) and not got["ok"] and "未知命令" in got["error"]
    assert "collect" in got["commands"] and got["commands"]["collect"]


def test_run_turns_fail_into_error_without_stack():
    got = cli.run("search", {})
    assert not got["ok"] and got["error"] == "缺少必填参数 --query"
    assert "traceback" not in str(got)


def test_run_captures_module_prints_into_log(monkeypatch):
    def noisy(params):
        print("正在抓取……")
        return {"ok": True, "n": 1}

    monkeypatch.setitem(cli.COMMANDS, "status", (noisy, "x"))
    got = cli.run("status", {})
    assert got["ok"] and got["log"] == "正在抓取……", "库里的进度输出要收进 log，不能混进 stdout"


def test_run_normalizes_a_non_dict_return(monkeypatch):
    monkeypatch.setitem(cli.COMMANDS, "status", (lambda params: ["a", "b"], "x"))
    got = cli.run("status", {})
    assert got["ok"] and got["result"] == ["a", "b"], "返回值不是 dict 时也不能在 try 外面炸"


def test_run_reports_where_an_unexpected_error_came_from(monkeypatch):
    def boom(params):
        raise RuntimeError("炸了")

    monkeypatch.setitem(cli.COMMANDS, "status", (boom, "x"))
    got = cli.run("status", {})
    assert not got["ok"] and "RuntimeError: 炸了" in got["error"]


# ------------------------------------------------------------------ 真实命令（全部离线）
def test_status_command_is_offline_and_tells_the_truth():
    got = cli.run("status")
    assert got["ok"]
    assert set(got) >= {"library", "knowledge", "sites", "local_kb", "tencent_meet", "engines"}
    assert got["engines"]["pdf"]["any_pdf"] in (True, False)
    assert isinstance(got["local_kb"], list) and len(got["local_kb"]) == 4
    assert got["knowledge"]["files"], "内置知识包是空的话，后面所有数字都没出处"


def test_search_and_items_need_the_library_but_never_crash():
    assert cli.run("search", {"query": "党纪学习教育"})["ok"]
    assert cli.run("items", {"limit": 5})["ok"]
    got = cli.run("get", {"id": "不存在"})
    assert not got["ok"] or not got.get("item"), "取不到条目不该报成成功"


def test_knowledge_command_serves_the_builtin_pack():
    got = cli.run("knowledge", {"kind": "timeline", "limit": 5})
    assert got["ok"] and len(got["events"]) == 5
    assert got["events"][0]["date"] <= got["events"][-1]["date"]
    got = cli.run("knowledge", {"kind": "month_plan", "year": 2026, "month": 7})
    assert got["ok"] and got["plan"]["anniversaries"]
    bad = cli.run("knowledge", {"kind": "no_such_kind"})
    assert not bad["ok"]


def test_terms_command_separates_ran_from_clean():
    got = cli.run("terms", {"text": CLEAN_TERMS})
    assert got["ok"], "检查跑成功了就该 ok:true，文本干不干净看 clean"
    dirty = cli.run("terms", {"text": "要增强核心意识、政治意识、大局意识、看齐意识"})
    assert dirty["ok"] and not dirty["clean"], "语序错误要被拦下来"
    assert dirty["check"]["issues"]
    assert cli.run("terms", {})["error"] == "需要 --text 或 --file"
    assert not cli.run("terms", {"file": "D:/没有这个文件.txt"})["ok"]


def test_export_rejects_formats_it_cannot_write(tmp_path):
    got = cli.run("export", {"fmt": "md"})
    assert not got["ok"] and "json|jsonl|csv" in got["error"]
    for fmt in ("json", "jsonl", "csv"):
        r = cli.run("export", {"fmt": fmt})
        assert r["ok"] and Path(r["path"]).is_file() and r["fmt"] == fmt, fmt


def test_meetings_unconfigured_is_a_state_not_a_failure():
    got = cli.run("meetings", {})
    assert got["ok"] and got["configured"] is False and got["meetings"] == []
    assert "TENCENT_MEETING_SECRET_ID" in got["how"]
    assert "手工录入" in got["hint"]
    assert cli.run("minutes", {"list": True})["configured"] is False


def test_kb_moc_without_obsidian_says_why():
    got = cli.run("kb", {"action": "moc"})
    assert not got["ok"] and "Obsidian" in got["error"], \
        "没配仓库时不能返回一份空索引，那看起来像仓库里真的没东西"
    assert cli.run("kb", {"action": "nope"})["ok"] is False
    st = cli.run("kb", {"action": "status"})
    assert st["ok"] and len(st["local_kb"]) == 4


def test_calendar_and_note_and_essay_run_offline():
    cal = cli.run("calendar", {"year": 2026, "months": [7], "no_render": True})
    assert cal["ok"] and cal["year"] == 2026 and cal["entries"]
    assert any("105" in str(e.get("name")) or e.get("date") == "2026-07-01"
               for e in cal["entries"])
    note = cli.run("note", {"topic": "党纪学习教育", "no_render": True})
    assert note["ok"] and note["gaps"], "笔记里体会部分不代写，必须留 gap 提醒本人补"
    essay = cli.run("essay", {"topic": "严明党的纪律", "no_render": True})
    assert essay["ok"] and essay["sections"]


def test_render_without_any_artifact_is_a_failure_with_a_reason():
    got = cli.run("render", {"topic": "党纪学习教育", "formats": ["不存在"], "with_videos": False})
    assert not got["ok"] and got["error"], "一个成品都没出来时必须有顶层 error，不能只有一堆 errors"


def test_outline_lifecycle_round_trips_through_records(tmp_path):
    o = cli.run("outline", {"topic": "党纪学习教育", "with_videos": False, "max_items": 3})
    assert o["ok"], o
    rid = o["id"]
    assert cli.run("outline-load", {"outline_id": rid})["ok"]
    assert rid in [x["id"] for x in cli.run("outlines", {})["outlines"]]
    bad = cli.run("outline-load", {"outline_id": "查无此id"})
    assert not bad["ok"] and "outlines" in bad["error"]
    assert not cli.run("outline-load", {})["ok"], "required 的键在代码里也得真必填"
    plan = cli.run("plan", {"outline_id": rid})
    assert plan["ok"] and plan["slides"]["with_image"] >= 0


# ------------------------------------------------------------------ parse_args / emit / main
def test_parse_args_accepts_both_forms_and_snake_cases_keys():
    cmd, p = cli.parse_args(["search", "--query", "党纪", "--need-fulltext", "1", "--limit=8"])
    assert cmd == "search"
    assert p == {"query": "党纪", "need_fulltext": True, "limit": 8}
    _c, p2 = cli.parse_args(["search", "--query", "党纪"])
    assert p2["query"] == "党纪"
    assert cli.parse_args(["search", "--query"])[1]["query"] is True, "孤零零的 --key 当开关"


def test_parse_args_coerces_lists_numbers_and_booleans():
    for key, given, want in [("months", "7,8", [7, 8]),
                             ("months", "7，8、9", [7, 8, 9]),
                             ("months", "7,8,九月", [7, 8]),
                             ("formats", "pptx,docx", ["pptx", "docx"]),
                             ("formats", '["pptx","docx"]', ["pptx", "docx"]),
                             ("backends", "obsidian, dify", ["obsidian", "dify"]),
                             ("limit", "3.5", 3.5)]:
        _c, p = cli.parse_args(["x", "--" + key, given])
        assert p[key] == want, (key, given)
    _c, p = cli.parse_args(["x", "--topic", "none"])
    assert p["topic"] is None


def test_parse_args_refuses_garbage():
    with pytest.raises(cli.Fail):
        cli.parse_args(["search", "党纪"])
    with pytest.raises(cli.Fail):
        cli.parse_args(["--help"])
    with pytest.raises(cli.Fail):
        cli.parse_args([])
    assert cli.parse_args(["--commands"])[0] == "--commands"


def test_emit_clips_and_marks_truncation():
    text = cli.emit({"items": [{"t": "x" * 400}] * 30})
    got = json.loads(text)
    assert "…(共400字)" in got["items"][0]["t"]
    assert any("还有" in str(i) for i in got["items"]), "截断必须留下痕迹，不能让残缺看起来像全貌"
    assert "未列出" in text
    full = cli.emit({"items": [1] * 30}, clip_output=False)
    assert len(json.loads(full)["items"]) == 30


def test_emit_to_file_returns_a_summary(tmp_path):
    dst = tmp_path / "o.json"
    got = cli.emit({"ok": True, "big": "字" * 9999}, out_file=str(dst))
    assert got["ok"] and Path(got["written"]).is_file() and got["bytes"] > 100
    assert "…(共" not in dst.read_text(encoding="utf-8"), "写进文件的必须是全量，out 是唯一的拿全量通道"
    assert "字字字" not in json.dumps(got, ensure_ascii=False), "返回值只留摘要，别把大结果原路塞回去"


def test_main_exit_codes_tell_scripts_apart(capsys, tmp_path):
    assert cli.main(["status"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    assert cli.main(["search"]) == 1, "失败要用退出码说话，否则脚本会把错误 JSON 当成功"
    assert json.loads(capsys.readouterr().out)["ok"] is False
    dst = tmp_path / "out.json"
    assert cli.main(["status", "--out", str(dst)]) == 0
    assert "written" in capsys.readouterr().out and dst.is_file()
    capsys.readouterr()
    assert cli.main(["--commands"]) == 0
    listing = capsys.readouterr().out
    assert "collect" in listing and "render" in listing and "kb" in listing
    assert cli.main(["--looks-like-a-flag"]) == 2


# ------------------------------------------------------------------ 协议帧（进程内）
def test_initialize_describes_the_server():
    r = mcp_server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    res = r["result"]
    assert r["id"] == 1 and res["protocolVersion"]
    assert res["serverInfo"]["name"] == "dangjian-material-studio"
    assert "禁止凭记忆补" in res["instructions"], "反编造约束要在握手时就告诉客户端"
    assert res["capabilities"]["tools"]


def test_notifications_get_no_reply_and_unknown_methods_do():
    assert mcp_server.handle_request({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert mcp_server.handle_request({"jsonrpc": "2.0", "method": "prompts/list"}) is None
    r = mcp_server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "resources/list"})
    assert r["error"]["code"] == -32601
    assert mcp_server.handle_request("字符串不是帧")["error"]["code"] == -32600
    assert mcp_server.handle_request({"jsonrpc": "2.0", "id": 3, "method": "ping"})["result"] == {}


def test_tools_list_payload_shape():
    r = mcp_server.handle_request({"jsonrpc": "2.0", "id": 4, "method": "tools/list"})
    tools = r["result"]["tools"]
    assert len(tools) == len(mcp_server.PARAMS)
    for t in tools:
        assert t["inputSchema"]["additionalProperties"] is False


def test_tools_call_wraps_result_as_text_and_flags_errors():
    r = mcp_server.handle_request({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                                   "params": {"name": "knowledge",
                                              "arguments": {"kind": "periods"}}})
    body = json.loads(r["result"]["content"][0]["text"])
    assert body["ok"] and body["periods"] and not r["result"]["isError"]
    bad = mcp_server.handle_request({"jsonrpc": "2.0", "id": 6, "method": "tools/call",
                                     "params": {"name": "search", "arguments": {}}})
    assert bad["result"]["isError"], "命令失败要让客户端看见 isError"
    assert json.loads(bad["result"]["content"][0]["text"])["ok"] is False


def test_tools_call_keeps_server_alive_when_the_command_explodes(monkeypatch):
    def boom(command, params=None):
        raise KeyError("内部字典没了")

    monkeypatch.setattr(mcp_server.cli, "run", boom)
    r = mcp_server.handle_request({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                                   "params": {"name": "status"}})
    assert r["result"]["isError"]
    assert "KeyError" in json.loads(r["result"]["content"][0]["text"])["error"]


def test_serve_handles_a_bad_line_and_keeps_reading():
    class _Out:
        def __init__(self):
            self.chunks = []

        def write(self, s):
            self.chunks.append(s)

        def flush(self):
            pass

    out = _Out()
    mcp_server.serve(stdin=['{"坏帧', json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}), "\n"],
                    stdout=out)
    text = "".join(out.chunks)
    frames = [json.loads(l) for l in text.strip().split("\n")]
    assert frames[0]["error"]["code"] == -32700 and frames[0]["id"] is None
    assert frames[1]["result"] == {}


# ------------------------------------------------------------------ 真子进程端到端
def _spawn_env(tmp_path):
    env = dict(os.environ)
    env["DANGJIAN_DATA_DIR"] = str(tmp_path / "data")
    for k in ("DIFY_BASE_URL", "DIFY_API_KEY", "DIFY_DATASET_IDS", "OBSIDIAN_VAULT",
              "IMA_EXPORT_DIR", "TENCENT_MEETING_SECRET_ID", "TENCENT_MEETING_SECRET_KEY",
              "TENCENT_MEETING_APP_ID", "TENCENT_MEETING_SDK_ID", "TENCENT_MEETING_USER_ID",
              "TENCENT_MEETING_BASE_URL", "DANGJIAN_NO_CLIP", "DANGJIAN_TEST_PDF"):
        env.pop(k, None)
    return env


def _run_py(args, tmp_path, stdin_bytes=None):
    proc = subprocess.Popen([sys.executable, "-X", "utf8", *args], cwd=str(ROOT),
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=_spawn_env(tmp_path))
    out, err = proc.communicate(stdin_bytes, timeout=180)
    return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def test_stdio_server_answers_over_real_pipes(tmp_path):
    frames = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "status", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
         "params": {"name": "knowledge", "arguments": {"kind": "timeline", "limit": 3}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
         "params": {"name": "terms", "arguments": {"text": "要增强核心意识、政治意识、大局意识、看齐意识"}}},
        {"jsonrpc": "2.0", "id": 6, "method": "shutdown"},
    ]
    payload = ("\n".join(json.dumps(f, ensure_ascii=False) for f in frames) + "\n").encode("utf-8")
    code, out, err = _run_py(["mcp_server.py"], tmp_path, payload)
    assert code == 0, f"服务端退出码 {code}；stderr={err[-800:]}"
    lines = [l for l in out.splitlines() if l.strip()]
    assert len(lines) == 6, f"6 个带 id 的请求应有 6 帧，收到 {len(lines)} 帧：{lines[:3]}"
    parsed = []
    for line in lines:
        assert line.lstrip().startswith("{"), f"stdout 混进了非 JSON 内容：{line[:120]!r}"
        parsed.append(json.loads(line))
    assert [p["id"] for p in parsed] == [1, 2, 3, 4, 5, 6], "通知不该有回帧，顺序也不能乱"
    assert parsed[0]["result"]["serverInfo"]["name"] == "dangjian-material-studio"
    tools = parsed[1]["result"]["tools"]
    assert {t["name"] for t in tools} >= {"collect", "outline", "render", "kb", "calendar"}
    status = json.loads(parsed[2]["result"]["content"][0]["text"])
    assert status["ok"] and status["library"]["items"] == 0
    events = json.loads(parsed[3]["result"]["content"][0]["text"])
    assert len(events["events"]) == 3
    assert parsed[4]["result"]["isError"] is False
    terms = json.loads(parsed[4]["result"]["content"][0]["text"])
    assert terms["ok"] and not terms["clean"], "语序错误要跨进程照样报出来"
    assert parsed[5]["result"] == {}
    for p in parsed[2:5]:
        block = p["result"]["content"][0]
        assert block["type"] == "text" and json.loads(block["text"])["ok"], block


def test_stdio_server_stdout_is_utf8_not_console_codepage(tmp_path):
    """Windows 控制台默认 GBK：帧若按 str 写出去，中文一进去就整条流断掉。"""
    payload = (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": "knowledge",
                                      "arguments": {"kind": "periods"}}}, ensure_ascii=False)
               + "\n").encode("utf-8")
    code, out, err = _run_py(["mcp_server.py"], tmp_path, payload)
    assert code == 0, err[-800:]
    line = out.strip().splitlines()[0]
    body = json.loads(line)["result"]["content"][0]["text"]
    assert "新民主主义革命时期" in body, f"中文被写坏了：{body[:200]}"
    assert "锟" not in body and "\ufffd" not in out, "出现乱码说明帧按 GBK 出去了，客户端会当成坏帧"


def test_cli_subprocess_status_is_one_json_document(tmp_path):
    code, out, err = _run_py(["cli.py", "status"], tmp_path)
    assert code == 0, err[-800:]
    got = json.loads(out)
    assert got["ok"] and got["library"]["items"] == 0
    assert got["engines"]["pptx"] in (True, False)


def test_cli_subprocess_failure_exits_nonzero(tmp_path):
    code, out, err = _run_py(["cli.py", "search"], tmp_path)
    assert code == 1, "缺参数必须让退出码说话"
    assert json.loads(out)["error"] == "缺少必填参数 --query"


def test_cli_subprocess_writes_records_and_outputs_under_the_data_dir(tmp_path):
    data = tmp_path / "data"
    code, out, _err = _run_py(["cli.py", "calendar", "--year", "2026", "--months", "7",
                               "--fmt", "both", "--no-render"], tmp_path)
    assert code == 0, out[:400]
    got = json.loads(out)
    assert got["ok"] and got["year"] == 2026
    assert (data / "library" / "records").is_dir() or (data / "records").is_dir()
    assert list(data.glob("**/*.json")), "日历要真的落盘，不能只在 stdout 里存在过"

    code, out, _e = _run_py(["cli.py", "note", "--topic", "党纪学习教育",
                             "--fmt", "md"], tmp_path)
    assert code == 0, out[:400]
    got = json.loads(out)
    assert got["ok"] and Path(got["rendered"]["path"]).is_file()
    assert str(data) in got["rendered"]["path"], "产物必须落在 DANGJIAN_DATA_DIR 下，不能写进技能目录"


def test_cli_subprocess_does_not_hit_the_network_by_accident(tmp_path, monkeypatch):
    """--no-render / with_videos=False 之外，还要确认默认路径里没人偷偷联网。"""
    code, out, _err = _run_py(["cli.py", "outline", "--topic", "党纪学习教育",
                               "--with-videos", "0", "--max-items", "2"], tmp_path)
    assert code == 0, out[:500]
    got = json.loads(out)
    assert got["ok"] and got["sections"]
    code, out, _e = _run_py(["cli.py", "search", "--query", "党纪"], tmp_path)
    assert code == 0 and json.loads(out)["library"] == []


# ---------------------------------------------------------------- 配图修复

def test_maintain_can_report_lost_images_without_downloading():
    """清过 data/images 或换了机器：条目里的配图路径会指向空气，得有一条命令能修。

    dry_run 必须不联网——修复动作要人明确点头才开始下载。
    """
    assert "repair-images" in mcp_server.PARAMS["maintain"]["action"]["enum"]
    assert "dry_run" in mcp_server.PARAMS["maintain"], "CLI 读的键得在 MCP 参数表里声明"
    r = cli.run("maintain", {"action": "repair-images", "dry_run": 1})
    assert r["ok"] and r["dry_run"] is True
    assert set(r) >= {"broken_refs", "repairable"}


# --------------------------------------------------------------- 打包与清理
# clean.py / build_package.py 决定"发出去的那一份"长什么样：包少文件要等用户装完才发现，
# clean 误删素材库配图则表现为课件报缺图。这类 bug 只能在契约测试里锁住。

def test_clean_scope_keeps_library_photos_and_drops_scratch(tmp_path, monkeypatch):
    import clean
    data = tmp_path / "data"
    (data / "images" / "abc").mkdir(parents=True)
    (data / "images" / "abc" / "01.png").write_bytes(b"png")
    (data / "library" / "items").mkdir(parents=True)
    (data / "library" / "items" / "a.json").write_text("{}", encoding="utf-8")
    (data / "outputs").mkdir(parents=True)
    (data / "outputs" / "deck.pptx").write_bytes(b"PK")
    (tmp_path / "core" / "__pycache__").mkdir(parents=True)
    (tmp_path / "core" / "__pycache__" / "m.pyc").write_bytes(b"x")
    monkeypatch.setattr(clean, "ROOT", tmp_path)
    monkeypatch.setattr(clean, "DATA", data)

    files, _dirs = clean.junk(False)
    names = {p.relative_to(tmp_path).as_posix() for p in files}
    assert names == {"data/outputs/deck.pptx", "core/__pycache__/m.pyc"}
    assert any(p.name == "01.png" for p in clean.junk(True)[0]), "--library 才连配图一起删"
    assert clean.main([]) == 0, "清完只剩素材库的图不算脏，曾把这棵树判成残留二进制返回 1"
    assert (data / "images" / "abc" / "01.png").is_file()


def test_orphan_images_reports_photos_that_vanished(tmp_path, monkeypatch):
    import clean
    items = tmp_path / "data" / "library" / "items"
    items.mkdir(parents=True)
    photo = tmp_path / "data" / "images" / "abc" / "01.png"
    payload = json.dumps({"images_local": [{"local": str(photo)}]})
    (items / "a.json").write_text(payload, encoding="utf-8")
    monkeypatch.setattr(clean, "DATA", tmp_path / "data")
    assert clean.orphan_images() == 1, "配图丢了必须报出来，否则渲染时才炸"
    photo.parent.mkdir(parents=True, exist_ok=True)
    photo.write_bytes(b"png")
    assert clean.orphan_images() == 0


def test_package_whitelist_ships_code_but_never_the_library():
    import build_package as BP
    entries = [rel for _src, rel in BP.collect()]
    assert "SKILL.md" in entries and "cli.py" in entries
    assert not [rel for rel in entries if rel.startswith("data/")], "素材库是各人自己抓的料"


def test_package_stays_two_directory_levels():
    """上传入口只收 根/一级子目录/文件，三层嵌套会被判成目录层级超限退回。"""
    import build_package as BP
    entries = [rel for _src, rel in BP.collect()]
    assert not [rel for rel in entries if rel.count("/") > 1], "包里有多余的目录嵌套"
    # 测试不再随技能包发布（领域内容审核），样张也不进包
    assert not [rel for rel in entries if rel.startswith("tests/")], "tests/ 不进包"


def test_shipped_modules_never_import_dev_only_scripts():
    """包里 import 了没进包的本目录脚本 = 用户装完即崩，白名单得和 import 对得上。"""
    import ast
    import build_package as BP
    root = Path(BP.__file__).resolve().parent
    entries = [rel for _src, rel in BP.collect()]
    shipped = {(top[:-3] if top.endswith(".py") else top) for top in
               (rel.split("/")[0] for rel in entries)}
    local = ({p.stem for p in root.glob("*.py")}
             | {d.name for d in root.iterdir() if d.is_dir() and (d / "__init__.py").is_file()})
    bad = []
    for rel in entries:
        if not rel.endswith(".py"):
            continue
        tree = ast.parse((root / rel).read_text(encoding="utf-8"))
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                names.add(node.module.split(".")[0])
        bad += [f"{rel} -> {n}" for n in names if n in local and n not in shipped]
    assert not bad, f"未进包却被包内代码 import：{bad}"
