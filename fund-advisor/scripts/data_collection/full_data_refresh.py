#!/usr/bin/env python3
"""
天天基金全量数据刷新脚本 v1.0
================================
从天天基金网获取：
  1. 全部基金经理信息（含任职天数、管理规模、最佳回报）
  2. 全部基金产品信息（代码、名称、类型）
  3. 基金公司信息（从经理数据聚合）
  4. 基金经理十大重仓股（从基金持仓页面爬取）

输出：
  - data/全市场基金经理名录_天天基金.json (原始数据)
  - data/fund_managers_distilled.json (蒸馏后经理档案)
  - data/fund_companies_distilled.json (公司档案)
  - data/fund_products.json (产品目录)
  - data/holdings_database.json (十大重仓)

依赖：Python 3.8+ 标准库（urllib + json + re）
网络：需要访问 fund.eastmoney.com
耗时：全量采集预计 40-60 分钟（4,000+ 经理 × 持仓页）
"""
import json
import os
import random  # v9.0: 网络重试指数退避需要（此前仅 distill_managers 局部导入，重试路径 NameError 无限挂死）
import re
import sys
import time
import argparse
import hashlib
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path
from collections import Counter, defaultdict
from typing import Optional

# ── 路径设置 ──────────────────────────────────────────────────────────
SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR.parent.parent))  # fund-advisor root
sys.path.insert(0, str(SCRIPT_DIR.parent))          # scripts/

try:
    from scripts.fund_advisor_paths import DATA_DIR, load_json_data, _find_base_dir, ensure_dirs
    BASE_DIR = _find_base_dir()
    DATA_PATH = DATA_DIR
except ImportError:
    BASE_DIR = SCRIPT_DIR.parent.parent
    DATA_PATH = BASE_DIR / "data"
    ensure_dirs = lambda: DATA_PATH.mkdir(parents=True, exist_ok=True)

try:
    from data_collection import report_period as _rp
except ImportError:  # 平铺导入（采集脚本常被直接执行且 sys.path 只到 scripts/）
    sys.path.insert(0, str(SCRIPT_DIR))
    import report_period as _rp

ensure_dirs()

# ── HTTP 工具 ─────────────────────────────────────────────────────────
USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
REFERER = 'https://fund.eastmoney.com/'

def http_get(url, timeout=20, encoding='utf-8', retries=3, label=''):
    """带指数退避+随机抖动的 HTTP GET"""
    last_error = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                'User-Agent': USER_AGENT,
                'Referer': REFERER,
                'Accept': 'text/html,application/json,*/*',
                'Accept-Encoding': 'gzip, deflate',
                'Connection': 'keep-alive',
            })
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                return raw.decode(encoding, errors='replace')
        except urllib.error.HTTPError as e:
            last_error = f'HTTP {e.code}'
            if e.code in (403, 404, 410):
                break
        except urllib.error.URLError as e:
            last_error = f'网络错误: {e.reason}'
        except Exception as e:
            last_error = str(e)[:80]
            if attempt == retries - 1:
                raise
        if attempt < retries - 1:
            wait = (2 ** attempt) + random.uniform(0, 1)
            if label and attempt > 0:
                print(f'  [RETRY] {label} ({wait:.1f}s): {last_error}')
            time.sleep(wait)
    if label and last_error:
        print(f'  [WARN] {label}: {last_error}')
    return ''
def save_json(data, filename, pack=False, indent=2):
    """保存 JSON 文件；``pack=True`` 走文本信封（v12.5，替代被上传通道拒收的 .gz）"""
    from fund_advisor_paths import write_json_data
    path = write_json_data(DATA_PATH / filename, data, pack=pack or None, indent=indent)
    size_kb = path.stat().st_size / 1024
    return path, size_kb


def merge_product_profiles(products, enriched):
    """把档案增强结果并回全量产品目录（目录列优先，档案补空字段）。

    enrich_products 只带 code（name/type/pinyin 为空），直接当产品表写会把
    两万八的目录压成几百行，query_fund 大面积查不到——必须按 code 叠加。
    目录行的键名两套并存（fetch_all_products 返回 fund_code/fund_name/fund_type，
    db_format 列式用 code/name/type），这里统一成后者，避免合并后 name 全空。
    """
    today = datetime.now().strftime('%Y-%m-%d')
    by_code = {str(p.get('code', '')).zfill(6): p for p in (enriched or [])}
    merged = []
    for row in (products or []):
        code = str(row.get('code') or row.get('fund_code') or '').zfill(6)
        base = {
            'code': code,
            'name': row.get('name') or row.get('fund_name') or '',
            'type': row.get('type') or row.get('fund_type') or '',
            'pinyin': row.get('pinyin') or '',
            'update': row.get('update') or today,
        }
        prof = by_code.pop(code, None)
        if prof:
            base.update({k: v for k, v in prof.items()
                         if k not in base or not base[k]})
        merged.append(base)
    merged.extend(by_code.values())  # 有档案但不在目录里的代码（罕见）
    return merged


def populated_product_columns(rows):
    """只写"本期真有数据"的产品列。

    档案 21 列里常有大半全空（申购费/业绩序列解析不到时写的是空或字符串 None），
    照写会把 2.5MB 目录撑到 5.4MB、load_json_data 解码内存翻倍，
    而 query_fund 是每次会话都要跑的热路径。目录五列恒定保留。
    """
    from db_format import _PRODUCT_COLS
    core = {'code', 'name', 'type', 'pinyin', 'update'}
    blank = (None, '', 'None', 'null', 'nan')
    return [c for c in _PRODUCT_COLS
            if c in core or any(r.get(c) not in blank for r in rows)]


