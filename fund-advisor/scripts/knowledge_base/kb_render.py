# -*- coding: utf-8 -*-
"""kb_render.py — 把本地基金数据渲染成知识库 Markdown（frontmatter + 正文）

渲染产物同时是「读取端」的解析契约：
  - 基金卡片：frontmatter 带 type/code/quarter，正文含基本信息/经理/重仓/观点/新闻
  - 组合文档：frontmatter 带 type/portfolio，正文持仓表 `| 基金代码 | 基金名称 | 权重% | 备注 |`
  - 目标产品：frontmatter type/watchlist + 逐条 `- [ ] 000001 名称｜优先级｜备注`
  - MOC 索引（obsidian 双链）

数据全部来自本地 data/（报告期由数据 meta 反查，见 QUARTER/ASOF），离线可用；
占位/缺失数据诚实降级为「本地库未收录」。
"""
from __future__ import annotations

import datetime
import json
import os
import sys
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True

_SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from fund_advisor_paths import (  # noqa: E402
    DATA_DIR,
    data_asof,
    data_quarter,
    data_quarter_display,
    load_holdings,
    load_json_data,
    skill_version,
)
from knowledge_base import watchlist  # noqa: E402

# 报告期锚点从数据 meta 反查：刷新到 2026Q3 后文档自动跟着变，不必再改这里。
QUARTER = data_quarter()
ASOF = data_asof() or ''
QUARTER_CN = data_quarter_display()


def _today() -> str:
    return datetime.date.today().isoformat()


def _version() -> str:
    """页脚版本来自 _meta.json，避免升级后知识库文档仍写着 v11.0。"""
    try:
        return skill_version()
    except Exception:
        return "unknown"


def _load(filename: str, data_dir=None) -> Dict[str, Any]:
    try:
        if data_dir:
            return load_json_data(os.path.join(str(data_dir), filename))
        return load_json_data(filename)
    except (FileNotFoundError, json.JSONDecodeError, OSError, ValueError):
        return {}


def _fm(data: Dict[str, Any]) -> str:
    """极简 YAML frontmatter（读取端 kb_reader.parse_frontmatter 负责解析）。"""
    lines = ['---']
    for k, v in data.items():
        if v is None or v == '':
            continue
        if isinstance(v, list):
            lines.append(f'{k}:')
            for it in v:
                lines.append(f'  - {it}')
        else:
            sv = str(v)
            if any(c in sv for c in ':#"\''):  # 防 YAML 特殊字符破坏解析
                sv = '"' + sv.replace('"', "'") + '"'
            lines.append(f'{k}: {sv}')
    lines.append('---')
    return '\n'.join(lines)


def _manager_of_fund(code: str, data_dir=None) -> Dict[str, str]:
    """反查现任经理（经理库 current_fund_code 命中，或持仓库 mg 字段兜底）。"""
    mgrs = _load('fund_managers_distilled.json', data_dir).get('items', [])
    for m in mgrs:
        if str(m.get('current_fund_code', '')).zfill(6) == code:
            return {'name': m.get('name', ''), 'company': m.get('company_name', ''),
                    'style': m.get('investment_style', ''),
                    'tenure_years': m.get('tenure_years', ''),
                    'total_scale': m.get('total_scale', '')}
    for row in _load_holdings_rows(data_dir):
        if row.get('fund_code') == code and row.get('manager_name'):
            return {'name': row['manager_name'], 'company': row.get('company_name', ''),
                    'style': '', 'tenure_years': '', 'total_scale': ''}
    return {}


_holdings_cache: Dict[str, List[Dict]] = {}


def _load_holdings_rows(data_dir=None) -> List[Dict]:
    key = str(data_dir or DATA_DIR)
    if key not in _holdings_cache:
        if data_dir:
            _holdings_cache[key] = load_holdings(
                os.path.join(str(data_dir), 'holdings_database.json'))
        else:
            _holdings_cache[key] = load_holdings()
    return _holdings_cache[key]


