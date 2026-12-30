#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""astro-fortune 的 MCP stdio 服务（纯标准库，零第三方依赖）。

为什么要有这一层：专家在对话里要能直接"排盘""今日运势""合盘""复盘校准"，
而不是让用户去终端敲命令。能力全在 astro_cli / astro_report / knowledge_base
里，这里只做协议包装，不重复实现任何占星或存储逻辑。

三条不能破的规矩：

1. **stdout 只能出协议帧。** 工具在调用期间把 stdout 临时改道到内存缓冲——
   万一某条路径里有人 print 了一句调试，那句话会被塞进结果的
   `_stdout_capture`，而不是搅坏 JSON-RPC 帧。改道只发生在单次调用内，
   **绝不做导入期全局改道**（那样连 traceback 都看不见，也没法调试）。
2. **一行一帧**（换行分隔的 JSON-RPC 2.0），写完立刻 flush。
3. **错误也回帧**：业务失败用 `isError: true` + 人话说明，不抛异常把进程干掉。
   CLI 的参数校验抛的是 SystemExit，这里也必须接住——否则服务直接退出。

启动：`python scripts/astro_mcp_server.py`（stdio）。
调试：`--inspect` 把工具表打到 stderr；`--check` 跑一次自检（不依赖任何 MCP 客户端）。
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import io
import json
import os
import re
import sys
import types

sys.dont_write_bytecode = True  # 交付包禁止 .pyc 字节码残留

_SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from astro___init__ import __version__            # noqa: E402
import astro_chart as chart_mod                   # noqa: E402
import astro_cities as cities                     # noqa: E402
import astro_cli as cli                           # noqa: E402
import astro_forecast as forecast                 # noqa: E402
import astro_knowledge as know                    # noqa: E402
from astro_ephemeris import PLANET_CN             # noqa: E402
import astro_kb_astro_store as astro_store        # noqa: E402
import astro_kb_kb_adapters as kb_adapters        # noqa: E402
import astro_kb_kb_reader as kb_reader            # noqa: E402
import astro_kb_kb_render as kb_render            # noqa: E402
import astro_kb_kb_sync as kb_sync                # noqa: E402
import astro_report as report                     # noqa: E402
import astro_remedy as remedy_mod                 # noqa: E402
import astro_scoring as scoring                   # noqa: E402
import astro_synastry as synastry_mod             # noqa: E402

PROTOCOL_VERSION = '2024-11-05'
SERVER_NAME = 'astro-fortune'
SERVER_VERSION = __version__
PERIODS = tuple(forecast.PERIODS)          # 时段权威在引擎里，这里只做校验副本


# ------------------------------------------------------------------ 工具表
# description 是给模型看的触发条件：写清"什么时候用这个"，不只是"这个干什么"。

def _t(name, desc, props=None, required=None):
    return {'name': name, 'description': desc,
            'inputSchema': {'type': 'object', 'properties': props or {},
                            'required': required or []}}


S = {'type': 'string'}
I = {'type': 'integer'}
B = {'type': 'boolean'}
WHO = {**S, 'description': '称呼（档案键的一部分）'}
BIRTH = {**S, 'description': '公历生日 1990-05-20 / 1990/5/20 / 1990年5月20日'}
TIME = {**S, 'description': '出生时间 HH:MM，留空按正午排盘'}
CITY = {**S, 'description': '出生城市（内置 100+ 中国城市；'
                            '未收录时用 lat/lon 直接给坐标）'}
NO_TIME = {**B, 'description': '明确声明时辰未知（上升/宫位缺失并标注）'}
LAT = {**S, 'description': '纬度，如 39.9042'}
LON = {**S, 'description': '经度（东经为正），如 116.4074'}
DATE = {**S, 'description': '起始日 YYYY-MM-DD，留空取今天'}
PERSIST = {**B, 'description': '是否写入本地历史库（history/rate/calibrate 依赖它）'}