def _file_row_count(filename, *keys):
    """统计现有数据文件的记录条数（新鲜度报告用；缺失/损坏返回 0，不虚报）

    走 load_json_data：分发态的大表是文本信封，read_text 拿到的是 base64 壳而虚报 0 条。
    """
    try:
        data = load_json_data(str(DATA_PATH / filename), use_cache=False)
    except Exception:
        return 0
    if isinstance(data, list):
        return len(data)
    if not isinstance(data, dict):
        return 0
    for key in keys:
        rows = data.get(key)
        if isinstance(rows, list):
            return len(rows)
    for rows in data.values():
        if isinstance(rows, list) and rows and isinstance(rows[0], (dict, list)):
            return len(rows)
    return 0


# ══════════════════════════════════════════════════════════════════════
# 第一步：获取全部基金经理
# ══════════════════════════════════════════════════════════════════════

def fetch_all_managers():
    """
    从天天基金 DataPortfolio 接口获取全部基金经理
    每页 50 条，共约 85 页
    """
    print("\n" + "=" * 60)
    print("  第一步：获取全部基金经理")
    print("=" * 60)

    all_managers = []
    page = 1
    page_size = 50

    while True:
        url = (f'https://fund.eastmoney.com/Data/FundDataPortfolio_Interface.aspx'
               f'?dt=14&ft=all&pn={page_size}&pi={page}&sc=abbname&st=asc&mc=returnjson')

        try:
            text = http_get(url, timeout=25)
        except Exception as e:
            print(f"  [WARN] 第{page}页请求失败: {e}，重试...")
            time.sleep(3)
            continue

        # 解析: var returnjson= {data:[...], pages:N, record:N, curpage:N}
        # 注意：JS 对象格式（key 无引号），需要转换为 JSON
        idx = text.find('returnjson=')
        if idx < 0:
            print(f"  [ERROR] 第{page}页无法解析，前200字符: {text[:200]}")
            break
        brace_start = text.find('{', idx)
        if brace_start < 0:
            print(f"  [ERROR] 第{page}页找不到JSON起始")
            break
        # 匹配括号
        depth = 0
        brace_end = brace_start
        for i in range(brace_start, len(text)):
            if text[i] == '{': depth += 1
            elif text[i] == '}':
                depth -= 1
                if depth == 0:
                    brace_end = i + 1
                    break

        json_str = text[brace_start:brace_end]

        # 给无引号的 key 加上双引号（JS → JSON）
        # 匹配: 字母/下划线组成的 key 后跟冒号
        json_str = re.sub(r'(?<=[{,])\s*([a-zA-Z_]\w*)\s*:', r'"\1":', json_str)

        try:
            data = json.loads(json_str)
        except json.JSONDecodeError as e:
                print(f"  [ERROR] JSON 解析失败: {e}")
                break

        records = data.get('data', [])
        total_pages = data.get('pages', data.get('pageCount', 0))
        total_records = data.get('records', data.get('totalCount', 0))

        for rec in records:
            # v12.1 修正 Eastmoney 字段语义：
            # [manager_code, name, company_id, company, funds..., ...]
            # 历史代码误把 rec[2]（公司代码）当 manager_id，导致同公司经理共用主键。
            if len(rec) >= 12:
                manager_code = str(rec[0]).strip()
                all_managers.append({
                    'raw_id': manager_code,
                    'name': str(rec[1]),
                    'manager_id': manager_code,
                    'company_id': str(rec[2]),
                    'company_name': str(rec[3]),
                    'fund_codes': str(rec[4]) if len(rec) > 4 else '',
                    'fund_names': str(rec[5]) if len(rec) > 5 else '',
                    'tenure_days': int(rec[6]) if len(rec) > 6 and rec[6] else 0,
                    'best_return': str(rec[7]) if len(rec) > 7 else '',
                    'current_fund_code': str(rec[8]) if len(rec) > 8 else '',
                    'current_fund_name': str(rec[9]) if len(rec) > 9 else '',
                    'total_scale': str(rec[10]) if len(rec) > 10 else '',
                    'latest_best_return': str(rec[11]) if len(rec) > 11 else '',
                })

        print(f"  第{page}/{total_pages}页: {len(records)}条 "
              f"(累计{len(all_managers)}/{total_records})")

        if page >= total_pages or len(records) < page_size:
            break

        page += 1
        time.sleep(0.3)  # 礼貌间隔

    # 按经理代码去重（接口偶发同一条记录重复出现）
    _seen_ids = set()
    _deduped = []
    for _m in all_managers:
        _mid = str(_m.get("manager_id", ""))
        if _mid and _mid in _seen_ids:
            continue
        if _mid:
            _seen_ids.add(_mid)
        _deduped.append(_m)
    if len(_deduped) != len(all_managers):
        print(f"  去重: {len(all_managers)} → {len(_deduped)} 位经理")
    all_managers = _deduped

    print(f"\n  完成! 共获取 {len(all_managers)} 位基金经理")

    # 保存原始数据
    raw_path, raw_size = save_json({
        'managers': all_managers,
        'meta': {
            'total': len(all_managers),
            'source': '天天基金DataPortfolio接口',
            'fetched_at': datetime.now().isoformat(),
            'version': '1.0'
        }
    }, '全市场基金经理名录_天天基金.json')

    print(f"  原始数据已保存: {raw_path} ({raw_size:.0f} KB)")
    return all_managers


# ══════════════════════════════════════════════════════════════════════
# 第二步：获取全部基金产品
# ══════════════════════════════════════════════════════════════════════

# 目录五列由 fetch_all_products 现场采集；产品表的其余列都是后置增强
_CORE_PRODUCT_COLS = ('code', 'name', 'type', 'pinyin', 'update')


def _previous_products_table():
    """读盘上现有产品表，返回 (table, columns, meta)。

    只认 ``fund_products.json``：v12.5 起分发态是这份文件里的文本信封，
    磁盘上不再有两种形态并存，也就没有"读错一份"的可能。
    读不到就返回空表，重建照常只出目录五列，不虚报回填。
    """
    from fund_advisor_paths import load_json_data  # 透明解码（列式 / 文本信封）
    best = None
    for name in ('fund_products.json',):
        p = DATA_PATH / name
        if not p.exists():
            continue
        try:
            table = load_json_data(str(p), use_cache=False)
        except Exception as exc:
            print(f"  [WARN] 现有产品表 {name} 读取失败，跳过列回填: {str(exc)[:80]}")
            continue
        cols: list = []
        for r in (table.get('items') or []):
            for k in r:
                if k not in cols:
                    cols.append(k)
        if best is None or len(cols) > len(best[1]):
            best = (table, cols, table.get('meta') or {})
    return best or ({}, [], {})


