# -*- coding: utf-8 -*-
"""portfolio_store.py — 投资组合录入与管理，本地存储 data/portfolios.json

与 client_manager 的客户持仓不同：这里是**命名组合**（如「养老组合」「卫星仓」），
轻量录入基金代码+权重，用于知识库同步、组合X光透视、配置对比。

零依赖；data_dir 可注入（测试隔离）。
"""
from __future__ import annotations

import json
import os
import re
import sys
import datetime
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True

_SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from fund_advisor_paths import DATA_DIR, data_quarter  # noqa: E402
from knowledge_base import watchlist  # noqa: E402  复用基金名称反查

FILENAME = 'portfolios.json'
EPS = 1e-6


def _today() -> str:
    return datetime.date.today().isoformat()


def _path(data_dir=None):
    return (os.path.join(str(data_dir), FILENAME) if data_dir
            else str(DATA_DIR / FILENAME))


def _load(data_dir=None) -> Dict[str, Any]:
    p = _path(data_dir)
    if not os.path.exists(p):
        return {'portfolios': [], 'meta': {'count': 0, 'updated': ''}}
    try:
        with open(p, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError, ValueError):
        return {'portfolios': [], 'meta': {'count': 0, 'updated': ''}}
    if not isinstance(data, dict) or not isinstance(data.get('portfolios'), list):
        return {'portfolios': [], 'meta': {'count': 0, 'updated': ''}}
    return data


