# -*- coding: utf-8 -*-
"""推演层：流年×大运×命局 三方作用 → 财运/事业/婚姻/子女/健康 分域评分。

评分带规则命中列表（推理链），完全确定性（同八字同流年输出恒定）。
基数55，逐条规则加减（流月振幅减半），夹逼至 5-95；
分档 ≥80顺畅 65-79较顺 45-64平稳 30-44起伏 <30低迷
——分档为传统模型的相对走势描述，不构成吉凶判定。
"""
import datetime as _dt
from collections import Counter

try:
    from . import calendar_cn as C
    from . import elements as E
    from . import dayun as D
    from .calendar_cn import GAN, ZHI, GAN_WUXING, ZHI_WUXING
except ImportError:
    import calendar_cn as C  # type: ignore
    import elements as E  # type: ignore
    import dayun as D  # type: ignore
    from calendar_cn import GAN, ZHI, GAN_WUXING, ZHI_WUXING  # type: ignore

DOMAINS = ["wealth", "career", "marriage", "children", "health"]
DOMAIN_NAMES = {"wealth": "财运", "career": "事业运", "marriage": "婚姻运",
                "children": "子女运", "health": "健康提示"}

LABEL_BANDS = [(80, "顺畅"), (65, "较顺"), (45, "平稳"), (30, "起伏"),
               (0, "低迷")]


def band(score):
    for th, name in LABEL_BANDS:
        if score >= th:
            return name
    return "低迷"


