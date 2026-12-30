# -*- coding: utf-8 -*-
"""大白话解说层：把命理术语翻译成普通人听得懂的话。

设计原则：
- 每条术语给一个固定的大白话解释（表驱动、可测试）；
- 输出第二人称、口语化，先打比方再给行动建议；
- 只解释、不改结论——所有判断仍来自 analysis/fortune/fengshui 层。
"""
try:
    from . import elements as E
    from .calendar_cn import GAN, ZHI
except ImportError:
    import elements as E  # type: ignore
    from calendar_cn import GAN, ZHI  # type: ignore

# ---------------------------------------------------------------- 术语翻译表

TERM_PLAIN = {
    "日主": "代表你自己的那个字，相当于你的『出厂属性』",
    "用神": "命里最缺、最能补你的五行，相当于你的『调和元素』",
    "喜神": "辅助用神的五行，相当于『加分项』",
    "忌神": "会拖累你的五行，相当于『减分项』，少沾为妙",
    "旺衰": "你自身能量的强弱，身强能扛事，身弱要靠补",
    "格局": "命盘的结构类型，相当于你的『人生剧本题材』",
    "大运": "每十年换一档的人生背景音，影响这十年的总体顺逆",
    "流年": "具体某一年的年运，相当于当年的天气",
    "十神": "以你为圆心，其他干支跟你的十种关系（财、官、印等）",
    "正财": "稳稳当当挣的钱，工资型收入",
    "偏财": "意外之财、机会财，生意投资型收入",
    "正官": "名分、职位、规矩，也代表女命的丈夫",
    "七杀": "压力、权威、竞争对手，扛住了是成就，扛不住是压力",
    "食神": "才华、口才、享受，温和的输出",
    "伤官": "创新、锋芒、不服管，输出猛烈但容易得罪人",
    "正印": "学历、靠山、贵人，母亲般的助力",
    "偏印": "偏门学问、独特灵感，想得多做得少",
    "比肩": "同辈、朋友、合伙人，帮你也分你",
    "劫财": "竞争者，讲义气但要注意分清账目",
    "红鸾": "民俗婚恋信号星，逢之年份感情之事易有进展",
    "天喜": "民俗喜庆信号星，逢之年份添丁嫁娶类事项活跃",
    "驿马": "变动星，动的年份容易搬家、出差、换工作",
    "桃花": "人缘魅力星，未婚易得异性缘，已婚注意把握分寸",
    "空亡": "落了空，事情容易虚应、打折扣（传统说法）",
    "太岁": "民俗中的值年星，其年民俗建议稳妥行事",
    "命卦": "按出生年算的你的『风水属性』，分东四命西四命",
    "八宅": "按房子坐向分的八种宅型，看宅子跟您配不配",
    "飞星": "玄空风水里随时间转的九颗星，对应不同方位（传统说法）",
    "旺山旺向": "传统认为坐向之气俱旺的宅局（文化说法）",
    "上山下水": "传统认为坐向之气相背的宅局（文化说法）",
    "犯太岁": "属相与当年太岁冲刑（民俗说法），宜低调稳妥",
}

# 十天干日主性情（通行类象）
DM_TRAITS = {
    "甲": "像参天大树：正直有担当、认死理，宁折不弯",
    "乙": "像花草藤蔓：柔韧会借力，适应力强，细腻敏感",
    "丙": "像太阳：热情开朗、爱表现，走到哪里都发光",
    "丁": "像灯烛：温和细致、心思缜密，外柔内刚",
    "戊": "像高山：稳重可靠、说一不二，有时固执",
    "己": "像田园土：包容务实、会照顾人，容易想太多",
    "庚": "像刀剑钢材：果断讲义气、行动快，脾气来得直",
    "辛": "像珠玉首饰：精致要强、眼光高，外柔内韧",
    "壬": "像大江大河：聪明大度、闲不住，想法多变得快",
    "癸": "像雨露溪流：细腻温柔、感知力强，多愁善感",
}

# 五行补运大白话（对应用神）
WX_PLAIN = {
    "木": "多接触绿色和植物、早起晨练、往东边走，都是『补木』",
    "火": "多穿红色、多晒太阳、保持热情表达，都是『补火』",
    "土": "穿大地色、住得稳、做事脚踏实地，都是『补土』",
    "金": "穿白色、戴金属饰品、做事讲规则果断，都是『补金』",
    "水": "穿黑蓝色、多喝水多休息、往北方走，都是『补水』",
}

BAND_PLAIN = {"顺畅": "整体走势顺畅，适合主动推进",
              "较顺": "总体较顺，机会多于阻力",
              "平稳": "走势平稳，稳扎稳打为宜",
              "起伏": "走势有起伏，重要花销与签约多留心",
              "低迷": "走势偏低，宜休整蓄力、避免仓促定大事"}


