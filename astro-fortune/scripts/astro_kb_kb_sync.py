# -*- coding: utf-8 -*-
"""kb_sync.py — 知识库同步引擎：目标管理 + bundle 构建 + 失败隔离

状态文件 ~/.astro-fortune/kb_state.json（环境变量 ASTRO_STATE_DIR 可覆盖
整个目录）：
  targets:    [{'name','type','path','options','created'}...]
  sync_state: {目标名: {notes/docs/memos/pages: {key: {hash,...}}}}（联网适配器幂等映射）
  last_sync:  日期

程序化入口：
  add_target / remove_target / list_targets
  build_bundle(profile, chart, forecasts, ...)  # → 渲染好的知识库 bundle
  run_sync(targets, bundle)                     # 逐目标同步（失败隔离）
  sync(profile, chart, forecasts)               # 一站式：bundle + 同步 + 状态落盘
"""
from __future__ import annotations

import datetime
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True

_SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import astro_kb_astro_store as astro_store  # noqa: E402
import astro_kb_kb_adapters as kb_adapters  # noqa: E402
import astro_kb_kb_render as kb_render  # noqa: E402

STATE_FILE = 'kb_state.json'
DEFAULT_STATE_DIR = os.path.join(os.path.expanduser('~'), '.astro-fortune')
SECRET_KEY_RE = re.compile(r'token|secret|passw|api[_-]?key|webhook', re.I)


def mask_options(opts: Dict[str, str]) -> Dict[str, str]:
    """凭证类选项脱敏后再回显（token 不进终端历史/日志）。

    kb_state.json 里仍存原值——同步时要用；那是用户自己状态目录下的本地文件。
    """
    out = {}
    for k, v in (opts or {}).items():
        s = str(v)
        if not SECRET_KEY_RE.search(k):
            out[k] = s
        elif len(s) > 6:
            out[k] = f'{s[:3]}……{s[-2:]}（已脱敏）'
        else:
            out[k] = '（已脱敏）'
    return out


def state_dir() -> str:
    return os.environ.get('ASTRO_STATE_DIR') or DEFAULT_STATE_DIR


def _state_path() -> str:
    return os.path.join(state_dir(), STATE_FILE)


def _today() -> str:
    return datetime.date.today().isoformat()


def load_state() -> Dict[str, Any]:
    p = _state_path()
    if not os.path.exists(p):
        return {'targets': [], 'sync_state': {}, 'last_sync': ''}
    try:
        with open(p, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError, ValueError):
        return {'targets': [], 'sync_state': {}, 'last_sync': ''}
    if not isinstance(data, dict):
        return {'targets': [], 'sync_state': {}, 'last_sync': ''}
    data.setdefault('targets', [])
    data.setdefault('sync_state', {})
    return data


def save_state(state: Dict[str, Any]) -> None:
    p = _state_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------- 目标管理
