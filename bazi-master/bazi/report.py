# -*- coding: utf-8 -*-
"""交付层：命理报告生成（Markdown + Word，docx 缺席时自动降级）。"""
import datetime as _dt
import re as _re
from pathlib import Path

try:
    from . import __version__ as _VER
except ImportError:  # 脚本模式（sys.path 指向 bazi/）
    _m = _re.search(r'__version__\s*=\s*"([^"]+)"',
                    (Path(__file__).resolve().parent
                     / "__init__.py").read_text(encoding="utf-8"))
    _VER = _m.group(1) if _m else ""

try:
    from . import calendar_cn as C
    from . import elements as E
    from . import dayun as D
    from . import fortune as F
    from . import fengshui as FS
    from . import lifestyle as LST
    from .calendar_cn import GAN, ZHI
except ImportError:
    import calendar_cn as C  # type: ignore
    import elements as E  # type: ignore
    import dayun as D  # type: ignore
    import fortune as F  # type: ignore
    import fengshui as FS  # type: ignore
    import lifestyle as LST  # type: ignore
    from calendar_cn import GAN, ZHI  # type: ignore


def _star_str(n):
    return "★" * n + "☆" * (5 - n)


def _fmt_shichen(zhi):
    a, b = P_HOUR_SLOT[zhi]
    return f"{C_12[zhi]}时({a:02d}:00-{b:02d}:00)"


C_12 = ["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"]
P_HOUR_SLOT = [(23, 1), (1, 3), (3, 5), (5, 7), (7, 9), (9, 11),
               (11, 13), (13, 15), (15, 17), (17, 19), (19, 21), (21, 23)]