TOOLS = [
    _t('astro_chart',
       '给一个人排本命盘：太阳/月亮/上升、十大行星落座落宫、主要相位、四元素分布。'
       '用户报出生日（+时间、城市）想看"我的盘"时调用。'
       '城市未收录会返回明确提示，改传 lat/lon。',
       {'name': WHO, 'birth': BIRTH, 'time': TIME, 'city': CITY,
        'no_time': NO_TIME, 'lat': LAT, 'lon': LON, 'gender': S,
        'persist': PERSIST}, ['birth']),
    _t('astro_daily',
       '今日（或指定日）运势速递：综合分+六领域分+三句话+开运贴士，'
       '已经是排版好的中文文本，直接给用户看。日档问询优先用它，别用 astro_forecast。',
       {'name': WHO, 'birth': BIRTH, 'time': TIME, 'city': CITY, 'no_time': NO_TIME,
        'lat': LAT, 'lon': LON, 'date': DATE, 'persist': PERSIST}, ['birth']),
    _t('astro_forecast',
       '按时段出量化运势（综合分、六领域分、置信度、关键行运事件、过宫与换座日期、建议）。'
       '用户问"这周/这个月/今年/未来半年"运势时调用；period=day/week/month/'
       'half_year/year。要"今天怎么样"用 astro_daily。',
       {'name': WHO, 'birth': BIRTH, 'time': TIME, 'city': CITY, 'no_time': NO_TIME,
        'lat': LAT, 'lon': LON, 'period': {**S, 'description': '默认 day'},
        'date': DATE, 'persist': PERSIST}, ['birth']),
    _t('astro_remedy',
       '开运指南：本命守护石/幸运色/数字/方位 + 当期行运佩戴建议。'
       '用户问"戴什么/今天穿什么颜色/开运方位"时调用。',
       {'name': WHO, 'birth': BIRTH, 'time': TIME, 'city': CITY,
        'no_time': NO_TIME, 'lat': LAT, 'lon': LON, 'date': DATE}, ['birth']),
    _t('astro_synastry',
       '情侣/伙伴合盘：两张本命盘的交叉相位 → 亲密/沟通/稳定/激情四维评分 + 元素化学'
       '+ 相处建议。用户问两个人合不合、要合盘报告时调用。'
       '需要 birth_b（另一个人的生日），其余 *_b 同理。',
       {'name_a': WHO, 'birth_a': BIRTH, 'time_a': TIME, 'city_a': CITY,
        'no_time_a': NO_TIME, 'name_b': WHO, 'birth_b': BIRTH, 'time_b': TIME,
        'city_b': CITY, 'no_time_b': NO_TIME}, ['birth_a', 'birth_b']),
    _t('astro_knowledge',
       '查内置占星释义库（12 星座画像 / 10 行星含义 / 12 宫位 / 相位 / 行运主题 / '
       '时段建议）。要在回答里补"金星代表什么""5 宫管什么"这类权威释义时调用；'
       'topic 留空返回可选清单。',
       {'topic': {**S, 'description': 'sign/planet/house/aspect/transit/period 之一，'
                                      '键名用中文或英文名'},
        'key': S, 'list': B}),
    _t('astro_cities',
       '确认城市在内置坐标库里能不能查到（排盘必填城市或坐标）。'
       '用户说的地名生僻、或排盘报了"未找到城市"时调用；返回标准名与经纬度。',
       {'query': {**S, 'description': '城市名，如 北京 / 上海市 / 吉林（市）'},
        'list': {**B, 'description': 'true 则返回全部内置城市'}}),
    _t('astro_history',
       '读取本地历史库里某人的运势评分序列（趋势用）。'
       '前提是此前带 persist=true 的调用或 CLI analyze 落过库；空结果会说明原因。',
       {'name': WHO, 'birth': BIRTH, 'city': CITY,
        'period': {**S, 'description': '默认 day'}, 'limit': I},
       ['name', 'birth']),
    _t('astro_rate',
       '复盘：用户对某天的实际感受打 1-5 分，存进历史库，之后 astro_calibrate 才能'
       '算预测偏差。用户说"昨天确实挺顺/不准"这类反馈时调用。',
       {'name': WHO, 'birth': BIRTH, 'city': CITY, 'date': DATE,
        'score': {**I, 'description': '1-5，5 最好'}, 'note': S},
       ['name', 'birth', 'date', 'score']),
    _t('astro_calibrate',
       '把"预测分"和"用户实际打分"配对做校准对比：样本数、平均绝对误差、系统偏差'
       '（正=实际好于预测）。用户问"你以前准不准"时调用。',
       {'name': WHO, 'birth': BIRTH, 'city': CITY, 'limit': I},
       ['name', 'birth']),
    _t('astro_kb',
       '知识库目标管理与同步：把星盘卡/运势卡/日报推进 Obsidian、Markdown 目录、'
       'SQLite、JSON、CSV，或 ima/Dify/语雀/思源/flomo/Notion。'
       'action=list_targets|add_target|remove_target|sync|search。'
       '用户说"存到我的知识库/笔记里"时调用；凭证一律走环境变量，不要写进参数。',
       {'action': {**S, 'description': 'list_targets|add_target|remove_target|sync|search'},
        'target_name': {**S, 'description': '目标名（add/remove/sync 用）'},
        'type': {**S, 'description': '目标类型，见 list_targets 返回的可选值'},
        'path': {**S, 'description': '本地目录或 sqlite 文件路径'},
        'options': {'type': 'object', 'description': '如 {"dataset_id":"..."}；'
                                                     '凭证放环境变量别放这里'},
        'query': {**S, 'description': 'search 的检索词'},
        'name': WHO, 'birth': BIRTH, 'time': TIME, 'city': CITY,
        'no_time': NO_TIME, 'lat': LAT, 'lon': LON, 'date': DATE,
        'periods': {**S, 'description': 'sync 要推的时段，逗号分隔，默认全部'}}),
    _t('astro_self_check',
       '自检：版本一致性、模块可导入性、评分/城市库/知识库体量、免责声明在场。'
       '接入方怀疑服务不可用，或发布前要确认引擎完好时调用。不需要参数。',
       {'placeholder': S}),
]

