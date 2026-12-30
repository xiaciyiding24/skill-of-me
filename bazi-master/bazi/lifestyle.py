# -*- coding: utf-8 -*-
"""生活方式层：五行穿搭/饰品参考 + 生肖关系分析（含多人组合）+ 民俗提示 + 居住方位参考。

规则均为传统民俗通行法（六合三合六冲刑害破 + 五行生克类象 + 河图数 +
八宅个人吉凶方 + 大地方位），完全确定性、表驱动。所有输出属民俗文化参考。
"""
import math
import datetime as _dt

try:
    from . import elements as E
    from . import fengshui as FS
    from . import fortune as F
    from . import dayun as D
    from .calendar_cn import ZHI, ZHI_WUXING
    from .cities import find_city
except ImportError:
    import elements as E  # type: ignore
    import fengshui as FS  # type: ignore
    import fortune as F  # type: ignore
    import dayun as D  # type: ignore
    from calendar_cn import ZHI, ZHI_WUXING  # type: ignore
    from cities import find_city  # type: ignore

ZODIAC = ["鼠", "牛", "虎", "兔", "龙", "蛇", "马", "羊", "猴", "鸡", "狗", "猪"]
ZODIAC_TO_ZHI = {name: i for i, name in enumerate(ZODIAC)}

# ---------------------------------------------------------------- 服装

WX_CLOTHING = {
    "木": {"colors": "绿色、青色、草木色系", "materials": "棉、麻、竹纤维等天然织物",
           "style": "条纹、植物印花，剪裁流畅直筒"},
    "火": {"colors": "红色、紫色、橘粉色系", "materials": "丝质、绸缎、亮面面料",
           "style": "几何暖色图案，剪裁利落有型"},
    "土": {"colors": "黄色、咖啡、米棕大地色系", "materials": "呢料、羊毛、帆布",
           "style": "格纹、大地色块，剪裁沉稳宽松"},
    "金": {"colors": "白色、金银、浅灰金属色系", "materials": "挺括精纺，金属配件点缀",
           "style": "简约剪裁，线条利落"},
    "水": {"colors": "黑色、蓝色、藏青色系", "materials": "针织、丝绒等垂坠面料",
           "style": "波点、流线渐变图案，剪裁柔和"},
}


def clothing_report(chart, ann):
    """五行穿搭：主色（用神）+ 辅色（喜神）+ 避色（忌神）。"""
    y = ann["yongshen"]
    use, favor, unfavor = y["use"], y["favor"], y["unfavor"]
    main = WX_CLOTHING[use]
    aux = [WX_CLOTHING[w] for w in favor if w != use and w in WX_CLOTHING]
    return {
        "main": {"wx": use, **main},
        "aux": [{"wx": w, **WX_CLOTHING[w]} for w in favor
                if w != use and w in WX_CLOTHING],
        "avoid": [{"wx": w, "colors": E.WX_COLOR[w]} for w in unfavor],
        "tips": [
            f"日常主调用神『{use}』色系（{main['colors']}），材质宜{main['materials']}",
            "重要场合（谈判/面试/约会）以主色+辅色搭配，全身大面积色块不超过三种",
            "忌神色系（" + "、".join(E.WX_COLOR[w] for w in unfavor) +
            "）不宜作主色调，小面积点缀无妨",
        ],
    }


# ---------------------------------------------------------------- 饰品

WX_ACCESSORY = {
    "木": {"items": "绿檀/竹节手串、绿幽灵、橄榄石、孔雀石",
           "note": "木质饰品忌长期泡水（水多木漂），忌与大量金属硬物混戴（金克木）"},
    "火": {"items": "朱砂、南红玛瑙、石榴石、红纹石",
           "note": "忌高温暴晒久存（朱砂忌火烤），洗澡温泉建议摘下"},
    "土": {"items": "和田玉、黄水晶、黄玉、陶瓷珠",
           "note": "玉石忌磕碰，碎裂后民俗上不再贴身佩戴"},
    "金": {"items": "金、银、铂金首饰，白水晶",
           "note": "忌与汗液化学品长期接触失色；五行忌金者不宜贴身常戴"},
    "水": {"items": "珍珠、黑曜石、海蓝宝、青金石",
           "note": "珍珠忌水化学品久泡（表面易蚀），黑曜石民俗上多戴右腕排浊"},
}


