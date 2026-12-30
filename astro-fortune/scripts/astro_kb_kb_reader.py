# -*- coding: utf-8 -*-
"""kb_reader.py — 从知识库读回运势（读取端 + 搜索）

支持读取的类型：
  markdown / obsidian  解析 frontmatter + 六领域评分表
  json                 读 astro_bundle.json
  sqlite               查 astro_store forecasts 表
  ima                  sync_state 映射命中标题；不足时用 search_note 标题搜索（联网）
  dify                 retrieve 检索接口按 query 搜索（联网）
  notion / flomo       不支持读回（结构不适合全文契约/无读取 API），返回明确错误。

解析契约 = kb_render 的渲染格式（frontmatter / 评分表）。
"""
from __future__ import annotations

import glob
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
import astro_kb_kb_http as kb_http  # noqa: E402
import astro_kb_kb_sync as kb_sync  # noqa: E402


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
            meta[key] = [] if val == '' else val
    return meta, body


def parse_scores_table(md: str) -> Dict[str, int]:
    """解析 `| 领域 | ████░░ 72 | ✨ 顺遂 |` 评分表 → {领域: 分}（含 综合）。"""
    out: Dict[str, int] = {}
    for line in md.splitlines():
        line = line.strip().replace('**', '')
        if not (line.startswith('|') and line.endswith('|')):
            continue
        cells = [c.strip() for c in line.strip('|').split('|')]
        if len(cells) < 2 or set(cells[0]) <= set('-: '):
            continue
        m = re.search(r'(\d{1,3})\s*$', cells[1].replace('░', '').replace('█', ' ').strip()) \
            or re.search(r'(\d{1,3})', cells[1])
        if m and cells[0] not in ('领域',):
            name = cells[0]
            if name and not name.startswith('|-'):
                out[name] = int(m.group(1))
    return out


def parse_forecast_card_md(md: str) -> Dict[str, Any]:
    meta, body = parse_frontmatter(md)
    return {'type': meta.get('type', ''), 'period': meta.get('period', ''),
            'start_date': meta.get('start_date', ''),
            'overall': int(meta.get('overall') or 0),
            'rating': meta.get('rating', ''),
            'scores': parse_scores_table(body), 'meta': meta}


# ---------------------------------------------------------------- 本地目标读取
def _iter_md_files(target: Dict) -> List[str]:
    root = target.get('path') or ''
    return sorted(glob.glob(os.path.join(root, '**', '*.md'), recursive=True))


def read_target(target: Dict, query: str = '') -> Dict[str, Any]:
    """按目标类型读回。query 非空时按标题/正文包含过滤。"""
    t = target.get('type')
    if t in ('markdown', 'obsidian'):
        hits = []
        for p in _iter_md_files(target):
            try:
                with open(p, encoding='utf-8') as f:
                    md = f.read()
            except OSError:
                continue
            meta, _body = parse_frontmatter(md)
            if query and query not in md:
                continue
            hits.append({'path': p, 'type': meta.get('type', ''),
                         'period': meta.get('period', ''),
                         'start_date': meta.get('start_date', ''),
                         'overall': int(meta.get('overall') or 0)
                         if str(meta.get('overall') or '').isdigit() else 0,
                         'title': os.path.splitext(os.path.basename(p))[0]})
        return {'success': True, 'target': target.get('name'), 'hits': hits}
    if t == 'json':
        p = os.path.join(target.get('path') or '', 'astro_bundle.json')
        if not os.path.exists(p):
            return {'success': False, 'error': f'{p} 不存在（尚未同步过）'}
        with open(p, encoding='utf-8') as f:
            bundle = json.load(f)
        hits = [{'key': c.get('key'), 'title': c.get('title')}
                for c in bundle.get('checks', [])
                if not query or query in c.get('md', '') or query in c.get('title', '')]
        return {'success': True, 'target': target.get('name'), 'hits': hits}
    if t == 'sqlite':
        rows = astro_store.list_charts(db_path=target.get('path'))
        if query:
            rows = [r for r in rows if query in (r.get('name', '') + r.get('profile_key', ''))]
        return {'success': True, 'target': target.get('name'),
                'hits': [{'profile_key': r['profile_key'], 'name': r['name'],
                          'sun_sign': r['sun_sign'], 'updated': r['updated']}
                         for r in rows]}
    if t == 'ima':
        return _read_ima(target, query)
    if t == 'dify':
        return _read_dify(target, query)
    if t in ('notion', 'flomo'):
        return {'success': False,
                'error': f'{t} 不支持读回（notion 块结构不适合全文契约；flomo 无读取 API）'}
    if t in ('yuque', 'siyuan'):
        return {'success': False,
                'error': f'{t} 读回暂未实现（可先经 markdown/obsidian/json 目标读回）'}
    if t == 'csv':
        return {'success': False, 'error': 'csv 目标请直接用 Excel/WPS 打开查询'}
    return {'success': False, 'error': f'未知目标类型 {t}'}


