# -*- coding: utf-8 -*-
"""test_v103_fixes.py — v10.3.0 优化修复回归测试（全离线）

覆盖四处修复/增强：
  1. monthly_updater._subtract_months 纯 datetime 月份回退（替代 dateutil）
  2. detect_new_reports 无 dateutil/akshare 时不中断（零依赖承诺）
  3. voice_interface optimize 意图日频净值收益按 252 年化（修复 12 期月度口径低估）
  4. auto_updater 新鲜度检测含 news；run_news_phase 可跳过/可注入 fake collector
"""
from __future__ import annotations

import json
import sys
import types
from datetime import date

import pytest


# ── 1. _subtract_months ──────────────────────────────────────

def _updater_cls():
    from maintenance.monthly_updater import MonthlyUpdater
    return MonthlyUpdater


def test_subtract_months_same_year():
    cls = _updater_cls()
    assert cls._subtract_months(date(2026, 8, 15), 3) == date(2026, 5, 15)


def test_subtract_months_cross_year():
    cls = _updater_cls()
    assert cls._subtract_months(date(2026, 1, 20), 2) == date(2025, 11, 20)
    assert cls._subtract_months(date(2026, 3, 1), 15) == date(2024, 12, 1)


def test_subtract_months_day_clamped_to_month_end():
    cls = _updater_cls()
    # 3/31 回退 1 个月 → 2 月末（平年 28 天）
    assert cls._subtract_months(date(2026, 3, 31), 1) == date(2026, 2, 28)
    # 5/31 回退 1 个月 → 4/30
    assert cls._subtract_months(date(2026, 5, 31), 1) == date(2026, 4, 30)


def test_subtract_months_zero():
    cls = _updater_cls()
    assert cls._subtract_months(date(2026, 8, 25), 0) == date(2026, 8, 25)


# ── 2. detect_new_reports 零依赖不中断 ───────────────────────

def test_detect_new_reports_without_dateutil_and_akshare(tmp_path, monkeypatch, capsys):
    """meta 无 monthlyUpdate（走"最近3个月"分支）且 dateutil/akshare 均不可用时，
    detect_new_reports 应返回 []，而不是抛 ImportError 中断整个增量更新。"""
    from maintenance.monthly_updater import MonthlyUpdater

    updater = MonthlyUpdater(base_dir=str(tmp_path))  # 无 _meta.json → meta={}
    assert 'monthlyUpdate' not in updater.meta.get('maintenance', {})

    # 阻断 dateutil 与 akshare 的 import（None 使 import 语句抛 ImportError）
    monkeypatch.setitem(sys.modules, 'dateutil', None)
    monkeypatch.setitem(sys.modules, 'dateutil.relativedelta', None)
    monkeypatch.setitem(sys.modules, 'akshare', None)

    result = updater.detect_new_reports([{'current_fund_code': '000001'}])
    assert result == []


def test_detect_new_reports_source_has_no_dateutil():
    """源码层面确保不再依赖 dateutil（防止回归）"""
    from pathlib import Path
    src = Path(__file__).resolve().parent.parent / "scripts" / "maintenance" / "monthly_updater.py"
    text = src.read_text(encoding="utf-8")
    assert "from dateutil" not in text, "monthly_updater 不应再 import dateutil"


# ── 3. voice optimize 日频年化口径 ───────────────────────────

def test_voice_optimize_annualizes_daily_returns(monkeypatch):
    """日频净值收益 +0.1%/日，年化收益应按 252 期 ≈ 25.2%，
    而非旧月度口径 12 期的 1.2%。"""
    import client_manager.voice_interface as vi

    holdings = [{'fund_code': '000001'}, {'fund_code': '000002'}]
    monkeypatch.setattr(vi, "_load_client_holdings", lambda client_id="default": holdings)

    n = 40
    nav = [1.001 ** i for i in range(n)]  # 精确 +0.1%/日

    fake_nav_cache = types.ModuleType("data_collection.nav_cache")
    fake_nav_cache.get_nav_series = lambda code: list(nav)
    monkeypatch.setitem(sys.modules, "data_collection.nav_cache", fake_nav_cache)

    out = vi.default_execute({"intent": "optimize", "echo": ""})
    assert "组合优化" in out
    assert "25.2" in out, f"日频收益应按 252 年化（≈25.2%），实际输出: {out[:120]}"
    assert "1.20%" not in out


def test_voice_optimize_degrades_without_nav(monkeypatch):
    import client_manager.voice_interface as vi
    monkeypatch.setattr(vi, "_load_client_holdings", lambda client_id="default": [])
    out = vi.default_execute({"intent": "optimize", "echo": ""})
    assert "净值" in out or "持仓" in out  # 诚实降级提示


# ── 4. auto_updater：news 新鲜度 + run_news_phase ────────────

