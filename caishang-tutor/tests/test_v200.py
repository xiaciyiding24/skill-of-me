# -*- coding: utf-8 -*-
"""v2.0.0 ima 双向学习轮回归测试：ima_client / kb_learn / 四新适配器 / 集成。"""
import os

import pytest

import caishang_common as C
import http_util
import ima_client
import kbsync
import kb_learn
from ima_client import ImaClient, ImaError, resolve_credentials
from kb_learn import analyze_text, discover, ingest, render_knowledge_md, \
    supplements_for_lessons, knowledge_stats, effective_lessons
from kbsync import build_bundle, sync_ima, sync_yuque, sync_siyuan, sync_flomo, run_sync
from planner import build_plan, confirm_plan
from calendar_gen import build_calendar
from daily_brief import build_brief_md
from report import build_report_md
from supervise import build_report as build_supervise_report


@pytest.fixture
def st3(tmp_path):
    st = C.new_state()
    st['profile'] = {'nickname': '小明', 'start_level': 3}
    st['plan'] = confirm_plan(build_plan(3), 40, '2026-09-01', 20)
    build_calendar(st)
    return st


# ---------------------------------------------------------------- ima_client
class FakeHttp:
    """挂到 ima_client.http_util.post_json 上的假 HTTP 层。"""

    def __init__(self, resp=None, error=None):
        self.calls = []
        self.resp = resp or {'code': 0, 'msg': 'ok', 'data': {}}
        self.error = error

    def __call__(self, url, body=None, headers=None, timeout=30):
        self.calls.append((url, body, headers))
        if isinstance(self.error, OSError):
            raise self.error
        if isinstance(self.error, http_util.HttpError):
            raise self.error
        return 200, self.resp


def test_resolve_credentials_missing(monkeypatch):
    monkeypatch.delenv('IMA_CLIENT_ID', raising=False)
    monkeypatch.delenv('IMA_API_KEY', raising=False)
    monkeypatch.delenv('IMA_OPENAPI_CLIENTID', raising=False)
    monkeypatch.delenv('IMA_OPENAPI_APIKEY', raising=False)
    monkeypatch.setattr(ima_client, '_read_file', lambda p: '')
    with pytest.raises(ImaError) as e:
        resolve_credentials()
    assert e.value.kind == 'program'


def test_resolve_credentials_env_and_file(monkeypatch):
    monkeypatch.delenv('IMA_CLIENT_ID', raising=False)
    monkeypatch.delenv('IMA_API_KEY', raising=False)
    monkeypatch.delenv('IMA_OPENAPI_CLIENTID', raising=False)
    monkeypatch.delenv('IMA_OPENAPI_APIKEY', raising=False)
    monkeypatch.setattr(ima_client, '_read_file',
                        lambda p: 'cid-from-file' if p.endswith('client_id') else 'key-from-file')
    cid, key = resolve_credentials()
    assert (cid, key) == ('cid-from-file', 'key-from-file')
    monkeypatch.setenv('IMA_OPENAPI_CLIENTID', 'cid-env')
    monkeypatch.setenv('IMA_OPENAPI_APIKEY', 'key-env')
    assert resolve_credentials() == ('cid-env', 'key-env')  # 环境变量优先


def test_post_error_layers(monkeypatch):
    # 业务错误 code≠0
    fake = FakeHttp(resp={'code': 100009, 'msg': 'too large'})
    monkeypatch.setattr(ima_client.http_util, 'post_json', fake)
    c = ImaClient(pace=0, sleep=lambda s: None)
    with pytest.raises(ImaError) as e:
        c.post('openapi/note/v1/import_doc', {})
    assert e.value.kind == 'business' and e.value.code == 100009
    # 头键名小写原样 + ctx 头
    _url, _body, headers = fake.calls[0]
    assert 'ima-openapi-clientid' in headers and 'ima-openapi-apikey' in headers
    # 限频
    monkeypatch.setattr(ima_client.http_util, 'post_json',
                        FakeHttp(resp={'code': 20002, 'msg': 'rate'}))
    with pytest.raises(ImaError) as e:
        c.post('x', {})
    assert e.value.kind == 'rate'
    # 网络错误
    monkeypatch.setattr(ima_client.http_util, 'post_json',
                        FakeHttp(error=OSError('conn refused')))
    with pytest.raises(ImaError) as e:
        c.post('x', {})
    assert e.value.kind == 'network'


