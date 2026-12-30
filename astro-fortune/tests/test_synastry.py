# -*- coding: utf-8 -*-
"""astro.synastry：情侣合盘引擎（交叉相位/四维评分/元素化学/渲染）。"""
import json
import types

import pytest

import astro_chart as chart
import astro_ephemeris as ep
import astro_synastry as S


@pytest.fixture(scope='session')
def chart_b():
    """1992-11-03 09:15 上海 → UT 儒略日排盘。"""
    jd = ep.julian_day(1992, 11, 3, 9.25 - 8)
    return chart.natal_chart(jd, 31.2304, 121.4737)


@pytest.fixture(scope='session')
def chart_b_untimed():
    """同 B 时刻但时辰未知（宫位/上升缺席）。"""
    jd = ep.julian_day(1992, 11, 3, 9.25 - 8)
    return chart.natal_chart(jd, 31.2304, 121.4737, birth_time_known=False)


def _profile(name, birth, time_, city):
    import astro_cli
    return astro_cli.build_profile(types.SimpleNamespace(
        name=name, birth=birth, time=time_, no_time=False, city=city,
        lat=None, lon=None, gender=''))


@pytest.fixture(scope='session')
def syn_data(demo_chart, chart_b):
    pa = _profile('A', '1990-05-20', '14:30', '北京')
    pb = _profile('B', '1992-11-03', '09:15', '上海')
    return S.full_synastry(pa, pb, demo_chart, chart_b)


class TestInterAspects:
    def test_self_chart_all_conjunction(self, demo_chart):
        events = S.inter_aspects(demo_chart, demo_chart)
        conj = [e for e in events if e['name'] == '合相']
        for planet in ep.PLANETS:
            same = [e for e in conj if e['a'] == planet and e['b'] == planet]
            assert same and same[0]['orb'] == 0.0

    def test_orb_within_bounds(self, demo_chart, chart_b):
        from astro_chart import ASPECTS
        for e in S.inter_aspects(demo_chart, chart_b):
            assert e['orb'] <= ASPECTS[e['angle']][1]
            assert 0.0 <= e['orb_factor'] <= 1.0

    def test_event_keys(self, demo_chart, chart_b):
        e = S.inter_aspects(demo_chart, chart_b)[0]
        assert {'a', 'b', 'name', 'symbol', 'angle', 'orb', 'orb_factor'} <= set(e)

    def test_asc_only_when_both_timed(self, demo_chart, chart_b_untimed):
        for e in S.inter_aspects(demo_chart, chart_b_untimed):
            assert e['a'] in ep.PLANETS and e['b'] in ep.PLANETS
        self_conj = S.inter_aspects(demo_chart, demo_chart)
        assert any(e['a'] == 'ASC' and e['b'] == 'ASC' for e in self_conj)
        assert any(e['a'] == 'MC' and e['b'] == 'MC' for e in self_conj)

    def test_sorted_by_orb_factor(self, demo_chart, chart_b):
        events = S.inter_aspects(demo_chart, chart_b)
        factors = [e['orb_factor'] for e in events]
        assert factors == sorted(factors, reverse=True)


class TestSynastryValue:
    def test_conjunction_by_benefic_pair(self):
        assert S.synastry_value('Venus', 'Jupiter', '合相') == pytest.approx(0.57)
        assert S.synastry_value('Saturn', 'Mars', '合相') == pytest.approx(-0.42)

    def test_passthrough_nature(self):
        assert S.synastry_value('Sun', 'Moon', '拱相') == 0.9
        assert S.synastry_value('Sun', 'Moon', '六合') == 0.6
        assert S.synastry_value('Sun', 'Moon', '刑相') == -0.6
        assert S.synastry_value('Sun', 'Moon', '对冲') == -0.7

    def test_pair_matched_unordered(self):
        assert S._pair_matched('Sun', 'Moon', ('Moon', 'Sun'))
        assert S._pair_matched('Moon', 'Sun', ('Moon', 'Sun'))
        assert not S._pair_matched('Sun', 'Mars', ('Moon', 'Sun'))


class TestScoreDimensions:
    def test_keys_and_bounds(self, syn_data):
        assert set(syn_data['dims']) == set(S.DIM_ORDER)
        for d in S.DIM_ORDER:
            assert 0 <= syn_data['dims'][d]['score'] <= 100

    def test_unordered_pair_counted(self):
        ev = [{'a': 'Sun', 'b': 'Moon', 'name': '拱相', 'symbol': '△',
               'angle': 120, 'orb': 0.0, 'orb_factor': 1.0}]
        dims = S.score_dimensions(ev)
        assert dims['亲密']['n'] == 1
        assert dims['亲密']['raw'] == pytest.approx(0.9)
        assert all(dims[k]['n'] == 0 for k in ('沟通', '稳定', '激情'))
        ev_rev = [dict(ev[0], a='Moon', b='Sun')]
        assert S.score_dimensions(ev_rev)['亲密']['raw'] == pytest.approx(0.9)

    def test_passion_spark_bonus(self):
        ev = [{'a': 'Venus', 'b': 'Mars', 'name': '刑相', 'symbol': '□',
               'angle': 90, 'orb': 0.0, 'orb_factor': 1.0}]
        raw = S.score_dimensions(ev)['激情']['raw']
        assert raw == pytest.approx(-0.6 + S.SPARK_FACTOR * 0.6)

    def test_stability_no_spark(self):
        ev = [{'a': 'Saturn', 'b': 'Sun', 'name': '刑相', 'symbol': '□',
               'angle': 90, 'orb': 0.0, 'orb_factor': 1.0}]
        assert S.score_dimensions(ev)['稳定']['raw'] == pytest.approx(-0.6)

    def test_empty_events_neutral(self):
        dims = S.score_dimensions([])
        assert all(dims[d]['score'] == 50 for d in S.DIM_ORDER)


