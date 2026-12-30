# -*- coding: utf-8 -*-
"""知识库层：五行/十神/藏干/纳音/十二长生/神煞/刑冲合害 —— 全部表驱动、可测试。

规则出处：《渊海子平》《三命通会》《滴天髓》《穷通宝鉴》通行本。
"""

GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"
GAN_WUXING = ["木", "木", "火", "火", "土", "土", "金", "金", "水", "水"]
ZHI_WUXING = ["水", "土", "木", "木", "土", "火", "火", "土", "金", "金", "土", "水"]
WX_ORDER = ["木", "火", "土", "金", "水"]          # 相生环序
YIN_YANG = ["阳", "阴"] * 5

# 地支藏干（本气, 中气, 余气）——《渊海子平》通行表
ZHI_CANGGAN = {
    0: (9,),         # 子：癸
    1: (5, 9, 7),    # 丑：己癸辛
    2: (0, 2, 4),    # 寅：甲丙戊
    3: (1,),         # 卯：乙
    4: (4, 1, 9),    # 辰：戊乙癸
    5: (2, 4, 6),    # 巳：丙戊庚
    6: (3, 5),       # 午：丁己
    7: (5, 3, 1),    # 未：己丁乙
    8: (6, 8, 4),    # 申：庚壬戊
    9: (7,),         # 酉：辛
    10: (4, 6, 3),   # 戌：戊辛丁
    11: (8, 0),      # 亥：壬甲
}

# 十神
TEN_GODS = ["比肩", "劫财", "食神", "伤官", "偏财", "正财", "七杀", "正官",
            "偏印", "正印"]
TEN_GOD_SHORT = {"比肩": "比", "劫财": "劫", "食神": "食", "伤官": "伤",
                 "偏财": "才", "正财": "财", "七杀": "杀", "正官": "官",
                 "偏印": "枭", "正印": "印"}


def sheng(a, b):
    """a 生 b？"""
    return WX_ORDER.index(b) == (WX_ORDER.index(a) + 1) % 5


def ke(a, b):
    """a 克 b？"""
    return WX_ORDER.index(b) == (WX_ORDER.index(a) + 2) % 5


def ten_god(day_gan, other_gan):
    """十神：以日干为我。"""
    same_yy = (day_gan % 2) == (other_gan % 2)
    me, ot = GAN_WUXING[day_gan], GAN_WUXING[other_gan]
    if me == ot:
        return "比肩" if same_yy else "劫财"
    if sheng(me, ot):
        return "食神" if same_yy else "伤官"
    if ke(me, ot):
        return "偏财" if same_yy else "正财"
    if ke(ot, me):
        return "七杀" if same_yy else "正官"
    if sheng(ot, me):
        return "偏印" if same_yy else "正印"
    raise ValueError("十神推算异常")


# ---------------------------------------------------------------- 纳音

NA_YIN = ["海中金", "炉中火", "大林木", "路旁土", "剑锋金", "山头火", "涧下水",
          "城头土", "白蜡金", "杨柳木", "井泉水", "屋上土", "霹雳火", "松柏木",
          "长流水", "沙中金", "山下火", "平地木", "壁上土", "金箔金", "覆灯火",
          "天河水", "大驿土", "钗钏金", "桑柘木", "大溪水", "沙中土", "天上火",
          "石榴木", "大海水"]


