# -*- coding: utf-8 -*-
"""风水层：命卦（八宅明镜）+ 大游年八宅 + 玄空九运下卦飞星 + 罗盘磁偏角。

- 命卦以立春为界取出生年；男5作坤、女5作艮；
- 大游年歌按后天八卦环序（坎艮震巽离坤兑乾顺时针）自坐山起排，
  已用坎/乾/震/离四宅经典评级图逐一验证；
- 玄空飞星：运星入中顺飞→山向星按元龙阴阳顺逆（下卦），已验证九运子山午向
  旺山旺向等盘。
"""
import re

try:
    from . import calendar_cn as C
    from .cities import find_city
except ImportError:
    import calendar_cn as C  # type: ignore
    from cities import find_city  # type: ignore

GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"

# ---------------------------------------------------------------- 命卦

GUA_NAMES = {1: "坎", 2: "坤", 3: "震", 4: "巽", 5: None, 6: "乾", 7: "兑",
             8: "艮", 9: "离"}
EAST_FOUR = {1, 3, 4, 9}               # 命卦数：坎震巽离
WEST_FOUR = {2, 6, 7, 8}               # 命卦数：坤乾兑艮
EAST_FOUR_GUA = {"坎", "震", "巽", "离"}
WEST_FOUR_GUA = {"坤", "乾", "兑", "艮"}


def _digit_sum(n):
    s = 0
    for ch in str(abs(n)):
        s += int(ch)
    while s > 9:
        s = sum(int(c) for c in str(s))
    return s


def ming_gua(birth_year, gender, chart=None):
    """命卦：返回 dict(number, name, group, formula)。以立春界年为准。"""
    if chart is not None:
        birth_year = chart.jieqi_context["solar_year"]
    s = _digit_sum(birth_year)
    if gender == "male":
        num = 11 - s
        if num > 9:
            num -= 9
        note = f"男命 = 11 − 年份数字根{s} = {num}"
        if num == 5:
            num = 2
            note += "（男五作坤）"
    else:
        num = s + 4
        if num > 9:
            num -= 9
        note = f"女命 = 年份数字根{s} + 4 = {num}"
        if num == 5:
            num = 8
            note += "（女五作艮）"
    name = GUA_NAMES[num]
    group = "东四命" if num in EAST_FOUR else "西四命"
    return {"number": num, "name": name, "group": group, "formula": note,
            "year": birth_year}


# ---------------------------------------------------------------- 八宅大游年

# 后天八卦环序（顺时针，自北起）
RING = ["坎", "艮", "震", "巽", "离", "坤", "兑", "乾"]
# 方位中文名
GUA_DIR = {"坎": "北", "艮": "东北", "震": "东", "巽": "东南",
           "离": "南", "坤": "西南", "兑": "西", "乾": "西北"}
# 大游年歌：自坐山起，环序下一宫起七字
DA_YOU_NIAN = {
    "乾": "六天五祸绝延生", "坎": "五天生延绝祸六", "艮": "六绝祸生延天五",
    "震": "延生祸绝五天六", "巽": "天五六祸生绝延", "离": "六五绝延祸生天",
    "坤": "天延绝生祸五六", "兑": "生祸延绝六五天",
}
# level 为传统评级的中性化表述：上选/次选/平稳/慎用/避用（文化参考口径）
STAR_FULL = {"生": ("生气", "贪狼木", "上选", "活力/名声/事业社会活动"),
             "天": ("天医", "巨门土", "次选", "健康/贵人/疗愈"),
             "延": ("延年", "武曲金", "次选", "感情/婚姻/和谐"),
             "伏": ("伏位", "辅弼木", "平稳", "平稳/积蓄/靠山"),
             "绝": ("绝命", "破军金", "避用", "健康/耗财方面传统所忌"),
             "五": ("五鬼", "廉贞火", "避用", "口舌/是非/火患防范"),
             "六": ("六煞", "文曲水", "慎用", "人际/纠纷/情感困扰"),
             "祸": ("祸害", "禄存土", "慎用", "损耗/琐碎/健康留意")}


