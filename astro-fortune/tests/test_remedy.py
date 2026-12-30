# -*- coding: utf-8 -*-
"""astro.remedy：开运指南（饰品/颜色/数字）。"""
import astro_remedy as R


class TestSignRemedy:
    KEYS = ('stone', 'crystal', 'colors', 'numbers', 'metal', 'direction', 'wear')

    def test_twelve(self):
        assert len(R.SIGN_REMEDY) == 12
        for sign, r in R.SIGN_REMEDY.items():
            for k in self.KEYS:
                assert r.get(k) is not None, f'{sign} 缺 {k}'

    def test_anchor_stones(self):
        assert R.SIGN_REMEDY['金牛座']['stone'] == '祖母绿'
        assert R.SIGN_REMEDY['金牛座']['crystal'] == '绿幽灵'
        assert R.SIGN_REMEDY['双鱼座']['stone'] == '海蓝宝'
        assert R.SIGN_REMEDY['天秤座']['stone'] == '欧泊'


class TestElementRemedy:
    def test_four(self):
        assert set(R.ELEMENT_REMEDY) == {'火', '土', '风', '水'}
        for e, r in R.ELEMENT_REMEDY.items():
            assert r['meaning'] and r['colors'] and r['stones'] and r['advice']


class TestTransitRemedy:
    def test_constants(self):
        assert R.TRANSIT_REMEDY['Jupiter']['wear'] == '紫水晶/黄水晶'
        assert R.PLANET_LUCKY['Jupiter']['number'] == 3
        assert R.PLANET_LUCKY['Jupiter']['color'] == '宝蓝'

    def test_empty(self):
        r = R.transit_remedy({})
        assert r['planet'] is None
        assert r['wear'] == R.SIGN_REMEDY_DEFAULT
        assert r['lucky'] is None
        assert r['why']

    def test_jupiter(self):
        r = R.transit_remedy({'half_year': {'key_events': [{'transit': 'Jupiter'}]}})
        assert r['planet'] == 'Jupiter'
        assert r['wear'] == '紫水晶/黄水晶'
        assert r['lucky']['number'] == 3


class TestNatalRemedy:
    def test_demo(self, demo_chart):
        r = R.natal_remedy(demo_chart)
        assert r['sun']['stone'] == '祖母绿'
        assert r['moon']['stone'] == '海蓝宝'
        assert r['asc']['stone'] == '欧泊'
        eb = r['element_boost']
        assert eb['element'] == '风'
        for k in ('pct', 'meaning', 'colors', 'stones', 'advice'):
            assert k in eb
        assert r['element_note']

    def test_no_time_asc_none(self, demo_jd):
        import astro_chart as chart_mod
        c = chart_mod.natal_chart(demo_jd, 39.9042, 116.4074,
                                  birth_time_known=False)
        r = R.natal_remedy(c)
        assert r['asc'] is None


class TestFullRemedy:
    SUMMARY_KEYS = {'主守护石', '情绪守护石', '气场守护石', '当期佩戴',
                    '幸运色', '幸运数字', '开运方位', '守护金属'}

    def test_summary(self, demo_chart, demo_forecasts):
        fr = R.full_remedy(demo_chart, demo_forecasts)
        assert self.SUMMARY_KEYS <= set(fr['summary'])
        assert '祖母绿' in str(fr['summary']['主守护石'])

    def test_without_forecasts(self, demo_chart):
        fr = R.full_remedy(demo_chart)
        assert self.SUMMARY_KEYS <= set(fr['summary'])