def merge_products_with_previous(products, prev_table, prev_cols, prev_meta, today):
    """目录五列取本次采集，其余列按 code 从现有产品表回填，返回 (rows, columns, meta)。

    单独成函数是为了让"重建把业绩列冲掉"这件事可测——它只在联网全量重建时才暴露，
    一旦发生，`products screen|rank|compare|detail` 与对应 4 个 MCP 工具同时失明。
    """
    prev_by_code = {str(r.get('code', '')).zfill(6): r
                    for r in (prev_table.get('items') or [])}
    carry_cols = [c for c in prev_cols if c not in _CORE_PRODUCT_COLS]

    rows = []
    for p in products:
        code = str(p['fund_code']).zfill(6)
        row = {
            'code': code,
            'name': p['fund_name'],
            'type': p['fund_type'],
            'pinyin': p.get('pinyin', ''),
            'update': today,
        }
        old = prev_by_code.get(code)
        for col in carry_cols:
            if old and old.get(col) not in (None, '', 'None'):
                row[col] = old[col]
        rows.append(row)

    # 全空的列不写：28,000+ 行 × 空列会把目录撑大一截、解码内存翻倍
    columns = list(_CORE_PRODUCT_COLS) + [
        c for c in carry_cols if any(r.get(c) not in (None, '') for r in rows)]

    meta = {
        'type': 'products',
        'count': len(rows),
        'updated': today,
        'source': '天天基金 fundcode_search.js',
        'columns': columns,
    }
    for key in ('perf_source', 'perf_updated', 'profile_enriched'):
        if prev_meta.get(key) is not None:
            meta[key] = prev_meta[key]
    if len(columns) > len(_CORE_PRODUCT_COLS):
        meta['carried_from'] = prev_meta.get('updated') or prev_meta.get('perf_updated') or ''
        meta['note'] = ('目录列为本次重建采集；其余列为重建时按 code 自现有表回填，'
                        '口径以 carried_from/perf_updated 为准，需要刷新跑 products update。')
    return rows, columns, meta


def fetch_all_products():
    """
    从天天基金 fundcode_search.js 获取全部基金产品
    """
    print("\n" + "=" * 60)
    print("  第二步：获取全部基金产品")
    print("=" * 60)

    url = 'https://fund.eastmoney.com/js/fundcode_search.js'
    text = http_get(url, timeout=20)
    if not text:
        print("  [ERROR] 无法获取基金产品列表")
        return []

    # 格式: var r = [["000001","HXCZHH","华夏成长混合","混合型-灵活","HUAXIA..."],...]
    # 字段顺序: [基金代码, 拼音缩写, 基金名称, 基金类型, 拼音全称]
    # 提取整个数组
    m = re.search(r'var\s+r\s*=\s*(\[\[.*\]\])', text, re.DOTALL)
    if not m:
        # 备用: 可能是其他变量名
        m = re.search(r'=\s*(\[\[.*\]\])\s*;?\s*$', text, re.DOTALL)
    if not m:
        print(f"  [ERROR] 无法解析产品列表，前300字符: {text[:300]}")
        return []

    array_str = m.group(1)
    # 解析为 Python 对象
    # 注意：JS 字符串可能包含转义，需要用 json.loads
    # 把单引号替换为双引号（简单情况）
    try:
        # 直接尝试 JSON 解析（天天基金 JS 使用双引号）
        products_raw = json.loads(array_str)
    except json.JSONDecodeError:
        # 如果失败，使用更宽松的解析
        products_raw = []
        # 匹配每个子数组: ["code","name","type","pinyin"]
        for match in re.finditer(r'\["(\d{6})","([^"]*)","([^"]*)","([^"]*)"\]', array_str):
            products_raw.append([match.group(1), match.group(2),
                                match.group(3), match.group(4)])

    products = []
    for p in products_raw:
        if len(p) >= 4:
            products.append({
                'fund_code': str(p[0]),
                'fund_name': str(p[2]),
                'fund_type': str(p[3]),
                'pinyin': str(p[1]),
            })

    print(f"  共获取 {len(products)} 只基金产品")

    # 按类型统计
    type_counts = Counter(p['fund_type'] for p in products)
    for ft, cnt in type_counts.most_common(10):
        print(f"    {ft}: {cnt}")

    # 保存为新列存格式（消费方依赖 code/name/type 列名）
    #
    # 本函数只采得到目录五列；净值、10 个周期收益、申购费率、R1-R5 风险等级等
    # 列由 fund_profile_collector / product_metrics 后置补齐。直接按五列写盘会把
    # 那些列整体冲掉，products screen|rank|compare|detail 随之查不到业绩，
    # 所以写盘前先按 code 把现有表的额外列带回。
    today = datetime.now().strftime('%Y-%m-%d')
    from db_format import to_columnar
    prev_table, prev_cols, prev_meta = _previous_products_table()
    rows, columns, meta = merge_products_with_previous(
        products, prev_table, prev_cols, prev_meta, today)

    path, size = save_json(to_columnar(rows, columns, meta=meta),
                           'fund_products.json', pack=True)
    print(f"  产品数据已保存: {path} ({size:.0f} KB，{len(columns)} 列，"
          f"回填 {len(columns) - len(_CORE_PRODUCT_COLS)} 列，文本信封分发态)")
    return products


# ══════════════════════════════════════════════════════════════════════
# 第三步：聚合基金公司信息
# ══════════════════════════════════════════════════════════════════════