def dayou_nian(seat_gua):
    """大游年：坐山卦 -> {方位卦: {star_char, name, body, level, meaning}}。"""
    i = RING.index(seat_gua)
    song = DA_YOU_NIAN[seat_gua]
    out = {seat_gua: {"star_char": "伏", **dict(zip(("name", "body", "level",
                                                     "meaning"),
                                                    STAR_FULL["伏"]))}}
    for k, ch in enumerate(song, start=1):
        g = RING[(i + k) % 8]
        out[g] = {"star_char": ch, **dict(zip(("name", "body", "level",
                                               "meaning"), STAR_FULL[ch]))}
    return out


# ---------------------------------------------------------------- 坐向解析

# 24山中心度数（罗盘，子=0°，顺时针每山15°）
MOUNTAIN_CENTERS = {"壬": 345, "子": 0, "癸": 15, "丑": 30, "艮": 45,
                    "寅": 60, "甲": 75, "卯": 90, "乙": 105, "辰": 120,
                    "巽": 135, "巳": 150, "丙": 165, "午": 180, "丁": 195,
                    "未": 210, "坤": 225, "申": 240, "庚": 255, "酉": 270,
                    "辛": 285, "戌": 300, "乾": 315, "亥": 330}


def mountain_of_degree(deg):
    """罗盘度数 -> (山, 中心度, 偏差)。偏差>4.5°为兼向（骑线3°内须替卦）。"""
    deg = deg % 360
    best, off = None, 999.0
    for m, c in MOUNTAIN_CENTERS.items():
        d = abs((deg - c + 180) % 360 - 180)
        if d < off:
            best, off = m, d
    return best, MOUNTAIN_CENTERS[best], round(off, 1)


def opposite_mountain(m):
    return mountain_of_degree(MOUNTAIN_CENTERS[m] + 180)[0]

DIR_TO_GUA = {"北": "坎", "东北": "艮", "东": "震", "东南": "巽", "南": "离",
              "西南": "坤", "西": "兑", "西北": "乾"}
# 24山 -> 所属宫卦（按三山序：地元/天元/人元）
MOUNTAINS_24 = {
    "壬": ("坎", "地元", "阳"), "子": ("坎", "天元", "阴"), "癸": ("坎", "人元", "阴"),
    "丑": ("艮", "地元", "阴"), "艮": ("艮", "天元", "阳"), "寅": ("艮", "人元", "阳"),
    "甲": ("震", "地元", "阳"), "卯": ("震", "天元", "阴"), "乙": ("震", "人元", "阴"),
    "辰": ("巽", "地元", "阴"), "巽": ("巽", "天元", "阳"), "巳": ("巽", "人元", "阳"),
    "丙": ("离", "地元", "阳"), "午": ("离", "天元", "阴"), "丁": ("离", "人元", "阴"),
    "未": ("坤", "地元", "阴"), "坤": ("坤", "天元", "阳"), "申": ("坤", "人元", "阳"),
    "庚": ("兑", "地元", "阳"), "酉": ("兑", "天元", "阴"), "辛": ("兑", "人元", "阴"),
    "戌": ("乾", "地元", "阴"), "乾": ("乾", "天元", "阳"), "亥": ("乾", "人元", "阳"),
}


