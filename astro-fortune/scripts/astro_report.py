# -*- coding: utf-8 -*-
"""report.py — 报告渲染：Markdown / JSON / Obsidian frontmatter

报告结构（Markdown）：
  头部（frontmatter + 基本信息 + 免责）
  一、本命星盘总览（三大星座 + 行星落座表 + 宫位表 + 元素/模式量化 + 相位表）
  二、量化评分总览（六领域评分表 + 总评分 + 置信度）
  三、分时段运势（日/周/月/半年/年：评分 + 关键行运事件 + 建议）
  四、开运指南（守护石/水晶/颜色/数字/方位/当期佩戴）
  五、权威体系与免责说明
"""
from __future__ import annotations

import datetime
import json
import sys

sys.dont_write_bytecode = True

from astro___init__ import __version__  # noqa: E402
from astro_chart import SIGNS  # noqa: E402
from astro_ephemeris import PLANET_CN  # noqa: E402
from astro_knowledge import (ASPECT_MEANINGS, BOOK_SOURCES, DISCLAIMER,  # noqa: E402
                             DOMAIN_LABELS, HOUSE_MEANINGS, PLANET_MEANINGS,
                             SIGN_PROFILES)

PERIOD_ORDER = ['day', 'week', 'month', 'half_year', 'year']


def _fm(data: dict) -> str:
    """极简 YAML frontmatter（空值键跳过；特殊字符加引号）。"""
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


def _fmt_lon(lon: float) -> str:
    if lon is None:
        return '-'
    from astro_chart import sign_of
    s = sign_of(lon)
    return f"{s['sign']} {s['deg']:.1f}°"


def _bar(score: int, width: int = 10) -> str:
    """0-100 分 → 文本进度条。"""
    n = max(0, min(width, round(score / 100 * width)))
    return '█' * n + '░' * (width - n)


