# -*- coding: utf-8 -*-
"""astro.scoring：量化评分引擎。"""
import math
import pytest
import astro_scoring as S


class TestConstants:
    def test_aspect_nature(self):
        assert S.ASPECT_NATURE == {'拱相': 0.9, '六合': 0.6,
                                   '刑相': -0.6, '对冲': -0.7}

    def test_rating_bands(self):
        assert S.RATING_BANDS[0] == (80, '极佳', '🌟')
        assert S.RATING_BANDS[-1][2] == '⛈'
        th = [b[0] for b in S.RATING_BANDS]
        assert th == sorted(th, reverse=True)


class TestAspectValue:
    def test_harmonious(self):
        assert S.aspect_value('Venus', '拱相') == 0.9
        assert S.aspect_value('Mercury', '六合') == 0.6
        assert S.aspect_value('Mars', '刑相') == -0.6
        assert S.aspect_value('Sun', '对冲') == -0.7

    def test_conjunction_by_benefic(self):
        assert S.aspect_value('Jupiter', '合相') == pytest.approx(0.7)
        assert S.aspect_value('Saturn', '合相') == pytest.approx(-0.63)
        assert S.aspect_value('Mercury', '合相') == pytest.approx(0.0)


class TestNormalize:
    def test_anchor(self):
        assert S.normalize(0.0) == 50

    def test_symmetry_and_bounds(self):
        assert abs(S.normalize(2.0) + S.normalize(-2.0) - 100) <= 1
        assert S.normalize(100.0) <= 100
        assert S.normalize(-100.0) >= 0
        assert S.normalize(3.0) == int(round(50 + 50 * math.tanh(1.0)))

    def test_monotonic(self):
        xs = [-5, -1, 0, 1, 5]
        ys = [S.normalize(x) for x in xs]
        assert ys == sorted(ys)


class TestConfidence:
    def test_empty(self):
        assert S.confidence([]) == 0.40

    def test_driven_by_tightness_not_count(self):
        """置信度看"最响的 5 个相位有多紧"，不是数事件个数。"""
        assert S.confidence([{'orb_factor': 0.5}] * 10) == 0.68
        assert S.confidence([{'orb_factor': 0.8}] * 3) == 0.84
        # 同样 10 个事件，紧的那批更可信
        assert S.confidence([{'orb_factor': 0.9}] * 10) > \
            S.confidence([{'orb_factor': 0.4}] * 10)
        # 数量本身不改变（旧写法会 0.05/个线性顶满）
        assert S.confidence([{'orb_factor': 0.5}] * 10) == \
            S.confidence([{'orb_factor': 0.5}] * 40)

    def test_score_ranking_used_when_present(self):
        events = ([{'orb_factor': 0.2, 'score': 9.0}] +
                  [{'orb_factor': 0.9, 'score': 0.01}] * 10)
        # |score| 最大的那个很松 → 拉低置信度
        assert S.confidence(events) < S.confidence([{'orb_factor': 0.9}] * 5)

    def test_cap(self):
        assert S.confidence([{'orb_factor': 1.0}] * 20) == 0.95


class TestTransitAspects:
    def test_conjunction_math(self):
        ev = S.transit_aspects({'Jupiter': 3.0}, {'Sun': 0.0})
        assert len(ev) == 1
        e = ev[0]
        assert e['transit'] == 'Jupiter' and e['natal'] == 'Sun'
        assert e['name'] == '合相' and e['angle'] == 0
        assert e['orb'] == 3.0
        assert e['orb_factor'] == 0.625
        assert e['value'] == pytest.approx(0.7)
        assert e['weight'] == 0.7
        assert e['score'] == pytest.approx(0.7 * 0.7 * 0.625, abs=1e-3)
        assert set(e) == {'transit', 'natal', 'name', 'symbol', 'angle', 'orb',
                          'orb_factor', 'value', 'weight', 'score'}

    def test_sorted_by_abs_score(self):
        ev = S.transit_aspects({'Jupiter': 3.0}, {'Sun': 0.0, 'Venus': 93.0})
        assert len(ev) == 2
        assert abs(ev[0]['score']) >= abs(ev[1]['score'])
        assert ev[0]['natal'] == 'Venus' and ev[0]['name'] == '刑相'
        assert ev[0]['score'] == pytest.approx(-0.6 * 0.7 * 1.0, abs=1e-3)

    def test_movers_filter(self):
        ev = S.transit_aspects({'Jupiter': 3.0, 'Saturn': 3.0}, {'Sun': 0.0}, movers=['Saturn'])
        assert len(ev) == 1 and ev[0]['transit'] == 'Saturn'


class TestScoreEvents:
    def test_empty(self):
        se = S.score_events([])
        assert se['overall'] == 50
        assert se['overall_rating'] == '平稳'
        assert se['confidence'] == 0.40
        assert se['n_events'] == 0
        assert set(se['domains']) == {'事业', '财富', '爱情', '健康', '学业', '人际'}
        for d, v in se['domains'].items():
            assert v['score'] == 50 and v['n'] == 0

    def test_venus_maps_wealth_and_love(self):
        ev = S.transit_aspects({'Jupiter': 2.0}, {'Venus': 0.0, 'Mars': 200.0})
        assert len(ev) == 1
        se = S.score_events(ev)
        assert se['domains']['财富']['n'] == 1
        assert se['domains']['爱情']['n'] == 1
        assert se['domains']['财富']['score'] > 50
        assert se['n_events'] == 1

    def test_score_bounds(self, demo_chart):
        natal = {n: p['lon'] for n, p in demo_chart['planets'].items()}
        ev = S.transit_aspects({'Jupiter': 30.0, 'Saturn': 210.0}, natal)
        se = S.score_events(ev)
        for d, v in se['domains'].items():
            assert 0 <= v['score'] <= 100
        assert 0 <= se['overall'] <= 100


class TestMerge:
    def test_empty(self):
        m = S.merge_event_batches([])
        assert m['overall'] == 50 and m['confidence'] == 0.40

    def test_single(self):
        se = S.score_events([])
        m = S.merge_event_batches([se])
        assert m['overall'] == se['overall']

    def test_single_is_a_copy(self):
        """单批也不能把入参交出去：forecast 会在返回体上打 time_unknown 标记。"""
        se = S.score_events([])
        m = S.merge_event_batches([se])
        assert m is not se
        m['confidence'] = 0.11
        assert se['confidence'] == 0.40

    def test_averages_raw_not_normalized_score(self):
        evs = S.transit_aspects({'Jupiter': 1.0}, {'Sun': 0.0, 'Venus': 90.0})
        b1 = S.score_events(evs)
        b2 = S.score_events([])
        m = S.merge_event_batches([b1, b2])
        assert m['overall_raw'] == pytest.approx(b1['overall_raw'] / 2)
        assert m['overall'] == S.normalize(m['overall_raw'])
        assert m['domains']['财富']['raw'] == pytest.approx(
            b1['domains']['财富']['raw'] / 2)
        naive = round((b1['overall'] + b2['overall']) / 2)
        assert m['overall'] != naive, '仍在对已归一的分数取平均'