TOOL_NAMES = [t['name'] for t in TOOLS]


# ------------------------------------------------------------------ 参数桥接
def _coord(a: dict, key: str):
    """坐标容忍数字与字符串两种给法（模型两类都会出现）。"""
    raw = a.get(key)
    if raw in (None, ''):
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        raise SystemExit(f'❌ {key} 要写数字，收到「{raw}」') from None


def _ns(a: dict, **over) -> types.SimpleNamespace:
    """工具参数 → astro_cli.build_profile 认的 args 形状。"""
    ns = types.SimpleNamespace(
        name=str(a.get('name') or '用户'),
        gender=str(a.get('gender') or ''),
        birth=str(a.get('birth') or ''),
        time=str(a.get('time') or ''),
        city=str(a.get('city') or ''),
        no_time=bool(a.get('no_time')),
        lat=_coord(a, 'lat'), lon=_coord(a, 'lon'))
    ns.__dict__.update(over)
    return ns


def _need(a: dict, *keys):
    """工具入参是模型给的，缺字段要在这一层变成人话，别抛 KeyError。"""
    missing = [k for k in keys if a.get(k) in (None, '')]
    if missing:
        raise SystemExit('❌ 缺少参数：' + '、'.join(missing))


def _int(a: dict, key: str, default: int = None) -> int:
    raw = a.get(key, default)
    if raw in (None, ''):
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise SystemExit(f'❌ {key} 要写整数，收到「{raw}」') from None


def _profile(a: dict) -> dict:
    _need(a, 'birth')
    return cli.build_profile(_ns(a))


def _chart(profile: dict) -> dict:
    return chart_mod.natal_chart(profile['_jd_ut'], profile['lat'], profile['lon'],
                                 birth_time_known=profile['_time_known'])


def _start_date(a: dict) -> datetime.date:
    return cli.parse_date(a.get('date'))


def _persist(profile: dict, c: dict, fcs: dict, start: datetime.date) -> str:
    key = astro_store.save_chart(profile, c)
    for p, fc in fcs.items():
        astro_store.save_forecast(key, p, start.isoformat(), fc)
    return key


def _period(a: dict) -> str:
    """时段解析：接受 day/week…、引擎标签（今日运势）与裸中文（本周）。"""
    p = str(a.get('period') or 'day').strip()
    if p in forecast.PERIODS:
        return p
    low = p.lower().replace('-', '_')
    if low in forecast.PERIODS:
        return low
    hit = next((pid for pid, cfg in forecast.PERIODS.items()
                if cfg['label'] == p or p in cfg['label']), None)
    if hit:
        return hit
    raise SystemExit(f'❌ 未知时段「{p}」，支持：'
                     + '、'.join(f'{pid}({cfg["label"]})'
                                for pid, cfg in forecast.PERIODS.items()))


def _city_key(a: dict) -> str:
    """历史/打分/校准的档案键：城市按标准名，否则和排盘时落的库对不上。"""
    return cities.normalize_city(str(a.get('city') or ''))


# ------------------------------------------------------------------ 工具实现
def tool_chart(a: dict) -> dict:
    p = _profile(a)
    c = _chart(p)
    key = astro_store.save_chart(p, c) if a.get('persist') else \
        astro_store.profile_key(p['name'], p['birth'], p['city'])
    md = kb_render.render_chart_card(p, c, key)
    big3 = report.big3_line(p, c)
    bal = c['balance']
    return {'ok': True,
            'summary': f"{p['name']}｜{p['birth']} {p['birth_time']}｜{p['city']}"
                       f"｜{big3}",
            'lines': md.splitlines(),
            'data': {'profile_key': key, 'chart': c, 'markdown': md,
                     'dominant_element': bal['dominant_element'],
                     'lacking_element': bal['lacking_element'],
                     'time_known': c['time_known'],
                     'birth_note': p['birth_note']}}


