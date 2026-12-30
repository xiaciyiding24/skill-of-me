"""烟雾测试 v2.0.5：验证 content-integrity-auditor 各模块基本可用。"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

# 注入 scripts 目录
SCRIPT_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def test_db_manager():
    """数据库管理器：所有内置数据库可加载和查询。"""
    from db_manager import LocalDB
    db = LocalDB(str(DATA_DIR))

    assert len(db.lookup_font("方正")) > 0, "方正字体查询应返回结果"
    assert len(db.lookup_image_source("unsplash")) > 0, "Unsplash 图库查询应返回结果"
    assert len(db.lookup_trademark("apple")) > 0, "Apple 商标查询应返回结果"
    assert len(db.lookup_music_source("epidemic")) > 0, "Epidemic Sound 音乐查询应返回结果"
    assert len(db.lookup_patent_db("CN")) > 0, "中国专利局查询应返回结果"
    assert len(db.lookup_patent_db("US")) > 0, "USPTO 查询应返回结果"
    assert len(db.lookup_patent_db("TW")) > 0, "台湾专利局查询应返回结果"
    assert db.lookup_cc("CC-BY") is not None, "CC-BY 协议应可查询"
    assert db.lookup_cc("CC0") is not None, "CC0 协议应可查询"
    # v2.0 新增数据库验证
    assert (DATA_DIR / "trademark_db.json").exists(), "商标库缺失"
    assert (DATA_DIR / "fonts_db.json").exists(), "字体库缺失"
    assert (DATA_DIR / "privacy_patterns.json").exists(), "隐私模式库缺失"
    assert (DATA_DIR / "license_compatibility.json").exists(), "许可证兼容库缺失"


def test_text_checker_full():
    """文本检查：完整自检测试——所有子检查可用。"""
    from text_checker import _self_test
    result = _self_test()
    checks = result.get("checks", {})

    assert result.get("type") == "text", "类型应为 text"
    assert result.get("overall_risk") is not None, "应有风险评级"
    assert result.get("language", {}).get("primary") is not None, "应检测到语言"

    ai = checks.get("ai_probability") or {}
    assert ai.get("score") is not None, "AI 检测应有评分"
    assert len(ai.get("dimensions", {})) >= 7, f"AI 应有 ≥7 维评分: {len(ai.get('dimensions', {}))}"

    tm = checks.get("trademark_words") or {}
    assert tm.get("hit_count", 0) > 0, "应命中商标词（Apple）"

    priv = checks.get("privacy_leak") or {}
    assert priv.get("available", False), "隐私检测应可用"
    assert priv.get("finding_count", 0) > 0, "应检测到隐私信息（13812345678）"

    mis = checks.get("misinformation") or {}
    assert mis.get("available", False), "虚假信息检测应可用"

    seo = checks.get("seo_spam") or {}
    assert seo.get("available", False), "SEO 检测应可用"

    ad_law = checks.get("advertising_law") or {}
    assert ad_law.get("available", False), "广告法检测应可用"

    assert len(checks) == 8, f"应有 8 项检查: {len(checks)}"
    assert result.get("input_chars", 0) > 0, "应提取输入字符数"


def test_text_checker_privacy():
    """文本检查：专项隐私检测 — 身份证/手机/银行卡/邮箱。"""
    from text_checker import privacy_scan
    sample = """
    用户信息：张三，身份证号 110101199001011234，手机 13812345678，
    银行卡 6222021234567890123，邮箱 test@example.com。
    地址：北京市朝阳区某某路 123 号 1 栋 2 单元 301 室。
    """
    result = privacy_scan(sample)

    assert result.get("available"), "隐私扫描应可用"
    assert result.get("finding_count", 0) >= 2, f"应至少检测到 2 条: {result.get('finding_count')}"

    findings = result.get("findings", [])
    has_phone = any("手机" in f.get("type", "") or "phone" in f.get("type", "").lower()
                     for f in findings)
    has_id = any("身份证" in f.get("type", "") or "id_card" in f.get("pattern_id", "")
                   for f in findings)
    has_email = any("email" in f.get("pattern_id", "").lower() or "邮箱" in f.get("type", "")
                      for f in findings)

    assert has_phone, "应检测到手机号"
    assert has_id, "应检测到身份证号"
    assert has_email, "应检测到邮箱"


def test_text_checker_edges():
    """文本检查：边界条件 — 空/短/纯符号输入不应崩溃。"""
    from text_checker import ai_probability, originality_score

    empty = ai_probability("")
    assert not empty.get("available", True), "空文本 AI 应返回 unavailable"

    short = ai_probability("你好。世界。")
    assert not short.get("available", True), "短文本（<5 句）AI 应返回 unavailable"

    symbols = originality_score("!@#$%^&*()_+-=[]{}|;':\",./<>?")
    assert not symbols.get("available", True), "纯符号原创性应返回 unavailable"

    tiny = originality_score("测试")
    assert not tiny.get("available", True), "超短文本原创性应返回 unavailable"


def test_text_checker_multi_lang():
    """文本检查：多语言检测 — 中文/英文/混合。"""
    from text_checker import detect_language

    zh = detect_language("人工智能的发展改变了世界。深度学习技术正在各个领域取得突破。")
    assert zh["primary"] == "zh", f"中文应被识别为 zh: {zh['primary']}"

    en = detect_language("Artificial intelligence is transforming the world. Deep learning breakthroughs are happening in many fields.")
    assert en["primary"] == "en", f"英文应被识别为 en: {en['primary']}"

    mixed = detect_language("AI技术 is transforming 各个行业 with deep learning.")
    assert mixed["primary"] == "mixed", f"混合语言应被识别: {mixed['primary']}"


def test_image_checker():
    """图像检查：模块自检 — 所有子检查声明可用。"""
    from image_checker import _self_test
    result = _self_test()

    assert result.get("type") == "image", "类型应为 image"
    assert result.get("available", False), "模块应可用"
    checks = result.get("checks", {})
    assert "deepfake_indicators" in checks, "应包含深度伪造检测"
    assert len(checks) == 6, f"应有 6 项图像检查: {len(checks)}"


def test_patent_checker():
    """专利检查：自检 — 特征提取/IPC/检索策略/同族专利均可用。"""
    from patent_checker import _self_test
    result = _self_test()
    c = result.get("checks", {})

    assert result.get("type") == "patent", "类型应为 patent"
    features = c.get("feature_extraction", {})
    assert len(features.get("keywords", [])) > 0, "应提取到技术关键词"
    assert len(c.get("ipc_suggestions", [])) > 0, "应有 IPC 分类建议"
    assert len(c.get("search_strategy", {}).get("endpoints", [])) > 0, "应有检索入口"
    assert c.get("patent_family", {}).get("available", False), "同族专利查询应可用"


def test_report_builder():
    """报告生成器：自检 — Markdown/HTML/摘要均生成。"""
    from report_builder import _self_test
    results = _self_test()

    assert Path(results.get("markdown", "")).exists(), "Markdown 报告应生成"
    assert Path(results.get("html", "")).exists(), "HTML 报告应生成"
    assert len(results.get("summary", "")) > 0, "摘要应非空"


def test_report_builder_security():
    """报告生成器安全：XSS 防护 — <script> 标签被转义。"""
    from report_builder import _html, _safe, build
    xss_payload = '<script>alert("XSS")</script>'
    sample = {
        "type": "text",
        "report_id": "test1234",
        "content_hash": "bacd1234567890ef",
        "input_summary": xss_payload,
        "overall_risk": "green",
        "summary": xss_payload,
        "checks": {"test_check": {"verdict": "ok", "note": xss_payload}},
    }
    html_output = _html(sample)

    # 确保 <script> 标签被转义
    assert "<script>" not in html_output, "HTML 应转义 <script> 标签"
    assert "&lt;script&gt;" in html_output or "&lt;script" in html_output, "应有转义后的 <script>"
    assert _safe("<script>") == "&lt;script&gt;", "_safe 应转义 HTML"


def test_audio_checker():
    """音频模块存在性测试。"""
    has_audio_module = False
    try:
        import audio_checker  # type: ignore  # noqa: F401
        has_audio_module = True
    except ImportError:
        pass
    assert has_audio_module, "audio_checker.py 模块应存在"


def test_data_integrity():
    """数据完整性：所有 JSON 数据文件有效且含内容。"""
    for db_file in sorted(DATA_DIR.glob("*.json")):
        try:
            data = json.loads(db_file.read_text(encoding="utf-8"))
            content_count = 0
            for key in data:
                if isinstance(data[key], list):
                    content_count = len(data[key])
                    break
            assert content_count > 0, f"{db_file.name} 应含数据条目"
        except json.JSONDecodeError as e:
            assert False, f"{db_file.name} JSON 无效: {e}"


def _main_standalone() -> int:
    """独立运行入口：不需要 pytest 时也可直接跑。"""
    print("=" * 60)
    print("content-integrity-auditor v2.0.5 烟雾测试")
    print("=" * 60)

    tests = []
    timings = {}

    def run_test(name, fn):
        start = time.time()
        try:
            fn()
            elapsed = time.time() - start
            timings[name] = elapsed
            tests.append((name, True, None))
            print(f"\n[{name}] ✅ ({elapsed:.2f}s)")
        except Exception as e:
            elapsed = time.time() - start
            timings[name] = elapsed
            tests.append((name, False, str(e)))
            print(f"\n[{name}] ❌ ({elapsed:.2f}s) — {e}")

    run_test("db_manager", test_db_manager)
    run_test("text_checker", test_text_checker_full)
    run_test("text_privacy", test_text_checker_privacy)
    run_test("text_edges", test_text_checker_edges)
    run_test("text_multi_lang", test_text_checker_multi_lang)
    run_test("image_checker", test_image_checker)
    run_test("patent_checker", test_patent_checker)
    run_test("report_builder", test_report_builder)
    run_test("report_security", test_report_builder_security)
    run_test("audio_checker", test_audio_checker)
    run_test("data_integrity", test_data_integrity)

    passed = sum(1 for _, r, _ in tests if r)
    failed = sum(1 for _, r, _ in tests if not r)
    total_time = sum(timings.values())

    print("\n" + "=" * 60)
    print(f"通过：{passed} / 失败：{failed} / 总计：{len(tests)}")
    print(f"总耗时：{total_time:.2f}s")
    print("=" * 60)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(_main_standalone())
