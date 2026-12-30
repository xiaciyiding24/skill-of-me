# -*- coding: utf-8 -*-
"""分析层：排盘注释 + 旺衰评分 + 格局判定 + 用神喜忌（扶抑·调候·通关）。

评分模型透明可解释：每一步结论都携带规则命中列表（推理链）。
调候用神表取自《穷通宝鉴》（栏江网）通行本 120 条。
"""
from collections import Counter

try:
    from . import elements as E
    from .calendar_cn import GAN, ZHI, GAN_WUXING, ZHI_WUXING
except ImportError:
    import elements as E  # type: ignore
    from calendar_cn import GAN, ZHI, GAN_WUXING, ZHI_WUXING  # type: ignore

# ---------------------------------------------------------------- 调候表
# 《穷通宝鉴》120条：日干 -> [子,丑,寅,卯,辰,巳,午,未,申,酉,戌,亥] 用神干串
TIAO_HOU = {
    "甲": ["丁庚丙", "丁庚", "丙癸", "庚丙丁戊己", "庚丁壬", "癸庚丁",
           "癸庚丁", "癸庚丁", "庚丁壬", "庚丁丙", "庚甲丁壬癸", "庚丁丙戊"],
    "乙": ["丙", "丙", "丙癸", "丙癸", "癸丙戊", "癸", "癸丙", "癸丙",
           "丙癸己", "癸丙丁", "癸辛", "丙戊"],
    "丙": ["壬戊己", "壬甲", "壬庚", "壬己", "壬甲", "壬癸庚", "壬庚",
           "壬庚", "壬戊", "壬癸", "甲壬", "甲戊庚壬"],
    "丁": ["甲庚", "甲庚", "甲庚", "庚甲", "甲庚", "甲庚", "壬庚癸",
           "甲壬庚", "甲庚丙戊", "甲庚丙戊", "甲庚戊", "甲庚"],
    "戊": ["丙甲", "丙甲", "丙甲癸", "丙甲癸", "甲丙癸", "甲丙癸", "壬甲丙",
           "癸丙甲", "丙癸甲", "丙癸", "甲丙癸", "甲丙"],
    "己": ["丙甲戊", "丙甲戊", "丙庚甲", "甲癸丙", "丙癸甲", "癸丙", "癸丙",
           "癸丙", "丙癸", "丙癸", "甲丙癸", "丙甲戊"],
    "庚": ["丁甲丙", "丙丁甲", "戊甲壬丙丁", "丁甲庚丙", "甲丁壬癸",
           "壬戊丙丁", "壬癸", "丁甲", "丁甲", "丁甲丙", "甲壬", "丁丙"],
    "辛": ["丙戊壬", "丙壬戊己", "己壬庚", "壬甲", "壬甲", "壬甲癸", "壬己癸",
           "壬庚甲", "壬甲戊", "壬甲", "壬甲", "壬"],
    "壬": ["戊丙", "丙丁甲", "庚丙戊", "戊辛庚", "甲庚", "壬辛庚癸", "癸庚辛",
           "辛甲", "戊丁", "甲庚", "甲丙", "戊丙庚"],
    "癸": ["丙辛", "丙丁", "辛丙", "庚辛", "丙", "辛", "庚辛壬癸", "庚辛壬癸",
           "丁", "辛丙", "辛甲壬癸", "庚辛戊丁"],
}


def tiao_hou_for(day_gan, month_zhi):
    """返回 (用神干串, 首位五行)。"""
    s = TIAO_HOU[GAN[day_gan]][month_zhi]
    first_wx = GAN_WUXING[GAN.index(s[0])] if s else None
    return s, first_wx


# ---------------------------------------------------------------- 排盘注释

PILLAR_ROLES = ["年柱", "月柱", "日柱", "时柱"]
PILLAR_DOMAIN = ["祖上/早年(1-16)", "父母/事业宫(17-32)", "自身/配偶宫(33-48)",
                 "子女/晚运(49-)"]