def tool_daily(a: dict) -> dict:
    p = _profile(a)
    start = _start_date(a)
    c, fcs, rem = cli.run_chart_and_forecast(p, ['day'], start)
    if a.get('persist'):
        _persist(p, c, fcs, start)
    return {'ok': True,
            'summary': f"{p['name']} {start.isoformat()} 综合 "
                       f"{fcs['day']['scores']['overall']} 分",
            'lines': report.render_daily_digest(p, c, fcs['day'], rem,
                                                start).splitlines(),
            'data': {'date': start.isoformat(), 'scores': fcs['day']['scores'],
                     'confidence': fcs['day']['scores']['confidence'],
                     'key_events': fcs['day']['key_events']}}


def tool_forecast(a: dict) -> dict:
    p = _profile(a)
    period = _period(a)
    start = _start_date(a)
    c, fcs, rem = cli.run_chart_and_forecast(p, [period], start)
    fc = fcs[period]
    if a.get('persist'):
        _persist(p, c, fcs, start)
    return {'ok': True,
            'summary': f"{fc['label']}（{fc['date_range']}）综合 "
                       f"{fc['scores']['overall']} 分 "
                       f"{fc['scores']['overall_rating']}，置信度 "
                       f"{int(fc['scores']['confidence'] * 100)}%",
            'lines': report.render_concise(p, c, fcs, rem).splitlines(),
            'data': {'period': period, 'date_range': fc['date_range'],
                     'scores': fc['scores'], 'key_events': fc['key_events'],
                     'ingress': fc.get('ingress', []),
                     'sign_ingress': fc.get('sign_ingress', []),
                     'advice': fc['advice']}}


def tool_remedy(a: dict) -> dict:
    p = _profile(a)
    start = _start_date(a)
    c, fcs, rem = cli.run_chart_and_forecast(p, ['day'], start)
    s = rem['summary']
    lines = [f"主守护石：{s['主守护石']}", f"情绪守护石：{s['情绪守护石']}",
             f"气场守护石：{s['气场守护石']}", f"当期佩戴：{s['当期佩戴']}",
             f"幸运色：{'、'.join(s['幸运色'])}",
             f"幸运数字：{'、'.join(str(n) for n in s['幸运数字'])}",
             f"开运方位：{s['开运方位']}｜守护金属：{s['守护金属']}"]
    return {'ok': True,
            'summary': f"{p['name']} 开运：{s['主守护石']}｜"
                       f"{s['幸运色'][0]}｜方位{s['开运方位']}",
            'lines': lines,
            'data': {'remedy': rem, 'date': start.isoformat()}}


def _syn_side(a: dict, tag: str, fallback: str) -> dict:
    """合盘的一侧：只取该侧自己的字段，避免未加后缀的参数串到另一个人身上。"""
    return {'name': a.get(f'name_{tag}') or fallback,
            'birth': a.get(f'birth_{tag}'), 'time': a.get(f'time_{tag}') or '',
            'city': a.get(f'city_{tag}') or '',
            'no_time': bool(a.get(f'no_time_{tag}'))}


def tool_synastry(a: dict) -> dict:
    _need(a, 'birth_a', 'birth_b')
    pa = _profile(_syn_side(a, 'a', 'A'))
    pb = _profile(_syn_side(a, 'b', 'B'))
    ca, cb = _chart(pa), _chart(pb)
    data = synastry_mod.full_synastry(pa, pb, ca, cb)
    md = report.render_synastry_markdown(data)
    return {'ok': True,
            'summary': f"{pa['name']} × {pb['name']}：{data['overall_label']}"
                       f"（综合 {data['overall']} 分，置信度 "
                       f"{int(data['confidence'] * 100)}%）",
            'lines': md.splitlines(),
            'data': data}


_KB_SECTIONS = {'sign': ('星座画像', know.SIGN_PROFILES),
                'planet': ('行星含义', know.PLANET_MEANINGS),
                'house': ('宫位含义', know.HOUSE_MEANINGS),
                'aspect': ('相位含义', know.ASPECT_MEANINGS),
                'transit': ('行运主题', know.TRANSIT_THEMES),
                'period': ('时段建议', know.PERIOD_ADVICE)}
_PLANET_EN = {cn: en for en, cn in PLANET_CN.items()}


def _flat(v) -> str:
    if isinstance(v, dict):
        return '；'.join(f'{k}：{_flat(x)}' for k, x in v.items())
    if isinstance(v, (list, tuple)):
        return '、'.join(str(x) for x in v)
    return str(v)


def _entry_lines(value) -> list:
    if isinstance(value, dict):
        return [f'{k}：{_flat(v)}' for k, v in value.items()]
    if isinstance(value, (list, tuple)):
        return [str(x) for x in value]
    return [str(value)]


