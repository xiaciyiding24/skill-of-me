# -*- coding: utf-8 -*-
"""kb_reader.py — 从知识库读回基金/组合/目标产品信息

支持读取的类型：
  markdown / obsidian  解析 frontmatter + 正文（基金卡片按 code 定位文件名；
                       组合解析持仓表；目标产品解析勾选行）
  json                 读 fund_advisor_bundle.json
  csv                  读 funds.csv / portfolios.csv / positions.csv / watchlist.csv
  sqlite               查 fund_cards / portfolios / positions / watchlist 表
  ima                  标题搜索 + get_doc_content 取正文再按 md 解析（联网）
  yuque                按 sync_state 里的 slug 拉原文再解析（联网）
  siyuan               按 sync_state 里的 doc_id 导出 md 再解析（需本地思源在跑）
  notion / flomo       不支持读回（notion 块结构不适合全文契约；flomo 无读取 API），
                       调用时返回明确错误说明。

解析契约 = kb_render 的渲染格式（frontmatter/持仓表/目标产品行）。
"""
from __future__ import annotations

import csv
import glob
import json
import os
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True

_SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from knowledge_base import kb_http, portfolio_store  # noqa: E402


# ---------------------------------------------------------------- Markdown 解析
def parse_frontmatter(md: str) -> Tuple[Dict[str, Any], str]:
    """解析 kb_render._fm 产出的极简 frontmatter。返回 (meta, 正文)。"""
    meta: Dict[str, Any] = {}
    if not md.startswith('---'):
        return meta, md
    end = md.find('\n---', 3)
    if end == -1:
        return meta, md
    body = md[end + 4:].lstrip('\n')
    key = None
    for line in md[3:end].strip().splitlines():
        if line.startswith('  - ') and key:
            if not isinstance(meta.get(key), list):
                meta[key] = []
            meta[key].append(line[4:].strip())
            continue
        m = re.match(r'^([A-Za-z_][\w]*):\s*(.*)$', line)
        if m:
            key = m.group(1)
            val = m.group(2).strip().strip('"')
            # 空值键 = 列表头（_fm 渲染空值标量时会跳过，故空值只会是列表）
            meta[key] = [] if val == '' else val
    return meta, body


def parse_portfolio_md(md: str) -> Dict[str, Any]:
    """解析组合文档：frontmatter + 持仓表 `| 代码 | 名称 | 权重% | 备注 |`。"""
    meta, body = parse_frontmatter(md)
    positions = []
    for line in body.splitlines():
        line = line.strip()
        if not (line.startswith('|') and line.endswith('|')):
            continue
        cells = [c.strip() for c in line.strip('|').split('|')]
        if len(cells) < 3 or cells[0] in ('基金代码', '---', '—'):
            continue
        if set(cells[0]) <= set('-: '):
            continue
        code = cells[0]
        if not re.fullmatch(r'\d{6}', code):
            continue
        try:
            weight = float(cells[2].rstrip('%'))
        except (ValueError, IndexError):
            weight = 0.0
        positions.append({'fund_code': code, 'fund_name': cells[1],
                          'weight': weight,
                          'note': cells[3] if len(cells) > 3 else ''})
    return {'name': meta.get('name', ''), 'note': meta.get('note', ''),
            'quarter': meta.get('quarter', ''), 'updated': meta.get('updated', ''),
            'positions': positions, 'meta': meta}


def parse_watchlist_md(md: str) -> List[Dict[str, Any]]:
    """解析目标产品行 `- [ ] 000001 名称｜优先级｜备注 #tag`。"""
    items = []
    for line in md.splitlines():
        m = re.match(r'^- \[[ xX]\] (\d{6})\s*([^｜]*)｜([^｜]*)｜(.*)$', line.strip())
        if not m:
            continue
        code, name, pri, rest = m.group(1), m.group(2).strip(), m.group(3).strip(), m.group(4)
        tags = re.findall(r'#([^\s#]+)', rest)
        note = re.sub(r'(\s*#[^\s#]+)+\s*$', '', rest).strip()
        items.append({'fund_code': code, 'fund_name': name, 'priority': pri or '中',
                      'note': note, 'tags': tags})
    return items