def annotate(chart):
    """全盘注释：藏干/十神/纳音/长生/神煞/空亡/五行/刑冲合害。"""
    dm = chart.day_gan
    cols = []
    for i, p in enumerate(chart.pillars):
        cols.append({
            "role": PILLAR_ROLES[i],
            "domain": PILLAR_DOMAIN[i],
            "stem": GAN[p.gan], "branch": ZHI[p.zhi],
            "stem_wx": GAN_WUXING[p.gan], "branch_wx": ZHI_WUXING[p.zhi],
            "canggan": [GAN[g] for g in E.ZHI_CANGGAN[p.zhi]],
            "shi_shen_stem": (E.ten_god(dm, p.gan) if i != 2 else "日主"),
            "canggan_shishen": [E.ten_god(dm, g) for g in E.ZHI_CANGGAN[p.zhi]],
        })
    # 各柱干支的六十甲子序（用于纳音）
    def gz_seq(g, z):
        for k in range(60):
            if k % 10 == g and k % 12 == z:
                return k
        return None

    ann = {
        "day_master": GAN[dm], "day_master_wx": GAN_WUXING[dm],
        "day_master_yy": E.YIN_YANG[dm],
        "columns": cols,
        "na_yin": [E.na_yin(gz_seq(p.gan, p.zhi)) for p in chart.pillars],
        "chang_sheng": [E.chang_sheng(dm, p.zhi) for p in chart.pillars],
        "branches": [p.zhi for p in chart.pillars],
        "stems": [p.gan for p in chart.pillars],
    }
    ann["shi_shen_branch_zhu"] = [E.ten_god(dm, E.ZHI_CANGGAN[p.zhi][0])
                                  for p in chart.pillars]

    # 五行统计（含藏干，藏干半计）
    wx = Counter()
    for p in chart.pillars:
        wx[GAN_WUXING[p.gan]] += 1
        wx[ZHI_WUXING[p.zhi]] += 1
    ann["wx_count_raw"] = dict(wx)
    ann["wx_party"] = party_counts(chart, ann)

    # 刑冲合害会（地支）
    brs = ann["branches"]
    rels = []
    for i in range(4):
        for j in range(i + 1, 4):
            for r in E.zhi_relation(brs[i], brs[j]):
                rels.append(f"{ZHI[brs[i]]}{ZHI[brs[j]]}{r}"
                            f"（{PILLAR_ROLES[i][:2]}-{PILLAR_ROLES[j][:2]}）")
    trio = E.zhi_sanxing(brs)
    if trio:
        rels.append("".join(ZHI[t] for t in trio) + "三刑")
    sanhe = E.zhi_sanhe(brs)
    if sanhe:
        rels.append(sanhe[1] + f"三合{sanhe[0]}局")
    sanhui = E.zhi_sanhui(brs)
    if sanhui:
        rels.append(f"三会{sanhui}局")
    for i in range(4):
        for j in range(i + 1, 4):
            for r in E.gan_relation(chart.pillars[i].gan, chart.pillars[j].gan):
                rels.append(f"{GAN[chart.pillars[i].gan]}{GAN[chart.pillars[j].gan]}"
                            f"{r}（{PILLAR_ROLES[i][:2]}-{PILLAR_ROLES[j][:2]}）")
    ann["interactions"] = rels

    # 神煞
    ann["shen_sha"] = shen_sha(chart, ann)
    # 寒暖燥湿（调候急迫度标记，供推演/大白话用）
    ann["climate"] = detect_climate(chart, ann)
    return ann


# 寒暖燥湿：亥子丑月（冬）寒、巳午未月（夏）燥热，辰丑湿、未戌燥；
# 命中火土众而无水济曰燥，水金众而无火暖曰寒。
def detect_climate(chart, ann):
    mz = chart.pillars[1].zhi
    tags = []
    if mz in (11, 0, 1):
        tags.append("寒（冬生，调候以火为急）")
    elif mz in (5, 6, 7):
        tags.append("燥热（夏生，调候以水为急）")
    wx = ann["wx_count_raw"]
    huo = wx.get("火", 0)
    shui = wx.get("水", 0)
    if mz in (4, 1) and shui >= 2:
        tags.append("湿（水多土荡）")
    if mz in (7, 10) and huo >= 2:
        tags.append("燥（火炎土燥）")
    if huo == 0 and mz in (11, 0, 1):
        tags.append("寒而无火暖局（天月德/火岁运可解）")
    if shui == 0 and mz in (5, 6, 7):
        tags.append("燥而无水润局（水岁运为甘露）")
    return tags or ["中和（寒暖燥湿不偏）"]


def gz_index_seq(g, z):
    for k in range(60):
        if k % 10 == g and k % 12 == z:
            return k
    return None


