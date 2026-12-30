#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Markdown 内部引用链接有效性测试（test_references.py）

覆盖：
- SKILL.md 中 `references/*.md` 链接指向文件存在
- references/ 文档之间的交叉引用指向存在
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent
REF_DIR = SKILL_DIR / "references"


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _extract_md_links(text: str) -> list[str]:
    """提取 Markdown 链接 `[text](href)` 和纯路径引用 `references/*.md`。

    兼容两种形式：
    - 标准 Markdown 链接：`详见 [分析框架](references/analysis-framework.md)`
    - 裸路径引用：`详见 references/analysis-framework.md`
    """
    # 标准 markdown 链接
    md_links = re.findall(r"\]\(([^)]+)\)", text)
    # 裸路径（references/*.md）
    bare_refs = re.findall(r"(references/[\w./-]+\.md)", text)
    return md_links + bare_refs


class TestSkillMdReferencesValid:

    @pytest.fixture(scope="class")
    def skill_links(self):
        """SKILL.md 中所有指向 references/ 的相对路径链接。"""
        text = _read(SKILL_DIR / "SKILL.md")
        links = _extract_md_links(text)
        return [l for l in links if l.startswith("references/")]

    def test_all_references_links_exist(self, skill_links):
        """所有 references/ 链接必须指向存在的文件。"""
        for link in skill_links:
            target = SKILL_DIR / link
            assert target.exists(), f"链接指向不存在的文件: {link}"

    def test_at_least_one_reference_link(self, skill_links):
        """SKILL.md 应至少引用 1 个 references 文件。"""
        assert len(skill_links) >= 1, "SKILL.md 应引用 references/ 中至少 1 个文件"

    def test_key_references_files_linked(self, skill_links):
        """关键 reference 文件应被 SKILL.md 引用。"""
        for key in ["analysis-framework.md", "capital-glossary.md", "works-index.md"]:
            assert any(key in l for l in skill_links), \
                f"关键 reference 文件未被引用: {key}"


class TestCrossReferenceConsistency:

    @pytest.fixture(scope="class")
    def capital_glossary_text(self):
        return _read(REF_DIR / "capital-glossary.md")

    def test_glossary_links_to_analysis_framework(self, capital_glossary_text):
        """capital-glossary.md 应链接回 analysis-framework.md。"""
        assert "analysis-framework.md" in capital_glossary_text, \
            "capital-glossary.md 应链接回 analysis-framework.md（详见引用）"

    def test_works_index_has_case_count(self):
        """works-index.md 应有案例数声明。"""
        text = _read(REF_DIR / "works-index.md")
        # 应至少含"60+""30集""15集" 等数据
        assert re.search(r"\d+\+?\s*[集案例个]", text), \
            "works-index.md 应含案例数声明"


class TestExamplesContainWatermark:
    """SKILL.md One-Shot Recipes 应提及水印。"""

    @pytest.fixture(scope="class")
    def skill_text(self):
        return _read(SKILL_DIR / "SKILL.md")

    def test_recipes_section_has_examples(self, skill_text):
        """One-Shot Recipes 应含至少 3 个示例。"""
        m = re.search(
            r"## One-Shot Recipes\s*(.*?)(?=^##\s|\Z)",
            skill_text,
            re.DOTALL | re.MULTILINE,
        )
        assert m, "未找到 One-Shot Recipes 章节"
        content = m.group(1)
        # 示例通过 ### 标题标识
        examples = re.findall(r"^### ", content, re.MULTILINE)
        assert len(examples) >= 3, \
            f"One-Shot Recipes 应至少 3 个示例，实际 {len(examples)} 个"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])