def parse_fund_card_md(md: str) -> Dict[str, Any]:
    """解析基金卡片：frontmatter + 重仓表 + 观点摘录。"""
    meta, body = parse_frontmatter(md)
    stocks = []
    for line in body.splitlines():
        line = line.strip()
        if not (line.startswith('|') and line.endswith('|')):
            continue
        cells = [c.strip() for c in line.strip('|').split('|')]
        if len(cells) < 3 or cells[0] in ('股票代码',) or set(cells[0]) <= set('-: '):
            continue
        if not re.fullmatch(r'\d{6}', cells[0]):
            continue
        try:
            w = float(cells[2])
        except (ValueError, IndexError):
            w = 0.0
        positions_name = cells[1] if len(cells) > 1 else ''
        stocks.append({'stock_code': cells[0], 'stock_name': positions_name, 'weight': w})
    view_m = re.search(r'## 最新季报观点\s*\n+(?:- [^\n]*\n)?\s*> ([^\n]*)', body)
    return {'code': meta.get('code', ''), 'name': meta.get('name', ''),
            'type': meta.get('fund_type', ''), 'manager': meta.get('manager', ''),
            'company': meta.get('company', ''), 'quarter': meta.get('quarter', ''),
            'degraded': str(meta.get('degraded', '')).lower() == 'true',
            'top_holdings': stocks,
            'view_snippet': view_m.group(1).rstrip('…') if view_m else '',
            'meta': meta}


# ---------------------------------------------------------------- 本地目标读取
def _read_local_md(target: Dict, kind: str, key: str) -> Optional[str]:
    root = target.get('path') or ''
    if kind == 'fund':
        for p in glob.glob(os.path.join(root, '基金卡片', f'{key}*.md')):
            with open(p, 'r', encoding='utf-8') as f:
                return f.read()
        return None
    if kind == 'portfolio':
        p = os.path.join(root, '组合', f'{key}.md')
    else:  # watchlist
        p = os.path.join(root, '目标产品.md')
    if not os.path.exists(p):
        return None
    with open(p, 'r', encoding='utf-8') as f:
        return f.read()


def _read_json_bundle(target: Dict) -> Optional[Dict]:
    p = os.path.join(target.get('path') or '', 'fund_advisor_bundle.json')
    if not os.path.exists(p):
        return None
    try:
        with open(p, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError, ValueError):
        return None


