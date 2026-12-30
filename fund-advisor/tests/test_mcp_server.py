"""test_mcp_server.py — 验证 mcp_server.py 工具注册与可调用"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _require_server():
    """mcp 包未安装时优雅跳过（mcp_server 设计上支持无 mcp 降级）"""
    import mcp_server
    if not hasattr(mcp_server, 'server'):
        pytest.skip("mcp 包未安装，server 对象不可用（优雅降级模式）")
    return mcp_server


def test_mcp_module_imports():
    """mcp_server 应当能干净地 import，不抛异常"""
    import mcp_server
    assert mcp_server is not None


def test_mcp_server_has_server():
    """mcp_server 应当暴露 server 对象（FastMCP 实例）"""
    mcp_server = _require_server()
    assert hasattr(mcp_server, 'server')


def test_mcp_tools_registered():
    """v9.0: MCP server 应注册 TOOL_COUNT 个工具（用常量，避免魔法数）"""
    mcp_server = _require_server()
    expected = getattr(mcp_server, 'TOOL_COUNT', 36)
    tools = list(mcp_server.server._tool_manager._tools.keys())
    assert len(tools) == expected, f"应注册 {expected} 个工具，实际 {len(tools)}"


def test_mcp_expected_tools():
    """MCP 工具名应与 SKILL.md / README 一致"""
    mcp_server = _require_server()
    tools = set(mcp_server.server._tool_manager._tools.keys())
    expected = {
        "import_holdings_screenshot", "import_holdings_docx", "import_holdings_pdf",
        "import_holdings_url", "export_holdings_excel", "export_holdings_csv",
        "list_clients", "get_client_holdings", "get_import_history",
        "auto_import_file",
        "query_fund", "query_manager",
        "get_advisor_report", "compare_managers",
        # v10.0 新增 12 工具
        "chat_with_manager", "get_manager_persona", "get_manager_news",
        "compare_holdings_change", "build_mirror_portfolio",
        "track_mirror_portfolio", "get_follow_signals",
        "assess_client_profile", "get_client_communication_guide",
        "generate_custom_report", "generate_batch_reports", "chat_with_client",
        # v10.2 新增 4 工具（组合优化/调仓方案/目标跟踪/语音意图解析）
        "optimize_portfolio_weights", "build_rebalance_plan",
        "get_goal_progress_report", "parse_voice_intent",
        # v10.5 新增 2 工具（组合X光透视/市场脉搏）
        "portfolio_xray", "get_market_pulse",
        # v11.0 新增 12 工具（知识库互联 + 目标产品 + 组合录入）
        "kb_add_target", "kb_list_targets", "kb_remove_target", "kb_sync",
        "kb_read_fund", "kb_read_portfolio", "kb_search",
        "import_portfolio_from_kb", "manage_watchlist", "get_watchlist",
        "manage_portfolio", "analyze_saved_portfolio",
        # v12.0 新增 7 工具（外部 MCP 数据接入）
        "mcp_source_add", "mcp_source_list", "mcp_source_remove",
        "mcp_source_connect", "mcp_query", "mcp_fetch_fund_nav",
        "get_mcp_data_health",
    }
    missing = expected - tools
    assert not missing, f"缺少工具: {missing}"


def test_v10_new_tools_callable(tmp_path, monkeypatch):
    """v10.0 新工具函数应能直接调用且返回字符串（占位数据下不崩溃）。

    v10.0.1: 报告类工具（generate_custom_report/batch）会写盘，隔离到临时目录，
    避免污染真实 data/（此前产生 data/reports/测试客户*.json 残留）。
    """
    import client_manager.report_generator as rg
    import client_manager.report_scheduler as rs
    monkeypatch.setattr(rg, "DATA_DIR", tmp_path)
    monkeypatch.setattr(rs, "DATA_DIR", tmp_path)
    import mcp_server
    assert isinstance(mcp_server.chat_with_manager("不存在的经理", "你好"), str)
    assert isinstance(mcp_server.get_manager_persona("不存在的经理"), str)
    assert isinstance(mcp_server.get_manager_news("不存在的经理"), str)
    assert isinstance(mcp_server.compare_holdings_change("999999"), str)
    assert isinstance(mcp_server.build_mirror_portfolio("999999"), str)
    assert isinstance(mcp_server.track_mirror_portfolio("999999"), str)
    assert isinstance(mcp_server.get_follow_signals(""), str)
    assert isinstance(mcp_server.assess_client_profile("测试客户"), str)
    assert isinstance(mcp_server.get_client_communication_guide("测试客户"), str)
    assert isinstance(mcp_server.generate_custom_report("测试客户", "weekly"), str)
    assert isinstance(mcp_server.generate_batch_reports("测试客户1,测试客户2"), str)
    assert isinstance(mcp_server.chat_with_client("测试客户", "你好"), str)
    # 隔离验证：报告写入 tmp_path，真实 data/ 无残留
    assert (tmp_path / "reports").exists(), "报告应写入 tmp_path"
    real_data = ROOT / "data" / "reports"
    assert not real_data.exists() or not list(real_data.glob("*.json")), \
        "真实 data/reports 不应产生测试残留"


def test_v10_manager_tools_do_real_work(monkeypatch):
    """经理对话/人设/跟仓三簇工具必须真跑出内容，不能只"返回字符串"。

    它们一度把 client_manager.manager_* 误写成 analysis.manager_*，而 except 把
    ModuleNotFoundError 拼进了返回值——"isinstance(str)"的断言照样绿。
    这里用库里真实存在的基金/经理，断言输出不含失败标记且带业务字段。
    """
    import json
    # ManagerFollower 默认把净值缓存落在 data/nav_cache.db（显式传 db_path，
    # conftest 对 CACHE_DB_PATH 的重定向管不到它）。这个二进制文件既不在上传
    # 扩展名白名单里，又会把整包顶成 201 个文件；离线用例不需要真实缓存，
    # 关掉后工具路径与空缓存等价（get_nav_series 同样返回空序列）。
    from client_manager.manager_follower import ManagerFollower
    monkeypatch.setattr(ManagerFollower, '_get_nav_cache', lambda self: None)
    hist = ROOT / 'data' / 'holdings_history'
    snapshots = {p.stem for p in hist.glob('*.json')}
    if len(snapshots) < 2:
        pytest.skip(f'需两份持仓快照才有环比（现有 {sorted(snapshots)}）')
    qs = sorted(snapshots)[:2]

    def _codes(stem):
        data = json.loads((hist / f'{stem}.json').read_text(encoding='utf-8'))
        rows = data.get('h') if isinstance(data, dict) else data
        return {r.get('fc') or r.get('fund_code') for r in (rows or [])}

    both = _codes(qs[0]) & _codes(qs[1])
    # 观点库分发态是文本信封，裸 read_text 读到的是 base64 壳
    from fund_advisor_paths import load_json_data
    payload = load_json_data('manager_views.json')
    views = payload.get('views') or payload.get('items') or []
    pick = next((v for v in views if v['fund_code'] in both), None)
    if pick is None:
        pytest.skip('两季快照交集里没有带观点的基金')
    manager, code = pick['manager_name'], pick['fund_code']
    import mcp_server
    outs = {
        'persona': mcp_server.get_manager_persona(manager, code),
        'dialogue': mcp_server.chat_with_manager(manager, '你对后市怎么看？', code),
        'diff': mcp_server.compare_holdings_change(code),
        'mirror': mcp_server.build_mirror_portfolio(code),
        'signals': mcp_server.get_follow_signals(code),
        'track': mcp_server.track_mirror_portfolio(code),
    }
    for name, out in outs.items():
        assert isinstance(out, str) and out, name
        assert '失败:' not in out and 'ModuleNotFoundError' not in out, \
            f'{name} 走的是异常兜底: {out[:120]}'
    assert '→' in outs['diff'], f'两季快照齐了就该给出环比方向: {outs["diff"][:120]}'
    assert '镜像组合' in outs['mirror'] and '跟仓信号' in outs['signals']


def test_no_stale_analysis_manager_imports():
    """mcp_server 里不得再出现 analysis.manager_*（这三个模块住 client_manager/）。"""
    src = (ROOT / 'mcp_server.py').read_text(encoding='utf-8')
    assert 'from analysis.manager_' not in src


def test_individual_tool_callable():
    """单个工具函数应能直接调用（不通过 MCP 协议）"""
    import mcp_server
    # list_clients 应该返回字符串
    out = mcp_server.list_clients()
    assert isinstance(out, str)
    # get_client_holdings 接受 client_id
    out = mcp_server.get_client_holdings("non_existent_user_zzz_9999")
    assert "non_existent_user_zzz_9999" in out
    # auto_import_file 接受任意路径，不崩
    out = mcp_server.auto_import_file("Z:/this/does/not/exist.png")
    assert isinstance(out, str)
    # auto_import_file 支持 .xlsx/.csv（v9.0: 外部绝对路径被沙箱拦截返回校验错误）
    out = mcp_server.auto_import_file("Z:/this/does/not/exist.xlsx")
    assert isinstance(out, str) and any(k in out for k in ("不支持", "Excel", "文件"))


def test_stdio_server_protocol_end_to_end():
    """真起子进程走 stdio：initialize → tools/list → tools/call 三帧都要能发出并被解析。

    进程内断言只能证明函数存在，证不了协议帧发得出去——mcp 2.x 把 FastMCP 改名成
    MCPServer 后 server 变空壳那类事故，只有走真实管道才会暴露。
    """
    pytest.importorskip('mcp', reason='mcp 包未安装，无 stdio 协议可跑')
    import json
    import subprocess
    import threading
    import time

    import mcp_server
    expected_count = mcp_server.TOOL_COUNT

    proc = subprocess.Popen(
        [sys.executable, str(ROOT / 'mcp_server.py')],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding='utf-8', cwd=str(ROOT))
    frames = []
    stop = threading.Event()

    def _reader():
        while not stop.is_set():
            line = proc.stdout.readline()
            if not line:
                break
            if line.strip():
                frames.append(line.strip())

    reader = threading.Thread(target=_reader, daemon=True)
    reader.start()

    def _send(msg):
        proc.stdin.write(json.dumps(msg, ensure_ascii=False) + '\n')
        proc.stdin.flush()

    def _wait_for(fid, timeout=45.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            for raw in frames:
                try:
                    obj = json.loads(raw)
                except ValueError:
                    continue
                if obj.get('id') == fid:
                    return obj
            time.sleep(0.2)
        return None

    try:
        _send({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
               'params': {'protocolVersion': '2024-11-05', 'capabilities': {},
                          'clientInfo': {'name': 'pytest', 'version': '1'}}})
        init = _wait_for(1)
        assert init and init['result']['serverInfo']['name'] == 'fund-advisor', init
        _send({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        _send({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': {}})
        listing = _wait_for(2)
        tools = {t['name'] for t in listing['result']['tools']}
        assert len(tools) == expected_count, f'协议侧工具数 {len(tools)} != {expected_count}'
        assert {'get_quarterly_review', 'get_cross_fund_moves',
                'get_portfolio_drift', 'get_manager_change_activity'} <= tools
        _send({'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
               'params': {'name': 'parse_voice_intent',
                          'arguments': {'text': '要不要调仓'}}})
        called = _wait_for(3)
        assert called and not called['result']['isError'], called
        assert 'rebalance' in called['result']['content'][0]['text']
    finally:
        stop.set()
        proc.stdin.close()
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