def test_pace_throttle_sleeps(monkeypatch):
    fake = FakeHttp()
    monkeypatch.setattr(ima_client.http_util, 'post_json', fake)
    monkeypatch.setattr(ima_client, 'resolve_credentials', lambda *a, **k: ('c', 'k'))
    sleeps = []
    c = ImaClient(pace=10, sleep=lambda s: sleeps.append(s))  # 10s 间隔必触发等待
    c.post('a', {})
    c.post('b', {})
    assert len(sleeps) >= 1 and all(s > 0 for s in sleeps)  # 第二次调用被节流
    assert len(fake.calls) == 2


def test_write_note_idempotent_and_chunked():
    class FakeWriteCli(ImaClient):
        def __init__(self):
            self.imported, self.appended, self._next = [], [], 100

        def import_doc(self, title, content, folder_id=None):
            self._next += 1
            self.imported.append((title, content, folder_id))
            return str(self._next)

        def append_doc(self, note_id, content):
            self.appended.append((note_id, content))
            return note_id

    cli = FakeWriteCli()
    # 新建
    action, nid, h = cli.write_note('标题', '正文A', None, today='2026-09-01')
    assert action == 'created' and nid == '101' and len(cli.imported) == 1
    assert cli.imported[0][0] == '标题'
    # 未变跳过
    action, nid2, _ = cli.write_note('标题', '正文A', {'note_id': nid, 'hash': h},
                                     today='2026-09-02')
    assert action == 'unchanged' and nid2 == nid and not cli.appended
    # 变更 → 追加更新段
    action, nid3, h2 = cli.write_note('标题', '正文B', {'note_id': nid, 'hash': h},
                                      today='2026-09-03')
    assert action == 'updated' and nid3 == nid and '🔄 更新（2026-09-03）' in cli.appended[0][1]
    # 超长分块：1 次 import + N 次 append
    long_md = '字' * (ima_client.NOTE_CHUNK * 2 + 10)
    action, _nid, _h = cli.write_note('长文', long_md, None, today='2026-09-04')
    assert action == 'created'
    assert len(cli.imported[-1][1]) <= ima_client.NOTE_CHUNK + 20  # 首块带上 H1
    assert len(cli.appended) == 3  # 上一段 1 + 本次 2 块


# ---------------------------------------------------------------- kb_learn
class FakeIma:
    def __init__(self, kbs=None, kb_items=None, notes=None, note_docs=None, media=None):
        self.kbs = kbs or []
        self.kb_items = kb_items or {}
        self.notes = notes or []
        self.note_docs = note_docs or {}
        self.media = media or {}
        self.attached = []

    def search_knowledge_base(self, query='', limit=20):
        return self.kbs

    def search_knowledge(self, kb_id, query, limit=20):
        return self.kb_items.get(kb_id, [])

    def search_note(self, query, by_content=False, limit=20):
        return self.notes

    def get_doc_content(self, note_id, plain=True):
        return self.note_docs.get(str(note_id), '')

    def get_media_info(self, media_id):
        return self.media[media_id]

    def add_note_to_kb(self, note_id, title, kb_id):
        self.attached.append((note_id, title, kb_id))
        return 'm1'

    def addable_knowledge_bases(self, limit=50):
        return []


KB = {'kb_id': 'kb1', 'kb_name': '基金研究', 'base_type': '我加入的订阅知识库'}
ITEM = {'media_id': 'pdf_x1', 'title': '货币基金投资指南.pdf', 'media_type': 1,
        'parent_folder_id': 'f1', 'highlight_content': ''}
