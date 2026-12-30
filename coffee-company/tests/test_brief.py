# -*- coding: utf-8 -*-
"""morning_brief.py 单元测试:晨报聚合 / 优先事项 / Markdown 导出。"""
import os
import shutil
import sys
import tempfile
from datetime import date, timedelta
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


class TestCollect(Isolated):
    def test_basic_shape_without_weather(self):
        import morning_brief
        brief = morning_brief.collect(include_weather=False)
        for key in ("date", "weekday", "company", "todos", "meetings", "farm",
                    "market", "finance", "alerts", "priorities"):
            assert key in brief
        assert brief["weather"] is None

    def test_urgent_alert_becomes_priority(self):
        import morning_brief
        self.state.append("alerts", {
            "level": "urgent", "source": "种植", "title": "A3 区晚疫病扩散",
            "detail": "立即打药", "due": (date.today() - timedelta(days=1)).isoformat(),
        })
        brief = morning_brief.collect(include_weather=False)
        titles = [p["title"] for p in brief["priorities"]]
        assert any("晚疫病" in t for t in titles)

    def test_harvest_and_meeting_collected(self):
        import morning_brief
        today = date.today()
        self.state.append("plantation_log", {
            "plot_id": "A3", "type": "crop", "crop": "番茄", "area_mu": 2,
            "expected_harvest_date": (today + timedelta(days=2)).isoformat(),
            "status": "growing",
        })
        self.state.append("meetings", {
            "meeting_id": "M1", "type": "negotiation", "title": "与鲜农商贸谈判",
            "start_time": f"{today.isoformat()} 14:00", "status": "scheduled",
        })
        brief = morning_brief.collect(include_weather=False)
        assert len(brief["farm"]["harvest"]) == 1
        assert brief["farm"]["harvest"][0]["crop"] == "番茄"
        assert len(brief["meetings"]) == 1

    def test_insurance_todo_rendered(self):
        import insurance
        import morning_brief
        insurance.log_policy("水稻种植险", 10)
        brief = morning_brief.collect(include_weather=False)
        assert brief["insurance"]
        text = morning_brief.render_markdown(brief)
        assert "保险待办" in text
        assert "水稻种植险" in text
        assert "72" in text

    def test_weather_mock_included(self):
        import morning_brief
        brief = morning_brief.collect(include_weather=True, force_mock=True)
        assert brief["weather"]["ok"] is True
        assert brief["weather"]["source"] == "mock"


class TestRender(Isolated):
    def test_markdown_sections(self):
        import morning_brief
        brief = morning_brief.collect(include_weather=True, force_mock=True)
        text = morning_brief.render_markdown(brief)
        assert "晨报" in text
        assert "今日速览" in text
        assert "今日优先" in text
        assert "天气" in text
        assert "待办推进" in text

    def test_export_to_custom_path(self):
        import morning_brief
        brief = morning_brief.collect(include_weather=False)
        out = Path(self.tmpdir) / "out" / "brief.md"
        path = morning_brief.export_markdown(brief, out)
        assert path == out
        assert out.exists()
        assert "晨报" in out.read_text(encoding="utf-8")
