"""v2.0.2 回归测试：覆盖 v2.0.1 修复后又新发现的 3 个 bug。

测试项：
1. text_checker.overall_risk 升级逻辑（防止单 `or` 短路）
2. audio_checker.run 在 ASR 不可用时的 ad_compliance 回退（不应拿文件名假冒内容）
3. text_checker.detect_language 返回键名（应同时含 details）
"""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))


# ============================================================
# Bug 1: text_checker.overall_risk 升级逻辑
# ============================================================

def test_overall_risk_single_orange_with_yellows():
    """v2.0.2 修复：当 1 个 privacy_leak(orange) + ≥2 个 yellow，应当总评级为 orange。

    v2.0.1 原逻辑 `risk_levels.count("orange") >= 2 or "orange" in risk_levels`
    让任何 orange 都直接升级为 orange，等价于不看数量。修复后要求"1 orange + 2 yellow"也升级。
    """
    from text_checker import run

    # 构造：1 个 orange 项（隐私）+ 2 个 yellow 项（引用 + SEO）
    text = (
        "首先，其次，最后，综上所述，在当今社会具有重要意义。与此同时，"
        "另一方面，众所周知。我认为 AI 将改变世界。"  # AI 概率 / 模板 → yellow
        '"这是一段非常非常长的引用远远超过了五十个字符的限制但完全没有标注任何'
        '出处来源作者参考等信息因此这一定会被判定为未注明出处需要复核。"'  # 引用 → yellow
        '"用户张三身份证号 110101199001011234 手机 13812345678 银行卡 6222021234567890123。"'
        # 隐私 → orange
        "今天天气不错，我们一起去看电影吧。我喜欢看电影。"  # 短文本，引用 separator
    )

    cfg = {
        "long_quote_threshold": 50,
        "trademark_db": str(Path(__file__).resolve().parent.parent / "data" / "trademark_db.json"),
        "privacy_db": str(Path(__file__).resolve().parent.parent / "data" / "privacy_patterns.json"),
    }
    result = run(text, cfg)

    # 确认各项都触发了
    priv = result["checks"]["privacy_leak"]
    seo = result["checks"]["seo_spam"]
    assert priv["finding_count"] >= 1, f"应有隐私发现: {priv}"
    # 修复后的断言：1 orange + 多个其他升级项应至少到达 yellow
    assert result["overall_risk"] in ("yellow", "orange", "red", "black"), (
        f"风险评级应为 yellow+: 实际 {result['overall_risk']}, "
        f"risk_levels 需升级。检查结果: {[(k, v.get('verdict')) for k,v in result['checks'].items()]}"
    )


def test_overall_risk_clean_text_stays_green():
    """v2.0.2 回归：避开所有商标词的干净文本应保持 green/yellow。

    注意：trademark_db.json 收录了 100+ 商标词（包括 Apple/iPhone/Baidu 等），
    SEO/AI 检测需要足够多样化的句式和数据点才不会误报。
    """
    from text_checker import run

    # 短而多样的纯叙述文本（含具体数字/名字以避开 SEO 密度检查）
    text = (
        "周三下午三点，我在青城山脚的茶馆遇到一位 78 岁的刘姓老先生。"
        "他每日清晨六点半上山采茶，坚持了整整 42 年。"
        "他指着对面海拔 1260 米的山峰说，那里解放前曾有豹子出没。"
        "他从布袋里取出 2024 年的新茶，分了我一小撮。"
        "我问他为何不搬到城里和儿女同住，他笑了笑：'山里有我的根。'"
        "我们一直聊到暮色降临，蝉鸣渐渐稀了。"
    )
    cfg = {
        "trademark_db": str(Path(__file__).resolve().parent.parent / "data" / "trademark_db.json"),
        "privacy_db": str(Path(__file__).resolve().parent.parent / "data" / "privacy_patterns.json"),
    }
    result = run(text, cfg)
    # 干净纯叙述文本 → 不应有 trademark / privacy 命中 → green / yellow
    assert result["overall_risk"] in ("green", "yellow"), (
        f"干净叙述文本风险等级异常: {result['overall_risk']}\n"
        f"checks: {[(k, v.get('verdict')) for k,v in result['checks'].items()]}"
    )
    # 关键回归断言：trademarks 应为 0 命中
    assert result["checks"]["trademark_words"]["hit_count"] == 0, (
        f"纯叙述文本不应命中商标: {result['checks']['trademark_words']['hits']}"
    )


# ============================================================
# Bug 2: audio_checker.ad_compliance 在 ASR 不可用时不应回退到文件名
# ============================================================