NOTE_HIT = {'note_id': 'n77', 'title': '我的定投心得', 'summary': '定投笔记'}


def test_analyze_text_terms_and_links():
    ana = analyze_text('货币基金是现金管理工具。货币基金适合存放应急备用金，复利需要长期。')
    assert '货币基金' in ana['terms'] and '应急备用金' in ana['terms']
    assert 'l2_05' in ana['lessons']
    assert ana['digest_md'].startswith('>')


def test_discover_dedupe_and_folder_skip(st3):
    cli = FakeIma(kbs=[KB],
                  kb_items={'kb1': [ITEM, {'media_id': 'folder_9', 'title': '子文件夹',
                                           'media_type': 99}]},
                  notes=[NOTE_HIT])
    added = discover(st3, cli, query='基金', notes=True)
    ids = [r['id'] for r in added]
    assert ids == ['kb:pdf_x1', 'note:n77']  # 文件夹被跳过
    again = discover(st3, cli, query='基金', notes=True)
    assert again == []  # 幂等去重
    rec = st3['kb_knowledge']['kb:pdf_x1']
    assert rec['status'] == 'candidate' and rec['kb_name'] == '基金研究'


def test_discover_marks_subscribed_restricted(st3):
    sub = {'kb_id': 'kb2', 'kb_name': '研报库', 'base_type': '我加入的订阅知识库'}
    own = {'kb_id': 'kb3', 'kb_name': '我的库', 'base_type': '个人知识库'}
    cli = FakeIma(kbs=[sub, own],
                  kb_items={'kb2': [ITEM],
                            'kb3': [dict(ITEM, media_id='pdf_own')]})
    added = discover(st3, cli, query='基金')
    recs = {r['id']: r for r in added}
    assert recs['kb:pdf_x1']['restricted'] is True     # 订阅库 → 受限
    assert recs['kb:pdf_own']['restricted'] is False   # 个人库 → 不受限


def test_ingest_no_access_220030(st3, monkeypatch):
    import ima_client as ic
    cli = FakeIma(kbs=[KB], kb_items={'kb1': [ITEM]})

    def raise_no_access(media_id):
        raise ImaError(220030, '没有权限通过skill获取订阅知识库的文件', kind='business')

    cli.get_media_info = raise_no_access
    discover(st3, cli, query='基金')
    st3['kb_knowledge']['kb:pdf_x1']['restricted'] = True
    # 默认 --all 语义：跳过受限条目 → ingest --all 不会拉它
    args_like = {'include_restricted': False, 'limit': 10, 'id': None}
    sel = [r['id'] for r in st3['kb_knowledge'].values()
           if r.get('status') == 'candidate'
           and not (not args_like['include_restricted'] and r.get('restricted'))]
    assert sel == []  # 受限被跳过
    # 强制摄取 → 标记 no_access 而非 fetch_failed
    results = ingest(st3, cli, ['kb:pdf_x1'])
    assert st3['kb_knowledge']['kb:pdf_x1']['status'] == 'no_access'
    assert '220030' in results[0][2] or '平台限制' in results[0][2]


def test_ingest_note_and_kb_url(st3, monkeypatch):
    cli = FakeIma(kbs=[KB], kb_items={'kb1': [ITEM]}, notes=[NOTE_HIT],
                  note_docs={'n77': '定投的核心是纪律。货币基金适合定投起步，指数基金进阶。'},
                  media={'pdf_x1': {'url_info': {'url': 'https://x/a.html',
                                                 'content_type': 'text/html'}}})
    discover(st3, cli, query='基金', notes=True)
    monkeypatch.setattr(http_util, 'get_text',
                        lambda url, headers=None, timeout=30, max_bytes=1:
                        (200, '<html><body>指数基金定投：货币基金是打底资产，复利靠时间。</body></html>'))
    results = ingest(st3, cli, ['note:n77', 'kb:pdf_x1'])
    by_id = {r['id']: (r, msg) for r, _k, msg in results}
    rec_note = st3['kb_knowledge']['note:n77']
    assert rec_note['status'] == 'ingested' and 'l2_05' in rec_note['lessons']
    rec_kb = st3['kb_knowledge']['kb:pdf_x1']
    assert rec_kb['status'] == 'ingested' and rec_kb['chars'] > 0
    assert '<html>' not in rec_kb['excerpt']  # html 已剥离


