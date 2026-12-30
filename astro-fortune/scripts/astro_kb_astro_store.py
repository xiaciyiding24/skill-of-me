# -*- coding: utf-8 -*-
"""astro_store.py — SQLite 星盘/运势历史库（astro-fortune 知识库写入源）

表：
  charts      本命盘档案（profile_key 唯一；同一人同一天排盘幂等更新）
  forecasts   运势快照（profile_key+period+start_date 唯一；重跑覆盖）
  ratings     复盘校准（用户对某日运势的实际打分 1-5 + 备注，用于命中校准）

库路径默认 ~/.astro-fortune/astro.db（ASTRO_STATE_DIR 可覆盖目录）。
"""
from __future__ import annotations

import datetime
import json
import os
import sqlite3
import sys

sys.dont_write_bytecode = True

_SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import astro_cities as cities  # noqa: E402

DEFAULT_DIR = os.path.join(os.path.expanduser('~'), '.astro-fortune')

# 列声明是唯一的表结构来源：SCHEMA 由它生成，旧库补列也读它（见 _migrate）
TABLES = {
    'charts': ('profile_key TEXT PRIMARY KEY', 'name TEXT', 'birth TEXT',
               'birth_time TEXT', 'city TEXT', 'lat REAL', 'lon REAL',
               'gender TEXT', 'sun_sign TEXT', 'moon_sign TEXT',
               'asc_sign TEXT', 'chart_json TEXT', 'created TEXT', 'updated TEXT'),
    'forecasts': ('id INTEGER PRIMARY KEY AUTOINCREMENT', 'profile_key TEXT',
                  'period TEXT', 'start_date TEXT', 'overall INTEGER',
                  'domains_json TEXT', 'events_json TEXT', 'created TEXT',
                  'UNIQUE(profile_key, period, start_date)'),
    'ratings': ('id INTEGER PRIMARY KEY AUTOINCREMENT', 'profile_key TEXT',
                'rate_date TEXT', 'score INTEGER', 'note TEXT', 'created TEXT',
                'UNIQUE(profile_key, rate_date)'),
}

SCHEMA = ''.join(
    'CREATE TABLE IF NOT EXISTS %s (\n  %s\n);\n' % (t, ',\n  '.join(decls))
    for t, decls in TABLES.items())


def _migrate(conn: sqlite3.Connection) -> None:
    """给已存在的旧表补上新增列。

    `CREATE TABLE IF NOT EXISTS` 对旧库是空操作，加了列不补就会在读写时抛
    no such column；补出来的列允许空值，旧行读到 NULL，无需回填。
    """
    for table, decls in TABLES.items():
        have = {r[1] for r in conn.execute(f'PRAGMA table_info({table})')}
        for decl in decls:
            if decl.upper().startswith('UNIQUE'):
                continue
            col = decl.split()[0]
            if col not in have:
                conn.execute(f'ALTER TABLE {table} ADD COLUMN {decl}')


def state_dir() -> str:
    return os.environ.get('ASTRO_STATE_DIR') or DEFAULT_DIR


def default_db() -> str:
    return os.path.join(state_dir(), 'astro.db')


def today() -> str:
    return datetime.date.today().isoformat()


def connect(db_path=None) -> sqlite3.Connection:
    path = str(db_path) if db_path else default_db()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


def profile_key(name: str, birth: str, city: str = '') -> str:
    """档案主键。城市先规范化：analyze 存的是库内标准名，history/rate 拿到的是
    用户原话（'北京市'），不归一同一份档案会被拆成两条。"""
    return (f'{(name or "用户").strip()}|{(birth or "").strip()}'
            f'|{cities.normalize_city(city)}')


def save_chart(profile: dict, chart: dict = None, db_path=None) -> str:
    """本命盘落库（幂等：profile_key 覆盖更新）。返回 profile_key。

    chart 省略时取 profile 里的星盘摘要（知识库 sqlite 目标走这条：bundle
    payload 只带三大星座，不带完整盘）。
    """
    key = profile_key(profile.get('name'), profile.get('birth'), profile.get('city'))
    now = datetime.datetime.now().isoformat(timespec='seconds')
    planets = (chart or {}).get('planets') or {}
    row = {
        'profile_key': key,
        'name': profile.get('name') or '用户',
        'birth': profile.get('birth') or '',
        'birth_time': profile.get('birth_time') or '',
        'city': profile.get('city') or '',
        'lat': profile.get('lat'), 'lon': profile.get('lon'),
        'gender': profile.get('gender') or '',
        'sun_sign': planets.get('Sun', {}).get('sign') or profile.get('sun_sign') or '',
        'moon_sign': planets.get('Moon', {}).get('sign') or profile.get('moon_sign') or '',
        'asc_sign': (chart or {}).get('asc_sign') or profile.get('asc_sign') or '',
        'chart_json': (json.dumps(chart, ensure_ascii=False, default=str)
                       if chart else ''),
        'updated': now,
    }
    conn = connect(db_path)
    try:
        old = conn.execute('SELECT created FROM charts WHERE profile_key=?',
                           (key,)).fetchone()
        row['created'] = old['created'] if old else now
        conn.execute(
            'INSERT OR REPLACE INTO charts (profile_key,name,birth,birth_time,city,'
            'lat,lon,gender,sun_sign,moon_sign,asc_sign,chart_json,created,updated)'
            ' VALUES (:profile_key,:name,:birth,:birth_time,:city,:lat,:lon,'
            ':gender,:sun_sign,:moon_sign,:asc_sign,:chart_json,:created,:updated)',
            row)
        conn.commit()
    finally:
        conn.close()
    return key