def md_report(chart, ann, ranges=("year", "3y", "10y", "20y", "life"),
              fengshui_text=None, city_name=None, target_city=None,
              zodiac_check=None, plain=False, fuzzy=None):
    """生成完整 Markdown 报告。plain=True 追加大白话章节；fuzzy 传
    fuzzy_report 结果则追加模糊推演章节。"""
    try:
        from . import plain as PL
        from . import fuzzy as FU
    except ImportError:
        import plain as PL  # type: ignore
        import fuzzy as FU  # type: ignore
    ye_for_plain = None
    fr_obj = None
    L = []
    add = L.append
    gender_cn = "男命" if chart.gender == "male" else "女命"
    dm = ann["day_master"]
    add(f"# {chart.name or '来宾'} · 四柱文化研究参考报告")
    add("")
    add(f"> 生成时间：{_dt.datetime.now().strftime('%Y-%m-%d %H:%M')}｜"
        f"流派：子平法（真太阳时{'开' if chart.use_true_solar else '关'}，"
        f"{'子初换日' if chart.zishi == 'midnight' else '夜子时'}派）")
    add("")
    add("## 一、排盘总览")
    add("")
    lnr = chart.lunar
    leap_txt = "闰" if lnr[3] else ""
    add(f"- 公历：{chart.birth_local.strftime('%Y-%m-%d %H:%M')}　"
        f"农历：{lnr[0]}年{leap_txt}{lnr[1]}月{lnr[2]}日")
    add(f"- 出生地：{chart.city['name']}（东经{chart.city['lon']}°，"
        f"北纬{chart.city['lat']}°）")
    if chart.use_true_solar:
        n = chart.solar_note
        add(f"- 真太阳时：{chart.true_solar_dt.strftime('%Y-%m-%d %H:%M')}"
            f"（经度修正{n['lon_corr_min']:+}分，均时差{n['eot_min']:+}分，"
            f"合计{n['total_corr_min']:+}分）")
    add("")
    # 四柱表
    add("|  | 年柱 | 月柱 | 日柱 | 时柱 |")
    add("|---|---|---|---|---|")
    add("| **干支** | " + " | ".join(f"**{p}**" for p in chart.gz_names) + " |")
    ten_stems = [c["shi_shen_stem"] for c in ann["columns"]]
    add("| 十神 | " + " | ".join(ten_stems) + " |")
    canggan = ["、".join(c["canggan"]) for c in ann["columns"]]
    add("| 藏干 | " + " | ".join(canggan) + " |")
    cg_gods = ["、".join(c["canggan_shishen"]) for c in ann["columns"]]
    add("| 藏干十神 | " + " | ".join(cg_gods) + " |")
    add("| 纳音 | " + " | ".join(ann["na_yin"]) + " |")
    add("| 长生 | " + " | ".join(ann["chang_sheng"]) + " |")
    add("| 宫位 | " + " | ".join(c["domain"].split("(")[0]
                                for c in ann["columns"]) + " |")
    add("")
    if chart.warnings:
        add("> ⚠️ " + "；".join(chart.warnings))
        add("")
    add(f"**日主**：{dm}（{ann['day_master_wx']}，{ann['day_master_yy']}）　"
        f"**生肖**：{C_12[chart.pillars[0].zhi]}　"
        f"**五行分布**（干支+藏干）：{ann['wx_count_raw']}")
    if ann.get("climate"):
        add(f"**寒暖燥湿**：{'；'.join(ann['climate'])}")
    add("")
    adds = F.advice(chart, ann)
    add(f"**神煞**：" + "、".join(
        f"{k}({'、'.join(v['at'])})" for k, v in ann["shen_sha"].items())
        if ann["shen_sha"] else "**神煞**：无主要神煞")
    add(f"**刑冲合害**：" + ("；".join(ann["interactions"]) if ann["interactions"]
                        else "无"))
    add("")

    add("## 二、旺衰·格局·用神（推理链）")
    add("")
    s = ann["strength"]
    add(f"**旺衰判定：{s['label']}（{s['score']}分）**　"
        f"同党{s['same_party']}票 vs 异党{s['diff_party']}票")
    for r in s["reasons"]:
        add(f"- {r}")
    p = ann["pattern"]
    add("")
    add(f"**格局：{p['name']}**（{'；'.join(p['notes'])}）")
    if p["special"]:
        add(f"- 特殊格局：{p['special']}")
    y = ann["yongshen"]
    add("")
    add(f"**用神：{y['use']}　喜：{'、'.join(y['favor'])}　"
        f"忌：{'、'.join(y['unfavor'])}**（《穷通宝鉴》调候取『{y['tiao_hou']}』）")
    for r in y["reasons"]:
        add(f"- {r}")
    add("")

    qy, runs = D.calc_dayun(chart)
    add("## 三、大运总表")
    add("")
    add(f"**{('阳男阴女顺排' if qy['forward'] else '阴男阳女逆排')}，"
        f"{qy['text']}**（距{'下' if qy['forward'] else '上'}一节"
        f"{qy['days_to_jie']}天÷3）")
    add("")
    add("| 步序 | 大运 | 年龄 | 年份 | 天干十神 | 支本气十神 |")
    add("|---|---|---|---|---|---|")
    for r in runs:
        add(f"| {r['index']} | **{r['name']}** | {r['age_text']} | "
            f"{r['year_text']} | {r['shishen']} | {r['branch_god']} |")
    add("")

    if "year" in ranges:
        y_now = _dt.datetime.now().year
        ye = F.current_year_detail(chart, ann, runs, y_now)
        ye_for_plain = ye
        add(f"## 四、当年细推（{y_now} {ye['gz']}年）")
        add("")
        add(f"**年度总评：{ye['total']}分 {ye['label']} {_star_str(ye['stars'])}**　"
            f"主题：{ye['theme']}")
        if ye["markers"]:
            for mk in ye["markers"]:
                add(f"- ⚠️ {mk}")
        add("")
        for d in F.DOMAINS:
            sc = ye["scores"][d]
            add(f"### {F.DOMAIN_NAMES[d]}：{sc}分 {F.band(sc)} {_star_str(F.stars(sc))}")
            for r in ye["reasons"][d]:
                add(f"- {r}")
            add("")
        add("**流月走势**（节气月）：")
        add("")
        add("| 流月 | 公历起 | 财 | 事业 | 婚姻 | 子女 | 健康 | 提示 |")
        add("|---|---|---|---|---|---|---|---|")
        for m in ye["months"]:
            add(f"| {m['month']}（{m['start']}起） | {m['gz']} | "
                f"{m['scores']['wealth']} | {m['scores']['career']} | "
                f"{m['scores']['marriage']} | {m['scores']['children']} | "
                f"{m['scores']['health']} | {m['markers'][0].split('：')[0] if m['markers'] else '—'} |")
        add("")

    if "3y" in ranges:
        add("## 五、近三年")
        add("")
        add("| 年份 | 干支 | 岁数 | 财 | 事业 | 婚姻 | 子女 | 总评 | 主题 |")
        add("|---|---|---|---|---|---|---|---|---|")
        for e in F.range_report(chart, ann, "3y"):
            add(f"| {e['year']} | {e['gz']} | {e['age']} | {e['scores']['wealth']} | "
                f"{e['scores']['career']} | {e['scores']['marriage']} | "
                f"{e['scores']['children']} | {e['total']}分{F.band(e['total'])} | {e['theme']} |")
        add("")

    if "10y" in ranges:
        add("## 六、未来十年")
        add("")
        add("| 年份 | 干支 | 岁数 | 财 | 事业 | 婚姻 | 子女 | 总评 | 主题 |")
        add("|---|---|---|---|---|---|---|---|---|")
        for e in F.range_report(chart, ann, "10y"):
            add(f"| {e['year']} | {e['gz']} | {e['age']} | {e['scores']['wealth']} | "
                f"{e['scores']['career']} | {e['scores']['marriage']} | "
                f"{e['scores']['children']} | {e['total']}分{F.band(e['total'])} | {e['theme']} |")
        add("")

    if "20y" in ranges:
        add("## 七、未来二十年")
        add("")
        add("| 年份 | 干支 | 岁数 | 财 | 事业 | 婚姻 | 子女 | 总评 | 主题 |")
        add("|---|---|---|---|---|---|---|---|---|")
        for e in F.range_report(chart, ann, "20y"):
            add(f"| {e['year']} | {e['gz']} | {e['age']} | {e['scores']['wealth']} | "
                f"{e['scores']['career']} | {e['scores']['marriage']} | "
                f"{e['scores']['children']} | {e['total']}分{F.band(e['total'])} | {e['theme']} |")
        add("")

    if "life" in ranges:
        life = F.life_report(chart, ann)
        add("## 八、一生总览")
        add("")
        add("| 大运 | 年龄 | 年份 | 十神主事 | 总评 | 主题 |")
        add("|---|---|---|---|---|---|")
        for st in life["stages"]:
            add(f"| **{st['name']}** | {st['age_text']} | {st['year_text']} | "
                f"{st['shishen']}/{st['branch_god']} | "
                f"{st['score']}分{st['label']}{_star_str(st['stars'])} | {st['theme']} |")
        add("")
        add("**人生关键节点**：")
        for n in life["nodes"]:
            add(f"- {n['year']}年（{n['age']}岁）【{n['kind']}】{n['text']}")
        add("")
        add("**高光五年**：" + "、".join(
            f"{h[0]}年（{h[1]['total']}分{F.band(h[1]['total'])}）"
            for h in life["highs"]))
        add("")
        add("**低谷五年（宜守）**：" + "、".join(
            f"{h[0]}年（{h[1]['total']}分{F.band(h[1]['total'])}）"
            for h in life["lows"]))
        add("")
        add("**婚恋应期**：" + ("、".join(
            f"{k['year']}年[{k.get('confidence', '—')}]（{k['why']}）"
            for k in F.key_years(chart, ann, "marriage"))
            or "近30年无明显婚恋应期标志"))
        add("")
        add("**添丁应期**：" + ("、".join(
            f"{k['year']}年" for k in F.key_years(chart, ann, "children"))
            or "近30年无明显添丁应期标志"))
        add("")
        add("**迁调动应期**：" + ("、".join(
            f"{k['year']}年（{k['why']}）"
            for k in F.key_years(chart, ann, "move"))
            or "近30年无驿马冲动标志"))
        add("")

    add("## 九、文化参考建议")
    add("")
    add(f"- **有利方位**：{adds['direction']}（传统参考方位，发展置业可作方位参考）")
    add(f"- **有利颜色**：{adds['colors']}")
    add(f"- **参考数字**：{adds['numbers']}")
    add(f"- **有利行业**：{adds['industries']}")
    add(f"- **贵人生肖**：{('、'.join(adds['guiren_zodiac'])) if adds['guiren_zodiac'] else '—'}"
        f"　**六合生肖**：{('、'.join(adds['liuhe_zodiac'])) if adds['liuhe_zodiac'] else '—'}")
    add(f"- **婚姻提示**：{adds['spouse_note']}")
    add(f"- **健康提示**：注意{adds['organs']}的养护；身体不适请及时就医")
    add("")

    # ================= 十、服装与饰品 =================
    cl = LST.clothing_report(chart, ann)
    ac = LST.accessory_report(chart, ann)
    add("## 十、五行穿搭与饰品")
    add("")
    add("**穿搭**：")
    add(f"- **主色（用神{cl['main']['wx']}）**：{cl['main']['colors']}；"
        f"材质宜{cl['main']['materials']}；风格宜{cl['main']['style']}")
    for a in cl["aux"]:
        add(f"- **辅色（喜神{a['wx']}）**：{a['colors']}，与主色搭配使用")
    if cl["avoid"]:
        add(f"- **避色（忌神）**：" + "、".join(a["colors"] for a in cl["avoid"])
            + "，不宜作主色调，小面积点缀无妨")
    add("")
    add("**饰品**：")
    for w in ac["wear"]:
        add(f"- **宜戴（{w['wx']}）**：{w['items']}（{w['note']}）")
    if ac["avoid_material"]:
        add(f"- **忌戴材质**：" + "、".join(f"{w['wx']}（{w['items']}）"
                                        for w in ac["avoid_material"]))
    for t in ac["tips"]:
        add(f"- {t}")
    add("")

    # ================= 十一、生肖关系分析 =================
    zu = LST.zodiac_for_user(chart)
    add("## 十一、生肖关系分析")
    add("")
    add(f"本人生肖：**{zu['self']}**。民间传统以生肖六合三合为相合、六冲刑害为需留意；"
        "下表为两两关系评分，供文化研究与相处参考，不构成婚配建议。")
    add("")
    if zu["top"]:
        add("- **上等关系（传统认为契合）**：" + "、".join(
            f"{t['b']}（{ '、'.join(t['rels'])}，{t['score']:+.1f}）" for t in zu["top"]))
    if zu["good"]:
        add("- **中上关系（相合有益）**：" + "、".join(
            f"{t['b']}（{ '、'.join(t['rels'])}）" for t in zu["good"]))
    if zu["worst"]:
        add("- **需留意（六冲/刑/害）**：" + "、".join(
            f"{t['b']}（{ '、'.join(t['rels'])}，{t['score']:+.1f}）" for t in zu["worst"]))
    add(f"- **配偶宫参考**：{zu['spouse_note']}")
    add("")
    add("**天然和合的三人组/团队组合（三合局）**：" +
        "；".join(f"{n}" for n in LST.TRIO_NAMES) +
        "——同局之人相聚，民俗上同心聚力、事半功倍。")
    add("")
    add("**十二属相关系全表**（以本人年支起算）：")
    add("")
    add("| 属相 | 关系 | 评分 | 结论 |")
    add("|---|---|---|---|")
    for t in sorted(zu["table"], key=lambda x: -x["score"]):
        add(f"| {t['b']} | {'、'.join(t['rels']) or '无显著作用'} | {t['score']:+.1f} |"
            f" {t['rating']} |")
    add("")
    if zodiac_check:
        zs = [LST.ZODIAC_TO_ZHI[z] for z in zodiac_check if z in LST.ZODIAC_TO_ZHI]
        if zs:
            add("**指定属相查验**：")
            yz = chart.pillars[0].zhi
            for z in zs:
                pf = LST.pair_full(yz, z)
                add(f"- 属{pf['b']}：{'、'.join(pf['rels'])}，{pf['score']:+.1f} → {pf['rating']}")
            if len(zs) >= 1:
                g = LST.group_compat(zs, with_user_zhi=yz)
                add(f"- **多人同处（{'、'.join(g['members'])}）**：{g['rating']}"
                    f"（均分{g['avg']:+.1f}）"
                    + (f"；{'、'.join(g['trios'])}，贵人成局" if g["trios"] else "")
                    + (f"；存在冲对：{ '、'.join(p['a'] + p['b'] for p in g['clashes'])}，"
                       "事项宜提前说清" if g["clashes"] else ""))
            add("")

    # ================= 十二、传统民俗提示 =================
    tb = LST.taboos(chart, ann)
    add("## 十二、传统民俗提示（知而不过惧）")
    add("")
    for it in tb["items"]:
        add(f"- **{it['kind']}**：{it['text']}")
    if tb["tai_sui"]:
        add("")
        add("**太岁年（民俗说法）**：")
        for t in tb["tai_sui"]:
            add(f"- {t['year']}年【{t['kind']}】{t['text']}")
    add("")
    add(f"> {tb['note']}")
    add("")

    # ================= 十三、居住方位 =================
    rd = LST.residence_report(chart, ann, city_name, target_city)
    add("## 十三、居住方位推算")
    add("")
    y2 = ann["yongshen"]
    add(f"- **有利方位（用神{y2['use']}"
        + (f"·喜{'、'.join(w for w in y2['favor'] if w != y2['use'])}" if len(y2['favor']) > 1 else "")
        + f"）**：{'、'.join(rd['favor_dirs'])}方")
    if rd["avoid_dirs"]:
        add(f"- **慎选方位（忌神{'、'.join(y2['unfavor'])}）**：{'、'.join(rd['avoid_dirs'])}方，"
            "传统上不作长期定居首选")
    pd = rd["personal"]
    add(f"- **命卦参考方位**（{pd['gua']['name']}卦·{pd['gua']['group']}；文化参考）："
        f"宜用：{'、'.join(pd['good'])}；宜少用：{'、'.join(pd['bad'])}——"
        "床头、书桌、常坐位可按宜用方位布置")
    if rd["target"]:
        t = rd["target"]
        add(f"- **目标城市实测**：{t['name']}位于{rd['base']}的**{t['dir']}方**"
            f"（方位角{t['bearing']}°）——{t['verdict']}")
    if rd["rec_cities"]:
        add("")
        add("**推荐城市（按有利方位）**：")
        for d, cs in rd["rec_cities"].items():
            add(f"- {d}方：{'、'.join(cs)}")
    add("")
    for tip in rd["tips"]:
        add(f"- {tip}")
    add("")

    if fengshui_text:
        try:
            fr = FS.house_report(chart, fengshui_text, city_name)
            fr_obj = fr
        except ValueError as ex:
            add(f"## 十四、风水分析\n\n> 坐向解析失败：{ex}")
        else:
            add("## 十四、风水分析（八宅 + 玄空九运）")
            add("")
            mg = fr["ming_gua"]
            add(f"- **命卦**：{mg['name']}卦（{mg['group']}）——{mg['formula']}"
                f"（{mg['year']}年，立春界）")
            sit = fr["sitting"]
            deg_txt = ""
            if sit.get("seat_deg") is not None:
                deg_txt = (f"（坐{sit['seat_deg']}°偏{sit['seat_off']}°／"
                           f"向{sit['facing_deg']}°偏{sit['facing_off']}°）")
            add(f"- **宅体**：坐{sit['seat']}向{sit['facing']}{deg_txt}"
                f"（{fr['house_group']}），{fr['match']}"
                f"（相配度{fr['match_score']}%）")
            if fr.get("match_detail"):
                add(f"- **命宅参考方位重合**：{fr['match_detail']}")
            if sit.get("jian"):
                add(f"- ⚠️ **兼向提示**：{sit['jian']}")
            if fr["mag_decline"] is not None:
                add(f"- **磁偏角参考**：约{fr['mag_decline']}°"
                    f"（建议用手机指南针『真北』模式复核坐向）")
            add("")
            add(f"**当前为{fr['period']}运（2024-2043）**")
            add("")
            add("**八宅布局参考**：")
            for t in fr["tips"]:
                add(f"- {t}")
            if fr["xuankong"]:
                xk = fr["xuankong"]
                add("")
                add(f"**玄空飞星盘（{xk['seat']}山{xk['facing']}向下卦）**：{xk['verdict']}")
                add("")
                add("| 宫位 | " + " | ".join(
                    f"{g}（{FS.GUA_DIR[g]}）" for g in FS.RING) + " | 中宫 |")
                add("|---|" + "---|" * 9)
                add("| 运星 | " + " | ".join(
                    str(xk["palaces"][g]["yun"]) for g in FS.RING)
                    + f" | {xk['yun_center']} |")
                add("| 山星 | " + " | ".join(
                    str(xk["palaces"][g]["mountain"]) for g in FS.RING)
                    + f" | {xk['m_center']} |")
                add("| 向星 | " + " | ".join(
                    str(xk["palaces"][g]["water"]) for g in FS.RING)
                    + f" | {xk['w_center']} |")
                add("")
                add("> 读法（文化参考）：传统上山星对应健康（说法为坐后有靠），"
                    "向星对应资财（说法为向上有水/明堂）；当运旺星9所到之宫传统主活动、"
                    "生发之意；二黑、五黄所到之年宫传统主静守，旧说忌动土。")
            if fr.get("tigua"):
                tg = fr["tigua"]
                add("")
                add(f"**替卦参考盘**（{tg['note']}）：{tg['verdict']}　"
                    f"山星入中{tg['m_center']}、向星入中{tg['w_center']}")
            if fr.get("annual"):
                yl = fr["annual"]
                add("")
                add(f"**{yl['year']}年流年飞星叠加**：")
                for t in yl["tips"]:
                    add(f"- {t}")
    if plain:
        add("")
        L.extend(PL.md_plain_section(chart, ann, ye_for_plain, fr_obj))
    if fuzzy is not None:
        add("")
        L.extend(FU.md_fuzzy_section(fuzzy))
    add("")
    add("---")
    add("")
    add("**免责声明**：" + F.advice(chart, ann)["disclaimer"])
    return "\n".join(L)