def accessory_report(chart, ann):
    """五行饰品：宜戴（用神+喜神）+ 忌戴材质（忌神）+ 生肖造型禁忌。"""
    y = ann["yongshen"]
    use, favor, unfavor = y["use"], y["favor"], y["unfavor"]
    year_zhi = chart.pillars[0].zhi
    wear = [{"wx": use, **WX_ACCESSORY[use]}] + [
        {"wx": w, **WX_ACCESSORY[w]} for w in favor
        if w != use and w in WX_ACCESSORY]
    # 生肖造型禁忌：与年支六冲/相刑/相害的动物造型（含自刑支的本命造型）
    taboo_animals = []
    if year_zhi in E.ZI_XING:
        taboo_animals.append(f"{ZODIAC[year_zhi]}（自刑，本命造型亦不宜贴身）")
    for z in range(12):
        if z == year_zhi:
            continue
        rels = E.zhi_relation(year_zhi, z)
        if E.LIU_CHONG(year_zhi, z):
            taboo_animals.append(f"{ZODIAC[z]}（六冲）")
        elif "相刑" in rels or "自刑" in rels:
            taboo_animals.append(f"{ZODIAC[z]}（相刑）")
        elif "相害" in rels:
            taboo_animals.append(f"{ZODIAC[z]}（相害）")
    return {
        "wear": wear,
        "avoid_material": [{"wx": w, **WX_ACCESSORY[w]} for w in unfavor
                           if w in WX_ACCESSORY],
        "taboo_animals": taboo_animals,
        "tips": [
            "民俗戴法『左进右出』：招纳类（纳福招财）戴左腕，排浊类（黑曜石等）戴右腕",
            "同件饰品贴身长期佩戴即有类象之效，贵精不贵多，一两件为宜",
            f"生肖造型挂件避忌：{'、'.join(taboo_animals) if taboo_animals else '无'}"
            "（与本命属相冲刑害的动物造型不宜贴身）",
        ],
    }


# ---------------------------------------------------------------- 属相配对

TRIOS = [(8, 0, 4), (11, 3, 7), (2, 6, 10), (5, 9, 1)]   # 申子辰 亥卯未 寅午戌 巳酉丑
LIUHE_PAIRS = [(0, 1), (2, 11), (3, 10), (4, 9), (5, 8), (6, 7)]


def _in_same_trio(a, b):
    return any(a in t and b in t for t in TRIOS)


def pair_relations(a, b):
    """两属相（支序）关系全列表 + 计分。六合+4 三合+3 相生+1 比和+0.5
    同属相0（自刑支-1.5） 相克-1 相破-1 相害-2 相刑-2.5 六冲-4。"""
    rels = []
    score = 0.0
    lo, hi = min(a, b), max(a, b)
    if a == b:
        if a in E.ZI_XING:
            rels.append("自刑")
            score -= 1.5
        else:
            rels.append("同属相（伏吟比和）")
    if (lo, hi) in LIUHE_PAIRS:
        rels.append("六合")
        score += 4
    if _in_same_trio(a, b) and a != b:
        rels.append("三合")
        score += 3
    if E.LIU_CHONG(a, b):
        rels.append("六冲")
        score -= 4
    if (lo, hi) in [(0, 3)]:
        rels.append("相刑（子卯刑）")
        score -= 2.5
    for t in E.XING_SAN:
        if a in t and b in t and a != b:
            rels.append("三刑（" + "".join(ZODIAC[x] for x in t) + "）")
            score -= 2.5
    if (lo, hi) in [(x, y) for x, y in E.HAI]:
        rels.append("相害")
        score -= 2
    if (lo, hi) in [(x, y) for x, y in E.PO]:
        rels.append("相破")
        score -= 1
    wa, wb = ZHI_WUXING[a], ZHI_WUXING[b]
    if a != b:
        if E.sheng(wa, wb):
            rels.append(f"五行相生（{wa}生{wb}）")
            score += 1
        elif E.sheng(wb, wa):
            rels.append(f"五行相生（{wb}生{wa}）")
            score += 1
        elif E.ke(wa, wb):
            rels.append(f"五行相克（{wa}克{wb}）")
            score -= 1
        elif E.ke(wb, wa):
            rels.append(f"五行相克（{wb}克{wa}）")
            score -= 1
        elif wa == wb:
            rels.append("五行比和")
            score += 0.5
    return rels, round(score, 1)


