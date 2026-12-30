# -*- coding: utf-8 -*-
"""astro_mcp_server：JSON-RPC 协议层 + 子进程端到端 + 工具直连。

子进程那段是本文件的重点：进程内跑 handle_request 一切正常，并不能证明
真实 stdio 通道上"一行一帧"发得出去（缓冲没 flush、启动期改了 stdout、
Windows 控制台编码，都会让服务在客户端手里变成哑巴）。所以凡是能走子进程
断言的，就不只在进程内断言。
"""
import json
import os
import subprocess
import sys

import pytest
import astro_mcp_server as srv

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SERVER = os.path.join(_ROOT, 'scripts', 'astro_mcp_server.py')
BIRTH = {'name': '张三', 'birth': '1990-05-20', 'time': '14:30', 'city': '北京'}


def _line(msg):
    return json.dumps(msg, ensure_ascii=False)


def _request(method, params=None, mid=1):
    m = {'jsonrpc': '2.0', 'id': mid, 'method': method}
    if params is not None:
        m['params'] = params
    return m


def _call(tool, args, mid=1):
    return _request('tools/call', {'name': tool, 'arguments': args}, mid)


def _payload(resp):
    """tools/call 响应 → (structuredContent, isError)。"""
    r = resp['result']
    return r['structuredContent'], r.get('isError', False)


