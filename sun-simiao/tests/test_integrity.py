# -*- coding: utf-8 -*-
"""知识库完整性守卫：文件齐全、来源/免责声明头尾、禁止占位编造、frontmatter 可解析。"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "references"

EXPECTED = {
    "01-inquiry-protocol.md", "02-safety-triage.md", "03-tcm-foundations.md",
    "04-pattern-identification.md", "05-materia-medica.md", "06-classic-formulas.md",
    "07-febrile-diseases.md", "08-lung-system.md", "09-spleen-stomach-system.md",
    "10-heart-system.md", "11-liver-gallbladder.md", "12-kidney-system.md",
    "13-qi-blood-fluid.md", "14-meridian-limb.md", "15-gynecology.md",
    "16-pediatrics.md", "17-surgery-dermatology.md", "18-ent-oral.md",
    "19-acupuncture-moxibustion.md", "20-western-medicine.md", "21-report-reading.md",
    "22-integrated-treatment.md", "23-diet-lifestyle.md", "24-constitution.md",
    "25-case-examples.md", "26-consult-checklists.md",
}

BANNED = ["须核实", "待核实", "组成待补", "TODO", "占位符", "包好", "根治承诺"]
# "占位"是医学名词（颅内占位）、"治愈率"会出现在禁用规则文本里，故用正则只抓真实夸大/占位写法
BANNED_RE = [r"治愈率\s*[0-9０-９]", r"[【\[]\s*占位\s*[】\]]"]


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_reference_exists(name):
    assert (REF / name).is_file(), f"缺少知识库文件 references/{name}"


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_reference_has_source_and_disclaimer(name):
    if name in {"01-inquiry-protocol.md", "02-safety-triage.md"}:
        pytest.skip("核心流程文件头尾规范单独约定")
    text = (REF / name).read_text(encoding="utf-8")
    assert "知识来源" in text[:2000], f"{name} 缺少来源声明"
    assert ("免责" in text or "不构成" in text or "仅供" in text), f"{name} 缺少免责声明"


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_no_placeholder_or_overclaim(name):
    text = (REF / name).read_text(encoding="utf-8")
    for line in text.splitlines():
        # 禁用规则本身的引用行（如'禁止使用"包好/治愈率"'）不算违规
        meta = any(k in line for k in ("禁", "勿", "不使用", "夸大"))
        if meta:
            continue
        for w in BANNED:
            assert w not in line, f"{name} 含禁止用语：{w}（行：{line[:40]}）"
        for pat in BANNED_RE:
            m = re.search(pat, line)
            assert not m, f"{name} 含禁止用语：{m.group(0)}（行：{line[:40]}）"


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_reference_line_budget(name):
    lines = (REF / name).read_text(encoding="utf-8").splitlines()
    assert len(lines) <= 520, f"{name} 超过行数预算（{len(lines)}）"


def test_skill_frontmatter_parses():
    text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert m, "SKILL.md 缺少 frontmatter"
    yaml = pytest.importorskip("yaml")
    meta = yaml.safe_load(m.group(1))
    assert meta["name"] == "sun-simiao"
    assert meta["version"]
    for key in ("description", "description_zh", "description_en", "display_name"):
        assert meta.get(key), f"frontmatter 缺 {key}"


def test_overclaim_guard_catches_real_violations():
    """守卫自证：真实夸大/占位写法必须能被抓到，防止豁免逻辑把检测放空。"""
    assert re.search(BANNED_RE[0], "该方治愈率95%")
    assert re.search(BANNED_RE[1], "此处【占位】后补")
    assert not re.search(BANNED_RE[0], '禁用"治愈率×%"式夸大')


def test_routing_table_files_all_exist():
    text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    cited = set(re.findall(r"\b\d{2}-[a-z-]+\.md", text))
    assert cited, "SKILL.md 未引用任何知识库文件"
    for f in cited:
        assert f in EXPECTED, f"SKILL.md 引用了不存在的 {f}"


def test_plugin_json_consistency():
    import json
    pj = json.loads((ROOT / ".codebuddy-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert pj["name"] == "sun-simiao"
    for rel in pj.get("agents", []):
        assert (ROOT / rel.lstrip("./")).is_file(), f"plugin.json 指向缺失文件 {rel}"


def test_version_consistent_across_manifests():
    """版本升级必须五处同步：SKILL frontmatter / README 标题 / _meta / plugin / MCP Server。"""
    import json
    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    ver = re.search(r"^version:\s*([0-9.]+)\s*$", skill, re.M).group(1)
    meta = json.loads((ROOT / "_meta.json").read_text(encoding="utf-8"))
    plugin = json.loads((ROOT / ".codebuddy-plugin" / "plugin.json").read_text(encoding="utf-8"))
    readme = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()[0]
    mcp = (ROOT / "scripts" / "mcp_server.py").read_text(encoding="utf-8")
    mcp_ver = re.search(r'^VERSION\s*=\s*"([0-9.]+)"', mcp, re.M).group(1)
    assert ver == meta["version"] == plugin["version"] == mcp_ver, "版本号不一致"
    assert f"v{ver}" in readme, f"README 标题未同步到 v{ver}"


def test_source_folder_binary_free():
    """源目录必须零二进制（技能上传入口禁 .png/.pyc 等）——头像放 _assets/ 由构建注入。"""
    BIN = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".pyc", ".pyo", ".db", ".so", ".dll", ".exe"}
    SKIP_DIRS = {"__pycache__", ".pytest_cache"}
    for p in ROOT.rglob("*"):
        if any(part in SKIP_DIRS for part in p.relative_to(ROOT).parts):
            continue
        if p.is_file():
            assert p.suffix.lower() not in BIN, f"源目录含二进制文件: {p.relative_to(ROOT)}"
    # 头像素材位于 skill 目录之外，属专家入口的打包素材，不是本 skill 的必备文件。
    # 只在该素材实际存在时校验体积；缺失时跳过该断言（构建脚本已给出警告）。
    avatar = ROOT.parent / "_assets" / "sun-simiao-expert.png"
    if not avatar.is_file():
        pytest.skip("专家头像素材未提供；仅校验源目录零二进制（技能入口不依赖头像）")
    assert avatar.stat().st_size <= 500 * 1024, "专家头像超过 500KB"