# ---------------------------------------------------------------- 星盘段
def render_chart_section(chart: dict) -> str:
    lines = ['## 一、本命星盘总览', '']
    p = chart['planets']
    big3 = [f"**太阳星座：{p['Sun']['sign']}**",
            f"**月亮星座：{p['Moon']['sign']}**"]
    if chart.get('asc_sign'):
        big3.append(f"**上升星座：{chart['asc_sign']}**")
    else:
        big3.append('**上升星座：（出生时辰未知，宫位与上升不可用）**')
    lines.append(' ｜ '.join(big3))
    if p['Sun'].get('cusp_warning'):
        lines.append('\n> ⚠️ 太阳位于星座边界 ±0.6° 内，出生时间误差可能影响归属。')
    if p['Moon'].get('cusp_warning'):
        lines.append('> ⚠️ 月亮位于星座边界 ±0.6° 内，建议核实精确出生时间。')
    lines.append('')

    lines.append('### 行星落座')
    lines.append('')
    lines.append('| 行星 | 星座 | 度数 | 宫位 | 逆行 |')
    lines.append('|---|---|---|---|---|')
    for name in ['Sun', 'Moon', 'Mercury', 'Venus', 'Mars',
                 'Jupiter', 'Saturn', 'Uranus', 'Neptune', 'Pluto']:
        pl = p[name]
        house = f"{pl['house']}宫" if pl.get('house') else '-'
        retro = '℞ 逆行' if pl.get('retro') else ''
        prof = SIGN_PROFILES[pl['sign']]
        lines.append(f"| {PLANET_CN[name]}（{PLANET_MEANINGS[name]['domain']}） "
                     f"| {pl['sign']} | {pl['deg']:.1f}° | {house} | {retro} |")
    lines.append('')

    if chart.get('houses'):
        lines.append(f"### 十二宫位（{chart['house_system']}）")
        lines.append('')
        lines.append('| 宫位 | 宫头星座 | 人生领域 |')
        lines.append('|---|---|---|')
        for i, c in enumerate(chart['houses'], 1):
            nm, domain, desc = HOUSE_MEANINGS[i]
            lines.append(f'| {i}宫·{nm} | {_fmt_lon(c)} | {domain} |')
        lines.append('')

    bal = chart['balance']
    lines.append('### 元素 / 模式能量分布（量化）')
    lines.append('')
    lines.append('| 维度 | 权重占比 | 分布行星 |')
    lines.append('|---|---|---|')
    for e in ('火', '土', '风', '水'):
        info = bal['element'][e]
        names = '、'.join(PLANET_CN[x] for x in info['planets']) or '—'
        lines.append(f"| {e}元素 | {_bar(round(info['pct']))} {info['pct']}% | {names} |")
    for m in ('基本', '固定', '变动'):
        info = bal['mode'][m]
        names = '、'.join(PLANET_CN[x] for x in info['planets']) or '—'
        lines.append(f"| {m}模式 | {_bar(round(info['pct']))} {info['pct']}% | {names} |")
    lines.append('')
    lines.append(f"> 主导元素：**{bal['dominant_element']}**；待补强元素：**{bal['lacking_element']}**"
                 f"（详见开运指南）。")
    lines.append('')

    if chart.get('aspects'):
        lines.append('### 本命相位（前 12 条，按紧度排序）')
        lines.append('')
        lines.append('| 行星1 | 相位 | 行星2 | 容许度 | 含义 |')
        lines.append('|---|---|---|---|---|')
        for a in chart['aspects'][:12]:
            n1 = PLANET_CN.get(a['p1'], a['p1'])
            n2 = PLANET_CN.get(a['p2'], a['p2'])
            meaning = ASPECT_MEANINGS[a['name']]['nature']
            lines.append(f"| {n1} | {a['symbol']} {a['name']} | {n2} "
                         f"| {a['orb']:.1f}° | {meaning} |")
        lines.append('')

    # 太阳/月亮星座档案
    sun = p['Sun']['sign']
    moon = p['Moon']['sign']
    prof = SIGN_PROFILES[sun]
    lines.append(f"### 太阳{sun}·人格档案")
    lines.append('')
    lines.append(f"关键词：{' / '.join(prof['keywords'])}　守护星：{prof['ruler']}　"
                 f"元素：{prof['element']}　模式：{prof['mode']}")
    lines.append('')
    lines.append(f"- **性格原型**：{prof['personality']}")
    lines.append(f"- **优势**：{prof['strengths']}")
    lines.append(f"- **功课**：{prof['challenges']}")
    lines.append(f"- **爱情模式**：{prof['love']}")
    lines.append(f"- **事业方向**：{prof['career']}")
    lines.append(f"- **财富模式**：{prof['wealth']}")
    lines.append(f"- **健康提示**：{prof['health']}")
    lines.append('')
    lines.append(f"### 月亮{moon}·情绪内核")
    lines.append('')
    lines.append(f"{SIGN_PROFILES[moon]['personality']}")
    lines.append('')
    lines.append(f"> 月亮星座代表独处与亲密状态下的真实你：安全感来源与情绪反应模式。")
    lines.append('')
    return '\n'.join(lines)


# ---------------------------------------------------------------- 运势段
def render_scores_table(scores: dict) -> str:
    lines = ['| 领域 | 评分 | 等级 |', '|---|---|---|']
    for d in DOMAIN_LABELS:
        info = scores['domains'][d]
        lines.append(f"| {d} | {_bar(info['score'])} {info['score']} | "
                     f"{info['icon']} {info['rating']} |")
    lines.append(f"| **综合** | {_bar(scores['overall'])} **{scores['overall']}** "
                 f"| {scores['overall_icon']} **{scores['overall_rating']}** |")
    return '\n'.join(lines)


def render_period_section(fc: dict) -> str:
    lines = [f"### {fc['label']}（{fc['date_range']}）", '']
    s = fc['scores']
    lines.append(f"**综合 {s['overall']} 分（{s['overall_icon']} {s['overall_rating']}，"
                 f"置信度 {int(s['confidence'] * 100)}%，有效行运相位 {s['n_events']} 个）**")
    lines.append('')
    lines.append('| 领域 | 评分 | 等级 |')
    lines.append('|---|---|---|')
    for d in DOMAIN_LABELS:
        info = s['domains'][d]
        lines.append(f"| {d} | {_bar(info['score'])} {info['score']} "
                     f"| {info['icon']} {info['rating']} |")
    lines.append('')
    if fc.get('key_events'):
        lines.append('**关键行运事件**（按影响力排序）：')
        lines.append('')
        for e in fc['key_events']:
            natal_cn = PLANET_CN.get(e['natal'], e['natal'])
            lines.append(f"- `{e['date']}` {e['transit_cn']}{e['symbol']}{e['aspect']}本命{natal_cn}"
                         f"（{e['direction']}，容许度 {e['orb']:.1f}°）：{e['theme']}")
        lines.append('')
    for e in fc.get('ingress') or []:
        lines.append(f"- 🏠 `{e['date']}` {e['planet_cn']}由 {e['from_house']}宫进入 "
                     f"{e['to_house']}宫：{e['theme']}")
    for e in fc.get('sign_ingress') or []:
        lines.append(f"- ♻️ `{e['date']}` {e['planet_cn']}由{e['from_sign']}进入{e['to_sign']}："
                     f"{e['theme']}")
    if fc.get('ingress') or fc.get('sign_ingress'):
        lines.append('')
    lines.append(f"> 💡 {fc['advice']}")
    lines.append('')
    return '\n'.join(lines)


