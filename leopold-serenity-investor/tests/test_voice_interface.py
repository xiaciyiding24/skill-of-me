#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""voice_interface.py 测试。

覆盖：意图匹配、A股代码提取（无 \\b）、水印合规、TTS 降级、CLI 入口、
快照条目的时效与证据标注。

版本链、快照日期与价格数值的一致性由 test_version_consistency.py 统一对账。
本文件不硬编码版本号/日期/价格——上一版把它们写死在这里，每轮刷新都要改测试，
改漏一次就误报，反而让测试变成负担。
零依赖：仅标准库 + pytest。
"""

import io
import re
import sys
from contextlib import redirect_stdout
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _layout as L  # noqa: E402

SCRIPTS_DIR = L.SCRIPTS_DIR   # 平铺/下沉两种布局由 _layout 解析
sys.path.insert(0, str(SCRIPTS_DIR))

import voice_interface as vi  # noqa: E402


def _md(iso: str) -> str:
    """2026-10-20 -> 10月20日（播报正文里的日期写法）。"""
    _, m, d = iso.split("-")
    return f"{int(m)}月{int(d)}日"


# ---------------------------------------------------------------------------
# 数据快照的形状（值由一致性闸对账）
# ---------------------------------------------------------------------------

def test_version_and_dates_are_wellformed():
    assert re.fullmatch(r"\d+\.\d+\.\d+", vi.VERSION), vi.VERSION
    for iso in (vi.SNAPSHOT_DATE, vi.PRICE_DATE, vi.PRICE_DATE_CN):
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", iso), iso
    assert vi.DATA_SNAPSHOT["snapshot_date"] == vi.SNAPSHOT_DATE
    assert vi.DATA_SNAPSHOT["price_date"] == vi.PRICE_DATE
    assert vi.DATA_SNAPSHOT["price_date_cn"] == vi.PRICE_DATE_CN


def test_snapshot_prices_are_dated_and_graded():
    """美股条目必须念出美股收盘时点、A 股条目必须念出 A 股收盘时点，
    并逐条带证据等级。这是 v1.16.0「声明 9/26 快照却内置 8/21 价格」的直接对策。"""
    us_md = _md(vi.PRICE_DATE)
    for sym, desc in vi.DATA_SNAPSHOT["prices_us"].items():
        assert us_md in desc, f"{sym} 未标注美股收盘时点 {us_md}"
        assert re.search(r"\d+(\.\d+)?\s*美元", desc), f"{sym} 缺价格数字"
        assert "证据" in desc, f"{sym} 缺证据等级"
    cn_md = _md(vi.PRICE_DATE_CN)
    for name, desc in vi.DATA_SNAPSHOT["prices_cn"].items():
        assert cn_md in desc, f"{name} 未标注 A 股收盘时点 {cn_md}"
        assert re.search(r"\d+(\.\d+)?\s*元", desc), f"{name} 缺价格数字"
        assert "披露" in desc or "预告" in desc, f"{name} 缺披露状态"


def test_snapshot_events_carry_evidence_grades():
    for key in ("alerts", "leopold_events", "serenity_events"):
        for item in vi.DATA_SNAPSHOT[key]:
            assert "证据" in item, f"{key} 条目缺证据等级标注：{item[:24]}"


# ---------------------------------------------------------------------------
# 意图匹配
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("text,intent", [
    ("退出", "exit"),
    ("再见", "exit"),
    ("quit", "exit"),
    ("帮助", "help"),
    ("怎么用", "help"),
    ("当前预警有哪些", "alerts"),
    ("风险信号", "alerts"),
    ("拥挤度现在怎么样", "alerts"),
    ("两融余额", "alerts"),
    ("美联储加息了吗", "alerts"),
    ("Leopold 基金最近发生了什么", "leopold"),
    ("13F 披露了什么", "leopold"),
    ("爆仓事件", "leopold"),
    ("全额付清期权是什么", "leopold"),
    ("Serenity 最近怎么说", "serenity"),
    ("安静哥动态", "serenity"),
    ("反身性风险", "serenity"),
    ("跟单还有效吗", "serenity"),
    ("价格快照", "prices"),
    ("AXTI 现在什么价", "prices"),
    ("CRDO 行情", "prices"),
    ("XFAB 报价", "prices"),
    ("A股光模块什么状态", "a_share"),
    ("中际旭创怎么样", "a_share"),
    ("海光信息呢", "a_share"),
    ("江波龙", "a_share"),
    ("投资钟怎么定位", "invest_clock"),
    ("下注时序", "bet_sequence"),
    ("t0 到 t4 怎么理解", "bet_sequence"),
    ("风险评分体系", "risk_scoring"),
])
def test_match_intent(text, intent):
    assert vi.match_intent(text) == intent


def test_match_intent_case_insensitive():
    assert vi.match_intent("LEOPOLD 13F") == "leopold"
    assert vi.match_intent("SERENITY") == "serenity"


def test_match_intent_exit_adjacent_to_cjk():
    # \b 在中英文混排下会失效，环视守卫必须覆盖该场景
    assert vi.match_intent("请退出程序") == "exit"
    assert vi.match_intent("退出吧") == "exit"


def test_unknown_input_falls_back_to_help():
    assert vi.match_intent("今天天气如何") == "help"
    assert vi.match_intent("") == "help"
    assert vi.match_intent(None) == "help"


def test_no_word_boundary_in_patterns():
    # 全量模式禁止使用 \b（Unicode 下 CJK 为单词字符，边界不可靠）
    for patterns in vi.INTENT_PATTERNS.values():
        for p in patterns:
            assert r"\b" not in p, f"发现 \\b 词边界：{p}"


# ---------------------------------------------------------------------------
# A股代码提取（无 \b + 上下文 guard）
# ---------------------------------------------------------------------------

def test_extract_known_code():
    assert vi.extract_a_share_code("帮我看看300308") == "300308"
    assert vi.extract_a_share_code("新易盛的代码是300502吗") == "300502"


def test_extract_code_requires_cn_context():
    # 无中文语境时不提取，避免误吞普通数字串
    assert vi.extract_a_share_code("number 300308") is None


def test_extract_code_rejects_invalid_prefix():
    assert vi.extract_a_share_code("邮编100000不是股票代码") is None


def test_extract_code_no_seven_digits():
    # 七位数字串不应被截出六位代码
    assert vi.extract_a_share_code("订单号3003080不对") is None


def test_code_routes_to_a_share_intent():
    assert vi.match_intent("300308") == "a_share"
    assert vi.match_intent("看看688498") == "a_share"


def test_code_response_known_and_unknown():
    resp_known = vi.build_response("300308")
    assert "中际旭创" in resp_known
    resp_unknown = vi.build_response("帮我看看301999")
    assert "不在本框架跟踪清单" in resp_unknown


# ---------------------------------------------------------------------------
# 合规：水印、无买卖指令
# ---------------------------------------------------------------------------

def test_watermark_on_all_topic_responses():
    samples = [
        "当前预警有哪些", "Leopold 持仓事件", "Serenity 动态", "价格快照",
        "A股映射", "投资钟", "下注时序", "风险评分", "帮助",
    ]
    for s in samples:
        resp = vi.build_response(s)
        assert vi.WATERMARK in resp, f"缺少水印：{s}"


def test_exit_without_watermark():
    assert vi.build_response("退出") == "再见。"


def test_no_trade_instructions():
    samples = ["当前预警有哪些", "价格快照", "A股映射", "风险评分", "投资钟"]
    for s in samples:
        resp = vi.build_response(s)
        for forbidden in ("建议买入", "建议卖出", "全仓", "必须买", "稳赚", "目标价"):
            assert forbidden not in resp, f"{s} 回答中出现违禁词：{forbidden}"


def test_alerts_answer_states_current_snapshot_date():
    resp = vi.build_response("当前预警有哪些")
    assert vi._cn_date(vi.SNAPSHOT_DATE) in resp, "回答未念出本轮快照日期"
    assert "Q3" in resp or "13F" in resp


# ---------------------------------------------------------------------------
# TTS 降级与输出
# ---------------------------------------------------------------------------

def test_speak_no_tts_only_prints(monkeypatch):
    called = {}
    monkeypatch.setattr(vi.subprocess, "run", lambda *a, **k: called.setdefault("yes", True))
    buf = io.StringIO()
    with redirect_stdout(buf):
        vi.speak("测试文本", use_tts=False)
    assert "测试文本" in buf.getvalue()
    assert not called  # no_tts 时绝不尝试调用 PowerShell


def test_speak_fallback_on_tts_failure(monkeypatch):
    def _fail(*a, **k):
        raise OSError("sapi unavailable")

    monkeypatch.setattr(vi.subprocess, "run", _fail)
    buf = io.StringIO()
    with redirect_stdout(buf):
        vi.speak("降级测试", use_tts=True)
    out = buf.getvalue()
    assert "降级测试" in out
    assert "TTS 不可用" in out


def test_strip_for_speech_removes_watermark_and_markdown():
    cleaned = vi._strip_for_speech(f"**加粗** # 标题 {vi.WATERMARK}")
    assert vi.WATERMARK not in cleaned
    assert "#" not in cleaned and "*" not in cleaned
    assert "加粗" in cleaned


def test_spoken_text_has_no_doubled_full_stops(monkeypatch):
    """播报文本由多行拼接，行尾标点必须剥掉，否则 SAPI 会念出重复停顿。"""
    captured = {}
    def _fake_run(cmd, *a, **k):
        captured["cmd"] = cmd
        raise OSError("no tts")
    monkeypatch.setattr(vi.subprocess, "run", _fake_run)
    buf = io.StringIO()
    with redirect_stdout(buf):
        vi.speak(vi.build_response("当前预警有哪些"), use_tts=True)
    assert "。。" not in buf.getvalue()


# ---------------------------------------------------------------------------
# CLI 入口
# ---------------------------------------------------------------------------

def test_main_text_mode(monkeypatch):
    monkeypatch.setattr(vi.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError()))
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = vi.main(["--text", "当前预警有哪些", "--no-tts"])
    assert code == 0
    assert vi.WATERMARK in buf.getvalue()


def test_main_demo_mode(monkeypatch):
    outputs = []
    monkeypatch.setattr(vi, "speak", lambda text, use_tts=True: outputs.append(text))
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = vi.main(["--demo", "--no-tts"])
    assert code == 0
    assert len(outputs) == len(vi._INTENT_LABELS)  # 演示覆盖全部主题意图
    assert all(vi.WATERMARK in o for o in outputs)


def test_price_answer_covers_every_tracked_symbol():
    resp = vi.build_response("价格快照")
    for sym in vi.DATA_SNAPSHOT["prices_us"]:
        assert sym in resp, f"价格回答漏掉美股标的 {sym}"
    for name in vi.DATA_SNAPSHOT["prices_cn"]:
        assert name in resp, f"价格回答漏掉 A 股标的 {name}"
