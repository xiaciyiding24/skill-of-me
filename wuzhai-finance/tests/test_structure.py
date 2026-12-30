#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SKILL.md 结构完整性验证（test_structure.py）

覆盖：
- SKILL.md 必含关键章节
- references/ 文档结构合规
- One-Shot Recipes / Verification Checklist / 水印约定 存在
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


class TestSkillMdRequiredSections:

    @pytest.fixture(scope="class")
    def skill_text(self):
        return _read(SKILL_DIR / "SKILL.md")

    def test_has_overview_section(self, skill_text):
        assert "## Overview" in skill_text, "缺失 Overview 章节"

    def test_has_when_to_use_section(self, skill_text):
        assert "## When to Use" in skill_text, "缺失 When to Use 章节"

    def test_has_quick_start(self, skill_text):
        assert "## Quick Start" in skill_text or "## 快速开始" in skill_text, \
            "缺失 Quick Start 章节"

    def test_has_one_shot_recipes(self, skill_text):
        assert "## One-Shot Recipes" in skill_text, \
            "缺失 One-Shot Recipes 章节（agent 入口）"

    def test_has_verification_checklist(self, skill_text):
        """Verification Checklist 章节允许带数字前缀（如「## 十、Verification Checklist」）。"""
        # 兼容多种前缀：## 十、## 10.、## 十一、## Verification Checklist 等
        # 用 \S* 兼容任意字符前缀（包括中文数字）
        pattern = r"^#{2,}\s+\S*\s*Verification\s+Checklist"
        if not re.search(pattern, skill_text, re.MULTILINE):
            if "## 验证清单" in skill_text:
                return
            if "## Verification" in skill_text:
                return
            pytest.fail("缺失 Verification Checklist 章节（兼容「## N、Verification Checklist」格式）")

    def test_has_references_section(self, skill_text):
        assert "## References" in skill_text or "## 关联文档" in skill_text, \
            "缺失 References 章节"

    def test_has_watermark_section(self, skill_text):
        assert "水印" in skill_text, "缺失水印约定章节"

    def test_has_changelog(self, skill_text):
        """v2.3 起 SKILL.md 应含最新更新日志入口。"""
        assert "## v2.3" in skill_text or "## [2.3" in skill_text, \
            "SKILL.md 应含 v2.3 更新日志"


class TestReferenceDocsStructure:

    def test_analysis_framework_has_six_steps(self):
        """analysis-framework.md 应含 6 步尽调目录。"""
        text = _read(SKILL_DIR / "references" / "analysis-framework.md")
        # 6 步：步骤 1-6
        for i in range(1, 7):
            assert f"步骤 {i}" in text or f"### 步骤{i}" in text, \
                f"analysis-framework.md 缺失「步骤 {i}」"

    def test_analysis_framework_has_five_stages(self):
        """analysis-framework.md 应含五阶段模型。"""
        text = _read(SKILL_DIR / "references" / "analysis-framework.md")
        for stage in ["蛰伏", "起势", "巅峰", "裂痕", "重构"]:
            assert stage in text, f"analysis-framework.md 缺失阶段: {stage}"

    def test_capital_glossary_has_key_concepts(self):
        """capital-glossary.md 应含核心资本概念。"""
        text = _read(SKILL_DIR / "references" / "capital-glossary.md")
        concepts = ["对赌", "毒丸", "VIE", "做空", "LBO", "白衣骑士"]
        for c in concepts:
            assert c in text, f"capital-glossary.md 缺失核心概念: {c}"

    def test_speech_templates_has_opening(self):
        """speech-templates.md 应含标志性开场句式。"""
        text = _read(SKILL_DIR / "references" / "speech-templates.md")
        assert "以我为准" in text, "speech-templates.md 缺失标志性开场"

    def test_speech_templates_has_capital_never_sleeps(self):
        """speech-templates.md 应含必选收尾句。"""
        text = _read(SKILL_DIR / "references" / "speech-templates.md")
        assert "资本永不眠" in text, "speech-templates.md 缺失必选收尾句"

    def test_creator_bio_has_2020_controversy(self):
        """creator-bio.md 应客观呈现 2020 年争议。"""
        text = _read(SKILL_DIR / "references" / "creator-bio.md")
        assert "2020" in text and ("争议" in text or "洗稿" in text), \
            "creator-bio.md 应含 2020 年争议"

    def test_platform_strategy_has_bilibili(self):
        """platform-strategy.md 应含 B 站定位。"""
        text = _read(SKILL_DIR / "references" / "platform-strategy.md")
        assert "B站" in text or "B 站" in text, "platform-strategy.md 应含 B 站定位"


