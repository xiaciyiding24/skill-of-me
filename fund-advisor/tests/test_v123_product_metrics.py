# -*- coding: utf-8 -*-
"""v12.3 产品业绩数据与筛选引擎回归测试。

覆盖三层：
  1. 采集层：排行行解析、风险等级推导、合并写盘（保留原列/迁移长文/主键不丢）。
  2. 筛选层：筛选/排序/分位/对比/详情/排行，含缺失数据的诚实降级。
  3. 契约层：MCP 工具数 81 且 4 个新工具已注册；CLI 入口可路由。

真实数据断言用 skip 保护，空库（未跑 refresh）时不会假绿。
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT))

from db_format import to_columnar  # noqa: E402
from data_collection import product_metrics as pm  # noqa: E402
from analysis import product_screener as ps  # noqa: E402

SAMPLE_ROW = ("002910,易方达供给改革混合,YFDGJGGHH,2026-10-28,7.3247,7.3247,0.66,-1.54,"
              "-6.9,-7.49,52.8,115.3,182.92,180.86,98.78,632.47,2017-01-25,1,112.1687,"
              "1.50%,0.15%,1,0.15%,1,233.43")


# ── 采集层 ─────────────────────────────────────────────────────────

def test_parse_rank_row_maps_all_periods():
    """25 列排行行按位置映射到净值/各周期收益/费率。"""
    row = pm.parse_rank_row(SAMPLE_ROW)
    assert row is not None
    assert row['code'] == '002910'
    assert row['nav'] == pytest.approx(7.3247)
    assert row['nav_date'] == '2026-10-28'
    assert row['perf_1d'] == pytest.approx(0.66)
    assert row['perf_1m'] == pytest.approx(-6.9)
    assert row['perf_1y'] == pytest.approx(115.3)
    assert row['perf_3y'] == pytest.approx(180.86)
    assert row['perf_ytd'] == pytest.approx(98.78)
    assert row['perf_since'] == pytest.approx(632.47)
    assert row['inception_date'] == '2017-01-25'
    assert row['purchase_fee'] == '0.15%'


def test_parse_rank_row_missing_values_become_none():
    """空收益/空费率必须是 None，不能变成 0 冒充数据。"""
    row = pm.parse_rank_row("021179,易方达产业机遇混合A,YFDCYJYHHA,2026-10-28,2.7312,2.7312,"
                            "0.82,-1.91,-7.71,-9.33,47.9,107.98,164.22,,93.78,173.12,"
                            "2024-08-28,1,105.2299,1.50%,0.00%,,,,")
    assert row is not None
    assert row['perf_3y'] is None
    assert row['purchase_fee'] == '0.00%'  # 0.00% 是真实费率，不是缺失
    assert row['perf_1y'] == pytest.approx(107.98)


@pytest.mark.parametrize('raw', ['', 'not,a,row', '12345,名称,PY', 'abcdef,名称,PY,2026-10-28'])
def test_parse_rank_row_rejects_garbage(raw):
    """非法行返回 None，由调用方跳过。"""
    assert pm.parse_rank_row(raw) is None


@pytest.mark.parametrize('fund_type,level', [
    ('货币型-普通货币', 'R1'),
    ('债券型-长债', 'R2'),
    ('债券型-混合二级', 'R3'),
    ('混合型-偏股', 'R4'),
    ('股票型', 'R5'),
    ('指数型-股票', 'R5'),
    ('', None),
    (None, None),
])
def test_derive_risk_level(fund_type, level):
    """类型前缀 → R1..R5；类型缺失返回 None（不猜）。"""
    assert pm.derive_risk_level(fund_type) == level


def test_merge_preserves_rows_and_migrates_legacy_risk_text(tmp_path):
    """合并只加列不改行数；历史 risk_level 长文迁到 risk_return_profile。"""
    rows = [
        {'code': '000001', 'name': '测试混合', 'type': '混合型-偏股',
         'risk_level': '本基金为混合型基金,预期风险收益水平高于债券型基金,低于股票型基金。'},
        {'code': '000002', 'name': '测试纯债', 'type': '债券型-长债', 'risk_level': None},
        {'code': '000003', 'name': '无业绩基金', 'type': '股票型', 'risk_level': None},
    ]
    payload = to_columnar(rows, ['code', 'name', 'type', 'risk_level'],
                          {'type': 'products', 'count': 3})
    (tmp_path / 'fund_products.json').write_text(
        json.dumps(payload, ensure_ascii=False), encoding='utf-8')

    first = dict(pm.parse_rank_row(SAMPLE_ROW))
    first['code'] = '000001'
    metrics = [first, {'code': '000002', 'nav': 1.1, 'perf_1y': 3.2,
                       'purchase_fee': '0.10%'}]
    summary = pm.merge_into_products(metrics, data_dir=tmp_path)
    assert summary['status'] == 'ok' and summary['written'] is True
    assert summary['products'] == 3 and summary['matched'] == 2

    data = json.loads((tmp_path / 'fund_products.json').read_text(encoding='utf-8'))
    assert isinstance(data['_f'], list) and 'perf_1y' in data['_f']
    decoded = {col: vals for col, vals in zip(data['_f'], data['c'])}
    assert decoded['code'] == ['000001', '000002', '000003']
    assert decoded['risk_level'][0] == 'R4'
    assert decoded['risk_level'][1] == 'R2'
    assert decoded['risk_return_profile'][0].startswith('本基金为混合型基金')
    assert decoded['perf_1y'][0] == pytest.approx(115.3)
    assert decoded['perf_1y'][2] is None
    assert data['m']['perf_count'] == 2


def test_merge_without_matches_does_not_write(tmp_path):
    """一条都对不上时不写盘、状态降级。"""
    rows = [{'code': '000001', 'name': 'A', 'type': '股票型'}]
    (tmp_path / 'fund_products.json').write_text(
        json.dumps(to_columnar(rows, ['code', 'name', 'type']), ensure_ascii=False),
        encoding='utf-8')
    before = (tmp_path / 'fund_products.json').read_text(encoding='utf-8')
    summary = pm.merge_into_products([{'code': '999999', 'nav': 1.0}], data_dir=tmp_path)
    assert summary['status'] == 'degraded' and summary['written'] is False
    assert (tmp_path / 'fund_products.json').read_text(encoding='utf-8') == before


# ── 筛选层 ─────────────────────────────────────────────────────────

def _write_universe(path: Path) -> None:
    """造一个小产品库：含缺失业绩的行，用来验证诚实降级。"""
    rows = [
        {'code': '000001', 'name': '甲成长', 'type': '混合型-偏股', 'risk_level': 'R4',
         'nav': 1.0, 'perf_1y': 30.0, 'perf_3y': 90.0, 'perf_ytd': 20.0,
         'purchase_fee': '0.15%', 'perf_updated': '2026-10-29'},
        {'code': '000002', 'name': '乙稳健', 'type': '债券型-长债', 'risk_level': 'R2',
         'nav': 1.2, 'perf_1y': 4.0, 'perf_3y': 12.0, 'perf_ytd': 3.0,
         'purchase_fee': '0.60%', 'perf_updated': '2026-10-29'},
        {'code': '000003', 'name': '丙价值', 'type': '混合型-偏股', 'risk_level': 'R4',
         'nav': 2.0, 'perf_1y': 10.0, 'perf_3y': 40.0, 'perf_ytd': 5.0,
         'purchase_fee': '0.10%', 'perf_updated': '2026-10-29'},
        {'code': '000004', 'name': '丁无数据', 'type': '股票型', 'risk_level': 'R5',
         'nav': None, 'perf_1y': None, 'purchase_fee': None},
    ]
    cols = ['code', 'name', 'type', 'risk_level', 'nav', 'perf_1y', 'perf_3y',
            'perf_ytd', 'purchase_fee', 'perf_updated']
    payload = to_columnar(rows, cols, {'type': 'products', 'perf_updated': '2026-10-29'})
    (path / 'fund_products.json').write_text(
        json.dumps(payload, ensure_ascii=False), encoding='utf-8')


def test_screen_filters_sorts_and_limits(tmp_path):
    """收益门槛 + 类型前缀 + 排序 + 条数上限同时生效。"""
    _write_universe(tmp_path)
    result = ps.screen(fund_type='混合型', min_perf_1y=5, sort_by='perf_1y',
                       limit=2, data_dir=tmp_path)
    assert result['matched'] == 2
    assert [r['code'] for r in result['results']] == ['000001', '000003']
    assert result['data_as_of'] == '2026-10-29'
    assert result['results'][0]['percentile_1y'] == 100.0


def test_screen_excludes_rows_without_perf(tmp_path):
    """没有业绩数据的基金不参与业绩筛选，也不拉低同类分位。"""
    _write_universe(tmp_path)
    result = ps.screen(require_perf=True, limit=10, data_dir=tmp_path)
    codes = [r['code'] for r in result['results']]
    assert '000004' not in codes
    assert result['peer_count'] == 3


def test_screen_fee_and_risk_filters(tmp_path):
    """费率上限与风险等级过滤。"""
    _write_universe(tmp_path)
    cheap = ps.screen(max_fee=0.2, limit=10, data_dir=tmp_path)
    assert {r['code'] for r in cheap['results']} == {'000001', '000003'}
    low_risk = ps.screen(risk_level='R2', limit=10, data_dir=tmp_path)
    assert [r['code'] for r in low_risk['results']] == ['000002']


def test_stats_and_percentile():
    """分布摘要与分位计算。"""
    stats = ps.stats_of([1, 2, 3, 4])
    assert stats['count'] == 4 and stats['median'] == 2.5
    assert ps.percentile_rank([1, 2, 3, 4], 4) == 100.0
    assert ps.percentile_rank([1, 2, 3, 4], 1) == 25.0
    assert ps.percentile_rank([], 5) is None
    assert ps.stats_of([]) == {'count': 0}


def test_rank_by_type(tmp_path):
    """分类型排行带中位数与样本量。"""
    _write_universe(tmp_path)
    result = ps.rank_by_type(period='perf_1y', top_n=1, min_count=1, data_dir=tmp_path)
    assert result['types']['混合型-偏股']['count'] == 2
    assert result['types']['混合型-偏股']['top'][0]['code'] == '000001'
    assert result['types']['混合型-偏股']['median'] == pytest.approx(20.0)


def test_detail_and_compare(tmp_path):
    """详情给出同类分位与排名；对比标出每周期领先者。"""
    _write_universe(tmp_path)
    info = ps.detail('000003', data_dir=tmp_path)
    assert info['code'] == '000003'
    assert info['periods']['perf_1y']['rank'] == 2
    assert info['periods']['perf_1y']['peer_median'] == pytest.approx(20.0)

    result = ps.compare(['000001', '000002', '999999'], data_dir=tmp_path)
    assert result['leaders']['perf_1y'] == '000001'
    assert any(f.get('error') for f in result['funds'])

    assert ps.detail('999999', data_dir=tmp_path) is None


def test_format_screen_empty_is_honest():
    """无命中时说明原因，不伪造结果。"""
    text = ps.format_screen({'matched': 0, 'peer_count': 0, 'peer_stats': {},
                             'results': [], 'data_as_of': '2026-10-29',
                             'filters': {'sort_by': 'perf_1y'}})
    assert '没有符合条件' in text


def test_num_and_stats_reject_nonfinite_values():
    assert ps._num("nan") is None
    assert ps._num("inf") is None
    assert ps._num(float("nan")) is None
    assert ps.stats_of([1, float("nan"), float("inf"), 2])["count"] == 2
    assert ps.percentile_rank([1, 2, 3], float("nan")) is None


def test_screen_sorts_zero_return_as_real_value(tmp_path):
    rows = [
        {"code": "000001", "name": "零收益", "type": "混合型", "perf_1y": 0.0},
        {"code": "000002", "name": "负收益", "type": "混合型", "perf_1y": -5.0},
        {"code": "000003", "name": "正收益", "type": "混合型", "perf_1y": 5.0},
    ]
    (tmp_path / "fund_products.json").write_text(
        json.dumps(to_columnar(rows, ["code", "name", "type", "perf_1y"])),
        encoding="utf-8",
    )
    result = ps.screen(sort_by="perf_1y", descending=True, data_dir=tmp_path)
    assert [r["code"] for r in result["results"]] == ["000003", "000001", "000002"]


# ── 契约层 ─────────────────────────────────────────────────────────

def test_mcp_registers_four_product_tools():
    """MCP 工具数 86（v12.7 新增 5 个统一投顾工具），且 4 个产品工具已注册。"""
    src = (ROOT / 'mcp_server.py').read_text(encoding='utf-8')
    tree = ast.parse(src)
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == 'add_tool':
            for kw in node.keywords:
                if kw.arg == 'name' and isinstance(kw.value, ast.Constant):
                    names.add(kw.value.value)
    expected = {'screen_funds', 'rank_funds', 'compare_funds', 'get_fund_performance'}
    assert expected <= names
    assert len(names) == 86
    assert 'TOOL_COUNT = 86' in src


def test_product_tools_run_on_synthetic_universe(tmp_path, monkeypatch):
    """MCP 工具函数能跑通（用临时小库替换默认数据目录）。"""
    import mcp_server

    _write_universe(tmp_path)
    monkeypatch.setattr(ps, 'load_products',
                        lambda data_dir=None: _load_from(tmp_path))
    text = mcp_server.screen_funds(fund_type='混合型', min_perf_1y=5, limit=5)
    assert '000001' in text
    perf = mcp_server.get_fund_performance('000001')
    assert '甲成长' in perf


def _load_from(path: Path):
    data = json.loads((path / 'fund_products.json').read_text(encoding='utf-8'))
    cols = data['_f']
    rows = [dict(zip(cols, vals)) for vals in zip(*data['c'])]
    return {'rows': rows, 'meta': data.get('m', {})}


def test_cli_products_detail_runs():
    """CLI 路由可用：python -m fund_advisor products rank --json。"""
    import subprocess
    proc = subprocess.run([sys.executable, '-B', '-m', 'fund_advisor', 'products',
                           'rank', '--top', '1', '--json'],
                          cwd=str(ROOT), capture_output=True, text=True,
                          encoding='utf-8', timeout=180)
    assert proc.returncode == 0, proc.stderr[-500:]
    payload = json.loads(proc.stdout)
    assert payload['period'] == 'perf_1y'
    assert payload['types']


# ── 真实数据冒烟（未刷新时跳过） ─────────────────────────────────────

def _real_rows():
    try:
        return ps.load_products()['rows']
    except Exception:
        return []


REAL_ROWS = _real_rows()
HAS_PERF = sum(1 for r in REAL_ROWS if ps._num(r.get('perf_1y')) is not None)


@pytest.mark.skipif(HAS_PERF < 1000, reason='产品库尚无业绩数据（先跑 products update）')
def test_real_catalog_keeps_full_row_count():
    """刷新业绩列后产品总数不缩水。"""
    assert len(REAL_ROWS) >= 27000
    assert len({r['code'] for r in REAL_ROWS}) == len(REAL_ROWS)


@pytest.mark.skipif(HAS_PERF < 1000, reason='产品库尚无业绩数据（先跑 products update）')
def test_real_screen_returns_plausible_results():
    """真实库筛选：结果按收益降序，分位在 0-100 之间。"""
    result = ps.screen(fund_type='股票', sort_by='perf_1y', limit=10)
    assert result['results']
    values = [r['perf_1y'] for r in result['results']]
    assert values == sorted(values, reverse=True)
    assert all(0 <= r['percentile_1y'] <= 100 for r in result['results'])


# ── 分发体积：大表文本信封透明读取（v12.5，.json.gz 被上传通道判二进制后替代） ──

def test_load_json_data_reads_text_envelope(tmp_path):
    """load_json_data 能直接吃信封态 .json（分发版把大表存成 zlib+base64 文本）。"""
    import base64
    import zlib
    from fund_advisor_paths import load_json_data

    payload = to_columnar([{'code': '000001', 'name': '甲'}], ['code', 'name'],
                          {'type': 'products'})
    blob = json.dumps({'_enc': 'zlib+base64',
                       'd': base64.b64encode(zlib.compress(
                           json.dumps(payload, ensure_ascii=False).encode('utf-8'), 9)
                       ).decode('ascii')}, ensure_ascii=False)
    (tmp_path / 'demo.json').write_text(blob, encoding='utf-8')

    data = load_json_data(str(tmp_path / 'demo.json'), use_cache=False)
    assert data['items'][0]['name'] == '甲'


def test_data_file_resolution_is_single_form(tmp_path):
    """磁盘上只有 .json 一种形态：信封与明文共用一个文件名，不存在第二副本可回退。"""
    from fund_advisor_paths import resolve_data_file

    plain = tmp_path / 'x.json'
    plain.write_text('{}', encoding='utf-8')
    assert resolve_data_file(plain) == plain
    plain.unlink()
    assert resolve_data_file(plain) is None


def test_refresh_keeps_envelope_layout(tmp_path):
    """产品库是信封态时，刷新后仍然写信封，不会让包体翻倍。"""
    from fund_advisor_paths import pack_text

    rows = [{'code': '000001', 'name': '甲', 'type': '股票型'}]
    payload = to_columnar(rows, ['code', 'name', 'type'], {'type': 'products', 'count': 1})
    (tmp_path / 'fund_products.json').write_text(
        pack_text(json.dumps(payload, ensure_ascii=False).encode('utf-8')),
        encoding='utf-8')

    summary = pm.merge_into_products([{'code': '000001', 'nav': 1.23, 'perf_1y': 4.5}],
                                     data_dir=tmp_path)
    assert summary['written'] is True
    assert summary['stored_as'] == 'json.envelope'
    text = (tmp_path / 'fund_products.json').read_text(encoding='utf-8')
    assert text.startswith('{"_enc"')
    assert '甲' not in text  # 正文已是 base64，不再有裸明文汉字
    assert not (tmp_path / 'fund_products.json.gz').exists()


def test_refresh_from_envelope_leaves_no_bak(tmp_path):
    """分发态是信封时，刷新也不能留下明文/.bak 副本。

    v12.4 实测：一次 products 刷新在 data/ 留下 8.5MB 的旧副本，包体照样被顶过
    10MB 上传上限。信封态下两份大表副本的代价一样致命，写完必须只有一份。
    """
    from fund_advisor_paths import pack_text

    rows = [{'code': '000001', 'name': '甲', 'type': '股票型'}]
    payload = to_columnar(rows, ['code', 'name', 'type'], {'type': 'products', 'count': 1})
    blob = pack_text(json.dumps(payload, ensure_ascii=False).encode('utf-8'))
    (tmp_path / 'fund_products.json').write_text(blob, encoding='utf-8')

    summary = pm.merge_into_products([{'code': '000001', 'nav': 1.23, 'perf_1y': 4.5}],
                                     data_dir=tmp_path)
    assert summary['stored_as'] == 'json.envelope'
    assert (tmp_path / 'fund_products.json').read_text(encoding='utf-8').startswith('{"_enc"')
    assert list(tmp_path.glob('*.bak')) == []
    assert list(tmp_path.glob('*.tmp')) == []


def test_clean_py_prunes_stranded_bak(tmp_path):
    """原子写盘失败留下的 .bak 由 clean.py 的 ``*.bak`` 规则兜住，不会进包。"""
    sys.path.insert(0, str(ROOT))
    import clean

    assert "*.bak" in clean.DATA_FILE_GLOBS


def test_shipped_product_catalog_not_duplicated():
    """产品库只保留一份（明文或 .gz 二选一），且 data/ 不留 .bak 旧副本。"""
    plain = ROOT / 'data' / 'fund_products.json'
    gz = ROOT / 'data' / 'fund_products.json.gz'
    assert plain.exists() or gz.exists()
    assert not (plain.exists() and gz.exists()), '明文与压缩副本同时在，包体会翻倍'
    assert list((ROOT / 'data').glob('*.bak')) == [], '.bak 是刷新残留的明文旧副本，不入包'


def test_quality_audit_reads_compressed_catalog():
    """质量审计在 .json.gz 分发态下仍能数出完整产品数（不因压缩判成缺失）。"""
    from data_collection.data_quality import audit

    report = audit(write=False)
    assert report["counts"]["products"] >= 27000
    assert report["counts"]["news"] >= 1000
    assert report["status"] != "unusable"