# ---------------------------------------------------------------- 分段解说

def plain_overview(chart, ann):
    """命盘总览大白话（一段话）。"""
    dm = ann["day_master"]
    s = ann["strength"]
    y = ann["yongshen"]
    gz = chart.gz_names
    trait = DM_TRAITS.get(dm, "")
    strength_plain = ("你自身能量足，扛得住事，适合主动闯" if s["score"] >= 52
                      else "你自身能量偏弱，适合借力打力，多靠贵人和团队"
                      if s["score"] < 46 else "你自身能量中等，进退都有余地")
    return (f"大白话讲：你是{gz[2]}日出生，日主{dm}——{trait}。"
            f"你命盘里{ann['day_master_wx']}是本命五行。"
            f"{strength_plain}（旺衰{s['label']}）。"
            f"你的调和元素是『{y['use']}』：{WX_PLAIN[y['use']]}；"
            f"传统上建议少沾的是忌神{'、'.join(y['unfavor'])}方向的元素。")


def plain_year(entry):
    """当年运势大白话。"""
    doms = ("wealth", "career", "marriage", "children")
    names = {"wealth": "钱包", "career": "工作事业", "marriage": "感情婚姻",
             "children": "子女"}
    top = max(doms, key=lambda d: entry["scores"][d])
    low = min(doms, key=lambda d: entry["scores"][d])
    txt = (f"{entry['year']}年（{entry['gz']}年）整体{BAND_PLAIN.get(entry['label'], '')}。"
           f"最顺的是{names[top]}（{entry['scores'][top]}分），"
           f"要留心的是{names[low]}（{entry['scores'][low]}分）。")
    if entry["markers"]:
        txt += "特别提醒：" + "；".join(m.split("：")[0] for m in entry["markers"][:2]) + "。"
    return txt


def plain_fengshui(fr):
    """风水结论大白话。"""
    try:
        from . import fengshui as FS
    except ImportError:
        import fengshui as FS  # type: ignore
    mg = fr["ming_gua"]
    gd = lambda g: FS.GUA_DIR.get(g, g)
    good_names = "、".join(gd(g) for g in fr["good_dirs"][:4])
    bad_names = "、".join(gd(g) for g in fr["bad_dirs"][:4])
    txt = (f"大白话讲风水：按出生年算，你属{mg['name']}卦（{mg['group']}），"
           f"这房子属{fr['house_group']}，"
           + ("宅子跟你对脾气，住着顺心（文化参考）。" if "命宅相配" in fr["match"]
              else "传统上认为宅子跟你不太对脾气，可参考命卦方位调整床位门向。"))
    xk = fr.get("xuankong")
    if xk:
        if "旺山旺向" in xk["verdict"]:
            txt += "玄空盘看，这是传统所说坐向俱旺的格局（文化参考），保持整洁明亮即可。"
        elif "上山下水" in xk["verdict"]:
            txt += "玄空盘看，传统评级一般，习俗上宜多待在宜用方位、慎用方位多放柜子杂物。"
    txt += (f"家里传统上最宜多待的方位是{good_names}，"
            f"床头书桌可优先摆过去；{bad_names}适合放柜子和杂物，"
            f"不宜作主卧（文化参考）。")
    if fr.get("annual"):
        yl = fr["annual"]
        txt += (f"{yl['year']}年民俗参考：{yl['wuhuang_dir']}方（五黄）"
                f"和{yl['erhei_dir']}方（二黑）宜静，不建议大兴动土装修。")
    return txt


def explain_term(term):
    """单个术语的大白话（语音问答用）。"""
    return TERM_PLAIN.get(term)


# ---------------------------------------------------------------- 报告章节

def md_plain_section(chart, ann, year_entry=None, fengshui=None):
    """生成报告的『大白话解读』章节（Markdown 行列表）。"""
    L = ["## 十五、大白话解读（说人话版）", ""]
    L.append("> 这一节把上面的专业内容翻成日常语言，结论不变，只是换种说法。")
    L.append("")
    L.append("**你的命盘一句话**：" + plain_overview(chart, ann))
    L.append("")
    if year_entry is not None:
        L.append("**今年运势一句话**：" + plain_year(year_entry))
        L.append("")
    if fengshui is not None:
        L.append("**风水一句话**：" + plain_fengshui(fengshui))
        L.append("")
    L.append("**常用术语对照**：")
    for t in ("日主", "用神", "忌神", "大运", "流年"):
        L.append(f"- {t}：{TERM_PLAIN[t]}")
    L.append("")
    return L