def _resolve_kb_key(section: str, table: dict, raw: str):
    """释义键名容忍别名：'金星'/'Venus'/'venus'、'5'/'5宫'/'第5宫'、'白羊'/'白羊座'。

    模型传来的键千奇百怪，直接 table[key] 会把好好的查询炸成 KeyError；
    这里唯一匹配才算命中，歧义时宁可报"可选：…"让人重问。
    """
    q = str(raw or '').strip()
    if not q:
        return None
    if section == 'house':
        m = re.search(r'\d+', q)
        if not m:
            return None
        n = int(m.group())
        return n if n in table else None
    if section == 'period':
        pid = next((p for p, cfg in forecast.PERIODS.items()
                    if q in (p, cfg['label']) or q in cfg['label']), None)
        if pid in table:
            return pid
    if section in ('planet', 'transit'):
        if q in _PLANET_EN:
            return _PLANET_EN[q]
        q = q.capitalize()
    if q in table:
        return q
    low = q.lower()
    hits = [k for k in table if str(k).lower() == low]
    if not hits:
        hits = [k for k in table if str(k).lower().startswith(low)]
    return hits[0] if len(hits) == 1 else None


def _resolve_section(q: str):
    """分区名容忍半截说法：'行星'→planet、'时段'→period、'house'→house。

    歧义（'行' 同时像行星含义与行运主题）宁可报错让模型重问，不猜。
    """
    q = str(q or '').strip().lower()
    exact = next(((tid, kv) for tid, kv in _KB_SECTIONS.items()
                  if q in (tid, kv[0])), None)
    if exact:
        return exact
    hits = [(tid, kv) for tid, kv in _KB_SECTIONS.items()
            if q and (kv[0].startswith(q) or q in kv[0])]
    return hits[0] if len(hits) == 1 else None


def tool_knowledge(a: dict) -> dict:
    topic = str(a.get('topic') or '').strip().lower()
    key = str(a.get('key') or '').strip()
    if a.get('list') or not topic:
        return {'ok': True, 'summary': '释义库分区与键数',
                'lines': [f'{name}（{topic_id}）：{len(tbl)} 条'
                          for topic_id, (name, tbl) in _KB_SECTIONS.items()],
                'data': {tid: {'label': name, 'keys': sorted(map(str, tbl))}
                         for tid, (name, tbl) in _KB_SECTIONS.items()}}
    hit = _resolve_section(topic)
    if not hit:
        raise SystemExit('❌ 未知释义分区「' + topic + '」，可选：'
                         + '、'.join(f'{tid}({name})'
                                    for tid, (name, _) in _KB_SECTIONS.items()))
    tid, (name, table) = hit
    if key:
        std = _resolve_kb_key(tid, table, key)
        if std is None:
            raise SystemExit(f'❌ {name} 里认不出「{key}」，可选：'
                             + '、'.join(sorted(map(str, table))))
        return {'ok': True, 'summary': f'{name}｜{std}',
                'lines': _entry_lines(table[std]),
                'data': {'section': name, 'key': std, 'value': table[std]}}
    return {'ok': True, 'summary': f'{name} 全 {len(table)} 条',
            'lines': [f'{k}：{_flat(v)[:80]}' for k, v in table.items()],
            'data': {'section': name, 'keys': sorted(map(str, table)),
                     'all': table}}


def tool_cities(a: dict) -> dict:
    if a.get('list'):
        names = sorted(cities.CITIES)
        return {'ok': True, 'summary': f'内置 {len(names)} 个城市',
                'lines': names, 'data': {'cities': names}}
    q = str(a.get('query') or '').strip()
    if not q:
        raise SystemExit('❌ 需要 query（城市名）或 list=true')
    info = cities.lookup(q)
    if not info:
        return {'ok': False,
                'summary': f'城市库未收录「{q}」',
                'lines': ['未收录时改用 lat/lon 直接给坐标排盘。'],
                'data': {'query': q, 'matched': False}}
    return {'ok': True,
            'summary': f"{info['city']}（{info['province']}）"
                       f"{info['lat']:.2f}°N, {info['lon']:.2f}°E",
            'lines': [f"标准名：{info['city']}", f"省份：{info['province']}",
                      f"纬度：{info['lat']:.4f}", f"经度：{info['lon']:.4f}",
                      '匹配方式：' + ('别名/后缀规范化命中' if info['matched']
                                     else '原名精确命中')],
            'data': info}


def _history_key(a: dict) -> str:
    _need(a, 'name', 'birth')
    return astro_store.profile_key(a.get('name'), cli.parse_birth(a['birth']),
                                   _city_key(a))