def na_yin(gz_index):
    """六十甲子纳音（按干支对取：pair i = gz 2i 与 2i+1）。"""
    return NA_YIN[(gz_index // 2) % 30]


# ---------------------------------------------------------------- 十二长生

STAGES = ["长生", "沐浴", "冠带", "临官", "帝旺", "衰", "病", "死", "墓",
          "绝", "胎", "养"]
# 十干长生位（支序）：甲亥 乙午 丙寅 丁酉 戊寅 己酉 庚巳 辛子 壬申 癸卯
STAGE_START = {0: 11, 1: 6, 2: 2, 3: 9, 4: 2, 5: 9, 6: 5, 7: 0, 8: 8, 9: 3}


def chang_sheng(day_gan, zhi):
    """日主对该地支的十二长生阶段。阳干顺行，阴干逆行。"""
    start = STAGE_START[day_gan]
    if day_gan % 2 == 0:                     # 阳干顺
        step = (zhi - start) % 12
    else:                                    # 阴干逆
        step = (start - zhi) % 12
    return STAGES[step]


# ---------------------------------------------------------------- 神煞

def _sanhe_group(zhi):
    if zhi in (8, 0, 4):
        return "water"
    if zhi in (11, 3, 7):
        return "wood"
    if zhi in (2, 6, 10):
        return "fire"
    if zhi in (5, 9, 1):
        return "metal"
    return None


SHENSHA_TABLES = {
    "桃花": {"water": 9, "fire": 3, "metal": 6, "wood": 0},
    "驿马": {"water": 2, "fire": 8, "metal": 11, "wood": 5},
    "华盖": {"water": 4, "fire": 10, "metal": 1, "wood": 7},
    "将星": {"water": 0, "fire": 6, "metal": 9, "wood": 3},
    "劫煞": {"water": 5, "fire": 11, "metal": 2, "wood": 8},
    "灾煞": {"water": 6, "fire": 0, "metal": 3, "wood": 9},
}

TIAN_YI = {0: (1, 7), 4: (1, 7), 6: (1, 7),     # 甲戊庚牛羊
           1: (0, 8), 5: (0, 8),                # 乙己鼠猴乡
           2: (11, 9), 3: (11, 9),              # 丙丁猪鸡位
           8: (3, 5), 9: (3, 5),                # 壬癸兔蛇藏
           7: (6, 2)}                           # 六辛逢马虎
WEN_CHANG = {0: 5, 1: 6, 2: 8, 4: 8, 3: 9, 5: 9, 6: 11, 7: 0, 8: 2, 9: 3}
LU_SHEN = {0: 2, 1: 3, 2: 5, 3: 6, 4: 5, 5: 6, 6: 8, 7: 9, 8: 11, 9: 0}
YANG_REN = {0: 3, 2: 6, 4: 6, 6: 9, 8: 0}       # 甲卯 丙午 戊午 庚酉 壬子
JIN_YU = {0: 4, 1: 5, 2: 7, 3: 8, 4: 7, 5: 8, 6: 10, 7: 11, 8: 1, 9: 2}


def hong_luan(year_zhi):
    return (3 - year_zhi) % 12


def tian_xi(year_zhi):
    return (hong_luan(year_zhi) + 6) % 12


KUI_GANG = ["庚辰", "庚戌", "壬辰", "戊戌"]
YIN_CHA_YANG_CUO = ["丙子", "丁丑", "戊寅", "辛卯", "壬辰", "癸巳",
                    "丙午", "丁未", "戊申", "辛酉", "壬戌", "癸亥"]
SHI_E_DA_BAI = ["甲辰", "乙巳", "壬申", "丙申", "丁亥", "庚辰",
                "戊戌", "癸亥", "辛巳", "己丑"]

# 天德贵人（以月支查，干/支混合表）：正月丁、二月申、三月壬、四月辛、
# 五月亥、六月甲、七月癸、八月寅、九月丙、十月乙、十一月巳、十二月庚
TIAN_DE = {2: ("干", 3), 3: ("支", 8), 4: ("干", 8), 5: ("干", 7),
           6: ("支", 11), 7: ("干", 0), 8: ("干", 9), 9: ("支", 2),
           10: ("干", 2), 11: ("干", 1), 0: ("支", 5), 1: ("干", 6)}
# 月德贵人（以月支查三合局之阳干）：寅午戌月丙、申子辰月壬、
# 亥卯未月甲、巳酉丑月庚
YUE_DE = {2: 2, 6: 2, 10: 2, 8: 8, 0: 8, 4: 8,
          11: 0, 3: 0, 7: 0, 5: 6, 9: 6, 1: 6}


def xunkong(day_gz):
    """旬空（日柱）：返回两个空亡支。甲子旬中戌亥空……"""
    xun_start = day_gz - (day_gz % 10)
    return ((xun_start + 10) % 12, (xun_start + 11) % 12)


def gu_gua(year_zhi):
    """孤辰/寡宿（以年支查）。"""
    g = {11: 2, 0: 2, 1: 2, 2: 5, 3: 5, 4: 5,
         5: 8, 6: 8, 7: 8, 8: 11, 9: 11, 10: 11}
    gua = {11: 10, 0: 10, 1: 10, 2: 1, 3: 1, 4: 1,
           5: 4, 6: 4, 7: 4, 8: 7, 9: 7, 10: 7}
    return g[year_zhi], gua[year_zhi]


# ---------------------------------------------------------------- 刑冲合害

LIU_HE = {(0, 1), (2, 11), (3, 10), (4, 9), (5, 8), (6, 7)}
LIU_CHONG = lambda a, b: (a - b) % 12 == 6
SAN_HE = {"water": (8, 0, 4, "水"), "wood": (11, 3, 7, "木"),
          "fire": (2, 6, 10, "火"), "metal": (5, 9, 1, "金")}
SAN_HUI = {(2, 3, 4): "木", (5, 6, 7): "火", (8, 9, 10): "金",
           (11, 0, 1): "水"}
XING_SAN = [(2, 5, 8), (1, 7, 10)]          # 寅巳申、丑戌未
XING_PAIR = {(0, 3), (3, 0)}                 # 子卯互刑
ZI_XING = {4, 6, 9, 11}                      # 辰午酉亥自刑
HAI = [(0, 7), (1, 6), (2, 5), (3, 4), (8, 11), (9, 10)]
PO = [(0, 9), (1, 4), (2, 11), (3, 6), (5, 8), (7, 10)]
GAN_HE = {}   # 甲己合土 乙庚合金 丙辛合水 丁壬合木 戊癸合火
for _i, _wx in enumerate(["土", "金", "水", "木", "火"]):
    GAN_HE[_i] = (_i + 5) % 10, _wx
GAN_CHONG = [(0, 6), (1, 7), (2, 8), (3, 9)]  # 甲庚 乙辛 丙壬 丁癸

# 天干五合对 -> 化神五行（甲己化土…戊癸化火）
GAN_HE_PAIRS = {(0, 5): "土", (1, 6): "金", (2, 7): "水",
                (3, 8): "木", (4, 9): "火"}


def gan_he_pair(a, b):
    """两干是否五合；返回化神五行或 None。"""
    return GAN_HE_PAIRS.get((min(a, b), max(a, b)))


def gan_he_hua(a, b, month_zhi=None):
    """天干五合之『合化』判定：(化神五行, 是否化)。

    合而不化为绊（互相牵制）；化神当令、或月令生化神、或化神为土而逢
    四季月（辰戌丑未），方论合化。《滴天髓》『合而有情则化』。
    """
    wx = gan_he_pair(a, b)
    if wx is None:
        return None
    if month_zhi is None:
        return wx, False
    mz_wx = ZHI_WUXING[month_zhi]
    hua = (mz_wx == wx or sheng(mz_wx, wx)
           or (wx == "土" and month_zhi in (1, 4, 7, 10)))
    return wx, hua


def is_tian_ke_di_chong(g1, z1, g2, z2):
    """天克地冲：干相克（双向，含日主克太岁之『征』）且支六冲。
    五合之干（甲己/乙庚/丙辛/丁壬/戊癸）虽合中带克，传统以合论，不判克冲。"""
    if gan_he_pair(g1, g2) is not None:
        return False
    clash = ke(GAN_WUXING[g1], GAN_WUXING[g2]) or ke(GAN_WUXING[g2],
                                                     GAN_WUXING[g1])
    return clash and LIU_CHONG(z1, z2)


def zhi_relation(a, b):
    """两地支关系列表（可多重）。"""
    rel = []
    lo, hi = min(a, b), max(a, b)
    if (lo, hi) in LIU_HE:
        rel.append("六合")
    if LIU_CHONG(a, b):
        rel.append("六冲")
    if (lo, hi) in [(x, y) for x, y in HAI]:
        rel.append("相害")
    if (lo, hi) in [(x, y) for x, y in PO]:
        rel.append("相破")
    if (lo, hi) in XING_PAIR:
        rel.append("相刑")
    if a == b and a in ZI_XING:
        rel.append("自刑")
    return rel


def zhi_sanxing(zhi_list):
    """列表中是否成三刑（寅巳申/丑戌未）。"""
    s = set(zhi_list)
    for trio in XING_SAN:
        if set(trio) <= s:
            return trio
    return None


def zhi_sanhe(zhi_list):
    """列表中三合局（全部三支齐）-> (五行, 局名)；否则半合见下半。"""
    s = set(zhi_list)
    for _k, (a, b, c, wx) in SAN_HE.items():
        if {a, b, c} <= s:
            return wx, (ZHI[a] + ZHI[b] + ZHI[c])
    return None


def zhi_banhe(a, b):
    """两地支半合（有局中旺支）：申子/子辰 半合水 等。"""
    for _k, (s1, w, s3, wx) in SAN_HE.items():
        pair = {a, b}
        if pair == {s1, w} or pair == {w, s3}:
            return wx
    return None


def zhi_sanhui(zhi_list):
    s = set(zhi_list)
    for trio, wx in SAN_HUI.items():
        if set(trio) <= s:
            return wx
    return None


def gan_relation(a, b):
    """两天干关系（五合/四冲）。"""
    rel = []
    if (a + 5) % 10 == b:
        rel.append(f"五合(化{GAN_HE[a % 5][1]})")
    if (min(a, b), max(a, b)) in [(x, y) for x, y in GAN_CHONG]:
        rel.append("相冲")
    return rel


# ---------------------------------------------------------------- 建议知识表

WX_FANGWEI = {"木": "东方", "火": "南方", "土": "本地及西南、东北",
              "金": "西方", "水": "北方"}
WX_COLOR = {"木": "绿色、青色", "火": "红色、紫色", "土": "黄色、咖啡色",
            "金": "白色、金银色", "水": "黑色、蓝色"}
WX_NUMBER = {"木": "3、8", "火": "2、7", "土": "5、0", "金": "4、9", "水": "1、6"}
WX_ZANGFU = {"木": "肝、胆、筋络、眼睛", "火": "心、小肠、血压、血液循环",
             "土": "脾、胃、皮肤、消化系统", "金": "肺、大肠、呼吸道、皮肤",
             "水": "肾、膀胱、泌尿系统、骨骼"}
WX_INDUSTRY = {
    "木": "教育培训、出版文创、木材家具、纺织服装、中医药、园艺、纸业",
    "火": "互联网与光电科技、能源电力、餐饮、文化传媒、演艺、美容、照明",
    "土": "房地产、建筑工程、农业畜牧、矿产陶瓷、仓储、中介咨询、物业管理",
    "金": "金融银行、机械制造、汽车五金、司法军警、金属冶炼、精密仪器",
    "水": "贸易物流、交通运输、旅游酒店、水产饮品、传媒广告、流动性强的行业",
}
SHI_SHEN_MEANING = {
    "比肩": "自立同辈、合作竞争", "劫财": "魄力行动、破财风险",
    "食神": "才华口福、温和表达", "伤官": "创新锋芒、恃才傲物",
    "偏财": "流动之财、机会财", "正财": "正当之财、勤俭积累",
    "七杀": "魄力权威、压力挑战", "正官": "名誉地位、规则事业",
    "偏印": "独特悟性、偏门学问", "正印": "学识靠山、贵人庇护",
}
