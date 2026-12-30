#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发布一致性闸门（v1.17.0 新增）。

为什么存在：v1.16.0 那轮刷新暴露的根因不是"数字算错"，而是**表头改了、行没改**——
预警中心的表头写着 9/26 而行内数据还是 9/2，语音脚本声明 9/26 快照却内置 8/21 价格。
人眼复查抓不住这种脱节，所以把它变成机器检查。

设计原则：**本文件不硬编码任何版本号、日期或价格**。所有期望值一律从单一来源反查：
SKILL.md frontmatter 的 ``version`` 与 ``metadata.research_cutoff.last_review``。
其余文件（plugin.json / agents MD / README / DATA_REFRESH_CHECKLIST / voice_interface.py）
必须与它对齐。这样下一轮刷新时闸门不会误报，只会把没改完的文件点出来。

零依赖：仅标准库 + pytest。
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

import pytest

# tests/ 与包根的两种布局由 _layout 统一解析（源目录平铺 / 专家包下沉）
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _layout as L  # noqa: E402

ROOT = L.PKG_ROOT
SCRIPTS_DIR = L.SCRIPTS_DIR
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import voice_interface as vi  # noqa: E402

SKILL_MD = L.SKILL_MD
AGENT_MD = L.AGENT_MD
README_MD = L.README_MD
CHECKLIST_MD = L.CHECKLIST_MD
PLUGIN_JSON = L.PLUGIN_JSON
BUILD_PY = L.BUILD_PY
STRUCTURE_PY = L.STRUCTURE_PY
REFS_DIR = L.REFS_DIR
ALERT_CENTER = L.REFS_DIR / "tech-sector-alert-center.md"

_DATE = r"\d{4}-\d{2}-\d{2}"
_BANNED_SUFFIXES = {".pyc", ".pyo", ".pyd", ".so", ".dll", ".png", ".jpg",
                    ".jpeg", ".gif", ".ico", ".svg", ".db", ".sqlite3"}


# ---------------------------------------------------------------------------
# 单一来源
# ---------------------------------------------------------------------------

def _text(path: Path) -> str:
    assert path.exists(), f"缺少文件：{path}"
    return path.read_text(encoding="utf-8")


def _need_dev_script(path: Path) -> None:
    """开发脚本不随专家包分发：在交付副本里跳过，在源目录里照常硬校验。"""
    if not path.exists():
        pytest.skip(f"{path.name} 不在本副本中（开发脚本不随包分发）")


@pytest.fixture(scope="module")
def skill() -> str:
    return _text(SKILL_MD)


@pytest.fixture(scope="module")
def version(skill: str) -> str:
    m = re.search(r"^version:\s*([0-9]+(?:\.[0-9]+)*)\s*$", skill, re.M)
    assert m, "SKILL.md frontmatter 缺少 version: 行"
    return m.group(1)


@pytest.fixture(scope="module")
def snapshot(skill: str) -> str:
    m = re.search(r'last_review:\s*"?(\d{4}-\d{2}-\d{2})', skill)
    assert m, "SKILL.md frontmatter 缺少 metadata.research_cutoff.last_review"
    return m.group(1)


def _section(text: str, start: str, end: str = r"^#{2,3} |^---$") -> str:
    """取 start 标题之后、下一个同级/更高级标题或 '---' 分隔线之前的正文。"""
    m = re.search(start, text, re.M)
    assert m, f"找不到段落锚点：{start}"
    tail = text[m.end():]
    stop = re.search(end, tail, re.M)
    return tail[: stop.start()] if stop else tail


def _markdown_rows(block: str) -> list[list[str]]:
    """把 markdown 表格正文解析成单元格列表，自动丢掉表头分隔行。"""
    rows = []
    for line in block.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c or "-") for c in cells):
            continue
        rows.append(cells)
    return rows


def _number_list_from_source(source: str, var: str) -> list[str]:
    """从源码里取某个列表字面量的字符串元素（用于对账 expected_refs / EXPECTED_REFS）。"""
    m = re.search(rf"{var}\s*=\s*(\[.*?\n\s*\])", source, re.S)
    assert m, f"找不到列表 {var}"
    return [str(x) for x in ast.literal_eval(m.group(1))]