def _read_csv_rows(target: Dict, fname: str) -> List[Dict[str, str]]:
    p = os.path.join(target.get('path') or '', fname)
    if not os.path.exists(p):
        return []
    with open(p, 'r', encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def _sqlite_conn(target: Dict) -> sqlite3.Connection:
    conn = sqlite3.connect(target['path'])
    conn.row_factory = sqlite3.Row
    return conn


# ---------------------------------------------------------------- 读取 API
UNSUPPORTED_READ = ('notion', 'flomo')


def _unsupported(target: Dict) -> Dict[str, Any]:
    return {'success': False,
            'error': f'{target.get("type")} 目标不支持读回'
                     '（notion 为块结构、flomo 无读取 API）；请用 markdown/json/sqlite/ima 等类型'}


def read_fund_card(fund_code: str, target: Dict, sync_maps: Optional[Dict] = None
                   ) -> Dict[str, Any]:
    """按基金代码从目标知识库读回基金卡片。"""
    code = str(fund_code or '').strip().zfill(6)
    t = target.get('type')
    if t in UNSUPPORTED_READ:
        return _unsupported(target)
    if t in ('markdown', 'obsidian'):
        md = _read_local_md(target, 'fund', code)
        if md is None:
            return {'success': False, 'error': f'目标 {target.get("name")} 中未找到基金 {code} 的卡片'}
        return {'success': True, 'source': t, 'card': parse_fund_card_md(md)}
    if t == 'json':
        bundle = _read_json_bundle(target) or {}
        for f in bundle.get('funds', []):
            if f.get('code') == code:
                return {'success': True, 'source': 'json',
                        'card': parse_fund_card_md(f.get('md', '')), 'raw': f.get('card')}
        return {'success': False, 'error': f'bundle 中无基金 {code}'}
    if t == 'csv':
        for row in _read_csv_rows(target, 'funds.csv'):
            if str(row.get('code', '')).zfill(6) == code:
                return {'success': True, 'source': 'csv', 'card': dict(row)}
        return {'success': False, 'error': f'funds.csv 中无基金 {code}'}
    if t == 'sqlite':
        if not os.path.exists(target.get('path') or ''):
            return {'success': False, 'error': f'sqlite 文件不存在：{target.get("path")}'}
        conn = _sqlite_conn(target)
        try:
            row = conn.execute('SELECT * FROM fund_cards WHERE code=?', (code,)).fetchone()
            if not row:
                return {'success': False, 'error': f'sqlite 中无基金 {code}'}
            d = dict(row)
            return {'success': True, 'source': 'sqlite',
                    'card': parse_fund_card_md(d.pop('md', '')), 'row': d}
        finally:
            conn.close()
    # 联网类型：先取 md 再按 markdown 解析
    md = _fetch_remote_doc(target, f'fund:{code}', code)
    if md is None:
        return {'success': False,
                'error': f'未能从 {t} 读到基金 {code}（需先 sync 过，或有搜索权限）'}
    return {'success': True, 'source': t, 'card': parse_fund_card_md(md)}


def read_portfolio(name: str, target: Dict, sync_maps: Optional[Dict] = None
                   ) -> Dict[str, Any]:
    """按组合名从目标知识库读回组合。"""
    t = target.get('type')
    if t in UNSUPPORTED_READ:
        return _unsupported(target)
    if t in ('markdown', 'obsidian'):
        md = _read_local_md(target, 'portfolio', name)
        if md is None:
            return {'success': False, 'error': f'目标 {target.get("name")} 中未找到组合 {name}'}
        return {'success': True, 'source': t, 'portfolio': parse_portfolio_md(md)}
    if t == 'json':
        bundle = _read_json_bundle(target) or {}
        for p in bundle.get('portfolios', []):
            if p.get('name') == name:
                return {'success': True, 'source': 'json',
                        'portfolio': parse_portfolio_md(p.get('md', '')), 'raw': p.get('data')}
        return {'success': False, 'error': f'bundle 中无组合 {name}'}
    if t == 'csv':
        pfs = _read_csv_rows(target, 'portfolios.csv')
        hit = next((r for r in pfs if r.get('name') == name), None)
        if not hit:
            return {'success': False, 'error': f'portfolios.csv 中无组合 {name}'}
        positions = [{'fund_code': str(r.get('fund_code', '')).zfill(6),
                      'fund_name': r.get('fund_name', ''),
                      'weight': float(r.get('weight') or 0),
                      'note': r.get('note', '')}
                     for r in _read_csv_rows(target, 'positions.csv')
                     if r.get('portfolio') == name]
        return {'success': True, 'source': 'csv',
                'portfolio': {'name': name, 'note': hit.get('note', ''),
                              'positions': positions}}
    if t == 'sqlite':
        if not os.path.exists(target.get('path') or ''):
            return {'success': False, 'error': f'sqlite 文件不存在：{target.get("path")}'}
        conn = _sqlite_conn(target)
        try:
            row = conn.execute('SELECT * FROM portfolios WHERE name=?', (name,)).fetchone()
            if not row:
                return {'success': False, 'error': f'sqlite 中无组合 {name}'}
            positions = [dict(r) for r in conn.execute(
                'SELECT fund_code, fund_name, weight, note FROM positions WHERE portfolio=?',
                (name,)).fetchall()]
            return {'success': True, 'source': 'sqlite',
                    'portfolio': {'name': name, 'note': row['note'],
                                  'updated': row['updated'], 'positions': positions}}
        finally:
            conn.close()
    md = _fetch_remote_doc(target, f'portfolio:{name}', name)
    if md is None:
        return {'success': False,
                'error': f'未能从 {t} 读到组合 {name}（需先 sync 过，或有搜索权限）'}
    return {'success': True, 'source': t, 'portfolio': parse_portfolio_md(md)}


def read_watchlist(target: Dict) -> Dict[str, Any]:
    """从目标知识库读回目标产品池。"""
    t = target.get('type')
    if t in UNSUPPORTED_READ:
        return _unsupported(target)
    if t in ('markdown', 'obsidian'):
        md = _read_local_md(target, 'watchlist', '')
        if md is None:
            return {'success': False, 'error': f'目标 {target.get("name")} 中未找到目标产品.md'}
        return {'success': True, 'source': t, 'items': parse_watchlist_md(md)}
    if t == 'json':
        bundle = _read_json_bundle(target) or {}
        items = (bundle.get('watchlist') or {}).get('items')
        if items is None:
            return {'success': False, 'error': 'bundle 中无 watchlist'}
        return {'success': True, 'source': 'json', 'items': items}
    if t == 'csv':
        rows = _read_csv_rows(target, 'watchlist.csv')
        return {'success': True, 'source': 'csv',
                'items': [{'fund_code': str(r.get('fund_code', '')).zfill(6),
                           'fund_name': r.get('fund_name', ''),
                           'priority': r.get('priority', '中'),
                           'note': r.get('note', ''),
                           'tags': [x for x in (r.get('tags') or '').split('|') if x],
                           'added': r.get('added', '')} for r in rows]}
    if t == 'sqlite':
        if not os.path.exists(target.get('path') or ''):
            return {'success': False, 'error': f'sqlite 文件不存在：{target.get("path")}'}
        conn = _sqlite_conn(target)
        try:
            rows = [dict(r) for r in conn.execute('SELECT * FROM watchlist').fetchall()]
            for r in rows:
                r['tags'] = [x for x in (r.get('tags') or '').split('|') if x]
            return {'success': True, 'source': 'sqlite', 'items': rows}
        finally:
            conn.close()
    md = _fetch_remote_doc(target, 'watchlist', '目标产品池')
    if md is None:
        return {'success': False, 'error': f'未能从 {t} 读到目标产品池'}
    return {'success': True, 'source': t, 'items': parse_watchlist_md(md)}


# ---------------------------------------------------------------- 联网目标读取
def _fetch_remote_doc(target: Dict, map_key: str, query: str) -> Optional[str]:
    """联网目标取 markdown 正文：优先 sync_state 里的幂等映射，退化到搜索。"""
    from knowledge_base import ima_client, kb_sync
    t = target.get('type')
    sm = (kb_sync.load_state().get('sync_state') or {}).get(target.get('name'), {})
    if t == 'ima':
        client = ima_client.ImaClient()
        rec = (sm.get('notes') or {}).get(map_key) or {}
        if rec.get('note_id'):
            try:
                md = client.get_doc_content(rec['note_id'], plain=False)
                if md:
                    return md
            except ima_client.ImaError:
                pass
        # 退化：标题搜索（订阅库正文禁拉，个人笔记可读）
        try:
            hits = client.search_note(query)
        except ima_client.ImaError:
            return None
        if not hits:
            return None
        nid = hits[0].get('note_id') or hits[0].get('id')
        if not nid:
            return None
        try:
            return client.get_doc_content(nid, plain=False)
        except ima_client.ImaError:
            return None
    if t == 'yuque':
        from urllib.parse import quote
        token = os.environ.get('YUQUE_TOKEN')
        repo = (target.get('options') or {}).get('repo')
        rec = (sm.get('docs') or {}).get(map_key) or {}
        if not (token and repo and rec.get('slug')):
            return None
        try:
            _status, obj = kb_http.get_json(
                f'https://www.yuque.com/api/v2/repos/{quote(repo, safe="")}/docs/{rec["slug"]}',
                {'X-Auth-Token': token}, timeout=30)
        except (kb_http.HttpError, OSError):
            return None
        return ((obj.get('data') or {}).get('body') if isinstance(obj, dict) else None)
    if t == 'siyuan':
        opts = target.get('options') or {}
        endpoint = (opts.get('endpoint') or os.environ.get('SIYUAN_ENDPOINT')
                    or 'http://127.0.0.1:6806').rstrip('/')
        rec = (sm.get('docs') or {}).get(map_key) or {}
        if not rec.get('doc_id'):
            return None
        headers = {}
        token = opts.get('token') or os.environ.get('SIYUAN_TOKEN')
        if token:
            headers['Authorization'] = f'Token {token}'
        try:
            _status, obj = kb_http.post_json(endpoint + '/api/export/exportMdContent',
                                             {'id': rec['doc_id']}, headers, timeout=15)
        except (kb_http.HttpError, OSError):
            return None
        if isinstance(obj, dict) and obj.get('code') == 0:
            return (obj.get('data') or {}).get('content')
    return None


def search_kb(query: str, target: Dict) -> Dict[str, Any]:
    """知识库搜索：本地类型按文件名/内容 grep，ima 走标题搜索。"""
    t = target.get('type')
    if t in ('markdown', 'obsidian'):
        root = target.get('path') or ''
        hits = []
        for p in glob.glob(os.path.join(root, '**', '*.md'), recursive=True):
            try:
                with open(p, 'r', encoding='utf-8') as f:
                    text = f.read()
            except OSError:
                continue
            if query in text or query in os.path.basename(p):
                hits.append({'path': p, 'title': os.path.splitext(os.path.basename(p))[0]})
        return {'success': True, 'source': t, 'hits': hits}
    if t == 'json':
        bundle = _read_json_bundle(target) or {}
        hits = []
        for f in bundle.get('funds', []):
            if query in (f.get('md', '') + f.get('code', '') + (f.get('name') or '')):
                hits.append({'key': f'fund:{f["code"]}', 'title': f'{f["code"]} {f.get("name") or ""}'})
        for p in bundle.get('portfolios', []):
            if query in (p.get('md', '') + p.get('name', '')):
                hits.append({'key': f'portfolio:{p["name"]}', 'title': p['name']})
        return {'success': True, 'source': 'json', 'hits': hits}
    if t == 'sqlite':
        if not os.path.exists(target.get('path') or ''):
            return {'success': False, 'error': f'sqlite 文件不存在：{target.get("path")}'}
        conn = _sqlite_conn(target)
        try:
            rows = conn.execute(
                'SELECT code, name FROM fund_cards WHERE code=? OR name LIKE ?',
                (query.zfill(6), f'%{query}%')).fetchall()
            return {'success': True, 'source': 'sqlite',
                    'hits': [{'key': f'fund:{r["code"]}', 'title': f'{r["code"]} {r["name"]}'}
                             for r in rows]}
        finally:
            conn.close()
    if t == 'csv':
        hits = [{'key': f'fund:{r.get("code")}', 'title': f'{r.get("code")} {r.get("name")}'}
                for r in _read_csv_rows(target, 'funds.csv')
                if query in (r.get('name', '') + r.get('code', ''))]
        return {'success': True, 'source': 'csv', 'hits': hits}
    if t == 'ima':
        from knowledge_base import ima_client
        try:
            notes = ima_client.ImaClient().search_note(query)
        except ima_client.ImaError as e:
            return {'success': False, 'error': str(e)}
        return {'success': True, 'source': 'ima',
                'hits': [{'key': n.get('note_id') or n.get('id', ''),
                          'title': n.get('title', '')} for n in notes]}
    return {'success': False,
            'error': f'{t} 目标暂不支持搜索（试试 markdown/json/sqlite/ima）'}


# ---------------------------------------------------------------- 组合导入
def import_portfolio_from_kb(name: str, target: Dict, data_dir=None,
                             save_as: Optional[str] = None) -> Dict[str, Any]:
    """从知识库读组合 → 写入本地组合库（portfolio_store）。

    save_as 可改名；同名冲突时返回明确错误（先 delete 再导）。
    """
    r = read_portfolio(name, target)
    if not r.get('success'):
        return r
    pf = r['portfolio']
    positions = [{'fund_code': p['fund_code'], 'weight': p['weight'],
                  'note': p.get('note', '')} for p in pf.get('positions', [])]
    if not positions:
        return {'success': False, 'error': f'知识库中的组合 {name} 没有可导入的持仓行'}
    return portfolio_store.create_portfolio(save_as or pf.get('name') or name,
                                            positions, note=pf.get('note', ''),
                                            data_dir=data_dir)
