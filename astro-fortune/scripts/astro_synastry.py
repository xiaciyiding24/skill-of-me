# -*- coding: utf-8 -*-
"""synastry.py — 情侣合盘（双人本命盘交叉相位与四维关系评分）

模型（原创建模于经典占星著作的关系分析框架）：
  交叉相位：A 盘 12 点（10 行星 + 时辰已知时的 ASC/MC）× B 盘 12 点，
  容许度与本命盘一致（合 8°/冲 8°/刑 6°/拱 6°/六合 4°）。
  四维评分 raw = Σ 配对轴 × 相位性质 × 容许度紧度 → tanh 归一 0-100：
    亲密(0.30)：日月互动与情感共振（被看见、被安放）
    沟通(0.25)：水星对话质量与心智同频（聊得来、说得通）
    稳定(0.20)：土星承诺与四轴咬合（能否长久落地）
    激情(0.25)：金火化学与吸引力（心动、欲望与张力）
  激情维度的刑/冲相位额外计入「张力火花」加成：负向摩擦计分不变，
  另按 |性质分|×0.25 加正项——金火刑冲是经典的心动引擎，不宜只算减分。
置信度：紧相位（orb_factor≥0.6）数量决定（同 scoring），任一方时辰未知 ×0.8。
"""
from __future__ import annotations

import datetime
import sys

sys.dont_write_bytecode = True

from astro___init__ import __version__  # noqa: E402
import astro_ephemeris as ep  # noqa: E402
from astro_ephemeris import PLANET_CN  # noqa: E402
from astro_chart import ASPECTS, SIGN_ELEMENT  # noqa: E402
from astro_knowledge import ASPECT_MEANINGS, DISCLAIMER, SIGN_PROFILES  # noqa: E402
from astro_scoring import (ASPECT_NATURE, TRANSIT_THEMES, confidence,  # noqa: E402
                           normalize, rating_of)

# ---------------------------------------------------------------- 维度定义
# pairs 为无序配对：('Sun','Moon') 同时命中 A.日-B.月 与 A.月-B.日 两个方向
SYNASTRY_DIMS = {
    '亲密': {'weight': 0.30, 'icon': '💞',
             'desc': '日月互动与情感共振：被看见、被安放的程度',
             'pairs': [('Sun', 'Moon'), ('Moon', 'Moon'), ('Sun', 'Sun'),
                       ('Venus', 'Moon'), ('Sun', 'Venus')]},
    '沟通': {'weight': 0.25, 'icon': '💬',
             'desc': '水星对话质量与心智同频：聊得来、说得通',
             'pairs': [('Mercury', 'Mercury'), ('Mercury', 'Moon'),
                       ('Mercury', 'Sun'), ('Mercury', 'ASC'),
                       ('Mercury', 'Jupiter')]},
    '稳定': {'weight': 0.20, 'icon': '🏛️',
             'desc': '土星承诺与四轴咬合：能否长久落地',
             'pairs': [('Saturn', 'Sun'), ('Saturn', 'Moon'), ('Saturn', 'Saturn'),
                       ('Saturn', 'ASC'), ('ASC', 'ASC'), ('MC', 'Sun')]},
    '激情': {'weight': 0.25, 'icon': '🔥',
             'desc': '金火化学与吸引力：心动、欲望与张力',
             'pairs': [('Venus', 'Mars'), ('Mars', 'Mars'), ('Venus', 'Venus'),
                       ('Mars', 'Moon'), ('Pluto', 'Venus')]},
}
DIM_ORDER = ['亲密', '沟通', '稳定', '激情']

HARD_ASPECTS = ('刑相', '对冲')
SPARK_FACTOR = 0.25            # 激情维度硬相位的「张力火花」加成系数

SYNASTRY_BANDS = [
    (80, '灵魂共振', '💞'), (65, '默契顺遂', '💕'), (50, '平稳互补', '🤝'),
    (35, '磨合成长', '🌦'), (0, '张力考验', '⚡'),
]


def band_of(score: float):
    """合盘总分 → (档位, 图标)。"""
    for low, label, icon in SYNASTRY_BANDS:
        if score >= low:
            return label, icon
    return '张力考验', '⚡'


# ---------------------------------------------------------------- 交叉相位
def chart_points(c: dict) -> dict:
    """本命盘 → 参与合盘的点集 {名: 黄经}；ASC/MC 仅双方时辰都已知时由调用方加入。"""
    return {n: p['lon'] for n, p in c['planets'].items()}