def test_ingest_binary_and_failure(st3):
    cli = FakeIma(kbs=[KB], kb_items={'kb1': [ITEM]},
                  media={'pdf_x1': {}})  # 无 url_info → binary
    discover(st3, cli, query='基金')
    ingest(st3, cli, ['kb:pdf_x1'])
    assert st3['kb_knowledge']['kb:pdf_x1']['status'] == 'binary'


def test_render_knowledge_and_bundle(st3):
    st3['kb_knowledge'] = {
        'note:n77': {'id': 'note:n77', 'source': 'ima_note', 'title': '我的定投心得',
                     'status': 'ingested', 'ingested': '2026-09-01', 'terms': ['定投'],
                     'lessons': ['l3_03'], 'manual_lessons': [], 'digest_md': '> 定投纪律',
                     'excerpt': '定投', 'chars': 100, 'reviews': ['2026-09-02']},
        'kb:bin': {'id': 'kb:bin', 'source': 'ima_kb', 'title': '研报.pdf', 'kb_name': '库',
                   'status': 'binary', 'lessons': [], 'manual_lessons': []},
    }
    md = render_knowledge_md(st3)
    assert '《我的定投心得》' in md and '已复习 1 次' in md
    assert 'l3_03' in md and '权威教材' in md  # 来源分层声明
    assert '研报.pdf' in md
    bundle = build_bundle(st3, ['knowledge'])
    assert bundle['knowledge']['data']['total'] == 2
    # 空态：无条目 → 不产生 knowledge 项
    st_empty = C.new_state()
    assert render_knowledge_md(st_empty) is None
    assert 'knowledge' not in build_bundle(st_empty, WHAT := None or kbsync.WHAT_ALL)


def test_link_manual_override(st3):
    rec = {'id': 'x', 'status': 'ingested', 'lessons': ['l1_01'], 'manual_lessons': []}
    st3['kb_knowledge'] = {'x': rec}
    rec['manual_lessons'] = ['l2_01']
    assert effective_lessons(rec) == ['l2_01']  # 人工优先
    rec['manual_lessons'] = []
    assert effective_lessons(rec) == ['l1_01']


def test_brief_report_supervise_integration(st3):
    st3['kb_knowledge'] = {
        'note:n77': {'id': 'note:n77', 'source': 'ima_note', 'title': '定投心得',
                     'status': 'ingested', 'ingested': '2026-09-01', 'terms': ['定投'],
                     'lessons': ['l3_01'], 'manual_lessons': [],
                     'digest_md': '> 定投要纪律', 'reviews': []},
        'kb:c1': {'id': 'kb:c1', 'source': 'ima_kb', 'title': '候选.pdf', 'kb_name': '库',
                  'status': 'candidate'},
    }
    day = st3['calendar']['days'][0]
    assert day['lessons'] == ['l3_01']  # 日历第一天是 l3_01
    brief = build_brief_md(st3, '2026-09-01')
    assert 'ima 拓展资料' in brief and '《定投心得》' in brief
    rep = build_report_md(st3)
    assert 'ima 新知识' in rep and '候选待摄取 1' in rep
    sup = build_supervise_report(st3, '2026-09-01')[0]
    assert '待摄取' in sup
    # 同步提醒：配置了目标但从未同步
    st3['kb_targets'] = [{'name': 'ima', 'type': 'ima'}]
    rep2 = build_report_md(st3)
    assert '从未同步' in rep2


