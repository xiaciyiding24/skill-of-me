# -*- coding: utf-8 -*-
"""测试共用夹具：scripts 入 sys.path + ASTRO_STATE_DIR 隔离到临时目录。"""
import os
import sys

import pytest

sys.dont_write_bytecode = True

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SCRIPTS = os.path.join(_ROOT, 'scripts')
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)


@pytest.fixture(autouse=True)
def isolated_state_dir(tmp_path, monkeypatch):
    """每测试独立状态目录：防读写用户真实 ~/.astro-fortune。"""
    d = str(tmp_path / 'state')
    monkeypatch.setenv('ASTRO_STATE_DIR', d)
    return d


@pytest.fixture(scope='session')
def demo_jd():
    """1990-05-20 14:30 北京（UTC+8）→ UT 儒略日。"""
    import astro_ephemeris as ep
    return ep.julian_day(1990, 5, 20, 14.5 - 8)


@pytest.fixture(scope='session')
def demo_chart(demo_jd):
    import astro_chart as chart
    return chart.natal_chart(demo_jd, 39.9042, 116.4074)


@pytest.fixture(scope='session')
def demo_forecasts(demo_chart):
    import datetime
    import astro_forecast as forecast
    return forecast.forecast_all(demo_chart, datetime.date(2026, 9, 2))