def fund_card(code: str, data_dir=None) -> Dict[str, Any]:
    """聚合一只基金的卡片数据：产品目录 + 经理 + 最新报告期重仓 + 最新观点 + 新闻。

    返回 dict；degraded=True 表示本地库未收录该基金（名称都查不到）。
    """
    code = str(code or '').strip().zfill(6)
    name = watchlist.fund_name_of(code, data_dir)
    ftype = ''
    for it in _load('fund_products.json', data_dir).get('items', []):
        if str(it.get('code', '')).zfill(6) == code:
            ftype = it.get('type', '') or ''
            break
    manager = _manager_of_fund(code, data_dir)
    stocks = [r for r in _load_holdings_rows(data_dir) if r.get('fund_code') == code]
    stocks.sort(key=lambda r: float(r.get('weight') or 0), reverse=True)
    view = watchlist._latest_view(code, data_dir)
    news = []
    for v in (_load('manager_news.json', data_dir).get('news')
              or _load('manager_news.json', data_dir).get('items') or []):
        if isinstance(v, dict) and (v.get('fund_code') == code or
                                    (manager and v.get('manager_name') == manager.get('name'))):
            news.append(v)
        if len(news) >= 3:
            break
    return {'code': code, 'name': name, 'type': ftype, 'manager': manager,
            'top_holdings': stocks[:10], 'view': view, 'news': news[:3],
            'quarter': QUARTER, 'asof': ASOF,
            'degraded': not (name or manager or stocks)}


def render_fund_card_md(card: Dict[str, Any], wikilinks: bool = False) -> str:
    """基金卡片 Markdown。degraded 卡片也渲染（明确标注未收录，不编造）。"""
    code, name = card['code'], card.get('name') or '（本地库未收录）'
    m = card.get('manager') or {}
    fm = _fm({'type': 'fund-card', 'code': code, 'name': card.get('name') or '',
              'fund_type': card.get('type') or '', 'manager': m.get('name', ''),
              'company': m.get('company', ''), 'quarter': card.get('quarter', QUARTER),
              'asof': card.get('asof', ASOF), 'generated': _today(),
              'degraded': str(card.get('degraded', False)).lower(),
              'tags': ['基金卡片', card.get('type') or '未分类']})
    lines = [fm, '', f'# 基金卡片 · {code} {name}', '']
    if card.get('degraded'):
        lines += [f'> ⚠️ 本地库（{QUARTER_CN}）未收录该基金，以下字段可能为空。',
                  '可先运行 `python scripts/update_data.py full` 重建数据。', '']
    lines += ['## 基本信息', '',
              f'- 代码：{code}', f'- 名称：{name}',
              f'- 类型：{card.get("type") or "—"}',
              f'- 数据季度：{card.get("quarter", QUARTER)}（报告期 {card.get("asof", ASOF)}）', '']
    lines += ['## 基金经理', '']
    if m:
        lines += [f'- 姓名：{m.get("name") or "—"}　公司：{m.get("company") or "—"}',
                  f'- 风格：{m.get("style") or "—"}　任职：{m.get("tenure_years", "—")} 年'
                  f'　在管规模：{m.get("total_scale") or "—"}', '']
    else:
        lines += ['- 本地库未收录经理信息', '']
    lines += [f'## 前十大重仓（{card.get("quarter", QUARTER)}）', '']
    if card.get('top_holdings'):
        lines += ['| 股票代码 | 股票名称 | 占净值% |', '|---|---|---|']
        for s in card['top_holdings']:
            lines.append(f'| {s.get("stock_code", "")} | {s.get("stock_name", "")} '
                         f'| {float(s.get("weight") or 0):.2f} |')
        lines.append('')
    else:
        lines += ['- 该基金不在重仓穿透库（本地库覆盖全市场经理现任基金 211 只）', '']
    v = card.get('view')
    lines += ['## 最新季报观点', '']
    if v:
        lines += [f'- 来源：{v.get("quarter", "")} 报告（{v.get("report_date", "")}）'
                  f'　经理：{v.get("manager_name", "")}',
                  f'> {v.get("snippet", "")}…', '']
    else:
        lines += ['- 本地观点库未收录该基金', '']
    if card.get('news'):
        lines += ['## 经理动态（近 3 条）', '']
        for n in card['news']:
            title = n.get('title', '') if isinstance(n, dict) else str(n)
            date = n.get('date', n.get('publish_date', '')) if isinstance(n, dict) else ''
            lines.append(f'- {date} {title}')
        lines.append('')
    if wikilinks and m.get('name'):
        lines += ['## 关联', '', f'- 经理：[[经理-{m["name"]}]]', '']
    lines += ['---', f'*由 fund-advisor v{_version()} 生成于 {_today()}；数据锚定 {QUARTER_CN}，仅供学习参考，不构成投资建议。*']
    return '\n'.join(lines)


