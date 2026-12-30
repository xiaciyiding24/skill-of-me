"""test_v122_docs.py — 文档与数据的对账发布闸

写死的数字必然漂移。本文件把"文档里说了什么"和"代码/数据里实际有什么"绑死：
  1. SKILL.md 符合 Agent Skills 规范（frontmatter 纯文本、单行 description ≤1024、正文 <500 行）
  2. SKILL.md 的数据基线数字 == data/ 实际计数
  3. MCP 工具数 == mcp_server 注册数 == tool_catalog.md 清单 == 文档口径
  4. 版本链（含运行期 skill_version()）只有一个值
  5. 报告期不再被写死在代码里
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SKILL = (ROOT / "SKILL.md").read_text(encoding="utf-8")
FM = SKILL.split("---", 2)[1]
BODY = SKILL.split("---", 2)[2]

sys.path.insert(0, str(ROOT / "scripts"))
from fund_advisor_paths import (  # noqa: E402
    load_json_data,
    normalize_holdings,
    skill_version,
    DATA_DIR,
)


def _codebuddy_manifest():
    """专家包清单在两种布局下的位置不同：源目录贴着包根，副本里在 skills/<名>/ 上两级。"""
    for cand in (ROOT / ".codebuddy-plugin" / "plugin.json",
                 ROOT.parent.parent / ".codebuddy-plugin" / "plugin.json"):
        if cand.is_file():
            return cand
    return None


def _agents_dir():
    """人设副本（agents/*.md）在两种布局里位置不同。

    源目录是平铺的 ``<包>/agents/``；专家包把技能下沉到 ``<插件>/skills/<名>/``，
    agents/ 留在插件根，也就是上两级。解压副本自证时按这两个候选找。
    """
    for cand in (ROOT / "agents", ROOT.parent.parent / "agents"):
        if cand.is_dir():
            return cand
    return None


# ══ 1. Agent Skills 规范 ══════════════════════════════════════════

def test_frontmatter_description_single_line():
    m = re.search(r"^description:[ \t]*(\S.*)$", FM, re.MULTILINE)
    assert m, "frontmatter 缺单行 description"
    assert len(m.group(1)) <= 1024, f"description {len(m.group(1))} 字，超 1024 上限"
    assert "|" not in m.group(1)[:1] and ">" not in m.group(1)[:1]


def test_frontmatter_free_of_emoji_and_multiline_blocks():
    """emoji 会干扰市场侧解析；🆕(U+1F195) 在旧闸的区间外，这里补齐。"""
    bad = re.findall(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\U0001F195\U0001F170-\U0001F1FF]", FM)
    assert not bad, f"frontmatter 含符号 {bad[:8]}"
    for key in ("description_zh", "description_en"):
        assert f"{key}:" not in FM, f"{key} 无人消费，别占 frontmatter 体积"


def test_body_line_budget():
    assert BODY.count("\n") + 1 < 500, "SKILL.md 正文应 <500 行，细节走 references/"


def test_references_pointed_are_present():
    for rel in re.findall(r"`(references/[A-Za-z0-9_./-]+\.md)`", BODY):
        assert (ROOT / rel).is_file(), f"SKILL.md 引用了不存在的 {rel}"


# ══ 2. 数据基线数字对账 ═══════════════════════════════════════════

def _actual_counts() -> dict:
    def rows(fname, key):
        d = load_json_data(fname)          # 列式压缩要经解码器，直接 json.loads 会读成空
        return d.get(key) or d.get("items") or []

    hrows = normalize_holdings(load_json_data("holdings_database.json"))
    return {
        "managers": len(rows("fund_managers_distilled.json", "managers")),
        "products": len(rows("fund_products.json", "products")),
        "companies": len(rows("fund_companies_distilled.json", "companies")),
        "holdings_funds": len({r.get("fund_code") for r in hrows}),
        "holdings_rows": len(hrows),
        "views": len(rows("manager_views.json", "views")),
        "news": len(rows("manager_news.json", "news")),
    }


def test_skill_md_data_baseline_matches_dataset():
    c = _actual_counts()
    doc = dict(re.findall(r"(经理档案|产品目录|基金公司|基金十大重仓|定报观点|经理新闻)[^\d]{0,12}"
                          r"([\d,]+)", BODY))
    pairs = [("经理档案", "managers"), ("产品目录", "products"), ("基金公司", "companies"),
             ("定报观点", "views"), ("经理新闻", "news")]
    for label, key in pairs:
        assert label in doc, f"SKILL.md 数据基线缺 {label}"
        assert int(doc[label].replace(",", "")) == c[key], \
            f"SKILL.md 说 {label} {doc[label]}，实际 {c[key]}"
    assert re.search(rf"持仓：{c['holdings_funds']} 只基金", BODY), \
        f"SKILL.md 重仓只数应为 {c['holdings_funds']}"
    assert str(c["holdings_rows"]) in BODY.replace(",", ""), \
        f"SKILL.md 重仓行数应为 {c['holdings_rows']}"


def test_meta_json_database_stats_matches_dataset():
    meta = json.loads((ROOT / "_meta.json").read_text(encoding="utf-8"))
    stats = meta.get("databaseStats") or {}
    c = _actual_counts()
    mapping = {"fundManagers": "managers", "fundProducts": "products",
               "fundCompanies": "companies", "holdingsFunds": "holdings_funds",
               "managerViews": "views", "managerNews": "news"}
    for field, key in mapping.items():
        assert field in stats, f"_meta.json databaseStats 缺 {field}"
        assert stats[field] == c[key], f"_meta.json {field}={stats[field]} 实际={c[key]}"


def test_anchored_quarter_is_consistent():
    """SKILL.md 说的报告期 == 持仓库 meta 锚定的报告期。"""
    h = json.loads((DATA_DIR / "holdings_database.json").read_text(encoding="utf-8"))
    quarter = (h.get("m") or h.get("meta") or {}).get("quarter")
    assert quarter and f"锚定报告期：**{quarter}**" in BODY, \
        f"SKILL.md 报告期应跟随数据（当前 {quarter}）"


def test_agent_prompt_has_no_hardcoded_dataset_counts():
    """人设副本里的规模数字一定过期：让它现场取数，不写死。"""
    agents = _agents_dir()
    if agents is None:
        pytest.skip("技能包单独分发时没有 agents/ 人设副本")
    for p in agents.glob("*.md"):
        text = p.read_text(encoding="utf-8")
        hits = re.findall(r"\d[\d,]*\s*(?:位基金经理|只基金产品|家基金公司|条经理观点|条新闻)", text)
        assert not hits, f"{p.name} 写死了数据规模 {hits[:4]}，请改为 `data status` 取数"


# ══ 3. MCP 工具口径 ═══════════════════════════════════════════════

def _registry_names() -> list:
    """从源码解析 add_tool(...)，不依赖 mcp 包是否安装。"""
    src = (ROOT / "mcp_server.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    names = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "add_tool"):
            for kw in node.keywords:
                if kw.arg == "name" and isinstance(kw.value, ast.Constant):
                    names.append(kw.value.value)
    return names


def test_tool_count_equals_registry():
    src = (ROOT / "mcp_server.py").read_text(encoding="utf-8")
    declared = int(re.search(r"TOOL_COUNT\s*=\s*(\d+)", src).group(1))
    names = _registry_names()
    assert len(names) == declared == len(set(names)), \
        f"注册 {len(names)} 个 / 去重 {len(set(names))} 个 / TOOL_COUNT={declared}"


def _assert_current_tool_count(text: str, label: str) -> None:
    declared = int(re.search(r"TOOL_COUNT\s*=\s*(\d+)",
                             (ROOT / "mcp_server.py").read_text(encoding="utf-8")).group(1))
    flat = re.sub(r"[\s*（）()【】\[\]、，,。：:；;/\-—>｜|]", "", text).lower()
    nums = {int(a or b or c) for a, b, c in
            re.findall(r"(\d+)个?mcp工具|(\d+)个?工具|工具(?:共)?(\d+)个?", flat)}
    assert nums, f"{label} 未声明 MCP 工具数"
    assert nums == {declared}, f"{label} 说 {sorted(nums)}，实际注册 {declared}"


@pytest.mark.parametrize("label", ["SKILL.md", "README.md", "USER-GUIDE.md"])
def test_docs_advertise_current_tool_count(label):
    # 参数只能是文件名：把正文塞进 parametrize 会让 nodeid 长达 3 万字，
    # pytest 在 setup 阶段把它写进 PYTEST_CURRENT_TEST，Windows 直接 ValueError。
    text = BODY if label == "SKILL.md" else (ROOT / label).read_text(encoding="utf-8")
    _assert_current_tool_count(text, label)


def test_agent_prompt_advertises_current_tool_count():
    agents = _agents_dir()
    if agents is None:
        pytest.skip("技能包单独分发时没有 agents/ 人设副本")
    md = agents / "fund-advisor-pro.md"
    if not md.is_file():
        pytest.skip(f"没有 {md.name} 人设副本")
    _assert_current_tool_count(md.read_text(encoding="utf-8"), "agent 提示词")


STALE_DOC_TOKENS = (
    "4,358", "4358", "28,107", "28107", "327 条", "327 观点", "211 重仓", "211 只基金重仓",
    "73 个工具", "73 工具", "66 个工具", "2026-10-20", "2026 半年报", "报告期 2026-06-30",
    "v12.1 数据", "🆕v12.1",
)


@pytest.mark.parametrize("name", ["SKILL.md", "README.md", "USER-GUIDE.md",
                                  ".claude-plugin/plugin.json"])
def test_docs_free_of_superseded_claims(name):
    """上一版的规模数字/报告期/工具数是最容易被留下的假情报。"""
    text = (ROOT / name).read_text(encoding="utf-8")
    flat = re.sub(r"\s+", " ", text)
    hits = [t for t in STALE_DOC_TOKENS if t in flat or t.replace(" ", "") in flat.replace(" ", "")]
    assert not hits, f"{name} 还写着上一版的 {hits}"


@pytest.mark.parametrize("name", ["README.md", "USER-GUIDE.md"])
def test_docs_carry_current_dataset_counts(name):
    """面向人的文档也得带上当期规模，且与真实数据一致。"""
    text = (ROOT / name).read_text(encoding="utf-8").replace(" ", "")
    c = _actual_counts()
    for label, key in (("经理", "managers"), ("产品", "products"), ("公司", "companies"),
                       ("观点", "views"), ("新闻", "news")):
        assert f"{c[key]:,}" in text, f"{name} 里找不到 {label} 数 {c[key]:,}"
    assert str(c["holdings_funds"]) in text, f"{name} 缺重仓基金数 {c['holdings_funds']}"


def test_tool_catalog_matches_registry():
    cat = (ROOT / "references" / "tool_catalog.md").read_text(encoding="utf-8")
    listed = re.findall(r"^\| `([a-z0-9_]+)` \|", cat, re.M)
    names = _registry_names()
    assert sorted(set(listed)) == sorted(set(names)), \
        f"清单缺 {sorted(set(names) - set(listed))} / 多 {sorted(set(listed) - set(names))}"
    assert len(listed) == len(set(listed)), "tool_catalog.md 有重复条目"


# ══ 4. 版本链 ═════════════════════════════════════════════════════

def test_version_chain_includes_runtime_version():
    versions = {
        "SKILL.md": re.search(r"^version:\s*([\d.]+)", FM, re.M).group(1),
        "_meta.json": json.loads((ROOT / "_meta.json").read_text(encoding="utf-8"))["version"],
        ".skillhub.json": json.loads((ROOT / ".skillhub.json").read_text(encoding="utf-8"))["version"],
        ".claude-plugin/plugin.json": json.loads(
            (ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"],
        "pyproject.toml": re.search(r'version\s*=\s*"([\d.]+)"',
                                    (ROOT / "pyproject.toml").read_text(encoding="utf-8")).group(1),
        "skill_version()": skill_version(),
    }
    cb = _codebuddy_manifest()
    if cb is not None:
        versions[".codebuddy-plugin/plugin.json"] = json.loads(
            cb.read_text(encoding="utf-8"))["version"]
    assert len(set(versions.values())) == 1, f"版本链漂移: {versions}"


def test_no_frozen_report_period_in_live_code():
    """报告期只能来自数据 meta 或 report_period 推算，不许写死。"""
    banned = ("2026-06-30", "2026 半年报", "2026Q2\"", "2026Q2'")
    offenders = []
    for py in (ROOT / "scripts").rglob("*.py"):
        if "report_period" in py.name or "tests" in py.parts:
            continue
        for ln, line in enumerate(py.read_text(encoding="utf-8").splitlines(), 1):
            s = line.strip()
            if s.startswith("#") or "如 2026Q2" in s or "如 ['2026Q1'" in s:
                continue
            for b in banned:
                if b in s and "=" in s:
                    offenders.append(f"{py.relative_to(ROOT)}:{ln}: {s[:70]}")
    assert not offenders, "写死了报告期:\n" + "\n".join(offenders)


# ══ 5. 网络与数据权限声明 ════════════════════════════════════════

# 代码里出现但不构成出网目标的地址：安装提示文案、OOXML 命名空间常量
_NON_ENDPOINT_HOSTS = {"github.com", "schemas.openxmlformats.org"}


def _hosts_in_code() -> set:
    """扫全包代码，取出所有 http(s) 主机名（含 URL 常量、注释里的接口示例）"""
    hosts = set()
    files = list((ROOT / "scripts").rglob("*.py"))
    files += [ROOT / "mcp_server.py", ROOT / "fund_advisor" / "__main__.py"]
    for py in files:
        if not py.is_file():
            continue
        for m in re.finditer(r"https?://([A-Za-z0-9._-]+)", py.read_text(encoding="utf-8")):
            hosts.add(m.group(1).lower())
    return hosts


def _family(host: str) -> str:
    """主机名压到可注册域：www.csindex.com.cn → csindex.com.cn，qt.gtimg.cn → gtimg.cn"""
    parts = host.split(".")
    if any(host.endswith(s) for s in ("com.cn", "net.cn", "org.cn", "edu.cn", "gov.cn")):
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _families() -> set:
    out = set()
    for h in _hosts_in_code():
        if h in _NON_ENDPOINT_HOSTS:
            continue
        if not re.fullmatch(r"(?:[a-z0-9-]+\.)*[a-z]{2,6}", h):   # 排除 "..." 之类占位串
            continue
        if all(p.isdigit() for p in h.split(".")):      # 127.0.0.1 之类回环地址
            continue
        fam = _family(h)
        if fam.count(".") < 1 or not re.fullmatch(r"[a-z0-9.-]+", fam):
            continue
        out.add(fam)
    return out


def _section(name: str) -> str:
    text = (ROOT / name).read_text(encoding="utf-8")
    assert "## 网络与数据权限" in text, f"{name} 缺「网络与数据权限」章节"
    body = text.split("## 网络与数据权限", 1)[1]
    return body.split("\n## ", 1)[0]


@pytest.mark.parametrize("doc", ["SKILL.md", "README.md"])
def test_declared_network_scope_covers_code(doc):
    """声明不许漏：代码能出网的域名家族必须逐个出现在权限章节里。

    加新数据源而忘了写文档，安全审计就会把包判成"行为超出声明"。
    """
    section = _section(doc)
    missing = sorted(f for f in _families() if f not in section)
    assert not missing, f"{doc} 的出网声明漏了这些域名: {missing}"


def test_network_extraction_is_not_vacuous():
    """抽取本身要有效：只剩个位数说明正则或代码扫描断了，别放行了空集合。"""
    fam = _families()
    assert len(fam) >= 20, f"域名家族抽取异常: {sorted(fam)}"
    assert "eastmoney.com" in fam and "1234567.com.cn" in fam


def test_loopback_is_declared_as_local_only():
    """思源适配器指向本地端口，文档得说清那是回环而不是云端"""
    assert any(h.endswith(".local") or h.startswith("127.") for h in _hosts_in_code())
    for doc in ("SKILL.md", "README.md"):
        assert "127.0.0.1" in _section(doc), f"{doc} 未说明本地回环目标"