def build_companies(managers):
    """
    从基金经理数据聚合公司信息
    """
    print("\n" + "=" * 60)
    print("  第三步：聚合基金公司信息")
    print("=" * 60)

    companies = defaultdict(lambda: {
        'name': '',
        'manager_count': 0,
        'total_scale': 0.0,
        'manager_ids': [],
        'style_counts': Counter(),
    })

    for m in managers:
        company_name = m.get('company_name', '')
        if not company_name:
            continue

        c = companies[company_name]
        c['name'] = company_name
        c['manager_count'] += 1
        c['manager_ids'].append(m.get('manager_id', ''))

        # 解析规模
        scale_str = m.get('total_scale', '0')
        try:
            if '亿' in str(scale_str):
                scale = float(str(scale_str).replace('亿元', '').replace('亿', '').strip())
                c['total_scale'] += scale
        except (ValueError, TypeError):
            pass

    company_list = []
    for name, c in companies.items():
        # 确定主导风格
        dominant = '均衡型'
        if c['style_counts']:
            dominant = c['style_counts'].most_common(1)[0][0]

        company_list.append({
            'name': name,
            'manager_count': c['manager_count'],
            'total_scale': round(c['total_scale'], 2),
            'manager_ids': c['manager_ids'][:50],
            'style_code': 'BALANCED',
            'alt_style_codes': [],
        })

    company_list.sort(key=lambda x: -x['total_scale'])

    print(f"  共聚合 {len(company_list)} 家基金公司")
    print(f"  前10大公司:")
    for c in company_list[:10]:
        print(f"    {c['name']}: {c['manager_count']}位经理, {c['total_scale']:.0f}亿")

    # 保存为列式压缩格式
    columns = ['name', 'manager_count', 'total_scale', 'manager_ids',
               'style_code', 'alt_style_codes']
    rows = [[c['name'], c['manager_count'], c['total_scale'],
             json.dumps(c['manager_ids'], ensure_ascii=False),
             c['style_code'], json.dumps(c['alt_style_codes'], ensure_ascii=False)]
            for c in company_list]

    compressed = {
        '_f': 'c',
        'c': columns,
        'd': rows,
        'm': {
            'total_count': len(company_list),
            'last_update': datetime.now().strftime('%Y-%m-%d'),
            'source': '从基金经理数据聚合'
        }
    }
    path, size = save_json(compressed, 'fund_companies_distilled.json', indent=None)
    print(f"  公司数据已保存: {path} ({size:.0f} KB)")
    return company_list


# ══════════════════════════════════════════════════════════════════════
# 第四步：获取十大重仓股
# ══════════════════════════════════════════════════════════════════════

def _parse_holdings_from_html(html_text):
    """从天天基金持仓页面 HTML 中解析十大重仓股"""
    stocks = []
    seen_codes = set()

    # 模式1: 标准格式 <a href='.../r/1.601872'>601872</a></td><td class='to[l|c]'><a href='...'>招商轮船</a>
    pattern1 = re.compile(
        r"<a\s+href='[^']*?/r/\d\.(\d{6})'>\1</a>\s*</td>\s*"
        r"<td\s+class='to[lc]'[^>]*?>\s*<a\s+href='[^']*?'>([^<]+)</a>",
        re.DOTALL
    )
    for m in pattern1.finditer(html_text):
        code = m.group(1)
        name = m.group(2).strip()
        if code not in seen_codes:
            seen_codes.add(code)
            weight = _find_weight(html_text, m.end(), code)
            stocks.append({'stock_code': code, 'stock_name': name, 'weight': weight})

    # 模式2: QDII/特殊格式 <td class='to[lc]'>(\d{6})</td><td class='to[lc]' ...>股票名</td>
    if not stocks:
        pattern2 = re.compile(
            r"<td\s+class='to[lc]'[^>]*?>\s*<a[^>]*?>\s*(\d{6})\s*</a>\s*</td>\s*"
            r"<td\s+class='to[lc]'[^>]*?>\s*<a[^>]*?>([^<]+)</a>",
            re.DOTALL
        )
        for m in pattern2.finditer(html_text):
            code = m.group(1)
            name = m.group(2).strip()
            if code not in seen_codes and not name.startswith('<') and len(name) >= 2:
                seen_codes.add(code)
                weight = _find_weight(html_text, m.end(), code)
                stocks.append({'stock_code': code, 'stock_name': name, 'weight': weight})

    return stocks[:10]


def _find_weight(html_text, start_pos, code):
    """在HTML中查找指定股票代码附近的权重百分比"""
    search_text = html_text[start_pos:start_pos+800]
    # 权重通常在 <td class='tor'>X.XX%</td> 或类似格式
    weight_match = re.search(r"<td\s+class='to[rl]'\s*>?\s*([\d.]+%)\s*</td>", search_text)
    if not weight_match:
        weight_match = re.search(r"([\d.]+%)\s*</td>", search_text)
    if weight_match:
        try:
            return float(weight_match.group(1).replace('%', ''))
        except ValueError:
            pass
    return 0.0


