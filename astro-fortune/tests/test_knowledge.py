# -*- coding: utf-8 -*-
"""astro.knowledge：权威知识体系数据完整性。"""
import astro_chart as chart_mod
import astro_ephemeris as ep
import astro_knowledge as K


class TestSignProfiles:
    FIELDS = ('keywords', 'ruler', 'element', 'mode', 'personality', 'strengths',
              'challenges', 'love', 'career', 'wealth', 'health')

    def test_twelve_signs(self):
        assert len(K.SIGN_PROFILES) == 12
        assert set(K.SIGN_PROFILES) == set(chart_mod.SIGNS)

    def test_fields_complete(self):
        for sign, p in K.SIGN_PROFILES.items():
            for f in self.FIELDS:
                assert p.get(f), f'{sign} 缺字段 {f}'

    def test_consistency_with_chart_maps(self):
        for sign, p in K.SIGN_PROFILES.items():
            assert p['element'] == chart_mod.SIGN_ELEMENT[sign]
            assert p['mode'] == chart_mod.SIGN_MODE[sign]


class TestPlanetHouseAspect:
    def test_planet_meanings(self):
        assert len(K.PLANET_MEANINGS) == 10
        for name in ep.PLANETS:
            m = K.PLANET_MEANINGS[name]
            assert m['cn'] and m['domain'] and m['meaning']

    def test_house_meanings(self):
        assert set(K.HOUSE_MEANINGS) == set(range(1, 13))
        for h, v in K.HOUSE_MEANINGS.items():
            assert len(v) == 3

    def test_aspect_meanings(self):
        assert set(K.ASPECT_MEANINGS) == {'合相', '六合', '刑相', '拱相', '对冲'}
        for name, m in K.ASPECT_MEANINGS.items():
            assert m['nature'] and m['meaning'] and m['advice']


class TestTransitThemes:
    EXACT = {'Sun': (1.0, 0.3), 'Moon': (1.0, 0.2), 'Mercury': (0.8, 0.0),
             'Venus': (0.8, 0.9), 'Mars': (0.8, -0.5), 'Jupiter': (0.7, 1.0),
             'Saturn': (0.7, -0.9), 'Uranus': (0.5, -0.2), 'Neptune': (0.5, -0.1),
             'Pluto': (0.5, -0.4)}

    def test_weights_benefics(self):
        assert set(K.TRANSIT_THEMES) == set(ep.PLANETS)
        for name, (w, b) in self.EXACT.items():
            assert K.TRANSIT_THEMES[name]['weight'] == w, name
            assert K.TRANSIT_THEMES[name]['benefic'] == b, name

    def test_cn_and_theme(self):
        for name, t in K.TRANSIT_THEMES.items():
            assert t['cn'].startswith('行运')
            assert t['theme']


class TestDomainPoints:
    def test_labels(self):
        assert K.DOMAIN_LABELS == ['事业', '财富', '爱情', '健康', '学业', '人际']
        assert set(K.DOMAIN_POINTS) == set(K.DOMAIN_LABELS)

    def test_points_restricted(self):
        allow = set(ep.PLANETS) | {'ASC', 'MC'}
        for label, pts in K.DOMAIN_POINTS.items():
            assert pts, label
            for p in pts:
                assert p in allow, f'{label} 含非行星点 {p}'
                assert not p.startswith('H')

    def test_career_points(self):
        assert set(K.DOMAIN_POINTS['事业']) == {'MC', 'Sun', 'Saturn', 'Mars'}


class TestMeta:
    def test_disclaimer(self):
        assert '不构成医疗、法律、投资或任何现实决策依据' in K.DISCLAIMER

    def test_book_sources(self):
        assert len(K.BOOK_SOURCES) == 6

    def test_period_advice(self):
        assert set(K.PERIOD_ADVICE) == {'day', 'week', 'month', 'half_year', 'year'}
        for p, a in K.PERIOD_ADVICE.items():
            assert a