# ---------------------------------------------------------------- 开运段
def render_remedy_section(remedy: dict) -> str:
    n = remedy['natal']
    t = remedy['transit']
    s = remedy['summary']
    lines = ['## 四、开运指南', '']
    lines.append('### 本命守护')
    lines.append('')
    lines.append('| 层级 | 星座 | 守护石 | 水晶 | 幸运色 | 幸运数字 | 方位 | 佩戴建议 |')
    lines.append('|---|---|---|---|---|---|---|---|')
    rows = [('太阳·外在人格', n['sun']), ('月亮·情绪内核', n['moon'])]
    if n['asc']:
        rows.append(('上升·气场面具', n['asc']))
    for label, r in rows:
        lines.append(f"| {label} | {r['sign']} | {r['stone']} | {r['crystal']} "
                     f"| {'、'.join(r['colors'])} | {'、'.join(map(str, r['numbers']))} "
                     f"| {r['direction']} | {r['wear']} |")
    lines.append('')
    eb = n['element_boost']
    lines.append('### 元素补强')
    lines.append('')
    lines.append(f"> {n['element_note']}")
    lines.append('')
    lines.append(f"- 推荐色：{'、'.join(eb['colors'])}")
    lines.append(f"- 推荐晶石：{'、'.join(eb['stones'])}")
    lines.append(f"- 日常功课：{eb['advice']}")
    lines.append('')
    lines.append('### 当期行运加持')
    lines.append('')
    if t.get('planet'):
        lucky = t.get('lucky') or {}
        lines.append(f"- 当期佩戴：**{t['wear']}**（{t['why']}）")
        if lucky:
            lines.append(f"- 当期幸运数字：**{lucky.get('number')}**　幸运色：**{lucky.get('color')}**")
    else:
        lines.append(f"- {t['why']}")
    lines.append('')
    lines.append('### 速查卡')
    lines.append('')
    for k, v in s.items():
        if isinstance(v, list):
            v = '、'.join(map(str, v))
        lines.append(f'- **{k}**：{v}')
    lines.append('')
    lines.append('> 晶石/色彩建议源自西方生辰石传统与色彩心理学文化，仅为文化参考。')
    lines.append('')
    return '\n'.join(lines)


# ---------------------------------------------------------------- 总装
def render_markdown(profile: dict, chart: dict, forecasts: dict,
                    remedy: dict) -> str:
    today = datetime.date.today().isoformat()
    parts = []
    sun_sign = chart['planets']['Sun']['sign']
    parts.append(_fm({
        'type': 'astro_fortune', 'version': __version__,
        'name': profile.get('name') or '用户',
        'birth': profile.get('birth'), 'city': profile.get('city'),
        'sun_sign': sun_sign, 'moon_sign': chart['planets']['Moon']['sign'],
        'asc_sign': chart.get('asc_sign') or '',
        'generated': today,
        'tags': ['星座运势', sun_sign, chart['planets']['Moon']['sign']],
    }))
    parts.append(f"# {profile.get('name') or '用户'} 的星盘与运势报告")
    parts.append('')
    parts.append(f"- 出生：{profile.get('birth')}（{profile.get('birth_note', '公历')}）"
                 f"｜ 出生地：{profile.get('city')}"
                 + (f"（{profile['lat']:.2f}°N, {profile['lon']:.2f}°E）"
                    if profile.get('lat') is not None else ''))
    parts.append(f"- 宫位制：{chart['house_system']} ｜ 生成日期：{today} ｜ "
                 f"引擎版本：astro-fortune v{__version__}")
    parts.append('')
    parts.append(render_chart_section(chart))

    avail = [p for p in PERIOD_ORDER if p in (forecasts or {})]
    if avail:
        first = forecasts[avail[0]]
        parts.append('## 二、量化评分总览（' + first['label'] + '快照）')
        parts.append('')
        parts.append(render_scores_table(first['scores']))
        parts.append('')
        parts.append('## 三、分时段运势')
        parts.append('')
        for p in avail:
            parts.append(render_period_section(forecasts[p]))
    parts.append(render_remedy_section(remedy))

    parts.append('## 五、权威体系与免责说明')
    parts.append('')
    parts.append('本报告的解读框架建模于以下经典占星著作体系（内容均为原创撰写）：')
    parts.append('')
    for b in BOOK_SOURCES:
        parts.append(f'- {b}')
    parts.append('')
    parts.append('**量化模型说明**：评分基于行运行星与本命盘的相位关系，'
                 '按「行运星权重 × 相位性质 × 容许度紧度」加权聚合，'
                 '经 tanh 归一化为 0-100 分；置信度由有效相位数量与紧度决定。')
    parts.append('')
    parts.append(f'> ⚠️ **免责声明**：{DISCLAIMER}')
    parts.append('')
    return '\n'.join(parts)