def load_chart(key: str, db_path=None):
    conn = connect(db_path)
    try:
        r = conn.execute('SELECT * FROM charts WHERE profile_key=?', (key,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d['chart'] = json.loads(d.pop('chart_json') or '{}')
        return d
    finally:
        conn.close()


def list_charts(db_path=None):
    conn = connect(db_path)
    try:
        return [dict(r) for r in conn.execute(
            'SELECT profile_key,name,birth,city,sun_sign,moon_sign,asc_sign,updated'
            ' FROM charts ORDER BY updated DESC').fetchall()]
    finally:
        conn.close()


def save_forecast(key: str, period: str, start_date: str, fc: dict, db_path=None):
    """运势快照落库（幂等：同人同期同日覆盖）。"""
    s = fc['scores']
    conn = connect(db_path)
    try:
        conn.execute(
            'INSERT OR REPLACE INTO forecasts (profile_key,period,start_date,overall,'
            'domains_json,events_json,created) VALUES (?,?,?,?,?,?,?)',
            (key, period, start_date, s['overall'],
             json.dumps({d: s['domains'][d]['score'] for d in s['domains']},
                        ensure_ascii=False),
             json.dumps(fc.get('key_events', []), ensure_ascii=False),
             datetime.datetime.now().isoformat(timespec='seconds')))
        conn.commit()
    finally:
        conn.close()


def forecasts_on(key: str, start_date: str, db_path=None):
    conn = connect(db_path)
    try:
        rows = [dict(r) for r in conn.execute(
            'SELECT * FROM forecasts WHERE profile_key=? AND start_date=?'
            ' ORDER BY period', (key, start_date)).fetchall()]
        for r in rows:
            r['domains'] = json.loads(r.pop('domains_json'))
            r['key_events'] = json.loads(r.pop('events_json'))
        return rows
    finally:
        conn.close()


def history(key: str, period: str = 'day', limit: int = 30, db_path=None):
    """某时段档的历史评分序列（校准/趋势分析用）。"""
    conn = connect(db_path)
    try:
        rows = [dict(r) for r in conn.execute(
            'SELECT start_date,overall,domains_json FROM forecasts'
            ' WHERE profile_key=? AND period=? ORDER BY start_date DESC LIMIT ?',
            (key, period, limit)).fetchall()]
        for r in rows:
            r['domains'] = json.loads(r.pop('domains_json'))
        return list(reversed(rows))
    finally:
        conn.close()


def save_rating(key: str, rate_date: str, score: int, note: str = '', db_path=None):
    """复盘校准：用户对某日实际运势打分 1-5。"""
    if not (1 <= int(score) <= 5):
        raise ValueError('score 须为 1-5')
    conn = connect(db_path)
    try:
        conn.execute(
            'INSERT OR REPLACE INTO ratings (profile_key,rate_date,score,note,created)'
            ' VALUES (?,?,?,?,?)',
            (key, rate_date, int(score), note or '',
             datetime.datetime.now().isoformat(timespec='seconds')))
        conn.commit()
    finally:
        conn.close()


def calibration(key: str, limit: int = 30, db_path=None):
    """预测 vs 实际 校准对比：日档 overall(0-100) vs 用户评分(1-5→20-100)。

    返回 {'pairs': n, 'mae': 平均绝对误差, 'bias': 系统性偏差, 'rows': [...]}。
    """
    conn = connect(db_path)
    try:
        rows = conn.execute(
            'SELECT f.start_date, f.overall, r.score, r.note FROM forecasts f'
            ' JOIN ratings r ON r.profile_key=f.profile_key'
            ' AND r.rate_date=f.start_date'
            ' WHERE f.profile_key=? AND f.period=\'day\''
            ' ORDER BY f.start_date DESC LIMIT ?', (key, limit)).fetchall()
    finally:
        conn.close()
    pairs = []
    for r in rows:
        actual = int(r['score']) * 20
        pairs.append({'date': r['start_date'], 'predicted': r['overall'],
                      'actual': actual, 'note': r['note'] or '',
                      'err': actual - r['overall']})
    if not pairs:
        return {'pairs': 0, 'mae': None, 'bias': None, 'rows': []}
    mae = round(sum(abs(p['err']) for p in pairs) / len(pairs), 1)
    bias = round(sum(p['err'] for p in pairs) / len(pairs), 1)
    return {'pairs': len(pairs), 'mae': mae, 'bias': bias, 'rows': pairs}