def pair_rating(score):
    if score >= 3:
        return "上等（传统认为契合度高）"
    if score >= 1.5:
        return "中上（相合有益）"
    if score >= -1:
        return "中平（利弊并存）"
    if score >= -3.5:
        return "中下（多磨合）"
    return "下等（传统视为相冲，相处宜多沟通磨合）"


def pair_full(a, b):
    rels, score = pair_relations(a, b)
    return {"a": ZODIAC[a], "b": ZODIAC[b], "rels": rels,
            "score": score, "rating": pair_rating(score)}


def zodiac_for_user(chart):
    """以本人年支（生肖）为主、日支（配偶宫）为辅，给出十二属相宜忌全景。"""
    yz = chart.pillars[0].zhi
    dz = chart.pillars[2].zhi
    table = []
    for z in range(12):
        pf = pair_full(yz, z)
        table.append(pf)
    best = sorted(table, key=lambda x: -x["score"])
    top = [t for t in best if t["score"] >= 3]
    good = [t for t in best if 1.5 <= t["score"] < 3]
    worst = sorted([t for t in table if t["score"] <= -2], key=lambda x: x["score"])
    # 配偶宫（日支）六合/三合属相：婚缘加深
    spouse_best = []
    for z in range(12):
        if z == dz:
            continue
        lo, hi = min(dz, z), max(dz, z)
        if (lo, hi) in LIUHE_PAIRS or (_in_same_trio(dz, z)):
            spouse_best.append(ZODIAC[z])
    return {
        "self": ZODIAC[yz],
        "table": table,
        "top": top, "good": good, "worst": worst,
        "spouse_palace_best": spouse_best,
        "spouse_note": f"配偶宫在日支{ZHI[dz]}，与之六合/三合的属相"
                       f"（{'、'.join(spouse_best) if spouse_best else '无明显'}）婚缘更易深厚",
    }


def group_compat(zhi_list, with_user_zhi=None):
    """多属相同处（家人/合伙人/团队）和合度：两两配对 + 完整三合局检测。"""
    zs = list(zhi_list) + ([with_user_zhi] if with_user_zhi is not None else [])
    members = [ZODIAC[z] for z in zs]
    pairs = []
    total = 0.0
    for i in range(len(zs)):
        for j in range(i + 1, len(zs)):
            pf = pair_full(zs[i], zs[j])
            total += pf["score"]
            pairs.append(pf)
    avg = round(total / len(pairs), 1) if pairs else 0.0
    trios_found = []
    s = set(zs)
    for t in TRIOS:
        if set(t) <= s:
            trios_found.append("".join(ZODIAC[x] for x in t) + "三合局")
    clashes = [p for p in pairs if "六冲" in p["rels"]]
    xings = [p for p in pairs if any("刑" in r for r in p["rels"])]
    if avg >= 2 or (trios_found and avg >= 0.5):
        rating = "上等和合（同心聚力）"
    elif avg >= 0:
        rating = "中平（可处，多沟通）"
    else:
        rating = "欠和（易生龃龉，事项宜书面明确）"
    return {"members": members, "avg": avg, "rating": rating, "pairs": pairs,
            "trios": trios_found, "clashes": clashes, "xings": xings}