def tool_history(a: dict) -> dict:
    key = _history_key(a)
    rows = astro_store.history(key, _period(a), _int(a, 'limit', 30))
    if not rows:
        return {'ok': True, 'summary': f'{key} 暂无历史',
                'lines': ['（无历史）先用 astro_forecast/astro_daily 且 '
                          'persist=true 落库，或跑 CLI analyze。'],
                'data': {'profile_key': key, 'rows': []}}
    cols = ['事业', '财富', '爱情', '健康', '学业', '人际']
    lines = [f"{r['start_date']}  综合 {r['overall']}  "
             + '  '.join(f"{d}{r['domains'].get(d, 0)}" for d in cols)
             for r in rows]
    return {'ok': True, 'summary': f'{key}｜{len(rows)} 条日档历史',
            'lines': lines, 'data': {'profile_key': key, 'rows': rows}}


def tool_rate(a: dict) -> dict:
    _need(a, 'name', 'birth', 'date', 'score')
    key = _history_key(a)
    score = _int(a, 'score')
    if not (1 <= score <= 5):
        raise SystemExit(f'❌ 评分须为 1-5，收到 {score}')
    day = _start_date(a).isoformat()
    astro_store.save_rating(key, day, score, str(a.get('note') or ''))
    return {'ok': True, 'summary': f'已记录 {key} 的实际感受 {score}/5',
            'lines': ['可以用 astro_calibrate 看预测与实际的偏差。'],
            'data': {'profile_key': key, 'score': score, 'date': day}}


def tool_calibrate(a: dict) -> dict:
    key = _history_key(a)
    res = astro_store.calibration(key, _int(a, 'limit', 30))
    if not res['pairs']:
        return {'ok': True, 'summary': f'{key} 暂无可对比样本',
                'lines': ['先 astro_forecast(persist=true) 落预测，'
                          '再 astro_rate 记实际感受。'],
                'data': res}
    lines = [f"- {r['date']} 预测 {r['predicted']} vs 实际 {r['actual']}"
             f"（差 {r['err']:+}）{(' ' + r['note']) if r['note'] else ''}"
             for r in res['rows']]
    return {'ok': True,
            'summary': f"校准样本 {res['pairs']} 对｜平均绝对误差 {res['mae']} 分"
                       f"｜系统偏差 {res['bias']:+} 分（正=实际好于预测）",
            'lines': lines, 'data': res}


def _options(a: dict) -> dict:
    """目标选项：模型有时把对象写成 JSON 字符串，这里接住并给出人话报错。"""
    opts = a.get('options') or {}
    if isinstance(opts, str):
        try:
            opts = json.loads(opts)
        except json.JSONDecodeError:
            raise SystemExit('❌ options 要写成对象，例如 {"dataset_id": "abc"}') from None
    if not isinstance(opts, dict):
        raise SystemExit('❌ options 要写成键值对对象，不能是列表或单个值')
    return opts


def tool_kb(a: dict) -> dict:
    action = str(a.get('action') or 'list_targets').strip()
    if action in ('list_targets', 'list'):
        ts = kb_sync.list_targets()
        return {'ok': True, 'summary': f'已登记 {len(ts)} 个知识库目标',
                'lines': [f"- {t['name']} [{t['type']}] {t['path']}"
                          f"{'（联网）' if t['net'] else ''} {t['options']}"
                          for t in ts]
                         or ['（空）先 add_target 登记，类型：'
                             + '/'.join(kb_adapters.TARGET_TYPES)],
                'data': {'targets': ts, 'types': kb_adapters.TARGET_TYPES}}
    if action in ('add_target', 'add'):
        _need(a, 'target_name', 'type')
        res = kb_sync.add_target(a['target_name'], a['type'],
                                 str(a.get('path') or ''), _options(a))
        return {'ok': bool(res.get('success')),
                'summary': res.get('error') or f"已登记目标 {res['target']['name']}",
                'lines': [json.dumps(res.get('target') or res, ensure_ascii=False)],
                'data': res}
    if action in ('remove_target', 'remove'):
        _need(a, 'target_name')
        res = kb_sync.remove_target(a['target_name'])
        return {'ok': bool(res.get('success')),
                'summary': res.get('error') or f"已移除 {res['removed']}",
                'lines': [], 'data': res}
    if action == 'search':
        _need(a, 'query')
        res = kb_reader.search_all(a['query'])
        return {'ok': True, 'summary': f"跨目标检索“{a['query']}”",
                'lines': [json.dumps(v, ensure_ascii=False) for v in res.values()],
                'data': res}
    if action == 'sync':
        p = _profile(a)
        start = _start_date(a)
        raw = a.get('periods')
        items = raw if isinstance(raw, list) else str(raw or '').split(',')
        periods = [_period({'period': x}) for x in items if str(x).strip()] \
            or list(PERIODS)
        c, fcs, _rem = cli.run_chart_and_forecast(p, periods, start)
        res = kb_sync.sync(p, c, fcs, target=str(a.get('target_name') or ''),
                           start_date=start.isoformat())
        return {'ok': bool(res.get('success')),
                'summary': res.get('error') or
                f"同步成功：{', '.join(res['ok'])}"
                + (f"；失败：{', '.join(res['failed'])}" if res.get('failed') else ''),
                'lines': [f'- {n}: ' + ' | '.join(str(x) for x in d)
                          for n, d in (res.get('details') or {}).items()],
                'data': res}
    raise SystemExit('❌ 未知 action「' + action + '」，可选：'
                     'list_targets / add_target / remove_target / sync / search')