class TestCaseLibraryCoverage:
    """案例库覆盖度：SKILL.md 案例库分类索引应至少 4 大类。"""

    @pytest.fixture(scope="class")
    def skill_text(self):
        return _read(SKILL_DIR / "SKILL.md")

    def test_case_section_a_capital_war(self, skill_text):
        assert "资本战争" in skill_text or "商战" in skill_text, \
            "案例库应含商战类"

    def test_case_section_b_celebrity(self, skill_text):
        assert "明星" in skill_text and "资本" in skill_text, \
            "案例库应含明星资本类"

    def test_case_section_c_industry(self, skill_text):
        assert "产业" in skill_text, "案例库应含产业类"

    def test_case_section_d_company(self, skill_text):
        assert "公司深研" in skill_text or "宏观" in skill_text, \
            "案例库应含公司深研或宏观类"


class TestWorkBuddyExpertStructure:
    """WorkBuddy 专家工具结构验证（v2.5.0 新增）。"""

    def test_codebuddy_plugin_json_exists(self):
        """应存在 .codebuddy-plugin/plugin.json。"""
        assert (SKILL_DIR / ".codebuddy-plugin" / "plugin.json").is_file(), \
            "缺失 .codebuddy-plugin/plugin.json"

    def test_agents_md_exists(self):
        """应存在 agents/wuzhai-finance.md。"""
        assert (SKILL_DIR / "agents" / "wuzhai-finance.md").is_file(), \
            "缺失 agents/wuzhai-finance.md"

    def test_avatar_removed_for_upload_compliance(self):
        """avatar 二进制文件应被移除以满足上传平台限制。"""
        avatar_path = SKILL_DIR / "avatars" / "expert.png"
        assert not avatar_path.exists(), \
            "avatars/expert.png 二进制文件仍存在（上传平台会拒收），请删除"

    def test_plugin_json_required_fields(self):
        """plugin.json 应含必填字段。"""
        import json
        text = _read(SKILL_DIR / ".codebuddy-plugin" / "plugin.json")
        data = json.loads(text)
        required = ["name", "version", "description", "expertType", "agentName",
                    "displayName", "profession", "displayDescription", "avatar",
                    "categoryId", "defaultInitPrompt", "plugin", "tags", "quickPrompts"]
        for field in required:
            assert field in data, f"plugin.json 缺失必填字段: {field}"

    def test_plugin_json_agent_md_path(self):
        """plugin.json 的 agents 字段应指向存在的文件。"""
        import json
        text = _read(SKILL_DIR / ".codebuddy-plugin" / "plugin.json")
        data = json.loads(text)
        for agent_path in data.get("agents", []):
            full = SKILL_DIR / agent_path
            assert full.is_file(), f"plugin.json agents 引用不存在: {agent_path}"


class TestDeliveryNoBinaries:
    """交付红线：包内不得含任何二进制文件（上传平台会拒收）。
    例外：avatars/ 目录下的头像文件（WorkBuddy 专家工具必需）。"""

    _BINARY_EXTS = {".pyc", ".pyo", ".png", ".jpg", ".jpeg", ".gif", ".db",
                    ".sqlite", ".docx", ".xlsx", ".doc", ".xls", ".pdf",
                    ".zip", ".exe", ".bin", ".ico"}

    def test_no_binary_files_in_package(self):
        offenders = [p for p in SKILL_DIR.rglob("*")
                     if p.is_file()
                     and p.suffix.lower() in self._BINARY_EXTS]
        assert not offenders, (
            "包内发现二进制文件（上传会被拒收）："
            + "; ".join(str(p.relative_to(SKILL_DIR)) for p in offenders)
            + "。清理：python run_tests.py（自带兜底清理）")

    def test_no_pycache_dirs(self):
        offenders = [p for p in SKILL_DIR.rglob("__pycache__") if p.is_dir()]
        assert not offenders, "存在 __pycache__ 目录：" + "; ".join(str(p) for p in offenders)

    def test_no_extensionless_files(self):
        """上传平台同样拒收无扩展名文件（如裸 LICENSE），全部文件必须带扩展名。"""
        offenders = [p for p in SKILL_DIR.rglob("*")
                     if p.is_file() and not p.suffix]
        assert not offenders, (
            "包内存在无扩展名文件（上传会被拒收）："
            + "; ".join(str(p.relative_to(SKILL_DIR)) for p in offenders))


