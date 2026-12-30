# -*- coding: utf-8 -*-
"""排盘层：真太阳时校正 → 年/月/日/时四柱推定（子时两派可配）。

排盘规则（历法确定性计算）：
- 年柱以立春精确时刻为界；月柱以十二节为界；日柱锚 1949-10-01 甲子；
- 时柱五鼠遁；真太阳时 = 钟表时间 + 经度差×4分/度 + 均时差（NOAA近似式）；
- 子时两派：'midnight' 子初换日（主流，23:00换日柱）；'night' 夜子时派
  （23:00-24:00 日柱不换，时柱取次日五鼠遁之子时干支）。
"""
import datetime as _dt
import math
import re
from dataclasses import dataclass, field
from typing import Optional

try:
    from . import calendar_cn as C
    from .cities import find_city
except ImportError:
    import calendar_cn as C  # type: ignore
    from cities import find_city  # type: ignore

HOUR_ZHI_SLOT = [(23, 1), (1, 3), (3, 5), (5, 7), (7, 9), (9, 11),
                 (11, 13), (13, 15), (15, 17), (17, 19), (19, 21), (21, 23)]


# ---------------------------------------------------------------- 真太阳时

def equation_of_time_minutes(d: _dt.date) -> float:
    """均时差（分钟），NOAA/Spencer 近似式，精度约±15秒。"""
    n = d.timetuple().tm_yday
    b = 2 * math.pi * (n - 81) / 364.0
    return 9.87 * math.sin(2 * b) - 7.53 * math.cos(b) - 1.5 * math.sin(b)


def true_solar_time(wall_dt: _dt.datetime, city: dict) -> tuple:
    """钟表时间 → 真太阳时。返回 (datetime, 修正说明dict)。"""
    lon_corr = (city["lon"] - city["meridian"]) * 4.0     # 分
    eot = equation_of_time_minutes(wall_dt.date())
    total_min = lon_corr + eot
    ts = wall_dt + _dt.timedelta(minutes=total_min)
    note = {"longitude": city["lon"], "meridian": city["meridian"],
            "lon_corr_min": round(lon_corr, 1), "eot_min": round(eot, 1),
            "total_corr_min": round(total_min, 1)}
    return ts, note


# ---------------------------------------------------------------- 干支工具