TRIO_NAMES = ["、".join(ZODIAC[x] for x in t) for t in TRIOS]


# ---------------------------------------------------------------- 禁忌清单

def taboos(chart, ann, years_ahead=12):
    """禁忌项目汇总（颜色/数字/方位/属相/行业/太岁/脏腑），民俗参考口径。"""
    y = ann["yongshen"]
    unfavor = y["unfavor"]
    year_zhi = chart.pillars[0].zhi
    clash_zhi = (year_zhi + 6) % 12
    # 太岁年：值太岁（本命年）/冲太岁
    tai_sui = []
    now_y = _dt.datetime.now().year
    for yy in range(now_y, now_y + years_ahead):
        lz = D.liunian_gz(yy) % 12
        if lz == year_zhi:
            tai_sui.append({"year": yy, "kind": "值太岁（本命年）",
                            "text": "民俗视本命年为宜稳妥之年：重要变动多考量、"
                                    "行程安排多留余量，穿红带红为通行民俗（文化习俗）"})
        elif lz == clash_zhi:
            tai_sui.append({"year": yy, "kind": "冲太岁",
                            "text": "民俗说法为变动之年：岗位/居所/感情多变动，"
                                    "重大决策多听劝、宜缓不宜急（文化习俗）"})
    items = [
        {"kind": "颜色", "text": "忌神色系（" + "、".join(E.WX_COLOR[w] for w in unfavor)
         + "）不宜作日常主色调与大额消费色（如车身、装修主色）"},
        {"kind": "数字", "text": "忌神河图数（" + "、".join(E.WX_NUMBER[w] for w in unfavor)
         + "）民俗上少用于车牌尾号、楼层门牌的主动选择（已选则不必挂心）"},
        {"kind": "方位", "text": "忌神方向（" + "、".join(d for w in unfavor
                                              for d in WX_TO_DIRS[w])
         + "）不宜作长期定居/发展的首选方位；短途出行无碍"},
        {"kind": "属相", "text": f"与生肖{ZODIAC[year_zhi]}六冲的{ZODIAC[clash_zhi]}、"
         f"相害相刑属相（见属相配对表）在婚配合伙上宜多考察磨合，日常交往无碍"},
        {"kind": "行业", "text": "忌神行业（" + "；".join(E.WX_INDUSTRY[w] for w in unfavor)
         + "）作为主业则多辛劳，就业其内可借喜神色系/方位调和"},
        {"kind": "脏腑", "text": "五行偏枯，注意" + "与".join(E.WX_ZANGFU[w] for w in unfavor)
         + "的养护，规律作息、按时体检（就医优先）"},
    ]
    return {"items": items, "tai_sui": tai_sui,
            "note": "禁忌为民俗参考口径，取『知而不过惧』：能避则避，已犯不必挂心，"
                    "心存正念、行在正道为上。"}


# ---------------------------------------------------------------- 居住方位

WX_TO_DIRS = {"木": ["东", "东南"], "火": ["南"], "金": ["西", "西北"],
              "水": ["北"], "土": ["中", "西南", "东北"]}
DIRS8 = ["北", "东北", "东", "东南", "南", "西南", "西", "西北"]

CITY_BY_DIR = {
    "东": ["上海", "杭州", "南京", "苏州", "宁波", "青岛"],
    "东南": ["福州", "厦门", "台北"],
    "南": ["广州", "深圳", "佛山", "东莞", "珠海", "长沙", "南宁", "海口",
           "三亚", "香港", "澳门"],
    "西": ["西安", "兰州", "银川"],
    "西北": ["乌鲁木齐", "西宁"],
    "北": ["北京", "天津", "石家庄", "太原", "呼和浩特", "哈尔滨", "沈阳",
           "大连"],
    "中": ["郑州", "武汉", "合肥", "南昌"],
    "西南": ["成都", "重庆", "昆明", "贵阳"],
    "东北": ["长春", "哈尔滨", "大连"],
}