# ---------------------------------------------------------------------------
# 一、版本链
# ---------------------------------------------------------------------------

class TestVersionChain:
    def test_plugin_json_matches_skill(self, version):
        data = json.loads(_text(PLUGIN_JSON))
        assert data["version"] == version, (
            f"plugin.json={data['version']} 落后/超前于 SKILL.md={version}")

    def test_voice_interface_matches_skill(self, version):
        assert vi.VERSION == version

    def test_agent_md_declares_skill_version(self, version):
        assert re.search(rf"技能版本\s*v{re.escape(version)}", _text(AGENT_MD)), (
            "agents MD 未声明当前技能版本（用于让 Agent 知道自己引用的快照属于哪一版）")

    def test_readme_top_section_announces_current_version(self, version, snapshot):
        text = _text(README_MD)
        assert re.search(rf"^\*\*v{re.escape(version)} 更新内容\*\*（{snapshot}）",
                         text, re.M), "README 顶部缺少当前版本的更新说明小节"

    def test_readme_changelog_has_current_row(self, version, snapshot):
        assert re.search(rf"^\| \*\*v{re.escape(version)}\*\* \| {snapshot} \|",
                         _text(README_MD), re.M), "README 更新日志表缺少当前版本行"

    def test_checklist_header_matches(self, version, snapshot):
        text = _text(CHECKLIST_MD)
        assert re.search(rf"\*\*适用版本\*\*：leopold-serenity-investor v{re.escape(version)}",
                         text), "CHECKLIST 适用版本未同步"
        assert re.search(rf"\*\*生成日期\*\*：{snapshot}", text), "CHECKLIST 生成日期未同步"

    def test_checklist_has_current_update_record(self, version, snapshot):
        assert re.search(rf"^#### {snapshot}（v{re.escape(version)}）",
                         _text(CHECKLIST_MD), re.M), "CHECKLIST 更新记录缺少本轮条目"

    def test_skill_frontmatter_description_carries_snapshot_date(self, skill, snapshot):
        fm = skill.split("\n---", 1)[0]
        assert snapshot in fm, "SKILL.md frontmatter description 未带本轮快照日期"

    def test_agent_md_snapshot_date_matches_skill(self, snapshot):
        assert re.search(rf"\*\*数据快照：{snapshot}\*\*", _text(AGENT_MD)), (
            "agents MD 的文首快照日期与 SKILL.md last_review 不一致")

    def test_voice_snapshot_dict_matches_constants(self, snapshot):
        assert vi.DATA_SNAPSHOT["snapshot_date"] == snapshot
        assert vi.DATA_SNAPSHOT["price_date"] == vi.PRICE_DATE
        assert vi.DATA_SNAPSHOT["price_date_cn"] == vi.PRICE_DATE_CN

    def test_voice_price_dates_are_explicit_iso(self):
        """美股与 A 股收盘时点必须各自成字段——v1.16.0 只有一个 PRICE_DATE，才让
        "快照 9/26"与"价格 8/21"混成一团。"""
        assert re.fullmatch(_DATE, vi.PRICE_DATE), "PRICE_DATE 必须是 ISO 日期"
        assert re.fullmatch(_DATE, vi.PRICE_DATE_CN), "PRICE_DATE_CN 必须是 ISO 日期"


# ---------------------------------------------------------------------------
# 二、行级时效（本轮根因：表头新、行未刷）
# ---------------------------------------------------------------------------