def hour_zhi_index(h: int) -> int:
    """真太阳时小时 -> 时支（23-1点均为子）。"""
    return ((h + 1) // 2) % 12


def wu_shu_dun(day_gan: int, hour_zhi: int) -> int:
    """五鼠遁：日干、时支 -> 时干。甲己还加甲，乙庚丙作初，丙辛从戊起，
    丁壬庚子居，戊癸何方发，壬子是真途。"""
    zi_gan = (day_gan % 5) * 2
    return (zi_gan + hour_zhi) % 10


def wu_hu_dun(year_gan: int, month_zhi: int) -> int:
    """五虎遁：年干、月支 -> 月干。甲己之年丙作首，乙庚之岁戊为头，
    丙辛必定寻庚起，丁壬壬位顺行流，戊癸何方发，甲寅之上好追求。"""
    yin_gan = ({0: 2, 5: 2, 1: 4, 6: 4, 2: 6, 7: 6, 3: 8, 8: 8,
                4: 0, 9: 0})[year_gan]
    # 寅=2 为起点
    return (yin_gan + (month_zhi - 2) % 12) % 10


def solaryear_at(dt: _dt.datetime) -> int:
    """立春界干支年：立春前属前一年。"""
    lichun = C.term_datetime(dt.year, 2)  # 立春为节气序2
    return dt.year if dt >= lichun else dt.year - 1


# ---------------------------------------------------------------- 命盘

@dataclass
class Pillar:
    gan: int          # 天干序 0-9
    zhi: int          # 地支序 0-11

    @property
    def name(self):
        return C.GAN[self.gan] + C.ZHI[self.zhi]


@dataclass
class Chart:
    name: str
    gender: str                     # 'male' / 'female'
    birth_local: _dt.datetime       # 用户给的钟表出生时间
    city: dict
    calendar: str                   # 'solar' / 'lunar'
    use_true_solar: bool = True
    zishi: str = "midnight"         # 'midnight' 子初换日 / 'night' 夜子时
    married: bool = False           # 已婚状态（影响桃花判读）
    true_solar_dt: Optional[_dt.datetime] = None
    solar_note: dict = field(default_factory=dict)
    lunar: tuple = None             # (年, 月, 日, 闰?)
    pillars: list = None            # [年, 月, 日, 时] Pillar
    warnings: list = field(default_factory=list)
    jieqi_context: dict = field(default_factory=dict)

    # 便捷
    @property
    def day_master(self):
        return self.pillars[2].gan

    @property
    def gz_names(self):
        return [p.name for p in self.pillars]

    @property
    def year_gan(self):
        return self.pillars[0].gan

    @property
    def day_gan(self):
        return self.pillars[2].gan

    @property
    def day_zhi(self):
        return self.pillars[2].zhi

    def is_yang_year(self):
        return C.YANG_GAN[self.year_gan]


def _parse_lunar_or_solar(calendar, y, m, d, leap=False):
    if calendar == "lunar":
        sd = C.lunar_to_solar(y, m, d, leap)
        ly = C.solar_to_lunar(sd)
        return sd, ly
    sd = _dt.date(y, m, d)
    return sd, C.solar_to_lunar(sd)


def build_chart(name, gender, year, month, day, hour=12, minute=0,
                calendar="solar", leap=False, city_name=None,
                use_true_solar=True, zishi="midnight", married=False):
    """排盘主入口。时间按当地钟表时间（中国=北京时间）。"""
    if gender not in ("male", "female"):
        raise ValueError("性别必须为 male/female（大运顺逆与命卦必需）")
    sd, lunar = _parse_lunar_or_solar(calendar, year, month, day, leap)
    wall = _dt.datetime.combine(sd, _dt.time(hour, minute))
    city = find_city(city_name or "北京")
    if city is None:
        raise ValueError(f"未知城市: {city_name}")

    ch = Chart(name=name, gender=gender, birth_local=wall, city=city,
               calendar=calendar, use_true_solar=use_true_solar, zishi=zishi,
               married=married, lunar=lunar)

    # —— 真太阳时 ——
    base_dt = wall
    if use_true_solar:
        ch.true_solar_dt, ch.solar_note = true_solar_time(wall, city)
        base_dt = ch.true_solar_dt

    h = base_dt.hour + base_dt.minute / 60.0

    # —— 日柱（含子时两派） ——
    day_date = base_dt.date()
    hour_zhi = hour_zhi_index(base_dt.hour)
    if base_dt.hour == 23:
        hour_zhi = 0
        if zishi == "midnight":
            day_date = day_date + _dt.timedelta(days=1)
        # night 派：日柱不换，时柱干按次日日干五鼠遁
    day_gz = C.day_gz_index(day_date)
    day_gan = day_gz % 10

    # —— 时柱 ——
    if base_dt.hour == 23 and zishi == "night":
        next_day_gz = C.day_gz_index(day_date + _dt.timedelta(days=1))
        hour_gan = wu_shu_dun(next_day_gz % 10, 0)
    else:
        hour_gan = wu_shu_dun(day_gan, hour_zhi)

    # —— 月柱（十二节为界） ——
    jie_idx, month_zhi = C.month_info_at(base_dt)
    # —— 年柱（立春界） ——
    sy = solaryear_at(base_dt)
    year_gan = (sy - 4) % 10
    year_zhi = (sy - 4) % 12
    month_gan = wu_hu_dun(year_gan, month_zhi)

    ch.pillars = [Pillar(year_gan, year_zhi), Pillar(month_gan, month_zhi),
                  Pillar(day_gan, day_gz % 12), Pillar(hour_gan, hour_zhi)]

    # —— 节气上下文（起运+边界警示） ——
    prev_jie, next_jie = C.neighbor_jie(base_dt)
    ch.jieqi_context = {"prev_jie": prev_jie, "next_jie": next_jie,
                        "jie_idx": jie_idx, "solar_year": sy}

    # —— 边界警示 ——
    if prev_jie is not None:
        gap_prev = (base_dt - prev_jie).total_seconds() / 60.0
        if gap_prev < 30:
            ch.warnings.append(
                f"临界出生：距上一节仅 {gap_prev:.0f} 分钟，月柱处于切换边界，"
                f"建议核对出生凭证（分钟级）")
    if next_jie is not None:
        gap_next = (next_jie - base_dt).total_seconds() / 60.0
        if gap_next < 30:
            ch.warnings.append(
                f"临界出生：距下一节仅 {gap_next:.0f} 分钟，月柱处于切换边界，"
                f"建议核对出生凭证（分钟级）")
    lichun = C.term_datetime(base_dt.year, 2)
    gap_lc = abs((base_dt - lichun).total_seconds()) / 3600.0
    if gap_lc < 2:
        ch.warnings.append(
            f"临界出生：距立春仅 {gap_lc:.1f} 小时，年柱分界敏感"
            f"（{ch.gz_names[0]}），建议精确到分钟复核")
    if base_dt.hour in (22, 23, 0):
        ch.warnings.append(
            "子时边界出生：" + ("当前为子初换日派（23:00换日柱）" if zishi == "midnight"
                          else "当前为夜子时派（24:00换日柱）") +
            "，另一派排法可在报告中对照")
    return ch


# ---------------------------------------------------------------- 中文时辰

SHICHEN_NAME = ["子时", "丑时", "寅时", "卯时", "辰时", "巳时",
                "午时", "未时", "申时", "酉时", "戌时", "亥时"]


def shichen_text(zhi):
    a, b = HOUR_ZHI_SLOT[zhi]
    return f"{SHICHEN_NAME[zhi]}({a:02d}:00-{b:02d}:00)"


# ---------------------------------------------------------------- 输入解析

_CN_NUM = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
           "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
           "廿": 20, "卅": 30}


