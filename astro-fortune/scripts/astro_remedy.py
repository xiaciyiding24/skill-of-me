# -*- coding: utf-8 -*-
"""remedy.py — 开运指南：守护石 / 水晶 / 幸运色 / 数字 / 方位 / 金属

双层推导：
  本命层：太阳星座守护石 + 月亮星座情绪石 + 上升星座气场石；
          元素缺失补强（火土风水权重最低者 → 对应色系/晶石）。
  行运层：当前最强行运星（取半年档权重最高事件）→ 当期佩戴建议。
所有推荐标注文化出处（生辰石传统/色彩心理学/晶石文化），仅供文化参考。
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

# ---------------------------------------------------------------- 星座守护配置
SIGN_REMEDY = {
    '白羊座': {'stone': '红玛瑙', 'crystal': '红发晶', 'colors': ['正红', '橘红'],
               'numbers': [1, 9], 'metal': '铁', 'direction': '东方',
               'wear': '红玛瑙手串戴左手（收能量），攻坚日换右手（放能量）'},
    '金牛座': {'stone': '祖母绿', 'crystal': '绿幽灵', 'colors': ['墨绿', '大地棕'],
               'numbers': [2, 6], 'metal': '铜', 'direction': '东北',
               'wear': '绿幽灵吊坠贴身佩戴，求财场景配黄铜饰品'},
    '双子座': {'stone': '玛瑙', 'crystal': '黄水晶', 'colors': ['明黄', '天蓝'],
               'numbers': [3, 5], 'metal': '水银合金', 'direction': '西北',
               'wear': '黄水晶手链配轻薄银饰，谈判日加蓝色丝巾'},
    '巨蟹座': {'stone': '珍珠', 'crystal': '月光石', 'colors': ['月白', '银灰'],
               'numbers': [2, 7], 'metal': '银', 'direction': '北方',
               'wear': '珍珠耳钉/月光石戒指，满月前后净化晶石'},
    '狮子座': {'stone': '红宝石', 'crystal': '太阳石', 'colors': ['金色', '橙黄'],
               'numbers': [1, 4], 'metal': '金', 'direction': '南方',
               'wear': '太阳石或金色腕表，登台/述职日必戴'},
    '处女座': {'stone': '蓝宝石', 'crystal': '萤石', 'colors': ['藏青', '米白'],
               'numbers': [5, 6], 'metal': '铂', 'direction': '西南',
               'wear': '萤石置于工位左手边，蓝宝石戒指助专注'},
    '天秤座': {'stone': '欧泊', 'crystal': '粉晶', 'colors': ['粉', '淡蓝'],
               'numbers': [6, 9], 'metal': '青铜', 'direction': '西方',
               'wear': '粉晶吊坠贴近心口，约会/谈判日佩戴'},
    '天蝎座': {'stone': '石榴石', 'crystal': '黑曜石', 'colors': ['酒红', '黑'],
               'numbers': [8, 0], 'metal': '钢', 'direction': '西北偏北',
               'wear': '黑曜石手链挡负能，重大谈判戴石榴石戒指'},
    '射手座': {'stone': '绿松石', 'crystal': '紫水晶', 'colors': ['宝蓝', '紫'],
               'numbers': [3, 7], 'metal': '锡', 'direction': '东南',
               'wear': '绿松石随身，远行/考试日配紫水晶'},
    '摩羯座': {'stone': '黑玛瑙', 'crystal': '茶晶', 'colors': ['深灰', '驼色'],
               'numbers': [4, 8], 'metal': '铅', 'direction': '北偏东',
               'wear': '茶晶手串稳气场，述职日加黑玛瑙袖扣'},
    '水瓶座': {'stone': '紫水晶', 'crystal': '拉长石', 'colors': ['电光蓝', '银'],
               'numbers': [4, 7], 'metal': '钛', 'direction': '西偏南',
               'wear': '拉长石吊坠，脑暴/路演日佩戴激发灵感'},
    '双鱼座': {'stone': '海蓝宝', 'crystal': '紫锂辉', 'colors': ['海蓝', '薰衣草紫'],
               'numbers': [3, 12], 'metal': '白金', 'direction': '西北偏西',
               'wear': '海蓝宝戒指，创作/冥想日佩戴'},
}

# ---------------------------------------------------------------- 元素补强
ELEMENT_REMEDY = {
    '火': {'meaning': '行动力、热情、自信', 'colors': ['红', '橙', '紫红'],
           'stones': ['红玛瑙', '石榴石', '太阳石'],
           'advice': '多晒太阳与运动，穿戴暖色，早餐吃温热食物，主动发起一件事'},
    '土': {'meaning': '稳定、务实、落地力', 'colors': ['棕', '黄', '大地色'],
           'stones': ['黄水晶', '虎眼石', '茶晶'],
           'advice': '整理房间与账目，赤脚踩地，佩戴大地色系，给计划写死节点'},
    '风': {'meaning': '沟通、思维、人际连接', 'colors': ['天蓝', '白', '薄荷绿'],
           'stones': ['海蓝宝', '白水晶', '萤石'],
           'advice': '多开口表达与写作，参加社群活动，工位保持通风'},
    '水': {'meaning': '情绪、直觉、疗愈力', 'colors': ['海蓝', '银白', '深紫'],
           'stones': ['月光石', '海蓝宝', '紫水晶'],
           'advice': '亲近水域（泡澡/游泳/湖边散步），写情绪日记，保证睡眠'},
}

# ---------------------------------------------------------------- 行运星 → 当期佩戴
TRANSIT_REMEDY = {
    'Sun': {'wear': '金色饰品/太阳石', 'why': '行运太阳当值：增强存在感与领导力'},
    'Moon': {'wear': '月光石/珍珠', 'why': '行运月亮当值：安抚情绪、提升直觉'},
    'Mercury': {'wear': '萤石/海蓝宝', 'why': '行运水星当值：助力沟通签约与考试'},
    'Venus': {'wear': '粉晶/祖母绿', 'why': '行运金星当值：催旺桃花与财运'},
    'Mars': {'wear': '红玛瑙/石榴石', 'why': '行运火星当值：提升行动力，化解冲撞'},
    'Jupiter': {'wear': '紫水晶/黄水晶', 'why': '行运木星当值：放大机遇与贵人缘'},
    'Saturn': {'wear': '茶晶/黑玛瑙', 'why': '行运土星当值：稳根基、抗压力'},
    'Uranus': {'wear': '拉长石/钛饰', 'why': '行运天王星当值：拥抱变化、激发创新'},
    'Neptune': {'wear': '海蓝宝/月光石', 'why': '行运海王星当值：静心防迷雾、助灵感'},
    'Pluto': {'wear': '黑曜石/石榴石', 'why': '行运冥王星当值：护持深度转化期'},
}

# 行星 → 幸运数字/色彩（日运幸运物用）
PLANET_LUCKY = {
    'Sun': {'number': 1, 'color': '金色'}, 'Moon': {'number': 2, 'color': '银色'},
    'Mercury': {'number': 5, 'color': '薄荷绿'}, 'Venus': {'number': 6, 'color': '粉色'},
    'Mars': {'number': 9, 'color': '红色'}, 'Jupiter': {'number': 3, 'color': '宝蓝'},
    'Saturn': {'number': 8, 'color': '深灰'}, 'Uranus': {'number': 4, 'color': '电光蓝'},
    'Neptune': {'number': 7, 'color': '海蓝'}, 'Pluto': {'number': 0, 'color': '黑色'},
}


def natal_remedy(chart: dict) -> dict:
    """本命层开运：三大星座守护石 + 元素缺失补强。"""
    planets = chart['planets']
    sun_sign = planets['Sun']['sign']
    moon_sign = planets['Moon']['sign']
    asc_sign = chart.get('asc_sign')
    bal = chart['balance']
    lacking = bal['lacking_element']
    dominant = bal['dominant_element']
    out = {
        'sun': {'sign': sun_sign, **SIGN_REMEDY[sun_sign]},
        'moon': {'sign': moon_sign, **SIGN_REMEDY[moon_sign]},
        'asc': ({'sign': asc_sign, **SIGN_REMEDY[asc_sign]} if asc_sign else None),
        'element_boost': {
            'element': lacking, 'pct': bal['element'][lacking]['pct'],
            **ELEMENT_REMEDY[lacking]},
        'element_note': (f'本命{dominant}元素最强（{bal["element"][dominant]["pct"]}%），'
                         f'{lacking}元素最弱（{bal["element"][lacking]["pct"]}%）→ '
                         f'宜补{lacking}（{ELEMENT_REMEDY[lacking]["meaning"]}）'),
    }
    return out


def transit_remedy(forecasts: dict) -> dict:
    """行运层开运：取半年档绝对分最高的行运星 → 当期佩戴建议 + 幸运数/色。"""
    half = (forecasts or {}).get('half_year') or {}
    events = (half.get('key_events') or [])
    planet = None
    if events:
        # key_events 已按紧度×影响排序，取第一条的行运星
        planet = events[0].get('transit')
    if not planet:
        return {'planet': None, 'wear': SIGN_REMEDY_DEFAULT, 'lucky': None,
                'why': '当前无强紧密行运相位，佩戴本命守护石即可'}
    tr = TRANSIT_REMEDY.get(planet, {})
    lucky = PLANET_LUCKY.get(planet, {})
    return {'planet': planet, 'wear': tr.get('wear', ''),
            'why': tr.get('why', ''), 'lucky': lucky}


SIGN_REMEDY_DEFAULT = '本命太阳星座守护石'


def full_remedy(chart: dict, forecasts: dict = None) -> dict:
    """开运总装：本命层 + 行运层 + 当日幸运物。"""
    natal = natal_remedy(chart)
    transit = transit_remedy(forecasts or {})
    return {'natal': natal, 'transit': transit,
            'summary': {
                '主守护石': natal['sun']['stone'],
                '情绪守护石': natal['moon']['stone'],
                '气场守护石': (natal['asc']['stone'] if natal['asc'] else '（未知时辰）'),
                '当期佩戴': transit.get('wear') or SIGN_REMEDY_DEFAULT,
                '幸运色': natal['sun']['colors'] + [c for c in
                        natal['element_boost']['colors'] if c not in natal['sun']['colors']][:1],
                '幸运数字': natal['sun']['numbers'],
                '开运方位': natal['sun']['direction'],
                '守护金属': natal['sun']['metal'],
            }}