def fetch_holdings_for_fund(fund_code, fund_name='', detail=False):
    """
    获取单只基金的十大重仓股
    通过 FundArchivesDatas API（主路径）+ pingzhongdata 备用路径

    detail=True 返回 {'stocks', 'quarter', 'asof', 'title'}：接口不带 year/month 时
    返回"最新已披露季度"，因此报告期以页面自述逐条解析，不给整批盖同一个时间戳。
    """
    def _ret(stocks, period=None):
        if not detail:
            return stocks
        period = period or {}
        return {'stocks': stocks, 'quarter': period.get('quarter', ''),
                'asof': period.get('asof', ''), 'title': period.get('title', '')}

    if not fund_code or fund_code in ('', '0', 'null'):
        return _ret(None)

    lbl = f'基金{fund_code}'
    ts = int(time.time() * 1000) % 1000000
    url = (f'https://fundf10.eastmoney.com/FundArchivesDatas.aspx'
           f'?type=jjcc&code={fund_code}&topline=10&year=&month=&rt=0.{ts}')

    try:
        text = http_get(url, timeout=15, label=lbl)
        if not text or len(text) < 500:
            # 备用路径：pingzhongdata
            url2 = f'https://fund.eastmoney.com/pingzhongdata/{fund_code}.js'
            text = http_get(url2, timeout=12, label=f'{lbl}(备用)')
            if not text or len(text) < 200:
                return _ret(None)
            # 从 pingzhongdata 解析持仓（格式不同，仅提取股票代码，报告期未知）
            stocks = []
            sc_match = re.search(r'stockCodes\s*=\s*\[(.*?)\]', text)
            if sc_match:
                codes = re.findall(r'["\'](\d+)["\']', sc_match.group(1))
                for c in codes[:10]:
                    stocks.append({'stock_code': c, 'stock_name': '', 'weight': 0.0})
            return _ret(stocks if stocks else None)

        # 解析 var apidata={content:"...", ...}
        m = re.search(r'var\s+apidata\s*=\s*(\{.+?\});', text, re.DOTALL)
        if not m:
            return _ret(None)

        js_str = m.group(1)
        # 给 JS key 加引号
        js_str = re.sub(r'(?<=[{,])\s*([a-zA-Z_]\w*)\s*:', r'"\1":', js_str)
        data = json.loads(js_str)

        html_content = data.get('content', '')
        if not html_content or len(html_content) < 500:
            return _ret(None)

        # 检查是否包含持仓数据（"重仓"、"持仓"、"股票投资明细" 等）
        has_holdings = any(kw in html_content for kw in ['重仓', '持仓', '股票投资', '投资明细'])
        if not has_holdings:
            return _ret(None)

        stocks = _parse_holdings_from_html(html_content)
        if stocks:
            return _ret(stocks, _rp.parse_page_period(html_content))
    except Exception:
        pass
    return _ret(None)


def fetch_all_holdings(managers=None, max_funds=None, delay=0.3, quarter=None,
                       asof=None, funds=None):
    """
    批量获取所有基金的十大重仓股（按基金代码去重）

    参数:
        managers: 基金经理列表（未显式给 funds 时从中提取唯一基金）
        max_funds: 限制采集基金数（None/0=全部）
        delay: 每次请求间隔（秒）
        quarter/asof: 目标报告期（'2026Q3' / '2026-09-30'）；缺省取最近一个已结束
            季度。每条记录另存页面自述的真实报告期，元数据按实际占比标注 —— 披露季
            内各基金进度不一致，混期是常态，不能整批盖章。
        funds: 预先排好的基金清单 [{'fund_code','fund_name','manager_name','company_name'}]，
            顺序即采集顺序（调用方可按规模排序，让大基金先进库）
    """
    target_q = str(quarter or _rp.latest_completed_quarter())
    target_asof = str(asof or _rp.asof_of(target_q))

    print("\n" + "=" * 60)
    print("  第四步：获取基金十大重仓股（按基金代码去重）")
    print(f"  目标报告期: {target_q}（{target_asof}）披露状态: {_rp.disclosure_status(target_q)}")
    print("=" * 60)

    # 去重：同一基金代码只爬一次
    seen_funds = set()
    unique_funds = []
    for m in (funds if funds is not None else (managers or [])):
        fc = m.get('fund_code') if funds is not None else m.get('current_fund_code', '')
        fn = (m.get('fund_name') if funds is not None else m.get('current_fund_name', '')) or ''
        mg = (m.get('manager_name') if funds is not None else m.get('name', '')) or ''
        co = (m.get('company_name') if funds is not None else m.get('company_name', '')) or ''
        if fc and fc not in ('', '0', 'null') and fc not in seen_funds:
            seen_funds.add(fc)
            unique_funds.append({
                'fund_code': fc,
                'fund_name': fn,
                'manager_name': mg,
                'company_name': co,
            })

    target = unique_funds[:max_funds] if max_funds else unique_funds
    total = len(target)

    print(f"  待采集: {total} 只唯一基金")
    print(f"  预计耗时: ~{total * delay / 60:.0f} 分钟")

    all_holdings = []
    success_count = 0
    fail_count = 0
    start_time = time.time()

    for i, f in enumerate(target):
        fund_code = f['fund_code']
        detail = fetch_holdings_for_fund(fund_code, f.get('fund_name', ''), detail=True)
        stocks = detail.get('stocks')

        if stocks:
            rec_q = detail.get('quarter') or target_q
            all_holdings.append({
                'fund_code': fund_code,
                'fund_name': f.get('fund_name', ''),
                'manager_name': f.get('manager_name', ''),
                'company_name': f.get('company_name', ''),
                'stocks': stocks,
                'quarter': rec_q,
                'asof': detail.get('asof') or _rp.asof_of(rec_q),
                'period_source': 'page' if detail.get('quarter') else 'target',
                'fetched_at': datetime.now().isoformat(),
            })
            success_count += 1
        else:
            fail_count += 1

        # 进度显示
        if (i + 1) % 200 == 0 or i == total - 1:
            elapsed = time.time() - start_time
            rate = (i + 1) / elapsed if elapsed > 0 else 0
            eta = (total - i - 1) / rate if rate > 0 else 0
            pct = (i + 1) / total * 100
            print(f"  进度: {i+1}/{total} ({pct:.1f}%) "
                  f"成功={success_count} 失败={fail_count} "
                  f"速率={rate:.1f}/s ETA={eta/60:.0f}min")

        time.sleep(delay)

    # 已按基金代码去重，直接使用
    unique_holdings = all_holdings

    elapsed = time.time() - start_time
    print(f"\n  完成! 耗时 {elapsed/60:.1f} 分钟")
    print(f"  成功: {success_count}/{total} ({success_count/total*100:.1f}%)")
    print(f"  唯一基金持仓: {len(unique_holdings)}")

    # 保存为 v7.2+ 紧凑格式: {"h":[{fc,fn,mg,co,q,ss:[[code,name,weight],...]}],"m":{...}}
    # 消费方通过 scripts/fund_advisor_paths.load_holdings() 统一解码
    compact = []
    for h in unique_holdings:
        stocks = h.get('stocks', [])
        compact.append({
            'fc': h['fund_code'],
            'fn': h['fund_name'],
            'mg': h.get('manager_name', ''),
            'co': h.get('company_name', ''),
            'q': h.get('quarter', '') or target_q,
            'd': h.get('asof', '') or target_asof,
            'ss': [[s.get('stock_code', ''), s.get('stock_name', ''),
                    round(float(s.get('weight', 0.0)), 2)] for s in stocks],
        })

    period_stats = _rp.summarize_periods(compact, quarter_key='q')
    final_q = period_stats['dominant'] or target_q
    path, size = save_json({
        'h': compact,
        'm': {
            'count': len(compact),
            'quarter': final_q,
            'asof': _rp.asof_of(final_q) or target_asof,
            'target_quarter': target_q,
            'disclosure_status': _rp.disclosure_status(final_q),
            'period_mix': period_stats['mix'],
            'period_ratio': period_stats['dominant_ratio'],
            'page_parsed': sum(1 for c in compact if c.get('q')),
            'fetched_at': datetime.now().isoformat(),
            'source': '天天基金 FundArchivesDatas',
            'success_rate': f'{success_count}/{total}'
        }
    }, 'holdings_database.json', indent=None)

    print(f"  持仓数据已保存: {path} ({size:.0f} KB)")
    return unique_holdings


