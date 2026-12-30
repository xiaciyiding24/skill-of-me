# -*- coding: utf-8 -*-
"""astro_cli.py — 星座运势预测主 CLI（astro-fortune）

用法：
  # 排盘 + 全时段运势 + 开运指南（Markdown 报告到 outputs/）
  python scripts/astro_cli.py analyze --name 张三 --birth 1990-05-20 \
      --time 14:30 --city 北京 [--date 2026-09-03] [--periods day,week,month,half_year,year] \
      [--save] [--json] [--sync] [--concise]

  # 今日运势速递（对话式精简输出，不落文件）
  python scripts/astro_cli.py daily --name 张三 --birth 1990-05-20 --time 14:30 --city 北京

  # 情侣合盘（双人交叉相位 + 四维关系评分）
  python scripts/astro_cli.py synastry --name-a 张三 --birth-a 1990-05-20 --city-a 北京 \
      --name-b 李四 --birth-b 1992-11-03 --time-b 09:15 --city-b 上海 [--save] [--json]

  # 未知出生时辰（按中午排，宫位/上升缺失并标注）
  python scripts/astro_cli.py analyze --name 李四 --birth 1995-08-15 --city 成都 --no-time

  # 知识库目标管理
  python scripts/astro_cli.py kb add-target --name myvault --type obsidian --path D:\\ObsidianVault
  python scripts/astro_cli.py kb list-targets
  python scripts/astro_cli.py kb sync --name 张三 --birth 1990-05-20 --time 14:30 --city 北京

  # 复盘校准：打分 → 预测命中校准
  python scripts/astro_cli.py rate --name 张三 --birth 1990-05-20 --city 北京 \
      --date 2026-09-01 --score 4 [--note "谈判顺利"]
  python scripts/astro_cli.py calibrate --name 张三 --birth 1990-05-20 --city 北京

  python scripts/astro_cli.py --list-cities
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import types

sys.dont_write_bytecode = True

_SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from astro___init__ import __version__  # noqa: E402
import astro_chart as chart  # noqa: E402
import astro_cities as cities  # noqa: E402
import astro_forecast as forecast  # noqa: E402
import astro_remedy as remedy  # noqa: E402
import astro_report as report  # noqa: E402
import astro_synastry as synastry  # noqa: E402
import astro_kb_astro_store as astro_store  # noqa: E402
import astro_kb_kb_adapters as kb_adapters  # noqa: E402
import astro_kb_kb_reader as kb_reader  # noqa: E402
import astro_kb_kb_sync as kb_sync  # noqa: E402

OUTPUTS = os.path.join(os.path.dirname(_SCRIPTS), 'outputs')
PERIOD_ALL = ['day', 'week', 'month', 'half_year', 'year']


# ---------------------------------------------------------------- 解析
_DATE_RE = re.compile(r'^(\d{4})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*日?$')
_UNSAFE_FN = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def _to_date(text: str, what: str) -> datetime.date:
    """公历日期解析：YYYY-MM-DD / YYYY/M/D / YYYY年M月D日 → date。"""
    m = _DATE_RE.match((text or '').strip())
    if not m:
        raise SystemExit(f'❌ 无法解析{what}「{text}」，'
                         '支持 2026-09-03 / 2026/9/3 / 2026年9月3日')
    try:
        return datetime.date(*map(int, m.groups()))
    except ValueError:
        raise SystemExit(f'❌ {what}「{text}」不是有效日期') from None


def parse_birth(text: str) -> str:
    """公历生日解析 → YYYY-MM-DD（限 1900-2100）。"""
    d = _to_date(text, '生日')
    if not (1900 <= d.year <= 2100):
        raise SystemExit('❌ 出生年份须为 1900-2100')
    return d.isoformat()


def parse_date(text: str) -> datetime.date:
    """运势起始日解析：留空取今天。"""
    t = (text or '').strip()
    return _to_date(t, '日期') if t else datetime.date.today()


def parse_time(text: str) -> str:
    """HH:MM / 14点30 / 1430 → HH:MM。"""
    t = (text or '').strip()
    m = re.match(r'^(\d{1,2})\s*[:：点]\s*(\d{1,2})?\s*分?$', t) or \
        re.match(r'^(\d{2})(\d{2})$', t)
    if not m:
        raise SystemExit(f'❌ 无法解析时间「{text}」，请用 14:30')
    h = int(m.group(1))
    mi = int(m.group(2) or 0)
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        raise SystemExit(f'❌ 时间越界「{text}」')
    return f'{h:02d}:{mi:02d}'


def safe_filename(text: str, fallback: str = '用户') -> str:
    """用户输入拼进输出文件名前的清洗：/ \\ : * ? \" < > | 与控制字符一律去掉。"""
    cleaned = _UNSAFE_FN.sub('', str(text or '')).strip().strip('.')
    return cleaned[:60] or fallback