def render_json(profile: dict, chart: dict, forecasts: dict, remedy: dict) -> str:
    """机器可读 JSON（量化分析二次加工用）。"""
    out = {
        'version': __version__,
        'generated': datetime.date.today().isoformat(),
        # 下划线键是 CLI 内部量（儒略日/时辰标记），不进交付 JSON
        'profile': {k: v for k, v in profile.items() if not k.startswith('_')},
        'chart': chart,
        'forecasts': {p: {'label': f['label'], 'date_range': f['date_range'],
                          'scores': f['scores'], 'key_events': f['key_events'],
                          'ingress': f.get('ingress', []),
                          'sign_ingress': f.get('sign_ingress', [])}
                      for p, f in (forecasts or {}).items()},
        'remedy': remedy,
        'disclaimer': DISCLAIMER,
    }
    return json.dumps(out, ensure_ascii=False, indent=2, default=str)


# ---------------------------------------------------------------- 精简输出（对话场景）
def big3_line(profile: dict, chart: dict) -> str:
    p = chart['planets']
    asc = chart.get('asc_sign')
    return (f"太阳{p['Sun']['sign']}／月亮{p['Moon']['sign']}"
            + (f"／上升{asc}" if asc else '／上升未知（时辰缺失）'))


def _domain_inline(scores: dict) -> str:
    return '／'.join(f"{d} {scores['domains'][d]['score']}"
                     f"{scores['domains'][d]['icon']}" for d in DOMAIN_LABELS)


def render_daily_digest(profile: dict, chart: dict, fc: dict, remedy: dict,
                        start: datetime.date) -> str:
    """今日运势速递：对话式精简 Markdown（stdout 直出，不落文件）。"""
    s = fc['scores']
    lines = [f"## 🌞 {profile.get('name') or '用户'} · {fc['label']}速递"
             f"（{start.isoformat()}）", '']
    lines.append(f"**{big3_line(profile, chart)}**"
                 f"（{profile.get('city')} · {profile.get('birth')}）")
    lines.append('')
    lines.append(f"### 综合 {s['overall']} 分 {s['overall_icon']} {s['overall_rating']}"
                 f" ｜ 置信度 {int(s['confidence'] * 100)}%")
    lines.append('')
    lines.append('| ' + ' | '.join(DOMAIN_LABELS) + ' |')
    lines.append('|' + '---|' * len(DOMAIN_LABELS))
    lines.append('| ' + ' | '.join(
        f"{s['domains'][d]['score']}{s['domains'][d]['icon']}" for d in DOMAIN_LABELS) + ' |')
    lines.append('')

    events = [e for e in (fc.get('key_events') or [])
              if e.get('date') == start.isoformat()] or (fc.get('key_events') or [])
    best = max(DOMAIN_LABELS, key=lambda d: s['domains'][d]['score'])
    worst = min(DOMAIN_LABELS, key=lambda d: s['domains'][d]['score'])
    lines.append('**今日三句话**')
    lines.append('')
    if events:
        e = events[0]
        lines.append(f"1. {e['transit_cn']}{e['symbol']}{e['aspect']}本命"
                     f"{PLANET_CN.get(e['natal'], e['natal'])}：{e['theme']}")
    else:
        lines.append('1. 今日行运安静，没有紧相位事件——节奏平缓的一天，适合处理例行事务。')
    lines.append(f"2. 最旺的是**{best}**（{s['domains'][best]['score']} 分），"
                 f"最需留意的是**{worst}**（{s['domains'][worst]['score']} 分），"
                 '把最重要的安排放在顺的领域。')
    lines.append(f"3. {fc['advice']}")
    lines.append('')
    if events:
        lines.append('**关键行运**')
        lines.append('')
        for e in events[:3]:
            lines.append(f"- `{e['date']}` {e['transit_cn']}{e['symbol']}{e['aspect']}本命"
                         f"{PLANET_CN.get(e['natal'], e['natal'])}：{e['theme']}")
        lines.append('')
    summ = remedy['summary']
    lucky = (remedy.get('transit') or {}).get('lucky') or {}
    wear = (remedy.get('transit') or {}).get('wear') or summ.get('当期佩戴')
    tip = f"**开运贴士**：今日佩戴 {wear} ｜ 幸运色 {'、'.join(summ['幸运色'])}"
    if lucky.get('color') and lucky['color'] not in summ['幸运色']:
        tip += f"／{lucky['color']}"
    tip += f" ｜ 幸运数字 {'、'.join(map(str, summ['幸运数字']))} ｜ 方位 {summ['开运方位']}"
    lines.append(tip)
    lines.append('')
    lines.append(f'> ⚠️ **免责声明**：{DISCLAIMER}')
    lines.append('')
    return '\n'.join(lines)


