# -*- coding: utf-8 -*-
"""历法层：公历↔农历互转、二十四节气（1900-2100 内置数据，分钟级）。

数据由 scripts/build_data.py 生成：sxtwl(寿星天文历) × lunar_python
双库交叉验证（73,473 天逐日一致 + 4,824 节气时刻一致），
2026-10-21 完整性核验通过（201 年农历表 + 201 年×24 节气表）；
2057-09-28 朔日边界争议依 GB/T 33661-2017 以寿星历算为准。
"""
import datetime as _dt
from pathlib import Path

try:
    from .lunar_table import LUNAR_YEARS
    from .solar_terms import TERMS, TERM_NAMES
except ImportError:  # 直接以脚本方式运行
    from lunar_table import LUNAR_YEARS  # type: ignore
    from solar_terms import TERMS, TERM_NAMES  # type: ignore

GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"
# 天干五行
GAN_WUXING = ["木", "木", "火", "火", "土", "土", "金", "金", "水", "水"]
# 地支五行
ZHI_WUXING = ["水", "土", "木", "木", "土", "火", "火", "土", "金", "金", "土", "水"]
# 阴阳：甲0阳 乙1阴 …（索引偶数为阳）
YANG_GAN = [i % 2 == 0 for i in range(10)]
YANG_ZHI = [i % 2 == 0 for i in range(12)]

# 十二节（定月柱/起运用，偶数索引）
JIE_IDX = [0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22]
# 节 -> 月支（寅=2 起）：小寒→丑、立春→寅、惊蛰→卯、…、大雪→子
JIE_TO_MONTH_ZHI = {0: 1, 2: 2, 4: 3, 6: 4, 8: 5, 10: 6,
                    12: 7, 14: 8, 16: 9, 18: 10, 20: 11, 22: 0}
MONTH_ZHI_NAME = ["正月", "二月", "三月", "四月", "五月", "六月", "七月",
                  "八月", "九月", "十月", "冬月", "腊月"]

VALID_SOLAR_MIN = _dt.date(1900, 1, 31)   # 1900年正月初一
VALID_SOLAR_MAX = _dt.date(2100, 12, 31)

# 日柱锚点：1949-10-01 为甲子日（三重史实验证）
_ANCHOR_ORD = _dt.date(1949, 10, 1).toordinal()


class CalendarError(ValueError):
    pass


def _check_solar(d):
    if not (VALID_SOLAR_MIN <= d <= VALID_SOLAR_MAX):
        raise CalendarError(f"公历 {d} 超出支持范围（1900-01-31 ~ 2100-12-31）")


def _new_year_date(lunar_year):
    m, dd = LUNAR_YEARS[lunar_year][0], LUNAR_YEARS[lunar_year][1]
    return _dt.date(lunar_year, m, dd)


def _lunar_months(lunar_year):
    """返回 [(月号, 是否闰, 天数)]。"""
    m0, _d0, leap, bits = LUNAR_YEARS[lunar_year]
    seq = list(range(1, 13))
    if leap:
        seq.insert(leap, leap)  # 闰X月紧跟X月
    out = []
    for i, num in enumerate(seq):
        is_leap = (leap != 0 and i == leap)
        days = 30 if (bits >> i) & 1 else 29
        out.append((num, is_leap, days))
    return out


def solar_to_lunar(d):
    """公历 date -> (农历年, 月号, 日, 是否闰月)。"""
    _check_solar(d)
    lo = min(LUNAR_YEARS)
    hi = max(LUNAR_YEARS)
    while lo < hi and _new_year_date(lo + 1) <= d:
        lo += 1
    if d < _new_year_date(lo):
        raise CalendarError(f"公历 {d} 早于 1900 年正月初一")
    y, m = lo, 0
    cursor = _new_year_date(y)
    for num, is_leap, days in _lunar_months(y):
        if cursor + _dt.timedelta(days=days) > d:
            return (y, num, (d - cursor).days + 1, is_leap)
        cursor += _dt.timedelta(days=days)
        m += 1
    raise CalendarError(f"公历 {d} 转换异常")