def party_counts(chart, ann):
    """同党(印+比劫) / 异党(食伤+财+官杀) 计数（天干全计、支本气全计）。"""
    dm = chart.day_gan
    same = diff = 0
    for p in chart.pillars:
        for g in [p.gan]:
            if E.ten_god(dm, g) in ("比肩", "劫财", "偏印", "正印"):
                same += 1
            else:
                diff += 1
        bg = E.ZHI_CANGGAN[p.zhi][0]
        if E.ten_god(dm, bg) in ("比肩", "劫财", "偏印", "正印"):
            same += 1
        else:
            diff += 1
    return {"same": same, "diff": diff}


def shen_sha(chart, ann):
    """神煞集（以日主/年支/日支查，附查法说明）。"""
    dm = chart.day_gan
    st = [p.gan for p in chart.pillars]
    brs = ann["branches"]
    year_zhi = brs[0]
    day_zhi = brs[2]
    found = {}

    def hit(name, queries, z):
        """按指定支序记录神煞命中（避免循环变量遮蔽）。"""
        at = [ZHI[b] for b in brs if b == z]
        if at:
            found[name] = {"query": queries, "at": at, "has": True}

    # 天乙贵人（以日干为主，年干参）
    for gname, g in (("日干", dm), ("年干", st[0])):
        for z in E.TIAN_YI.get(g, ()):
            hit("天乙贵人", [f"{gname}{GAN[g]}见{ZHI[z]}"], z)
    # 以日支/年支查三合系神煞
    for base_name, base in (("日支", day_zhi), ("年支", year_zhi)):
        grp = E._sanhe_group(base)
        for sha, tbl in E.SHENSHA_TABLES.items():
            z = tbl[grp]
            if z in brs:
                found.setdefault(sha, {"query": [], "at": [], "has": False})
                found[sha]["query"].append(f"{base_name}{ZHI[base]}（{grp}局）见{ZHI[z]}")
                found[sha]["at"].append(ZHI[z])
                found[sha]["has"] = True
    # 禄神
    hit("禄神", [f"日干{GAN[dm]}禄在{ZHI[E.LU_SHEN[dm]]}"], E.LU_SHEN[dm])
    # 羊刃（阳干）
    if dm % 2 == 0 and dm in E.YANG_REN:
        hit("羊刃", [f"阳干{GAN[dm]}刃在{ZHI[E.YANG_REN[dm]]}"], E.YANG_REN[dm])
    # 文昌
    hit("文昌", [f"日干{GAN[dm]}文昌在{ZHI[E.WEN_CHANG[dm]]}"], E.WEN_CHANG[dm])
    # 红鸾天喜
    hit("红鸾", [f"生年{ZHI[year_zhi]}红鸾在{ZHI[E.hong_luan(year_zhi)]}"],
        E.hong_luan(year_zhi))
    hit("天喜", [f"生年{ZHI[year_zhi]}天喜在{ZHI[E.tian_xi(year_zhi)]}"],
        E.tian_xi(year_zhi))
    # 孤辰寡宿
    g_, gua_ = E.gu_gua(year_zhi)
    hit("孤辰", [f"生年{ZHI[year_zhi]}孤辰在{ZHI[g_]}"], g_)
    hit("寡宿", [f"生年{ZHI[year_zhi]}寡宿在{ZHI[gua_]}"], gua_)
    # 魁罡/阴差阳错/十恶大败（日柱）
    day_name = chart.gz_names[2]
    if day_name in E.KUI_GANG:
        found["魁罡"] = {"query": [f"日柱{day_name}为魁罡"], "at": ["日柱"], "has": True}
    if day_name in E.YIN_CHA_YANG_CUO:
        found["阴差阳错"] = {"query": [f"日柱{day_name}"], "at": ["日柱"], "has": True}
    if day_name in E.SHI_E_DA_BAI:
        found["十恶大败"] = {"query": [f"日柱{day_name}"], "at": ["日柱"], "has": True}
    # 金舆
    hit("金舆", [f"日干{GAN[dm]}金舆在{ZHI[E.JIN_YU[dm]]}"], E.JIN_YU[dm])
    # 天德/月德（以月支查；传统视为低谷缓和之星）
    mz = brs[1]
    td_kind, td_val = E.TIAN_DE[mz]
    if td_kind == "干":
        if td_val in st:
            found["天德"] = {"query": [f"月支{ZHI[mz]}天德在{GAN[td_val]}(干)"],
                             "at": [GAN[td_val] + "干"], "has": True}
    else:
        hit("天德", [f"月支{ZHI[mz]}天德在{ZHI[td_val]}(支)"], td_val)
    yd = E.YUE_DE[mz]
    if yd in st:
        found["月德"] = {"query": [f"月支{ZHI[mz]}月德在{GAN[yd]}(干)"],
                         "at": [GAN[yd] + "干"], "has": True}
    # 空亡（以日柱查）
    k1, k2 = E.xunkong(gz_index_seq(chart.day_gan, day_zhi))
    at = [ZHI[z] for z in brs if z in (k1, k2)]
    found["空亡"] = {"query": [f"日柱旬空{ZHI[k1]}{ZHI[k2]}"],
                   "at": at, "has": bool(at)}
    return {k: v for k, v in found.items() if v["has"]}