def parse_options(items) -> dict:
    """--option key=value（可多次）→ dict；缺 '=' 给明确报错而不是 ValueError。"""
    opts = {}
    for raw in (items or []):
        if '=' not in raw:
            raise SystemExit(f'❌ --option 需要 key=value 形式，收到「{raw}」')
        k, v = raw.split('=', 1)
        if not k.strip():
            raise SystemExit(f'❌ --option 键名不能为空：「{raw}」')
        opts[k.strip()] = v.strip()
    return opts


def build_profile(args) -> dict:
    """CLI 参数 → profile + 排盘参数（jd_ut, lat, lon, time_known）。"""
    birth = parse_birth(args.birth)
    info = cities.lookup(args.city) if args.city else None
    if args.lat is not None and args.lon is not None:
        lat, lon = float(args.lat), float(args.lon)
        city_name = args.city or f'{lat:.2f}N,{lon:.2f}E'
    elif info:
        lat, lon = info['lat'], info['lon']
        city_name = info['city']
    else:
        raise SystemExit(f'❌ 未找到城市「{args.city}」的坐标；'
                         '可用 --list-cities 查看支持列表，或用 --lat/--lon 直接指定坐标')

    time_known = not getattr(args, 'no_time', False)
    if time_known and args.time:
        hhmm = parse_time(args.time)
        hour = int(hhmm[:2]) + int(hhmm[3:]) / 60.0
    else:
        hhmm = ''
        hour = 12.0
        if time_known:
            time_known = bool(args.time)
    # 夏令时要按出生那一刻判定：只给日期会让 1986-1991 的切换日两侧算差一小时
    offset = cities.utc_offset_hours(birth, use_dst=True, hour=hour)
    y, mo, d = int(birth[:4]), int(birth[5:7]), int(birth[8:10])
    jd_ut = cities_aware_jd(y, mo, d, hour, offset)
    dst_note = cities.is_dst(birth, hour)
    return {
        'name': args.name or '用户', 'birth': birth, 'birth_time': hhmm,
        'city': city_name, 'lat': lat, 'lon': lon,
        'gender': getattr(args, 'gender', '') or '',
        'birth_note': '公历' + ('（夏令时已还原）' if dst_note else ''),
        '_jd_ut': jd_ut, '_time_known': time_known, '_tz_offset': offset,
    }


def cities_aware_jd(y: int, mo: int, d: int, local_hour: float, offset: float) -> float:
    """本地时 → UT 儒略日（跨日处理）。"""
    h = local_hour - offset
    base = datetime.datetime(y, mo, d) + datetime.timedelta(hours=h)
    import astro_ephemeris as ep
    return ep.julian_day(base.year, base.month, base.day,
                         base.hour + base.minute / 60.0 + base.second / 3600.0)


def run_chart_and_forecast(profile: dict, periods, start_date: datetime.date):
    c = chart.natal_chart(profile['_jd_ut'], profile['lat'], profile['lon'],
                          birth_time_known=profile['_time_known'])
    fcs = forecast.forecast_all(c, start_date, periods,
                                tz_offset=profile.get(
                                    '_tz_offset', forecast.DEFAULT_TZ_HOURS))
    rem = remedy.full_remedy(c, fcs)
    return c, fcs, rem