class TestV29Capabilities:
    """v2.9.0 新增能力守卫：参数化档位 / 证据台账 / 边界守卫 / 完整结构。"""

    @pytest.fixture
    def skill_text(self):
        return _read(SKILL_DIR / "SKILL.md")

    @pytest.fixture
    def agent_text(self):
        return _read(SKILL_DIR / "agents" / "wuzhai-finance.md")

    @pytest.fixture
    def readme_text(self):
        return _read(SKILL_DIR / "README.md")

    def test_profiles_three_tiers_with_parameters(self, skill_text):
        """§11.1 必含 brief / standard / deep 三档及显式参数表。"""
        assert "### 11.1 参数化分析档位" in skill_text
        for tier in ("`brief`", "`standard`", "`deep`"):
            assert tier in skill_text, f"档位参数表缺失: {tier}"
        for param in ("采集条数", "核心事实信源数", "博弈转折点", "输出结构"):
            assert param in skill_text, f"档位参数缺失: {param}"

    def test_new_features_have_goal_scope_limits(self, skill_text):
        """每项新增功能须明确目标、适用范围与限制条件。"""
        assert "**目标**" in skill_text
        assert "**适用范围**" in skill_text
        assert "**限制条件**" in skill_text
        assert skill_text.count("**目标**") >= 3, "三项新功能均须写明目标"

    def test_evidence_ledger_fields(self, skill_text):
        """§11.2 证据台账须含完整字段。"""
        assert "### 11.2 证据台账" in skill_text
        for field in ("信源等级", "独立信源数", "口径日期", "交叉验证结论"):
            assert field in skill_text, f"证据台账字段缺失: {field}"
        assert "推算" in skill_text, "须声明推算数据不得进事实列"

    def test_scope_guard_categories(self, skill_text):
        """§11.3 边界守卫须覆盖五类越界请求与降级模板。"""
        assert "### 11.3 边界守卫" in skill_text
        for category in ("实时交易建议", "纯技术", "个人理财规划", "法律", "合规越界"):
            assert category in skill_text, f"边界守卫越界类型缺失: {category}"
        assert "【边界说明】" in skill_text and "【可替代输出】" in skill_text
        assert "【核验路径】" in skill_text

    def test_compatibility_statement(self, skill_text):
        """§11.4 兼容性声明须保留原有调用与约束。"""
        assert "### 11.4 兼容性声明" in skill_text
        for item in ("触发词与 patterns", "Agent 约束", "调用方式", "零新增依赖"):
            assert item in skill_text, f"兼容性条目缺失: {item}"

    def test_agent_mirrors_new_capabilities(self, agent_text):
        """Agent 定义须同步三项能力的执行摘要。"""
        for name in ("分析档位（v2.9.0", "证据台账（v2.9.0", "边界守卫（v2.9.0"):
            assert name in agent_text, f"Agent 定义缺失能力摘要: {name}"
        assert "`standard` 标准（默认）" in agent_text

    def test_no_literal_escaped_quotes_in_skill(self, skill_text):
        """核心概念速查表不得残留 `\\\"` 转义引号（应为中文引号）。"""
        assert r'\"' not in skill_text, "SKILL.md 含字面转义引号 \\\""

    def test_case_count_headers_match_tables(self, skill_text):
        """案例库分类索引标题条数须与表内实际行数一致。"""
        for header in ("（15案例）", "（19案例）", "（17案例）"):
            assert header in skill_text, f"案例数标题未修正: {header}"

    def test_readme_has_complete_file_tree(self, readme_text):
        """README 文件结构须覆盖全部 21 个文件。"""
        assert "共 21 个文件" in readme_text
        for path in ("plugin.json", "wuzhai-finance.md", "SKILL.md", "README.md",
                     "CHANGELOG.md", "LICENSE.txt", "_meta.json", "conftest.py",
                     "pytest.ini", "run_tests.py", "analysis-framework.md",
                     "capital-glossary.md", "creator-bio.md", "platform-strategy.md",
                     "speech-templates.md", "works-index.md", "test_frontmatter.py",
                     "test_content_consistency.py", "test_structure.py", "test_references.py"):
            assert path in readme_text, f"README 文件树缺失: {path}"

    def test_all_version_files_at_2_9(self, skill_text):
        """版本号须在 SKILL.md / _meta.json / plugin.json 全部为 2.9.0。"""
        import json
        assert re.search(r"^version: 2\.9\.0$", skill_text, re.MULTILINE), "SKILL.md 版本非 2.9.0"
        for rel in ("_meta.json", ".codebuddy-plugin/plugin.json"):
            data = json.loads(_read(SKILL_DIR / rel))
            assert data["version"] == "2.9.0", f"{rel} 版本非 2.9.0"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])