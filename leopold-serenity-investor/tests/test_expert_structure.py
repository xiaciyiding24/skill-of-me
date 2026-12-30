"""Tests for WorkBuddy expert structure (plugin.json, agent MD, avatar, references).

字段区间与 build_expert_package.py 保持一致（tags 恰 3、quickPrompts 恰 3、
displayDescription.zh 40-50 字）。版本链、快照日期与价格的一致性由
test_version_consistency.py 负责，本文件不重复硬编码任何版本号或日期。
"""
import json
import re
import sys
from pathlib import Path

import pytest

# 源目录平铺 / 专家包下沉两种布局由 _layout 统一解析，使交付副本也能自跑测试
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _layout as L  # noqa: E402

SKILL_DIR = L.SKILL_DIR
PKG_ROOT = L.PKG_ROOT
PLUGIN_JSON = L.PLUGIN_JSON
AGENT_MD = L.AGENT_MD
REFS_DIR = L.REFS_DIR


# --- plugin.json ---

class TestPluginJson:
    """Validate .codebuddy-plugin/plugin.json against WorkBuddy expert spec."""

    @pytest.fixture(autouse=True)
    def _load(self):
        assert PLUGIN_JSON.exists(), f"plugin.json not found at {PLUGIN_JSON}"
        with open(PLUGIN_JSON, encoding="utf-8") as f:
            self.data = json.load(f)

    def test_valid_json(self):
        """plugin.json must be parseable JSON."""
        assert isinstance(self.data, dict)

    def test_required_fields(self):
        """Required top-level fields: name, expertType, agents, version."""
        for key in ("name", "expertType", "agents", "version"):
            assert key in self.data, f"Missing required field: {key}"

    def test_expert_type_is_agent(self):
        assert self.data["expertType"] == "agent"

    def test_agents_list_non_empty(self):
        assert isinstance(self.data["agents"], list) and len(self.data["agents"]) > 0

    def test_agents_file_exists(self):
        for rel in self.data["agents"]:
            p = PKG_ROOT / rel
            assert p.exists(), f"Agent file not found: {p}"

    def test_display_name_bilingual(self):
        dn = self.data.get("displayName", {})
        assert "en" in dn and "zh" in dn, "displayName must have en and zh"

    def test_profession_bilingual(self):
        prof = self.data.get("profession", {})
        assert "en" in prof and "zh" in prof, "profession must have en and zh"

    def test_display_description_bilingual(self):
        dd = self.data.get("displayDescription", {})
        assert "en" in dd and "zh" in dd
        # 官方市场清单要求中文简述 40-50 字（与 build_expert_package.validate 同区间）
        assert 40 <= len(dd["zh"]) <= 50, (
            f"Chinese displayDescription length {len(dd['zh'])} out of range 40-50"
        )

    def test_avatar_emoji_identifier(self):
        """avatar 字段必须为 emoji 标识（≤4 字符），平台禁止上传二进制头像。
        源目录不应保留 avatars/ 目录，build_expert_package.py 也通过 IGNORE_PATTERNS 排除。"""
        av = self.data["avatar"]
        assert isinstance(av, str) and len(av) <= 4, (
            f"avatar 必须为 emoji 标识（≤4 字符），实际：{av!r}"
        )

    def test_category_id(self):
        cid = self.data.get("categoryId", "")
        assert isinstance(cid, str) and re.fullmatch(r"\d{2}-[A-Za-z]+", cid), (
            f"categoryId 必须形如 08-FinanceInvestment，实际：{cid!r}"
        )

    def test_tags_count(self):
        tags = self.data.get("tags", [])
        assert len(tags) == 3, f"Market manifest requires exactly 3 tags, got {len(tags)}"

    def test_quick_prompts_count(self):
        qps = self.data.get("quickPrompts", [])
        assert len(qps) == 3, (
            f"Market manifest requires exactly 3 quickPrompts, got {len(qps)}"
        )

    def test_default_init_prompt(self):
        dip = self.data.get("defaultInitPrompt", {})
        assert "zh" in dip and len(dip["zh"]) > 0, "defaultInitPrompt.zh required"


# --- agents/leopold-serenity-investor.md ---

