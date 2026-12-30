# -*- coding: utf-8 -*-
"""kb_render.py — 星盘/运势 → 知识库 Markdown（frontmatter + 正文）

渲染产物同时是「读取端」kb_reader 的解析契约：
  - 星盘档案卡：frontmatter type=astro_chart，含三大星座+元素分布；key=chart:<profile_key>
  - 运势卡：frontmatter type=astro_forecast + period/start_date/overall；
    正文含六领域评分表；key=forecast:<profile_key>:<period>:<start_date>
  - 每日运势日报：type=astro_digest；key=digest:<profile_key>:<date>
  - MOC 索引（obsidian 双链）

只依赖 dict，离线可测。
"""
from __future__ import annotations

import datetime
import sys

sys.dont_write_bytecode = True

from astro_ephemeris import PLANET_CN  # noqa: E402
from astro_knowledge import DOMAIN_LABELS, DISCLAIMER  # noqa: E402

PERIOD_LABEL = {'day': '今日', 'week': '本周', 'month': '本月',
                'half_year': '未来半年', 'year': '全年'}


def today() -> str:
    return datetime.date.today().isoformat()


def _fm(data: dict) -> str:
    """极简 YAML frontmatter（空值键跳过不写，读取端以 `or ''` 兜底）。"""
    lines = ['---']
    for k, v in data.items():
        if v is None or v == '':
            continue
        if isinstance(v, list):
            if not v:
                continue
            lines.append(f'{k}:')
            for it in v:
                lines.append(f'  - {it}')
        else:
            sv = str(v)
            if any(c in sv for c in ':#"\''):
                sv = '"' + sv.replace('"', "'") + '"'
            lines.append(f'{k}: {sv}')
    lines.append('---')
    return '\n'.join(lines)


def _esc(s) -> str:
    return str(s or '').replace('|', '／').replace('\n', ' ')


def _bar(score: int, width: int = 10) -> str:
    n = max(0, min(width, round((score or 0) / 100 * width)))
    return '█' * n + '░' * (width - n)


# ---------------------------------------------------------------- 星盘档案卡
def render_chart_card(profile: dict, chart: dict, profile_key: str) -> str:
    p = chart['planets']
    bal = chart['balance']
    lines = [_fm({'type': 'astro_chart', 'profile_key': profile_key,
                  'name': profile.get('name') or '用户',
                  'birth': profile.get('birth'), 'city': profile.get('city'),
                  'sun_sign': p['Sun']['sign'], 'moon_sign': p['Moon']['sign'],
                  'asc_sign': chart.get('asc_sign') or '',
                  'generated': today(),
                  'tags': ['星盘档案', p['Sun']['sign']]}),
             f"# 星盘档案｜{profile.get('name') or '用户'}", '']
    lines.append(f"- 出生：{profile.get('birth')} {profile.get('birth_time') or ''}"
                 f"（{profile.get('city')}）")
    lines.append(f"- 太阳：**{p['Sun']['sign']}** ｜ 月亮：**{p['Moon']['sign']}** ｜ "
                 f"上升：**{chart.get('asc_sign') or '未知时辰'}**")
    lines.append(f"- 主导元素：{bal['dominant_element']} ｜ 待补强：{bal['lacking_element']}")
    lines.append('')
    lines.append('## 行星落座')
    lines.append('')
    lines.append('| 行星 | 星座 | 度数 | 宫位 | 逆行 |')
    lines.append('|---|---|---|---|---|')
    for name, c in PLANET_CN.items():
        pl = p[name]
        house = f"{pl['house']}宫" if pl.get('house') else '-'
        retro = '℞' if pl.get('retro') else ''
        lines.append(f"| {c} | {pl['sign']} | {pl['deg']:.1f}° | {house} | {retro} |")
    lines.append('')
    if chart.get('aspects'):
        lines.append('## 主要相位（前 8 条）')
        lines.append('')
        for a in chart['aspects'][:8]:
            n1 = PLANET_CN.get(a['p1'], a['p1'])
            n2 = PLANET_CN.get(a['p2'], a['p2'])
            lines.append(f"- {n1} {a['symbol']}{a['name']} {n2}（容许度 {a['orb']:.1f}°）")
        lines.append('')
    lines.append('## 元素量化')
    lines.append('')
    for e in ('火', '土', '风', '水'):
        info = bal['element'][e]
        lines.append(f"- {e}：{_bar(round(info['pct']))} {info['pct']}%")
    lines.append('')
    lines.append(f'> {DISCLAIMER}')
    return '\n'.join(lines)