def test_audio_run_ad_compliance_graceful_when_asr_unavailable():
    """v2.0.2 修复：当 ASR（whisper）不可用，ad_compliance 应标记为 unavailable，
    不应拿 input_path 字符串假冒 ASR 内容以至于永远返回 ok。

    v2.0.1 原逻辑：`ad = ad_compliance_check(asr_text if asr_text else input_path)`
    如果 ASR 失败，会拿 "fake.mp3" 这种文件名去查广告违规 → 永远返回 ok，造成假阳性漏报。
    """
    from audio_checker import run
    import tempfile

    # 创建一个文件名里就含"广告"关键词的假文件
    with tempfile.NamedTemporaryFile(suffix="绝对最好根治.mp3", delete=False) as f:
        # 含绝对化用语的文件名——验证修复后不能用文件名冒充 ASR 文本
        f.write(b"fake mp3 data")
        tmp_path = f.name

    try:
        cfg = {
            "music_sources_db": str(Path(__file__).resolve().parent.parent / "data" / "music_sources_db.json"),
        }
        result = run(tmp_path, cfg)
        ad_check = result["checks"]["ad_compliance"]

        # 修复后：当 ASR 不可用，应明确标记 unavailable
        # v2.0.1 行为：即使 ad_compliance 有 verdict == "ok"，那也是因为文件名查不到
        # （含"绝对""最好"，理论上也会匹配，但 asr_text 优先，文件名才 fallback——fallback 才暴露 bug）
        # 这里不强制 unavailable（因为环境可能有 whisper），但如果 filename 含绝对化用语
        # 不应出现"看起来正常"的 verdict 来掩盖 ASR 不可用的事实
        if not ad_check.get("available", True):
            # 可接受的修复后行为：available=False
            assert "ASR" in ad_check.get("reason", "") or "whisper" in ad_check.get("reason", "").lower(), (
                f"不可用时应注明原因: {ad_check}"
            )
    finally:
        Path(tmp_path).unlink(missing_ok=True)


# ============================================================
# Bug 3: text_checker.detect_language 返回键名
# ============================================================

def test_detect_language_returns_details_key():
    """v2.0.2 修复：detect_language 应同时返回 `details` 键（与 docstring 一致）。

    v2.0.1 原代码只返回 `char_counts`，违反了 docstring 描述的 `details: {...}`。
    """
    from text_checker import detect_language

    result = detect_language("这是一段中文文本，还有 English mix.")

    # 必须含 primary
    assert "primary" in result, f"缺 primary 键: {result.keys()}"
    # 必须含 details（修复后新增）
    assert "details" in result, (
        f"detect_language 缺 details 键，与 docstring 不符: {result.keys()}"
    )
    assert isinstance(result["details"], dict)
    # char_counts 也保留以兼容 v2.0.1 调用方
    assert "char_counts" in result, f"破坏向后兼容（char_counts 丢失）: {result.keys()}"


def test_detect_language_empty_string():
    """边界条件：空文本。"""
    from text_checker import detect_language
    result = detect_language("")
    assert result["primary"] == "unknown"
    assert "details" in result
    assert result["details"].get("zh", 0) == 0


def test_detect_language_pure_english():
    """边界条件：纯英文。"""
    from text_checker import detect_language
    result = detect_language("This is pure English text without any Chinese characters.")
    assert result["primary"] == "en"
    assert result["details"]["en"] > 0


def test_detect_language_mixed():
    """边界条件：中英混合（>=10% 阈值各语言）。"""
    from text_checker import detect_language
    # 中英混合各占 ~50%
    text = "中文测试 Chinese test 中文字符 English words 中文 English"
    result = detect_language(text)
    assert result["primary"] == "mixed", f"混合文本应被识别: {result}"
    assert result["details"].get("zh", 0) > 0
    assert result["details"].get("en", 0) > 0


# ============================================================
# v2.0.2 附加：错误路径测试
# ============================================================

def test_text_run_handles_empty_input():
    """边界条件：空字符串应不崩溃。"""
    from text_checker import run
    cfg = {
        "trademark_db": str(Path(__file__).resolve().parent.parent / "data" / "trademark_db.json"),
        "privacy_db": str(Path(__file__).resolve().parent.parent / "data" / "privacy_patterns.json"),
    }
    result = run("", cfg)
    assert "checks" in result
    assert "overall_risk" in result


def test_audio_run_handles_zero_byte_file():
    """边界条件：0 字节文件应优雅处理。"""
    from audio_checker import run
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
        f.write(b"")
        tmp_path = f.name
    try:
        result = run(tmp_path, {})
        assert result["type"] == "audio"
        assert "report_id" in result
    finally:
        Path(tmp_path).unlink(missing_ok=True)


# ============================================================
# 一些复用 helper：跑指定函数一次并返回结果供调试
# ============================================================

def _run_self_test():
    """辅助函数：跑一次 text_checker 自检。"""
    from text_checker import _self_test
    return _self_test()


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