def bearing_deg(lat1, lon1, lat2, lon2):
    """两点地理方位角（正北为0°顺时针）。"""
    p1, l1, p2, l2 = map(math.radians, [lat1, lon1, lat2, lon2])
    y = math.sin(l2 - l1) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(l2 - l1)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def dir_of_bearing(deg):
    """方位角 → 八方中文名（45°扇区）。"""
    return DIRS8[int((deg + 22.5) // 45) % 8]


def personal_dirs(chart):
    """命卦个人参考方位（东四命宜：北东南东南；西四命宜：西北西南东北西）。"""
    mg = FS.ming_gua(0, chart.gender, chart=chart)
    east = mg["group"] == "东四命"
    good = ["北", "东", "东南", "南"] if east else ["西北", "西南", "东北", "西"]
    bad = ["西北", "西南", "东北", "西"] if east else ["北", "东", "东南", "南"]
    return {"gua": mg, "good": good, "bad": bad}


def residence_report(chart, ann, base_city=None, target_city=None):
    """居住方位推算：用神方位 + 命卦吉方 + 目标城市实测方位角 + 推荐城市。"""
    y = ann["yongshen"]
    favor_wx = [y["use"]] + [w for w in y["favor"] if w != y["use"]]
    favor_dirs = []
    for w in favor_wx:
        for d in WX_TO_DIRS[w]:
            if d not in favor_dirs:
                favor_dirs.append(d)
    avoid_dirs = []
    for w in y["unfavor"]:
        for d in WX_TO_DIRS[w]:
            if d not in avoid_dirs and d not in favor_dirs:
                avoid_dirs.append(d)
    pd = personal_dirs(chart)

    base = find_city(base_city) if base_city else chart.city
    target_info = None
    if target_city:
        tgt = find_city(target_city)
        if tgt and base:
            deg = bearing_deg(base["lat"], base["lon"], tgt["lat"], tgt["lon"])
            d = dir_of_bearing(deg)
            elem_dirs = [dd for w in favor_wx for dd in WX_TO_DIRS[w] if dd != "中"]
            if d in elem_dirs or d in pd["good"]:
                verdict = "宜选方位（在用神/命卦参考方位之内，传统视为适宜定居发展）"
            elif d in avoid_dirs or d in pd["bad"]:
                verdict = "慎选方位（落传统慎用方位，定居宜再斟酌；短住无碍）"
            else:
                verdict = "中平（不冲不旺，可行）"
            target_info = {"name": tgt["name"], "bearing": round(deg, 1),
                           "dir": d, "verdict": verdict}

    rec_cities = {}
    for d in favor_dirs:
        if d in CITY_BY_DIR:
            rec_cities[d] = CITY_BY_DIR[d]
    tips = [
        f"用神『{y['use']}』对应的" + "、".join(favor_dirs) +
        f"方为传统参考方位：求学求职置业可作方位参考（以出生地或长期居地为原点看方向）",
        "室内方位同参：床头书桌传统上宜安排在命卦参考方位（" + "、".join(pd["good"]) + "）（文化参考）",
    ]
    if target_info:
        tips.append(f"实测：{target_info['name']}在{base['name']}的{target_info['dir']}方"
                    f"（方位角{target_info['bearing']}°）——{target_info['verdict']}")
    if avoid_dirs:
        tips.append("慎选方位（" + "、".join(avoid_dirs) + "）传统上不作长期定居首选（文化参考）")
    return {"favor_dirs": favor_dirs, "avoid_dirs": avoid_dirs,
            "personal": pd, "base": base["name"] if base else None,
            "target": target_info, "rec_cities": rec_cities, "tips": tips}