# ---------------------------------------------------------------- 运势卡
def render_forecast_card(profile: dict, fc: dict, profile_key: str) -> str:
    s = fc['scores']
    lines = [_fm({'type': 'astro_forecast', 'profile_key': profile_key,
                  'name': profile.get('name') or '用户',
                  'period': fc['period'], 'start_date': fc['date_range'][:10],
                  'overall': s['overall'], 'rating': s['overall_rating'],
                  'confidence': s['confidence'], 'generated': today(),
                  'tags': ['运势', PERIOD_LABEL.get(fc['period'], fc['period'])]}),
             f"# {PERIOD_LABEL.get(fc['period'], fc['period'])}运势｜"
             f"{profile.get('name') or '用户'}｜{fc['date_range']}", '']
    lines.append(f"**综合 {s['overall']} 分（{s['overall_icon']} {s['overall_rating']}，"
                 f"置信度 {int(s['confidence'] * 100)}%）**")
    lines.append('')
    lines.append('| 领域 | 评分 | 等级 |')
    lines.append('|---|---|---|')
    for d in DOMAIN_LABELS:
        info = s['domains'][d]
        lines.append(f"| {d} | {_bar(info['score'])} {info['score']} "
                     f"| {info['icon']} {info['rating']} |")
    lines.append('')
    if fc.get('key_events'):
        lines.append('## 关键行运事件')
        lines.append('')
        for e in fc['key_events']:
            lines.append(f"- `{e['date']}` {e['transit_cn']}{e['symbol']}{e['aspect']}"
                         f"本命{PLANET_CN.get(e['natal'], e['natal'])}"
                         f"（{e['direction']}，{e['orb']:.1f}°）")
        lines.append('')
    moves = [f"🏠 `{e['date']}` {e['planet_cn']}由 {e['from_house']}宫进入 "
             f"{e['to_house']}宫：{e['theme']}" for e in fc.get('ingress') or []]
    moves += [f"♻️ `{e['date']}` {e['planet_cn']}由{e['from_sign']}进入{e['to_sign']}："
              f"{e['theme']}" for e in fc.get('sign_ingress') or []]
    if moves:
        lines.append('## 过宫与换座')
        lines.append('')
        lines += [f'- {m}' for m in moves]
        lines.append('')
    lines.append(f"> 💡 {fc['advice']}")
    lines.append('')
    lines.append(f'> {DISCLAIMER}')
    return '\n'.join(lines)


# ---------------------------------------------------------------- 每日运势日报
def render_daily_digest(profile: dict, forecasts: dict, date: str) -> str:
    day = forecasts['day']
    s = day['scores']
    lines = [_fm({'type': 'astro_digest', 'name': profile.get('name') or '用户',
                  'date': date, 'overall': s['overall'],
                  'rating': s['overall_rating'], 'generated': today(),
                  'tags': ['运势日报']}),
             f"# 运势日报｜{profile.get('name') or '用户'}｜{date}", '']
    lines.append(f"**今日综合 {s['overall']} 分 {s['overall_icon']} {s['overall_rating']}**")
    lines.append('')
    lines.append('| 领域 | 评分 |')
    lines.append('|---|---|')
    for d in DOMAIN_LABELS:
        info = s['domains'][d]
        lines.append(f"| {d} | {_bar(info['score'])} {info['score']} {info['icon']} |")
    lines.append('')
    if day.get('key_events'):
        lines.append('## 今日行运提示')
        lines.append('')
        for e in day['key_events'][:3]:
            lines.append(f"- {e['transit_cn']}{e['symbol']}{e['aspect']}：{e['theme']}")
        lines.append('')
    wk = forecasts.get('week')
    if wk:
        ws = wk['scores']
        lines.append(f"## 本周前瞻：综合 {ws['overall']} 分 {ws['overall_icon']}")
        lines.append('')
    lines.append(f'> {DISCLAIMER}')
    return '\n'.join(lines)


# ---------------------------------------------------------------- MOC 索引
def render_moc(name: str, profile_key: str, dates: list, sun_sign: str = '') -> str:
    dates = sorted(set(dates), reverse=True)[:60]
    lines = [_fm({'type': 'astro_moc', 'name': name, 'profile_key': profile_key,
                  'generated': today(), 'tags': ['MOC', '星座运势']}),
             f'# 星运档案 MOC｜{name}', '']
    lines.append(f'- 星盘档案：[[星盘档案 {name}]]'
                 + (f'（{sun_sign}）' if sun_sign else ''))
    lines.append('')
    lines.append('## 运势时间线')
    lines.append('')
    for d in dates:
        lines.append(f'- [[运势日报 {name} {d}]]')
    lines.append('')
    lines.append('## 关联主题')
    lines.append('')
    lines.append('- 标签：#星座运势 #星盘 #行运')
    if sun_sign:
        lines.append(f'- 星座：#{sun_sign}')
    lines.append('')
    return '\n'.join(lines)