# ---------------------------------------------------------------- 旺衰评分

SAME_GODS = ("比肩", "劫财", "偏印", "正印")


def assess_strength(chart, ann):
    """旺衰评分（满分≈94）。返回 {score,label,same_party,diff_party,reasons}。"""
    dm = chart.day_gan
    me_wx = GAN_WUXING[dm]
    reasons = []
    score = 0

    # 1) 月令（40分档）
    mz = chart.pillars[1].zhi
    cang = E.ZHI_CANGGAN[mz]
    got_month = None
    for w, g in zip((40, 18, 8), cang):
        if E.ten_god(dm, g) in SAME_GODS:
            got_month = (w, GAN[g], ZHI[mz])
            break
    if got_month:
        score += got_month[0]
        reasons.append(f"得令：月支{ZHI[mz]}藏{got_month[1]}为{E.ten_god(dm, GAN.index(got_month[1]))}"
                       f"（+{got_month[0]}分）")
    else:
        reasons.append(f"失令：月支{ZHI[mz]}（{ZHI_WUXING[mz]}）非印比之根（+0分）")

    # 2) 通根（年/日/时支，24分档）
    root = 0
    for role_idx, p in enumerate((0, 2, 3)):
        z = chart.pillars[p].zhi
        for w, g in zip((8, 4, 2), E.ZHI_CANGGAN[z]):
            if E.ten_god(dm, g) in SAME_GODS:
                root += w
                reasons.append(f"通根：{PILLAR_ROLES[p]}支{ZHI[z]}藏{GAN[g]}"
                               f"为印比{'' if w == 8 else '（' + ('中气' if w == 4 else '余气') + '）'}"
                               f"（+{w}分）")
                break
    score += root

    # 3) 党众（天干，24分档）
    for p in (0, 1, 3):
        g = chart.pillars[p].gan
        god = E.ten_god(dm, g)
        if god in ("比肩", "劫财"):
            score += 6
            reasons.append(f"党众：{PILLAR_ROLES[p]}干{GAN[g]}为{god}（+6分）")
        elif god in ("偏印", "正印"):
            score += 5
            reasons.append(f"党众：{PILLAR_ROLES[p]}干{GAN[g]}为{god}（+5分）")

    # 4) 合会（12分档）
    wxs = ann.get("interactions", [])
    sanhe = E.zhi_sanhe(ann["branches"])
    if sanhe and sanhe[0] == me_wx:
        score += 12
        reasons.append(f"会局：地支{sanhe[1]}三合成{me_wx}局帮身（+12分）")
    elif sanhe and GAN_WUXING[dm] and E.sheng(sanhe[0], me_wx):
        score += 10
        reasons.append(f"会局：{sanhe[1]}三合成{sanhe[0]}局生身（+10分）")
    sanhui = E.zhi_sanhui(ann["branches"])
    if sanhui == me_wx:
        score += 12
        reasons.append(f"会方：地支三会{me_wx}方助身（+12分）")

    # 评分带
    if score >= 62:
        label = "身强"
    elif score >= 52:
        label = "偏强"
    elif score >= 46:
        label = "中和"
    elif score >= 38:
        label = "偏弱"
    else:
        label = "身弱"
    reasons.append(f"合计 {score} 分 → {label}（强≥62，偏强52-61，中和46-51，"
                   f"偏弱38-45，弱<38）")
    pc = party_counts(chart, ann)
    return {"score": score, "label": label, "reasons": reasons,
            "same_party": pc["same"], "diff_party": pc["diff"]}


