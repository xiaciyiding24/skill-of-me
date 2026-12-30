# -*- coding: utf-8 -*-
"""astro.report：Markdown/JSON 报告渲染。"""
import json
from astro___init__ import __version__
import astro_knowledge as K
import astro_remedy as REM
import astro_report as R

PROFILE = {'name': '测试', 'birth': '1990-05-20', 'birth_time': '14:30',
           'city': '北京', 'lat': 39.9042, 'lon': 116.4074, 'gender': '',
           'birth_note': '公历'}


class TestFm:
    def test_skip_empty(self):
        md = R._fm({'a': 1, 'b': None, 'c': '', 'd': 'x:y',
                    'tags': ['甲', '乙']})
        assert 'a: 1' in md
        assert 'b:' not in md
        assert 'c:' not in md
        assert 'd: "x:y"' in md
        assert '  - 甲' in md and '  - 乙' in md
        assert md.startswith('---')

    def test_colon_hash_quote(self):
        md = R._fm({'t': 'a#b'})
        assert 't: "a#b"' in md


class TestBar:
    def test_shapes(self):
        assert len(R._bar(50)) == 10
        assert len(R._bar(0)) == 10
        full = R._bar(100)[0]
        empty = R._bar(0)[0]
        assert R._bar(100) == full * 10
        assert R._bar(0) == empty * 10
        assert R._bar(50) == full * 5 + empty * 5


class TestRenderMarkdown:
    def test_sections(self, demo_chart, demo_forecasts):
        rm = REM.full_remedy(demo_chart, demo_forecasts)
        md = R.render_markdown(PROFILE, demo_chart, demo_forecasts, rm)
        assert '# 测试 的星盘与运势报告' in md
        assert '太阳星座：金牛座' in md
        assert '一、本命星盘总览' in md
        assert '二、量化评分总览' in md
        assert '三、分时段运势' in md
        assert '四、开运指南' in md
        assert '五、权威体系与免责说明' in md
        assert '不构成医疗、法律、投资或任何现实决策依据' in md
        assert __version__ in md
        assert '### 今日运势' in md
        assert '### 全年运势' in md

    def test_periods_subset_no_keyerror(self, demo_chart, demo_forecasts):
        """回归：只跑部分时段时渲染不得 KeyError（曾全量循环 PERIOD_ORDER）。"""
        only_day = {'day': demo_forecasts['day']}
        rm = REM.full_remedy(demo_chart, only_day)
        md = R.render_markdown(PROFILE, demo_chart, only_day, rm)
        assert '### 今日运势' in md
        assert '### 本周运势' not in md
        assert '### 全年运势' not in md

    def test_title_fallback(self, demo_chart, demo_forecasts):
        p = dict(PROFILE, name='')
        md = R.render_markdown(p, demo_chart, demo_forecasts,
                               REM.full_remedy(demo_chart, demo_forecasts))
        assert '# 用户 的星盘与运势报告' in md


class TestRenderJson:
    def test_structure(self, demo_chart, demo_forecasts):
        s = R.render_json(PROFILE, demo_chart, demo_forecasts,
                          REM.full_remedy(demo_chart, demo_forecasts))
        data = json.loads(s)
        assert data['version'] == __version__
        for k in ('generated', 'profile', 'chart', 'forecasts', 'remedy',
                  'disclaimer'):
            assert k in data
        assert set(data['forecasts']) == {'day', 'week', 'month',
                                          'half_year', 'year'}
        day = data['forecasts']['day']
        assert day['label'] == '今日运势'
        assert day['scores']['overall'] == \
            demo_forecasts['day']['scores']['overall']
        assert '不构成医疗、法律、投资或任何现实决策依据' in data['disclaimer']