def _cn_num_to_int(s):
    """中文数字串转 int：'二十五'->25, '廿五'->25, '初三'->3, '三十'->30,
    '二十'->20, '十五'->15。"""
    if s.isdigit():
        return int(s)
    total, i = 0, 0
    if s.startswith("十"):
        total, i = 10, 1
    while i < len(s):
        ch = s[i]
        if ch in _CN_NUM:
            v = _CN_NUM[ch]
            if v >= 10:          # 十/廿/卅：仅空总时入账（'三十'的30不可被十覆盖）
                if total == 0:
                    total = v
            elif i + 1 < len(s) and s[i + 1] in ("十", "廿", "卅"):
                total = v * 10
            elif total >= 10 or (i > 0 and s[i - 1] in ("十", "廿", "卅")):
                total += v
            else:
                total = total * 10 + v if total else v
        i += 1
    return total if total else 0


_TIME_HINT = {"凌晨": 0, "清晨": 5, "早上": 6, "早晨": 6, "上午": 8, "中午": 11,
              "正午": 12, "午后": 13, "下午": 14, "傍晚": 18, "黄昏": 18,
              "晚上": 19, "夜里": 21, "夜晚": 21, "半夜": 23, "深夜": 23}

SHICHEN_TO_HOUR = {"子": 0, "丑": 2, "寅": 4, "卯": 6, "辰": 8, "巳": 10,
                   "午": 12, "未": 14, "申": 16, "酉": 18, "戌": 20, "亥": 22}


