"""音频模块测试（验证模块存在和基础功能）。"""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))


def test_module_importable():
    """音频模块可导入。"""
    try:
        import audio_checker  # type: ignore  # noqa: F401
        assert True
    except ImportError:
        assert False, "audio_checker.py 应在 scripts/ 目录中存在"


def test_self_test():
    """自检测试函数存在。"""
    from audio_checker import _self_test
    result = _self_test()
    assert result["available"] is True
    assert result["type"] == "audio_checker"


def test_missing_file():
    """不存在的文件应返回错误。"""
    from audio_checker import run
    result = run("nonexistent_file.mp3", {})
    assert result["overall_risk"] == "yellow"
    assert "未找到文件" in result["summary"]


def test_metadata_check_nonexistent():
    """元数据检查不存在的文件。"""
    from audio_checker import audio_metadata_check
    result = audio_metadata_check("nonexistent.mp3")
    assert not result["available"]
    assert "不存在" in result.get("reason", "")


def test_voice_synthesis_detect_nonexistent():
    """语音合成检测不存在的文件。"""
    from audio_checker import voice_synthesis_detect
    result = voice_synthesis_detect("nonexistent.mp3")
    assert result["available"] is True
    assert result["verdict"] == "ok"


def test_ad_compliance_clean():
    """广告合规检测 — 无问题的内容。"""
    from audio_checker import ad_compliance_check
    result = ad_compliance_check("这是一个正常的Podcast节目内容，讨论科技趋势。")
    assert result["verdict"] == "ok"


def test_ad_compliance_absolute_terms():
    """广告合规检测 — 绝对化用语。"""
    from audio_checker import ad_compliance_check
    result = ad_compliance_check("我们的产品是全国最好的产品，拥有国家级认证。")
    assert result["issue_count"] >= 1
    assert result["verdict"] in ("risk", "review")


def test_bgm_match_nonexistent_db():
    """BGM匹配 — 数据库不存在。"""
    from audio_checker import bgm_match
    result = bgm_match("test.mp3", "nonexistent_db.json")
    assert not result["available"]
    assert "未找到" in result.get("reason", "")


def test_run_output_structure():
    """run 函数输出结构。"""
    from audio_checker import run
    # 这会在测试目录中创建临时文件
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
        f.write(b"fake mp3 data")
        tmp_path = f.name

    try:
        cfg = {
            "music_sources_db": str(Path(__file__).resolve().parent.parent / "data" / "music_sources_db.json"),
        }
        result = run(tmp_path, cfg)
        assert result["type"] == "audio"
        assert "report_id" in result
        assert "checks" in result
        # 检查子项
        assert "audio_metadata" in result["checks"]
        assert "bgm_matching" in result["checks"]
        assert "voice_synthesis" in result["checks"]
        assert "ad_compliance" in result["checks"]
    finally:
        Path(tmp_path).unlink(missing_ok=True)


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