def _json_year_entry(e):
    keys = ("year", "age", "gz", "total", "label", "stars", "theme",
            "scores", "reasons", "markers", "yy_god", "yz_god")
    return {k: e.get(k) for k in keys}


def _json_qiyun(qy):
    return {**qy,
            "ref_jie": qy["ref_jie"].strftime("%Y-%m-%d %H:%M"),
            "qiyun_date": qy["qiyun_date"].strftime("%Y-%m-%d %H:%M")}


def _json_fuzzy(fz):
    """模糊推演结果的 JSON 安全投影（候选盘内的 Chart 对象不外传）。"""
    if fz is None:
        return None
    cand_keys = ("label", "day", "zhi", "hour", "day_gz", "use",
                 "strength", "strength_score", "pattern")
    return {
        "n": fz["n"],
        "scope": fz["scope"],
        "stable": fz["stable"],
        "events": fz["events"],
        "ranking": fz["ranking"],
        "recommended": fz["recommended"],
        "confidence": fz["confidence"],
        "candidates": [{k: c[k] for k in cand_keys}
                       for c in fz["candidates"]],
        "disclaimer": fz["disclaimer"],
    }


def chart_dict(chart, ann):
    """命盘 + 分析核心字段的机读形态（json_report / MCP 复用）。"""
    lnr = chart.lunar
    return {
        "name": chart.name,
        "gender": chart.gender,
        "calendar": chart.calendar,
        "birth_local": chart.birth_local.strftime("%Y-%m-%d %H:%M"),
        "lunar": f"{lnr[0]}年{'闰' if lnr[3] else ''}{lnr[1]}月{lnr[2]}日",
        "city": {"name": chart.city["name"], "lon": chart.city["lon"],
                 "lat": chart.city["lat"]},
        "true_solar": (chart.true_solar_dt.strftime("%Y-%m-%d %H:%M")
                       if chart.true_solar_dt else None),
        "solar_note": chart.solar_note,
        "use_true_solar": chart.use_true_solar,
        "zishi": chart.zishi,
        "pillars": [
            {"pos": pos, "gz": p.name, "shi_shen": col["shi_shen_stem"],
             "canggan": col["canggan"],
             "canggan_shishen": col["canggan_shishen"],
             "nayin": ny, "changsheng": cs, "domain": col["domain"]}
            for pos, p, col, ny, cs in zip(
                ("年柱", "月柱", "日柱", "时柱"), chart.pillars,
                ann["columns"], ann["na_yin"], ann["chang_sheng"])],
        "day_master": ann["day_master"],
        "day_master_wx": ann["day_master_wx"],
        "day_master_yy": ann["day_master_yy"],
        "zodiac": C_12[chart.pillars[0].zhi],
        "warnings": list(chart.warnings),
        "wuxing": ann["wx_count_raw"],
        "wuxing_party": ann["wx_party"],
        "climate": ann.get("climate") or [],
        "shen_sha": {k: v["at"] for k, v in ann["shen_sha"].items()},
        "interactions": ann["interactions"],
    }