def test_check_data_freshness_includes_news(tmp_path):
    from maintenance.auto_updater import AutoUpdater

    today = date.today().strftime("%Y-%m-%d")
    (tmp_path / "manager_news.json").write_text(json.dumps({
        "news": [{"manager_name": "张三", "title": "t1"},
                 {"manager_name": "李四", "title": "t2"},
                 {"manager_name": "王五", "title": "t3"}],
        "meta": {"total": 3, "last_update": today, "source": "test"},
    }, ensure_ascii=False), encoding="utf-8")

    updater = AutoUpdater(data_dir=tmp_path)
    results = updater.check_data_freshness()
    assert "news" in results
    assert results["news"]["count"] == 3
    assert results["news"]["days_old"] == 0


def test_run_news_phase_skip_when_limit_zero(tmp_path, monkeypatch, capsys):
    from maintenance.auto_updater import AutoUpdater
    monkeypatch.setenv("FUND_ADVISOR_NEWS_LIMIT", "0")
    updater = AutoUpdater(data_dir=tmp_path)
    assert updater.run_news_phase() == 0
    assert "跳过" in capsys.readouterr().out


def test_run_news_phase_invalid_limit_falls_back(tmp_path, monkeypatch):
    from maintenance.auto_updater import AutoUpdater
    monkeypatch.setenv("FUND_ADVISOR_NEWS_LIMIT", "abc")
    updater = AutoUpdater(data_dir=tmp_path)

    saved = {}

    class FakeCollector:
        def load_managers(self):
            return [{"name": "张三"}] * 5

        def collect(self, managers, limit=None, with_search=False):
            assert limit == 200  # 非法值回退默认 200
            return [{"title": f"news{i}"} for i in range(4)]

        def save(self, news, scanned=0):
            saved["news"] = news
            return tmp_path / "manager_news.json"

    fake_mod = types.ModuleType("data_collection.manager_news_collector")
    fake_mod.ManagerNewsCollector = FakeCollector
    monkeypatch.setitem(sys.modules, "data_collection.manager_news_collector", fake_mod)

    assert updater.run_news_phase() == 4
    assert len(saved["news"]) == 4


def test_run_news_phase_empty_managers_returns_zero(tmp_path, monkeypatch):
    from maintenance.auto_updater import AutoUpdater
    updater = AutoUpdater(data_dir=tmp_path)

    class FakeCollector:
        def load_managers(self):
            return []

    fake_mod = types.ModuleType("data_collection.manager_news_collector")
    fake_mod.ManagerNewsCollector = FakeCollector
    monkeypatch.setitem(sys.modules, "data_collection.manager_news_collector", fake_mod)

    assert updater.run_news_phase() == 0


def test_run_news_phase_import_failure_returns_zero(tmp_path, monkeypatch):
    """采集器不可导入时不阻断主流程"""
    from maintenance.auto_updater import AutoUpdater
    monkeypatch.setitem(sys.modules, "data_collection.manager_news_collector", None)
    updater = AutoUpdater(data_dir=tmp_path)
    assert updater.run_news_phase() == 0


# ── portfolio_enhancer._valid_matrix 清理后行为不变 ──────────

def test_valid_matrix_behavior_unchanged():
    from analysis.portfolio_enhancer import _valid_matrix
    assert _valid_matrix([[0.1, 0.2, 0.3], [0.2, 0.1, 0.4]]) is True
    assert _valid_matrix([[0.1, 0.2], [0.2, 0.1]]) is False  # <3 期
    assert _valid_matrix([]) is False
    assert _valid_matrix([[0.1, 0.2, 0.3, 0.4], [0.2, 0.1, 0.3]]) is True  # 尾部不齐取最短(3期)
    assert _valid_matrix([[0.1, 0.2, 0.3], [0.2, 0.1]]) is False  # 最短列不足 3 期


# ── v12.9: 观点增量跨批次去重 ────────────────────────────────

def test_update_manager_views_dedups_against_existing(tmp_path):
    """v12.9: 增量重扫同一报告期不得把已入库观点再追加一遍（跨批次去重），
    且 meta 里的报告期字段保留。"""
    from maintenance.monthly_updater import MonthlyUpdater
    import fund_advisor_paths as fap
    updater = MonthlyUpdater(base_dir=str(tmp_path))
    (tmp_path / "data").mkdir()
    existing = {"views": [{"fund_code": "005827", "report_date": "2026-09-30",
                           "manager_name": "张坤", "opinion": "old"}],
                "meta": {"quarter": "2026Q3"}}
    fap.write_json_data(tmp_path / "data" / "manager_views.json", existing)
    updater._update_manager_views([
        {"fund_code": "005827", "report_date": "2026-09-30", "opinion": "rescan"},
        {"fund_code": "005827", "report_date": "2026-09-30", "opinion": "dup-in-batch"},
        {"fund_code": "110022", "report_date": "2026-09-30", "opinion": "new"},
    ])
    back = fap.load_json_data(tmp_path / "data" / "manager_views.json", use_cache=False)
    assert len(back["views"]) == 2
    assert back["views"][0]["opinion"] == "old"  # 已有条目不被覆盖
    assert back["meta"]["quarter"] == "2026Q3"  # meta 增量更新保留报告期