class TestBand:
    @pytest.mark.parametrize('score,label', [(85, '灵魂共振'), (70, '默契顺遂'),
                                             (55, '平稳互补'), (40, '磨合成长'),
                                             (20, '张力考验')])
    def test_thresholds(self, score, label):
        assert S.band_of(score)[0] == label

    def test_bounds(self):
        assert S.band_of(100)[0] == '灵魂共振'
        assert S.band_of(0)[0] == '张力考验'


def _mini_chart(element, sun, moon, asc=None):
    return {'balance': {'dominant_element': element},
            'planets': {'Sun': {'sign': sun}, 'Moon': {'sign': moon}},
            'asc_sign': asc}


class TestElementChemistry:
    def test_complementary(self):
        ca = _mini_chart('火', '白羊座', '狮子座', '射手座')
        cb = _mini_chart('风', '双子座', '天秤座', '水瓶座')
        chem = S.element_chemistry(ca, cb)
        assert chem['label'] == '风助火势'
        assert chem['affinity'] == 0.80
        assert chem['sun']['a'] == '白羊座' and chem['sun']['b'] == '双子座'
        assert chem['asc']['label'] == '风助火势'
        assert chem['asc']['affinity'] == 0.80

    def test_same_element(self):
        chem = S.element_chemistry(_mini_chart('土', '金牛座', '处女座'),
                                   _mini_chart('土', '摩羯座', '金牛座'))
        assert chem['label'] == '同壤生根'
        assert chem['affinity'] == 0.90
        assert 'asc' not in chem

    def test_note_present(self):
        chem = S.element_chemistry(_mini_chart('水', '巨蟹座', '双鱼座'),
                                   _mini_chart('火', '白羊座', '狮子座'))
        assert chem['note']
        assert chem['label'] == '水火之间'


class TestPairNote:
    def test_known_pairs(self):
        for pair in [('Sun', 'Moon'), ('Venus', 'Mars'), ('Mars', 'Venus')]:
            note = S.pair_note(*pair)
            assert note and note[0] in ('吉', '课', '中性')
            assert note[1]

    def test_unknown_pair_falls_back(self):
        assert S.pair_note('Uranus', 'Neptune') is None


class TestFullSynastry:
    def test_required_keys(self, syn_data):
        for k in ('version', 'generated', 'profile_a', 'profile_b', 'aspects',
                  'dims', 'overall', 'overall_label', 'overall_icon',
                  'confidence', 'n_events', 'highlights', 'element', 'advice',
                  'disclaimer'):
            assert k in syn_data

    def test_deterministic(self, demo_chart, chart_b):
        pa = _profile('A', '1990-05-20', '14:30', '北京')
        pb = _profile('B', '1992-11-03', '09:15', '上海')
        assert (S.full_synastry(pa, pb, demo_chart, chart_b)
                == S.full_synastry(pa, pb, demo_chart, chart_b))

    def test_confidence_bounds(self, syn_data):
        assert 0.40 <= syn_data['confidence'] <= 0.95

    def test_unknown_time_penalty(self, demo_chart, chart_b, chart_b_untimed):
        pa = _profile('A', '1990-05-20', '14:30', '北京')
        pb = _profile('B', '1992-11-03', '09:15', '上海')
        timed = S.full_synastry(pa, pb, demo_chart, chart_b)
        untimed = S.full_synastry(pa, pb, demo_chart, chart_b_untimed)
        assert untimed['confidence'] == round(timed['confidence'] * 0.8, 2)
        assert not untimed['profile_b']['time_known']

    def test_overall_and_label(self, syn_data):
        assert 0 <= syn_data['overall'] <= 100
        assert syn_data['overall_label'] in {b[1] for b in S.SYNASTRY_BANDS}

    def test_highlights_capped(self, syn_data):
        assert len(syn_data['highlights']['positives']) <= 5
        assert len(syn_data['highlights']['tensions']) <= 5

    def test_advice_three(self, syn_data):
        assert len(syn_data['advice']) == 3
        assert all(isinstance(a, str) and a for a in syn_data['advice'])

    def test_profiles_summary(self, syn_data):
        pa = syn_data['profile_a']
        assert pa['sun'] == '金牛座' and pa['birth'] == '1990-05-20'
        assert pa['time_known'] is True
        assert pa['birth_time'] == '14:30'


class TestRender:
    def test_markdown_sections(self, syn_data):
        from astro_report import render_synastry_markdown
        md = render_synastry_markdown(syn_data)
        assert '# A × B 情侣合盘' in md
        assert '合盘总评' in md and '元素化学' in md and '相处建议' in md
        assert '关系亮点' in md and '磨合暗点' in md
        assert 'type: astro_synastry' in md
        assert '不构成医疗、法律、投资或任何现实决策依据' in md

    def test_markdown_unknown_time_note(self, demo_chart, chart_b_untimed):
        from astro_report import render_synastry_markdown
        pa = _profile('A', '1990-05-20', '14:30', '北京')
        pb = _profile('B', '1992-11-03', '09:15', '上海')
        data = S.full_synastry(pa, pb, demo_chart, chart_b_untimed)
        assert '时辰' in render_synastry_markdown(data)

    def test_json(self, syn_data):
        from astro_report import render_synastry_json
        out = json.loads(render_synastry_json(syn_data))
        assert out['overall'] == syn_data['overall']
        assert set(out['dims']) == set(S.DIM_ORDER)
        assert '不构成' in out['disclaimer']

    def test_sign_echo(self, syn_data):
        text = S.sign_echo_text(syn_data)
        assert 'A · A' in text and 'B · B' in text
        assert '太阳互照' in text