def json_report(chart, ann, ranges=("year", "3y", "10y", "20y", "life"),
                fengshui_text=None, city_name=None, target_city=None,
                zodiac_check=None, plain=False, fuzzy=None):
    """结构化 JSON 报告（CLI --json / MCP 复用），字段与 md_report 各章节对应。"""
    try:
        from . import plain as PL
    except ImportError:
        import plain as PL  # type: ignore

    qy, runs = D.calc_dayun(chart)
    ye_full = None
    payload = {
        "skill": "bazi-master",
        "version": _VER,
        "generated_at": _dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "disclaimer": F.advice(chart, ann)["disclaimer"],
        "chart": chart_dict(chart, ann),
        "analysis": {
            "strength": ann["strength"],
            "pattern": ann["pattern"],
            "yongshen": ann["yongshen"],
        },
        "dayun": {"qiyun": _json_qiyun(qy), "runs": runs},
        "ranges": {},
        "advice": F.advice(chart, ann),
    }

    R = payload["ranges"]
    if "year" in ranges:
        ye_full = F.current_year_detail(chart, ann, runs)
        R["year"] = {**_json_year_entry(ye_full),
                     "months": [{**_json_year_entry(m), "month": m["month"],
                                 "start": m["start"]}
                                for m in ye_full["months"]]}
    for which in ("3y", "10y", "20y"):
        if which in ranges:
            R[which] = [_json_year_entry(e)
                        for e in F.range_report(chart, ann, which)]
    if "life" in ranges:
        life = F.life_report(chart, ann)
        R["life"] = {
            "qiyun": _json_qiyun(life["qiyun"]),
            "stages": life["stages"],
            "nodes": life["nodes"],
            "highs": [{"year": y, "total": e["total"], "label": e["label"],
                       "theme": e["theme"]} for y, e in life["highs"]],
            "lows": [{"year": y, "total": e["total"], "label": e["label"],
                      "theme": e["theme"]} for y, e in life["lows"]],
            "key_years": {k: F.key_years(chart, ann, k)
                          for k in ("marriage", "children", "move")},
        }

    payload["lifestyle"] = {
        "clothing": LST.clothing_report(chart, ann),
        "accessory": LST.accessory_report(chart, ann),
        "zodiac": LST.zodiac_for_user(chart),
        "taboos": LST.taboos(chart, ann),
        "residence": LST.residence_report(chart, ann, city_name, target_city),
    }
    if zodiac_check:
        zs = [LST.ZODIAC_TO_ZHI[z] for z in zodiac_check
              if z in LST.ZODIAC_TO_ZHI]
        if zs:
            yz = chart.pillars[0].zhi
            payload["zodiac_check"] = {
                "items": [LST.pair_full(yz, z) for z in zs],
                "group": LST.group_compat(zs, with_user_zhi=yz),
            }
    if fengshui_text:
        try:
            payload["fengshui"] = FS.house_report(chart, fengshui_text,
                                                  city_name)
        except ValueError as ex:
            payload["fengshui"] = {"error": str(ex)}
    if plain:
        payload["plain"] = {
            "overview": PL.plain_overview(chart, ann),
            "year": PL.plain_year(ye_full) if ye_full is not None else None,
        }
    if fuzzy is not None:
        payload["fuzzy"] = _json_fuzzy(fuzzy)
    return payload


