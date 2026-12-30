# -*- coding: utf-8 -*-
"""v2.1 新增能力测试:广告法合规检测 + 图片版权结构化提取。"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.dont_write_bytecode = True


# ============================================================
# 1. 广告法合规检测
# ============================================================

class TestAdLaw:
    """广告法违禁词/绝对化表述检测。"""

    def test_detect_absolute_terms(self):
        from text_checker import advertising_law_check
        text = "我们的产品是全网最低价，质量最好，绝对保证。"
        r = advertising_law_check(text)
        assert r["available"]
        assert r["verdict"] == "risk"
        assert r["finding_count"] >= 3
        terms = {f["term"] for f in r["findings"]}
        assert "最低" in terms and "最好" in terms and "绝对" in terms

    def test_detect_ranking_claims(self):
        from text_checker import advertising_law_check
        text = "本公司销量第一，行业第一品牌，全球领先。"
        r = advertising_law_check(text)
        assert r["verdict"] == "risk"
        terms = {f["term"] for f in r["findings"]}
        assert any("第一" in t for t in terms)

    def test_medical_claims(self):
        from text_checker import advertising_law_check
        r = advertising_law_check("本产品能根治各种疾病，包治百病，祖传秘方。")
        assert r["verdict"] == "risk"
        assert any(f["severity"] == "high" for f in r["findings"])

    def test_exemption_reporting(self):
        """报道/转述等豁免情形不误报。"""
        from text_checker import advertising_law_check
        text = "据该公司介绍，其产品销量第一。相比之下，这款更优惠。"
        r = advertising_law_check(text)
        # 豁免上下文应过滤掉"销量第一";"更优惠"不含违禁词
        assert r["finding_count"] == 0

    def test_no_false_positive_common_words(self):
        """'最近''第一时间'等普通用语不误报。"""
        from text_checker import advertising_law_check
        r = advertising_law_check("我们会在第一时间处理你的问题，最近推出了新品。")
        assert r["finding_count"] == 0
        assert r["verdict"] == "ok"

    def test_wired_into_run(self):
        """run() 综合检查含 advertising_law。"""
        from text_checker import run
        text = "全网最低价，质量最好，绝对保证，根治一切。联系电话：13812345678。"
        result = run(text, {})
        assert "advertising_law" in result["checks"]
        assert result["checks"]["advertising_law"]["available"]


# ============================================================
# 2. 图片版权结构化提取
# ============================================================

class TestImageCopyrightInfo:
    """check_metadata 结构化版权字段提取。"""

    def _make_png(self, text_fields: dict | None = None) -> str:
        from PIL import Image, PngImagePlugin
        d = tempfile.mkdtemp()
        p = os.path.join(d, "test.png")
        img = Image.new("RGB", (50, 30), "white")
        meta = PngImagePlugin.PngInfo()
        for k, v in (text_fields or {}).items():
            meta.add_text(k, v)
        img.save(p, pnginfo=meta)
        return p

    def test_copyright_holder_detected(self):
        from image_checker import check_metadata
        p = self._make_png({"Copyright": "张三摄影 (C) 2026", "Artist": "摄影师张三"})
        r = check_metadata(p)
        assert r["available"]
        assert r["copyright_info"]["has_copyright_holder"] is True
        assert r["copyright_verdict"] == "complete"
        fields = {c["field"] for c in r["copyright_info"]["present"]}
        assert "Copyright" in fields and "Artist" in fields

    def test_missing_copyright_holder(self):
        from image_checker import check_metadata
        p = self._make_png({})
        r = check_metadata(p)
        assert r["copyright_info"]["has_copyright_holder"] is False
        assert r["copyright_verdict"] == "missing"
        assert len(r["copyright_info"]["empty_or_missing"]) > 0

    def test_copyright_marker_hits(self):
        from image_checker import check_metadata
        p = self._make_png({"Copyright": "Getty Images 授权"})
        r = check_metadata(p)
        # Getty Images 是版权机构标记
        assert any("Getty" in h.get("matched", "") for h in r["copyright_hits"])

    def test_no_crash_on_missing_file(self):
        from image_checker import check_metadata
        r = check_metadata(os.path.join(tempfile.mkdtemp(), "不存在.png"))
        assert r["available"] is False
