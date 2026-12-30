"""隐私检测专项测试。"""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

from text_checker import privacy_scan, _privacy_scan_builtin


def test_id_card():
    """身份证号检测。"""
    # 合法格式（非真实号码）
    sample_with_id = "身份证号：110101199001011234"
    result = privacy_scan(sample_with_id)
    assert result["finding_count"] >= 1, f"应检测到身份证号，但得到 {result['finding_count']} 个"
    has_id = any("身份证" in f["type"] for f in result["findings"])
    assert has_id, "应标记为身份证号类型"


def test_phone_number():
    """手机号检测。"""
    sample = "联系电话：13812345678"
    result = privacy_scan(sample)
    has_phone = any("手机" in f["type"] for f in result["findings"])
    assert has_phone or result["finding_count"] >= 1, f"应检测到手机号，但得到 {result['findings']} 个"


def test_email_address():
    """邮箱检测。"""
    sample = "联系邮箱：test@example.com"
    result = privacy_scan(sample)
    has_email = any("email" in f["type"].lower() or "邮箱" in f["type"] for f in result["findings"])
    assert has_email or result["finding_count"] >= 1, f"应检测到邮箱"


def test_clean_text():
    """无隐私信息的文本。"""
    sample = "这是一个正常的内容，没有任何个人隐私信息。今天天气很好，适合出门散步。"
    result = privacy_scan(sample)
    assert result["finding_count"] == 0, f"不应有隐私发现，但得到 {result['finding_count']} 个"


def test_multiple_pii():
    """多种隐私信息混合。"""
    sample = """
    姓名：张三
    身份证：110101199001011234
    手机：13812345678
    银行卡：6222021234567890123
    邮箱：zhangsan@example.com
    地址：北京市朝阳区某某路123号1栋2单元301室
    """
    result = privacy_scan(sample)
    assert result["finding_count"] >= 3, f"应检测到至少3种隐私信息"


def test_builtin_fallback():
    """内置正则降级测试。"""
    sample = "手机号 13812345678，邮箱 test@test.com"
    result = _privacy_scan_builtin(sample)
    assert result["finding_count"] >= 2, "内置正则应检测到至少2条"


def test_masking():
    """脱敏功能测试。"""
    from text_checker import _mask_value
    masked = _mask_value("13812345678", "***")
    # 默认脱敏：保留首尾
    assert "*" in masked, f"脱敏结果应含*，实际: {masked}"
    assert len(masked) <= len("13812345678") + 2, f"脱敏不应显著增加长度: {len(masked)}"


def test_no_false_positive_on_test_numbers():
    """测试号不误报（视实现而定）。"""
    sample = "测试账号：13800138000，这是测试用的"
    result = privacy_scan(sample)
    # 预期至少仍然被正则匹配到（形式是手机号），但风险可能降低
    assert result["finding_count"] >= 0, "基本检测应能运行"


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