# ---------------------------------------------------------------- 子命令
def cmd_analyze(args) -> int:
    profile = build_profile(args)
    periods = [p for p in (args.periods.split(',') if args.periods else PERIOD_ALL)]
    for p in periods:
        if p not in PERIOD_ALL:
            raise SystemExit(f'❌ 未知时段 {p}，支持：{"/".join(PERIOD_ALL)}')
    start = parse_date(args.date)
    c, fcs, rem = run_chart_and_forecast(profile, periods, start)

    concise = getattr(args, 'concise', False)
    md = '' if concise else report.render_markdown(profile, c, fcs, rem)
    if args.save or args.json or args.sync:
        os.makedirs(OUTPUTS, exist_ok=True)
    safe = f"{safe_filename(profile['name'])}_{profile['birth']}_{start.isoformat()}"
    if args.save:
        if not md:
            md = report.render_markdown(profile, c, fcs, rem)
        path = os.path.join(OUTPUTS, safe + '.md')
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(md)
        print(f'✅ 报告已保存：{path}')
    if args.json:
        path = os.path.join(OUTPUTS, safe + '.json')
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(report.render_json(profile, c, fcs, rem))
        print(f'✅ JSON 已保存：{path}')

    # 落库（历史/校准用）
    key = astro_store.save_chart(profile, c)
    for p, fc in fcs.items():
        astro_store.save_forecast(key, p, start.isoformat(), fc)
    print(f'✅ 已落库（{astro_store.default_db()}）：日后再跑可追踪评分趋势')

    if args.sync:
        res = kb_sync.sync(profile, c, fcs, start_date=start.isoformat())
        if res.get('success'):
            print(f"✅ 知识库同步成功：{', '.join(res['ok'])}"
                  + (f"；失败：{', '.join(res['failed'])}" if res.get('failed') else ''))
        else:
            print(f"⚠️ 知识库同步未完成：{res.get('error') or res.get('failed')}")
    if not (args.save or args.json):
        print(report.render_concise(profile, c, fcs, rem) if concise else md)
    return 0


def cmd_daily(args) -> int:
    """今日运势速递：对话式精简输出，不落文件（专属专家聊天场景）。"""
    profile = build_profile(args)
    start = parse_date(args.date)
    c, fcs, rem = run_chart_and_forecast(profile, ['day'], start)
    print(report.render_daily_digest(profile, c, fcs['day'], rem, start))
    return 0


def cmd_synastry(args) -> int:
    """情侣合盘：双人交叉相位 + 四维关系评分。"""

    def _profile(name, birth, time_, no_time, city, lat, lon, gender):
        return build_profile(types.SimpleNamespace(
            name=name, birth=birth, time=time_, no_time=no_time, city=city,
            lat=lat, lon=lon, gender=gender))

    pa = _profile(args.name_a, args.birth_a, args.time_a, args.no_time_a,
                  args.city_a, args.lat_a, args.lon_a, args.gender_a)
    pb = _profile(args.name_b, args.birth_b, args.time_b, args.no_time_b,
                  args.city_b, args.lat_b, args.lon_b, args.gender_b)
    ca = chart.natal_chart(pa['_jd_ut'], pa['lat'], pa['lon'],
                           birth_time_known=pa['_time_known'])
    cb = chart.natal_chart(pb['_jd_ut'], pb['lat'], pb['lon'],
                           birth_time_known=pb['_time_known'])
    data = synastry.full_synastry(pa, pb, ca, cb)
    md = report.render_synastry_markdown(data)
    if args.save or args.json:
        os.makedirs(OUTPUTS, exist_ok=True)
        safe = (f"{safe_filename(pa['name'])}x{safe_filename(pb['name'])}"
                f"_{datetime.date.today().isoformat()}")
    if args.save:
        path = os.path.join(OUTPUTS, safe + '.md')
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(md)
        print(f'✅ 合盘报告已保存：{path}')
    if args.json:
        path = os.path.join(OUTPUTS, safe + '.json')
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(report.render_synastry_json(data))
        print(f'✅ JSON 已保存：{path}')
    if not (args.save or args.json):
        print(md)
    return 0


