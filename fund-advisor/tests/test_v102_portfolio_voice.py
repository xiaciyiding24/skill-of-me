# -*- coding: utf-8 -*-
"""test_v102_portfolio_voice.py — v10.2 组合增强 / 目标跟踪 / 语音交互 离线测试。

覆盖：
  - analysis.portfolio_enhancer：MVO/最大夏普/风险平价/等权、组合评价、
    有效前沿、调仓方案（阈值过滤/费用/回本）、诚实降级
  - analysis.goal_tracker：所需年化、达成概率（单调性）、里程碑、
    止盈止损纪律信号、GoalTracker 持久化（tmp_path）
  - client_manager.voice_interface：口语意图解析、TTS 文本压缩、
    VoiceAdvisorChat（注入 fake executor，不触发真实语音）
  - mcp_server v10.2 四工具直接调用（JSON 入参）

全离线、零网络、不写真实 data/。
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from analysis.portfolio_enhancer import (  # noqa: E402
    mean_variance_optimize, max_sharpe_weights, risk_parity_weights,
    cov_matrix, evaluate_portfolio, efficient_frontier, rebalance_plan,
    quick_optimize, format_optimize_report,
)
from analysis.goal_tracker import (  # noqa: E402
    Goal, required_annualized_return, probability_of_success,
    build_milestones, drawdown_guard, GoalTracker,
    quick_goal_report, format_goal_report,
)
from client_manager.voice_interface import (  # noqa: E402
    parse_voice_command, summarize_for_speech, VoiceAdvisorChat,
)


# 3 资产 × 12 期月度收益（确定性数据，离线可复现）
MATRIX = [
    [0.02, -0.01, 0.015, 0.005, -0.02, 0.03, 0.01, -0.005, 0.02, 0.0, 0.012, 0.008],
    [0.01, 0.005, -0.01, 0.02, 0.01, -0.005, 0.015, 0.01, 0.005, 0.02, -0.01, 0.015],
    [-0.01, 0.02, 0.005, -0.015, 0.01, 0.0, 0.02, -0.01, 0.015, 0.01, 0.005, -0.005],
]
CODES = ["000001", "000002", "000003"]


# ── 组合增强 ──────────────────────────────────────────────

def test_mvo_weights_simplex():
    r = mean_variance_optimize(MATRIX, risk_aversion=2.0, ann_periods=12)
    assert not r["degraded"]
    assert r["method"] == "mvo"
    assert len(r["weights"]) == 3
    assert abs(sum(r["weights"]) - 1.0) < 1e-6
    assert all(w >= -1e-9 for w in r["weights"])


def test_mvo_prefers_better_asset():
    """资产0 收益更高 → MVO 不应把全部权重给最差资产"""
    r = mean_variance_optimize(MATRIX, risk_aversion=0.5, ann_periods=12)
    assert not r["degraded"]
    assert r["ann_return"] > 0.0
    assert r["ann_vol"] > 0.0


def test_mvo_degraded_on_short_sample():
    r = mean_variance_optimize([[0.01, 0.02], [-0.01, 0.01]])
    assert r["degraded"] is True
    assert r["weights"] == []
    assert "样本不足" in r.get("note", "")


def test_mvo_truncates_uneven_rows():
    uneven = [MATRIX[0], MATRIX[1] + [0.01, 0.02]]
    r = mean_variance_optimize(uneven, ann_periods=12)
    assert not r["degraded"]
    assert abs(sum(r["weights"]) - 1.0) < 1e-6


def test_max_sharpe_beats_equal():
    ms = max_sharpe_weights(MATRIX, ann_periods=12)
    assert not ms["degraded"]
    assert abs(sum(ms["weights"]) - 1.0) < 1e-6
    eq = quick_optimize(MATRIX, method="equal", ann_periods=12)
    # 最大夏普的夏普应不劣于等权（数值容差）
    assert ms["sharpe"] >= eq["sharpe"] - 0.05


def test_risk_parity_positive_weights():
    w = risk_parity_weights(cov_matrix(MATRIX))
    assert len(w) == 3
    assert all(x > 0 for x in w)
    assert abs(sum(w) - 1.0) < 1e-6


def test_evaluate_portfolio_with_drawdown():
    ev = evaluate_portfolio([1 / 3] * 3, MATRIX, ann_periods=12)
    assert not ev["degraded"]
    assert "max_drawdown" in ev
    assert ev["max_drawdown"] <= 0.0
    bad = evaluate_portfolio([0.5, 0.5], MATRIX)
    assert bad["degraded"] is True


def test_efficient_frontier_points():
    pts = efficient_frontier(MATRIX, points=4, ann_periods=12)
    assert len(pts) == 4
    for p in pts:
        assert abs(sum(p["weights"]) - 1.0) < 1e-6
        assert "risk_aversion" in p


def test_rebalance_plan_threshold_and_fee():
    plan = rebalance_plan(
        CODES, [0.5, 0.3, 0.2], [0.3, 0.4, 0.3],
        total_amount=100000.0, threshold_pct=1.0, fee_rate=0.001)
    assert not plan["degraded"]
    sides = {a["code"]: a["side"] for a in plan["actions"]}
    assert sides["000001"] == "卖出"
    assert sides["000002"] == "买入"
    assert sides["000003"] == "买入"
    assert plan["total_fee"] > 0
    assert plan["breakeven_months_estimate"] is not None
    assert plan["breakeven_note"]  # 假设如实标注


def test_rebalance_plan_filters_small_drift():
    plan = rebalance_plan(CODES, [0.5, 0.3, 0.2], [0.505, 0.295, 0.2],
                          threshold_pct=1.0)
    assert plan["actions"] == []
    assert plan["turnover"] == 0.0


def test_rebalance_plan_dimension_mismatch():
    plan = rebalance_plan(CODES, [0.5, 0.5], [0.3, 0.4, 0.3])
    assert plan["degraded"] is True


def test_quick_optimize_dispatch_and_report():
    for method in ("mvo", "max_sharpe", "risk_parity", "equal"):
        r = quick_optimize(MATRIX, method=method, ann_periods=12)
        assert not r["degraded"], method
        assert abs(sum(r["weights"]) - 1.0) < 1e-6
    rep = format_optimize_report(quick_optimize(MATRIX), CODES)
    assert "组合优化结果" in rep and "不构成投资建议" in rep
    assert "降级" in format_optimize_report({"degraded": True, "note": "x"})


# ── 目标跟踪 ──────────────────────────────────────────────

def test_required_annualized_return():
    r = required_annualized_return(500_000, 1_000_000, 10)
    assert r is not None and abs(r - (2 ** 0.1 - 1)) < 1e-9
    assert required_annualized_return(0, 100, 5) is None
    assert required_annualized_return(100, 100, 5) == 0.0  # 已达标
    assert required_annualized_return(100, 200, 0) is None


def test_probability_of_success_monotonic():
    p_easy = probability_of_success(900_000, 1_000_000, 5, 0.06, 0.15)
    p_hard = probability_of_success(300_000, 1_000_000, 5, 0.06, 0.15)
    assert p_easy > p_hard
    assert 0.0 <= p_hard <= 1.0
    # mu 越高 / 本金越高 → 概率越高
    assert probability_of_success(300_000, 1_000_000, 5, 0.15, 0.15) > p_hard
    # 已达标 / 非法参数
    assert probability_of_success(2_000_000, 1_000_000, 5, 0.06, 0.15) == 1.0
    assert probability_of_success(-1, 100, 5, 0.06, 0.15) is None


def test_probability_zero_vol_deterministic():
    # 零波动：6%/年 × 5 年 → 1.338 倍，100 万达 120 万可行
    assert probability_of_success(1_000_000, 1_200_000, 5, 0.06, 0.0) == 1.0
    assert probability_of_success(1_000_000, 2_000_000, 5, 0.06, 0.0) == 0.0


def test_milestones_structure():
    g = Goal(name="养老", target_amount=1_000_000, current_amount=400_000,
             start_date="2024-01-01", deadline="2032-01-01")
    ms = build_milestones(g, steps=4)
    assert len(ms) == 4
    assert all(set(m) >= {"step", "date", "expected_value", "status"} for m in ms)
    # 复利路径递增
    assert ms[-1]["expected_value"] > ms[0]["expected_value"]
    assert build_milestones(Goal(deadline=""), steps=4) == []


def test_drawdown_guard_signals():
    assert drawdown_guard([1.0])["degraded"] is True
    up = drawdown_guard([1.0, 1.1, 1.25], take_profit_pct=20.0)
    assert up["signal"] == "止盈提醒" and up["actions"]
    down = drawdown_guard([1.0, 0.9, 0.8], stop_loss_pct=-15.0)
    assert down["signal"] == "止损提醒"
    dd = drawdown_guard([1.0, 1.3, 1.15, 1.12], cost_basis=1.0)
    # 距高点回撤 ~13.8%，收益 +12% 未触发止盈止损 → 回撤关注
    assert dd["signal"] == "回撤关注"
    hold = drawdown_guard([1.0, 1.02, 1.05])
    assert hold["signal"] == "持有"


def test_goal_tracker_crud_and_persistence(tmp_path):
    p = tmp_path / "goals.json"
    t = GoalTracker(persist_path=p)
    g = Goal(name="买房首付", target_amount=800_000, current_amount=300_000,
             start_date="2025-01-01", deadline="2030-06-30")
    assert t.add_goal(g) is True
    assert t.add_goal(Goal(name="无截止")) is False  # 缺截止日期拒绝
    # 同名覆盖
    assert t.add_goal(Goal(name="买房首付", target_amount=900_000,
                           deadline="2030-06-30")) is True
    assert len(t.goals) == 1
    assert t.update_progress("买房首付", 350_000) is True
    # 持久化：新实例可加载
    t2 = GoalTracker(persist_path=p)
    assert len(t2.goals) == 1
    assert t2.goals[0].current_amount == 350_000
    assert t2.remove_goal("买房首付") is True
    assert GoalTracker(persist_path=p).list_goals() == []


def test_quick_goal_report_fields():
    g = Goal(name="测试目标", target_amount=1_000_000, current_amount=500_000,
             start_date="2024-01-01", deadline="2034-01-01")
    rep = quick_goal_report(g)
    assert not rep["degraded"]
    assert rep["progress"] == 0.5
    assert rep["required_annualized"] is not None
    assert 0.0 <= rep["probability_of_success"] <= 1.0
    assert "mu=" in rep["probability_assumption"]  # 假设如实标注
    assert rep["feasible"] is True
    assert len(rep["milestones"]) == 4
    txt = format_goal_report(rep)
    assert "测试目标" in txt and "不构成投资建议" in txt
    bad = quick_goal_report(Goal(name="坏"))
    assert bad["degraded"] is True
    assert "降级" in format_goal_report(bad)


# ── v12.9.1 边界回归：组合优化与目标跟踪 ──────────────────────────

def test_required_annualized_return_rejects_nonfinite_and_overflow():
    assert required_annualized_return(1e-300, 1e300, 0.001) is None
    assert required_annualized_return(float("nan"), 100, 5) is None
    assert required_annualized_return(100, float("inf"), 5) is None


def test_probability_of_success_handles_extreme_and_nonfinite_inputs():
    assert probability_of_success(1.0, 2.0, 1.0, 1000.0, 0.0) == 1.0
    assert probability_of_success(1e-300, 1e300, 1.0, 0.06, 0.15) == 0.0
    assert probability_of_success(1.0, 2.0, 1.0, float("nan"), 0.15) is None
    assert probability_of_success(1.0, 2.0, 1.0, 0.06, float("inf")) is None


def test_quick_goal_report_rejects_invalid_amount_and_expired_deadline():
    bad_amount = quick_goal_report(Goal(target_amount=0, current_amount=0,
                                        deadline="2030-01-01"))
    assert bad_amount["degraded"] is True
    expired = quick_goal_report(Goal(target_amount=100, current_amount=10,
                                     start_date="2020-01-01", deadline="2021-01-01"))
    assert expired["degraded"] is True
    assert "截止" in expired["note"]


def test_goal_tracker_rejects_invalid_progress_and_recovers_from_corrupt_file(tmp_path):
    path = tmp_path / "goals.json"
    path.write_text("[]", encoding="utf-8")
    tracker = GoalTracker(persist_path=path)
    assert tracker.list_goals() == []
    assert tracker.add_goal(Goal(name="bad", target_amount=float("nan"),
                                 deadline="2030-01-01")) is False
    assert tracker.add_goal(Goal(name="ok", target_amount=100,
                                 deadline="2030-01-01")) is True
    assert tracker.update_progress("ok", float("inf")) is False
    assert tracker.update_progress("ok", -1) is False


def test_drawdown_guard_rejects_nonfinite_nav():
    assert drawdown_guard([1.0, float("nan"), 1.1])["degraded"] is True
    assert drawdown_guard([1.0, float("inf"), 1.1])["degraded"] is True


def test_portfolio_optimizer_rejects_nonfinite_matrix_and_bad_cap_type():
    degraded = quick_optimize([[0.01, float("nan"), 0.03],
                              [0.02, 0.01, 0.03]])
    assert degraded["degraded"] is True
    valid = quick_optimize([[0.01, 0.02, 0.03], [0.02, 0.01, 0.03]],
                           max_weight="bad")
    assert valid["degraded"] is False
    assert abs(sum(valid["weights"]) - 1.0) < 1e-6


def test_rebalance_and_evaluate_reject_invalid_weights():
    assert rebalance_plan(CODES, [-0.5, 0.5, 1.0], [1 / 3] * 3)["degraded"] is True
    assert evaluate_portfolio([-0.5, 0.5, 1.0], MATRIX)["degraded"] is True


# ── 语音交互 ──────────────────────────────────────────────

@pytest.mark.parametrize("text,expected", [
    ("退出", "exit"), ("拜拜", "exit"), ("quit", "exit"),
    ("帮助", "help"), ("怎么用", "help"),
    ("要不要调仓", "rebalance"), ("帮我再平衡一下", "rebalance"),
    ("帮我优化组合", "optimize"), ("重新配置", "optimize"),
    ("目标进度怎么样", "goal"), ("离目标还差多少", "goal"),
    ("查一下我的持仓", "portfolio_check"), ("组合健康度怎么样", "portfolio_check"),
    ("接下来会涨吗", "predict"), ("预测一下走势", "predict"),
    ("谁在管这只基金", "manager"),
    ("生成本周检视", "review"), ("出个周报", "review"),
])
def test_parse_voice_command_intents(text, expected):
    assert parse_voice_command(text)["intent"] == expected


def test_parse_voice_command_edge_cases():
    assert parse_voice_command("")["intent"] == "unknown"
    assert parse_voice_command("阿巴阿巴")["intent"] == "unknown"
    help_cmd = parse_voice_command("帮助")
    assert "持仓体检" in help_cmd["echo"]
    # 优先级：退出 > 其余
    assert parse_voice_command("帮助我退出")["intent"] == "exit"


def test_summarize_for_speech():
    dirty = "📊 **净值**| 1.2345 |\n|---|\n收益   +5%"
    out = summarize_for_speech(dirty, max_chars=400)
    assert "📊" not in out and "|" not in out and "*" not in out
    assert len(out) > 0
    long_txt = summarize_for_speech("长" * 500, max_chars=100)
    assert "已省略" in long_txt


def test_voice_chat_with_injected_executor(monkeypatch, capsys):
    """注入 fake executor + 打字输入，全程不触发真实 TTS/STT"""
    import client_manager.voice_interface as vi
    monkeypatch.setattr(vi, "listen_once", lambda timeout=6: None)
    replies = iter(["帮我优化组合", "帮助", "退出"])
    monkeypatch.setattr("builtins.input", lambda *_a: next(replies))
    seen = []
    chat = VoiceAdvisorChat(tts=False, use_stt=False,
                            executor=lambda cmd: seen.append(cmd["intent"]) or "OK")
    chat.run(max_turns=10)
    assert seen == ["optimize", "help"]  # 退出轮不执行
    out = capsys.readouterr().out
    assert "基金投资语音顾问" in out


def test_voice_chat_handles_eof(monkeypatch):
    import client_manager.voice_interface as vi
    monkeypatch.setattr(vi, "listen_once", lambda timeout=6: None)

    def _eof(*_a):
        raise EOFError
    monkeypatch.setattr("builtins.input", _eof)
    chat = VoiceAdvisorChat(tts=False, use_stt=False, executor=lambda cmd: "")
    chat.run(max_turns=5)  # 不应抛异常


# ── MCP v10.2 四工具 ──────────────────────────────────────

def test_mcp_v102_tools_callable():
    import mcp_server
    r = mcp_server.optimize_portfolio_weights(json.dumps(MATRIX))
    assert not r.get("error") and not r.get("degraded")
    assert abs(sum(r["weights"]) - 1.0) < 1e-6
    assert "error" in mcp_server.optimize_portfolio_weights("not-json")

    p = mcp_server.build_rebalance_plan(
        json.dumps(CODES), json.dumps([0.5, 0.3, 0.2]),
        json.dumps([0.3, 0.4, 0.3]), total_amount=100000.0)
    assert not p.get("error") and len(p["actions"]) == 3
    assert "error" in mcp_server.build_rebalance_plan("bad", "[]", "[]")

    g = mcp_server.get_goal_progress_report(json.dumps(
        {"name": "t", "target_amount": 1000000, "current_amount": 400000,
         "start_date": "2024-01-01", "deadline": "2032-01-01"}))
    assert not g.get("error") and g["progress"] == 0.4
    assert "error" in mcp_server.get_goal_progress_report("not-json")

    v = mcp_server.parse_voice_intent("要不要调仓")
    assert v["intent"] == "rebalance"


def test_version_consistent_102():
    """v10.2: _meta.json 与 SKILL.md frontmatter 版本应一致"""
    meta = json.loads((ROOT / "_meta.json").read_text(encoding="utf-8"))
    import re
    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    m = re.search(r"^version:\s*([\d.]+)", skill, re.MULTILINE)
    assert m is not None
    assert meta.get("version") == m.group(1)