# ---------------------------------------------------------------- 格局

PATTERN_BY_GOD = {
    "正官": "正官格", "七杀": "七杀格", "正印": "正印格", "偏印": "偏印格",
    "正财": "正财格", "偏财": "偏财格", "食神": "食神格", "伤官": "伤官格",
}


def determine_pattern(chart, ann, strength):
    """格局：建禄/月刃 > 月令透干 > 月令本气。从格另判。"""
    dm = chart.day_gan
    mz = chart.pillars[1].zhi
    note = []
    # 建禄/月刃
    if E.LU_SHEN[dm] == mz:
        note.append("月支为日主临官禄位")
        name = "建禄格"
    elif dm % 2 == 0 and E.YANG_REN.get(dm) == mz:
        note.append("月支为阳干日主之刃")
        name = "月刃格（阳刃）"
    else:
        transparent = None
        for w, g in zip((3, 2, 1), E.ZHI_CANGGAN[mz]):
            if any(chart.pillars[i].gan == g for i in (0, 1, 3)):
                transparent = g
                note.append(f"月支{ZHI[mz]}藏{GAN[g]}透出于天干")
                break
        if transparent is None:
            g = E.ZHI_CANGGAN[mz][0]
            note.append(f"月令本气取格（{GAN[g]}不透，以本气论）")
        else:
            g = transparent
        god = E.ten_god(dm, g)
        name = PATTERN_BY_GOD.get(god, god + "格")
    # 十神组合断语（格局成败参考，《子平真诠》顺用逆用）
    gods = set()
    for p in chart.pillars:
        gods.add(E.ten_god(dm, p.gan))
        gods.add(E.ten_god(dm, E.ZHI_CANGGAN[p.zhi][0]))
    strong = strength["score"] >= 52
    if {"正财", "正官"} <= gods or {"偏财", "正官"} <= gods:
        if strong:
            note.append("财官双美：财生官、官护财，身强能任，主富贵双全")
    if "伤官" in gods and ("正印" in gods or "偏印" in gods):
        note.append("伤官配印：锋芒有学识收束，反成贵格（忌财星坏印）")
    if "食神" in gods and "七杀" in gods:
        note.append("食神制杀：以才华驾驭压力权威，武贵/专业成名之象")
    if ("正官" in gods or "七杀" in gods) and \
            ("正印" in gods or "偏印" in gods):
        note.append("官（杀）印相生：权责化为学识靠山，利公职文书")
    # 从格（保守）
    special = None
    pc = strength
    if strength["score"] >= 80 and strength["same_party"] >= 6:
        special = "疑似从强格（印比成势，四柱无比劫受制之嫌，宜两看）"
    elif strength["score"] <= 20 and strength["diff_party"] >= 6:
        special = "疑似从弱格（日主无依，弃命从势，宜两看）"
    return {"name": name, "notes": note, "special": special}


# ---------------------------------------------------------------- 用神

def element_of_god(god):
    """十神 -> 五行类别（相对日主）。"""
    m = {"比肩": "同", "劫财": "同", "偏印": "印", "正印": "印",
         "食神": "食伤", "伤官": "食伤", "偏财": "财", "正财": "财",
         "七杀": "官杀", "正官": "官杀"}
    return m[god]