class TestAgentMd:
    """Validate agents/leopold-serenity-investor.md frontmatter and content."""

    @pytest.fixture(autouse=True)
    def _load(self):
        assert AGENT_MD.exists(), f"Agent MD not found at {AGENT_MD}"
        self.content = AGENT_MD.read_text(encoding="utf-8")
        self.lines = self.content.splitlines()

    def test_starts_with_frontmatter(self):
        assert self.lines[0].strip() == "---"

    def test_frontmatter_closes(self):
        """Second '---' must exist to close frontmatter."""
        closing = [i for i, l in enumerate(self.lines[1:], 1) if l.strip() == "---"]
        assert len(closing) >= 1, "No closing '---' found for frontmatter"

    def test_frontmatter_has_name(self):
        fm = self._frontmatter_text()
        assert "name:" in fm

    def test_frontmatter_has_description(self):
        fm = self._frontmatter_text()
        assert "description:" in fm

    def test_frontmatter_has_display_name(self):
        fm = self._frontmatter_text()
        assert "displayName:" in fm

    def test_frontmatter_has_profession(self):
        fm = self._frontmatter_text()
        assert "profession:" in fm

    def test_frontmatter_has_max_turns(self):
        fm = self._frontmatter_text()
        assert "maxTurns:" in fm

    def test_content_has_core_constraints(self):
        assert "核心约束" in self.content or "core constraints" in self.content.lower()

    def test_content_has_intent_routing(self):
        assert "意图路由" in self.content or "intent" in self.content.lower()

    def test_content_has_five_factor(self):
        assert "五因子" in self.content or "chokepoint" in self.content.lower()

    def test_content_has_disclaimer(self):
        assert "免责" in self.content or "disclaimer" in self.content.lower() or "投资建议" in self.content

    def test_content_reasonable_length(self):
        """Agent MD should be 80-300 lines for a solid system prompt."""
        assert 80 <= len(self.lines) <= 300, (
            f"Agent MD has {len(self.lines)} lines, expected 80-300"
        )

    def _frontmatter_text(self) -> str:
        end = [i for i, l in enumerate(self.lines[1:], 1) if l.strip() == "---"]
        return "\n".join(self.lines[: end[0] + 1])


# --- References completeness ---

EXPECTED_REFS = [
    "leopold-holdings-dossier.md",
    "serenity-holdings-dossier.md",
    "tech-sector-alert-center.md",
    "cn-market-mapping.md",
    "leopold-mind-SKILL.md",
    "serenity-SKILL.md",
    "serenity-alpha-model.md",
    "chokepoint-screening.md",
    "investment-brain-about.md",
]


class TestReferences:
    """All reference files listed in the agent MD must exist."""

    @pytest.mark.parametrize("filename", EXPECTED_REFS)
    def test_ref_exists(self, filename):
        p = REFS_DIR / filename
        assert p.exists(), f"Reference file missing: {p}"

    def test_refs_dir_is_directory(self):
        assert REFS_DIR.is_dir()


# --- SKILL.md ---

class TestSkillMd:
    """Basic sanity checks on SKILL.md."""

    @pytest.fixture(autouse=True)
    def _load(self):
        p = SKILL_DIR / "SKILL.md"
        assert p.exists()
        self.content = p.read_text(encoding="utf-8")

    def test_version_in_frontmatter(self):
        """只验格式；具体号由 test_version_consistency 对账，避免每轮刷新都要改测试。"""
        assert re.search(r"^version:\s*\d+\.\d+\.\d+\s*$", self.content, re.M), (
            "SKILL.md frontmatter 缺少语义化 version 行")

    def test_data_date_updated(self):
        m = re.search(r'last_review:\s*"?(\d{4}-\d{2}-\d{2})', self.content)
        assert m, "SKILL.md 缺少 metadata.research_cutoff.last_review"
        assert m.group(1) >= "2026", f"last_review={m.group(1)} 不像近期快照日期"

    def test_has_expert_section(self):
        assert "WorkBuddy" in self.content or "专家 Agent" in self.content

    def test_has_update_log(self):
        assert "更新日志" in self.content or "changelog" in self.content.lower()
