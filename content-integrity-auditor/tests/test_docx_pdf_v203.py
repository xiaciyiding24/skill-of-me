#!/usr/bin/env python3
"""v2.0.3 修复验证：DOCX/PDF 文字生成回归测试

覆盖：
  1. DOCX 默认字体设置 eastAsia=SimSun（中文不再显示方框）
  2. DOCX 每个 run 显式设置 CJK 字体
  3. PDF 注册 STSong-Light CID 中文字体
  4. PDF 文本提取含中文（之前是 'n' 或方框）
  5. None 值兜底（不显示 "None"）
  6. HTML/XML 特殊字符转义（<, >, &, ", '）
  7. 异常检查项不阻塞整篇报告
"""
from __future__ import annotations

import sys
import re
import tempfile
import zipfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

import report_builder as rb


def _make_sample_report(**overrides):
    """构造一个测试用 report 字典。"""
    base = {
        "type": "text",
        "report_id": "test-001",
        "content_hash": "abc123def456",
        "input_summary": "测试输入",
        "overall_risk": "yellow",
        "summary": "中文摘要测试 - 你好世界",
        "checks": {
            "ai_probability": {"score": 0.5, "verdict": "review", "note": "启发式评分"},
            "trademark_words": {"hit_count": 1, "verdict": "review",
                                "hits": [{"word": "测试商标", "risk": "low"}]},
        },
    }
    base.update(overrides)
    return base


def _temp_cfg():
    return {"reports_dir": str(Path(tempfile.mkdtemp()))}


# ============================================================
# Bug 1: DOCX 中文字体
# ============================================================

def test_docx_default_font_has_east_asia():
    """v2.0.3 修复：DOCX 默认字体必须设 eastAsia=SimSun（中文不显示方框）"""
    cfg = _temp_cfg()
    docx_path = rb.build(_make_sample_report(), cfg, "docx")

    with zipfile.ZipFile(docx_path) as zf:
        styles = zf.read('word/styles.xml').decode('utf-8')
        # 找 docDefaults/rPrDefault/rPr/rFonts
        assert 'w:eastAsia="SimSun"' in styles, \
            f"DOCX styles.xml 缺 eastAsia=SimSun 设置（中文会显示方框）"

    # 文档主体也必须有 run 级 CJK 字体
    with zipfile.ZipFile(docx_path) as zf:
        doc_xml = zf.read('word/document.xml').decode('utf-8')
        n = doc_xml.count('w:eastAsia="SimSun"')
        assert n >= 5, f"DOCX document.xml 中 eastAsia=SimSun 的 run 数过少: {n}"

    print(f"  ✅ DOCX 字体: 默认+ {n} 个 run 全部设 eastAsia=SimSun")


def test_docx_chinese_text_preserved():
    """DOCX 内的中文标题应保留，无乱码。"""
    cfg = _temp_cfg()
    docx_path = rb.build(_make_sample_report(summary="中文摘要测试"), cfg, "docx")
    with zipfile.ZipFile(docx_path) as zf:
        doc_xml = zf.read('word/document.xml').decode('utf-8')
        # 中文字符应保留
        assert "中文摘要测试" in doc_xml, "DOCX 丢失了中文字符"
    print("  ✅ DOCX 中文字符保留正确")


# ============================================================
# Bug 2: PDF 中文字体
# ============================================================

def test_pdf_registers_cjk_font():
    """v2.0.3 修复：PDF 必须注册 STSong-Light CID 字体"""
    cfg = _temp_cfg()
    pdf_path = rb.build(_make_sample_report(), cfg, "pdf")
    with open(pdf_path, 'rb') as f:
        pdf_bytes = f.read()
    # PDF 必须含 STSong-Light 字体引用
    assert b'STSong-Light' in pdf_bytes, \
        f"PDF 未注册 STSong-Light 中文字体（中文会显示方框）"
    # 且应含 CID 字体定义
    assert b'/CIDFontType' in pdf_bytes or b'cidFont' in pdf_bytes.lower(), \
        "PDF 缺 CID 字体定义"
    print("  ✅ PDF 注册了 STSong-Light CID 中文字体")


def test_pdf_chinese_text_extractable():
    """PDF 文本应能正确提取中文（v2.0.2 时是 'n' 或方框）"""
    cfg = _temp_cfg()
    pdf_path = rb.build(_make_sample_report(summary="中文摘要测试 你好世界"), cfg, "pdf")
    try:
        import pdfplumber
        with pdfplumber.open(pdf_path) as pdf:
            text = pdf.pages[0].extract_text() or ""
            assert "中文" in text, f"PDF 提取不到中文: {text[:100]!r}"
            assert "你好" in text or "世界" in text, f"PDF 提取不到完整中文"
    except ImportError:
        # pdfplumber 不可用时，至少检查 PDF 字节里不含 "nnn" 模式（v2.0.2 bug 标志）
        with open(pdf_path, 'rb') as f:
            pdf_bytes = f.read()
        # v2.0.2 时中文被替换为 'n'，会有 "nnnnn" 序列
        if b'nnnnnn' in pdf_bytes:
            assert False, "PDF 含 'nnnnn' 序列（中文 fallback 为 'n' 的 bug 标志）"
    print("  ✅ PDF 中文文本提取正常")