def inter_aspects(ca: dict, cb: dict):
    """A 盘点 × B 盘点交叉相位。返回 [{a,b,name,symbol,angle,orb,orb_factor}]，
    按容许度紧度降序。ASC/MC 仅在两张盘的时辰都已知时参与。"""
    pts_a = chart_points(ca)
    pts_b = chart_points(cb)
    both_timed = ca.get('time_known') and cb.get('time_known')
    if both_timed:
        pts_a['ASC'], pts_a['MC'] = ca['asc'], ca['mc']
        pts_b['ASC'], pts_b['MC'] = cb['asc'], cb['mc']
    events = []
    for na, la in pts_a.items():
        for nb, lb in pts_b.items():
            sep = abs(ep.ang_diff(la, lb))
            for ang, (nm, orb_max, sym) in ASPECTS.items():
                orb = abs(sep - ang)
                if orb > orb_max:
                    continue
                events.append({'a': na, 'b': nb, 'name': nm, 'symbol': sym,
                               'angle': ang, 'orb': round(orb, 2),
                               'orb_factor': round(1 - orb / orb_max, 3)})
                break
    events.sort(key=lambda e: -e['orb_factor'])
    return events


def synastry_value(planet_a: str, planet_b: str, aspect_name: str) -> float:
    """合盘相位性质分：合相按双方行星吉凶度均值（承 scoring 口径），
    其余同 scoring.ASPECT_NATURE。"""
    if aspect_name == '合相':
        ba = TRANSIT_THEMES.get(planet_a, {}).get('benefic', 0.0)
        bb = TRANSIT_THEMES.get(planet_b, {}).get('benefic', 0.0)
        return round(0.6 * (ba + bb) / 2.0, 4)
    return ASPECT_NATURE.get(aspect_name, 0.0)


def _pair_matched(a: str, b: str, pair) -> bool:
    return (a, b) == pair or (b, a) == pair


def score_dimensions(events):
    """交叉相位 → 四维评分。返回 {维度: {'score','rating','icon','raw','n'}}。"""
    dims = {}
    for dim in DIM_ORDER:
        cfg = SYNASTRY_DIMS[dim]
        raw, n = 0.0, 0
        for e in events:
            if not any(_pair_matched(e['a'], e['b'], p) for p in cfg['pairs']):
                continue
            v = synastry_value(e['a'], e['b'], e['name'])
            contrib = v * e['orb_factor']
            if dim == '激情' and e['name'] in HARD_ASPECTS:
                contrib += SPARK_FACTOR * abs(v) * e['orb_factor']
            raw += contrib
            n += 1
        s = normalize(raw)
        label, icon = rating_of(s)
        dims[dim] = {'score': s, 'rating': label, 'icon': cfg['icon'],
                     'raw': round(raw, 4), 'n': n}
    return dims


# ---------------------------------------------------------------- 元素化学
ELEMENT_CHEMISTRY = {
    ('火', '火'): ('同焰共振', 0.90, '两个都是行动派，热来得快；要学会轮流添柴而不是抢火把。'),
    ('土', '土'): ('同壤生根', 0.90, '同样务实长情，把日子过成复利；注意给关系留点意外惊喜。'),
    ('风', '风'): ('同频气流', 0.90, '聊不完的话是最好的黏合剂；记得话题之外也要落到行动。'),
    ('水', '水'): ('同源深流', 0.90, '情绪同频到一句话都不用说完；警惕一起涨潮时的情绪共振。'),
    ('火', '风'): ('风助火势', 0.80, '一个点火一个扇风，是彼此的灵感与燃料；别让火烧成失控的野火。'),
    ('土', '水'): ('水润土固', 0.80, '水给土柔软，土给水堤岸，互补的经典组合；排水与蓄水要商量。'),
    ('火', '土'): ('火炼真金', 0.55, '一个想冲一个想稳，节奏差异明显；把差异当分工而不是对抗。'),
    ('火', '水'): ('水火之间', 0.45, '吸引力与蒸发感并存；需要刻意练习用对方的语言表达在意。'),
    ('风', '土'): ('风土磨合', 0.55, '一个在天上想，一个在地上做；把想法落地方案是你们的合体技能。'),
    ('风', '水'): ('风水起浪', 0.50, '风搅动水的情绪，水让风琢磨不透；多给彼此解释的耐心。'),
}


def _chem_key(ea: str, eb: str):
    if (ea, eb) in ELEMENT_CHEMISTRY:
        return ea, eb
    if (eb, ea) in ELEMENT_CHEMISTRY:
        return eb, ea
    return None