def render_concise(profile: dict, chart: dict, forecasts: dict,
                   remedy: dict) -> str:
    """多时段精简速览（analyze --concise）：对话式 stdout 输出。"""
    lines = [f"## ⚡ 星运速览 · {profile.get('name') or '用户'}"
             f"（{big3_line(profile, chart)}）", '']
    lines.append(f"{chart['house_system']} ｜ 引擎 astro-fortune v{__version__} ｜ "
                 f"{datetime.date.today().isoformat()}")
    lines.append('')
    avail = [p for p in PERIOD_ORDER if p in (forecasts or {})]
    for p in avail:
        fc = forecasts[p]
        s = fc['scores']
        lines.append(f"- **{fc['label']}（{fc['date_range']}）** "
                     f"{s['overall']} 分 {s['overall_icon']} {s['overall_rating']}"
                     f"（置信度 {int(s['confidence'] * 100)}%）：{_domain_inline(s)}")
    lines.append('')
    first = forecasts[avail[0]] if avail else None
    if first and first.get('key_events'):
        lines.append(f"**关键行运（{first['label']}）**")
        lines.append('')
        for e in first['key_events'][:4]:
            lines.append(f"- `{e['date']}` {e['transit_cn']}{e['symbol']}{e['aspect']}本命"
                         f"{PLANET_CN.get(e['natal'], e['natal'])}"
                         f"（容许度 {e['orb']:.1f}°）：{e['theme']}")
        lines.append('')
    summ = remedy['summary']
    lines.append(f"**开运速记**：主守护石 {summ['主守护石']} ｜ "
                 f"当期佩戴 {summ.get('当期佩戴', '-')} ｜ "
                 f"幸运色 {'、'.join(summ['幸运色'])} ｜ 幸运数字 "
                 f"{'、'.join(map(str, summ['幸运数字']))}")
    lines.append('')
    lines.append(f'> ⚠️ **免责声明**：{DISCLAIMER}')
    lines.append('')
    return '\n'.join(lines)