def _read_ima(target: Dict, query: str) -> Dict[str, Any]:
    """ima 读回：优先 sync_state 映射取原文；退化知识库搜索。"""
    import astro_kb_ima_client as ima_client
    st = kb_sync.load_state()
    sm = (st.get('sync_state') or {}).get(target.get('name') or '', {})
    notes = sm.get('notes') or {}
    client = ima_client.ImaClient()
    hits = []
    for key, rec in notes.items():
        title = rec.get('title', '')
        if query and query not in title:
            continue
        hits.append({'key': key, 'title': title, 'note_id': rec.get('note_id', '')})
    if not hits and query:
        try:
            # ImaClient 只有 search_note（按标题）与 search_knowledge（按库），
            # 没有无资质的 search()；这里按标题搜
            for it in client.search_note(query)[:10]:
                hits.append({'key': 'search',
                             'title': it.get('title') or it.get('note_title', ''),
                             'note_id': it.get('note_id') or it.get('doc_id', '')})
        except Exception as e:  # noqa: BLE001
            return {'success': False, 'error': f'ima 搜索失败：{e}'}
    return {'success': True, 'target': target.get('name'), 'hits': hits}


def _read_dify(target: Dict, query: str) -> Dict[str, Any]:
    """dify 读回：retrieve 检索接口。"""
    api_key = os.environ.get('DIFY_API_KEY')
    opts = target.get('options') or {}
    if not api_key or not opts.get('dataset_id'):
        return {'success': False, 'error': 'dify 读回需要 DIFY_API_KEY + options.dataset_id'}
    if not query:
        return {'success': False, 'error': 'dify 读回需要 query 检索词'}
    base = (os.environ.get('DIFY_BASE_URL') or 'https://api.dify.ai/v1').rstrip('/')
    from urllib.parse import quote
    _status, obj = kb_http.post_json(
        f'{base}/datasets/{quote(opts["dataset_id"], safe="")}/retrieve',
        {'query': query, 'retrieval_model': {'top_k': 5}},
        {'Authorization': f'Bearer {api_key}'}, timeout=30)
    hits = []
    for r in (obj.get('records') or []) if isinstance(obj, dict) else []:
        seg = r.get('segment') or {}
        doc = seg.get('document') or {}
        hits.append({'title': doc.get('name', ''), 'content': (seg.get('content') or '')[:200],
                     'score': r.get('score')})
    return {'success': True, 'target': target.get('name'), 'hits': hits}


def search_all(query: str, targets: Optional[List[Dict]] = None) -> Dict[str, Any]:
    """跨目标搜索（失败隔离）。"""
    targets = targets if targets is not None else kb_sync.load_state()['targets']
    out = {}
    for t in targets:
        try:
            out[t['name']] = read_target(t, query)
        except Exception as e:  # noqa: BLE001 - 读回失败隔离
            out[t['name']] = {'success': False, 'error': f'{type(e).__name__}: {e}'}
    return out