def _pair_chem(e1: str, e2: str):
    """元素对 → (label, affinity, note)；同元素默认同源共振。"""
    k = _chem_key(e1, e2)
    if k is None:
        return '同元共振', 0.90, '主导元素同源，天然默契度高。'
    return ELEMENT_CHEMISTRY[k]


def element_chemistry(ca: dict, cb: dict) -> dict:
    """主导元素 + 太阳/月亮/上升互照的元素化学。"""
    ea = ca['balance']['dominant_element']
    eb = cb['balance']['dominant_element']
    pa = ca['planets']['Sun']['sign']
    pb = cb['planets']['Sun']['sign']
    ma = ca['planets']['Moon']['sign']
    mb = cb['planets']['Moon']['sign']

    def _echo(e1, e2):
        label, aff, _n = _pair_chem(e1, e2)
        return {'label': label, 'affinity': aff}

    label, affinity, note = _pair_chem(ea, eb)
    out = {'element_a': ea, 'element_b': eb, 'label': label,
           'affinity': affinity, 'note': note,
           'sun': {'a': pa, 'b': pb, **_echo(SIGN_ELEMENT[pa], SIGN_ELEMENT[pb])},
           'moon': {'a': ma, 'b': mb, **_echo(SIGN_ELEMENT[ma], SIGN_ELEMENT[mb])}}
    if ca.get('asc_sign') and cb.get('asc_sign'):
        out['asc'] = {'a': ca['asc_sign'], 'b': cb['asc_sign'],
                      **_echo(SIGN_ELEMENT[ca['asc_sign']], SIGN_ELEMENT[cb['asc_sign']])}
    return out


# ---------------------------------------------------------------- 配对解读
# 经典关系配对轴注解（tone: 吉/课/中性），未列出的用 ASPECT_MEANINGS 通用释义
PAIR_NOTES = {
    ('Sun', 'Moon'): ('吉', '日月相映——亲密关系的黄金指标：一个人的意志正好安放另一个人的情绪。'),
    ('Venus', 'Mars'): ('吉', '金火化学——吸引力的引擎：爱的语言撞上欲望的节奏，火花自带。'),
    ('Moon', 'Moon'): ('中性', '月月同频——情绪安全感是否同路：涨潮退潮的节拍一致则无比安心。'),
    ('Mercury', 'Mercury'): ('中性', '水水对话——沟通频道：同频时聊天到天亮，错频时各说各的频道。'),
    ('Saturn', 'Sun'): ('课', '土日之课——承诺与压制的一线之隔：一方给结构，一方要自由。'),
    ('Saturn', 'Moon'): ('课', '土月之压——情感的责任课题：拥抱前先学会给彼此的脆弱留位置。'),
    ('Mars', 'Mars'): ('中性', '火火相撞——行动节奏与吵架模式：干架快和好也快，记得设安全词。'),
    ('Venus', 'Venus'): ('吉', '金金同调——审美与爱的语言：喜欢的东西相似，约会不愁选。'),
    ('Sun', 'Sun'): ('中性', '日日互照——自我认同的共鸣或较劲：照见彼此，也容易抢聚光灯。'),
    ('ASC', 'ASC'): ('中性', '上升呼应——初见气场：第一印象就互相对味的一对。'),
    ('Jupiter', 'Venus'): ('吉', '木金互馈——彼此的幸运放大器：在一起后运势都会变好的组合。'),
    ('Pluto', 'Venus'): ('课', '冥金深渊——极致吸引与占有：爱得深也攥得紧，松手是必修课。'),
    ('Mercury', 'Moon'): ('吉', '水月通心——用语言接住情绪：能把感受说清楚的沟通，是关系的保险丝。'),
}


def pair_note(a: str, b: str):
    return PAIR_NOTES.get((a, b)) or PAIR_NOTES.get((b, a))


def _cn(name: str) -> str:
    return PLANET_CN.get(name, name)


