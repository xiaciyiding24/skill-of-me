# -*- coding: utf-8 -*-
"""test_v105_advisor_portfolio.py — v10.5.0 投顾与组合配置强化回归测试（全离线）

覆盖：
  1. portfolio_xray 组合X光透视（穿透聚合/重叠/集中度/评分/诚实降级）
  2. market_pulse 市场脉搏（情绪词典/热点聚合/tilt 建议）
  3. portfolio_enhancer 封顶约束优化（max_weight 单资产上限，旧行为不变）
  4. advisor_engine 经理观点接入（离线本地库 + 语气分类）
  5. asset_allocator 市场环境视图（谨慎微调留痕/乐观只提示/默认兼容）
  6. view_collector 存量覆写回归（v10.4 断点续采把存量冲掉的缺陷）
  7. auto_updater.write_freshness_file（data_freshness.json 占位残留修复）
  8. MCP 新工具直接调用
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from fund_advisor_paths import load_json_data  # noqa: E402


def _has_real(filename: str, key: str) -> bool:
    """分发版把三张大表存成文本信封，明文 read_text 读到的是 base64 壳、
    会静判"占位骨架"，连带把真实数据校验一起 skip——这类"检查悄悄失效"比失败更危险。"""
    try:
        data = load_json_data(filename)
    except Exception:
        return False
    if isinstance(data, list):
        return len(data) > 0
    if filename == "holdings_database.json":
        rows = data.get("h") or data.get("holdings") or []
        return len(rows) > 0
    return len(data.get(key) or data.get("items") or []) > 0


# ══ 1. portfolio_xray ═══════════════════════════════════════════════

def _make_xray_dir(tmp_path: Path):
    """两只基金、重仓交错 + 一位共同经理的最小持仓库"""
    data = {
        "h": [
            {"fc": "000001", "fn": "甲基金", "mg": "张三", "co": "A公司",
             "ss": [["600000", "浦发银行", 5.0], ["600036", "招商银行", 4.0],
                    ["000001", "平安银行", 3.0]]},
            {"fc": "000002", "fn": "乙基金", "mg": "张三", "co": "B公司",
             "ss": [["600000", "浦发银行", 6.0], ["601398", "工商银行", 5.0],
                    ["600036", "招商银行", 2.0]]},
        ],
        "m": {"count": 2, "quarter": "2026Q2", "asof": "2026-06-30"},
    }
    (tmp_path / "holdings_database.json").write_text(
        json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return tmp_path


def test_xray_empty_funds_degraded(tmp_path):
    from analysis.portfolio_xray import xray_portfolio
    r = xray_portfolio([], data_dir=tmp_path)
    assert r["degraded"] is True


def test_xray_penetration_and_overlap(tmp_path):
    from analysis.portfolio_xray import xray_portfolio
    base = _make_xray_dir(tmp_path)
    r = xray_portfolio([{"code": "000001", "weight": 50},
                        {"code": "000002", "weight": 50}], data_dir=base)
    assert r["degraded"] is False
    assert r["asof"] == "2026-06-30"
    # 穿透：浦发银行在两仓各 5%/6%，各占 50% 权重 → (5*0.5 + 6*0.5)/100 = 5.5%
    top = {s["code"]: s for s in r["penetration"]["top_stocks"]}
    assert abs(top["600000"]["portfolio_pct"] - 5.5) < 0.01
    assert len(top["600000"]["held_by"]) == 2
    # 重叠：两仓共 2 只重仓股
    assert r["overlap"]["pairs_top"][0]["common"] == 2
    # 经理集中：同一经理张三 100%
    assert r["manager_concentration"]["张三"] == 1.0
    # 公司集中：A/B 各 50%
    assert abs(r["company_concentration"]["A公司"] - 0.5) < 1e-6
    # 评分与警示
    assert 0 <= r["diversification"]["score"] <= 100
    assert any("同一基金经理" in w for w in r["warnings"])
    assert r["suggestions"]


def test_xray_unmatched_reported_not_crash(tmp_path):
    from analysis.portfolio_xray import xray_portfolio
    base = _make_xray_dir(tmp_path)
    r = xray_portfolio([{"code": "000001"}, {"code": "999999"}], data_dir=base)
    assert r["degraded"] is False
    assert r["unmatched"] == ["999999"]
    # 未传权重的匹配基金等权 → 100%
    assert abs(r["matched_funds"][0]["weight"] - 1.0) < 1e-6


def test_xray_all_unknown_degraded(tmp_path):
    from analysis.portfolio_xray import xray_portfolio
    base = _make_xray_dir(tmp_path)
    r = xray_portfolio([{"code": "888888"}], data_dir=base)
    assert r["degraded"] is True


def test_xray_format_report(tmp_path):
    from analysis.portfolio_xray import xray_portfolio, format_xray_report
    base = _make_xray_dir(tmp_path)
    text = format_xray_report(xray_portfolio([{"code": "000001"}], data_dir=base))
    assert "组合X光透视" in text and "多样化评分" in text


@pytest.mark.skipif(not _has_real("holdings_database.json", "h"),
                    reason="占位骨架态（分发版），重建后本校验生效")
def test_xray_real_latest_period_data():
    """真实持仓库冒烟：报告期跟随数据 meta、结构完整"""
    from analysis.portfolio_xray import xray_portfolio
    from fund_advisor_paths import data_asof
    data = json.loads((ROOT / "data" / "holdings_database.json").read_text(encoding="utf-8"))
    codes = [row["fc"] for row in (data.get("h") or [])[:3]]
    r = xray_portfolio([{"code": c} for c in codes])
    assert r["degraded"] is False
    assert data_asof() in r["asof"], f"报告期文案与实际数据不符: {r['asof']}"
    assert r["penetration"]["top_stocks"]
    assert 0 <= r["diversification"]["score"] <= 100


# ══ 2. market_pulse ═════════════════════════════════════════════════

def test_pulse_lexicon_scoring():
    from analysis.market_pulse import _score_text
    assert _score_text("持续看好高端制造，结构性机会突出，积极布局") > 0
    assert _score_text("外部冲击带来不确定性，景气承压，维持防御观望") < 0
    assert _score_text("组合运作平稳，仓位保持稳定") == 0


def test_pulse_degraded_on_empty(monkeypatch):
    import analysis.market_pulse as mp

    def _fake_load(data_dir, name):
        return {"views": [], "news": []} if name == "manager_views.json" else {"news": []}

    monkeypatch.setattr(mp, "load_json_from", _fake_load)
    p = mp.market_pulse()
    assert p["degraded"] is True


def test_pulse_buckets_topics_and_tilt(monkeypatch):
    import analysis.market_pulse as mp

    fake_views = [
        {"views": "看好科技与AI的长期机会，积极布局", "manager_name": "甲", "fund_name": "F1",
         "report_title": "R1", "report_date": "2026-08-01"},
        {"views": "市场不确定性上升，谨慎防御，景气承压", "manager_name": "乙", "fund_name": "F2",
         "report_title": "R2", "report_date": "2026-08-02"},
        {"views": "组合运作保持稳定", "manager_name": "丙", "fund_name": "F3",
         "report_title": "R3", "report_date": "2026-08-03"},
    ]
    fake_news = [{"title": "AI产业链景气度提升", "summary": "看好算力需求"}]

    def _fake_load(data_dir, name):
        if name == "manager_views.json":
            return {"views": fake_views, "meta": {"quarter": "2026Q2", "last_update": "2026-08-31"}}
        return {"news": fake_news}

    monkeypatch.setattr(mp, "load_json_from", _fake_load)
    p = mp.market_pulse()
    assert p["degraded"] is False and p["quarter"] == "2026Q2"
    s = p["sentiment"]
    assert (s["bullish"], s["cautious"], s["neutral"]) == (1, 1, 1)
    topics = {h["topic"] for h in p["hot_topics"]}
    assert "AI/人工智能" in topics
    assert p["quotes"] and p["quotes"][0]["tone"] in ("乐观", "谨慎", "中性")
    # tilt：中性脉搏 → 不动仓位
    note = mp.market_tilt_note(p)
    assert note["tilt_suggestion"] == 0
    # 谨慎主导 → 建议 -5
    fake_views.append({"views": "谨慎 风险 挑战 承压 下行 观望 防御 担忧", "manager_name": "丁",
                       "fund_name": "F4", "report_title": "R4", "report_date": "2026-08-04"})
    p2 = mp.market_pulse()
    assert p2["sentiment"]["pulse"] < 0
    assert mp.market_tilt_note(p2)["tilt_suggestion"] == -5


@pytest.mark.skipif(not _has_real("manager_views.json", "views"),
                    reason="占位骨架态（分发版），重建后本校验生效")
def test_pulse_real_shipped_views():
    """报告期按记录里占主导的那季核，不跟 meta 的标签写死——
    meta.quarter 是采集器留下的旧字段，三季报采完后它仍可能停在半年报。"""
    from collections import Counter
    from analysis.market_pulse import market_pulse
    views = load_json_data("manager_views.json")["views"]
    dominant = Counter(v.get("quarter") for v in views).most_common(1)[0][0]
    p = market_pulse()
    assert p["degraded"] is False
    assert p["sample"]["views"] == len(views) > 0
    assert p["quarter"] == dominant


# ══ 3. portfolio_enhancer 封顶约束 ═══════════════════════════════════

_MATRIX = [[0.010, -0.020, 0.015, 0.005, -0.008, 0.012],
           [0.004, 0.006, -0.003, 0.008, 0.002, -0.001],
           [-0.002, 0.003, 0.004, -0.001, 0.005, 0.006]]


def test_capped_mvo_respects_cap():
    from analysis.portfolio_enhancer import quick_optimize
    r = quick_optimize(_MATRIX, method="mvo", max_weight=0.4)
    assert r["degraded"] is False
    assert all(w <= 0.4 + 1e-9 for w in r["weights"])
    assert abs(sum(r["weights"]) - 1.0) < 1e-6
    assert r["max_weight_cap"] == 0.4
    # 极端单押应被压回上限内
    assert max(r["weights"]) < 1.0 - 1e-3


def test_capped_sharpe_respects_cap():
    from analysis.portfolio_enhancer import quick_optimize
    r = quick_optimize(_MATRIX, method="max_sharpe", max_weight=0.35)
    assert all(w <= 0.35 + 1e-9 for w in r["weights"])
    assert abs(sum(r["weights"]) - 1.0) < 1e-6


def test_cap_below_floor_clamped():
    from analysis.portfolio_enhancer import quick_optimize
    r = quick_optimize(_MATRIX, method="mvo", max_weight=0.05)  # < 1/3 无解 → 放宽
    assert r["max_weight_cap"] == pytest.approx(1 / 3, abs=1e-3)


def test_uncapped_backward_compatible():
    """默认不封顶：行为与 v10.2 一致，结果不含 max_weight_cap 键"""
    from analysis.portfolio_enhancer import mean_variance_optimize, quick_optimize
    r1 = quick_optimize(_MATRIX, method="mvo")
    r2 = mean_variance_optimize(_MATRIX)
    assert "max_weight_cap" not in r1
    assert r1["weights"] == pytest.approx(r2["weights"], abs=1e-9)


def test_capped_projection_edge():
    from analysis.portfolio_enhancer import _capped_simplex_project
    w = _capped_simplex_project([0.5, 0.5, 0.0], 0.34)
    assert all(x <= 0.34 + 1e-9 for x in w)
    assert abs(sum(w) - 1.0) < 1e-6
    # cap >= 1 等价普通单纯形
    assert _capped_simplex_project([2.0, -1.0], 1.0) == pytest.approx([1.0, 0.0])


# ══ 4. advisor_engine 经理观点接入 ═══════════════════════════════════

def test_tone_classification():
    from analysis.advisor_engine import _classify_tone
    assert _classify_tone("坚定看好，结构性机会多，积极布局") == "乐观"
    assert _classify_tone("不确定性加大，保持谨慎与防御") == "谨慎"
    assert _classify_tone("组合运作平稳") == "中性"
    assert _classify_tone("") == "中性"


def test_manager_context_offline_hit(monkeypatch):
    import analysis.advisor_engine as ae
    fake_views = {"017423": [{"manager_name": "田瑶", "report_title": "2026 半年报",
                              "report_date": "2026-07-21", "quarter": "2026Q2",
                              "views": "流动性保持宽松，收益率下行，看好配置价值"}]}
    fake_news = {"田瑶": [{"date": "2026-08-01", "title": "田瑶谈债市", "source": "东财"}]}
    monkeypatch.setattr(ae, "_VIEWS_INDEX", fake_views)
    monkeypatch.setattr(ae, "_NEWS_INDEX", fake_news)
    eng = ae.AdvisorEngine()
    ctx = eng.manager_context("017423")
    assert ctx and ctx["view"]["quarter"] == "2026Q2"
    assert ctx["view"]["tone"] in ("乐观", "谨慎", "中性")
    assert ctx["news"][0]["title"] == "田瑶谈债市"


def test_manager_context_miss_returns_none(monkeypatch):
    import analysis.advisor_engine as ae
    monkeypatch.setattr(ae, "_VIEWS_INDEX", {})
    monkeypatch.setattr(ae, "_NEWS_INDEX", {})
    eng = ae.AdvisorEngine()
    assert eng.manager_context("999999") is None


def test_generate_advice_includes_manager_view(monkeypatch):
    """综合建议应包含经理观点行（用 fake provider 隔离网络）"""
    import analysis.advisor_engine as ae

    class _FakeProvider:
        def get_fund_ratings(self, code):
            return {"ratings": {}, "source_status": {}}

    fake_views = {"110022": [{"manager_name": "张坤", "report_title": "2026 半年报",
                              "report_date": "2026-08-01", "quarter": "2026Q2",
                              "views": "长期看好优质商业模式，估值处于合理区间，坚定持有"}]}
    monkeypatch.setattr(ae, "_VIEWS_INDEX", fake_views)
    monkeypatch.setattr(ae, "_NEWS_INDEX", {})
    eng = ae.AdvisorEngine()
    eng.provider = _FakeProvider()
    report = eng.generate_advice("110022", target_style="成长")
    assert report.manager_context and report.manager_context["view"]["manager"] == "张坤"
    assert any("最新观点" in a for a in report.advice)


# ══ 5. asset_allocator 市场环境视图 ══════════════════════════════════

_MV = {"quarter": "2026Q2", "sample": {"views": 100},
       "sentiment": {"pulse": -0.3, "bullish_pct": 5.0, "cautious_pct": 30.0,
                     "overall": "明显谨慎"}}


def test_plan_backward_compatible_without_market_view():
    from analysis.asset_allocator import build_allocation_plan
    base = build_allocation_plan(100000, risk_level="平衡型")
    assert base["market_environment"] is None
    assert base["saa"]["股基"]["pct"] == 30


def test_plan_cautious_tilt_applied_and_traceable():
    from analysis.asset_allocator import build_allocation_plan
    p = build_allocation_plan(100000, risk_level="平衡型", market_view=_MV, apply_tilt=True)
    env = p["market_environment"]
    assert env["tone"] == "明显谨慎" and env["tilt_applied"] is True
    assert p["saa"]["股基"]["pct"] == 25  # 30 - 5
    assert sum(v["pct"] for v in p["saa"].values() if isinstance(v, dict)) == 100


def test_plan_cautious_without_apply_tilt_only_advises():
    from analysis.asset_allocator import build_allocation_plan
    p = build_allocation_plan(100000, risk_level="平衡型", market_view=_MV, apply_tilt=False)
    assert p["market_environment"]["tilt_applied"] is False
    assert p["saa"]["股基"]["pct"] == 30


def test_plan_optimistic_never_tilts_up():
    from analysis.asset_allocator import build_allocation_plan
    mv = {"quarter": "2026Q2", "sample": {"views": 100},
          "sentiment": {"pulse": 0.4, "bullish_pct": 40.0, "cautious_pct": 5.0,
                        "overall": "明显乐观"}}
    p = build_allocation_plan(100000, risk_level="平衡型", market_view=mv, apply_tilt=True)
    assert p["market_environment"]["tilt_applied"] is False
    assert p["saa"]["股基"]["pct"] == 30  # 乐观不机械加仓


# ══ 6. view_collector 存量覆写回归 ═══════════════════════════════════

def test_collector_returns_merged_existing_plus_new(monkeypatch):
    """v10.4 回归：main() 末尾整库落盘会用返回值覆盖存文件，
    collect_views_for_managers 必须返回「存量+新采」合并结果"""
    vc = pytest.importorskip("data_collection.view_collector")
    collector = vc.ViewCollector(workers=1, delay=0)
    existing = [
        {"fund_code": "000001", "quarter": "2026Q2", "report_title": "旧报告A",
         "views": "存量观点A", "manager_name": "甲"},
        {"fund_code": "000002", "quarter": "2026Q2", "report_title": "旧报告B",
         "views": "存量观点B", "manager_name": "乙"},
    ]
    monkeypatch.setattr(vc.ViewCollector, "_load_existing_views",
                        staticmethod(lambda: list(existing)))

    def _fake_collect_one(manager):
        fc = manager["current_fund_code"]
        return {"fund_code": fc, "quarter": collector.quarter,
                "report_title": f"新报告{fc}", "views": "新采观点",
                "manager_name": manager["name"]}

    monkeypatch.setattr(collector, "_collect_one", _fake_collect_one)
    monkeypatch.setattr(collector, "save_views_data", lambda *a, **k: None)  # 不落盘
    managers = [{"current_fund_code": "000003", "name": "丙", "company_name": "C"},
                {"current_fund_code": "000004", "name": "丁", "company_name": "D"}]
    total, merged = collector.collect_views_for_managers(
        managers, sample_size=10, sort_by_scale=False, resume=True)
    codes = {r["fund_code"] for r in merged}
    assert {"000001", "000002", "000003", "000004"} <= codes
    assert total == len(merged) == 4
    # v12.2 去重键为（基金 × 报告期）：同季重采须被替换而非双份共存，
    # 不同季的观点须并存（季度情绪迁移依赖跨季记录，不能被并成一条）。
    same_quarter = [dict(existing[0], quarter=collector.quarter, views=""),  # 同季空残留
                    dict(existing[1])]
    monkeypatch.setattr(vc.ViewCollector, "_load_existing_views",
                        staticmethod(lambda: list(same_quarter)))
    _, merged2 = collector.collect_views_for_managers(
        [{"current_fund_code": "000001", "name": "甲", "company_name": "A"}],
        sample_size=10, sort_by_scale=False, resume=True)
    recs_000001 = [r for r in merged2 if r["fund_code"] == "000001"]
    assert len(recs_000001) == 1 and recs_000001[0]["views"]

    cross_quarter = [dict(existing[0]), dict(existing[1])]   # 000001 已有 2026Q2 观点
    monkeypatch.setattr(vc.ViewCollector, "_load_existing_views",
                        staticmethod(lambda: list(cross_quarter)))
    _, merged3 = collector.collect_views_for_managers(
        [{"current_fund_code": "000001", "name": "甲", "company_name": "A"}],
        sample_size=10, sort_by_scale=False, resume=True)
    recs3 = [r for r in merged3 if r["fund_code"] == "000001"]
    quarters = {r["quarter"] for r in recs3}
    assert len(recs3) == len(quarters) == 2          # 旧季保留 + 新季入库
    assert {q["views"] for q in recs3 if q["quarter"] == collector.quarter} == {"新采观点"}


# ══ 7. auto_updater.write_freshness_file ═════════════════════════════

def test_write_freshness_file_real_and_placeholder(tmp_path):
    from maintenance.auto_updater import AutoUpdater
    (tmp_path / "manager_views.json").write_text(
        json.dumps({"views": [{"views": "x"}], "meta": {"total_views": 1,
                                                         "last_update": "2026-08-31"}},
                   ensure_ascii=False), encoding="utf-8")
    au = AutoUpdater(data_dir=tmp_path)
    path = au.write_freshness_file()
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    assert payload["initialized"] is True and payload["placeholder"] is False
    assert payload["files"]["views"]["count"] == 1
    # 空目录 → 占位态
    au2 = AutoUpdater(data_dir=tmp_path / "empty_sub")
    (tmp_path / "empty_sub").mkdir()
    payload2 = json.loads(Path(au2.write_freshness_file()).read_text(encoding="utf-8"))
    assert payload2["initialized"] is False and payload2["placeholder"] is True


def test_freshness_file_no_placeholder_note_with_real_data():
    """真实数据包内 data_freshness.json 不得再残留占位文案（v10.5 回归）"""
    fp = ROOT / "data" / "data_freshness.json"
    if not fp.exists():
        pytest.skip("data_freshness.json 不存在")
    payload = json.loads(fp.read_text(encoding="utf-8"))
    has_real = any((v or {}).get("count", 0) > 0 for v in payload.get("files", {}).values())
    if has_real:
        assert payload.get("placeholder") is False
        assert "占位骨架" not in (payload.get("note") or "")


# ══ 8. MCP 新工具直接调用 ════════════════════════════════════════════

def test_mcp_v105_tools_callable():
    mcp = pytest.importorskip("mcp_server")
    # X 光：非法 JSON / 合法数组
    assert "error" in mcp.portfolio_xray("not-json")
    assert "error" in mcp.portfolio_xray('{"code":"000001"}')  # 非数组
    out = mcp.portfolio_xray('[{"code":"000001"},{"code":"000002"}]')
    assert isinstance(out, dict)
    # 市场脉搏：真实数据非 error；占位数据为 degraded，两种都不抛异常
    pulse = mcp.get_market_pulse()
    assert isinstance(pulse, dict) and ("error" in pulse or "degraded" in pulse)


def test_mcp_optimize_accepts_max_weight():
    mcp = pytest.importorskip("mcp_server")
    r = mcp.optimize_portfolio_weights(json.dumps(_MATRIX), method="mvo", max_weight=0.4)
    assert "error" not in r
    assert all(w <= 0.4 + 1e-9 for w in r["weights"])