def render_portfolio_md(pf: Dict[str, Any], data_dir=None) -> str:
    """组合文档 Markdown。持仓表格式是 kb_reader.parse_portfolio_md 的解析契约。"""
    fm = _fm({'type': 'portfolio', 'name': pf.get('name'), 'quarter': QUARTER,
              'generated': _today(), 'updated': pf.get('updated', ''),
              'note': pf.get('note', ''), 'tags': ['投资组合'] + list(pf.get('tags') or [])})
    lines = [fm, '', f'# 投资组合 · {pf.get("name")}', '']
    if pf.get('note'):
        lines += [f'> {pf["note"]}', '']
    invested = pf.get('invested_weight')
    if invested is None:
        invested = round(sum(p.get('weight', 0) for p in pf.get('positions', [])), 4)
    lines += [f'- 持仓 {len(pf.get("positions", []))} 只，基金仓位 {invested}%'
              f'，现金/货币 {round(100 - invested, 4)}%',
              f'- 更新：{pf.get("updated", "—")}　数据季度：{QUARTER}', '',
              '| 基金代码 | 基金名称 | 权重% | 备注 |', '|---|---|---|---|']
    for p in pf.get('positions', []):
        fname = p.get('fund_name') or watchlist.fund_name_of(p.get('fund_code', ''), data_dir)
        lines.append(f'| {p.get("fund_code", "")} | {fname or "—"} '
                     f'| {float(p.get("weight") or 0):.2f} | {p.get("note", "")} |')
    if not pf.get('positions'):
        lines.append('| — | （空仓） | 0.00 | |')
    lines += ['', '---',
              f'*由 fund-advisor v{_version()} 生成于 {_today()}；数据锚定 {QUARTER_CN}，仅供学习参考，不构成投资建议。*']
    return '\n'.join(lines)


def render_watchlist_md(items: List[Dict[str, Any]], data_dir=None) -> str:
    """目标产品清单 Markdown。行格式 `- [ ] 000001 名称｜优先级｜备注` 供读回。"""
    fm = _fm({'type': 'watchlist', 'count': len(items), 'quarter': QUARTER,
              'generated': _today(), 'tags': ['目标产品']})
    lines = [fm, '', '# 目标产品池', '',
             f'> 共 {len(items)} 只（数据季度 {QUARTER}）；勾选框仅状态标记，读回时忽略。',
             '']
    for it in items:
        name = it.get('fund_name') or watchlist.fund_name_of(it.get('fund_code', ''), data_dir)
        note = (it.get('note') or '').replace('｜', '/').replace('\n', ' ')
        tags = (' #' + ' #'.join(it['tags'])) if it.get('tags') else ''
        lines.append(f'- [ ] {it.get("fund_code", "")} {name or "（未收录）"}'
                     f'｜{it.get("priority", "中")}｜{note}{tags}')
    lines += ['', '---',
              f'*由 fund-advisor v{_version()} 生成于 {_today()}*']
    return '\n'.join(lines)


def render_index_md(fund_codes: List[str], portfolios: List[str],
                    wikilinks: bool = False, data_dir=None) -> str:
    """MOC 索引（Obsidian 双链 / 普通 md 链接）。"""
    lines = ['# 🧭 基金顾问 MOC', '',
             f'> 数据锚定 {QUARTER_CN}（{ASOF}）；生成于 {_today()}。', '',
             '## 基金卡片', '']
    for code in fund_codes:
        name = watchlist.fund_name_of(code, data_dir)
        stem = f'{code}-{name}' if name else code
        lines.append(f'- [[{stem}]]' if wikilinks else f'- [{code} {name}](基金卡片/{stem}.md)')
    lines += ['', '## 投资组合', '']
    for name in portfolios:
        lines.append(f'- [[{name}]]' if wikilinks else f'- [{name}](组合/{name}.md)')
    lines += ['', '## 目标产品', '',
              '- [[目标产品]]' if wikilinks else '- [目标产品](目标产品.md)', '']
    return '\n'.join(lines)