def parse_birth_text(text):
    """解析中文口语生辰，返回 dict(year, month, day, hour, minute, calendar,
    leap, hour_text)。

    支持：'1990年8月15日早上7点半'、'农历一九九〇年六月廿五子时'、
    '1990-08-15 07:30'、'1990年腊月初三晚上11点'、'公历1990年8月15日' 等。
    解析不全时返回含 'missing' 列表的 dict（由上层追问）。
    """
    out = {"year": None, "month": None, "day": None, "hour": None,
           "minute": 0, "calendar": None, "leap": False,
           "missing": [], "hour_text": ""}
    t = text.strip()
    t = re.sub(r"\s+", "", t)

    # 历法标记
    if "农历" in t or "阴历" in t or "旧历" in t:
        out["calendar"] = "lunar"
        t = t.replace("农历", "").replace("阴历", "").replace("旧历", "")
    elif "公历" in t or "阳历" in t or "新历" in t:
        out["calendar"] = "solar"
        t = t.replace("公历", "").replace("阳历", "").replace("新历", "")
    if "闰" in t:
        out["leap"] = True
        t = t.replace("闰", "")

    # 数字日期（1990-08-15 / 1990/8/15 / 1990.8.15）
    m = re.search(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})", t)
    if m:
        out["year"] = int(m.group(1))
        out["month"] = int(m.group(2))
        out["day"] = int(m.group(3))
        t = t[:m.start()] + t[m.end():]
        if out["year"] is not None:
            # 已整体取到年月日，跳过逐段解析
            m2 = re.search(r"(凌晨|清晨|早上|早晨|上午|中午|正午|午后|下午|傍晚|黄昏|晚上|夜里|夜晚|半夜|深夜)?(\d{1,2})[点时:：](半|一刻|三刻)?(\d{1,2})?分?", t)
            if m2 and m2.group(2) is not None:
                hh = int(m2.group(2))
                suffix = m2.group(3)
                mm = int(m2.group(4) or 0)
                if suffix == "半":
                    mm = 30
                elif suffix == "一刻":
                    mm = 15
                elif suffix == "三刻":
                    mm = 45
                hint = m2.group(1)
                if hint in ("下午", "午后", "傍晚", "黄昏", "晚上", "夜里",
                            "夜晚") and hh < 12:
                    hh += 12
                if hint == "正午":
                    hh = 12
                if 0 <= hh <= 23 and 0 <= mm <= 59:
                    out["hour"], out["minute"] = hh, mm
                    out["hour_text"] = f"{hh:02d}:{mm:02d}"
            out["hour"] = out["hour"] if out["hour"] is not None else 12
            for k in ("year", "month", "day"):
                if out[k] is None:
                    out["missing"].append(k)
            if "hour" not in out["missing"] and out["hour_text"] == "":
                out["missing"].append("hour")
                out["hour"], out["minute"] = 12, 0
            if out["calendar"] is None:
                out["calendar"] = "solar"
            return out

    # 干支纪年（如 一九九〇年/1990年）
    m = re.search(r"([一二三四五六七八九〇零]{4})年", t)
    if m:
        try:
            out["year"] = int("".join(
                str(_CN_NUM[c]) if c != "〇" else "0" for c in m.group(1)))
        except ValueError:
            pass
        t = t[:m.start()] + t[m.end():]
    m = re.search(r"(\d{4})年", t)
    if out["year"] is None and m:
        out["year"] = int(m.group(1))
        t = t[:m.start()] + t[m.end():]

    # 口语两位年份：'九零年'→1990、'零五年'→2005、'85年'→1985（≥40归19xx）
    if out["year"] is None:
        m = re.search(r"(?<![一二三四五六七八九〇零\d])([一二三四五六七八九〇零]{2})年", t)
        if m:
            try:
                yy = int("".join(str(_CN_NUM[c]) for c in m.group(1)))
                out["year"] = 1900 + yy if yy >= 40 else 2000 + yy
                t = t[:m.start()] + t[m.end():]
            except ValueError:
                pass
    if out["year"] is None:
        m = re.search(r"(?<!\d)(\d{2})年", t)
        if m:
            yy = int(m.group(1))
            out["year"] = 1900 + yy if yy >= 40 else 2000 + yy
            t = t[:m.start()] + t[m.end():]

    # 月
    m = re.search(r"(正|冬|腊|十一|十二|一|二|两|三|四|五|六|七|八|九|十|十一|十二)月", t)
    if not m:
        m = re.search(r"(\d{1,2})月", t)
    if m:
        mm = m.group(1)
        if mm.isdigit():
            out["month"] = int(mm)
        elif mm in ("正",):
            out["month"] = 1
        elif mm in ("冬",):
            out["month"] = 11
        elif mm in ("腊",):
            out["month"] = 12
        else:
            out["month"] = _cn_num_to_int(mm)
        t = t[:m.start()] + t[m.end():]

    # 日
    m = re.search(r"(初[一二三四五六七八九十]+|廿[一二三四五六七八九]?|卅[一二三四五六七八九]?|[一二三四五六七八九十]{1,3}|三十)?日", t)
    if not m or not m.group(1):
        m2 = re.search(r"(\d{1,2})[日号]", t)
        if m2:
            out["day"] = int(m2.group(1))
            t = t[:m2.start()] + t[m2.end():]
        else:
            # 口语裸日："四月十五""六月廿五"（无'日'字，后接时辰/时段词/标点/数字时刻）
            m2 = re.search(r"(初[一二三四五六七八九十]+|廿[一二三四五六七八九]?|卅[一二三四五六七八九]?|[一二三四五六七八九十]{1,3})(?=$|[\d时点早中晚上下凌夜半子丑寅卯辰巳午未申酉戌亥，。；、？！])", t)
            if m2:
                s = m2.group(1)
                if s.startswith("初"):
                    out["day"] = _cn_num_to_int(s[1:])
                else:
                    out["day"] = _cn_num_to_int(s)
                t = t[:m2.start()] + t[m2.end():]
    else:
        s = m.group(1)
        if s.startswith("初"):
            out["day"] = _cn_num_to_int(s[1:])
        else:
            out["day"] = _cn_num_to_int(s)
        t = t[:m.start()] + t[m.end():]

    # 时辰（子时…亥时）
    m = re.search(r"([子丑寅卯辰巳午未申酉戌亥])时", t)
    if m:
        z = m.group(1)
        out["hour"] = SHICHEN_TO_HOUR[z]
        out["hour_text"] = z + "时"
        t = t[:m.start()] + t[m.end():]

    # 时刻（X点/X点半/X点Y分/上午X时）
    m = re.search(r"(凌晨|清晨|早上|早晨|上午|中午|正午|午后|下午|傍晚|黄昏|晚上|夜里|夜晚|半夜|深夜)?(\d{1,2})[点时:：](半|一刻|三刻)?(\d{1,2})?分?", t)
    if m and m.group(2) is not None:
        hh = int(m.group(2))
        suffix = m.group(3)
        mm = int(m.group(4) or 0)
        if suffix == "半":
            mm = 30
        elif suffix == "一刻":
            mm = 15
        elif suffix == "三刻":
            mm = 45
        hint = m.group(1)
        if hint and hint in _TIME_HINT and not (11 <= hh <= 13 and hint == "中午"):
            pass  # 提示词仅用于歧义消解
        if hint in ("下午", "午后", "傍晚", "黄昏", "晚上", "夜里", "夜晚") and hh < 12:
            hh += 12
        if hint == "中午" and hh < 12:
            hh += 12 if hh < 11 else 0
        if hint == "正午":
            hh = 12
        if not (0 <= hh <= 23) or not (0 <= mm <= 59):
            out["missing"].append("hour")
            return out
        out["hour"], out["minute"] = hh, mm
        out["hour_text"] = f"{hh:02d}:{mm:02d}"
        t = t[:m.start()] + t[m.end():]

    # 数字缺失兜底（如 '1990-08-15 07:30' 已在上方命中）
    for k in ("year", "month", "day"):
        if out[k] is None:
            out["missing"].append(k)
    if out["hour"] is None:
        out["missing"].append("hour")
        out["hour"] = 12
        out["minute"] = 0
    if out["calendar"] is None:
        out["calendar"] = "solar"
    return out