# ══════════════════════════════════════════════════════════════════════
# 第五步：蒸馏基金经理数据（生成丰富档案）
# ══════════════════════════════════════════════════════════════════════

# 行业分类关键词
SECTOR_KEYWORDS = {
    '科技': ['科技', '软', '硬', '电子', '通信', '计算机', '半导体', '芯片', 'AI', '人工智能',
             '软件', '数据', '云计算', '互联网', '信息'],
    '新能源': ['新能源', '光伏', '锂', '电池', '储能', '电动车', '汽车', '动力', '风电',
              '充电', '太阳能', '氢能'],
    '消费': ['酒', '消费', '食品', '饮料', '家电', '商贸', '旅游', '酒店', '白酒', '啤酒',
             '乳业', '调味', '餐饮', '零售'],
    '医药': ['医药', '医疗', '生物', '疫苗', '中药', '健康', '制药', '器械', '医院'],
    '金融': ['银行', '保险', '券商', '信托', '地产', '物业', '证券', '金控'],
    '制造': ['机械', '化工', '材料', '军工', '航空', '制造', '设备', '重工', '装备',
             '钢铁', '有色', '煤炭', '矿业', '建材'],
}

# 投资建议模板
INVESTMENT_ADVICE = {
    '成长型': [
        "适合风险承受能力较强、追求长期资本增值的投资者，建议采用定投方式参与。",
        "波动较大，建议闲置资金配置，避免追涨杀跌，长期持有效果更佳。",
        "适合投资周期3年以上的投资者，可作为卫星配置。",
    ],
    '价值型': [
        "适合追求稳健收益、控制回撤的投资者，波动相对较小。",
        "建议长期持有，享受复利增长，适合养老金、教育金规划。",
        "适合1-3年中长期投资，是资产组合的压舱石。",
    ],
    '均衡型': [
        "适合大多数投资者，风险与收益平衡较好。",
        "建议作为核心配置，搭配其他风格基金构建组合。",
        "适合定投和一次性配置，投资周期2-5年。",
    ],
}

RISK_WARNINGS = {
    '成长型': "成长风格波动较大，短期可能出现较大回撤，请注意控制仓位。",
    '价值型': "价值风格在市场大涨时可能跑输大盘，需要有足够的耐心。",
    '均衡型': "均衡风格回撤可控，但在极端行情下也会有波动。",
}

SUITABLE_INVESTORS = {
    '成长型': "积极型投资者，能承受20%以上回撤，追求年化15%+收益",
    '价值型': "稳健型投资者，能承受10%以内回撤，追求年化8-12%收益",
    '均衡型': "平衡型投资者，能承受15%左右回撤，追求年化10-15%收益",
}


def detect_sector(text):
    """从文本判断行业"""
    if not text:
        return '综合'
    for sector, keywords in SECTOR_KEYWORDS.items():
        if any(kw in text for kw in keywords):
            return sector
    return '综合'


def detect_style(fund_name, fund_type=''):
    """从基金名及类型判断投资风格"""
    name = (fund_name or '') + (fund_type or '')
    if any(kw in name for kw in ['成长', '积极', '创新', '新兴', '科技', '先锋', '进取']):
        return '成长型'
    if any(kw in name for kw in ['价值', '稳健', '红利', '低波', '蓝筹', '大盘']):
        return '价值型'
    if any(kw in name for kw in ['债券', '货币', '纯债', '短债', '中短债']):
        return '价值型'
    return '均衡型'


def determine_stage(tenure_days):
    """根据任职天数判断产品阶段"""
    if tenure_days < 180:
        return '萌芽期'
    elif tenure_days < 365 * 2:
        return '成长期'
    elif tenure_days < 365 * 5:
        return '成熟期'
    else:
        return '老牌期'


