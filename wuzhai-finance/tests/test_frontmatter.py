#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SKILL.md frontmatter 格式验证测试（test_frontmatter.py）

覆盖：
- 无 TAB 缩进（YAML 规范）
- 可被 PyYAML 解析
- 必填字段齐全（name/version/license/description）
- metadata.hermes.tags 存在且为 list
- version 字段与 README/_meta.json 一致

历史背景：v2.3 之前 SKILL.md frontmatter 第 8-10 行用了 TAB 缩进，
导致所有 YAML parser 报错。本测试套件防止回归。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent
SKILL_MD = SKILL_DIR / "SKILL.md"
README_MD = SKILL_DIR / "README.md"
META_JSON = SKILL_DIR / "_meta.json"


@pytest.fixture(scope="module")
def skill_frontmatter():
    """读取并解析 SKILL.md 的 YAML frontmatter。"""
    content = SKILL_MD.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", content, re.DOTALL)
    if not m:
        pytest.fail("SKILL.md 缺少 YAML frontmatter (--- 包裹)")
    fm_text = m.group(1)
    # 检查 TAB
    if "\t" in fm_text:
        pytest.fail(
            "BUG 回归: frontmatter 含 TAB 缩进（违反 YAML 规范）\n"
            f"问题行数：{[i+1 for i, l in enumerate(fm_text.split(chr(10))) if chr(9) in l]}"
        )
    try:
        import yaml
        return yaml.safe_load(fm_text)
    except Exception as e:
        pytest.fail(f"frontmatter YAML 解析失败: {e}")


class TestFrontmatterFormat:
    """YAML frontmatter 格式验证。"""

    def test_no_tab_indentation(self):
        """frontmatter 必须用空格缩进，不能有 TAB（修复 BUG-001/005）。"""
        content = SKILL_MD.read_text(encoding="utf-8")
        m = re.match(r"^---\n(.*?)\n---\n", content, re.DOTALL)
        fm_text = m.group(1)
        assert "\t" not in fm_text, "frontmatter 含 TAB 缩进"

    def test_yaml_parseable(self):
        """frontmatter 必须能被 PyYAML 解析。"""
        import yaml
        content = SKILL_MD.read_text(encoding="utf-8")
        m = re.match(r"^---\n(.*?)\n---\n", content, re.DOTALL)
        try:
            yaml.safe_load(m.group(1))
        except Exception as e:
            pytest.fail(f"YAML 解析失败: {e}")

    def test_required_fields_present(self, skill_frontmatter):
        """必填字段齐全：name/version/license/description。"""
        for key in ("name", "version", "license", "description"):
            assert key in skill_frontmatter, f"缺失必填字段: {key}"

    def test_name_is_wuzhai_finance(self, skill_frontmatter):
        """name 字段必须为 'wuzhai-finance'。"""
        assert skill_frontmatter["name"] == "wuzhai-finance"

    def test_version_is_semver(self, skill_frontmatter):
        """version 必须符合语义化版本（X.Y.Z）。"""
        v = skill_frontmatter["version"]
        assert re.match(r"^\d+\.\d+\.\d+$", v), f"version 格式不合规: {v}"

    def test_license_is_mit(self, skill_frontmatter):
        """license 必须为 MIT。"""
        assert skill_frontmatter["license"].upper() == "MIT"


class TestHermesMetadata:
    """metadata.hermes 结构验证。"""

    def test_metadata_present(self, skill_frontmatter):
        assert "metadata" in skill_frontmatter

    def test_hermes_tags_present(self, skill_frontmatter):
        """hermes.tags 必须存在且为 list。"""
        tags = skill_frontmatter.get("metadata", {}).get("hermes", {}).get("tags")
        assert tags is not None, "metadata.hermes.tags 缺失"
        assert isinstance(tags, list), f"tags 应为 list，实际 {type(tags)}"
        assert len(tags) > 0, "tags 不能为空"

    def test_tags_no_empty_strings(self, skill_frontmatter):
        """tags 中不应有空字符串。"""
        tags = skill_frontmatter["metadata"]["hermes"]["tags"]
        for t in tags:
            assert t.strip(), f"tags 含空字符串: {tags}"


class TestVersionConsistency:
    """版本号在所有文件中应一致。"""

    def test_skill_md_version(self, skill_frontmatter):
        skill_v = skill_frontmatter["version"]

    def test_meta_json_version_matches_skill_md(self, skill_frontmatter):
        """_meta.json 的 version 应与 SKILL.md 一致。"""
        meta = json.loads(META_JSON.read_text(encoding="utf-8"))
        skill_v = skill_frontmatter["version"]
        assert meta["version"] == skill_v, (
            f"SKILL.md={skill_v} vs _meta.json={meta['version']}"
        )

    def test_readme_version_matches_skill_md(self, skill_frontmatter):
        """README.md 徽章版本应与 SKILL.md 一致。"""
        content = README_MD.read_text(encoding="utf-8")
        skill_v = skill_frontmatter["version"]
        # 提取 badge version
        m = re.search(r"badge/version-(\d+\.\d+\.\d+)", content)
        assert m, "README 找不到 badge version"
        readme_v = m.group(1)
        assert readme_v == skill_v, f"README badge {readme_v} != SKILL.md {skill_v}"


class TestReferencedFilesExist:
    """SKILL.md 引用的文件必须存在。"""

    def test_references_dir_exists(self):
        assert (SKILL_DIR / "references").is_dir(), "references/ 目录缺失"

    def test_changelog_exists(self):
        assert (SKILL_DIR / "CHANGELOG.md").exists(), "CHANGELOG.md 缺失（README 引用）"

    def test_license_exists(self):
        # 上传平台拒收无扩展名文件，LICENSE 已改为 LICENSE.txt（带附加声明的 MIT）
        assert (SKILL_DIR / "LICENSE.txt").exists(), "LICENSE.txt 缺失（_meta.json/README 引用）"

    def test_meta_json_exists(self):
        assert META_JSON.exists(), "_meta.json 缺失"

    def test_references_files_exist(self):
        """SKILL.md 中提到的 4 个 references 文件必须存在。"""
        expected = [
            "analysis-framework.md",
            "capital-glossary.md",
            "creator-bio.md",
            "platform-strategy.md",
            "speech-templates.md",
            "works-index.md",
        ]
        for f in expected:
            assert (SKILL_DIR / "references" / f).exists(), f"references/{f} 缺失"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])