# ---------------------------------------------------------------- 四适配器
def test_sync_ima_writes_and_idempotent(st3):
    cli = FakeIma(kbs=[KB])
    monkey_target = {'name': 'ima库', 'type': 'ima', 'path': None, 'options': {}}

    class FakeSyncCli(ImaClient):
        def __init__(self):
            self.imported, self.appended, self._next = [], [], 0

        def import_doc(self, title, content, folder_id=None):
            self._next += 1
            self.imported.append(title)
            return f'n{self._next}'

        def append_doc(self, note_id, content):
            self.appended.append((note_id, content))
            return note_id

    fake = FakeSyncCli()
    maps = {}
    orig_client = ima_client.ImaClient
    ima_client.ImaClient = lambda **kw: fake
    try:
        bundle = build_bundle(st3, ['plan', 'calendar'])
        out1 = sync_ima(monkey_target, bundle, maps)
        assert len(out1) == 2 and all(o.startswith('created') for o in out1)
        n_imports = len(fake.imported)
        out2 = sync_ima(monkey_target, bundle, maps)  # 幂等重跑
        assert all(o.startswith('unchanged') for o in out2)
        assert len(fake.imported) == n_imports  # 没有重复写
        # 挂库失败 → 提示不中断
        target_kb = dict(monkey_target, options={'kb_id': 'kb1'})
        maps2 = {}

        class FailAttach(FakeSyncCli):
            def add_note_to_kb(self, note_id, title, kb_id):
                raise ImaError(100005, '无权限', kind='business')

        ima_client.ImaClient = lambda **kw: FailAttach()
        out3 = sync_ima(target_kb, bundle, maps2)
        assert any('挂到知识库失败' in o for o in out3)
    finally:
        ima_client.ImaClient = orig_client


def test_sync_yuque(st3, monkeypatch):
    calls = []

    def fake_post(url, body=None, headers=None, timeout=30):
        calls.append(('POST', url, body))
        return 200, {'data': {'slug': 'slug-1'}}

    def fake_put(url, body=None, headers=None, timeout=30):
        calls.append(('PUT', url, body))
        return 200, {'data': {}}

    monkeypatch.setattr(http_util, 'post_json', fake_post)
    monkeypatch.setattr(http_util, 'put_json', fake_put)
    monkeypatch.setenv('YUQUE_TOKEN', 't0k')
    target = {'name': 'yuque', 'type': 'yuque', 'path': None, 'options': {'repo': 'me/学习库'}}
    bundle = build_bundle(st3, ['plan'])
    maps = {}
    out1 = sync_yuque(target, bundle, maps)
    assert out1 == ['created: 投教专员·00 学习计划']
    assert calls[0][1].endswith('/repos/me%2F%E5%AD%A6%E4%B9%A0%E5%BA%93/docs') or \
        '/repos/me/' in calls[0][1]
    out2 = sync_yuque(target, bundle, maps)
    assert out2 == ['unchanged: 投教专员·00 学习计划']
    bundle['plan']['md'] += '\n更新一行'
    out3 = sync_yuque(target, bundle, maps)
    assert out3 == ['updated: 投教专员·00 学习计划']
    assert calls[-1][0] == 'PUT'


def test_sync_yuque_requires_config(st3):
    monkey_free_env = {k: v for k, v in os.environ.items() if k != 'YUQUE_TOKEN'}
    os.environ.clear()
    os.environ.update(monkey_free_env)
    with pytest.raises(SystemExit):
        sync_yuque({'name': 'y', 'type': 'yuque', 'options': {}}, {}, {})