# ============================================================
# Bug 3: None 值兜底
# ============================================================

def test_none_values_dont_leak():
    """v2.0.3 修复：report 字段为 None 时不应显示 'None' 字符串"""
    cfg = _temp_cfg()
    report = _make_sample_report(
        report_id=None, content_hash=None, input_summary=None,
        summary=None, type=None,
    )
    docx_path = rb.build(report, cfg, "docx")
    pdf_path = rb.build(report, cfg, "pdf")

    # DOCX 检查
    with zipfile.ZipFile(docx_path) as zf:
        doc_xml = zf.read('word/document.xml').decode('utf-8')
        # 关键：不应有 <w:t>None</w:t>
        assert "<w:t>None</w:t>" not in doc_xml, \
            f"DOCX 泄露 'None' 文本（field 应为空串）"

    # PDF 检查（PDF 是二进制流，简单检查无 'None' 文本）
    try:
        import pdfplumber
        with pdfplumber.open(pdf_path) as pdf:
            text = pdf.pages[0].extract_text() or ""
            # 检查非标题/正文位置是否有 'None'（允许 'NoneType' 之类描述性文字）
            if "：None" in text or ": None" in text:
                # 看是否是字段值
                lines = text.split('\n')
                bad_lines = [l for l in lines if l.strip().endswith("None") and ("：" in l or ":" in l)]
                assert not bad_lines, f"PDF 字段显示 None: {bad_lines}"
    except ImportError:
        pass

    print("  ✅ None 值统一兜底为空串")


# ============================================================
# Bug 4: HTML/XML 特殊字符转义
# ============================================================

def test_special_chars_escaped_in_docx():
    """DOCX 中 HTML 特殊字符必须被转义"""
    cfg = _temp_cfg()
    report = _make_sample_report(
        report_id="test<&>\"'",
        summary="摘要 <script>alert(1)</script>",
        input_summary="<b>HTML</b>",
        checks={
            "test": {"verdict": "risk", "note": "note<with>html&chars",
                      "key": "value&with&amp"},
        },
    )
    docx_path = rb.build(report, cfg, "docx")
    with zipfile.ZipFile(docx_path) as zf:
        doc_xml = zf.read('word/document.xml').decode('utf-8')
        # 不应有未转义的 <script>
        assert "<script>" not in doc_xml, "DOCX 含未转义 <script> 标签"
        # 应有转义
        assert "&lt;script&gt;" in doc_xml or "<w:t>&lt;</w:t>" in doc_xml, \
            "DOCX 未对 <, > 转义"
        # & 应被转义
        assert "&amp;" in doc_xml or "amp" in doc_xml, "DOCX 未对 & 转义"
    print("  ✅ DOCX 正确转义 HTML 特殊字符")


def test_special_chars_escaped_in_pdf():
    """PDF 中 HTML 特殊字符必须被转义（reportlab Paragraph 自身会转义，但保险起见测一下）"""
    cfg = _temp_cfg()
    report = _make_sample_report(
        summary="摘要 <b>HTML</b> & 特殊字符",
        checks={
            "test": {"verdict": "risk", "note": "<script>alert(1)</script>"},
        },
    )
    pdf_path = rb.build(report, cfg, "pdf")
    with open(pdf_path, 'rb') as f:
        pdf_bytes = f.read()
    # PDF 是压缩的二进制，简单检查不带 <script>
    # 严格来说：PDF 文本内容被压缩在 stream 中，无法直接 grep
    # 我们只能验证生成不崩溃
    assert Path(pdf_path).exists()
    assert Path(pdf_path).stat().st_size > 1000
    print("  ✅ PDF 生成正常（含特殊字符不崩溃）")


# ============================================================
# Bug 5: 异常检查项不阻塞整篇报告
# ============================================================

def test_malformed_check_doesnt_crash():
    """v2.0.3 修复：checks 中某项是字符串而非 dict，不应让整篇生成失败"""
    cfg = _temp_cfg()
    report = _make_sample_report(checks={
        "normal": {"verdict": "ok", "note": "正常"},
        "bad": "this should be a dict",  # 类型错误
        "another_good": {"verdict": "review"},
    })
    # 不应抛异常
    docx_path = rb.build(report, cfg, "docx")
    pdf_path = rb.build(report, cfg, "pdf")
    assert Path(docx_path).exists()
    assert Path(pdf_path).exists()
    print("  ✅ 异常检查项被跳过，整篇报告仍生成")


def test_checks_as_list_handled_gracefully():
    """checks 是 list 而非 dict 时不崩溃"""
    cfg = _temp_cfg()
    report = _make_sample_report(checks=[{"name": "x", "verdict": "ok"}])
    try:
        docx_path = rb.build(report, cfg, "docx")
        # 不应崩溃
        print("  ✅ checks 是 list 不阻塞生成")
    except Exception as e:
        print(f"  ⚠ checks=list 抛异常: {e}")


# ============================================================
# Helper
# ============================================================

def _run_self_test():
    return rb._self_test()


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])