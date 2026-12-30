"""test_v122_quarterly.py — 季度持仓环比引擎离线测试

全部吃 tmp 目录里的两季合成快照与两期观点，不联网、不碰真实 data/。
断言口径来自"十大重仓披露口径 + 可见样本"，因此只校验方向与计数，不校验绝对金额。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import analysis.quarterly_diff as qd  # noqa: E402


def _snap(quarter: str, asof: str, funds):
    return {"h": [{"fc": fc, "fn": fn, "mg": mg, "co": co, "q": quarter, "d": asof,
                   "ss": [[sc, nm, w] for sc, nm, w in stocks]}
                  for fc, fn, mg, co, stocks in funds],
            "m": {"count": len(funds), "quarter": quarter, "asof": asof}}


Q2_FUNDS = [
    ("001924", "测试一号", "艾测", "A基金",
     [("600000", "浦发银行", 2.0), ("600001", "邯郸钢铁", 1.5), ("600002", "涪陵电力", 1.0)]),
    ("017424", "测试二号", "艾测", "A基金",
     [("600000", "浦发银行", 1.0), ("600004", "现钢股份", 2.0)]),
    ("000001", "测试三号", "贝测", "B基金",
     [("600005", "武钢股份", 3.0), ("600000", "浦发银行", 1.0)]),
]

Q3_FUNDS = [
    ("001924", "测试一号", "艾测", "A基金",
     [("600000", "浦发银行", 3.0), ("600001", "邯郸钢铁", 1.5), ("600003", "中信证券", 1.2)]),
    ("017424", "测试二号", "艾测", "A基金",
     [("600000", "浦发银行", 2.0), ("600004", "现钢股份", 1.0), ("600003", "中信证券", 0.8)]),
    ("000001", "测试三号", "贝测", "B基金",
     [("600005", "武钢股份", 2.0), ("600000", "浦发银行", 1.0)]),
]

TWO_FUND_PORTFOLIO = [{"code": "001924", "weight": 60}, {"code": "017424", "weight": 40}]


@pytest.fixture
def two_quarter_dir(tmp_path):
    root = tmp_path / "two"          # 每个夹具各自占一个子目录，同一测试里两个夹具互不污染
    hist = root / "holdings_history"
    hist.mkdir(parents=True)
    (hist / "2026Q2.json").write_text(json.dumps(_snap("2026Q2", "2026-06-30", Q2_FUNDS),
                                                 ensure_ascii=False), encoding="utf-8")
    (hist / "2026Q3.json").write_text(json.dumps(_snap("2026Q3", "2026-09-30", Q3_FUNDS),
                                                 ensure_ascii=False), encoding="utf-8")
    views = {"views": [
        {"manager_name": "艾测", "fund_code": "001924", "quarter": "2026Q2",
         "views": "维持防御观望，外部冲击带来承压、风险与挑战，下行担忧上升"},
        {"manager_name": "贝测", "fund_code": "000001", "quarter": "2026Q3",
         "views": "持续看好结构性机会，积极布局复苏与回暖方向"},
        {"manager_name": "艾测", "fund_code": "001924", "quarter": "2026Q3",
         "views": "看好高景气与机遇，加仓信心充足"},
    ], "meta": {"total_views": 3, "quarter": "2026Q3", "target_quarter": "2026Q3"}}
    (root / "manager_views.json").write_text(json.dumps(views, ensure_ascii=False),
                                             encoding="utf-8")
    return root


@pytest.fixture
def single_quarter_dir(tmp_path):
    root = tmp_path / "one"
    hist = root / "holdings_history"
    hist.mkdir(parents=True)
    (hist / "2026Q3.json").write_text(json.dumps(_snap("2026Q3", "2026-09-30", Q3_FUNDS),
                                                 ensure_ascii=False), encoding="utf-8")
    return root


# ══ 季度发现 ════════════════════════════════════════════════════

def test_quarters_available_sorted(two_quarter_dir):
    assert qd.quarters_available(two_quarter_dir) == ["2026Q2", "2026Q3"]


def test_resolve_pair_defaults_to_last_two(two_quarter_dir):
    assert qd.resolve_pair(data_dir=two_quarter_dir) == ("2026Q2", "2026Q3")


def test_resolve_pair_explicit_and_missing(two_quarter_dir, tmp_path):
    assert qd.resolve_pair("2026Q3", "2026Q3", data_dir=two_quarter_dir) == ("2026Q3", "2026Q3")
    prev, curr = qd.resolve_pair(data_dir=tmp_path / "no-archive-here")
    assert curr == "" and prev is None


def test_load_quarter_rows_normalizes(two_quarter_dir):
    rows = qd.load_quarter_rows("2026Q3", two_quarter_dir)
    assert len(rows) == 8
    assert {r["fund_code"] for r in rows} == {"001924", "017424", "000001"}
    assert qd.load_quarter_rows("2026Q1", two_quarter_dir) == []


# ══ 1. 群体动作 ═════════════════════════════════════════════════

def test_cross_fund_moves_direction(two_quarter_dir):
    r = qd.cross_fund_moves(data_dir=two_quarter_dir, min_funds=2)
    assert r["degraded"] is False and r["quarters"] == ["2026Q2", "2026Q3"]
    assert r["sample"] == {"funds_prev": 3, "funds_curr": 3, "stocks": 6}

    accum = {x["stock_code"]: x for x in r["accumulating"]}
    assert "600003" in accum and "600000" in accum
    assert accum["600000"]["up_funds"] == 2          # 两只基金同时加浦发
    assert accum["600000"]["avg_weight_delta"] == pytest.approx(0.67, abs=0.01)

    assert {x["stock_code"] for x in r["new_entries"]} == {"600003"}
    assert {x["stock_code"] for x in r["exits"]} == {"600002"}
    assert r["disclaimer"] and r["generated_at"]


def test_cross_fund_moves_min_funds_filters_broad(two_quarter_dir):
    broad = {x["stock_code"] for x in qd.cross_fund_moves(
        data_dir=two_quarter_dir, min_funds=2)["accumulating"]}
    assert "600001" not in broad                     # 只有 1 只基金持有，够不上 min_funds
    loose = qd.cross_fund_moves(data_dir=two_quarter_dir, min_funds=1)
    dist = {x["stock_code"]: x for x in loose["distributing"]}
    assert "600005" in dist and dist["600005"]["avg_weight_delta"] < 0


def test_cross_fund_moves_degrades_without_history(single_quarter_dir):
    r = qd.cross_fund_moves(data_dir=single_quarter_dir)
    assert r["degraded"] is True and "环比" in r["note"]


# ══ 2. 组合迁移 ═════════════════════════════════════════════════

def test_portfolio_drift_moves_and_counts(two_quarter_dir):
    r = qd.portfolio_drift(TWO_FUND_PORTFOLIO, data_dir=two_quarter_dir)
    assert r["degraded"] is False and r["funds_matched"] == ["001924", "017424"]
    moves = {x["stock_code"]: x for x in r["moves"]}
    assert moves["600003"]["status"] == "新进" and moves["600003"]["delta"] > 0
    assert moves["600002"]["status"] == "退出"
    assert moves["600000"]["status"] == "增持"
    assert moves["600004"]["status"] == "减持"
    assert "600001" not in moves                      # 0.9pp → 0.9pp，未变不进迁移清单
    assert r["counts"] == {"added": 1, "removed": 1, "increased": 1, "decreased": 1}
    assert r["visible_turnover"] == pytest.approx(2 / 5, abs=0.01)


def test_portfolio_drift_exposure_uses_portfolio_weights(two_quarter_dir):
    r = qd.portfolio_drift(TWO_FUND_PORTFOLIO, data_dir=two_quarter_dir)
    expo_curr = {x["stock_code"]: x["exposure_curr"] for x in r["moves"]}
    # 60/40 权重 × 占净值比：600000 = 0.6*3.0 + 0.4*2.0
    assert expo_curr["600000"] == pytest.approx(2.6, abs=0.01)
    assert expo_curr["600003"] == pytest.approx(0.6 * 1.2 + 0.4 * 0.8, abs=0.01)


def test_portfolio_drift_overlap_rises(two_quarter_dir):
    r = qd.portfolio_drift(TWO_FUND_PORTFOLIO, data_dir=two_quarter_dir)
    assert r["overlap"]["prev"] == pytest.approx(0.25)   # 共有 1 / 并集 4
    assert r["overlap"]["curr"] == pytest.approx(0.5)    # 共有 2 / 并集 4
    assert r["overlap"]["delta"] > 0


def test_portfolio_drift_concentration_and_missing(two_quarter_dir):
    r = qd.portfolio_drift(TWO_FUND_PORTFOLIO, data_dir=two_quarter_dir)
    assert set(r["hhi"]) == {"prev", "curr", "delta"}
    assert r["hhi"]["curr"] > 0
    only_one = qd.portfolio_drift([{"code": "001924", "weight": 60},
                                   {"code": "999999", "weight": 40}], data_dir=two_quarter_dir)
    assert only_one["funds_missing_snapshot"] == ["999999"]


def test_portfolio_drift_degraded_paths(two_quarter_dir, single_quarter_dir):
    assert qd.portfolio_drift([], data_dir=two_quarter_dir)["degraded"] is True
    r = qd.portfolio_drift(TWO_FUND_PORTFOLIO, data_dir=single_quarter_dir)
    assert r["degraded"] is True and "上一季" in r["note"]


# ══ 3. 经理调仓画像 ═════════════════════════════════════════════

def test_manager_activity_by_codes(two_quarter_dir):
    r = qd.manager_activity(fund_codes=["001924"], data_dir=two_quarter_dir)
    assert r["funds_compared"] == 1
    f = r["active_funds"][0]
    assert {x["stock_code"] for x in f["added"]} == {"600003"}
    assert {x["stock_code"] for x in f["removed"]} == {"600002"}
    assert f["increased"][0]["stock_code"] == "600000"
    assert f["signal"] == "基本维持"                  # 1 增 1 减，动作不足以定性
    assert f["turnover"] == pytest.approx(2 / 6, abs=0.01)   # (新1+退1)/(3+3)


def test_manager_activity_by_manager_aggregates(two_quarter_dir):
    r = qd.manager_activity(manager_name="艾测", data_dir=two_quarter_dir)
    agg = r["most_active_managers"]
    assert len(agg) == 1 and agg[0]["manager_name"] == "艾测"
    assert agg[0]["funds"] == 2 and agg[0]["added"] == 2
    assert r["funds_compared"] == 2


def test_manager_activity_scans_all_when_unfiltered(two_quarter_dir):
    r = qd.manager_activity(data_dir=two_quarter_dir)
    assert r["funds_compared"] == 3
    names = {m["manager_name"] for m in r["most_active_managers"]}
    assert names == {"艾测", "贝测"}


def test_manager_activity_degrades_without_history(single_quarter_dir):
    r = qd.manager_activity(data_dir=single_quarter_dir)
    assert r["degraded"] is True and "基线" in r["note"]


# ══ 4. 观点迁移 ═════════════════════════════════════════════════

def test_sentiment_shift_delta(two_quarter_dir):
    r = qd.sentiment_shift(data_dir=two_quarter_dir)
    assert r["degraded"] is False
    assert r["quarters"] == ["2026Q3", "2026Q2"]
    assert r["target_quarter"] == "2026Q3"
    assert r["delta"]["from"] == "2026Q2" and r["delta"]["to"] == "2026Q3"
    assert r["delta"]["score_delta"] > 0             # 谨慎 → 看好
    q3 = [p for p in r["by_quarter"] if p["quarter"] == "2026Q3"][0]
    assert q3["views"] == 2 and q3["positive_pct"] == 100.0


def test_sentiment_shift_single_quarter_note(tmp_path):
    (tmp_path / "manager_views.json").write_text(json.dumps({
        "views": [{"manager_name": "甲", "quarter": "2026Q3", "views": "看好机遇"}],
        "meta": {"quarter": "2026Q3"}}, ensure_ascii=False), encoding="utf-8")
    r = qd.sentiment_shift(data_dir=tmp_path)
    assert r["degraded"] is False and r["delta"] == {}
    assert "只有一个报告期" in r["note"]


def test_sentiment_shift_empty_store_degrades(tmp_path):
    r = qd.sentiment_shift(data_dir=tmp_path)
    assert r["degraded"] is True and "view_collector" in r["note"]


# ══ 5. 一站式复盘与呈现 ═════════════════════════════════════════

def test_quarterly_review_bundles_all(two_quarter_dir):
    r = qd.quarterly_review(funds=TWO_FUND_PORTFOLIO, manager_name="艾测",
                            data_dir=two_quarter_dir)
    assert set(r) >= {"market_moves", "view_shift", "portfolio", "manager_activity",
                      "quarters", "generated_at", "disclaimer"}
    assert r["portfolio"]["degraded"] is False
    assert r["manager_activity"]["funds_compared"] == 2


def test_format_quarterly_report_is_complete_and_honest(two_quarter_dir):
    text = qd.format_quarterly_report(
        qd.quarterly_review(funds=TWO_FUND_PORTFOLIO, data_dir=two_quarter_dir))
    assert "2026Q2" in text and "2026Q3" in text
    assert "None" not in text                        # 曾经打印过 "对比区间: None"
    assert "不构成" in text or "非投资建议" in text


def test_format_quarterly_report_single_quarter(single_quarter_dir):
    r = qd.quarterly_review(data_dir=single_quarter_dir)
    text = qd.format_quarterly_report(r)
    assert "2026Q3" in text and "环比待下季" in text
    assert "None" not in text


# ══ 6. CLI ══════════════════════════════════════════════════════

@pytest.mark.parametrize("argv", [
    ["review"], ["moves"], ["sentiment"],
    ["drift", "--funds", "001924:60,017424:40"],
    ["activity", "--manager", "艾测"],
])
def test_cli_report_mode(argv, two_quarter_dir, monkeypatch, capsys):
    monkeypatch.setattr(qd, "DATA_DIR", two_quarter_dir)
    assert qd.main(argv) == 0
    out = capsys.readouterr().out
    assert out.strip() and "None" not in out


def test_cli_json_mode_emits_parsable_json(two_quarter_dir, monkeypatch, capsys):
    monkeypatch.setattr(qd, "DATA_DIR", two_quarter_dir)
    assert qd.main(["review", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["quarters"] == ["2026Q2", "2026Q3"]
    assert payload["market_moves"]["degraded"] is False


def test_cli_drift_without_funds_is_honest(two_quarter_dir, monkeypatch, capsys):
    monkeypatch.setattr(qd, "DATA_DIR", two_quarter_dir)
    assert qd.main(["drift"]) == 0
    assert "组合为空" in capsys.readouterr().out       # 没给组合就直说，不拿市场数据糊弄
    assert qd.main(["drift", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["degraded"] is True


def test_cli_sentiment_report_reads_chronologically(two_quarter_dir, monkeypatch, capsys):
    monkeypatch.setattr(qd, "DATA_DIR", two_quarter_dir)
    assert qd.main(["sentiment"]) == 0
    assert "对比区间: 2026Q2 → 2026Q3" in capsys.readouterr().out