class TestRowLevelFreshness:
    def test_skill_freshness_table_every_row_has_its_own_date(self, skill):
        block = _section(skill, r"^## 数据时效")
        rows = _markdown_rows(block)
        assert len(rows) >= 8, f"数据时效表行数异常（{len(rows)}），刷新时勿删空"
        header, data = rows[0], rows[1:]
        assert "数据截至" in header[1], "数据时效表第二列必须是「数据截至」"
        stale = [r[0] for r in data if not re.search(_DATE, r[1] if len(r) > 1 else "")]
        assert not stale, f"以下行的「数据截至」列为空或无具体日期：{stale}"

    def test_skill_freshness_block_mentions_both_price_dates(self, skill):
        block = _section(skill, r"^## 数据时效")
        assert vi.PRICE_DATE in block, "SKILL 数据时效未体现美股收盘价时点"
        assert vi.PRICE_DATE_CN in block, "SKILL 数据时效未体现 A 股收盘价时点"

    def test_alert_center_active_table_has_dates_and_grades(self):
        text = _text(ALERT_CENTER)
        block = _section(text, r"^### 4\.1 活跃预警")
        rows = _markdown_rows(block)
        assert len(rows) >= 8, f"活跃预警行数异常（{len(rows)}）"
        header = rows[0]
        assert "数据截至" in header and "证据" in header, (
            "活跃预警表必须同时含「数据截至」与「证据」两列")
        i_asof, i_grade = header.index("数据截至"), header.index("证据")
        bad = []
        for r in rows[1:]:
            if len(r) <= max(i_asof, i_grade):
                bad.append((r[0], "列数不足"))
                continue
            if not re.search(_DATE, r[i_asof]):
                bad.append((r[0], "缺数据截至日期"))
            elif not re.fullmatch(r"[A-E](/[A-E])*", r[i_grade]):
                bad.append((r[0], f"证据等级写法非法：{r[i_grade]!r}"))
        assert not bad, f"活跃预警表存在未标时效/证据的行：{bad}"

    def test_alert_center_conflict_ledger_exists(self):
        text = _text(ALERT_CENTER)
        block = _section(text, r"^### 6\.2 不可用与冲突口径清单", end=r"^## ")
        assert len(_markdown_rows(block)) >= 6, "冲突口径清单过少——刷新时应新增而非缩减"

    def test_alert_center_has_correction_list(self):
        text = _text(ALERT_CENTER)
        block = _section(text, r"^### 4\.2", end=r"^## |^### ")
        assert "纠正" in block or "纠错" in block, "缺少本轮纠错清单小节"


# ---------------------------------------------------------------------------
# 三、计数对账（文档里写死的数字必须由实物反查）
# ---------------------------------------------------------------------------