# ---------------------------------------------------------------- 总装
def _advices(dims, events, element) -> list:
    """三条相处建议：最弱维度 + 最紧硬相位 + 元素化学，各出一条（原创）。"""
    out = []
    weakest = min(DIM_ORDER, key=lambda d: dims[d]['score'])
    tips = {'亲密': '亲密分最低：多创造「被看见」的时刻——认真听对方讲完一件小事，比送礼有用。',
            '沟通': '沟通分最低：约定「复盘暗号」，情绪上头时先暂停，24 小时内必须把话摊开说。',
            '稳定': '稳定分最低：给关系造一点确定性的仪式（固定的约会日/共同的储蓄计划），承诺要落地。',
            '激情': '激情分最低：把新鲜感排进日程——一起学一样新东西，比重复的烛光晚餐更有效。'}
    out.append(tips[weakest])
    hard = [e for e in events if e['name'] in HARD_ASPECTS and e['orb_factor'] >= 0.5]
    if hard:
        e = hard[0]
        out.append(f"最紧的一课是「{_cn(e['a'])}刑冲{_cn(e['b'])}」"
                   f"（容许度 {e['orb']:.1f}°）：这条轴上的摩擦是成长引擎，"
                   '别争对错，改成轮流当对方这门课的老师。')
    else:
        out.append('没有紧的刑冲相位：关系底色温和，注意别把「没矛盾」过成「没火花」，主动制造张力游戏。')
    out.append(f"元素化学「{element['label']}」：{element['note']}")
    return out


def full_synastry(profile_a: dict, profile_b: dict, ca: dict, cb: dict) -> dict:
    """合盘总装。返回含四维评分/总分/置信度/亮点与暗点/元素化学/建议的完整结构。"""
    events = inter_aspects(ca, cb)
    dims = score_dimensions(events)
    overall_raw = sum(SYNASTRY_DIMS[d]['weight'] * dims[d]['raw'] for d in DIM_ORDER)
    overall = normalize(overall_raw)
    label, icon = band_of(overall)
    conf = confidence(events)
    if not (ca.get('time_known') and cb.get('time_known')):
        conf = round(conf * 0.8, 2)
    element = element_chemistry(ca, cb)

    def _with_value(e):
        v = synastry_value(e['a'], e['b'], e['name'])
        return {**e, 'value': v, 'score': round(v * e['orb_factor'], 4)}

    valued = [_with_value(e) for e in events]
    positives = sorted([e for e in valued if e['score'] > 0.05],
                       key=lambda e: -e['score'])[:5]
    tensions = sorted([e for e in valued if e['score'] < -0.05],
                      key=lambda e: e['score'])[:5]

    def _deco(lst):
        out = []
        for e in lst:
            note = pair_note(e['a'], e['b'])
            out.append({**e, 'a_cn': _cn(e['a']), 'b_cn': _cn(e['b']),
                        'nature': ASPECT_MEANINGS[e['name']]['nature'],
                        'note': note[1] if note else
                        ASPECT_MEANINGS[e['name']]['meaning']})
        return out

    return {
        'version': __version__,
        'generated': datetime.date.today().isoformat(),
        'profile_a': _profile_summary(profile_a, ca),
        'profile_b': _profile_summary(profile_b, cb),
        'aspects': valued,
        'dims': dims,
        'overall': overall, 'overall_label': label, 'overall_icon': icon,
        'confidence': conf, 'n_events': len(events),
        'highlights': {'positives': _deco(positives), 'tensions': _deco(tensions)},
        'element': element,
        'advice': _advices(dims, events, element),
        'disclaimer': DISCLAIMER,
    }


def _profile_summary(profile: dict, c: dict) -> dict:
    return {'name': profile.get('name') or '用户', 'birth': profile.get('birth'),
            'birth_time': profile.get('birth_time') or '', 'city': profile.get('city'),
            'birth_note': profile.get('birth_note', '公历'),
            'time_known': bool(c.get('time_known')),
            'sun': c['planets']['Sun']['sign'], 'moon': c['planets']['Moon']['sign'],
            'asc': c.get('asc_sign') or '',
            'dominant_element': c['balance']['dominant_element']}


def sign_echo_text(data: dict) -> str:
    """大三元互照的一句话档案（报告用）。"""
    lines = []
    for who, p in (('A', data['profile_a']), ('B', data['profile_b'])):
        big3 = f"太阳{p['sun']}／月亮{p['moon']}" + (f"／上升{p['asc']}" if p['asc'] else '')
        lines.append(f"- **{who} · {p['name']}**：{big3}（{p['birth']} {p['birth_time'] or '时辰未知'}，{p['city']}）")
    pa, pb = SIGN_PROFILES[data['profile_a']['sun']], SIGN_PROFILES[data['profile_b']['sun']]
    lines.append(f"- **人格底色**：{_cn('Sun')}{data['profile_a']['sun']}（{pa['keywords'][0]}型）"
                 f" × {data['profile_b']['sun']}（{pb['keywords'][0]}型）——"
                 f"太阳互照「{data['element']['sun']['label']}」（契合度 {data['element']['sun']['affinity']:.0%}）")
    return '\n'.join(lines)
