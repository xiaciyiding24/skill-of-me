# -*- coding: utf-8 -*-
"""一致性校验 (v12.8, 零依赖)。

发布/交付前的单一事实闸：把版本链、MCP 工具注册与文档清单、元数据模块路径、
数据计数与更新历史放在一起对账。任何一项漂移都会给出可定位的失败条目，
而不是等用户跑到一半才发现文档与代码说的不是一回事。

v12.7 起把"文档说了什么"也纳入对账，而不是只看版本字段：
- 描述口径：四个元数据 description 的首句版本与工具数必须与版本链/TOOL_COUNT 一致
  （v12.5/81 工具的描述曾与 12.6/86 的实现共存且不被发现）；
- 模块覆盖：``scripts/`` 下每个非 ``__init__`` 模块都要在 ``references/module_map.md``
  登记，新增模块忘了写文档会直接失败；
- 入口名真实（v12.8 第七路）：module_map「对外入口」列反引号标注的名字必须真实存在
  （MCP 注册工具 / 交付模块的 def-class / 模块名 / CLI 命令词），此前 12 处入口名
  漂移（工具改名、函数名写错）在"模块覆盖"闸下照常通过。

用法:
    python -m fund_advisor consistency            # 人类可读摘要
    python -m fund_advisor consistency --json      # 完整 JSON
    python -m fund_advisor consistency --strict    # 有失败时退出码 1
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True

_SCRIPTS = Path(__file__).resolve().parents[0]
_ROOT = _SCRIPTS.parent


def _read(root: Path, rel: str) -> str:
    path = root / rel
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def _load_json(root: Path, rel: str) -> Dict[str, Any]:
    text = _read(root, rel)
    if not text:
        return {}
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _version_sources(root: Path) -> Dict[str, str]:
    sources: Dict[str, str] = {}
    fm = _read(root, "SKILL.md")
    m = re.search(r"^version:\s*([\d.]+)", fm, re.M)
    if m:
        sources["SKILL.md"] = m.group(1)
    for rel in ("_meta.json", ".skillhub.json", ".claude-plugin/plugin.json",
                ".codebuddy-plugin/plugin.json"):
        value = _load_json(root, rel).get("version")
        if value:
            sources[rel] = str(value)
    for rel, pattern in (
        ("pyproject.toml", r'^version\s*=\s*"([\d.]+)"'),
        ("references/database_schema.md", r"^version:\s*([\d.]+)"),
        ("README.md", r"^#\s+fund-advisor\s+v([\d.]+)"),
        ("USER-GUIDE.md", r"^#\s+用户指南\s+v([\d.]+)"),
    ):
        m = re.search(pattern, _read(root, rel), re.M)
        if m:
            sources[rel] = m.group(1)
    return sources


def _norm(v: str) -> str:
    return v if v.count(".") == 2 else v + ".0"


def _description_sources(root: Path) -> Dict[str, str]:
    """四个分发元数据的 description（对外第一印象，容易停留在旧版本）。"""
    out: Dict[str, str] = {}
    for rel in ("_meta.json", ".skillhub.json", ".claude-plugin/plugin.json",
                ".codebuddy-plugin/plugin.json"):
        desc = _load_json(root, rel).get("description")
        if isinstance(desc, str) and desc.strip():
            out[rel] = desc
    return out


def _headline_version(desc: str) -> str:
    """描述首句"基金投资智能顾问 vX.Y"里的版本；找不到返回空串。"""
    m = re.search(r"基金投资智能顾问\s*v?(\d+\.\d+(?:\.\d+)?)", desc)
    return m.group(1) if m else ""


def _desc_tool_counts(desc: str) -> List[int]:
    return [int(n) for n in re.findall(r"(\d+)\s*个\s*MCP\s*工具", desc)]


def _module_inventory(root: Path) -> List[str]:
    """scripts/ 下所有交付模块（排除 __init__ 与测试）。"""
    scripts = root / "scripts"
    if not scripts.is_dir():
        return []
    return sorted({p.relative_to(root).as_posix() for p in scripts.rglob("*.py")
                   if p.name != "__init__.py"})


def _documented_modules(root: Path) -> set:
    """references/module_map.md 登记过的模块文件名。"""
    return set(re.findall(r"([A-Za-z0-9_]+\.py)", _read(root, "references/module_map.md")))


_PATH_WORDS = {"python", "scripts", "script", "analysis", "client_manager",
               "data_collection", "knowledge_base", "learning", "maintenance",
               "multi_source", "internal"}


def _module_symbol_index(root: Path) -> Dict[str, set]:
    """scripts/ 下每个交付模块的 def/class 名集合（ast 静态扫描，不导入代码）。"""
    import ast
    index: Dict[str, set] = {}
    scripts = root / "scripts"
    if not scripts.is_dir():
        return index
    for path in sorted(scripts.rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
        except SyntaxError:
            continue
        names = {n.name for n in ast.walk(tree)
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
        index[rel] = names
    return index


def _module_entry_audit(root: Path, inventory: Optional[set] = None) -> Dict[str, Any]:
    """module_map.md「对外入口」列反引号名字的真实性审计（v12.8 第七路）。

    ``inventory`` 传入 ``_module_inventory`` 的结果时只审计树上真实存在的模块——
    合成夹具树（测试）没有 ``scripts/`` 实体，交给「模块文档覆盖」去管。
    """
    text = _read(root, "references/module_map.md")
    rows = re.findall(r"^\|\s*`([A-Za-z0-9_/]+\.py)`\s*\|([^|]*)\|([^|]*)\|", text, re.M)
    if inventory is not None:
        rows = [r for r in rows if f"scripts/{r[0]}" in inventory]
    tools = set(_registered_tools(root))
    index = _module_symbol_index(root)
    all_syms: set = set()
    for names in index.values():
        all_syms |= names
    stems = {p.rsplit("/", 1)[-1][:-3] for p in index}
    cli_src = (_read(root, "__main__.py") + _read(root, "scripts/data_ops.py")
               + _read(root, "scripts/update_data.py"))
    bad: List[str] = []
    checked = 0
    for mod, _duty, entry in rows:
        for tok in re.findall(r"`([a-zA-Z_][a-zA-Z0-9_]*)`", entry):
            checked += 1
            if (tok in _PATH_WORDS or tok in tools or tok in all_syms or tok in stems
                    or re.search(rf"\b{re.escape(tok)}\b", cli_src)):
                continue
            bad.append(f"{mod}: {tok}")
    return {"checked": checked, "bad": bad}


def _registered_tools(root: Path) -> List[str]:
    """静态读取注册代码，避免为了数工具而要求安装 mcp 包。"""
    src = _read(root, "mcp_server.py")
    return re.findall(r"server\.add_tool\(\s*\w+,\s*name=[\"']([a-z0-9_]+)[\"']", src)


def _catalog_tools(root: Path) -> List[str]:
    cat = _read(root, "references/tool_catalog.md")
    return re.findall(r"^\|\s*`([a-z0-9_]+)`\s*\|", cat, re.M)


def _guide_tool_table(root: Path) -> List[str]:
    """USER-GUIDE 的 MCP 工具表（两节之间的表格行）。"""
    text = _read(root, "USER-GUIDE.md")
    m = re.search(r"^###\s+MCP\s+工具.*?$.*?(?=^###\s)", text, re.M | re.S)
    section = m.group(0) if m else ""
    names: List[str] = []
    for line in section.splitlines():
        if not line.strip().startswith("|"):
            continue
        for token in re.findall(r"`([a-z][a-z0-9_]+)`", line):
            if token not in names:
                names.append(token)
    return names


def check(root: Optional[Path] = None) -> Dict[str, Any]:
    """执行全部一致性检查，返回结构化报告（不抛异常）。"""
    base = Path(root) if root else _ROOT
    checks: List[Dict[str, Any]] = []

    def record(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    # 1. 版本链：所有对外声明必须只有一个值
    versions = _version_sources(base)
    uniq = sorted(set(versions.values()))
    record("版本链一致", len(uniq) == 1 and len(versions) >= 8,
           f"{versions}" if len(uniq) != 1 else f"v{uniq[0]}（{len(versions)} 处）")
    meta = _load_json(base, "_meta.json")
    welcome = str(meta.get("welcome", ""))
    state_note = str(meta.get("databaseStats", {}).get("dataStateNote", ""))
    current = uniq[0] if len(uniq) == 1 else ""
    if current:
        for label, text in (("welcome", welcome), ("dataStateNote", state_note)):
            def norm(v: str) -> str:
                return v if v.count(".") == 2 else v + ".0"
            stale = sorted({norm(v) for v in re.findall(r"v(\d+\.\d+(?:\.\d+)?)", text)
                            if norm(v) != current})
            record(f"{label} 版本口径", not stale,
                   f"残留 {stale}" if stale else f"v{current}")

    # 2. MCP 工具：注册代码、清单、用户指南、文档声明数对账
    tools = _registered_tools(base)
    pinned = re.search(r"TOOL_COUNT\s*=\s*(\d+)", _read(base, "mcp_server.py"))
    record("工具注册数唯一", len(tools) == len(set(tools)),
           f"注册 {len(tools)}，去重 {len(set(tools))}")
    if pinned:
        record("TOOL_COUNT 与注册一致", int(pinned.group(1)) == len(tools),
               f"TOOL_COUNT={pinned.group(1)}，实际注册 {len(tools)}")
    catalog = _catalog_tools(base)
    record("tool_catalog 与注册一致", sorted(catalog) == sorted(set(tools)),
           f"清单 {len(catalog)} / 注册 {len(tools)}；差集 "
           f"{sorted(set(tools) ^ set(catalog))}")
    guide = _guide_tool_table(base)
    record("USER-GUIDE 工具表完整", sorted(guide) == sorted(set(tools)),
           f"表内 {len(guide)} / 注册 {len(tools)}；缺 "
           f"{sorted(set(tools) - set(guide))}")
    for doc in ("SKILL.md", "README.md", "USER-GUIDE.md"):
        flat = re.sub(r"[\s*（）()【】\[\]、，,。：:；;/\-—>｜|]", "",
                      _read(base, doc)).lower()
        nums = {int(a or b or c) for a, b, c in re.findall(
            r"(\d+)个?mcp工具|(\d+)个?工具|工具(?:共)?(\d+)个?", flat)}
        record(f"{doc} 工具数声明", nums == {len(tools)},
               f"声明 {sorted(nums)} / 实际 {len(tools)}")

    # 2b. 描述口径：分发元数据的首句版本与工具数（v12.5/81 与 12.6/86 曾并存）
    descriptions = _description_sources(base)
    if current:
        stale_desc = {rel: _headline_version(desc) for rel, desc in descriptions.items()
                      if _norm(_headline_version(desc) or "0.0.0") != current}
        record("描述版本口径", not stale_desc,
               f"首句版本落后/缺失 {stale_desc}（应为 v{current}）" if stale_desc
               else f"v{current}（{len(descriptions)} 处）")
    if tools:
        bad_counts = {rel: counts for rel, counts in
                      ((rel, _desc_tool_counts(desc)) for rel, desc in descriptions.items())
                      if any(c != len(tools) for c in counts)}
        record("描述工具数口径", not bad_counts,
               f"声明与实际不符 {bad_counts}（实际 {len(tools)}）" if bad_counts
               else f"{len(tools)} 个工具（{len(descriptions)} 处）")

    # 3. 元数据引用的模块与数据文件必须真实存在
    modules = meta.get("modules", {})
    missing_modules = [str(p) for p in modules.values()
                       if str(p).endswith(".py") and not (base / str(p)).is_file()]
    record("_meta.modules 路径有效", not missing_modules, f"缺失 {missing_modules}")
    database = meta.get("database", {})
    missing_data = [str(p) for p in database.values()
                    if str(p).startswith("data/") and not (base / str(p)).is_file()]
    record("_meta.database 路径有效", not missing_data, f"缺失 {missing_data}")

    # 3b. 模块覆盖：交付的每个模块都要在 references/module_map.md 留一行
    inventory = _module_inventory(base)
    documented = _documented_modules(base)
    unlisted = [rel for rel in inventory if rel.rsplit("/", 1)[-1] not in documented]
    record("模块文档覆盖", not unlisted,
           f"未在 references/module_map.md 登记 {unlisted}" if unlisted
           else f"{len(inventory)} 个模块（索引 {len(documented)} 项）")

    # 3c. 模块文档入口名：反引号标注的名字必须真实存在（v12.8 第七路）
    entry_audit = _module_entry_audit(base, set(inventory))
    record("模块文档入口名", not entry_audit["bad"],
           f"入口名不存在 {entry_audit['bad']}" if entry_audit["bad"]
           else f"{entry_audit['checked']} 个入口名全部可对到工具/函数/模块/CLI")

    # 4. 数据计数：元数据 / 审计报告 / 新鲜度报告 / 更新历史对账
    quality = _load_json(base, "data/data_quality.json")
    q_counts = quality.get("counts", {})
    stats = meta.get("databaseStats", {})
    pairs = (("fundManagers", "managers"), ("fundCompanies", "companies"),
             ("fundProducts", "products"), ("managerViews", "views"),
             ("managerNews", "news"), ("holdingsFunds", "holdings_funds"))
    drift = [f"{a}={stats.get(a)} vs data_quality.{b}={q_counts.get(b)}"
             for a, b in pairs if stats.get(a) != q_counts.get(b)]
    record("元数据与质量报告计数一致", not drift, "; ".join(drift))
    q_files = quality.get("files", {})
    missing_files = [v.get("name") for v in q_files.values()
                     if not (base / "data" / str(v.get("name", ""))).is_file()]
    record("审计报告文件名为当前形态", not missing_files,
           f"不存在 {missing_files}（.gz 已退役）")
    hold_rows = q_files.get("holdings", {}).get("rows")
    record("审计报告持仓行数自洽", hold_rows == q_counts.get("holdings_rows"),
           f"files.holdings.rows={hold_rows} / counts.holdings_rows="
           f"{q_counts.get('holdings_rows')}")
    freshness = _load_json(base, "data/data_freshness.json").get("files", {})
    f_drift = [f"{k}={v.get('count')} vs {q_counts.get(k)}"
               for k, v in freshness.items()
               if k in q_counts and v.get("count") != q_counts.get(k)]
    record("新鲜度报告计数一致", not f_drift, "; ".join(f_drift))
    history = _load_json(base, "data/update_meta.json").get("history", [])
    last_results = history[-1].get("results", {}) if history else {}
    u_drift = []
    for key, qkey in (("products", "products"), ("managers", "managers"),
                      ("holdings", "holdings_funds")):
        if key in last_results and last_results[key] != q_counts.get(qkey):
            u_drift.append(f"update_meta.{key}={last_results[key]} vs {qkey}={q_counts.get(qkey)}")
    record("更新历史与交付计数一致", not u_drift, "; ".join(u_drift))

    passed = sum(1 for c in checks if c["ok"])
    return {
        "schema": "fund-advisor/consistency@1",
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "root": str(base),
        "ok": passed == len(checks),
        "passed": passed,
        "failed": len(checks) - passed,
        "checks": checks,
    }


def format_summary(report: Dict[str, Any]) -> str:
    lines = [f"一致性校验: {'通过' if report['ok'] else '失败'} "
             f"({report['passed']}/{report['passed'] + report['failed']})"]
    for item in report["checks"]:
        mark = "OK" if item["ok"] else "FAIL"
        detail = f" — {item['detail']}" if item["detail"] and not item["ok"] else ""
        lines.append(f"  [{mark}] {item['name']}{detail}")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="fund-advisor 发布前一致性校验")
    parser.add_argument("--root", default="", help="技能根目录，默认包根")
    parser.add_argument("--json", action="store_true", help="输出完整 JSON")
    parser.add_argument("--strict", action="store_true", help="有失败项时退出码 1")
    args = parser.parse_args(argv)
    report = check(Path(args.root) if args.root else None)
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json
          else format_summary(report))
    return 1 if args.strict and not report["ok"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