def parse_sitting(text):
    """解析坐向口述 -> (坐山24山, 向山24山, 卦级)。

    支持：'坐北朝南'、'坐子向午'、'朝南'、'大门朝东'、'坐子山午向'、
    '坐子山午向兼壬丙'（兼向）、'坐0度朝180度'/'罗盘352°'（度数精确到24山，
    偏差>4.5°自动标兼向）。
    """
    t = re.sub(r"\s+", "", text or "")
    if not t:
        return None
    seat = facing = None
    # 罗盘度数：'坐X度朝Y度' / '坐向X°'（仅向）/ 'X度山Y度向'
    m = re.search(r"坐(\d{1,3}(?:\.\d+)?)[度°].{0,4}?(?:朝|向)(\d{1,3}(?:\.\d+)?)[度°]", t)
    if m:
        sd, fd = float(m.group(1)), float(m.group(2))
        sm, sc, soff = mountain_of_degree(sd)
        fm, fc, foff = mountain_of_degree(fd)
        out = {"seat": sm, "facing": fm, "level": "mountain",
               "seat_deg": sd, "facing_deg": fd,
               "seat_off": soff, "facing_off": foff}
        jians = []
        if soff > 4.5:
            jians.append(f"坐山偏{soff}°（兼向）")
        if foff > 4.5:
            jians.append(f"向山偏{foff}°（兼向）")
        if jians:
            out["jian"] = "；".join(jians) + "，宜用替卦盘参考"
        return out
    m = re.search(r"(?:大门|门)?(?:朝|向)(\d{1,3}(?:\.\d+)?)[度°]", t)
    if m and "坐" not in t:
        fd = float(m.group(1))
        fm, fc, foff = mountain_of_degree(fd)
        sm = opposite_mountain(fm)
        out = {"seat": sm, "facing": fm, "level": "mountain",
               "facing_deg": fd, "facing_off": foff}
        if foff > 4.5:
            out["jian"] = f"向山偏{foff}°（兼向），宜用替卦盘参考"
        return out
    # 24山（可带兼向：坐X山Y向兼Z）
    m = re.search(r"坐([甲乙丙丁戊己庚辛壬癸子丑寅卯辰巳午未申酉戌亥乾坤艮巽])山?向?([甲乙丙丁戊己庚辛壬癸子丑寅卯辰巳午未申酉戌亥乾坤艮巽])向?(?:兼([甲乙丙丁戊己庚辛壬癸子丑寅卯辰巳午未申酉戌亥乾坤艮巽]{1,2}))?", t)
    if m:
        seat, facing = m.group(1), m.group(2)
        if seat in MOUNTAINS_24 and facing in MOUNTAINS_24:
            out = {"seat": seat, "facing": facing, "level": "mountain"}
            if m.group(3):
                out["jian"] = f"兼{m.group(3)}（骑线兼向，宜用替卦盘参考）"
            return out
    m = re.search(r"坐([东北西南东南西北]{1,2}|[东南西北])朝([东北西南东南西北]{1,2}|[东南西北])", t)
    if m:
        s, f = m.group(1), m.group(2)
        if s in DIR_TO_GUA and f in DIR_TO_GUA:
            seat, facing = DIR_TO_GUA[s], DIR_TO_GUA[f]
            return {"seat": seat, "facing": facing, "level": "gua"}
    m = re.search(r"(?:大门|门)?(?:朝|向)([东北西南东南西北]{1,2}|[东南西北])", t)
    if m:
        f = m.group(1)
        inv = {"北": "南", "南": "北", "东": "西", "西": "东",
               "东北": "西南", "西南": "东北", "东南": "西北", "西北": "东南"}
        if f in inv:
            return {"seat": DIR_TO_GUA[inv[f]], "facing": DIR_TO_GUA[f],
                    "level": "gua"}
    m = re.search(r"坐([东北西南东南西北]{1,2}|[东南西北])(?:山|向|$)", t)
    if m and m.group(1) in DIR_TO_GUA:
        s = m.group(1)
        inv = {v: k for k, v in DIR_TO_GUA.items()}
        return {"seat": DIR_TO_GUA[s], "facing": DIR_TO_GUA[inv[s]],
                "level": "gua"}
    return None


# ---------------------------------------------------------------- 玄空飞星

PALACE_PATH = ["乾", "兑", "艮", "离", "坎", "坤", "震", "巽"]  # 中宫后顺飞序


def _fly(start_num, forward):
    """从 start_num 入中，沿 PALACE_PATH 飞泊，返回 {宫: 数}（不含中）。"""
    out = {}
    for i, p in enumerate(PALACE_PATH):
        out[p] = (start_num + (i + 1 if forward else -(i + 1)) - 1) % 9 + 1
    return out


