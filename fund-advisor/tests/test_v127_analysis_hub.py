# -*- coding: utf-8 -*-
"""v12.7 统一投顾分析编排层契约测试。

覆盖四大模块 + 端到端协同、统一口径、诚实降级，全部离线、不依赖子进程。
"""
import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
for _p in (str(ROOT), str(SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from analysis import fund_analysis_hub as hub  # noqa: E402


# ── 统一口径 ──────────────────────────────────────────────────────
@pytest.mark.parametrize("raw,expected,ok", [
    ("平衡型", "平衡型", True),
    ("积极型", "成长型", True),       # recommender 词表 -> allocator 五档
    ("激进型", "进取型", True),
    ("aggressive", "进取型", True),   # user_profile 三档
    ("moderate", "平衡型", True),
    ("C3", "平衡型", True),
    ("R5", "进取型", True),
    ("unrecognized-xyz", "平衡型", False),
    (None, "平衡型", False),
])
def test_normalize_risk_level(raw, expected, ok):
    got, flag = hub.normalize_risk_level(raw)
    assert got == expected
    assert flag is ok


def test_normalize_holdings_unifies_code_weight_and_amount():
    rows = hub.normalize_holdings([
        {"fund_code": "1924", "weight": 0.4},        # 小数权重 -> 40%
        {"code": "017424", "amount": 60000},          # 仅金额
    ])
    assert [r["code"] for r in rows] == ["001924", "017424"]
    assert [r["weight"] for r in rows] == [40.0, 60.0]  # 权重缺口补给金额行，不是拍脑袋的 85/15
    assert sum(r["weight"] for r in rows) == pytest.approx(100.0, abs=0.01)
    assert all(r["weight"] > 0 for r in rows)  # 金额行不应被归零


def test_normalize_holdings_reserves_share_only_when_weights_already_full():
    rows = hub.normalize_holdings([{"code": "001924", "weight": 100},
                                   {"code": "017424", "amount": 60000}])
    # 权重已占满 100%，无法反推金额行占比 -> 按 MIXED_AMOUNT_RESERVE 约定预留，并如实可查
    assert [r["weight"] for r in rows] == [100.0 - hub.MIXED_AMOUNT_RESERVE,
                                           hub.MIXED_AMOUNT_RESERVE]
    assert sum(r["weight"] for r in rows) == pytest.approx(100.0, abs=0.01)


def test_normalize_holdings_equal_weight_when_no_weight():
    rows = hub.normalize_holdings([{"code": "001924"}, {"code": "017424"}])
    assert [r["weight"] for r in rows] == [50.0, 50.0]


# ── 功能 1：基金分析 ──────────────────────────────────────────────
def test_analyze_fund_covers_three_dimensions_with_degradation():
    r = hub.analyze_fund("001924")
    assert r["code"] == "001924"
    assert r["name"]  # 基本信息
    assert len(r["performance"]) == 10  # 业绩表现（10 周期）
    assert r["risk_metrics_source"] == "period_returns_proxy"
    assert r["degraded"] is True
    assert r["risk_metrics"]["risk_level"]  # 风险指标降级也有风险等级


def test_analyze_fund_exact_risk_metrics_with_nav():
    nav = [1.0, 1.02, 1.01, 1.05, 1.03, 1.08, 1.06, 1.1, 1.12, 1.09]
    r = hub.analyze_fund("001924", nav_series=nav)
    assert r["degraded"] is False
    assert r["risk_metrics_source"] == "nav_series"
    assert r["risk_metrics"]["annualized"] is not None
    assert r["risk_metrics"]["max_drawdown"] is not None


def test_analyze_fund_unknown_code():
    r = hub.analyze_fund("999999")
    assert r["degraded"] is True
    assert "未找到" in r["note"]


# ── 功能 2：组合分析 ──────────────────────────────────────────────
def test_analyze_portfolio_covers_four_dimensions_with_nav():
    holdings = [{"code": "001924", "weight": 50}, {"code": "017424", "weight": 50}]
    nav_map = {
        "001924": [1.0, 1.02, 1.01, 1.04, 1.03, 1.06, 1.05, 1.08, 1.07, 1.1],
        "017424": [1.0, 1.005, 1.01, 1.008, 1.015, 1.02, 1.018, 1.025, 1.03, 1.028],
    }
    r = hub.analyze_portfolio(holdings, nav_map=nav_map)
    assert r["degraded"] is False
    m = r["metrics"]
    assert m["total_return"] is not None      # 收益
    assert m["volatility"] is not None        # 波动
    assert m["max_drawdown"] is not None      # 回撤
    c = r["correlation"]
    assert c["method"] == "pearson"           # 相关性
    assert c["matrix"][0][1] is not None
    assert r["correlation"]["matrix"][0][1] == r["correlation"]["matrix"][1][0]


def test_analyze_portfolio_degrades_without_nav():
    r = hub.analyze_portfolio([{"code": "001924", "weight": 100}])
    assert r["degraded"] is True
    assert r["metrics"]["approx_1y_return"] is not None
    assert r["correlation"]["degraded"] is True
    assert r["correlation"]["method"] == "asset_class_prior"


def test_correlation_matrix_improved_prior_not_flat_half():
    r = hub.correlation_matrix([
        {"code": "001924", "name": "某混合基金"},
        {"code": "017424", "name": "某货币基金"},
    ])
    # 混合 vs 货币 应显著低于 0.5，而非"一律 0.5"
    assert r["matrix"][0][1] < 0.5


# ── 功能 3：资产配置 ──────────────────────────────────────────────
def test_allocate_normalizes_risk_and_wires_optimizer():
    r = hub.allocate(100000, risk_level="aggressive", horizon_years=20, goal="养老",
                     optimize="equal_risk", vols=[0.05, 0.03, 0.08, 0.12, 0.2, 0.15],
                     corr=[[1.0 if i == j else 0.1 for j in range(6)] for i in range(6)])
    assert r["risk_profile"]["risk_level"] == "进取型"
    assert r["normalized_risk_level"] == 5
    assert r["optimization"]["applied"] is True
    assert sum(r["optimization"]["weights"]) == pytest.approx(1.0, abs=0.01)
    assert r["saa"]


def test_allocate_optimizer_honest_degradation():
    r = hub.allocate(100000, risk_level="平衡型", optimize="equal_risk")
    assert r["optimization"]["applied"] is False
    assert "vols" in r["optimization"]["note"] and "未优化" in r["optimization"]["note"]


def test_allocate_suitability_check():
    r = hub.allocate(100000, risk_level="稳健型",
                     funds=[{"code": "001924", "name": "高风基金", "risk_level": "R5"}])
    assert any(not s["match"] for s in r["suitability"])


# ── 功能 4：智能投顾 ──────────────────────────────────────────────
def test_advise_consumes_profile_goal_and_portfolio():
    r = hub.advise(
        risk_level="积极型", amount=100000, horizon_years=10, goal_scene="教育",
        goal={"name": "教育金", "target_amount": 500000,
              "current_amount": 100000, "deadline": "2036-01-01"},
        holdings=[{"code": "001924", "weight": 100}],
    )
    assert r["risk_profile"]["normalized"] == "成长型"
    assert r["allocation"]["risk_profile"]["risk_level"] == "成长型"
    assert r["goal_report"]["degraded"] is False
    assert r["goal_report"]["required_annualized"] is not None
    assert "portfolio" in r
    assert r["suggestions"]


def test_advise_warns_on_unrecognized_risk():
    r = hub.advise(risk_level="not-a-level")
    assert any("无法识别" in w for w in r["warnings"])


def test_advise_infeasible_goal_warning():
    r = hub.advise(risk_level="稳健型", goal={
        "name": "激进目标", "target_amount": 10000000,
        "current_amount": 10000, "deadline": "2027-01-01"})
    assert any("过高" in w for w in r["warnings"])


# ── 端到端协同 ────────────────────────────────────────────────────
def test_full_advisory_data_flows_across_modules():
    r = hub.full_advisory(
        risk_level="平衡型", amount=200000, horizon_years=8, goal_scene="养老",
        fund_codes=["001924", "017424"],
        holdings=[{"code": "001924", "weight": 60}, {"code": "017424", "weight": 40}],
    )
    # 基金分析 -> 组合分析 -> 配置 -> 建议 四段输出都出现且口径一致
    assert set(r["funds"].keys()) == {"001924", "017424"}
    assert r["portfolio"]["correlation"]["codes"] == ["001924", "017424"]
    assert r["advice"]["risk_profile"]["normalized"] == "平衡型"
    assert r["asof"] == r["advice"]["asof"]
    assert r["disclaimer"]


def test_formatters_produce_readable_text():
    f = hub.format_fund_report(hub.analyze_fund("001924"))
    assert "基金分析" in f and "业绩表现" in f
    p = hub.format_portfolio_report(hub.analyze_portfolio([{"code": "001924", "weight": 100}]))
    assert "组合分析" in p
    a = hub.format_advice(hub.advise(risk_level="稳健型"))
    assert "智能投顾建议" in a


# ─────────────────────────────────────────────────────────────────
# v12.8 编排层"最后一公里"：文本交付质量 + 金额型目标接线
# （并入本文件以守住 SkillHub 200 文件上限——单独开 test_v128_hub_delivery.py
#  会把整包顶到 201 个文件；被测对象同为本模块，不另设文件）
# ─────────────────────────────────────────────────────────────────
from datetime import date as _date, timedelta as _timedelta  # noqa: E402




# ── 基金层：业绩行要对齐"收益一律与同类中位、样本量一起给" ──────────
def test_analyze_fund_surfaces_peer_count_and_rank():
    r = hub.analyze_fund("001924")
    assert r.get("performance"), "在库基金应能取到业绩层"
    p1y = r["performance"].get("perf_1y") or {}
    assert p1y.get("peer_count"), "product_screener.detail 已算出样本量，编排层不得丢弃"
    assert p1y.get("rank"), "同类排名已算出，编排层不得丢弃"
    assert p1y.get("peer_median") is not None


def test_fund_report_shows_median_rank_percentile():
    r = hub.analyze_fund("001924")
    text = hub.format_fund_report(r)
    assert "中位" in text and "排名" in text and "分位" in text
    assert "/" in text  # 排名形如 1022/2188
    # 分位取整（对齐 products detail 的口径），不再出现 74.6% 一位小数。
    # 分位值随全量数据刷新漂移（v12.9 刷新后 001924 已不是 74/75%），
    # 断言格式与条数而非具体数值，避免把"数据变了"误判成"代码坏了"。
    import re
    pcts = re.findall(r"分位 (\d+)%", text)
    assert len(pcts) == len(r["performance"]), "每个周期都要给分位"
    assert all(0 <= int(p) <= 100 for p in pcts)
    assert not re.search(r"分位 \d+\.\d", text), "分位应取整"


# ── 组合层：穿透行不再裸打列表、不再出现空括号 ────────────────────
def test_portfolio_report_penetration_line_is_human_readable():
    r = hub.analyze_portfolio([{"code": "001924", "weight": 60},
                               {"code": "110022", "weight": 40}])
    text = hub.format_portfolio_report(r)
    assert "[{'code'" not in text, "穿透行不得把 matched_funds 原样打印成 Python 列表"
    assert "识别 1 只" in text
    assert "未匹配 1 只: 110022" in text, "unmatched 必须读出来，不能静默"
    assert "多样化评分" in text and "/100" in text
    assert "（）" not in text, "空括号是格式残留"


# ── 配置层：allocate 文本模式不再是裸 SAA JSON ────────────────────
def test_allocation_report_renders_saa_and_optimization_degrade():
    plan = hub.allocate(500000, risk_level="进取型", horizon_years=10)
    text = hub.format_allocation_report(plan)
    assert "战略配置" in text and "股基" in text and "元）" in text
    assert "核心-卫星" in text
    assert "优化：未启用" in text, "没给 vols/corr 时要如实说未优化"
    assert "数据截至" in text and hub.DISCLAIMER in text


def test_allocation_report_error_path():
    assert hub.format_allocation_report({"error": "金额必须为正"}).startswith("配置失败")


# ── 目标接线：金额型目标要能走进 advise ──────────────────────────
def test_advise_with_amount_goal_produces_goal_report():
    from datetime import date, timedelta
    deadline = (date.today() + timedelta(days=3650)).isoformat()
    r = hub.advise(risk_level="平衡型", amount=100000, horizon_years=10,
                   goal={"name": "购房", "target_amount": 1000000,
                         "current_amount": 100000, "deadline": deadline})
    gr = r.get("goal_report")
    assert gr and not gr.get("degraded")
    assert gr["required_annualized"] is not None
    assert any("所需年化" in s for s in r["suggestions"]), "达成口径要进建议正文"
    assert any("购房" in s for s in [gr["name"]])


def test_advise_zero_current_goal_flags_infeasible_path():
    from datetime import date, timedelta
    deadline = (date.today() + timedelta(days=3650)).isoformat()
    r = hub.advise(risk_level="平衡型", horizon_years=10,
                   goal={"name": "投资目标", "target_amount": 1000000,
                         "deadline": deadline})
    gr = r.get("goal_report")
    assert gr and not gr.get("degraded")
    assert r["warnings"], "0 本金追百万目标必须给出不可行提示，不能只字不提"


@pytest.mark.parametrize("text,years,scene,goal_keys", [
    ("", 5, "", None),
    ("养老", 5, "养老", None),                      # 场景词，v12.7 行为不变
    ("1000000", 10, "", {"target_amount": 1000000.0, "deadline": True}),
    ("购房:1000000:200000:2031-12-31", 10, "",
     {"name": "购房", "target_amount": 1000000.0, "current_amount": 200000.0,
      "deadline": "2031-12-31"}),
])
def test_parse_goal_arg_forms(text, years, scene, goal_keys):
    got_scene, got_goal = hub._parse_goal_arg(text, years)
    assert got_scene == scene
    if goal_keys is None:
        assert got_goal is None
    else:
        assert isinstance(got_goal, dict)
        for k, v in goal_keys.items():
            if v is True:
                assert got_goal.get(k)  # deadline 由 --years 推出，非空即可
            else:
                assert got_goal.get(k) == v


# ── 端到端：full 文本模式要露出全链 ──────────────────────────────
def test_full_report_shows_portfolio_allocation_advice_sections():
    r = hub.full_advisory(
        risk_level="进取型", amount=500000, horizon_years=10,
        goal={"name": "投资目标", "target_amount": 1000000,
              "deadline": "2036-12-31"},
        holdings=[{"code": "001924", "weight": 60}, {"code": "110022", "weight": 40}])
    text = hub.format_full_report(r)
    assert "【组合分析】" in text, "full 文本模式必须露出组合层，不能只有建议"
    assert "【资产配置】" in text, "full 文本模式必须露出配置层"
    assert "【智能投顾建议】" in text
    # 建议层把组合与目标两层结论带上
    assert "缺口" in text or "所需年化" in text


def test_full_report_omits_absent_layers():
    r = hub.full_advisory(risk_level="稳健型", amount=100000, horizon_years=3)
    text = hub.format_full_report(r)
    assert "【组合分析】" not in text, "没给 holdings 就不该有组合段"
    assert "【资产配置】" in text and "【智能投顾建议】" in text


def test_full_advisory_version_bumped():
    r = hub.full_advisory(risk_level="平衡型", amount=10000, horizon_years=1)
    assert str(r.get("version", "")).startswith("12.9"), "报告版本口径要跟版本链走"


# ── v12.9.1 边界回归：统一编排层 ─────────────────────────────────

def test_normalize_holdings_ignores_nonfinite_and_boolean_values():
    rows = hub.normalize_holdings([
        {"code": "000001", "weight": float("inf")},
        {"code": "000002", "weight": 50},
        {"code": "000003", "amount": float("inf")},
        {"code": "000004", "amount": True},
        {"code": "000005", "amount": 100},
    ])
    by_code = {r["code"]: r for r in rows}
    assert set(by_code) == {"000002", "000005"}
    assert by_code["000002"]["weight"] == 50.0
    assert by_code["000005"]["weight"] == 50.0
    assert by_code["000005"]["amount"] == 100.0
    assert all(math.isfinite(r["weight"]) for r in rows)


def test_normalize_holdings_merges_duplicate_codes():
    rows = hub.normalize_holdings([
        {"code": "001924", "weight": 60},
        {"code": "001924", "weight": 40},
    ])
    assert len(rows) == 1
    assert rows[0]["code"] == "001924"
    assert rows[0]["weight"] == 100.0


def test_analyze_fund_and_portfolio_handle_invalid_nav_without_crash():
    fund = hub.analyze_fund("001924", nav_series=["bad", 1.0])
    assert fund["degraded"] is True
    portfolio = hub.analyze_portfolio(
        [{"code": "000001", "weight": 100}],
        nav_map={"000001": [0, 1, 2]},
    )
    assert portfolio["degraded"] is True
    corr = hub.correlation_matrix(
        [{"code": "000001", "name": "股票基金"}, {"code": "000002", "name": "债券基金"}],
        nav_map={"000001": ["bad", 1, 2], "000002": [1, 2, 3]},
    )
    assert corr["degraded"] is True


def test_allocate_rejects_invalid_amount_horizon_and_optimizer_dimensions():
    assert "error" in hub.allocate(-1000, risk_level="平衡型")
    assert "error" in hub.allocate(1000, risk_level="平衡型", horizon_years=float("nan"))
    plan = hub.allocate(1000, risk_level="平衡型", optimize="equal_risk", vols=[0.1])
    assert plan["optimization"]["applied"] is False
    assert "维度" in plan["optimization"]["note"]


def test_allocate_mean_variance_converts_correlation_to_covariance():
    plan = hub.allocate(
        100000, risk_level="平衡型", optimize="mean_variance",
        vols=[0.05, 0.10, 0.15, 0.20, 0.25, 0.30],
        corr=[[1.0 if i == j else 0.1 for j in range(6)] for i in range(6)],
        expected_returns=[0.02, 0.03, 0.04, 0.05, 0.06, 0.07],
    )
    assert plan["optimization"]["applied"] is True
    assert abs(sum(plan["optimization"]["weights"]) - 1.0) < 0.01


def test_advise_invalid_goal_values_degrade_instead_of_raising():
    result = hub.advise(goal={
        "name": "坏目标", "target_amount": "bad", "current_amount": None,
        "deadline": "2030-01-01",
    })
    assert result["goal_report"]["degraded"] is True
    assert result["warnings"]


def test_parse_goal_arg_rejects_invalid_numbers_and_horizon():
    with pytest.raises(ValueError):
        hub._parse_goal_arg("goal:abc", 3)
    with pytest.raises(ValueError):
        hub._parse_goal_arg("goal:100:-1:2030-01-01", 3)
    with pytest.raises(ValueError):
        hub._parse_goal_arg("1000", float("nan"))


def test_full_advisory_deduplicates_fund_codes():
    result = hub.full_advisory(risk_level="平衡型", amount=10000,
                               fund_codes=["001924", "001924"])
    assert list(result["funds"]) == ["001924"]


# ── MCP 面：goal_json 参数（工具数不变，仍是 86）─────────────────
def test_mcp_smart_advice_accepts_goal_json():
    import mcp_server
    from datetime import date, timedelta
    deadline = (date.today() + timedelta(days=3650)).isoformat()
    goal_json = '{"name":"教育","target_amount":800000,"current_amount":100000,"deadline":"%s"}' % deadline
    text = mcp_server.get_smart_advice(risk_level="平衡型", years=10, goal_json=goal_json)
    assert "教育" in text and "所需年化" in text


def test_mcp_smart_advice_goal_json_defaults_deadline_from_years():
    import mcp_server
    text = mcp_server.get_smart_advice(risk_level="平衡型", years=10,
                                       goal_json='{"target_amount":1000000}')
    assert "目标「投资目标」" in text, "deadline 缺省时要按 years 起算，不静默丢目标"


def test_mcp_full_advisory_tool_accepts_goal_json():
    import mcp_server
    import json
    r = json.loads(mcp_server.run_full_advisory_tool(
        risk_level="平衡型", years=10, goal_json='{"target_amount":1000000}'))
    gr = (r.get("advice") or {}).get("goal_report") or {}
    assert not gr.get("degraded"), "goal_json 接线后 full 工具也要带上目标跟踪结果"
    assert gr.get("years_left") is not None