def cmd_kb(args) -> int:
    if args.kb_action == 'add-target':
        opts = parse_options(args.option)
        res = kb_sync.add_target(args.name, args.type, args.path or '', opts)
        print(('✅ ' + json.dumps(res['target'], ensure_ascii=False)) if res.get('success')
              else ('❌ ' + res['error']))
        return 0 if res.get('success') else 1
    if args.kb_action == 'remove-target':
        res = kb_sync.remove_target(args.name)
        print(('✅ 已移除 ' + res['removed']) if res.get('success') else ('❌ ' + res['error']))
        return 0 if res.get('success') else 1
    if args.kb_action == 'list-targets':
        ts = kb_sync.list_targets()
        if not ts:
            print('（空）先 add-target 登记目标，类型：' + '/'.join(kb_adapters.TARGET_TYPES))
        for t in ts:
            print(f"- {t['name']} [{t['type']}] {t['path']} "
                  f"{'(联网)' if t['net'] else ''} {t['options']}")
        return 0
    if args.kb_action == 'sync':
        if not (args.birth or '').strip():
            raise SystemExit('❌ kb sync 需要 --birth（以及 --city 或 --lat/--lon）才能排盘')
        profile = build_profile(args)
        start = parse_date(args.date)
        c, fcs, _rem = run_chart_and_forecast(profile, PERIOD_ALL, start)
        res = kb_sync.sync(profile, c, fcs, target=args.target or '',
                           start_date=start.isoformat())
        print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
        return 0 if res.get('success') else 1
    if args.kb_action == 'search':
        res = kb_reader.search_all(args.query)
        print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
        return 0
    raise SystemExit('❌ 未知 kb 子命令')


def cmd_history(args) -> int:
    key = astro_store.profile_key(args.name, parse_birth(args.birth), args.city)
    rows = astro_store.history(key, period=args.period or 'day', limit=args.limit)
    if not rows:
        print('（无历史）先跑 analyze 落库')
        return 0
    print(f'{"日期":<12} 综合  ' + '  '.join(f'{d}' for d in
          ['事业', '财富', '爱情', '健康', '学业', '人际']))
    for r in rows:
        dm = r['domains']
        print(f"{r['start_date']:<12} {r['overall']:>4}  "
              + '  '.join(f"{dm.get(d, 0):>4}" for d in
                          ['事业', '财富', '爱情', '健康', '学业', '人际']))
    return 0


def cmd_rate(args) -> int:
    key = astro_store.profile_key(args.name, parse_birth(args.birth), args.city)
    if not (1 <= args.score <= 5):
        raise SystemExit(f'❌ 评分须为 1-5 的整数，收到 {args.score}')
    day = parse_date(args.date)
    astro_store.save_rating(key, day.isoformat(), args.score, args.note or '')
    print(f'✅ 已记录 {day.isoformat()} 实际感受：{args.score}/5'
          + (f'（{args.note}）' if args.note else ''))
    return 0


def cmd_calibrate(args) -> int:
    key = astro_store.profile_key(args.name, parse_birth(args.birth), args.city)
    res = astro_store.calibration(key, limit=args.limit)
    if not res['pairs']:
        print('（暂无可对比数据）先 analyze 落库预测，再 rate 记录实际感受')
        return 0
    print(f"校准样本 {res['pairs']} 对｜平均绝对误差 {res['mae']} 分｜"
          f"系统偏差 {res['bias']:+} 分（正=实际好于预测）")
    for r in res['rows']:
        print(f"- {r['date']} 预测 {r['predicted']} vs 实际 {r['actual']}"
              f"（差 {r['err']:+}）{(' ' + r['note']) if r['note'] else ''}")
    return 0