def lunar_to_solar(y, m, d, is_leap=False):
    """农历 (年, 月号, 日, 闰?) -> 公历 date。"""
    if y not in LUNAR_YEARS:
        raise CalendarError(f"农历 {y} 年超出支持范围（1900-2100）")
    cursor = _new_year_date(y)
    for num, lp, days in _lunar_months(y):
        if num == m and lp == bool(is_leap):
            if not (1 <= d <= days):
                raise CalendarError(
                    f"农历{y}年{'闰' if lp else ''}{m}月只有{days}天，无{d}日")
            return cursor + _dt.timedelta(days=d - 1)
        cursor += _dt.timedelta(days=days)
    raise CalendarError(f"农历{y}年无{'闰' if is_leap else ''}{m}月")


def lunar_month_days(y, m, is_leap=False):
    for num, lp, days in _lunar_months(y):
        if num == m and lp == bool(is_leap):
            return days
    raise CalendarError(f"农历{y}年无{'闰' if is_leap else ''}{m}月")


def lunar_year_months(y):
    return _lunar_months(y)


# ---------------------------------------------------------------- 节气

def terms_of_year(year):
    """某公历年 24 节气 [(索引, 月, 日, 时, 分)]，小寒(0)→冬至(23)。"""
    if year not in TERMS:
        raise CalendarError(f"{year} 年超出节气表范围（1900-2100）")
    s = TERMS[year]
    return [(i, int(s[i * 8:i * 8 + 2]), int(s[i * 8 + 2:i * 8 + 4]),
             int(s[i * 8 + 4:i * 8 + 6]), int(s[i * 8 + 6:i * 8 + 8]))
            for i in range(24)]


def term_datetime(year, term_idx):
    """某年第 term_idx 个节气的北京时间 datetime。"""
    _i, mo, dd, hh, mi = terms_of_year(year)[term_idx]
    return _dt.datetime(year, mo, dd, hh, mi)


def jie_list(year):
    """某公历年全部十二节 [(节气索引, datetime)]，按时间升序（小寒→大雪）。"""
    out = []
    for i in JIE_IDX:
        if i == 0:  # 小寒在次年1月? 否：小寒在本年1月
            out.append((i, term_datetime(year, 0)))
        elif i == 22:
            out.append((i, term_datetime(year, 22)))
        else:
            out.append((i, term_datetime(year, i)))
    return sorted(out, key=lambda x: x[1])


def month_info_at(dt):
    """datetime 所处节气月 -> (节气索引, 月支索引)。跨年安全（取前后年节序）。"""
    year = dt.year
    js = jie_list(year - 1) + jie_list(year) + jie_list(year + 1)
    cur = None
    for idx, t in js:
        if t <= dt:
            cur = (idx, t)
        else:
            break
    if cur is None:
        raise CalendarError(f"{dt} 无法定位节气月")
    return cur[0], JIE_TO_MONTH_ZHI[cur[0]]


def neighbor_jie(dt):
    """datetime 前后最近的两个『节』(datetime_prev, datetime_next)，供起运计算。"""
    year = dt.year
    js = jie_list(year - 1) + jie_list(year) + jie_list(year + 1)
    prev = nxt = None
    for _idx, t in js:
        if t <= dt:
            prev = t
        elif nxt is None:
            nxt = t
            break
    return prev, nxt


# ---------------------------------------------------------------- 干支

def day_gz_index(d):
    """公历 date 的日柱六十甲子序（甲子=0）。"""
    return (d.toordinal() - _ANCHOR_ORD) % 60


def gz_name(i):
    return GAN[i % 10] + ZHI[i % 12]


def year_gz_index_by_solaryear(year):
    """干支纪年序（甲子=0）按公历年号（以立春为界的『农历干支年』）。"""
    return (year - 4) % 60


def gz_index_of(gz_str):
    """'甲子' -> 0；支持查干支名。"""
    for i in range(60):
        if gz_name(i) == gz_str:
            return i
    raise CalendarError(f"非法干支: {gz_str}")