def docx_report(chart, ann, md_text, out_path):
    """用 python-docx 生成 Word 报告（简化转换：标题/表格/段落）。"""
    try:
        from docx import Document
        from docx.shared import Pt, RGBColor
        from docx.oxml.ns import qn
    except ImportError:
        return None
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")

    lines = md_text.split("\n")
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("| ") and i + 1 < len(lines) and lines[i + 1].startswith("|---"):
            # markdown 表格 → docx 表格
            rows = []
            header = [c.strip().replace("**", "") for c in ln.strip("|").split("|")]
            rows.append(header)
            j = i + 2
            while j < len(lines) and lines[j].startswith("|"):
                rows.append([c.strip().replace("**", "")
                             for c in lines[j].strip("|").split("|")])
                j += 1
            tbl = doc.add_table(rows=len(rows), cols=len(header))
            tbl.style = "Light Grid Accent 1"
            for ri, row in enumerate(rows):
                for ci, cell in enumerate(row):
                    if ci < len(tbl.rows[ri].cells):
                        tbl.rows[ri].cells[ci].text = cell
                        for para in tbl.rows[ri].cells[ci].paragraphs:
                            for run in para.runs:
                                run.font.size = Pt(9)
            i = j
            continue
        if ln.startswith("### "):
            h = doc.add_heading(ln[4:].replace("**", ""), level=3)
        elif ln.startswith("## "):
            h = doc.add_heading(ln[3:].replace("**", ""), level=2)
        elif ln.startswith("# "):
            h = doc.add_heading(ln[2:].replace("**", ""), level=0)
        elif ln.startswith("- ") or ln.startswith("> "):
            doc.add_paragraph(ln[2:].replace("**", ""),
                              style="List Bullet" if ln.startswith("- ") else None)
        elif ln.strip():
            para = doc.add_paragraph(ln.replace("**", "").replace("|", "｜"))
        i += 1
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return out_path


def save_reports(chart, ann, out_dir=None, **kwargs):
    """存 Markdown + Word。返回 (md_path, docx_path)。"""
    out_dir = Path(out_dir or Path(__file__).resolve().parent.parent / "outputs")
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    base = f"{chart.name or '来宾'}_{chart.gz_names[2]}日主_{stamp}"
    md_path = out_dir / f"{base}.md"
    md_text = md_report(chart, ann, **kwargs)
    md_path.write_text(md_text, encoding="utf-8")
    docx_path = docx_report(chart, ann, md_text, out_dir / f"{base}.docx")
    return md_path, docx_path


def save_json(chart, ann, out_dir=None, **kwargs):
    """存 JSON 报告。返回 json_path。"""
    import json as _json
    out_dir = Path(out_dir or Path(__file__).resolve().parent.parent / "outputs")
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    base = f"{chart.name or '来宾'}_{chart.gz_names[2]}日主_{stamp}"
    json_path = out_dir / f"{base}.json"
    json_path.write_text(
        _json.dumps(json_report(chart, ann, **kwargs), ensure_ascii=False,
                    indent=2), encoding="utf-8")
    return json_path