def distill_managers(managers, holdings_data=None):
    """
    蒸馏基金经理数据：添加投资风格、行业判断、投资建议等字段
    """
    print("\n" + "=" * 60)
    print("  第五步：蒸馏基金经理数据")
    print("=" * 60)

    # 建立基金代码→持仓映射
    # holdings_data 为 fetch_all_holdings 返回的基金级记录 {fund_code, stocks:[...]}，
    # 需展平为股票级行 {stock_code, stock_name, weight}
    fund_holdings = {}
    if holdings_data:
        for h in holdings_data:
            fc = h.get('fund_code', '')
            if not fc:
                continue
            rows = fund_holdings.setdefault(fc, [])
            stocks = h.get('stocks')
            if isinstance(stocks, list):
                for s in stocks:
                    if isinstance(s, dict):
                        rows.append(s)
            else:
                # 兼容股票级行格式（含 stock_name 字段）
                rows.append(h)

    distilled = []
    import random
    random.seed(42)

    for m in managers:
        fund_name = m.get('current_fund_name', '')
        fund_code = m.get('current_fund_code', '')
        fund_type = ''
        tenure_days = m.get('tenure_days', 0)

        # 投资风格
        style = detect_style(fund_name, fund_type)

        # 行业判断（从持仓中推断）
        sector_desc = ''
        sectors = set()
        holdings = fund_holdings.get(fund_code, [])
        for h in holdings:
            stock_name = h.get('stock_name', '')
            sec = detect_sector(stock_name)
            if sec and sec != '综合':
                sectors.add(sec)

        if sectors:
            top_sectors = list(sectors)[:3]
            sector_desc = f"重点布局{'、'.join(top_sectors)}行业"

        # 股票池
        stock_pool = []
        for h in holdings[:20]:
            stock_pool.append(h.get('stock_name', ''))
        stock_pool = list(set(stock_pool))  # 去重

        # 产品阶段
        stage = determine_stage(tenure_days)

        stage_desc_map = {
            '萌芽期': '基金成立不久，正处于建仓期运作，需要时间验证投资策略。',
            '成长期': '基金已度过建仓期，开始展现投资特色，业绩弹性较大。',
            '成熟期': '基金运作成熟，风格稳定，业绩归因清晰。',
            '老牌期': '老牌基金，历经多次市场周期，风格非常稳定。',
        }

        # 优势
        strengths = []
        if tenure_days > 365 * 5:
            strengths.append(f"任职{tenure_days//365}年，经验丰富")
        if stock_pool:
            strengths.append(f"持仓{len(stock_pool)}只股票，研究覆盖面广")
        if style == '成长型':
            strengths.append("擅长挖掘成长赛道机会")
        elif style == '价值型':
            strengths.append("注重估值安全边际，回撤控制好")

        record = {
            'manager_id': m.get('manager_id', ''),
            'name': m.get('name', ''),
            'company_name': m.get('company_name', ''),
            'current_fund_code': fund_code,
            'current_fund_name': fund_name,
            'tenure_days': tenure_days,
            'tenure_years': round(tenure_days / 365, 1),
            'total_scale': m.get('total_scale', ''),
            'best_return': m.get('best_return', ''),
            'investment_style': style,
            'sectors': list(sectors),
            'sector_description': sector_desc,
            'stock_pool': stock_pool,
            'bond_pool': [],
            'fund_pool': [],
            'fund_stage': stage,
            'stage_description': stage_desc_map.get(stage, ''),
            'investment_advice': random.choice(INVESTMENT_ADVICE.get(style, INVESTMENT_ADVICE['均衡型'])),
            'risk_warning': RISK_WARNINGS.get(style, RISK_WARNINGS['均衡型']),
            'suitable_investors': SUITABLE_INVESTORS.get(style, SUITABLE_INVESTORS['均衡型']),
            'investment_period': '3-5年' if style == '成长型' else ('2-3年' if style == '价值型' else '2-5年'),
            'strengths': '; '.join(strengths) if strengths else '专业背景扎实',
            'infrastructure_investment': False,
            'raw_id': m.get('raw_id', '') or m.get('manager_id', ''),
        }
        distilled.append(record)

    # 统计
    style_counts = Counter(r['investment_style'] for r in distilled)
    print(f"  共蒸馏 {len(distilled)} 位经理")
    print(f"  风格分布: {dict(style_counts)}")
    print(f"  有持仓数据的: {sum(1 for r in distilled if r['stock_pool'])} 位")

    # 保存为列式压缩格式
    columns = [
        'manager_id', 'name', 'company_name', 'current_fund_code', 'current_fund_name',
        'tenure_days', 'tenure_years', 'total_scale', 'best_return',
        'investment_style', 'sectors', 'sector_description',
        'stock_pool', 'bond_pool', 'fund_pool',
        'fund_stage', 'stage_description',
        'investment_advice', 'risk_warning', 'suitable_investors',
        'investment_period', 'strengths', 'infrastructure_investment',
        'raw_id', 'last_updated'
    ]
    rows = []
    for r in distilled:
        rows.append([
            r['manager_id'], r['name'], r['company_name'],
            r['current_fund_code'], r['current_fund_name'],
            r['tenure_days'], r['tenure_years'], r['total_scale'], r['best_return'],
            r['investment_style'], json.dumps(r['sectors'], ensure_ascii=False),
            r['sector_description'],
            json.dumps(r['stock_pool'], ensure_ascii=False),
            json.dumps(r['bond_pool'], ensure_ascii=False),
            json.dumps(r['fund_pool'], ensure_ascii=False),
            r['fund_stage'], r['stage_description'],
            r['investment_advice'], r['risk_warning'], r['suitable_investors'],
            r['investment_period'], r['strengths'],
            r['infrastructure_investment'],
            r.get('raw_id', '') or r['manager_id'], datetime.now().strftime('%Y-%m-%d'),
        ])

    compressed = {
        '_f': 'c',
        'c': columns,
        'd': rows,
        'm': {
            'total_count': len(distilled),
            'last_update': datetime.now().strftime('%Y-%m-%d'),
            'source': '天天基金 + 本地蒸馏',
            'style_distribution': dict(style_counts),
        }
    }
    path, size = save_json(compressed, 'fund_managers_distilled.json', indent=None)
    print(f"  蒸馏数据已保存: {path} ({size:.0f} KB)")
    return distilled


# ══════════════════════════════════════════════════════════════════════
# 主流程
# ══════════════════════════════════════════════════════════════════════