class TestCountReconciliation:
    def test_core_constraint_count_matches_claims(self, skill, version):
        count = len(re.findall(r"^\d+\.\s", _section(skill, r"^## 核心约束"), re.M))
        assert count == 13, f"SKILL 核心约束实为 {count} 条"
        header = re.search(r"^## 核心约束.*", skill, re.M).group(0)
        assert f"升级至{count}项" in header, f"核心约束标题声称与实数不符：{header}"
        for m in re.finditer(r"核心约束（(\d+) 项", skill):
            assert int(m.group(1)) == count, "SKILL 内部各处「核心约束 N 项」不一致"

    def test_agent_md_constraint_count_matches_skill(self, skill):
        skill_n = len(re.findall(r"^\d+\.\s", _section(skill, r"^## 核心约束"), re.M))
        agent = _text(AGENT_MD)
        agent_n = len(re.findall(r"^\d+\.\s", _section(agent, r"^## 二、核心约束"), re.M))
        assert agent_n == skill_n, f"agents MD 约束 {agent_n} 条 vs SKILL {skill_n} 条"

    def test_intent_routing_count_matches_claims(self, skill):
        agent = _text(AGENT_MD)
        rows = _markdown_rows(_section(agent, r"^## 三、意图路由", end=r"^---$"))
        n = len(rows) - 1
        claimed = re.search(r"意图路由（(\d+) 类）", skill)
        assert claimed, "SKILL 未声明意图路由类数"
        assert int(claimed.group(1)) == n, (
            f"SKILL 声称意图路由 {claimed.group(1)} 类，agents MD 实际 {n} 行")

    def test_voice_topic_intent_count_matches_claims(self, skill, monkeypatch):
        agent = _text(AGENT_MD)
        claims = [int(m.group(1)) for m in
                  re.finditer(r"(\d+) 类主题意图", skill + agent)]
        assert claims, "SKILL/agents MD 未声明语音主题意图类数"
        assert len(set(claims)) == 1, f"两处「N 类主题意图」不一致：{claims}"
        assert len(vi._INTENT_LABELS) == claims[0], (
            f"_INTENT_LABELS 实为 {len(vi._INTENT_LABELS)}，文档声称 {claims[0]}")

        outputs: list[str] = []
        monkeypatch.setattr(vi, "speak", lambda text, use_tts=True: outputs.append(text))
        code = vi.main(["--demo", "--no-tts"])
        assert code == 0
        assert len(outputs) == claims[0], (
            f"--demo 实际播报 {len(outputs)} 条，与声称 {claims[0]} 类不符")

    def test_intent_pattern_tables_are_consistent(self):
        assert set(vi.INTENT_ORDER) == set(vi.INTENT_PATTERNS), (
            "INTENT_ORDER 与 INTENT_PATTERNS 键集不一致")
        topic_intents = set(vi.INTENT_ORDER) - {"exit", "help"}
        assert topic_intents == set(vi._INTENT_LABELS), (
            "主题意图与 _INTENT_LABELS 不一致")

    def test_reference_lists_reconcile_five_ways(self, skill):
        _need_dev_script(BUILD_PY)
        actual = sorted(p.name for p in REFS_DIR.glob("*.md"))
        agent = _text(AGENT_MD)
        build = _text(BUILD_PY)
        structure = _text(STRUCTURE_PY)

        skill_refs = sorted(set(re.findall(r"\]\(references/([^)]+\.md)\)", skill)))
        agent_refs = sorted(set(re.findall(r"`references/([^`]+\.md)`", agent)))
        build_refs = sorted(set(_number_list_from_source(build, "expected_refs")))
        struct_refs = sorted(set(_number_list_from_source(structure, "EXPECTED_REFS")))

        assert skill_refs == actual, f"SKILL References 表与磁盘不符：{set(actual) ^ set(skill_refs)}"
        assert agent_refs == actual, f"agents MD 参考文档表与磁盘不符：{set(actual) ^ set(agent_refs)}"
        assert build_refs == actual, f"build_expert_package expected_refs 与磁盘不符：{set(actual) ^ set(build_refs)}"
        assert struct_refs == actual, f"test_expert_structure EXPECTED_REFS 与磁盘不符：{set(actual) ^ set(struct_refs)}"


# ---------------------------------------------------------------------------
# 四、风险评分演示表算术（原表三行手填偏高 0.10）
# ---------------------------------------------------------------------------

_WEIGHTS = (0.20, 0.25, 0.20, 0.20, 0.15)
_BANDS = ((0.0, 0.5, "A"), (0.6, 1.2, "B"), (1.3, 2.0, "C"), (2.1, 3.0, "D"))


def _band(score: float) -> str:
    for lo, hi, letter in _BANDS:
        if lo <= score <= hi:
            return letter
    raise AssertionError(f"总分 {score} 落在等级表区间之外")


class TestRiskDemoArithmetic:
    def test_weighted_total_and_grade_recompute(self, skill):
        block = _section(skill, r"^### 评分示例", end=r"^### |^---$")
        rows = _markdown_rows(block)
        assert len(rows) >= 2, "评分示例表为空"
        header, data = rows[0], rows[1:]
        assert "加权总分" in header and "等级" in header
        i_total, i_grade = header.index("加权总分"), header.index("等级")
        bad = []
        for r in data:
            try:
                d = [float(x) for x in r[1:6]]
            except ValueError:
                bad.append((r[0], f"D1-D5 不是数字：{r[1:6]}"))
                continue
            score = round(sum(w * v for w, v in zip(_WEIGHTS, d)), 2)
            written = float(r[i_total])
            if abs(written - score) > 1e-9:
                bad.append((r[0], f"写 {written} 算 {score}"))
            elif _band(score) not in r[i_grade]:
                bad.append((r[0], f"总分 {score} 应为 {_band(score)} 级，表里写 {r[i_grade]!r}"))
        assert not bad, f"评分示例表算术/等级不自洽：{bad}"

    def test_weights_sum_to_one(self):
        assert abs(sum(_WEIGHTS) - 1.0) < 1e-12


