# -*- coding: utf-8 -*-
"""watchlist.py — 目标产品（关注池）管理，本地存储 data/watchlist.json

目标产品 = 客户关注但未必持有的基金。支持备注/标签/目标收益/价格提醒线，
list 时自动富化（基金名称/经理/公司/最新季报观点季度），供知识库同步与
投顾对话直接引用。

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

from fund_advisor_paths import DATA_DIR, data_quarter, load_json_data  # noqa: E402

FILENAME = 'watchlist.json'
PRIORITIES = ('高', '中', '低')


def _today() -> str:
    return datetime.date.today().isoformat()


def _path(data_dir=None):
    return (os.path.join(str(data_dir), FILENAME) if data_dir
            else str(DATA_DIR / FILENAME))


def _load(data_dir=None) -> Dict[str, Any]:
    p = _path(data_dir)
    if not os.path.exists(p):
        return {'items': [], 'meta': {'count': 0, 'updated': ''}}
    try:
        with open(p, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError, ValueError):
        return {'items': [], 'meta': {'count': 0, 'updated': ''}}
    if not isinstance(data, dict) or not isinstance(data.get('items'), list):
        return {'items': [], 'meta': {'count': 0, 'updated': ''}}
    return data


def _save(data: Dict[str, Any], data_dir=None) -> None:
    data['meta'] = {'count': len(data['items']), 'updated': _today(),
                    'quarter': data_quarter(data_dir)}
    p = _path(data_dir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _valid_code(code: str) -> bool:
    return bool(re.fullmatch(r'\d{6}', str(code or '').strip()))


def fund_name_of(code: str, data_dir=None) -> str:
    """从本地产品目录反查基金名称（列式透明解码）；未收录返回 ''。"""
    try:
        data = load_json_data(
            os.path.join(str(data_dir), 'fund_products.json') if data_dir
            else 'fund_products.json')
    except (FileNotFoundError, json.JSONDecodeError, OSError, ValueError):
        return ''
    code = str(code).strip()
    for it in data.get('items', []):
        if str(it.get('code', '')).zfill(6) == code:
            return it.get('name', '') or ''
    return ''


def _find(items: List[Dict], code: str) -> Optional[Dict]:
    code = str(code).strip()
    return next((it for it in items if it.get('fund_code') == code), None)


def add_item(fund_code: str, note: str = '', tags: Optional[List[str]] = None,
             priority: str = '中', target_return: Optional[float] = None,
             alert_above: Optional[float] = None, alert_below: Optional[float] = None,
             data_dir=None) -> Dict[str, Any]:
    """添加目标产品；同代码重复添加 = 更新备注等字段（幂等，不产生重复行）。
    代码自动 zfill 补齐 6 位（'1924' → '001924'）。"""
    fund_code = str(fund_code or '').strip().zfill(6)
    if not _valid_code(fund_code):
        return {'success': False, 'error': f'基金代码须为 6 位数字：{fund_code!r}'}
    if priority not in PRIORITIES:
        priority = '中'
    data = _load(data_dir)
    item = _find(data['items'], fund_code)
    if item is None:
        item = {'fund_code': fund_code,
                'fund_name': fund_name_of(fund_code, data_dir),
                'added': _today(), 'note': '', 'tags': [],
                'priority': '中', 'target_return': None,
                'alert_above': None, 'alert_below': None}
        data['items'].append(item)
        action = 'added'
    else:
        action = 'updated'
    if note:
        item['note'] = note
    if tags:
        item['tags'] = sorted(set(item.get('tags') or []) | set(tags))
    item['priority'] = priority
    if target_return is not None:
        item['target_return'] = float(target_return)
    if alert_above is not None:
        item['alert_above'] = float(alert_above)
    if alert_below is not None:
        item['alert_below'] = float(alert_below)
    if not item.get('fund_name'):
        item['fund_name'] = fund_name_of(fund_code, data_dir)
    _save(data, data_dir)
    return {'success': True, 'action': action, 'item': dict(item),
            'total': len(data['items'])}


def remove_item(fund_code: str, data_dir=None) -> Dict[str, Any]:
    data = _load(data_dir)
    code = str(fund_code or '').strip()
    before = len(data['items'])
    data['items'] = [it for it in data['items'] if it.get('fund_code') != code]
    if len(data['items']) == before:
        return {'success': False, 'error': f'目标产品池无 {code}'}
    _save(data, data_dir)
    return {'success': True, 'removed': code, 'total': len(data['items'])}


def update_item(fund_code: str, data_dir=None, **fields) -> Dict[str, Any]:
    """更新备注/标签/优先级/提醒线；tags 传列表整体替换。"""
    data = _load(data_dir)
    item = _find(data['items'], str(fund_code or '').strip())
    if item is None:
        return {'success': False, 'error': f'目标产品池无 {fund_code}'}
    for k in ('note', 'priority'):
        if fields.get(k) is not None:
            item[k] = fields[k] if k != 'priority' or fields[k] in PRIORITIES else item[k]
    for k in ('target_return', 'alert_above', 'alert_below'):
        if fields.get(k) is not None:
            item[k] = float(fields[k])
    if fields.get('tags') is not None:
        item['tags'] = list(dict.fromkeys(fields['tags']))
    _save(data, data_dir)
    return {'success': True, 'action': 'updated', 'item': dict(item)}


def _latest_view(code: str, data_dir=None) -> Optional[Dict[str, str]]:
    """该基金最新一条季报观点（按 report_date 取最近）。"""
    try:
        data = load_json_data(
            os.path.join(str(data_dir), 'manager_views.json') if data_dir
            else 'manager_views.json')
    except (FileNotFoundError, json.JSONDecodeError, OSError, ValueError):
        return None
    views = [v for v in (data.get('views') or []) if v.get('fund_code') == code]
    if not views:
        return None
    views.sort(key=lambda v: v.get('report_date', ''), reverse=True)
    v = views[0]
    return {'quarter': v.get('quarter', ''), 'report_date': v.get('report_date', ''),
            'manager_name': v.get('manager_name', ''),
            'snippet': (v.get('views') or '')[:120]}


def list_items(enrich: bool = True, data_dir=None) -> List[Dict[str, Any]]:
    """列出目标产品；enrich=True 时补经理观点等最新动态。"""
    items = [dict(it) for it in _load(data_dir)['items']]
    if enrich:
        for it in items:
            if not it.get('fund_name'):
                it['fund_name'] = fund_name_of(it['fund_code'], data_dir)
            it['latest_view'] = _latest_view(it['fund_code'], data_dir)
    rank = {p: i for i, p in enumerate(PRIORITIES)}
    items.sort(key=lambda it: (rank.get(it.get('priority', '中'), 1),
                               it.get('added', '')))
    return items


def clear(data_dir=None) -> Dict[str, Any]:
    data = _load(data_dir)
    n = len(data['items'])
    _save({'items': []}, data_dir)
    return {'success': True, 'cleared': n}


def summary(data_dir=None) -> Dict[str, Any]:
    items = list_items(enrich=False, data_dir=data_dir)
    by_pri: Dict[str, int] = {}
    for it in items:
        by_pri[it.get('priority', '中')] = by_pri.get(it.get('priority', '中'), 0) + 1
    return {'count': len(items), 'by_priority': by_pri,
            'codes': [it['fund_code'] for it in items]}