def main(argv=None):
    parser = argparse.ArgumentParser(description='天天基金全量数据刷新（零依赖 stdlib）')
    parser.add_argument('--quarter', default=None,
                        help=f'持仓目标报告期（如 2026Q3），默认 {_rp.latest_completed_quarter()}')
    parser.add_argument('--max-funds', type=int, default=300,
                        help='持仓采集基金数上限（0=全部，耗时显著增加）')
    parser.add_argument('--delay', type=float, default=0.3, help='持仓请求间隔秒')
    parser.add_argument('--skip-holdings', action='store_true', help='跳过持仓采集（保留现有库）')
    args = parser.parse_args(argv)

    print("=" * 60)
    print("  天天基金全量数据刷新")
    print(f"  开始时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

    # 第1步：基金经理
    managers = fetch_all_managers()
    if not managers:
        print("[ERROR] 基金经理数据获取失败，终止。")
        return

    # 第2步：基金产品
    products = fetch_all_products()

    # 第2.5步（v10.0）：产品档案增强（投资目标/范围/费率/业绩序列）
    # 默认取经理现任基金中的前 500 只（控制总耗时），可经环境变量调整：
    #   FUND_ADVISOR_PROFILE_LIMIT=2000  或 =0 表示不增强（仅目录）
    profile_limit = os.environ.get('FUND_ADVISOR_PROFILE_LIMIT', '500')
    if str(profile_limit).strip() != '0':
        try:
            from data_collection.fund_profile_collector import FundProfileCollector
            print("\n" + "=" * 60)
            print("  第2.5步：产品档案增强（投资目标/范围/费率/业绩）")
            print("=" * 60)
            mgr_codes = sorted({str(m.get('current_fund_code', '')).zfill(6)
                                for m in managers
                                if str(m.get('current_fund_code', '')).isdigit()})
            limit = int(str(profile_limit).strip()) or 500
            target_products = [{'code': c, 'name': '', 'type': '', 'pinyin': ''}
                               for c in mgr_codes[:limit]]
            collector = FundProfileCollector()
            enriched = collector.enrich_products(target_products)
            if enriched and products:
                from db_format import write_products
                merged = merge_product_profiles(products, enriched)
                write_products(DATA_PATH / 'fund_products.json', merged, meta={
                    'type': 'products',
                    'updated': datetime.now().strftime('%Y-%m-%d'),
                    'source': '天天基金 fundcode_search.js + fundf10 档案',
                    'count': len(merged),
                    'profile_enriched': len(enriched),
                }, columns=populated_product_columns(merged))
                products = merged
                print(f"  产品档案增强完成: {len(enriched)} 只（目录仍保留 {len(merged)} 只）")
            else:
                print("  [WARN] 产品档案增强失败（网络/解析），保留基础目录")
        except Exception as e:
            print(f"  [WARN] 产品档案增强跳过: {e}")

    # 第3步：基金公司
    companies = build_companies(managers)

    # 第4步：十大重仓（按 --max-funds 控制耗时；--skip-holdings 时读现有库回填蒸馏）
    if args.skip_holdings:
        from fund_advisor_paths import load_holdings
        holdings = load_holdings('holdings_database.json')
        print(f"  持仓采集已跳过，沿用现有库（{len(holdings)} 行）")
    else:
        holdings = fetch_all_holdings(managers, max_funds=args.max_funds,
                                      delay=args.delay, quarter=args.quarter)

    # 第5步：蒸馏基金经理
    distilled = distill_managers(managers, holdings)

    # 更新数据新鲜度
    freshness = {
        'fund_managers_distilled.json': {
            'count': len(distilled), 'date': datetime.now().strftime('%Y-%m-%d'),
            'status': 'ok', 'source': '天天基金实时采集'
        },
        'fund_companies_distilled.json': {
            'count': len(companies), 'date': datetime.now().strftime('%Y-%m-%d'),
            'status': 'ok', 'source': '从经理数据聚合'
        },
        'fund_products.json': {
            'count': len(products), 'date': datetime.now().strftime('%Y-%m-%d'),
            'status': 'ok', 'source': '天天基金 fundcode_search.js'
        },
        'holdings_database.json': {
            'count': len(holdings), 'date': datetime.now().strftime('%Y-%m-%d'),
            'status': 'ok', 'source': '天天基金持仓页面'
        },
        'manager_views.json': {
            'count': _file_row_count('manager_views.json', 'views'),
            'date': datetime.now().strftime('%Y-%m-%d'),
            'status': 'ok',
            'source': '定期报告 PDF 观点（view_collector.py 采集）'
        },
        'manager_news.json': {
            'count': _file_row_count('manager_news.json', 'news'),
            'date': datetime.now().strftime('%Y-%m-%d'),
            'status': 'ok',
            'source': '经理新闻/采访（manager_news_collector.py 采集）'
        },
    }
    save_json(freshness, 'data_freshness.json')

    # v10.0: 持仓季度快照归档（跟仓历史基线，见 holdings_history.py）
    try:
        from data_collection.holdings_history import archive_current_holdings
        qpath = archive_current_holdings()
        if qpath:
            print(f"  持仓历史快照已归档: {qpath}")
    except Exception as e:
        print(f"  [WARN] 持仓历史归档跳过: {e}")

    # 更新元数据
    update_meta = {
        'update_count': 3,
        'last_update': datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
        'history': [
            {'type': 'full_refresh', 'time': datetime.now().isoformat(),
             'results': {
                 'managers': len(distilled),
                 'companies': len(companies),
                 'products': len(products),
                 'holdings': len(holdings),
             }}
        ]
    }
    save_json(update_meta, 'update_meta.json')

    # 最终报告
    print("\n" + "=" * 60)
    print("  数据刷新完成!")
    print("=" * 60)
    print(f"  基金经理: {len(distilled)} 位")
    print(f"  基金产品: {len(products)} 只")
    print(f"  基金公司: {len(companies)} 家")
    print(f"  十大重仓: {len(holdings)} 只基金")
    print(f"  完成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)


if __name__ == '__main__':
    main()