def xuankong_chart(seat, facing, period=9):
    """九运下卦飞星盘。seat/facing 为24山字符。

    返回 {center:{yun}, palaces:{宫:{mountains, yun, mountain_star, water_star}}}
    与判读（旺山旺向/上山下水/双星会坐/会向）。
    """
    yun_pan = {"center": period, **_fly(period, True)}
    seat_info, face_info = MOUNTAINS_24[seat], MOUNTAINS_24[facing]
    # 山星：坐宫运盘数入中，按坐山元龙阴阳（5入中按坐山自身）
    ms_num = yun_pan[seat_info[0]]
    ms_forward = seat_info[2] == "阳"
    m_star = {"center": ms_num, **_fly(ms_num, ms_forward if ms_num != 5
                                       else seat_info[2] == "阳")}
    # 向星：向宫运盘数入中，按向山元龙阴阳
    ws_num = yun_pan[face_info[0]]
    w_star = {"center": ws_num, **_fly(ws_num, face_info[2] == "阳"
                                       if ws_num != 5 else face_info[2] == "阳")}
    palaces = {}
    for g in RING:
        palaces[g] = {"yun": yun_pan[g], "mountain": m_star[g],
                      "water": w_star[g]}
    # 判读（按当运旺星所到之宫）
    seat_g, face_g = seat_info[0], face_info[0]
    shan_seat = m_star[seat_g] == period       # 山星旺到坐（旺丁）
    shui_face = w_star[face_g] == period       # 向星旺到向（旺财）
    shan_face = m_star[face_g] == period       # 山星下水
    shui_seat = w_star[seat_g] == period       # 向星上山
    if shan_seat and shui_face:
        verdict = "旺山旺向（传统认为坐向之气俱旺、格局相宜）"
    elif shan_face and shui_seat:
        verdict = "上山下水（传统认为坐向之气相背，布局宜谨慎参考）"
    elif shan_face and shui_face:
        verdict = "双星会向（传统说法为资财之气到向，明堂宜开阔整洁）"
    elif shan_seat and shui_seat:
        verdict = "双星会坐（传统说法为健康之气到坐，后方宜实宜静）"
    else:
        verdict = "平局（生旺之气不在山向，以年飞星为参考）"
    return {"period": period, "yun_center": period, "palaces": palaces,
            "seat": seat, "facing": facing, "seat_gua": seat_g,
            "facing_gua": face_g, "verdict": verdict,
            "m_center": ms_num, "w_center": ws_num}


PERIOD_OF_2024 = 9  # 2024-2043 九运