def stars(score):
    return max(1, min(5, (score + 19) // 20))


def spouse_star_gods(gender):
    """配偶星十神：男看财，女看官。"""
    return ("正财", "偏财") if gender == "male" else ("正官", "七杀")


def children_star_gods(gender):
    """子女星十神：女看食伤，男看官杀。"""
    return ("食神", "伤官") if gender == "female" else ("七杀", "正官")


def _gz60(g, z):
    return (6 * g - 5 * z) % 60


def _now_year():
    return _dt.datetime.now().year


# ---------------------------------------------------------------- 单柱评分

def score_period(chart, ann, gan, zhi, run=None, monthly=False):
    """对一柱干支（流年或流月）分域评分，附推理链。"""
    dm = chart.day_gan
    favor = ann["yongshen"]["favor"]
    unfavor = ann["yongshen"]["unfavor"]
    use = ann["yongshen"]["use"]
    brs = ann["branches"]
    day_zhi, month_zhi = brs[2], brs[1]
    year_zhi, hour_zhi = brs[0], brs[3]
    yy_god = E.ten_god(dm, gan)
    yz_god = E.ten_god(dm, E.ZHI_CANGGAN[zhi][0])
    yy_wx, yz_wx = GAN_WUXING[gan], ZHI_WUXING[zhi]
    k = 0.5 if monthly else 1.0
    scores = {d: 55.0 for d in DOMAINS}
    reasons = {d: [] for d in DOMAINS}
    markers = []

    def add(domain, delta, text):
        scores[domain] += delta * k
        tag = "（流月力度减半）" if monthly else ""
        reasons[domain].append(f"{text}（{delta:+d}{tag}）")

    # —— 用神/忌神到位 ——
    for part, wx in (("干", yy_wx), ("支", yz_wx)):
        if wx == use:
            for d in ("wealth", "career", "health"):
                add(d, 7, f"流年{part}『{wx}』为用神到位")
        elif wx in unfavor:
            for d in ("wealth", "career", "health"):
                add(d, -7, f"流年{part}『{wx}』为忌神入命")

    sp_star = spouse_star_gods(chart.gender)
    ch_star = children_star_gods(chart.gender)

    # —— 财运 ——
    if yy_god in ("正财", "偏财"):
        star_wx = yy_wx
        where = "干"
    elif yz_god in ("正财", "偏财"):
        star_wx = yz_wx
        where = "支"
    else:
        star_wx = None
    if star_wx:
        if star_wx in favor:
            add("wealth", 24, f"财星透现（流年{where}『{star_wx}』为财，且财为喜用）")
        elif star_wx in unfavor:
            add("wealth", -16, f"财星现而属忌（流年{where}见财，防因财受累）")
        else:
            add("wealth", 8, "财星显现，财务活动增多")
    if yy_god in ("食神", "伤官") and yy_wx in favor:
        add("wealth", 13, "食伤生财，凭技艺口才进财")
    if yy_god in ("比肩", "劫财"):
        add("wealth", -14, f"比劫透干（{GAN[gan]}），注意分财夺利、借贷纠纷")
        markers.append("比劫夺财（传统术语：竞争分财）：忌大额出借，合伙账目要清")
    # 财库逢冲（辰戌丑未为四库，冲则开库，大进大出）
    for bz in (month_zhi, day_zhi):
        if E.LIU_CHONG(zhi, bz) and (zhi in (4, 10, 1, 7) or bz in (4, 10, 1, 7)):
            add("wealth", 6, f"流年{ZHI[zhi]}冲命局{ZHI[bz]}，库逢冲，钱财大进大出")
            break

    # —— 事业 ——
    off_wx = None
    if yy_god in ("正官", "七杀"):
        off_wx, off_pos, off_god = yy_wx, "干", yy_god
    elif yz_god in ("正官", "七杀"):
        off_wx, off_pos, off_god = yz_wx, "支", yz_god
    if off_wx:
        if off_wx in favor:
            add("career", 22, f"{off_god}为用到位（流年{off_pos}），事业晋升、名分可得")
        elif off_wx in unfavor:
            add("career", -18, f"{off_god}为忌攻身，注意职场压力与是非纠纷")
        else:
            add("career", 6, "官星显现，责任加重")
    if yy_god in ("偏印", "正印") and yy_wx in favor:
        add("career", 14, "印星为用，贵人提携、文书学位之喜")
    if yy_god == "伤官":
        has_guan = any(E.ten_god(dm, g) == "正官"
                       for g in [p.gan for p in chart.pillars])
        if has_guan:
            add("career", -13, "伤官见官，防与上司规则冲突、合同纠纷")
        else:
            add("career", 6, "伤官吐秀，创意表现之年")

    # —— 婚姻 ——
    rels = E.zhi_relation(zhi, day_zhi)
    banhe = E.zhi_banhe(zhi, day_zhi)
    for r in rels:
        if r == "六合":
            add("marriage", 14, f"流年支{ZHI[zhi]}六合配偶宫（日支{ZHI[day_zhi]}）")
        elif r == "六冲":
            add("marriage", -16, f"流年支{ZHI[zhi]}冲配偶宫，聚少离多或口角增多")
        elif r in ("相刑", "相害"):
            add("marriage", -9, f"流年支与配偶宫{r}，感情需用心经营")
    if banhe:
        add("marriage", 10, f"流年支{ZHI[zhi]}与配偶宫半合（{banhe}局）")
    sp_hit = None
    if yy_god in sp_star:
        sp_hit = ("干", yy_god, yy_wx)
    elif yz_god in sp_star:
        sp_hit = ("支", yz_god, yz_wx)
    if sp_hit:
        if sp_hit[2] in favor:
            add("marriage", 16, f"配偶星（{sp_hit[1]}）透现且为喜用，姻缘机会大增")
        else:
            add("marriage", -5, "配偶星现而属忌，感情上有消耗")
    if zhi == E.hong_luan(year_zhi):
        add("marriage", 12, "逢红鸾（民俗婚恋信号），感情之事易有进展")
        markers.append("红鸾年（民俗信号）：婚恋之事易有进展")
    if zhi == E.tian_xi(year_zhi):
        add("marriage", 12, "逢天喜（民俗喜庆信号），喜事类事项活跃")
        markers.append("天喜年（民俗信号）：添丁嫁娶类事项易应")
    for bname, b in (("年支", year_zhi), ("日支", day_zhi)):
        if E.SHENSHA_TABLES["桃花"][E._sanhe_group(b)] == zhi:
            if getattr(chart, "married", False):
                add("marriage", -4, f"流年桃花（以{bname}查），人缘旺，已婚防烂桃花")
            else:
                add("marriage", 8, f"流年桃花（以{bname}查），异性缘人缘两旺")
            break

    # —— 子女 ——
    ch_hit = None
    if yy_god in ch_star:
        ch_hit = ("干", yy_god, yy_wx)
    elif yz_god in ch_star:
        ch_hit = ("支", yz_god, yz_wx)
    if ch_hit:
        star_kind = "食伤" if chart.gender == "female" else "官杀"
        if ch_hit[2] in favor:
            add("children", 18, f"子女星（{star_kind}）引动且为喜用，"
                f"{'添丁有望' if chart.gender == 'female' else '子女有喜'}")
        else:
            add("children", -6, "子女星现而受制，为子女操心")
    for r in E.zhi_relation(zhi, hour_zhi):
        if r == "六合":
            add("children", 10, f"流年支合入子女宫（时支{ZHI[hour_zhi]}）")
        elif r == "六冲":
            add("children", -12, f"流年支冲子女宫，子女事多变")

    # —— 健康（提示性质，就医优先） ——
    if yy_wx in unfavor and yz_wx in unfavor:
        add("health", -10, f"流年干支皆忌（{yy_wx}{yz_wx}），注意"
            f"{E.WX_ZANGFU[yy_wx]}与{E.WX_ZANGFU[yz_wx]}的养护")
    yr_zhi = E.YANG_REN.get(dm) if dm % 2 == 0 else None
    if yr_zhi is not None and E.LIU_CHONG(zhi, yr_zhi):
        add("health", -9, "流年冲羊刃（传统提示）：留意外伤规避与行车安全")
    for trio in E.XING_SAN:
        if E.LIU_CHONG(zhi, day_zhi) and zhi in trio:
            add("health", -5, "流年入三刑之位又冲动日支，注意劳逸与情绪")

    # —— 与大运的作用 ——
    if run is not None:
        rg, rz = run["gan"], run["zhi"]
        if rg == gan and rz == zhi:
            markers.append("岁运并临：大运与流年干支相同，大事之年，宜静不宜动")
        if E.gan_relation(gan, rg) and E.LIU_CHONG(zhi, rz):
            markers.append("岁运天克地冲：环境剧变，重大抉择需谨慎")
        if E.gan_he_pair(gan, rg) and \
                (min(zhi, rz), max(zhi, rz)) in E.LIU_HE:
            markers.append("岁运天合地合（鸳鸯合）：流年与大运交合，内外和顺，"
                           "宜把握机缘")
            add("career", 6, "岁运鸳鸯合，机缘会合、贵人来就")
            add("marriage", 6, "岁运鸳鸯合，感情人际两和顺")
        for r in E.zhi_relation(zhi, rz):
            if r == "六冲":
                add("career", -6, "流年冲大运支，运程转换动荡")
    if gan == chart.day_gan and zhi == day_zhi:
        markers.append("流年伏吟日柱：心中多事反复，宜守不宜进")
    if E.is_tian_ke_di_chong(gan, zhi, chart.day_gan, day_zhi):
        markers.append("流年反吟日柱（天克地冲）：人生节点之年，慎重大事")

    # —— 流年干与日主五合（财/官来就我） ——
    if E.gan_he_pair(gan, dm) is not None and gan != dm:
        god = E.ten_god(dm, gan)
        if chart.gender == "male" and god in ("正财", "偏财"):
            add("marriage", 10, f"流年干{GAN[gan]}（{god}）来合日主，财缘婚缘两动")
        elif chart.gender == "female" and god in ("正官", "七杀"):
            add("marriage", 10, f"流年干{GAN[gan]}（{god}）来合日主，夫星入命")
        if god in ("正财", "偏财"):
            add("wealth", 8, "财星合身，求财有主动上门之机")
        elif god in ("正官", "七杀"):
            add("career", 8, "官星合身，权责加身、名分可求")
        else:
            add("career", 3, "日主逢合，人缘牵引，宜借力行事")

    # —— 流年补三刑 / 补三合（命局已有两支，流年来齐） ——
    natal = set(brs)
    if zhi not in natal:
        for trio in E.XING_SAN:
            if zhi in trio and len(natal & set(trio)) == 2:
                tn = "".join(ZHI[t] for t in trio)
                add("health", -8, f"流年{ZHI[zhi]}凑齐{tn}三刑（传统术语），"
                    f"留意身体状况与出行安全")
                add("career", -6, "三刑会齐之年，注意合同与沟通细节")
                markers.append(f"{tn}三刑会齐（传统术语）：签约出行多留心、留意身体状况")
                break
        for _k, (a, b, c, wx) in E.SAN_HE.items():
            trio_set = {a, b, c}
            if zhi in trio_set and len(natal & trio_set) == 2:
                if wx in favor:
                    add("wealth", 8, f"流年{ZHI[zhi]}补全三合{wx}局（喜用），"
                        f"聚力成事、财源汇聚")
                    add("career", 6, "三合局成，团队合力、项目落地")
                elif wx in unfavor:
                    add("wealth", -8, f"流年{ZHI[zhi]}补全三合{wx}局（忌神），"
                        f"防牵绊耗财")
                    add("career", -5, "忌神成局，事项多牵绊")
                markers.append(f"流年补全三合{wx}局：聚力成局之年")
                break

    # —— 空亡修正：流年支临日柱旬空，走势虚应打折 ——
    k1, k2 = E.xunkong(_gz60(dm, day_zhi))
    if zhi in (k1, k2):
        for d in DOMAINS:
            if scores[d] != 55:
                scores[d] = 55 + (scores[d] - 55) * 0.6
        markers.append(f"流年{ZHI[zhi]}临日柱旬空（传统术语）：事多虚应、走势打折，"
                       f"落实宜缓、承诺留证")
        for d in DOMAINS:
            if reasons[d]:
                reasons[d].append("流年临空亡，本年虚多实少（力度×0.6）")

    # —— 天月德缓和（传统说法）：命带德星，低谷处视为缓冲 ——
    if "天德" in ann["shen_sha"] or "月德" in ann["shen_sha"]:
        for d in DOMAINS:
            if scores[d] < 45:
                scores[d] += 4
                reasons[d].append("命带天月德（传统术语），低谷处视为缓和（+4）")

    scores = {d: int(max(5, min(95, round(v)))) for d, v in scores.items()}
    total = int(sum(scores[d] for d in ("wealth", "career", "marriage",
                                        "children")) / 4)
    return {"scores": scores, "reasons": reasons, "markers": markers,
            "total": total, "label": band(total), "stars": stars(total),
            "yy_god": yy_god, "yz_god": yz_god, "gz": GAN[gan] + ZHI[zhi]}


# ---------------------------------------------------------------- 主题句

_THEME = {
    ("wealth", True): "财星得用，求财顺利", ("wealth", False): "财务谨慎，忌贪忌借",
    ("career", True): "事业有为，名位可期", ("career", False): "事业守成，蓄势待时",
    ("marriage", True): "情缘喜庆，家和事美", ("marriage", False): "感情需经营，多沟通包容",
    ("children", True): "子女宫喜动，后福可期", ("children", False): "为子女劳心，顺其自然",
}


def _theme(entry):
    doms = ("wealth", "career", "marriage", "children")
    top = max(doms, key=lambda d: entry["scores"][d])
    low = min(doms, key=lambda d: entry["scores"][d])
    txt = _THEME[(top, entry["scores"][top] >= 55)]
    if entry["markers"]:
        txt += "；" + entry["markers"][0].split("：")[0]
    return txt


def _run_at(runs, year):
    if not runs:
        return None
    if year < runs[0]["year"][0]:
        return None   # 尚未起运：无大运作用，不得误用末步大运
    for r in runs:
        if r["year"][0] <= year <= r["year"][1]:
            return r
    return runs[-1] if runs else None


def year_entry(chart, ann, year, runs, run=None):
    gz = D.liunian_gz(year)
    entry = score_period(chart, ann, gz % 10, gz % 12,
                         run=run or _run_at(runs, year))
    entry["year"] = year
    entry["age"] = year - chart.birth_local.year
    entry["theme"] = _theme(entry)
    return entry


# ---------------------------------------------------------------- 各档报告

def current_year_detail(chart, ann, runs, year=None):
    """当年：年度总评 + 12 流月细推。"""
    year = year or _now_year()
    y = year_entry(chart, ann, year, runs)
    months = []
    for m in D.liuyue_of(year):
        ms = score_period(chart, ann, m["gan"], m["zhi"],
                          run=_run_at(runs, year), monthly=True)
        ms["month"] = m["name"]
        ms["start"] = m["start"].strftime("%m-%d")
        months.append(ms)
    y["months"] = months
    return y


def range_report(chart, ann, which="10y", base_year=None):
    """3y / 10y / 20y 档。"""
    year0 = base_year or _now_year()
    runs = D.calc_dayun(chart)[1]
    n = {"3y": 3, "10y": 10, "20y": 20}[which]
    return [year_entry(chart, ann, year0 + i, runs) for i in range(n)]


def life_report(chart, ann):
    """一生：每步大运主题 + 关键节点 + 高光低谷。"""
    qy, runs = D.calc_dayun(chart)
    stages = []
    for r in runs:
        mid = min(max(_now_year(), r["year"][0] + 2), r["year"][1] - 2)
        e = year_entry(chart, ann, mid, runs, run=r)
        stages.append({**r, "score": e["total"], "label": band(e["total"]),
                       "stars": stars(e["total"]),
                       "dominant": max(("wealth", "career", "marriage",
                                        "children"),
                                       key=lambda d: e["scores"][d]),
                       "theme": e["theme"]})
    nodes = []
    for r in runs:
        nodes.append({"year": r["year"][0], "age": r["age"][0],
                      "kind": "换大运",
                      "text": f"进入{r['name']}大运（{r['shishen']}主事）"})
    mz = chart.pillars[1].zhi
    birth_year = chart.birth_local.year
    for y in range(birth_year + qy["years"], birth_year + qy["years"] + 100):
        lz = D.liunian_gz(y) % 12
        if E.LIU_CHONG(lz, mz):
            nodes.append({"year": y, "age": y - birth_year, "kind": "冲提纲",
                          "text": f"流年{D.liunian_name(y)}冲月支{ZHI[mz]}"
                                  f"（提纲被冲，环境变动大）"})
        for r in runs:
            if r["year"][0] <= y <= r["year"][1] and \
                    D.liunian_gz(y) == _gz60(r["gan"], r["zhi"]):
                nodes.append({"year": y, "age": y - birth_year,
                              "kind": "岁运并临",
                              "text": f"{D.liunian_name(y)}年与大运{r['name']}并临，大事之年"})
    nodes.sort(key=lambda x: x["year"])
    y0 = birth_year + qy["years"]
    y_now = _now_year()
    scores = [(y, year_entry(chart, ann, y, runs))
              for y in range(max(y0, y_now), max(y0, y_now) + 100)]
    highs = sorted(scores, key=lambda x: -x[1]["total"])[:5]
    lows = sorted(scores, key=lambda x: x[1]["total"])[:5]
    return {"qiyun": qy, "stages": stages, "nodes": nodes,
            "highs": highs, "lows": lows}


# ---------------------------------------------------------------- 应期

def key_years(chart, ann, kind="marriage", span=30, base_year=None):
    """应期清单（婚恋/添丁/迁动），按分域得分与标志筛选，附置信度。

    置信度口径：高=≥3个正面信号同年共振；中=2个；低=1个（仅标志年）。
    """
    year0 = base_year or _now_year()
    runs = D.calc_dayun(chart)[1]
    out = []
    for i in range(span):
        y = year0 + i
        e = year_entry(chart, ann, y, runs)
        dom = None
        if kind == "marriage":
            hit = e["scores"]["marriage"] >= 68
            why = e["reasons"]["marriage"][:2]
            dom = "marriage"
        elif kind == "children":
            hit = e["scores"]["children"] >= 70
            why = e["reasons"]["children"][:2]
            dom = "children"
        elif kind == "move":
            ym_zhi = D.liunian_gz(y) % 12
            ma_bits = []
            for b in (ann["branches"][0], ann["branches"][2]):
                grp = E._sanhe_group(b)
                ma = E.SHENSHA_TABLES["驿马"][grp]
                if ym_zhi == ma or E.LIU_CHONG(ym_zhi, ma):
                    ma_bits.append(f"流年{'值' if ym_zhi == ma else '冲'}驿马（{ZHI[ma]}）")
            hit = bool(ma_bits)
            why = ma_bits
        else:
            hit, why = False, []
        if hit:
            if dom:
                n_sig = sum(1 for r in e["reasons"][dom] if "（+" in r)
            else:
                n_sig = len(why)
            conf = "高" if n_sig >= 3 else ("中" if n_sig == 2 else "低")
            out.append({"year": y, "age": y - chart.birth_local.year,
                        "why": "；".join(why), "signals": n_sig,
                        "confidence": conf})
    return out[:8]


# ---------------------------------------------------------------- 建议汇总

def advice(chart, ann):
    y = ann["yongshen"]
    use = y["use"]
    year_zhi = ann["branches"][0]
    ty = E.TIAN_YI.get(chart.day_gan, ())
    lh = [b for pair in E.LIU_HE for b in pair
          if year_zhi in pair and b != year_zhi]
    return {
        "use_wx": use,
        "direction": E.WX_FANGWEI[use],
        "colors": E.WX_COLOR[use],
        "numbers": E.WX_NUMBER[use],
        "industries": E.WX_INDUSTRY[use],
        "organs": E.WX_ZANGFU[use],
        "guiren_zodiac": [ZHI[z] for z in ty],
        "liuhe_zodiac": [ZHI[b] for b in lh],
        "spouse_note": ("男命以财星为妻星，" if chart.gender == "male"
                        else "女命以官星为夫星，")
                       + "婚姻应期多在配偶星透干、流年合日支、红鸾天喜之年",
        "disclaimer": "本报告为传统四柱文化规则的确定性演绎，属传统文化研究参考，"
                      "不构成命运判定，也不构成医疗、投资、法律、婚姻等现实决策依据；"
                      "重大决策请结合现实信息自主判断，决定权始终在你自己。"
                      "身体不适请及时就医。",
    }