def _frontmatter_version(path: str) -> str:
    """从 SKILL.md 顶部抠 version，用于跨文件对账（交付面最容易漏改的就是文档）。"""
    if not os.path.exists(path):
        return ''
    with open(path, encoding='utf-8') as f:
        if f.readline().strip() != '---':
            return ''
        for line in f:
            if line.strip() == '---':
                break
            m = re.match(r'^version:\s*"?([\w.\-]+)"?\s*$', line)
            if m:
                return m.group(1)
    return ''


def tool_self_check(_a: dict) -> dict:
    """版本对账走**文件**而不是再 import 一次（同一次导入里比自己是恒等式）。"""
    root = os.path.dirname(_SCRIPTS)
    meta_path = os.path.join(root, '_meta.json')
    meta_v = ''
    if os.path.exists(meta_path):
        with open(meta_path, encoding='utf-8') as f:
            meta_v = json.load(f).get('version', '')
    skill_v = _frontmatter_version(os.path.join(root, 'SKILL.md'))
    modules = {m.__name__: 'ok' for m in
               (chart_mod, cities, cli, forecast, know, astro_store, kb_adapters,
                kb_reader, kb_render, kb_sync, report, remedy_mod, scoring,
                synastry_mod)}
    probe = cli.build_profile(_ns({'birth': '1990-05-20', 'time': '14:30',
                                   'city': '北京', 'name': '自检'}))
    c = _chart(probe)
    sun = c['planets']['Sun']['sign']
    moon = c['planets']['Moon']['sign']
    problems = []
    if meta_v and meta_v != SERVER_VERSION:
        problems.append(f'_meta.json={meta_v}')
    if skill_v and skill_v != SERVER_VERSION:
        problems.append(f'SKILL.md={skill_v}')
    if sun != '金牛座':          # 1990-05-20 的锚点值（与 Swiss Ephemeris 对照过）
        problems.append(f'自检盘太阳落在{sun}，应为金牛座')
    if not know.DISCLAIMER:
        problems.append('免责声明缺失')
    return {'ok': not problems,
            'summary': f'astro-fortune {SERVER_VERSION}｜{len(TOOLS)} 个工具｜'
                       f'自检盘 太阳{sun} 月亮{moon}'
                       + ('' if not problems else '｜⚠️ ' + '；'.join(problems)),
            'lines': [f"版本：code={SERVER_VERSION} meta={meta_v or '（无 _meta.json）'}"
                      f" skill={skill_v or '（无 SKILL.md）'}",
                      f"城市库：{len(cities.CITIES)} 座",
                      f"释义库：{sum(len(t) for _, t in _KB_SECTIONS.values())} 条",
                      f"行星：{len(c['planets'])} 颗｜相位：{len(c['aspects'])} 条",
                      f"免责声明在场：{'是' if know.DISCLAIMER else '否'}"],
            'data': {'version': SERVER_VERSION, 'meta_version': meta_v,
                     'skill_version': skill_v, 'problems': problems,
                     'tools': TOOL_NAMES, 'modules': modules,
                     'n_cities': len(cities.CITIES),
                     'chart_probe': {'sun': sun, 'moon': moon,
                                     'asc': c.get('asc_sign')}}}


def _call(tool: str, a: dict) -> dict:
    fn = {'astro_chart': tool_chart, 'astro_daily': tool_daily,
          'astro_forecast': tool_forecast, 'astro_remedy': tool_remedy,
          'astro_synastry': tool_synastry, 'astro_knowledge': tool_knowledge,
          'astro_cities': tool_cities, 'astro_history': tool_history,
          'astro_rate': tool_rate, 'astro_calibrate': tool_calibrate,
          'astro_kb': tool_kb, 'astro_self_check': tool_self_check}.get(tool)
    if fn is None:
        raise KeyError(f'未知工具 {tool}')
    return fn(a or {})


# ------------------------------------------------------------------ 协议层
def _text(r: dict) -> str:
    body = '\n'.join(str(line) for line in (r.get('lines') or []))
    head = r.get('summary', '')
    return f'{head}\n{body}'.strip() if body else head