# ---------------------------------------------------------------------------
# 五、价格口径跨文件不漂移（voice_interface 与 SKILL 数据时效必须同源）
# ---------------------------------------------------------------------------

_CROSS_CHECK_KEYS = ["AXTI", "AAOI", "SIVE",
                     "中际旭创", "新易盛", "天孚通信", "源杰科技"]


class TestCrossFilePriceConsistency:
    @staticmethod
    def _leading_price(desc: str) -> str:
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:美元|元)", desc)
        assert m, f"条目里找不到价格数字：{desc[:30]}"
        return m.group(1)

    def test_voice_prices_appear_in_skill_freshness(self, skill):
        block = _section(skill, r"^## 数据时效")
        pool = {**vi.DATA_SNAPSHOT["prices_us"], **vi.DATA_SNAPSHOT["prices_cn"]}
        drift = []
        for key in _CROSS_CHECK_KEYS:
            assert key in pool, f"voice 快照缺少 {key}，刷新时勿单边删条目"
            price = self._leading_price(pool[key])
            if price not in block:
                drift.append(f"{key}: voice={price} 在 SKILL 数据时效里找不到")
        assert not drift, "两个数据层价格已分叉：\n" + "\n".join(drift)


# ---------------------------------------------------------------------------
# 六、语音回答的内容形状（合规 + 无口水标点）
# ---------------------------------------------------------------------------

class TestVoiceResponseShape:
    def test_no_double_full_stop_anywhere(self):
        for sample in ("当前预警有哪些", "价格快照", "A股光模块现在什么状态",
                       "投资钟怎么定位", "下注时序", "风险评分", "Leopold 最近呢",
                       "Serenity 反身性"):
            resp = vi.build_response(sample)
            assert "。。" not in resp, f"{sample} 的回答出现重复句号"

    def test_every_entry_states_a_2026_asof(self):
        buckets = [vi.DATA_SNAPSHOT["alerts"], vi.DATA_SNAPSHOT["leopold_events"],
                   vi.DATA_SNAPSHOT["serenity_events"]]
        missing = []
        for bucket in buckets:
            for item in bucket:
                if "2026" not in item and "窗口内" not in item and "沿用" not in item:
                    missing.append(item[:24])
        assert not missing, f"以下条目未带任何时间锚点：{missing}"

    def test_us_price_answer_names_the_ticker(self):
        resp = vi.build_response("价格快照")
        for sym in vi.DATA_SNAPSHOT["prices_us"]:
            assert sym in resp, f"播报价格却没念代码 {sym}"

    def test_cn_codes_all_resolvable(self):
        prices = vi.DATA_SNAPSHOT["prices_cn"]
        unknown = {c: n for c, n in vi.DATA_SNAPSHOT["cn_codes"].items() if n not in prices}
        assert not unknown, f"代码表指向的名称在价格表里不存在：{unknown}"

    def test_evidence_grade_is_spoken_or_written(self):
        joined = " ".join(vi.DATA_SNAPSHOT["alerts"])
        assert joined.count("证据") >= 8, "预警条目应逐条标注证据等级"


# ---------------------------------------------------------------------------
# 七、分发卫生（零二进制 + 无死链 + 无残留目录）
# ---------------------------------------------------------------------------