# ---------------------------------------------------------------- 入口
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog='astro_cli',
                                 description='星座运势预测（星盘+五档量化运势+开运指南+知识库同步）')
    ap.add_argument('--version', action='version', version=f'astro-fortune {__version__}')
    ap.add_argument('--list-cities', action='store_true', help='列出内置城市坐标库')
    sub = ap.add_subparsers(dest='cmd')

    def add_birth_args(sp, birth_required=True):
        sp.add_argument('--name', default='用户')
        sp.add_argument('--birth', required=birth_required,
                        help='公历生日 1990-05-20 或 1990年5月20日')
        sp.add_argument('--time', default='', help='出生时间 HH:MM（缺省按中午12点排盘）')
        sp.add_argument('--no-time', action='store_true', help='明确声明时辰未知')
        sp.add_argument('--city', default='', help='出生城市（内置 100+ 城市）')
        sp.add_argument('--lat', type=float, default=None, help='纬度（覆盖 --city）')
        sp.add_argument('--lon', type=float, default=None, help='经度（覆盖 --city）')
        sp.add_argument('--gender', default='', help='male/female（仅档案记录）')
        sp.add_argument('--date', default='', help='运势起始日 YYYY-MM-DD（默认今天）')

    sp = sub.add_parser('analyze', help='排盘 + 运势 + 开运指南')
    add_birth_args(sp)
    sp.add_argument('--periods', default='',
                    help='逗号分隔：day,week,month,half_year,year（默认全部）')
    sp.add_argument('--save', action='store_true', help='保存 Markdown 到 outputs/')
    sp.add_argument('--json', action='store_true', help='追加保存机器可读 JSON')
    sp.add_argument('--sync', action='store_true', help='同步到已登记知识库目标')
    sp.add_argument('--concise', action='store_true',
                    help='对话式精简输出（--save 时保存的仍是完整报告）')
    sp.set_defaults(func=cmd_analyze)

    sp = sub.add_parser('daily', help='今日运势速递（对话式精简输出，不落文件）')
    add_birth_args(sp)
    sp.set_defaults(func=cmd_daily)

    sp = sub.add_parser('synastry', help='情侣合盘（双人交叉相位 + 四维关系评分）')

    def add_side_args(prefix):
        sp.add_argument(f'--name-{prefix}', default=prefix.upper(), help='称呼')
        sp.add_argument(f'--birth-{prefix}', required=True,
                        help='公历生日 1990-05-20 或 1990年5月20日')
        sp.add_argument(f'--time-{prefix}', default='', help='出生时间 HH:MM')
        sp.add_argument(f'--no-time-{prefix}', action='store_true', help='时辰未知')
        sp.add_argument(f'--city-{prefix}', default='', help='出生城市')
        sp.add_argument(f'--lat-{prefix}', type=float, default=None, help='纬度')
        sp.add_argument(f'--lon-{prefix}', type=float, default=None, help='经度')
        sp.add_argument(f'--gender-{prefix}', default='')

    add_side_args('a')
    add_side_args('b')
    sp.add_argument('--save', action='store_true', help='保存合盘报告到 outputs/')
    sp.add_argument('--json', action='store_true', help='追加保存机器可读 JSON')
    sp.set_defaults(func=cmd_synastry)

    sp = sub.add_parser('kb', help='知识库目标管理与同步')
    sp.add_argument('kb_action', choices=['add-target', 'remove-target', 'list-targets',
                                          'sync', 'search'])
    sp.add_argument('--type', default='')
    sp.add_argument('--path', default='')
    sp.add_argument('--option', action='append', help='key=value，可多次')
    sp.add_argument('--target', default='', help='sync 时只推指定目标')
    sp.add_argument('--query', default='', help='search 检索词')
    add_birth_args(sp, birth_required=False)
    sp.set_defaults(func=cmd_kb)

    sp = sub.add_parser('history', help='运势评分历史趋势')
    sp.add_argument('--name', required=True)
    sp.add_argument('--birth', required=True)
    sp.add_argument('--city', default='')
    sp.add_argument('--period', default='day')
    sp.add_argument('--limit', type=int, default=30)
    sp.set_defaults(func=cmd_history)

    sp = sub.add_parser('rate', help='复盘：给某日实际感受打分 1-5')
    sp.add_argument('--name', required=True)
    sp.add_argument('--birth', required=True)
    sp.add_argument('--city', default='')
    sp.add_argument('--date', required=True)
    sp.add_argument('--score', type=int, required=True)
    sp.add_argument('--note', default='')
    sp.set_defaults(func=cmd_rate)

    sp = sub.add_parser('calibrate', help='预测 vs 实际 校准对比')
    sp.add_argument('--name', required=True)
    sp.add_argument('--birth', required=True)
    sp.add_argument('--city', default='')
    sp.add_argument('--limit', type=int, default=30)
    sp.set_defaults(func=cmd_calibrate)
    return ap


def main(argv=None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if args.list_cities:
        for name in sorted(cities.CITIES):
            lat, lon, prov = cities.CITIES[name]
            print(f'{name}（{prov}）：{lat:.2f}°N, {lon:.2f}°E')
        print(f'共 {len(cities.CITIES)} 个城市；未收录城市可用 --lat/--lon 指定坐标')
        return 0
    if not getattr(args, 'func', None):
        ap.print_help()
        return 0
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