def determine_yongshen(chart, ann, strength, pattern):
    """用神喜忌：扶抑为主 + 调候（《穷通宝鉴》）+ 通关。喜忌以五行给出。"""
    dm = chart.day_gan
    me_wx = GAN_WUXING[dm]
    reasons = []
    label = strength["label"]

    th_str, th_wx = tiao_hou_for(dm, chart.pillars[1].zhi)

    if "从强" in (pattern["special"] or ""):
        favor, unfavor = [me_wx, E.WX_ORDER[(E.WX_ORDER.index(me_wx) - 1) % 5]], \
                         [w for w in E.WX_ORDER if w not in
                          (me_wx, E.WX_ORDER[(E.WX_ORDER.index(me_wx) - 1) % 5])]
        reasons.append("从强格：顺其印比之势，喜印比，忌克泄耗")
        use = me_wx
    elif "从弱" in (pattern["special"] or ""):
        favor = [w for w in E.WX_ORDER if w != me_wx]
        sheng_wo = E.WX_ORDER[(E.WX_ORDER.index(me_wx) - 1) % 5]
        unfavor = [me_wx, sheng_wo]
        reasons.append("从弱格：弃命从势，喜财官食伤，忌印比扶身")
        use = favor[0]
    elif label in ("身强", "偏强"):
        # 喜克泄耗：官杀/食伤/财。取盘中异党最旺者为用神
        cnt = Counter()
        for p in chart.pillars:
            bg = E.ZHI_CANGGAN[p.zhi][0]
            for g in [p.gan, bg]:
                god = E.ten_god(dm, g)
                if god not in SAME_GODS:
                    cnt[GAN_WUXING[g]] += 1
        cand = [w for w in E.WX_ORDER if w != me_wx]
        cand.sort(key=lambda w: -cnt[w])
        use = cand[0]
        # 喜神链：用神所生（食伤生财/财生官），但不得与印比重叠
        sheng_use = E.WX_ORDER[(E.WX_ORDER.index(use) + 1) % 5]
        sheng_wo = E.WX_ORDER[(E.WX_ORDER.index(me_wx) - 1) % 5]
        favor = [use] + ([sheng_use] if sheng_use != me_wx and sheng_use != sheng_wo
                         else [])
        unfavor = [me_wx, sheng_wo]
        reasons.append(f"身强（{strength['score']}分）：宜克泄耗，取盘中最旺异党『{use}』为用神；"
                       + (f"{sheng_use}为用神所生，亦喜" if len(favor) > 1 else "余星皆为闲神"))
        reasons.append(f"忌神：比劫{me_wx}与枭印{sheng_wo}再助身")
    elif label in ("身弱", "偏弱"):
        # 喜印比；用神取盘中有根的印或比
        yin_wx = E.WX_ORDER[(E.WX_ORDER.index(me_wx) - 1) % 5]
        cnt = Counter()
        for p in chart.pillars:
            bg = E.ZHI_CANGGAN[p.zhi][0]
            for g in [p.gan, bg]:
                if GAN_WUXING[g] in (me_wx, yin_wx):
                    cnt[GAN_WUXING[g]] += 1
        use = me_wx if cnt[me_wx] >= cnt[yin_wx] else yin_wx
        favor = [use] + ([yin_wx] if use == me_wx else [me_wx])
        unfavor = [E.WX_ORDER[(E.WX_ORDER.index(me_wx) + 2) % 5],   # 官杀
                   E.WX_ORDER[(E.WX_ORDER.index(me_wx) + 3) % 5]]   # 财
        reasons.append(f"身弱（{strength['score']}分）：宜生扶，取『{use}』为用神，"
                       f"{favor[1]}为喜")
        reasons.append(f"忌神：官杀{unfavor[0]}克身、财星{unfavor[1]}耗身")
    else:  # 中和
        use = th_wx
        favor = [th_wx]
        sheng_wo = E.WX_ORDER[(E.WX_ORDER.index(me_wx) - 1) % 5]
        unfavor = [me_wx if th_wx != me_wx else sheng_wo]
        reasons.append(f"中和之命：以调候为急（《穷通宝鉴》{GAN[dm]}日{ZHI[chart.pillars[1].zhi]}"
                       f"月取『{th_str}』）")

    # 调候注记
    if use and th_wx and use != th_wx:
        reasons.append(f"调候参酌：《穷通宝鉴》{GAN[dm]}日{ZHI[chart.pillars[1].zhi]}月"
                       f"首取『{th_str[0]}』（{th_wx}），与扶抑结论并用，行运逢之为吉")
    elif use == th_wx:
        reasons.append(f"扶抑与调候同气（《穷通宝鉴》取『{th_str}』），用神愈明")

    return {"use": use, "favor": favor, "unfavor": unfavor,
            "tiao_hou": th_str, "tiao_first": th_wx, "reasons": reasons}


def analyze(chart):
    """分析主入口：注释 + 旺衰 + 格局 + 用神。"""
    ann = annotate(chart)
    strength = assess_strength(chart, ann)
    pattern = determine_pattern(chart, ann, strength)
    yongshen = determine_yongshen(chart, ann, strength, pattern)
    ann["strength"] = strength
    ann["pattern"] = pattern
    ann["yongshen"] = yongshen
    return ann