# ---------------------------------------------------------------- 子进程端到端
def _rpc(messages, extra_lines=(), timeout=180):
    """真的起一个 stdio 服务，喂进去若干行，收回按行切开的帧。

    返回 (frames, stdout_lines, stderr)。frames 只收能解析成 JSON 的行；
    解析不了的东西一律通过 stdout_lines 暴露出来（那正是协议污染）。
    """
    payload = '\n'.join(_line(m) for m in messages)
    if extra_lines:
        payload += '\n' + '\n'.join(extra_lines)
    payload += '\n'
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    proc = subprocess.run([sys.executable, '-B', _SERVER], input=payload,
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', env=env, timeout=timeout)
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    frames = []
    for ln in lines:
        frames.append(json.loads(ln))   # 解析失败即测试失败：stdout 被污染
    return frames, lines, proc.stderr


class TestSubprocessProtocol:
    def test_stdout_is_pure_frames(self):
        msgs = [_request('initialize', {'protocolVersion': srv.PROTOCOL_VERSION}, 1),
                {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
                _request('tools/list', {}, 2),
                _call('astro_self_check', {}, 3)]
        frames, lines, stderr = _rpc(msgs)
        assert len(frames) == len(lines) == 3       # 通知不回帧，其余一一对应
        assert '[astro-fortune]' in stderr          # 诊断走 stderr

    def test_initialize_handshake(self):
        frames, _, _ = _rpc([_request('initialize',
                                      {'protocolVersion': '2025-06-18'}, 7)])
        res = frames[0]['result']
        assert frames[0]['id'] == 7
        assert res['serverInfo']['name'] == 'astro-fortune'
        assert res['serverInfo']['version'] == srv.SERVER_VERSION
        assert res['protocolVersion'] == '2025-06-18'   # 客户端说什么就答什么
        assert 'tools' in res['capabilities']

    def test_tools_list_schema(self):
        frames, _, _ = _rpc([_request('tools/list', {}, 2)])
        tools = frames[0]['result']['tools']
        assert len(tools) == len(srv.TOOLS) >= 12
        for t in tools:
            assert t['name'].startswith('astro_')
            assert len(t['description']) > 30
            schema = t['inputSchema']
            assert schema['type'] == 'object'
            for req in schema['required']:
                assert req in schema['properties'], f"{t['name']} 的 {req} 未声明类型"

    def test_chart_over_stdio(self):
        frames, _, err = _rpc([_call('astro_chart', BIRTH)])
        payload, is_err = _payload(frames[0])
        assert not is_err, err
        assert payload['data']['chart']['planets']['Sun']['sign'] == '金牛座'
        text = frames[0]['result']['content'][0]['text']
        assert srv.know.DISCLAIMER in text            # 免责声明跟着答案走

    def test_error_frame_does_not_kill_server(self):
        msgs = [_call('astro_rate', {'name': '张三', 'birth': '1990-05-20'}),
                _request('ping', {}, 2)]
        frames, _, _ = _rpc(msgs)
        assert len(frames) == 2
        payload, is_err = _payload(frames[0])
        assert is_err and 'score' in payload['summary']
        assert frames[1]['id'] == 2 and 'result' in frames[1]

    def test_malformed_line_then_recovers(self):
        frames, lines, _ = _rpc([_request('ping', {}, 5)],
                                extra_lines=['{这不是 JSON'])
        assert len(lines) == 2
        bad = [f for f in frames if f['id'] == 5][0]
        err = [f for f in frames if 'error' in f][0]
        assert err['error']['code'] == -32700
        assert 'result' in bad

    def test_unknown_method_and_tool(self):
        frames, _, _ = _rpc([_request('resources/list', {}, 1),
                             _call('astro_nope', {}, 2)])
        assert frames[0]['error']['code'] == -32601
        assert frames[1]['error']['code'] == -32602

    def test_inspect_writes_nothing_to_stdout(self):
        env = dict(os.environ, PYTHONIOENCODING='utf-8')
        proc = subprocess.run([sys.executable, '-B', _SERVER, '--inspect'],
                              capture_output=True, text=True, encoding='utf-8',
                              errors='replace', env=env, timeout=120)
        assert proc.stdout.strip() == ''
        assert 'astro_chart' in proc.stderr
        assert proc.returncode == 0

    def test_check_mode_ok(self):
        proc = subprocess.run([sys.executable, '-B', _SERVER, '--check'],
                              capture_output=True, text=True, encoding='utf-8',
                              errors='replace', env=dict(os.environ),
                              timeout=180)
        assert json.loads(proc.stdout)['ok'] is True


class TestSubprocessAllTools:
    """12 个工具逐个从真实 stdio 通道走一遍，防止某个工具炸穿协议层。"""

    CASES = [
        ('astro_chart', BIRTH),
        ('astro_daily', {**BIRTH, 'date': '2026-09-03'}),
        ('astro_forecast', {**BIRTH, 'period': 'week'}),
        ('astro_remedy', {**BIRTH, 'date': '2026-09-03'}),
        ('astro_synastry', {'name_a': '张三', 'birth_a': '1990-05-20',
                            'time_a': '14:30', 'city_a': '北京',
                            'name_b': '李四', 'birth_b': '1992-11-03',
                            'time_b': '09:15', 'city_b': '上海'}),
        ('astro_knowledge', {'topic': 'planet', 'key': '金星'}),
        ('astro_cities', {'query': '北京市'}),
        ('astro_history', {'name': '张三', 'birth': '1990-05-20',
                           'city': '北京'}),
        ('astro_rate', {**BIRTH, 'date': '2026-09-03', 'score': 4}),
        ('astro_calibrate', {'name': '张三', 'birth': '1990-05-20',
                             'city': '北京'}),
        ('astro_kb', {'action': 'list_targets'}),
        ('astro_self_check', {}),
    ]

    def test_every_tool(self):
        msgs = [_request('initialize', {}, 0)]
        msgs += [_call(name, args, i) for i, (name, args) in enumerate(self.CASES, 1)]
        frames, lines, err = _rpc(msgs)
        assert len(frames) == len(lines) == len(self.CASES) + 1
        by_id = {f['id']: f for f in frames}
        for i, (name, _args) in enumerate(self.CASES, 1):
            f = by_id[i]
            assert 'result' in f, f'{name} 回了错误帧：{f}'
            assert not f['result'].get('isError'), f'{name}: {f["result"]}'
            payload = f['result']['structuredContent']
            assert payload['ok'] is True, name
            assert payload['summary'], name
            assert payload['skill_version'] == srv.SERVER_VERSION
            assert payload['disclaimer']
        assert 'Traceback' not in err
        assert by_id[1]['result']['structuredContent']['data']['markdown']
        # 8 是 astro_history：子进程的状态目录是空的，必须给出"怎么落库"的说明
        hist = by_id[8]['result']['structuredContent']
        assert hist['data']['rows'] == [] and 'persist=true' in hist['lines'][0]


# ---------------------------------------------------------------- 协议层（进程内）
class TestHandleRequest:
    def test_notification_no_frame(self):
        assert srv.handle_request(
            {'jsonrpc': '2.0', 'method': 'notifications/initialized'}) is None

    def test_missing_id_is_treated_as_notification(self):
        assert srv.handle_request({'jsonrpc': '2.0',
                                   'method': 'whatever'}) is None

    def test_tools_call_captures_stray_stdout(self, monkeypatch):
        def leaky(_a):
            print('调试：这句绝不能进协议帧')
            return {'ok': True, 'summary': 'x', 'lines': [], 'data': {'k': 1}}

        monkeypatch.setattr(srv, 'tool_cities', leaky)
        resp = srv.handle_request(_call('astro_cities', {'query': '北京'}))
        assert resp['result']['structuredContent']['data']['_stdout_capture'] \
            == '调试：这句绝不能进协议帧'

    def test_no_import_time_stdout_redirect(self):
        """导入服务模块不许把 sys.stdout 永久改道（那样连 traceback 都看不见）。

        pytest 自己会替换 stdout，所以只能在新进程里比对"导入前后是否同一个流"。
        """
        code = ('import sys;'
                'before = sys.stdout;'
                'import astro_mcp_server;'
                'print("SAME" if sys.stdout is before else "REDIRECTED")')
        env = dict(os.environ, PYTHONIOENCODING='utf-8',
                   PYTHONPATH=os.path.join(_ROOT, 'scripts'))
        proc = subprocess.run([sys.executable, '-B', '-c', code],
                              capture_output=True, text=True, encoding='utf-8',
                              env=env, timeout=120)
        assert 'SAME' in proc.stdout, proc.stdout + proc.stderr

    def test_systemexit_becomes_error_payload(self):
        resp = srv.handle_request(_call('astro_forecast',
                                         {**BIRTH, 'period': '刻钟'}))
        payload, is_err = _payload(resp)
        assert is_err and '未知时段' in payload['summary']

    def test_unexpected_exception_does_not_escape(self):
        resp = srv.handle_request(_call('astro_chart', {'birth': '1990-05-20',
                                                        'city': '不存在的城市'}))
        payload, is_err = _payload(resp)
        assert is_err and '未找到城市' in payload['summary']


# ---------------------------------------------------------------- 参数桥接
class TestBridges:
    def test_ns_accepts_numeric_and_string_coords(self):
        ns = srv._ns({'birth': '1990-05-20', 'lat': 39.9, 'lon': '116.4'})
        assert (ns.lat, ns.lon) == (39.9, 116.4)
        assert ns.no_time is False and ns.name == '用户'

    def test_bad_coord_gives_human_error(self):
        with pytest.raises(SystemExit) as e:
            srv._ns({'birth': '1990-05-20', 'lat': '北纬39度'})
        assert 'lat 要写数字' in str(e.value)

    def test_period_aliases(self):
        assert srv._period({'period': 'week'}) == 'week'
        assert srv._period({'period': '本周'}) == 'week'
        assert srv._period({'period': '未来半年运势'}) == 'half_year'
        assert srv._period({}) == 'day'
        with pytest.raises(SystemExit):
            srv._period({'period': '刻钟'})

    def test_need_lists_every_missing_key(self):
        with pytest.raises(SystemExit) as e:
            srv._need({'name': '张三'}, 'name', 'birth', 'score')
        assert '缺少参数：birth、score' in str(e.value)

    def test_int_tolerates_string_and_blank(self):
        assert srv._int({'limit': '5'}, 'limit', 30) == 5
        assert srv._int({'limit': ''}, 'limit', 30) == 30
        assert srv._int({}, 'limit', 30) == 30
        with pytest.raises(SystemExit):
            srv._int({'limit': '很多'}, 'limit', 30)

    def test_syn_side_does_not_leak_across_people(self):
        a = {'birth_a': '1990-05-20', 'birth_b': '1992-11-03',
             'city_a': '北京', 'no_time_b': True}
        assert srv._syn_side(a, 'a', 'A')['city'] == '北京'
        assert srv._syn_side(a, 'a', 'A')['no_time'] is False
        assert srv._syn_side(a, 'b', 'B')['name'] == 'B'

    def test_options_accepts_json_string(self):
        assert srv._options({'options': '{"dataset_id": "abc"}'}) == \
            {'dataset_id': 'abc'}
        with pytest.raises(SystemExit):
            srv._options({'options': '不是JSON'})
        with pytest.raises(SystemExit):
            srv._options({'options': ['a']})


class TestKnowledgeLookup:
    def test_section_alias_and_ambiguity(self):
        assert srv._resolve_section('行星')[0] == 'planet'
        assert srv._resolve_section(' 时段 ')[0] == 'period'
        assert srv._resolve_section('house')[0] == 'house'
        assert srv._resolve_section('行') is None      # 像行星也像行运，不猜
        assert srv._resolve_section('') is None

    def test_planet_by_chinese_or_english(self):
        t = srv.know.PLANET_MEANINGS
        assert srv._resolve_kb_key('planet', t, '金星') == 'Venus'
        assert srv._resolve_kb_key('planet', t, 'venus') == 'Venus'

    def test_house_from_any_digit_form(self):
        t = srv.know.HOUSE_MEANINGS
        assert srv._resolve_kb_key('house', t, '第5宫') == 5
        assert srv._resolve_kb_key('house', t, '12') == 12
        assert srv._resolve_kb_key('house', t, '13') is None
        assert srv._resolve_kb_key('house', t, '命宫') is None

    def test_sign_without_zuo_suffix(self):
        t = srv.know.SIGN_PROFILES
        assert srv._resolve_kb_key('sign', t, '白羊') == '白羊座'

    def test_period_label(self):
        assert srv._resolve_kb_key('period', srv.know.PERIOD_ADVICE, '本月') \
            == 'month'

    def test_tool_renders_dict_and_tuple_entries(self):
        r = srv.tool_knowledge({'topic': '行星', 'key': '金星'})
        assert r['ok'] and r['data']['key'] == 'Venus'
        assert any(line.startswith('domain：') for line in r['lines'])
        h = srv.tool_knowledge({'topic': 'house', 'key': '5'})
        assert len(h['lines']) == 3            # 宫位是 (名, 含义, 用法) 三元组
        with pytest.raises(SystemExit):
            srv.tool_knowledge({'topic': 'house', 'key': '99'})

    def test_listing_sections(self):
        r = srv.tool_knowledge({})
        assert len(r['data']) == 6
        assert 'planet' in r['data'] and r['data']['planet']['keys']


class TestCityTool:
    def test_alias_hit_reports_normalisation(self):
        r = srv.tool_cities({'query': '北京市'})
        assert r['ok'] and '别名' in r['lines'][-1]
        assert r['data']['matched'] is True

    def test_exact_hit(self):
        r = srv.tool_cities({'query': '北京'})
        assert '精确命中' in r['lines'][-1]

    def test_unknown_city_points_to_coords(self):
        r = srv.tool_cities({'query': '南极中山站'})
        assert r['ok'] is False and 'lat/lon' in r['lines'][0]

    def test_needs_query(self):
        with pytest.raises(SystemExit):
            srv.tool_cities({})


class TestStateTools:
    def test_forecast_persist_then_history_and_rate_and_calibrate(self):
        args = {**BIRTH, 'date': '2026-09-03', 'persist': True}
        f = srv.tool_forecast({**args, 'period': 'day'})
        assert f['ok'] and f['data']['scores']['overall']
        h = srv.tool_history({'name': '张三', 'birth': '1990-05-20',
                              'city': '北京市'})
        assert h['ok'] and len(h['data']['rows']) == 1
        srv.tool_rate({**BIRTH, 'date': '2026-09-03', 'score': 5})
        cal = srv.tool_calibrate({'name': '张三', 'birth': '1990-5-20',
                                 'city': '北京'})
        assert cal['data']['pairs'] == 1
        predicted = f['data']['scores']['overall']
        assert cal['data']['rows'][0]['actual'] == 100
        assert cal['data']['bias'] == round(100 - predicted, 1)

    def test_rate_rejects_out_of_range(self):
        with pytest.raises(SystemExit) as e:
            srv.tool_rate({**BIRTH, 'date': '2026-09-03', 'score': 6})
        assert '1-5' in str(e.value)

    def test_history_without_data_explains(self):
        r = srv.tool_history({'name': '没这个人', 'birth': '1990-05-20'})
        assert r['ok'] and r['data']['rows'] == []
        assert 'persist=true' in r['lines'][0]


class TestSelfCheck:
    def test_repo_state_is_clean(self):
        r = srv.tool_self_check({})
        assert r['ok'] is True, r['summary']
        assert r['data']['problems'] == []
        assert r['data']['modules']['astro_cli'] == 'ok'

    def test_frontmatter_version_parse(self, tmp_path):
        p = tmp_path / 'SKILL.md'
        p.write_text('---\nname: x\nversion: "9.9.9"\n---\n# t\n', encoding='utf-8')
        assert srv._frontmatter_version(str(p)) == '9.9.9'
        p.write_text('# 没有 frontmatter\n', encoding='utf-8')
        assert srv._frontmatter_version(str(p)) == ''
        assert srv._frontmatter_version(str(tmp_path / '不存在.md')) == ''

    def test_version_drift_is_reported(self, tmp_path, monkeypatch):
        """版本链对账必须走文件：同一次导入里比 code==code 是恒等式。"""
        root = tmp_path / 'pkg'
        (root / 'scripts').mkdir(parents=True)
        (root / 'SKILL.md').write_text('---\nversion: "0.0.1"\n---\n', encoding='utf-8')
        (root / '_meta.json').write_text(json.dumps({'version': '0.0.2'}),
                                         encoding='utf-8')
        monkeypatch.setattr(srv, '_SCRIPTS', str(root / 'scripts'))
        r = srv.tool_self_check({})
        assert r['ok'] is False
        assert any('_meta.json' in p for p in r['data']['problems'])
        assert any('SKILL.md' in p for p in r['data']['problems'])


class TestKbTool:
    def test_add_list_remove_roundtrip(self, tmp_path):
        empty = srv.tool_kb({'action': 'list_targets'})
        assert empty['ok'] and empty['data']['targets'] == []
        added = srv.tool_kb({'action': 'add_target', 'target_name': 'vault',
                             'type': 'markdown', 'path': str(tmp_path / 'md'),
                             'options': '{"token": "abcdefg1234"}'})
        assert added['ok']
        assert '脱敏' in added['data']['target']['options']['token']
        listing = srv.tool_kb({'action': 'list_targets'})
        assert listing['data']['targets'][0]['name'] == 'vault'
        removed = srv.tool_kb({'action': 'remove_target',
                               'target_name': 'vault'})
        assert removed['ok'] and removed['data']['removed'] == 'vault'

    def test_add_target_requires_name_and_type(self):
        with pytest.raises(SystemExit) as e:
            srv.tool_kb({'action': 'add_target'})
        assert 'target_name、type' in str(e.value)

    def test_unknown_action(self):
        with pytest.raises(SystemExit):
            srv.tool_kb({'action': 'nuke'})

    def test_sync_reports_no_target_clearly(self):
        r = srv.handle_request(_call('astro_kb', {**BIRTH, 'action': 'sync'}))
        payload, is_err = _payload(r)
        assert is_err and '还没有知识库目标' in payload['summary']
