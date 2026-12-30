# -*- coding: utf-8 -*-
"""weather.py 单元测试:阈值预警 / mock 降级 / weather_log 幂等写入。"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.dont_write_bytecode = True


class Isolated:
    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        os.environ["COFFEE_MEMORY_DIR"] = self.tmpdir
        import importlib
        import config
        import state
        importlib.reload(config)
        importlib.reload(state)
        self.cfg = config
        self.state = state

    def teardown_method(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)


def _day(**overrides):
    base = {"date": "2026-10-21", "text": "晴", "t_min": 18, "t_max": 26,
            "rainfall_mm": 0, "wind_level": 2, "humidity": 60}
    base.update(overrides)
    return base


class TestAssessForecast(Isolated):
    def test_heavy_rain_urgent(self):
        import weather
        alerts = weather.assess_forecast([_day(rainfall_mm=90)])
        rain = [a for a in alerts if "暴雨" in a["title"]]
        assert rain and rain[0]["level"] == "urgent"

    def test_frost_warning_and_urgent(self):
        import weather
        mild = weather.assess_forecast([_day(t_min=3)])
        severe = weather.assess_forecast([_day(t_min=-2)])
        assert any("霜冻" in a["title"] and a["level"] == "warning" for a in mild)
        assert any("霜冻" in a["title"] and a["level"] == "urgent" for a in severe)

    def test_heat_wind_humidity(self):
        import weather
        alerts = weather.assess_forecast([_day(t_max=36, wind_level=11, humidity=90)])
        titles = " ".join(a["title"] for a in alerts)
        assert "高温" in titles
        assert "大风" in titles
        assert "高湿" in titles

    def test_normal_day_no_alerts(self):
        import weather
        assert weather.assess_forecast([_day()]) == []


class TestForecast(Isolated):
    def test_mock_structure_and_dates(self):
        import weather
        data = weather.load_mock(days=3)
        assert data["source"] == "mock"
        assert len(data["daily"]) == 3
        assert data["daily"][0]["date"]
        assert all("humidity" in d for d in data["daily"])

    def test_load_forecast_force_mock(self):
        import weather
        data = weather.load_forecast(days=2, force_mock=True)
        assert data["source"] == "mock"
        assert data["days"] == 2
        assert isinstance(data["alerts"], list)
        assert data["advice"]

    def test_format_report_labels_mock(self):
        import weather
        text = weather.format_report(weather.load_forecast(days=2, force_mock=True))
        assert "模拟数据" in text
        assert "天气" in text


class TestWeatherLog(Isolated):
    def test_write_idempotent(self):
        import weather
        data = weather.load_forecast(days=3, force_mock=True)
        assert weather.write_weather_log(data) == 3
        assert weather.write_weather_log(data) == 3
        rows = self.state.read("weather_log")
        assert len(rows) == 3
        assert isinstance(rows[0]["alerts"], list)
        assert rows[0]["region"] == data["region"]

    def test_alerts_attached_to_matching_day(self):
        import weather
        data = weather.load_forecast(days=2, force_mock=True)
        data["alerts"] = [{"date": data["daily"][0]["date"], "title": "测试预警", "level": "warning"}]
        weather.write_weather_log(data)
        rows = self.state.read("weather_log")
        first = next(r for r in rows if r["date"] == data["daily"][0]["date"])
        second = next(r for r in rows if r["date"] == data["daily"][1]["date"])
        assert first["alerts"] == ["测试预警"]
        assert second["alerts"] == []