def handle_request(msg: dict):
    """一条 JSON-RPC 请求 → 一条响应（通知返回 None，不回帧）。"""
    method = msg.get('method')
    mid = msg.get('id')
    params = msg.get('params') or {}
    if method == 'initialize':
        return {'jsonrpc': '2.0', 'id': mid, 'result': {
            'protocolVersion': params.get('protocolVersion') or PROTOCOL_VERSION,
            'capabilities': {'tools': {'listChanged': False}},
            'serverInfo': {'name': SERVER_NAME, 'version': SERVER_VERSION}}}
    if method in ('notifications/initialized', 'initialized'):
        return None
    if method == 'ping':
        return {'jsonrpc': '2.0', 'id': mid, 'result': {}}
    if method == 'tools/list':
        return {'jsonrpc': '2.0', 'id': mid, 'result': {'tools': TOOLS}}
    if method == 'tools/call':
        name = params.get('name')
        if not any(t['name'] == name for t in TOOLS):
            return {'jsonrpc': '2.0', 'id': mid, 'error': {
                'code': -32602, 'message': f'未知工具 {name!r}'}}
        sink = io.StringIO()
        try:
            with contextlib.redirect_stdout(sink):
                r = _call(name, params.get('arguments') or {})
        except SystemExit as exc:      # CLI 的参数校验走 SystemExit，必须接住
            r = {'ok': False, 'summary': str(exc.code or '参数有误'),
                 'lines': [], 'data': None}
        except KeyError as exc:
            r = {'ok': False, 'summary': f'缺参数：{exc}', 'lines': [], 'data': None}
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            r = {'ok': False, 'summary': f'参数不对：{type(exc).__name__}: {exc}',
                 'lines': [], 'data': None}
        except Exception as exc:  # noqa: BLE001 - 工具炸了也不能带走服务进程
            r = {'ok': False, 'summary': f'未预期错误：{type(exc).__name__}: {exc}',
                 'lines': [], 'data': None}
        captured = sink.getvalue().strip()
        if captured:
            # 有人往 stdout 印了东西：救回协议帧，把那句话挪进结果，别搅坏 JSON
            data = r.setdefault('data', {})
            if isinstance(data, dict):
                data['_stdout_capture'] = captured
        payload = {'ok': bool(r.get('ok')), 'summary': r.get('summary', ''),
                   'lines': r.get('lines') or [], 'data': r.get('data'),
                   'disclaimer': know.DISCLAIMER, 'skill_version': SERVER_VERSION}
        return {'jsonrpc': '2.0', 'id': mid, 'result': {
            'content': [{'type': 'text', 'text': _text(r) + '\n\n'
                         + know.DISCLAIMER}],
            'structuredContent': payload,
            'isError': not bool(r.get('ok'))}}
    if mid is None:
        return None
    return {'jsonrpc': '2.0', 'id': mid, 'error': {
        'code': -32601, 'message': f'不支持的方法 {method!r}'}}


def serve() -> int:
    """行分隔 JSON-RPC over stdio。stdout 只写响应，诊断一律走 stderr。"""
    def log(s):
        print(f'[astro-fortune] {s}', file=sys.stderr, flush=True)
    log(f'MCP stdio 已启动，{len(TOOLS)} 个工具，v{SERVER_VERSION}')
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': None, 'error': {
                'code': -32700, 'message': f'不是合法 JSON：{exc}'}}) + '\n')
            sys.stdout.flush()
            continue
        batch = msg if isinstance(msg, list) else [msg]
        for one in batch:
            if not isinstance(one, dict):
                continue
            try:
                resp = handle_request(one)
            except Exception as exc:  # noqa: BLE001
                resp = {'jsonrpc': '2.0', 'id': one.get('id'), 'error': {
                    'code': -32603,
                    'message': f'服务内部错误 {type(exc).__name__}: {exc}'}}
            if resp is not None:
                sys.stdout.write(json.dumps(resp, ensure_ascii=False,
                                            default=str) + '\n')
                sys.stdout.flush()
    log('stdin 结束，退出')
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog='astro_mcp_server',
                                 description='astro-fortune MCP stdio server')
    ap.add_argument('--inspect', action='store_true',
                    help='把工具表打到 stderr 后退出')
    ap.add_argument('--check', action='store_true', help='跑一次自检并打印结果')
    ns = ap.parse_args(list(sys.argv[1:] if argv is None else argv))
    if ns.inspect:
        for t in TOOLS:
            print(f"{t['name']:<18} {t['description'][:56]}", file=sys.stderr)
        print(f'共 {len(TOOLS)} 个工具 / v{SERVER_VERSION}', file=sys.stderr)
        return 0
    if ns.check:
        print(json.dumps(tool_self_check({}), ensure_ascii=False, indent=2))
        return 0
    return serve()


if __name__ == '__main__':
    sys.exit(main())