class TestDistributionHygiene:
    def test_no_content_binaries_in_source_tree(self):
        """图片/数据库/动态库一类**内容型**二进制一律不许出现在源目录——平台会直接拒收。

        `.pyc` 与 `__pycache__` 不在此列：它们是跑测试自身产生的、可再生的缓存，
        由 build_expert_package.clean_source_tree() 在打包前清除，
        其清除机制由下面的 test_packaging_actually_excludes_caches 反查。
        """
        content_binaries = _BANNED_SUFFIXES - {".pyc", ".pyo"}
        hits = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*")
                if p.is_file() and p.suffix.lower() in content_binaries]
        assert not hits, f"源目录存在平台禁止的内容文件：{hits}"

    def test_packaging_actually_excludes_caches(self):
        _need_dev_script(BUILD_PY)
        build = _text(BUILD_PY)
        for token in ("__pycache__", "*.pyc", ".pytest_cache"):
            assert token in build, f"打包排除清单缺少 {token}，缓存会混进 zip"

    def test_pytest_does_not_litter_source_tree(self):
        ini = _text(L.PYTEST_INI)
        assert "no:cacheprovider" in ini, (
            "pytest.ini 未禁用 cache provider，跑一次测试就会在包内留下 .pytest_cache")

    def test_no_avatars_directory_and_no_binary_markdown_links(self):
        assert not (ROOT / "avatars").exists(), "avatars/ 目录应已移除（平台禁二进制）"
        dead = []
        for md in list(ROOT.rglob("*.md")):
            for target in re.findall(r"\]\(([^)\s]+)\)", _text(md)):
                if target.startswith(("http://", "https://", "#", "mailto:")):
                    continue
                if Path(target).suffix.lower() in _BANNED_SUFFIXES:
                    dead.append(f"{md.name}] {target}（二进制引用）")
                elif not (md.parent / target).exists():
                    dead.append(f"{md.name}] {target}（文件不存在）")
        assert not dead, "存在死链或对平台的非法二进制引用：\n" + "\n".join(dead)

    def test_plugin_avatar_is_emoji_not_file(self):
        data = json.loads(_text(PLUGIN_JSON))
        assert len(data["avatar"]) <= 4, "avatar 必须是 emoji 标识"
        assert not data["avatar"].endswith(tuple(_BANNED_SUFFIXES))

    def test_build_script_ships_version_consistency_gate(self):
        _need_dev_script(BUILD_PY)
        build = _text(BUILD_PY)
        assert "test_version_consistency.py" in build, (
            "build_expert_package.py 的 tests 自检未覆盖新闸门，副本会缺文件")

    def test_layout_module_is_shipped_and_used(self):
        """副本能自证的前提：_layout.py 既要在包里，也要真的被三个测试用上。

        背景：源目录平铺、交付副本下沉成 skills/<name>/，测试若按 parent.parent 单一路径
        定位，交付副本里 plugin.json / agents/ 就全找不到（v1.17.0 首跑解压验收失败 36 项）。
        """
        assert (L.TESTS_DIR / "_layout.py").exists(), "tests/_layout.py 缺失，双布局解析失效"
        for name in ("test_expert_structure.py", "test_voice_interface.py",
                     "test_version_consistency.py"):
            src = _text(L.TESTS_DIR / name)
            assert "import _layout" in src, f"{name} 未使用 _layout，可能退回单一路径解析"
            assert not re.search(r"__file__[^#\n]*parent\.parent", src), (
                f"{name} 仍用 __file__ 向上算两级定位，下沉副本里 plugin.json/agents 会找不到")
        _need_dev_script(BUILD_PY)
        build = _text(BUILD_PY)
        assert "_layout.py" in build, "构建脚本未把 tests/_layout.py 列入复制/zip 校验，副本会缺文件"
        assert "verify_extracted_copy" in build, "构建脚本缺少「解压副本真跑 pytest」交付验收步骤"

    def test_build_and_structure_field_ranges_agree_with_market_rules(self):
        """官方市场要求：tags 恰 3、quickPrompts 恰 3、displayDescription.zh 40-50 字。
        test_expert_structure 的宽松区间必须落在同一子集内，否则两处会互相打脸。"""
        _need_dev_script(BUILD_PY)
        data = json.loads(_text(PLUGIN_JSON))
        assert len(data["tags"]) == 3
        assert len(data["quickPrompts"]) == 3
        assert data["defaultInitPrompt"] == data["quickPrompts"][0]
        assert 40 <= len(data["displayDescription"]["zh"]) <= 50
        struct = _text(STRUCTURE_PY)
        assert "20 <= len(dd[\"zh\"]) <= 80" not in struct, (
            "test_expert_structure 仍用 20-80 宽区间，应与 build 的 40-50 对齐")