# ---------------------------------------------------------------- 情侣合盘渲染
def render_synastry_markdown(data: dict) -> str:
    """合盘 Markdown 报告：总评四维 + 亮点暗点 + 元素化学 + 相处建议。"""
    pa, pb = data['profile_a'], data['profile_b']

    def _p_line(tag: str, p: dict) -> str:
        big3 = f"太阳{p['sun']}／月亮{p['moon']}" + (f"／上升{p['asc']}" if p['asc'] else '／上升未知')
        return (f"- **{tag} · {p['name']}**：{big3}"
                f"（{p['birth']} {p['birth_time'] or '时辰未知'}，{p['city']}）")

    parts = [_fm({'type': 'astro_synastry', 'version': __version__,
                  'name_a': pa['name'], 'name_b': pb['name'],
                  'birth_a': pa['birth'], 'birth_b': pb['birth'],
                  'generated': data['generated'],
                  'overall': data['overall'],
                  'tags': ['情侣合盘', pa['sun'], pb['sun']]})]
    parts.append(f"# {pa['name']} × {pb['name']} 情侣合盘")
    parts.append('')
    parts.append(_p_line('A', pa))
    parts.append(_p_line('B', pb))
    parts.append(f"- 生成：{data['generated']} ｜ 引擎 astro-fortune v{__version__} ｜ "
                 f"交叉相位 {data['n_events']} 个")
    parts.append('')
    if not (pa['time_known'] and pb['time_known']):
        parts.append('> ⚠️ 双方中存在未知的出生时辰：上升/宫位缺席，月亮亦可能有 ±6° 偏差，'
                     '置信度已按 0.8 折减；补充时辰后可重排更准的合盘。')
        parts.append('')

    parts.append('## 一、合盘总评')
    parts.append('')
    parts.append(f"**综合 {data['overall']} 分 {data['overall_icon']} {data['overall_label']}"
                 f" ｜ 置信度 {int(data['confidence'] * 100)}%**")
    parts.append('')
    parts.append('| 维度 | 评分 | 等级 | 说明 |')
    parts.append('|---|---|---|---|')
    from astro_synastry import SYNASTRY_DIMS, DIM_ORDER
    for d in DIM_ORDER:
        info = data['dims'][d]
        parts.append(f"| {info['icon']} {d} | {_bar(info['score'])} {info['score']} "
                     f"| {info['rating']} | {SYNASTRY_DIMS[d]['desc']} |")
    parts.append('')

    for title, key, head in (('## 二、关系亮点（正向 Top 5）', 'positives', '合相/和谐相位'),
                             ('## 三、磨合暗点（张力 Top 5）', 'tensions', '刑冲等张力相位')):
        items = data['highlights'][key]
        parts.append(title)
        parts.append('')
        if not items:
            parts.append(f'（无显著{head}）')
            parts.append('')
            continue
        parts.append('| A 方 | 相位 | B 方 | 容许度 | 注解 |')
        parts.append('|---|---|---|---|---|')
        for e in items:
            parts.append(f"| {e['a_cn']} | {e['symbol']} {e['name']} | {e['b_cn']} "
                         f"| {e['orb']:.1f}° | {e['note']} |")
        parts.append('')

    el = data['element']
    parts.append('## 四、元素化学')
    parts.append('')
    parts.append(f"- **主导元素**：A {el['element_a']} × B {el['element_b']}"
                 f" →「{el['label']}」（契合度 {el['affinity']:.0%}）：{el['note']}")
    parts.append(f"- **太阳互照**：{el['sun']['a']} × {el['sun']['b']}"
                 f" →「{el['sun']['label']}」（{el['sun']['affinity']:.0%}）")
    parts.append(f"- **月亮互照**：{el['moon']['a']} × {el['moon']['b']}"
                 f" →「{el['moon']['label']}」（{el['moon']['affinity']:.0%}）")
    if 'asc' in el:
        parts.append(f"- **上升互照**：{el['asc']['a']} × {el['asc']['b']}"
                     f" →「{el['asc']['label']}」（{el['asc']['affinity']:.0%}）")
    parts.append('')

    parts.append('## 五、相处建议')
    parts.append('')
    for i, a in enumerate(data['advice'], 1):
        parts.append(f'{i}. {a}')
    parts.append('')
    parts.append('## 六、权威体系与免责说明')
    parts.append('')
    parts.append('合盘框架建模于以下经典占星著作的关系分析体系（内容均为原创撰写）：')
    parts.append('')
    for b in BOOK_SOURCES:
        parts.append(f'- {b}')
    parts.append('')
    parts.append('**量化模型说明**：合盘评分为双人本命盘交叉相位按'
                 '「配对轴 × 相位性质 × 容许度紧度」加权聚合（亲密/沟通/稳定/激情四维），'
                 'tanh 归一化为 0-100 分；激情维度对刑冲相位另计张力火花加成。')
    parts.append('')
    parts.append(f'> ⚠️ **免责声明**：{data["disclaimer"]}')
    parts.append('')
    return '\n'.join(parts)


def render_synastry_json(data: dict) -> str:
    """合盘机器可读 JSON。"""
    return json.dumps(data, ensure_ascii=False, indent=2, default=str)