def current_period(year=None):
    import datetime as _d
    y = year or _d.datetime.now().year
    # 下元甲子 1864 为一运首年，每运 20 年，九运循环（通式，任意年均正确）
    return ((y - 1864) // 20) % 9 + 1


# ---------------------------------------------------------------- 替卦（兼向）

# 《青囊奥语》挨星口诀：甲癸申贪狼(1)、坤壬乙巨门(2)、子卯未禄存(3)、
# 戌乾巳文曲(4)、辰巽亥武曲(6)、艮丙辛破军(7)、寅庚丁左辅(8)、午酉丑右弼(9)
TI_XING = {"甲": 1, "癸": 1, "申": 1, "坤": 2, "壬": 2, "乙": 2,
           "子": 3, "卯": 3, "未": 3, "戌": 4, "乾": 4, "巳": 4,
           "辰": 6, "巽": 6, "亥": 6, "艮": 7, "丙": 7, "辛": 7,
           "寅": 8, "庚": 8, "丁": 8, "午": 9, "酉": 9, "丑": 9}


def xuankong_chart_tigua(seat, facing, period=9):
    """替卦（兼向）飞星盘：山向星入中数按挨星表替换后顺逆飞。

    用于骑线兼向（每山两侧3°内或口述『兼X』）。属参考盘，与下卦盘并参。
    """
    base = xuankong_chart(seat, facing, period)
    seat_info, face_info = MOUNTAINS_24[seat], MOUNTAINS_24[facing]
    yun_pan = {"center": period, **_fly(period, True)}
    ms_num = TI_XING[seat]
    m_star = {"center": ms_num, **_fly(ms_num, seat_info[2] == "阳")}
    ws_num = TI_XING[facing]
    w_star = {"center": ws_num, **_fly(ws_num, face_info[2] == "阳")}
    palaces = {}
    for g in RING:
        palaces[g] = {"yun": yun_pan[g], "mountain": m_star[g],
                      "water": w_star[g]}
    seat_g, face_g = seat_info[0], face_info[0]
    shan_seat = m_star[seat_g] == period
    shui_face = w_star[face_g] == period
    if shan_seat and shui_face:
        verdict = "旺山旺向（替卦）"
    elif m_star[face_g] == period and w_star[seat_g] == period:
        verdict = "上山下水（替卦）"
    elif m_star[face_g] == period and shui_face:
        verdict = "双星会向（替卦）"
    elif shan_seat and w_star[seat_g] == period:
        verdict = "双星会坐（替卦）"
    else:
        verdict = "平局（替卦）"
    return {**base, "palaces": palaces, "verdict": verdict,
            "m_center": ms_num, "w_center": ws_num, "tigua": True,
            "note": "替卦盘（挨星诀起星），骑线兼向参考用，与下卦盘并参"}


# ---------------------------------------------------------------- 流年飞星

def _digit_root(n):
    while n > 9:
        n = sum(int(c) for c in str(n))
    return n


def annual_star(year):
    """流年紫白入中星：11减年份数字根（2026=一白，2025=二黑，2024=三碧）。"""
    s = 11 - _digit_root(year)
    return s - 9 if s > 9 else s


def annual_fly(year):
    """流年飞星布宫：{宫: 星}（含中宫键 'center'）。"""
    star = annual_star(year)
    return {"center": star, **_fly(star, True)}


ZHI_DIR = {"子": "北", "丑": "东北偏北", "寅": "东北偏东", "卯": "东",
           "辰": "东南偏东", "巳": "东南偏南", "午": "南", "未": "西南偏南",
           "申": "西南偏西", "酉": "西", "戌": "西北偏西", "亥": "西北偏北"}


def year_overlay(year=None):
    """流年风水叠加：年星、五黄方、二黑方、太岁方、岁破方。"""
    import datetime as _d
    y = year or _d.datetime.now().year
    fly = annual_fly(y)
    inv = {v: k for k, v in fly.items()}
    wuhuang = inv.get(5)          # 五黄所到之宫
    erhei = inv.get(2)            # 二黑病符所到之宫
    tai_sui_zhi = (y - 4) % 12
    sui_po = (tai_sui_zhi + 6) % 12
    return {"year": y, "star": fly["center"],
            "wuhuang_dir": GUA_DIR.get(wuhuang, "中宫"),
            "erhei_dir": GUA_DIR.get(erhei, "中宫"),
            "tai_sui_dir": ZHI_DIR[ZHI[tai_sui_zhi]],
            "sui_po_dir": ZHI_DIR[ZHI[sui_po]],
            "fly": fly,
            "tips": [
                f"{y}年{fly['center']}白入中：五黄到{GUA_DIR.get(wuhuang, '中')}方"
                f"（民俗说法宜静，不建议动土装修）",
                f"二黑到{GUA_DIR.get(erhei, '中')}方（传统健康位，卧室在此宜多通风采光）",
                f"太岁在{ZHI_DIR[ZHI[tai_sui_zhi]]}方、岁破在{ZHI_DIR[ZHI[sui_po]]}方"
                f"（民俗说法：太岁方不宜大兴土木，岁破方以静为宜）",
            ]}


# ---------------------------------------------------------------- 磁偏角

def mag_decline_hint(lon):
    """中国境内磁偏角粗估（度，负=西偏）；±2°级参考，建议手机真北校准。"""
    if 73 <= lon <= 135:
        return round(3 - 0.4 * (lon - 87.6), 1)
    return None


# ---------------------------------------------------------------- 综合分析

# level 为传统评级的中性化表述：上选/次选/平稳/慎用/避用（文化参考口径）
LAYOUT_RULES = {
    "生气": "门/书桌/沙发主位传统上宜在此方（文化参考）",
    "天医": "主卧/床头/餐厅传统上宜在此方（文化参考）",
    "延年": "主卧/婚床传统上宜在此方，利于家庭和睦（文化参考）",
    "伏位": "神位/保险柜/常坐位传统上宜在此方（文化参考）",
    "绝命": "厕所/储物间传统上可在此方；门/床/灶宜避开（文化参考）",
    "五鬼": "厕所传统上可在此方；书桌/卧室宜避开（文化参考）",
    "六煞": "厕所/玄关柜可在此方；主卧宜避开（文化参考）",
    "祸害": "储物/杂物可放此方；儿童房/床头宜避开（文化参考）",
}


def house_report(chart, sitting_text, city_name=None):
    """风水综合：命卦 + 宅卦大游年 + 命宅相配（吉方重合度数值化）+
    玄空九运盘（兼向自动加替卦参考盘）+ 流年飞星叠加。"""
    mg = ming_gua(0, chart.gender, chart=chart)
    sit = parse_sitting(sitting_text)
    if sit is None:
        raise ValueError("无法解析房屋坐向，请按『坐X朝Y』或『坐X山Y向』描述")
    dyn = dayou_nian(sit["seat"] if sit["level"] == "gua"
                     else MOUNTAINS_24[sit["seat"]][0])
    seat_gua = sit["seat"] if sit["level"] == "gua" else MOUNTAINS_24[sit["seat"]][0]
    house_group = "东四宅" if seat_gua in EAST_FOUR_GUA else "西四宅"
    matched = (mg["group"] == "东四命") == (house_group == "东四宅")

    good = [g for g, v in dyn.items() if v["level"] in ("上选", "次选", "平稳")]
    bad = [g for g, v in dyn.items() if v["level"] in ("慎用", "避用")]

    # 命宅相配数值化：命卦个人参考方位 与 宅参考方位 的重合度
    personal_dyn = dayou_nian(mg["name"])
    personal_good = {g for g, v in personal_dyn.items()
                     if v["level"] in ("上选", "次选", "平稳")}
    overlap = sorted(personal_good & set(good), key=RING.index)
    if matched:
        match_score = min(95, 80 + 4 * len(overlap))
        match = "命宅相配（传统认为坐向相宜）"
    else:
        match_score = min(72, 45 + 5 * len(overlap))
        match = "命宅不配（传统建议优先采用命卦参考方位布置）"
    match_detail = (f"命卦{mg['name']}参考方位（{'、'.join(GUA_DIR[g] for g in sorted(personal_good, key=RING.index))}）"
                    f"与宅参考方位重合 {len(overlap)} 方"
                    + (f"（{'、'.join(GUA_DIR[g] for g in overlap)}），"
                       "重合方作门/床/书桌为传统推荐" if overlap else "，传统建议优先用命卦参考方位布局"))
    tips = []
    for g in good:
        tips.append(f"【{GUA_DIR[g]}·{dyn[g]['name']}】{LAYOUT_RULES[dyn[g]['name']]}")
    for g in bad:
        tips.append(f"【{GUA_DIR[g]}·{dyn[g]['name']}】{LAYOUT_RULES[dyn[g]['name']]}")

    # 玄空盘（坐向到24山级才有；卦级则用天元山替代并提示）
    xk = None
    if sit["level"] == "mountain":
        xk = xuankong_chart(sit["seat"], sit["facing"],
                            current_period())
    else:
        # 卦级坐向 → 默认取该宫天元山起下卦盘
        tianyuan = {gg: m for m, (gg, yu, _yy) in MOUNTAINS_24.items()
                    if yu == "天元"}
        seat_m = tianyuan.get(seat_gua)
        face_m = tianyuan.get(sit["facing"])
        if seat_m and face_m:
            xk = xuankong_chart(seat_m, face_m, current_period())
            tips.append(f"坐向按卦级以天元山『{seat_m}山{face_m}向』起盘；"
                        f"精确判断请提供24山（如{seat_m}山{face_m}向）度数")

    city = find_city(city_name) if city_name else None
    decline = mag_decline_hint(city["lon"]) if city else None

    # 兼向 → 替卦参考盘
    tg = None
    if sit.get("jian") and sit["level"] == "mountain":
        tg = xuankong_chart_tigua(sit["seat"], sit["facing"], current_period())
        tips.append(f"骑线兼向：{sit['jian']}")

    # 流年飞星叠加（当年）
    yl = year_overlay()
    if xk:
        face_g = xk["facing_gua"]
        if yl["fly"].get(face_g) == 5:
            yl["tips"].append(f"本年五黄到向（{GUA_DIR[face_g]}方），"
                              f"旧说此方宜静，民俗上不在此向大动土木")
        if yl["fly"].get(xk["seat_gua"]) == 2:
            yl["tips"].append("本年二黑到坐山，久坐之位宜多通风采光（文化参考）")

    return {"ming_gua": mg, "sitting": sit, "house_group": house_group,
            "match": match, "match_score": match_score,
            "match_detail": match_detail,
            "personal_good": sorted(personal_good, key=RING.index),
            "dayou": dyn, "good_dirs": good, "bad_dirs": bad,
            "tips": tips, "xuankong": xk, "tigua": tg,
            "annual": yl, "mag_decline": decline,
            "period": current_period()}