def test_sync_siyuan(st3, monkeypatch):
    calls = []

    def fake_post(url, body=None, headers=None, timeout=30):
        calls.append((url, body))
        if url.endswith('createDocWithMd'):
            return 200, {'code': 0, 'msg': '', 'data': 12345}
        if url.endswith('updateBlock'):
            if body.get('id') == 'dead':
                return 200, {'code': 1, 'msg': 'doc not found', 'data': None}
            return 200, {'code': 0, 'msg': '', 'data': None}
        return 200, {'code': 0, 'msg': '', 'data': None}

    monkeypatch.setattr(http_util, 'post_json', fake_post)
    target = {'name': 'siyuan', 'type': 'siyuan', 'path': None,
              'options': {'notebook': 'nb1', 'token': 'tk'}}
    bundle = build_bundle(st3, ['plan'])
    maps = {}
    out1 = sync_siyuan(target, bundle, maps)
    assert out1 == ['created: 投教专员·00 学习计划']
    assert maps['siyuan']['docs']['plan']['doc_id'] == 12345
    assert maps['siyuan']['docs']['plan']['path'].startswith('/投教学习/')
    bundle['plan']['md'] += '\n再更新'
    out2 = sync_siyuan(target, bundle, maps)
    assert out2 == ['updated: 投教专员·00 学习计划']
    # 文档被删 → 回退重建（内容同时有变化才会走到 updateBlock）
    maps['siyuan']['docs']['plan']['doc_id'] = 'dead'
    bundle['plan']['md'] += '\n第三版'
    out3 = sync_siyuan(target, bundle, maps)
    assert out3 == ['recreated: 投教专员·00 学习计划']


def test_sync_siyuan_requires_notebook(st3):
    with pytest.raises(SystemExit):
        sync_siyuan({'name': 's', 'type': 'siyuan', 'options': {}}, {}, {})


def test_sync_flomo(st3, monkeypatch):
    calls = []

    def fake_post(url, body=None, headers=None, timeout=30):
        calls.append(body['content'])
        return 200, {'code': 0, 'message': 'ok'}

    monkeypatch.setattr(http_util, 'post_json', fake_post)
    monkeypatch.setenv('FLOMO_WEBHOOK', 'https://flomoapp.com/iwh/xxx')
    target = {'name': 'flomo', 'type': 'flomo', 'path': None, 'options': {}}
    bundle = build_bundle(st3, ['lessons', 'plan'])
    maps = {}
    out1 = sync_flomo(target, bundle, maps)
    # 课程合并为一张目录卡 + 计划卡 = 2 条（绝不 50 条刷屏）
    assert len(out1) == 2 and any('课程目录与进度' in o for o in out1)
    assert len(calls[0]) < 8000 + 200
    out2 = sync_flomo(target, bundle, maps)
    assert all(o.startswith('unchanged') for o in out2)


def test_run_sync_failure_isolation(st_full_lite, capsys):
    def fake_sync(target, bundle, maps=None):
        if target['type'] == 'boom':
            raise RuntimeError('网络炸了')
        return ['a.md']

    orig = kbsync.sync_target
    kbsync.sync_target = fake_sync
    try:
        ok, failed = run_sync([{'name': 'bad', 'type': 'boom'},
                               {'name': 'good', 'type': 'markdown'}], {}, {})
    finally:
        kbsync.sync_target = orig
    assert ok == ['good'] and failed == ['bad']
    assert '网络炸了' in capsys.readouterr().out


@pytest.fixture
def st_full_lite():
    st = C.new_state()
    return st


def test_what_all_has_knowledge():
    assert 'knowledge' in kbsync.WHAT_ALL
    assert 'report' in kbsync.WHAT_EXTRA  # 学习报告按需同步
    assert 'ima' in kbsync.TARGET_TYPES and 'yuque' in kbsync.TARGET_TYPES


def test_report_bundle_opt_in(st3):
    b = build_bundle(st3, ['report'])
    assert '投教学习报告' in b['report']['md']
    assert 'report' not in build_bundle(st3, ['plan'])  # 默认全集不含


def test_render_quiz_md(st3):
    rec = {'title': '货币基金学习笔记', 'status': 'ingested',
           'terms': ['货币基金', '复利'],
           'excerpt': '货币基金是现金管理工具。复利需要长期坚持才能显现威力。'}
    md = kb_learn.render_quiz_md(rec)
    assert '____' in md and '参考答案' in md and '<details' in md
    assert md.count('____') == 2
    assert kb_learn.render_quiz_md({'title': 'x', 'terms': [], 'excerpt': ''}) is None