def add_target(name: str, type_: str, path: str = '',
               options: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    name = str(name or '').strip()
    if not name:
        return {'success': False, 'error': '目标名称不能为空'}
    if type_ not in kb_adapters.TARGET_TYPES:
        return {'success': False,
                'error': f'未知类型 {type_}，支持：{"/".join(kb_adapters.TARGET_TYPES)}'}
    if type_ not in kb_adapters.NET_TYPES and not path:
        return {'success': False, 'error': f'{type_} 目标需要 path（目录或 sqlite 文件）'}
    st = load_state()
    if any(t['name'] == name for t in st['targets']):
        return {'success': False, 'error': f'目标 {name} 已存在（remove 后可重建）'}
    st['targets'].append({'name': name, 'type': type_, 'path': path or '',
                          'options': dict(options or {}), 'created': _today()})
    save_state(st)
    saved = st['targets'][-1]
    return {'success': True,
            'target': {**saved, 'options': mask_options(saved['options'])},
            'total': len(st['targets'])}


def remove_target(name: str) -> Dict[str, Any]:
    st = load_state()
    before = len(st['targets'])
    st['targets'] = [t for t in st['targets'] if t['name'] != name]
    st['sync_state'].pop(name, None)
    if len(st['targets']) == before:
        return {'success': False, 'error': f'未找到目标 {name}'}
    save_state(st)
    return {'success': True, 'removed': name, 'total': len(st['targets'])}


def list_targets() -> List[Dict[str, Any]]:
    out = []
    for t in load_state()['targets']:
        out.append({'name': t['name'], 'type': t['type'],
                    'path': t.get('path') or '',
                    'options': mask_options(t.get('options') or {}),
                    'created': t.get('created', ''),
                    'net': t['type'] in kb_adapters.NET_TYPES})
    return out


# ---------------------------------------------------------------- bundle 构建
def build_bundle(profile: Dict, chart: Dict, forecasts: Dict,
                 what: Optional[List[str]] = None,
                 start_date: str = '') -> Dict[str, Any]:
    """星盘+运势 → 知识库 bundle。

    what 子集（默认全部）：checks（星盘卡+运势卡）/ digest（日报）/ moc。
    空守卫：forecasts 为空且 chart 为 None → 返回 {}。
    """
    what = what or ['checks', 'digest', 'moc']
    key = astro_store.profile_key(profile.get('name'), profile.get('birth'),
                                  profile.get('city'))
    start_date = start_date or _today()
    meta = {'start_date': start_date, 'generated': _today(),
            'profile_key': key, 'name': profile.get('name') or '用户'}
    bundle: Dict[str, Any] = {'meta': meta, 'payload': {
        'chart': {**{k: profile.get(k) for k in
                     ('name', 'birth', 'birth_time', 'city', 'lat', 'lon',
                      'gender')},
                  'sun_sign': chart['planets']['Sun']['sign'],
                  'moon_sign': chart['planets']['Moon']['sign'],
                  'asc_sign': chart.get('asc_sign') or ''} if chart else None,
        'forecasts': []}}

    cards = []
    if 'checks' in what and chart:
        cards.append({'key': f'chart:{key}',
                      'title': f'星盘档案 {profile.get("name") or "用户"}',
                      'md': kb_render.render_chart_card(profile, chart, key)})
        for period, fc in (forecasts or {}).items():
            cards.append({'key': f'forecast:{key}:{period}:{start_date}',
                          'title': f'{kb_render.PERIOD_LABEL.get(period, period)}运势 '
                                   f'{profile.get("name") or "用户"} {start_date}',
                          'md': kb_render.render_forecast_card(profile, fc, key)})
        bundle['checks'] = cards
    if 'digest' in what and forecasts and 'day' in forecasts:
        bundle['digest'] = {'date': start_date,
                            'md': kb_render.render_daily_digest(profile, forecasts,
                                                                start_date)}
    if 'moc' in what and chart:
        dates = [start_date]
        bundle['moc'] = {'md': kb_render.render_moc(
            profile.get('name') or '用户', key, dates,
            chart['planets']['Sun']['sign'])}
    if forecasts:
        for period, fc in forecasts.items():
            s = fc['scores']
            bundle['payload']['forecasts'].append({
                'profile_key': key, 'period': period, 'start_date': start_date,
                'overall': s['overall'], 'rating': s['overall_rating'],
                'confidence': s['confidence'],
                'domains': {d: s['domains'][d]['score'] for d in s['domains']},
                'key_events': fc.get('key_events', [])})
    if not bundle.get('checks') and not bundle.get('digest'):
        return {}
    return bundle


# ---------------------------------------------------------------- 同步
def run_sync(targets: List[Dict], bundle: Dict,
             sync_maps: Dict) -> Tuple[List[str], List[str], Dict[str, List[str]]]:
    """逐目标同步（失败隔离）。返回 (成功名, 失败名, {目标名: 写入明细})。"""
    ok, failed, details = [], [], {}
    for t in targets:
        try:
            files = kb_adapters.sync_target(t, bundle, sync_maps)
        except Exception as e:  # noqa: BLE001 - 失败隔离：单目标失败不拖垮其它目标
            failed.append(t['name'])
            details[t['name']] = [f'❌ {type(e).__name__}: {e}']
            continue
        ok.append(t['name'])
        details[t['name']] = [str(f) for f in files]
    return ok, failed, details


def sync(profile: Dict, chart: Dict, forecasts: Dict, target: str = '',
         what: Optional[List[str]] = None, start_date: str = '',
         targets_override: Optional[List[Dict]] = None) -> Dict[str, Any]:
    """一站式同步：构建 bundle → 推送全部（或指定）目标 → 状态落盘。

    targets_override 供测试/临时目标注入；正常走 kb_state 里登记的目标。
    """
    if targets_override is None:
        all_targets = load_state()['targets']
        if not all_targets:
            return {'success': False,
                    'error': '还没有知识库目标，先 kb_cli.py add-target 登记目标（类型支持 '
                             + '/'.join(kb_adapters.TARGET_TYPES) + '）'}
        targets = [t for t in all_targets if not target or t['name'] == target]
        if not targets:
            return {'success': False, 'error': f'未找到目标 {target}'}
    else:
        targets = [t for t in targets_override if not target or t['name'] == target]
        if not targets:
            return {'success': False, 'error': f'未找到目标 {target}'}
    bundle = build_bundle(profile, chart, forecasts, what, start_date)
    if not bundle:
        return {'success': False, 'error': '没有可写入的内容'}
    st = load_state()
    sync_maps = st.setdefault('sync_state', {})
    ok, failed, details = run_sync(targets, bundle, sync_maps)
    if ok:
        st['last_sync'] = _today()
    save_state(st)
    return {'success': bool(ok), 'ok': ok, 'failed': failed, 'details': details,
            'what': what or ['checks', 'digest', 'moc'],
            'start_date': bundle['meta']['start_date'],
            'cards': len(bundle.get('checks', []))}