def _save(data: Dict[str, Any], data_dir=None) -> None:
    data['meta'] = {'count': len(data['portfolios']), 'updated': _today(),
                    'quarter': data_quarter(data_dir)}
    p = _path(data_dir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _valid_code(code: str) -> bool:
    return bool(re.fullmatch(r'\d{6}', str(code or '').strip()))


def _find(data: Dict[str, Any], name: str) -> Optional[Dict[str, Any]]:
    return next((p for p in data['portfolios'] if p.get('name') == name), None)


def _normalize_position(pos: Dict[str, Any], data_dir=None) -> Dict[str, Any]:
    code = str(pos.get('fund_code') or pos.get('code') or '').strip().zfill(6)
    weight = float(pos.get('weight', 0) or 0)
    return {'fund_code': code,
            'fund_name': pos.get('fund_name') or watchlist.fund_name_of(code, data_dir),
            'weight': round(weight, 4),
            'note': pos.get('note', '')}


def _validate_positions(positions: List[Dict[str, Any]]) -> Optional[str]:
    seen = set()
    total = 0.0
    for p in positions:
        code = str(p.get('fund_code') or p.get('code') or '').strip()
        if not _valid_code(code):
            return f'基金代码须为 6 位数字：{code!r}'
        if code in seen:
            return f'组合内基金代码重复：{code}'
        seen.add(code)
        w = float(p.get('weight', 0) or 0)
        if w <= 0 or w > 100:
            return f'权重须在 (0, 100] 区间：{code} = {w}'
        total += w
    if total > 100 + EPS:
        return f'权重合计 {total:.2f}% 超过 100%'
    return None


def create_portfolio(name: str, positions: Optional[List[Dict[str, Any]]] = None,
                     note: str = '', tags: Optional[List[str]] = None,
                     data_dir=None) -> Dict[str, Any]:
    """新建组合；同名视为冲突（先 delete 再建）。positions 权重合计 ≤100%，
    不足 100% 的部分视为现金/货币仓位并在结果中标注 cash_weight。"""
    name = str(name or '').strip()
    if not name:
        return {'success': False, 'error': '组合名称不能为空'}
    data = _load(data_dir)
    if _find(data, name) is not None:
        return {'success': False, 'error': f'组合 {name} 已存在（可先 delete 再建）'}
    positions = positions or []
    err = _validate_positions(positions)
    if err:
        return {'success': False, 'error': err}
    pf = {'name': name, 'created': _today(), 'updated': _today(),
          'note': note, 'tags': list(tags or []),
          'positions': [_normalize_position(p, data_dir) for p in positions]}
    data['portfolios'].append(pf)
    _save(data, data_dir)
    return {'success': True, 'portfolio': dict(pf),
            'cash_weight': round(100 - sum(p['weight'] for p in pf['positions']), 4)}


def delete_portfolio(name: str, data_dir=None) -> Dict[str, Any]:
    data = _load(data_dir)
    before = len(data['portfolios'])
    data['portfolios'] = [p for p in data['portfolios'] if p.get('name') != name]
    if len(data['portfolios']) == before:
        return {'success': False, 'error': f'未找到组合 {name}'}
    _save(data, data_dir)
    return {'success': True, 'deleted': name, 'total': len(data['portfolios'])}


def add_position(name: str, fund_code: str, weight: float, note: str = '',
                 data_dir=None) -> Dict[str, Any]:
    """向组合加一只基金；同代码 = 调权重（幂等）。校验合计 ≤100%。"""
    data = _load(data_dir)
    pf = _find(data, name)
    if pf is None:
        return {'success': False, 'error': f'未找到组合 {name}'}
    code = str(fund_code or '').strip()
    candidate = [dict(p) for p in pf['positions'] if p['fund_code'] != code]
    candidate.append({'fund_code': code, 'weight': weight, 'note': note})
    err = _validate_positions(candidate)
    if err:
        return {'success': False, 'error': err}
    action = 'updated' if any(p['fund_code'] == code for p in pf['positions']) else 'added'
    pf['positions'] = [_normalize_position(p, data_dir) for p in candidate]
    pf['updated'] = _today()
    _save(data, data_dir)
    return {'success': True, 'action': action,
            'cash_weight': round(100 - sum(p['weight'] for p in pf['positions']), 4)}


def remove_position(name: str, fund_code: str, data_dir=None) -> Dict[str, Any]:
    data = _load(data_dir)
    pf = _find(data, name)
    if pf is None:
        return {'success': False, 'error': f'未找到组合 {name}'}
    code = str(fund_code or '').strip().zfill(6)
    before = len(pf['positions'])
    pf['positions'] = [p for p in pf['positions'] if p['fund_code'] != code]
    if len(pf['positions']) == before:
        return {'success': False, 'error': f'组合 {name} 无持仓 {code}'}
    pf['updated'] = _today()
    _save(data, data_dir)
    return {'success': True, 'removed': code,
            'cash_weight': round(100 - sum(p['weight'] for p in pf['positions']), 4)}


def list_portfolios(data_dir=None) -> List[Dict[str, Any]]:
    """组合清单（轻量：名称/只数/权重合计/更新时间）。"""
    out = []
    for pf in _load(data_dir)['portfolios']:
        invested = round(sum(p.get('weight', 0) for p in pf.get('positions', [])), 4)
        out.append({'name': pf.get('name'), 'fund_count': len(pf.get('positions', [])),
                    'invested_weight': invested,
                    'cash_weight': round(100 - invested, 4),
                    'updated': pf.get('updated', ''), 'note': pf.get('note', ''),
                    'tags': pf.get('tags', [])})
    return out


def get_portfolio(name: str, enrich: bool = True, data_dir=None) -> Optional[Dict[str, Any]]:
    """取组合详情；enrich=True 时补基金名称与最新季报观点季度。"""
    pf = _find(_load(data_dir), name)
    if pf is None:
        return None
    pf = json.loads(json.dumps(pf, ensure_ascii=False))  # 深拷贝，防改穿
    if enrich:
        for p in pf.get('positions', []):
            if not p.get('fund_name'):
                p['fund_name'] = watchlist.fund_name_of(p['fund_code'], data_dir)
            v = watchlist._latest_view(p['fund_code'], data_dir)
            p['latest_view_quarter'] = (v or {}).get('quarter', '')
    invested = round(sum(p.get('weight', 0) for p in pf.get('positions', [])), 4)
    pf['invested_weight'] = invested
    pf['cash_weight'] = round(100 - invested, 4)
    return pf
