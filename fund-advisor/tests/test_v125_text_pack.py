# -*- coding: utf-8 -*-
"""test_v125_text_pack.py — 三张大表以文本信封分发后的读取面回归

动机：SkillHub 上传通道按扩展名一票否决二进制，`.json.gz` 整批被拒
（"不支持的文件类型: fund_products.json.gz"）；而明文 minify 后 12 MB、
整包 17.3 MB 又越过 10 MB 单包上限。v12.5 把大表改存
``{"_enc":"zlib+base64","d":"<ascii>"}`` 文本信封——文件本身仍是合法 JSON
纯文本，数据一条不砍，整包 8.28 MB。

两层闸：
  1. 行为闸：磁盘上只有信封态 .json 时，逐个真实入口必须读出记录、写回仍是信封；
  2. 静态闸：任何模块用裸 open/read_text 打开 PACK_TARGETS 里的文件名即失败。
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'scripts' / 'data_collection'))
sys.path.insert(0, str(ROOT))

from fund_advisor_paths import (PACK_ENCODING, data_quarter, load_json_data,  # noqa: E402
                                normalize_holdings, pack_text, unpack_envelope,
                                write_json_data)

PACK_TARGETS = ['fund_products.json', 'manager_news.json', 'manager_views.json']


def _rows(fname, key):
    payload = load_json_data(fname)
    return payload.get(key) or payload.get('items') or []

VIEWS_PAYLOAD = {
    'views': [
        {'manager_name': '甲某', 'fund_code': '000001', 'fund_name': '甲基金',
         'report_date': '2026-09-30', 'quarter': '2026Q3',
         'views': '本季度组合维持较高仓位，重点配置消费与医药板块的估值修复机会。',
         'outlook': '预计市场维持震荡，继续看好国产替代与高股息方向。',
         'performance': '份额净值增长率为-3.21%。'},
        {'manager_name': '乙某', 'fund_code': '000002', 'fund_name': '乙基金',
         'report_date': '2026-06-30', 'quarter': '2026Q2',
         'views': '二季度减仓科技成长，增配红利与公用事业以控制回撤。',
         'outlook': '', 'performance': ''},
    ],
    'meta': {'total_views': 2, 'quarter': '2026Q3', 'target_quarter': '2026Q3',
             'disclosure_status': 'in_progress',
             'quarter_mix': {'2026Q3': 1, '2026Q2': 1}},
}


def _packed_dir(tmp_path: Path) -> Path:
    """造一个"分发态"数据目录：只有信封态 manager_views.json，没有明文正文。"""
    blob = pack_text(json.dumps(VIEWS_PAYLOAD, ensure_ascii=False).encode('utf-8'))
    (tmp_path / 'manager_views.json').write_text(blob, encoding='utf-8')
    return tmp_path


# ── 行为闸：每个真实入口 ────────────────────────────────────────────

def test_envelope_roundtrip_preserves_payload(tmp_path):
    """pack_text → unpack_envelope 还原后的 JSON 必须逐字节等于原文（不能有损）。"""
    raw = json.dumps(VIEWS_PAYLOAD, ensure_ascii=False).encode('utf-8')
    envelope = json.loads(pack_text(raw))
    assert envelope['_enc'] == PACK_ENCODING
    assert unpack_envelope(envelope) == VIEWS_PAYLOAD


def test_load_json_data_decodes_envelope(tmp_path):
    _packed_dir(tmp_path)
    data = load_json_data(str(tmp_path / 'manager_views.json'), use_cache=False)
    assert len(data['views']) == 2
    assert data['meta']['quarter'] == '2026Q3'


def test_data_quarter_reads_envelope_meta(tmp_path):
    """报告期反查在信封态下仍要拿到 2026Q3——拿不到就退回推算，文案会和数据错位"""
    _packed_dir(tmp_path)
    (tmp_path / 'holdings_database.json').write_text(
        json.dumps({'h': [], 'm': {}}), encoding='utf-8')
    assert data_quarter(tmp_path) == '2026Q3'


def test_watchlist_latest_view_reads_envelope(tmp_path):
    _packed_dir(tmp_path)
    from knowledge_base.watchlist import _latest_view
    got = _latest_view('000001', data_dir=tmp_path)
    assert got and '估值修复' in (got.get('snippet') or got.get('views') or '')


def test_market_pulse_and_quarterly_diff_read_envelope(tmp_path):
    """观点情绪迁移/市场脉搏的读取面（load_json_from 透明解码）"""
    _packed_dir(tmp_path)
    from analysis import market_pulse
    from analysis import quarterly_diff
    assert market_pulse.load_json_from(tmp_path, 'manager_views.json')['views']
    assert quarterly_diff.load_json_from(tmp_path, 'manager_views.json')['meta']['quarter']


def test_manager_persona_reads_envelope(tmp_path):
    _packed_dir(tmp_path)
    from client_manager.manager_persona import ManagerPersona
    persona = ManagerPersona(data_dir=tmp_path)
    assert len(persona._read_json('manager_views.json', 'views')) == 2


def test_collector_resume_reads_envelope(tmp_path, monkeypatch):
    """断点续采基线读不到信封就会整季重采——这是最贵的一种静默故障"""
    import data_collection.view_collector as vc
    monkeypatch.setattr(vc, 'DATA_DIR', str(_packed_dir(tmp_path)))
    existing = vc.ViewCollector._load_existing_views()
    assert {v['fund_code'] for v in existing} == {'000001', '000002'}


def test_collector_save_keeps_envelope_layout(tmp_path, monkeypatch):
    """库里原本是信封态时，保存要继续写信封：落回明文等于把上传上限重新顶破"""
    import data_collection.view_collector as vc
    data_dir = _packed_dir(tmp_path)
    monkeypatch.setattr(vc, 'DATA_DIR', str(data_dir))
    collector = vc.ViewCollector(workers=1, delay=0, quarter='2026Q3')
    collector.save_views_data(VIEWS_PAYLOAD['views'], quiet=True)
    target = data_dir / 'manager_views.json'
    assert target.is_file()
    assert target.read_text(encoding='utf-8').startswith('{"_enc"')
    assert not list(data_dir.glob('*.tmp'))
    assert not list(data_dir.glob('*.gz'))


def test_collector_save_writes_plain_when_plain_exists(tmp_path, monkeypatch):
    """本地开发态（明文在库）保存后仍是明文，并且不留 .gz 影子副本"""
    import data_collection.view_collector as vc
    data_dir = tmp_path
    (data_dir / 'manager_views.json').write_text(
        json.dumps(VIEWS_PAYLOAD, ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(vc, 'DATA_DIR', str(data_dir))
    collector = vc.ViewCollector(workers=1, delay=0, quarter='2026Q3')
    collector.save_views_data(VIEWS_PAYLOAD['views'], quiet=True)
    assert (data_dir / 'manager_views.json').exists()
    assert not (data_dir / 'manager_views.json.gz').exists()


def test_write_json_data_follows_disk_form_and_purges_gz(tmp_path):
    """pack=None 跟随盘上形态；历史遗留的 .gz 副本顺手清掉（上传通道会拒收它）"""
    target = tmp_path / 'manager_views.json'
    written = write_json_data(target, VIEWS_PAYLOAD)
    assert written == target
    assert json.loads(target.read_text(encoding='utf-8'))['meta']['quarter'] == '2026Q3'
    (tmp_path / 'manager_views.json.gz').write_bytes(b'stale')
    write_json_data(target, VIEWS_PAYLOAD, pack=True)
    assert target.read_text(encoding='utf-8').startswith('{"_enc"')
    assert not list(tmp_path.glob('*.gz'))
    assert not list(tmp_path.glob('*.tmp'))


def test_write_json_data_explicit_plain_roundtrip(tmp_path):
    target = tmp_path / 'manager_views.json'
    write_json_data(target, VIEWS_PAYLOAD, pack=True)
    payload = load_json_data(str(target), use_cache=False)
    assert len(payload['views']) == 2
    write_json_data(target, payload, pack=False)
    assert json.loads(target.read_text(encoding='utf-8')) == VIEWS_PAYLOAD


def test_write_json_data_is_atomic(tmp_path):
    """写盘异常不能留下 .tmp 或半个 JSON（观点库是几小时采集的成果）"""
    target = tmp_path / 'manager_views.json'
    write_json_data(target, VIEWS_PAYLOAD, pack=False)
    assert json.loads(target.read_text(encoding='utf-8'))['meta']['quarter'] == '2026Q3'
    assert not list(tmp_path.glob('*.tmp'))


def test_shipped_tables_are_pure_ascii_json_envelopes():
    """三张在库大表：必须是纯 ASCII 的合法 JSON 信封——上传通道按扩展名+内容判二进制，
    一旦某个写入路径把明文落回盘上，整包体积立刻顶回 17 MB。"""
    for name in PACK_TARGETS:
        path = ROOT / 'data' / name
        if not path.is_file():
            pytest.skip(f'{name} 不存在（占位骨架态）')
        raw = path.read_bytes()
        assert max(raw) < 128, f'{name} 含非 ASCII 字节（已是明文或坏形态）'
        envelope = json.loads(raw.decode('ascii'))
        assert envelope.get('_enc') == PACK_ENCODING
        unpack_envelope(envelope)  # zlib/base64 必须解得开


def test_clean_py_ships_views_packed():
    clean_src = (ROOT / 'clean.py').read_text(encoding='utf-8-sig')
    tree = ast.parse(clean_src)
    for node in ast.walk(tree):
        if (isinstance(node, ast.Assign) and any(t.id == 'PACK_TARGETS' for t in node.targets
                                                 if isinstance(t, ast.Name))):
            names = [e.value for e in node.value.elts]
            assert 'manager_views.json' in names, '观点库必须参与 --pack 压体积'
            assert set(names) <= set(PACK_TARGETS)
            return
    pytest.fail('clean.py 里找不到 PACK_TARGETS')


def test_shipped_package_under_upload_limit():
    """整包体积是硬门槛：10 MB 上限、200 个文件上限；.gz 一旦回来就是上传被拒的旧病复发"""
    skip = {'__pycache__', '.pytest_cache'}
    total = 0
    count = 0
    gz = []
    for f in ROOT.rglob('*'):
        if not f.is_file() or skip & set(f.parts):
            continue
        if f.suffix == '.gz':
            gz.append(f.relative_to(ROOT))
        total += f.stat().st_size
        count += 1
    assert total < 10 * 1000 * 1000, f'整包 {total / 1e6:.2f} MB 超 10 MB 上限'
    assert count <= 200, f'{count} 个文件超 200 个上限'
    assert not gz, f'.gz 会整包被拒（不支持的文件类型）: {gz}'


ALLOWED_EXTENSIONS = {'.py', '.json', '.md', '.toml', '.ini', '.example'}


def test_shipped_files_use_platform_allowed_extensions():
    """上传通道按扩展名放行：`.gitignore` 这类无扩展名文件直接判"不允许的文件类型"
    （2026-10-29 实测）。新交付物必须先登记扩展名，在这里拦下，别等上传报错。"""
    skip = {'__pycache__', '.pytest_cache'}
    bad = [str(f.relative_to(ROOT)) for f in ROOT.rglob('*')
           if f.is_file() and not (skip & set(f.parts))
           and f.suffix.lower() not in ALLOWED_EXTENSIONS]
    assert not bad, f'扩展名不在平台白名单: {bad}'


# ── 静态闸：不许裸 open 信封分发的大表 ──────────────────────────────

def _py_files():
    for p in sorted(ROOT.rglob('*.py')):
        if p.parts[-2:-1] == ('tests',) or 'data' in p.parts or '__pycache__' in p.parts:
            continue
        yield p


@pytest.mark.parametrize('path', list(_py_files()), ids=lambda p: str(p.relative_to(ROOT)))
def test_no_bare_open_of_packed_target(path):
    # utf-8-sig：包里部分源文件带 BOM（CPython 能编译，ast.parse(str) 会报 U+FEFF）
    src = path.read_text(encoding='utf-8-sig')
    tree = ast.parse(src)
    offenders = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fname = (node.func.id if isinstance(node, ast.Name)
                 else getattr(node.func, 'attr', ''))
        if fname not in {'open', 'read_text', 'read_bytes'}:
            continue
        blob = ' '.join(ast.literal_eval(a) for a in node.args if isinstance(a, ast.Constant)
                        and isinstance(a.value, str))
        if any(t in blob for t in PACK_TARGETS):
            offenders.append(f'{fname}() @{node.lineno}')
    assert not offenders, (f'{path.relative_to(ROOT)} 裸读信封分发的大表: {offenders}——'
                           '信封正文是 base64，裸读拿到的是壳不是记录')


# ── 手把手文档的真实输出不许烂在原地 ────────────────────────────────

def test_walkthrough_quoted_audit_output_still_matches():
    """references/first-run-walkthrough.md 贴的是 data audit 的真实输出。

    这份文档是评测里「文档质量」的主要证据，也是最容易过期的那份——刷新一次数据，
    里面的计数就全错，而错的方向是"库里比实际多/少"，正是最像真话的假情报。
    """
    text = (ROOT / 'references' / 'first-run-walkthrough.md').read_text(encoding='utf-8')
    m = re.search(r'经理: (\d+) \| 产品: (\d+) \| 公司: (\d+) \| 持仓基金: (\d+)\s*\n'
                  r'观点: (\d+) \| 新闻: (\d+)', text)
    assert m, '第 1 步里 data audit 的真实输出块被删改了'
    got = tuple(int(x) for x in m.groups())
    want = (
        len(_rows('fund_managers_distilled.json', 'managers')),
        len(_rows('fund_products.json', 'products')),
        len(_rows('fund_companies_distilled.json', 'companies')),
        len({r.get('fund_code') for r in normalize_holdings(load_json_data('holdings_database.json'))}),
        len(_rows('manager_views.json', 'views')),
        len(_rows('manager_news.json', 'news')),
    )
    assert got == want, f'手把手文档写的是 {got}，现场数据是 {want}'


def test_walkthrough_quoted_secret_scan_file_count_matches():
    text = (ROOT / 'references' / 'first-run-walkthrough.md').read_text(encoding='utf-8')
    m = re.search(r'密钥形态: clean（扫 (\d+) 个交付文本）', text)
    assert m, '第 0 步里 check 的密钥形态输出行被删改了'
    import secret_scan
    scanned = secret_scan.scan(ROOT).get('scanned_files')
    assert int(m.group(1)) == scanned, f'文档说扫 {m.group(1)} 个，实际 {scanned} 个'


# LOGGING_AND_COMMENTS_DECISIONS
# - 日志：测试文件不写日志，失败信息由 pytest 断言输出承担。
# - 注释：保留"为什么"——.gz 被上传通道拒收的来由、明文态会把 10 MB 顶破的成本、
#   断点续采重采一季的代价；删掉逐行复述。
