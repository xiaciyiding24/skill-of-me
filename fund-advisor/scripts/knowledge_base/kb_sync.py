# -*- coding: utf-8 -*-
"""kb_sync.py — 知识库同步引擎：目标管理 + bundle 构建 + 失败隔离 + CLI

状态文件 data/kb_state.json：
  targets:    [{'name','type','path','options','created'}...]
  sync_state: {目标名: {notes/docs/memos/pages: {key: {hash,...}}}}（联网适配器幂等映射）
  last_sync:  日期

用法：
  python scripts/knowledge_base/kb_sync.py add-target --name 我的库 --type obsidian --path "D:/ObsidianVault/基金"
  python scripts/knowledge_base/kb_sync.py add-target --name ima笔记 --type ima
  python scripts/knowledge_base/kb_sync.py list-targets
  python scripts/knowledge_base/kb_sync.py remove-target --name 我的库
  python scripts/knowledge_base/kb_sync.py sync [--target 我的库] [--what funds,portfolios,watchlist] [--fund 001924,017424]
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True

_SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from fund_advisor_paths import DATA_DIR  # noqa: E402
from knowledge_base import kb_adapters, kb_render, portfolio_store, watchlist  # noqa: E402

STATE_FILE = 'kb_state.json'
WHAT_ALL = ['funds', 'portfolios', 'watchlist']


def _today() -> str:
    return datetime.date.today().isoformat()


def _state_path(data_dir=None) -> str:
    return (os.path.join(str(data_dir), STATE_FILE) if data_dir
            else str(DATA_DIR / STATE_FILE))


def load_state(data_dir=None) -> Dict[str, Any]:
    p = _state_path(data_dir)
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


def save_state(state: Dict[str, Any], data_dir=None) -> None:
    p = _state_path(data_dir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------- 目标管理
def add_target(name: str, type_: str, path: str = '',
               options: Optional[Dict[str, str]] = None, data_dir=None) -> Dict[str, Any]:
    name = str(name or '').strip()
    if not name:
        return {'success': False, 'error': '目标名称不能为空'}
    if type_ not in kb_adapters.TARGET_TYPES:
        return {'success': False,
                'error': f'未知类型 {type_}，支持：{"/".join(kb_adapters.TARGET_TYPES)}'}
    if type_ not in kb_adapters.NET_TYPES and not path:
        return {'success': False, 'error': f'{type_} 目标需要 path（目录或 sqlite 文件）'}
    st = load_state(data_dir)
    if any(t['name'] == name for t in st['targets']):
        return {'success': False, 'error': f'目标 {name} 已存在（remove 后可重建）'}
    st['targets'].append({'name': name, 'type': type_, 'path': path or '',
                          'options': dict(options or {}), 'created': _today()})
    save_state(st, data_dir)
    return {'success': True, 'target': st['targets'][-1], 'total': len(st['targets'])}


def remove_target(name: str, data_dir=None) -> Dict[str, Any]:
    st = load_state(data_dir)
    before = len(st['targets'])
    st['targets'] = [t for t in st['targets'] if t['name'] != name]
    st['sync_state'].pop(name, None)
    if len(st['targets']) == before:
        return {'success': False, 'error': f'未找到目标 {name}'}
    save_state(st, data_dir)
    return {'success': True, 'removed': name, 'total': len(st['targets'])}


def list_targets(data_dir=None) -> List[Dict[str, Any]]:
    out = []
    for t in load_state(data_dir)['targets']:
        out.append({'name': t['name'], 'type': t['type'],
                    'path': t.get('path') or '', 'options': t.get('options') or {},
                    'created': t.get('created', ''),
                    'net': t['type'] in kb_adapters.NET_TYPES})
    return out


# ---------------------------------------------------------------- bundle 构建
def _collect_fund_codes(fund_codes: Optional[List[str]], data_dir=None) -> List[str]:
    """基金卡片来源：显式指定 ∪ 目标产品池 ∪ 各组合持仓（去重保序）。"""
    codes: List[str] = []
    seen = set()

    def add(c):
        c = str(c or '').strip().zfill(6)
        if c and c not in seen:
            seen.add(c)
            codes.append(c)

    for c in fund_codes or []:
        add(c)
    for it in watchlist.list_items(enrich=False, data_dir=data_dir):
        add(it.get('fund_code'))
    for pf in portfolio_store.list_portfolios(data_dir=data_dir):
        full = portfolio_store.get_portfolio(pf['name'], enrich=False, data_dir=data_dir)
        for pos in (full or {}).get('positions', []):
            add(pos.get('fund_code'))
    return codes


def build_bundle(what: Optional[List[str]] = None,
                 fund_codes: Optional[List[str]] = None,
                 data_dir=None) -> Dict[str, Any]:
    """组装同步内容。what 默认全集 ['funds','portfolios','watchlist']。"""
    what = what or list(WHAT_ALL)
    bundle: Dict[str, Any] = {'meta': {'quarter': kb_render.QUARTER,
                                       'asof': kb_render.ASOF,
                                       'generated': _today()}}
    if 'funds' in what:
        funds = []
        for code in _collect_fund_codes(fund_codes, data_dir):
            card = kb_render.fund_card(code, data_dir)
            funds.append({'code': code, 'name': card.get('name') or '',
                          'card': card,
                          'md': kb_render.render_fund_card_md(card)})
        bundle['funds'] = funds
    if 'portfolios' in what:
        portfolios = []
        for pf in portfolio_store.list_portfolios(data_dir=data_dir):
            full = portfolio_store.get_portfolio(pf['name'], enrich=True, data_dir=data_dir)
            if full:
                portfolios.append({'name': pf['name'], 'data': full,
                                   'md': kb_render.render_portfolio_md(full, data_dir)})
        bundle['portfolios'] = portfolios
    if 'watchlist' in what:
        items = watchlist.list_items(enrich=True, data_dir=data_dir)
        bundle['watchlist'] = {'items': items,
                               'md': kb_render.render_watchlist_md(items, data_dir)}
    return bundle


# ---------------------------------------------------------------- 同步
def run_sync(targets: List[Dict], bundle: Dict, sync_maps: Dict
             ) -> Tuple[List[str], List[str], Dict[str, List[str]]]:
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


def sync(target: str = '', what: Optional[List[str]] = None,
         fund_codes: Optional[List[str]] = None, data_dir=None) -> Dict[str, Any]:
    """程序化同步入口（MCP 工具用）。"""
    st = load_state(data_dir)
    if not st['targets']:
        return {'success': False,
                'error': '还没有知识库目标，先 kb_add_target（类型支持 '
                         + '/'.join(kb_adapters.TARGET_TYPES) + '）'}
    what = what or list(WHAT_ALL)
    bad = [w for w in what if w not in WHAT_ALL]
    if bad:
        return {'success': False, 'error': f'未知 what 项 {"/".join(bad)}，可选：{",".join(WHAT_ALL)}'}
    targets = [t for t in st['targets'] if not target or t['name'] == target]
    if not targets:
        return {'success': False, 'error': f'未找到目标 {target}'}
    bundle = build_bundle(what, fund_codes, data_dir)
    has_content = (bool(bundle.get('funds')) or bool(bundle.get('portfolios'))
                   or bool((bundle.get('watchlist') or {}).get('items')))
    if not has_content:
        return {'success': False,
                'error': '没有可同步的内容（目标产品池/组合为空，且未指定基金代码）'}
    sync_maps = st.setdefault('sync_state', {})
    ok, failed, details = run_sync(targets, bundle, sync_maps)
    if ok:
        st['last_sync'] = _today()
    save_state(st, data_dir)
    return {'success': bool(ok), 'ok': ok, 'failed': failed, 'details': details,
            'what': what, 'quarter': bundle['meta']['quarter']}


# ---------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='基金顾问 · 多知识库同步')
    ap.add_argument('action', choices=['add-target', 'list-targets', 'remove-target', 'sync'])
    ap.add_argument('--name')
    ap.add_argument('--type', choices=kb_adapters.TARGET_TYPES)
    ap.add_argument('--path', help='目标路径（目录或 sqlite 文件）')
    ap.add_argument('--option', action='append', default=[], help='附加选项 key=value')
    ap.add_argument('--target', help='只同步指定名称的目标（默认全部）')
    ap.add_argument('--what', help=f'同步内容子集（逗号分隔，默认 {",".join(WHAT_ALL)}）')
    ap.add_argument('--fund', help='额外生成基金卡片的代码（逗号分隔）')
    ap.add_argument('--data-dir', default=None, help='数据目录（默认 skill data/）')
    args = ap.parse_args(argv)
    try:
        if hasattr(sys.stdout, 'reconfigure'):
            sys.stdout.reconfigure(encoding='utf-8')
    except Exception:  # noqa: BLE001
        pass

    if args.action == 'add-target':
        options = {}
        for kv in args.option:
            k, _, v = kv.partition('=')
            options[k] = v
        r = add_target(args.name or '', args.type or '', args.path or '', options,
                       data_dir=args.data_dir)
        if not r['success']:
            print(f'❌ {r["error"]}')
            return 1
        print(f'✅ 已添加知识库目标 {r["target"]["name"]}（{r["target"]["type"]}）。运行 sync 开始同步。')
        return 0

    if args.action == 'list-targets':
        targets = list_targets(data_dir=args.data_dir)
        if not targets:
            print('还没有配置知识库目标。用 add-target 添加（类型支持 '
                  + '/'.join(kb_adapters.TARGET_TYPES) + '）。')
            return 0
        for t in targets:
            dest = t['path'] or t.get('options', {})
            print(f'- {t["name"]}（{t["type"]}）→ {dest}')
        return 0

    if args.action == 'remove-target':
        r = remove_target(args.name or '', data_dir=args.data_dir)
        print(('✅ 已删除。' if r['success'] else f'❌ {r["error"]}'))
        return 0 if r['success'] else 1

    # sync
    what = args.what.split(',') if args.what else None
    fund_codes = args.fund.split(',') if args.fund else None
    r = sync(target=args.target or '', what=what, fund_codes=fund_codes,
             data_dir=args.data_dir)
    if not r['success']:
        print(f'❌ {r["error"]}')
        return 1
    for name in r['ok']:
        print(f'✅ {name}：同步 {len(r["details"].get(name, []))} 项')
        for line in r['details'].get(name, [])[:20]:
            print(f'   {line}')
    for name in r['failed']:
        print(f'❌ {name}：{"；".join(r["details"].get(name, []))}')
        print('   （该目标未完成同步；其它目标不受影响。修好后重跑 sync 即可续传）')
    if r['failed']:
        print(f'\n⚠️ {len(r["failed"])} 个目标失败：{"、".join(r["failed"])}；其余已入库。')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
