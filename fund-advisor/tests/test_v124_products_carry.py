"""test_v124_products_carry.py — 全量重建不得冲掉产品业绩列

`fetch_all_products` 只能从天天基金 JS 拿到目录五列（code/name/type/pinyin/update），
净值、10 个周期收益、申购费率、R1-R5 风险等级都是后置增强列。曾按五列直接写盘，
结果每次季度全量重建都把 31 列压成 5 列，`products screen|rank|compare|detail`
与对应 4 个 MCP 工具当场失去数据。这里把回填逻辑单独钉住（它只在联网重建时才暴露）。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "data_collection"))

from data_collection.full_data_refresh import (  # noqa: E402
    _CORE_PRODUCT_COLS, merge_products_with_previous)

FRESH = [{'fund_code': '001924', 'fund_name': '华夏国企改革混合', 'fund_type': '混合型-偏股',
          'pinyin': 'hxgq'},
         {'fund_code': '110022', 'fund_name': '易方达消费行业股票', 'fund_type': '股票型',
          'pinyin': 'yfdxfy'}]

PREV = {'items': [
    {'code': '001924', 'name': '旧名', 'type': '混合型', 'pinyin': 'old', 'update': '2026-10-20',
     'nav': 1.517, 'perf_1y': -12.3, 'purchase_fee': 0.15, 'risk_level': 'R4',
     'perf_3y': None, 'risk_return_profile': ''},
    # 110022 在旧表里完全没有业绩（未进入全市场排行样本），回填后仍应为空
]}
PREV_COLS = ['code', 'name', 'type', 'pinyin', 'update', 'nav', 'perf_1y', 'perf_3y',
             'purchase_fee', 'risk_level', 'risk_return_profile']
PREV_META = {'updated': '2026-10-20', 'perf_source': 'eastmoney-rankhandler',
             'perf_updated': '2026-10-29', 'profile_enriched': 500}


def test_enriched_columns_are_carried_by_code():
    rows, cols, meta = merge_products_with_previous(FRESH, PREV, PREV_COLS, PREV_META, '2026-10-29')
    by_code = {r['code']: r for r in rows}
    assert by_code['001924']['nav'] == 1.517
    assert by_code['001924']['perf_1y'] == -12.3
    assert by_code['001924']['risk_level'] == 'R4'
    assert by_code['001924']['purchase_fee'] == 0.15
    assert 'nav' in cols and 'perf_1y' in cols and 'risk_level' in cols


def test_directory_columns_come_from_this_fetch():
    """目录列以本次采集为准，不被旧表覆盖"""
    rows, _, _ = merge_products_with_previous(FRESH, PREV, PREV_COLS, PREV_META, '2026-10-29')
    by_code = {r['code']: r for r in rows}
    assert by_code['001924']['name'] == '华夏国企改革混合'   # 旧表写的是「旧名」
    assert by_code['001924']['update'] == '2026-10-29'


def test_empty_values_are_not_carried_or_written():
    """None/空串不算数据：既不写进行，也不把整列拉进 columns"""
    rows, cols, _ = merge_products_with_previous(FRESH, PREV, PREV_COLS, PREV_META, '2026-10-29')
    assert 'perf_3y' not in cols           # 唯一有该列的行值是 None
    assert 'risk_return_profile' not in cols   # 空串
    assert 'perf_3y' not in rows[0]


def test_product_absent_from_previous_table_gets_no_invented_values():
    rows, _, _ = merge_products_with_previous(FRESH, PREV, PREV_COLS, PREV_META, '2026-10-29')
    fresh = next(r for r in rows if r['code'] == '110022')
    assert 'nav' not in fresh and 'perf_1y' not in fresh
    assert set(fresh) == set(_CORE_PRODUCT_COLS)


def test_meta_keeps_perf_provenance_and_flags_carryover():
    _, _, meta = merge_products_with_previous(FRESH, PREV, PREV_COLS, PREV_META, '2026-10-29')
    assert meta['perf_source'] == 'eastmoney-rankhandler'
    assert meta['perf_updated'] == '2026-10-29'
    assert meta['profile_enriched'] == 500
    assert meta['carried_from'] == '2026-10-20'
    assert 'products update' in meta['note']      # 口径提醒：回填不等于刷新


def test_empty_previous_table_yields_core_columns_only():
    """读不到现有表时照常出目录五列，不虚报回填，也不留 note 误导"""
    rows, cols, meta = merge_products_with_previous(FRESH, {}, [], {}, '2026-10-29')
    assert cols == list(_CORE_PRODUCT_COLS)
    assert rows[0]['name'] == '华夏国企改革混合'
    assert 'carried_from' not in meta and 'note' not in meta
