# -*- coding: utf-8 -*-
"""kb_adapters.py — 十类知识库写入适配器

支持目标（覆盖国内主流知识库/数据库）：
  obsidian  Obsidian vault（frontmatter+双链+MOC；Logseq 同样可读）
  markdown  通用 Markdown 目录（本地文件夹/语雀/飞书/印象笔记均可导入 md）
  notion    Notion API（需 NOTION_TOKEN + options.database_id，联网）
  ima       腾讯 ima 知识库（个人笔记写入，官方 OpenAPI，零依赖；联网）
  yuque     语雀（REST API，需 YUQUE_TOKEN + options.repo=用户名/知识库，联网）
  siyuan    思源笔记（本地 API http://127.0.0.1:6806 + options.notebook=笔记本ID）
  flomo     flomo webhook（需 FLOMO_WEBHOOK 或 options.webhook=，碎片卡片）
  sqlite    SQLite 数据库文件（通用关系库，可被任何 BI/工具查询）
  json      JSON 交换包（任意系统二次导入）
  csv       CSV 表格（Excel/WPS 导入）

联网适配器统一行为：
  - 幂等：写入映射存 kb_state.sync_state[目标名]，重复 sync 不产生重复内容
    （ima 变更=追加更新段；yuque/siyuan 原地更新；本地类型整覆写）；
  - 失败隔离：由 kb_sync.run_sync 保证，单目标异常不拖垮其它目标。

bundle 契约（kb_sync.build_bundle 产出）：
  funds:      [{'code','name','md','card'}...]
  portfolios: [{'name','md','data'}...]
  watchlist:  {'md','items'}
  meta:       {'quarter','generated'}
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import sqlite3
import sys
from typing import Any, Dict, List

sys.dont_write_bytecode = True

_SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from knowledge_base import kb_http, kb_render  # noqa: E402

TARGET_TYPES = ['obsidian', 'markdown', 'notion', 'ima', 'yuque', 'siyuan',
                'flomo', 'sqlite', 'json', 'csv']
NET_TYPES = ('notion', 'ima', 'yuque', 'siyuan', 'flomo')


def _md5(text: str) -> str:
    return hashlib.md5(text.encode('utf-8')).hexdigest()


def _md_path(target: Dict, *parts) -> str:
    full = os.path.join(target['path'], *parts)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    return full


def _write_text(path: str, text: str) -> None:
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


def _fund_stem(f: Dict) -> str:
    name = (f.get('name') or '').replace('/', '-').replace('\\', '-')
    return f'{f["code"]}-{name}' if name else f['code']


def _net_state(target: Dict, sync_maps) -> Dict:
    maps = sync_maps if sync_maps is not None else {}
    return maps.setdefault(target.get('name') or '?', {})


def _doc_items(bundle: Dict) -> List[tuple]:
    """打包成 (key, 标题, md) 列表（联网适配器共用）。"""
    items = []
    for f in bundle.get('funds', []):
        items.append((f'fund:{f["code"]}', f'基金卡片 {f["code"]} {f.get("name") or ""}'.strip(), f['md']))
    for p in bundle.get('portfolios', []):
        items.append((f'portfolio:{p["name"]}', f'投资组合 {p["name"]}', p['md']))
    if 'watchlist' in bundle:
        items.append(('watchlist', '目标产品池', bundle['watchlist']['md']))
    return items


# ---------------------------------------------------------------- 本地文件型
def sync_markdown(target: Dict, bundle: Dict, wikilinks: bool = False) -> List[str]:
    """markdown / obsidian 共用：写目录树（整覆写，幂等天然成立）。"""
    written = []
    for f in bundle.get('funds', []):
        md = f['md']
        if wikilinks and '## 关联' not in md:
            md = kb_render.render_fund_card_md(f.get('card') or {}, wikilinks=True)
        p = _md_path(target, '基金卡片', _fund_stem(f) + '.md')
        _write_text(p, md)
        written.append(p)
    for pf in bundle.get('portfolios', []):
        p = _md_path(target, '组合', pf['name'] + '.md')
        _write_text(p, pf['md'])
        written.append(p)
    if 'watchlist' in bundle:
        p = _md_path(target, '目标产品.md')
        _write_text(p, bundle['watchlist']['md'])
        written.append(p)
    moc = kb_render.render_index_md(
        [f['code'] for f in bundle.get('funds', [])],
        [p['name'] for p in bundle.get('portfolios', [])],
        wikilinks=wikilinks)
    p = _md_path(target, '基金顾问MOC.md')
    _write_text(p, moc)
    written.append(p)
    return written


def sync_json(target: Dict, bundle: Dict) -> List[str]:
    path = _md_path(target, 'fund_advisor_bundle.json')
    with open(path, 'w', encoding='utf-8') as fp:
        json.dump(bundle, fp, ensure_ascii=False, indent=2)
    return [path]


def sync_csv(target: Dict, bundle: Dict) -> List[str]:
    written = []
    root = target['path']
    os.makedirs(root, exist_ok=True)

    def dump(fname, cols, rows):
        p = os.path.join(root, fname)
        with open(p, 'w', encoding='utf-8-sig', newline='') as fp:
            w = csv.DictWriter(fp, fieldnames=cols)
            w.writeheader()
            for r in rows:
                w.writerow(r)
        written.append(p)

    if 'funds' in bundle:
        dump('funds.csv', ['code', 'name', 'type', 'manager', 'company', 'quarter'],
             [{'code': f['code'], 'name': f.get('name', ''),
               'type': (f.get('card') or {}).get('type', ''),
               'manager': ((f.get('card') or {}).get('manager') or {}).get('name', ''),
               'company': ((f.get('card') or {}).get('manager') or {}).get('company', ''),
               'quarter': f.get('card', {}).get('quarter', '')}
              for f in bundle['funds']])
    if 'portfolios' in bundle:
        dump('portfolios.csv', ['name', 'fund_count', 'invested_weight', 'updated', 'note'],
             [{'name': p['name'],
               'fund_count': len((p.get('data') or {}).get('positions', [])),
               'invested_weight': (p.get('data') or {}).get('invested_weight', ''),
               'updated': (p.get('data') or {}).get('updated', ''),
               'note': (p.get('data') or {}).get('note', '')}
              for p in bundle['portfolios']])
        rows = []
        for p in bundle['portfolios']:
            for pos in (p.get('data') or {}).get('positions', []):
                rows.append({'portfolio': p['name'], 'fund_code': pos.get('fund_code', ''),
                             'fund_name': pos.get('fund_name', ''),
                             'weight': pos.get('weight', ''), 'note': pos.get('note', '')})
        if rows:
            dump('positions.csv', ['portfolio', 'fund_code', 'fund_name', 'weight', 'note'], rows)
    if 'watchlist' in bundle:
        dump('watchlist.csv', ['fund_code', 'fund_name', 'priority', 'note', 'tags', 'added'],
             [{'fund_code': it.get('fund_code', ''), 'fund_name': it.get('fund_name', ''),
               'priority': it.get('priority', ''), 'note': it.get('note', ''),
               'tags': '|'.join(it.get('tags') or []), 'added': it.get('added', '')}
              for it in bundle['watchlist'].get('items', [])])
    return written


def sync_sqlite(target: Dict, bundle: Dict) -> List[str]:
    path = target['path']
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path)
    cur = conn.cursor()
    cur.executescript("""
    CREATE TABLE IF NOT EXISTS fund_cards(code TEXT PRIMARY KEY, name TEXT, type TEXT,
        manager TEXT, company TEXT, quarter TEXT, md TEXT);
    CREATE TABLE IF NOT EXISTS portfolios(name TEXT PRIMARY KEY, note TEXT,
        updated TEXT, invested_weight REAL, md TEXT);
    CREATE TABLE IF NOT EXISTS positions(portfolio TEXT, fund_code TEXT, fund_name TEXT,
        weight REAL, note TEXT, PRIMARY KEY(portfolio, fund_code));
    CREATE TABLE IF NOT EXISTS watchlist(fund_code TEXT PRIMARY KEY, fund_name TEXT,
        priority TEXT, note TEXT, tags TEXT, added TEXT);
    CREATE TABLE IF NOT EXISTS sync_meta(key TEXT PRIMARY KEY, value TEXT);
    """)
    if 'funds' in bundle:
        for f in bundle['funds']:
            card = f.get('card') or {}
            mgr = card.get('manager') or {}
            cur.execute('INSERT OR REPLACE INTO fund_cards VALUES(?,?,?,?,?,?,?)',
                        (f['code'], f.get('name', ''), card.get('type', ''),
                         mgr.get('name', ''), mgr.get('company', ''),
                         card.get('quarter', ''), f['md']))
    if 'portfolios' in bundle:
        for p in bundle['portfolios']:
            d = p.get('data') or {}
            cur.execute('INSERT OR REPLACE INTO portfolios VALUES(?,?,?,?,?)',
                        (p['name'], d.get('note', ''), d.get('updated', ''),
                         d.get('invested_weight', 0), p['md']))
            cur.execute('DELETE FROM positions WHERE portfolio=?', (p['name'],))
            for pos in d.get('positions', []):
                cur.execute('INSERT OR REPLACE INTO positions VALUES(?,?,?,?,?)',
                            (p['name'], pos.get('fund_code', ''), pos.get('fund_name', ''),
                             pos.get('weight', 0), pos.get('note', '')))
    if 'watchlist' in bundle:
        cur.execute('DELETE FROM watchlist')
        for it in bundle['watchlist'].get('items', []):
            cur.execute('INSERT OR REPLACE INTO watchlist VALUES(?,?,?,?,?,?)',
                        (it.get('fund_code', ''), it.get('fund_name', ''),
                         it.get('priority', ''), it.get('note', ''),
                         '|'.join(it.get('tags') or []), it.get('added', '')))
    cur.execute('INSERT OR REPLACE INTO sync_meta VALUES(?,?)',
                ('quarter', (bundle.get('meta') or {}).get('quarter', '')))
    conn.commit()
    conn.close()
    return [path]


# ---------------------------------------------------------------- 联网型
def sync_notion(target: Dict, bundle: Dict, sync_maps=None) -> List[str]:
    """Notion API：需要 NOTION_TOKEN + options.database_id。基金卡片/组合作为
    database 页面行写入（标题行 + 正文首段摘要；零依赖走 kb_http）。"""
    token = os.environ.get('NOTION_TOKEN')
    db_id = (target.get('options') or {}).get('database_id')
    if not token or not db_id:
        raise RuntimeError('notion 目标需要：环境变量 NOTION_TOKEN + '
                           'add-target 时 --option database_id=xxx（Notion 集成授权该库）。')
    headers = {'Authorization': f'Bearer {token}', 'Notion-Version': '2022-06-28'}
    sm = _net_state(target, sync_maps).setdefault('pages', {})
    out = []
    for key, title, md in _doc_items(bundle):
        h = _md5(md)
        rec = sm.get(key) or {}
        if rec.get('hash') == h:
            out.append(f'unchanged: {title}')
            continue
        props = {'标题': {'title': [{'text': {'content': title[:1900]}}]},
                 '摘要': {'rich_text': [{'text': {'content': md[:1800]}}]}}
        payload = {'parent': {'database_id': db_id}, 'properties': props}
        status, obj = kb_http.post_json('https://api.notion.com/v1/pages',
                                        payload, headers, timeout=30)
        if status in (200, 201) and isinstance(obj, dict):
            sm[key] = {'page_id': obj.get('id', ''), 'hash': h, 'title': title}
            out.append(f'created: {title}')
        else:
            raise RuntimeError(f'notion 写入失败（{title}）：HTTP {status}')
    return out


def sync_ima(target: Dict, bundle: Dict, sync_maps=None) -> List[str]:
    """腾讯 ima：写入个人笔记（官方 OpenAPI）。options.kb_id 指向可添加的
    知识库时，写入后尝试挂载（失败不中断，提示一次即止）。"""
    from knowledge_base import ima_client
    client = ima_client.ImaClient()
    opts = target.get('options') or {}
    sm = _net_state(target, sync_maps).setdefault('notes', {})
    out = []
    for key, title, md in _doc_items(bundle):
        action, nid, h = client.write_note(title, md, sm.get(key),
                                           folder_id=opts.get('notebook_id') or None)
        sm[key] = {'note_id': nid, 'hash': h, 'title': title}
        out.append(f'{action}: {title}')
    if opts.get('kb_id'):
        for key, title, _md in _doc_items(bundle):
            try:
                client.add_note_to_kb(sm[key]['note_id'], title, opts['kb_id'])
            except ima_client.ImaError as e:
                out.append(f'⚠️ 挂到知识库失败（{title}）：{e.msg}')
                break
    return out


def sync_yuque(target: Dict, bundle: Dict, sync_maps=None) -> List[str]:
    """语雀 REST API v2：slug 稳定映射 + md5 幂等 + 原地更新。"""
    from urllib.parse import quote
    token = os.environ.get('YUQUE_TOKEN')
    repo = (target.get('options') or {}).get('repo')
    if not token or not repo:
        raise RuntimeError('yuque 目标需要：环境变量 YUQUE_TOKEN + '
                           'add-target 时 --option repo=用户名/知识库。')
    base = 'https://www.yuque.com/api/v2'
    headers = {'X-Auth-Token': token}
    sm = _net_state(target, sync_maps).setdefault('docs', {})
    out = []
    for key, title, md in _doc_items(bundle):
        rec = sm.get(key) or {}
        h = _md5(md)
        if rec.get('slug') and rec.get('hash') == h:
            out.append(f'unchanged: {title}')
            continue
        if rec.get('slug'):
            slug = rec['slug']
            kb_http.put_json(f'{base}/repos/{quote(repo, safe="")}/docs/{slug}',
                             {'title': title, 'body': md, 'private': True}, headers)
            action = 'updated'
        else:
            slug = 'fundadvisor-' + _md5(key)[:10]
            _status, obj = kb_http.post_json(
                f'{base}/repos/{quote(repo, safe="")}/docs',
                {'title': title, 'slug': slug, 'format': 'markdown', 'body': md,
                 'private': True}, headers)
            slug = (obj.get('data') or {}).get('slug') or slug if isinstance(obj, dict) else slug
            action = 'created'
        sm[key] = {'slug': slug, 'hash': h, 'title': title}
        out.append(f'{action}: {title}')
    return out


def sync_siyuan(target: Dict, bundle: Dict, sync_maps=None) -> List[str]:
    """思源笔记本地 API：createDocWithMd 新建 / updateBlock 原地更新。"""
    opts = target.get('options') or {}
    endpoint = (opts.get('endpoint') or os.environ.get('SIYUAN_ENDPOINT')
                or 'http://127.0.0.1:6806').rstrip('/')
    notebook = opts.get('notebook')
    if not notebook:
        raise RuntimeError('siyuan 目标需要 --option notebook=笔记本ID'
                           '（思源左栏笔记本图标 → 右键复制 ID）。')
    headers = {}
    token = opts.get('token') or os.environ.get('SIYUAN_TOKEN')
    if token:
        headers['Authorization'] = f'Token {token}'

    def post(path, body):
        _status, obj = kb_http.post_json(endpoint + path, body, headers, timeout=15)
        if not isinstance(obj, dict) or obj.get('code') not in (0, None):
            msg = obj.get('msg') if isinstance(obj, dict) else str(obj)[:200]
            raise RuntimeError(f'思源 {path} 失败：{msg}')
        return obj.get('data')

    sm = _net_state(target, sync_maps).setdefault('docs', {})
    out = []
    for key, title, md in _doc_items(bundle):
        sub = '基金卡片' if key.startswith('fund:') else ('组合' if key.startswith('portfolio:') else '')
        path_ = f'/基金投顾/{sub}/{title}.md' if sub else f'/基金投顾/{title}.md'
        rec = sm.get(key) or {}
        h = _md5(md)
        if rec.get('doc_id') and rec.get('hash') == h:
            out.append(f'unchanged: {title}')
            continue
        doc_id = rec.get('doc_id')
        action = 'created'
        if doc_id:
            try:
                post('/api/block/updateBlock', {'id': doc_id, 'dataType': 'markdown', 'data': md})
                action = 'updated'
            except RuntimeError:  # 文档可能已被删：回退重建
                doc_id, action = None, 'recreated'
        if not doc_id:
            doc_id = post('/api/filetree/createDocWithMd',
                          {'notebook': notebook, 'path': path_, 'markdown': md})
        sm[key] = {'doc_id': doc_id, 'hash': h, 'path': path_}
        out.append(f'{action}: {title}')
    return out


def sync_flomo(target: Dict, bundle: Dict, sync_maps=None) -> List[str]:
    """flomo webhook（Pro）：摘要卡片——目标产品 1 张 + 每个组合 1 张 +
    基金卡片目录 1 张（不逐只推送，防刷屏）。"""
    webhook = (target.get('options') or {}).get('webhook') or os.environ.get('FLOMO_WEBHOOK')
    if not webhook:
        raise RuntimeError('flomo 目标需要：环境变量 FLOMO_WEBHOOK 或 '
                           '--option webhook=https://flomoapp.com/iwh/xxx。')
    sm = _net_state(target, sync_maps).setdefault('memos', {})
    cards = []
    if 'watchlist' in bundle:
        cards.append(('watchlist', '目标产品池', bundle['watchlist']['md']))
    for p in bundle.get('portfolios', []):
        cards.append((f'portfolio:{p["name"]}', f'投资组合 {p["name"]}', p['md']))
    if bundle.get('funds'):
        lines = ['# 基金卡片目录', '']
        for f in bundle['funds']:
            lines.append(f'- {f["code"]} {f.get("name") or ""}'.rstrip())
        cards.append(('fund-index', '基金卡片目录', '\n'.join(lines)))
    out = []
    for key, title, md in cards:
        h = _md5(md)
        if (sm.get(key) or {}).get('hash') == h:
            out.append(f'unchanged: {title}')
            continue
        content = '#基金投顾\n\n' + md
        if len(content) > 8000:
            content = content[:8000] + '\n\n…（内容较长已截断，全文见本地/完整知识库）'
        _status, obj = kb_http.post_json(webhook, {'content': content}, timeout=15)
        code = obj.get('code') if isinstance(obj, dict) else -1
        if code != 0:
            msg = obj.get('message') if isinstance(obj, dict) else str(obj)[:200]
            raise RuntimeError(f'flomo 写入失败：{msg}')
        sm[key] = {'hash': h, 'title': title}
        out.append(f'sent: {title}')
    return out


# ---------------------------------------------------------------- 注册表
def sync_target(target: Dict, bundle: Dict, sync_maps=None) -> List[str]:
    t = target.get('type')
    if t in ('markdown', 'obsidian'):
        return sync_markdown(target, bundle, wikilinks=(t == 'obsidian'))
    if t == 'sqlite':
        return sync_sqlite(target, bundle)
    if t == 'json':
        return sync_json(target, bundle)
    if t == 'csv':
        return sync_csv(target, bundle)
    if t == 'notion':
        return sync_notion(target, bundle, sync_maps)
    if t == 'ima':
        return sync_ima(target, bundle, sync_maps)
    if t == 'yuque':
        return sync_yuque(target, bundle, sync_maps)
    if t == 'siyuan':
        return sync_siyuan(target, bundle, sync_maps)
    if t == 'flomo':
        return sync_flomo(target, bundle, sync_maps)
    raise RuntimeError(f'未知目标类型 {t}，支持：{"/".join(TARGET_TYPES)}')
