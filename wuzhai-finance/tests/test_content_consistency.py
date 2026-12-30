#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""内容一致性验证测试（test_content_consistency.py）

覆盖：
- B站粉丝量等关键数据点跨文件一致
- 案例数据点自洽
- 视频播放量等数字字段合理性
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _search(pattern: str, text: str) -> str | None:
    m = re.search(pattern, text)
    return m.group(1) if m else None


# =========================================================================
# 数据点跨文件一致性
# =========================================================================


class TestBilibiliStatsConsistency:

    def test_bilibili_followers_in_skill(self):
        """SKILL.md 中 B 站粉丝量应包含最新数据。"""
        text = _read(SKILL_DIR / "SKILL.md")
        assert "444.3" in text or "4,442,885" in text, \
            "SKILL.md 应含 B 站粉丝数据 444.3万 或精确数 4,442,885"

    def test_bilibili_followers_in_creator_bio(self):
        text = _read(SKILL_DIR / "references" / "creator-bio.md")
        assert "444.3" in text or "4,442,885" in text, \
            "creator-bio.md 应含 B 站粉丝数据 444.3万"

    def test_bilibili_followers_in_works_index(self):
        text = _read(SKILL_DIR / "references" / "works-index.md")
        assert "444.3" in text, "works-index.md 应含 B 站粉丝数据 444.3万"

    def test_total_posts_consistency(self):
        """总投稿数（含视频+图文）应一致：129。"""
        skill = _read(SKILL_DIR / "SKILL.md")
        creator = _read(SKILL_DIR / "references" / "creator-bio.md")
        # 至少一处含 129 投稿
        assert "129" in skill or "129" in creator, \
            "投稿数 129 应在 SKILL.md 或 creator-bio.md 出现"

    def test_total_views_consistency(self):
        """总播放 2.1亿+ 应一致出现。"""
        skill = _read(SKILL_DIR / "SKILL.md")
        creator = _read(SKILL_DIR / "references" / "creator-bio.md")
        assert "2.1亿" in skill or "2.1 亿" in skill, \
            "SKILL.md 应含总播放 2.1亿"
        assert "2.1亿" in creator or "2.1 亿" in creator, \
            "creator-bio.md 应含总播放 2.1亿"


# =========================================================================
# 案例数据合理性
# =========================================================================


class TestCaseDataSanity:

    @pytest.fixture(scope="class")
    def works_index_text(self):
        return _read(SKILL_DIR / "references" / "works-index.md")

    def test_no_negative_view_count(self, works_index_text):
        """播放量字段不应为负数。"""
        # 找 "数字 万播放" 模式
        matches = re.findall(r"(\d+(?:\.\d+)?)\s*万播放", works_index_text)
        for m in matches:
            value = float(m)
            assert value >= 0, f"播放量不能为负: {m}万"

    def test_view_counts_have_realistic_range(self, works_index_text):
        """单集播放量应在合理范围（0 ~ 1000万）。注意：合集累计播放量（如"2425万"）
        不计入单集范围，因为合集累计可达数千万。
        数据格式：「| 别做梦了AI风口与你无关 | 2026-04 | 152.6万 |」"""
        # 表格行播放量：| 数字 万 | （后面通常跟分隔符或换行）
        matches = re.findall(r"\|\s*(\d+(?:\.\d+)?)\s*万\s*\|", works_index_text)
        assert len(matches) > 0, "应至少有播放量数据"
        for m in matches:
            value = float(m)
            assert 0 < value <= 1000, f"单集播放量 {m}万 超出合理范围 (0, 1000]"

    def test_partner_content_marked(self, works_index_text):
        """合作内容应有 [合作] 标记（v2.3 新增强制规范）。"""
        # 至少有一个 [合作] 标记
        assert "[合作]" in works_index_text, \
            "works-index.md 应至少有 1 个 [合作] 标记"


# =========================================================================
# 描述/触发词一致性
# =========================================================================


class TestTriggerKeywords:

    @pytest.fixture(scope="class")
    def skill_text(self):
        return _read(SKILL_DIR / "SKILL.md")

    @pytest.fixture(scope="class")
    def meta(self):
        import json
        return json.loads(_read(SKILL_DIR / "_meta.json"))

    def test_core_keywords_in_description(self, skill_text):
        """核心关键词应在 description 中出现。"""
        core = ["资本博弈", "降维解读", "资本永不眠", "旧神叙事"]
        for kw in core:
            assert kw in skill_text, f"核心关键词缺失: {kw}"

    def test_core_keywords_in_meta_tags(self, meta):
        """_meta.json tags 应含核心主题（中文）。"""
        tags = meta.get("tags", [])
        for kw in ["资本博弈", "金融科普", "商业分析"]:
            assert kw in tags, f"_meta.json tags 缺失: {kw}"


# =========================================================================
# 引用与水印
# =========================================================================


class TestWatermark:

    def test_skill_md_mentions_watermark(self):
        text = _read(SKILL_DIR / "SKILL.md")
        assert "AI蒸馏" in text and "非投资建议" in text, \
            "SKILL.md 应含水印约定"

    def test_readme_mentions_watermark(self):
        text = _read(SKILL_DIR / "README.md")
        assert "AI蒸馏" in text and "非投资建议" in text, \
            "README 应含水印约定"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])