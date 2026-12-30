# -*- coding: utf-8 -*-
"""astro.forecast：五档运势推演。"""
import datetime
import pytest
import astro_ephemeris as ep  # noqa: E402
import astro_forecast as F  # noqa: E402


class TestPeriods:
    def test_periods_config(self):
        assert set(F.PERIODS) == {'day', 'week', 'month', 'half_year', 'year'}
        assert F.PERIODS['day']['days'] == 1
        assert F.PERIODS['day']['label'] == '今日运势'
        assert F.PERIODS['week']['days'] == 7
        assert F.PERIODS['month']['days'] == 30
        assert F.PERIODS['half_year']['days'] == 182
        assert F.PERIODS['year']['days'] == 365

    def test_bad_period(self, demo_chart):
        with pytest.raises(ValueError):
            F.forecast(demo_chart, 'bogus', datetime.date(2026, 9, 2))


class TestNatalPoints:
    def test_includes_angles_and_cusps(self, demo_chart):
        pts = F.natal_points_of(demo_chart)
        for n in ('Sun', 'Moon', 'ASC', 'MC', 'H1', 'H12'):
            assert n in pts
        assert len(pts) == 10 + 2 + 12
        assert all(0.0 <= v < 360.0 for v in pts.values())

    def test_no_time_excludes_angles(self, demo_jd):
        import astro_chart as chart_mod
        c = chart_mod.natal_chart(demo_jd, 39.9042, 116.4074,
                                  birth_time_known=False)
        pts = F.natal_points_of(c)
        assert 'ASC' not in pts
        assert not any(k.startswith('H') for k in pts)
        assert len(pts) == 10


class TestForecastResult:
    KEYS = {'period', 'label', 'date_range', 'scores', 'key_events', 'ingress',
            'sign_ingress', 'advice', 'movers'}

    def test_result_shape(self, demo_forecasts):
        fc = demo_forecasts['day']
        assert self.KEYS <= set(fc)
        assert fc['period'] == 'day'
        assert fc['label'] == '今日运势'
        assert '2026-09-02' in fc['date_range']
        assert set(fc['scores']['domains']) == {'事业', '财富', '爱情',
                                                '健康', '学业', '人际'}
        for d, v in fc['scores']['domains'].items():
            assert 0 <= v['score'] <= 100
        assert 0 <= fc['scores']['overall'] <= 100
        assert 0.4 <= fc['scores']['confidence'] <= 0.95

    def test_day_anchors(self, demo_forecasts):
        s = demo_forecasts['day']['scores']
        assert s['overall'] == 74
        assert s['confidence'] == 0.86
        assert s['overall_rating'] == '顺遂'

    def test_key_events(self, demo_forecasts):
        for p, fc in demo_forecasts.items():
            ke = fc['key_events']
            assert len(ke) == 5, p
            for e in ke:
                assert set(e) == {'date', 'transit', 'transit_cn', 'natal',
                                  'aspect', 'symbol', 'orb', 'direction',
                                  'theme'}
                assert e['direction'] in ('吉', '挑战', '中性')

    def test_ingress_counts(self, demo_forecasts):
        assert demo_forecasts['day']['ingress'] == []
        assert demo_forecasts['week']['ingress'] == []
        assert demo_forecasts['month']['ingress'] == []
        assert len(demo_forecasts['half_year']['ingress']) == 1
        # 全年：含逆行返宫（土星 7→8→7），端点比较只会报 1 次
        assert len(demo_forecasts['year']['ingress']) == 4

    def test_sign_ingress_counts(self, demo_forecasts):
        assert len(demo_forecasts['day']['sign_ingress']) == 0
        assert len(demo_forecasts['week']['sign_ingress']) == 3
        assert len(demo_forecasts['month']['sign_ingress']) == 5
        assert len(demo_forecasts['half_year']['sign_ingress']) == 6
        # 太阳一年走遍 12 星座；旧的"只比首尾两点"写法恒定返回 0
        assert len(demo_forecasts['year']['sign_ingress']) == 12

    def test_confidence_not_saturated(self, demo_chart):
        """置信度按主导相位的紧度算，跨日期必须有区分度（旧公式恒为 0.95）。"""
        vals = set()
        d0 = datetime.date(2026, 9, 1)
        for i in range(30):
            fc = F.forecast(demo_chart, 'day', d0 + datetime.timedelta(days=i))
            vals.add(fc['scores']['confidence'])
        assert len(vals) >= 3
        assert max(vals) < 0.95

    def test_movers(self, demo_forecasts):
        assert '行运月亮' in demo_forecasts['day']['movers']
        assert '行运月亮' in demo_forecasts['week']['movers']
        assert '行运月亮' not in demo_forecasts['month']['movers']
        assert '行运月亮' not in demo_forecasts['half_year']['movers']

    def test_advice(self, demo_forecasts):
        for p, fc in demo_forecasts.items():
            assert fc['advice']


class TestTimeUnknown:
    def test_confidence_penalty(self, demo_jd):
        import astro_chart as chart_mod
        c = chart_mod.natal_chart(demo_jd, 39.9042, 116.4074,
                                  birth_time_known=False)
        fc = F.forecast(c, 'day', datetime.date(2026, 9, 2))
        assert fc['scores']['time_unknown'] is True
        assert fc['scores']['confidence'] == 0.69

    def test_known_time_no_flag(self, demo_forecasts):
        assert 'time_unknown' not in demo_forecasts['day']['scores']


class TestTimezone:
    def test_local_midnight_is_tz_shifted(self):
        d = datetime.date(2026, 9, 2)
        assert F.local_midnight_jd(d, 8.0) == pytest.approx(
            ep.julian_day(2026, 9, 2, -8.0))
        assert F.local_midnight_jd(d, 0.0) == pytest.approx(
            ep.julian_day(2026, 9, 2, 0.0))

    def test_local_date_roundtrip(self):
        d = datetime.date(2026, 9, 2)
        jd = F.local_midnight_jd(d, 8.0)
        assert F.julian_to_local_date(jd, 8.0) == (2026, 9, 2)
        # 同一个 UT 时刻在东零区还是前一天
        assert F.julian_to_local_date(jd, 0.0) == (2026, 9, 1)

    def test_event_dates_follow_timezone(self, demo_chart):
        """换座时刻落在 UT 傍晚时，+8 与 0 必须给出不同的当地日期。"""
        seen = 0
        start = datetime.date(2026, 9, 1)
        for i in range(40):
            d = start + datetime.timedelta(days=i)
            a = F.forecast(demo_chart, 'month', d, tz_offset=8.0)
            b = F.forecast(demo_chart, 'month', d, tz_offset=0.0)
            if [e['date'] for e in a['sign_ingress']] != [e['date'] for e in b['sign_ingress']]:
                seen += 1
        assert seen, '时区参数没有影响到事件日期'


class TestForecastAll:
    def test_all_periods(self, demo_forecasts):
        assert set(demo_forecasts) == {'day', 'week', 'month',
                                       'half_year', 'year'}
