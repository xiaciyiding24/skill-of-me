# -*- coding: utf-8 -*-
"""跨文件一致性闸（v2.1.0，零依赖）。

把版本链、文档引用的脚本路径、插件清单路径、MCP 工具清单、CLI 参数、
数据规模声明与交付卫生放在一起对账。供 `--consistency` 与 `--selfcheck` 复用。

用法:
    python scripts/bazi_cli.py --consistency
    python scripts/bazi_cli.py --consistency --json
"""
from __future__ import annotations

import ast
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

_ROOT = Path(__file__).resolve().parent.parent

# 文档中承诺的数据规模（改数据时必须同步文档与这里）
EXPECTED = {
    "农历年数": 201,
    "节气条目": 4824,
    "城市数": 356,
    "调候条": 120,
    "历法扫描天数": 73473,
}

BINARY_EXTS = {".docx", ".xlsx", ".pptx", ".zip", ".rar", ".7z",
               ".db", ".sqlite", ".sqlite3", ".pkl", ".npy",
               ".png", ".jpg", ".jpeg", ".gif", ".pdf"}
BYCODE_EXTS = {".pyc", ".pyo"}
DOCS = ("README.md", "SKILL.md", "agents/bazi-master.md")


def _read(root: Path, rel: str) -> str:
    path = root / rel
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def _load_json(root: Path, rel: str) -> Dict[str, Any]:
    text = _read(root, rel)
    if not text:
        return {}
    try:
        value = __import__("json").loads(text)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _literal(root: Path, rel: str, name: str) -> Any:
    """静态取模块里的字面量，避免 import 业务模块。"""
    tree = ast.parse(_read(root, rel))
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id == name for t in targets):
                try:
                    return ast.literal_eval(node.value)
                except (ValueError, TypeError):
                    return None
    return None


def _version_sources(root: Path) -> Dict[str, str]:
    src: Dict[str, str] = {}
    m = re.search(r"^version:\s*[\"']?([\d.]+)", _read(root, "SKILL.md"), re.M)
    if m:
        src["SKILL.md"] = m.group(1)
    for rel in ("_meta.json", ".codebuddy-plugin/plugin.json"):
        v = _load_json(root, rel).get("version")
        if v:
            src[rel] = str(v)
    for rel, pat in (
        ("README.md", r"^#.*?\bv([\d.]+)"),
        ("bazi/__init__.py", r'__version__\s*=\s*["\']([\d.]+)'),
        ("agents/bazi-master.md", r'^version:\s*["\']?([\d.]+)'),
        ("references/design.md", r"版本\s*v([\d.]+)"),
    ):
        m = re.search(pat, _read(root, rel), re.M)
        if m:
            src[rel] = m.group(1)
    return src


def _mcp_tools(root: Path) -> List[str]:
    src = _read(root, "scripts/mcp_server.py")
    m = re.search(r"TOOLS\s*=\s*\[(.*?)\n\]", src, re.S)
    block = m.group(1) if m else ""
    return re.findall(r'["\']name["\']\s*:\s*["\']([a-z0-9_]+)["\']', block)


def _cli_args(root: Path) -> List[str]:
    return re.findall(r'add_argument\(\s*["\'](--[a-z][a-z0-9-]*)',
                      _read(root, "scripts/bazi_cli.py"))


# 其它入口脚本（install.py / bazi_voice.py）的参数，不算 bazi_cli.py 的参数
OTHER_SCRIPT_ARGS = {"--help", "--demo", "--demo-fuzzy", "--no-tts",
                     "--pack", "--target", "--list", "--dry-run", "--force"}


def _documented_cli_args(root: Path) -> List[str]:
    """扫描全部文档；反向对齐时剔除其它入口脚本的参数。"""
    found: set = set()
    for rel in DOCS:
        found.update(re.findall(r"--[a-z][a-z0-9-]*", _read(root, rel)))
    return sorted(found - OTHER_SCRIPT_ARGS)


def _session_new(path: Path) -> bool:
    start = float(os.environ.get("BAZI_SESSION_START", "0") or 0)
    try:
        return bool(start) and path.stat().st_mtime >= start - 1
    except OSError:
        return False


def check(root: Optional[Path] = None) -> Dict[str, Any]:
    base = Path(root) if root else _ROOT
    checks: List[Dict[str, Any]] = []

    def record(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    # 1) 版本链
    versions = _version_sources(base)
    uniq = sorted(set(versions.values()))
    record("版本链一致", len(uniq) == 1 and len(versions) >= 7,
           f"{versions}" if len(uniq) != 1 else f"v{uniq[0]}（{len(versions)} 处）")

    meta = _load_json(base, "_meta.json")
    verified = str(meta.get("data_verified", ""))
    readme = _read(base, "README.md")
    headers = "".join(_read(base, f"bazi/{n}.py")
                      for n in ("lunar_table", "solar_terms", "calendar_cn"))
    record("数据核验日期口径", bool(verified) and verified in readme and verified in headers,
           f"_meta.data_verified={verified or '缺失'}；README/数据头是否同步")

    # 2) 文档/清单引用路径
    claims: List[tuple] = []
    for rel in DOCS:
        for m in re.finditer(r"python\s+(?:<包根>/)?([A-Za-z0-9_./-]+\.py)",
                             _read(base, rel)):
            claims.append((rel, m.group(1)))
    missing = sorted({f"{doc}: {p}" for doc, p in claims
                      if not (base / p).is_file()})
    record("文档命令路径存在", not missing, f"失效引用 {missing}")

    plugin = _load_json(base, ".codebuddy-plugin/plugin.json")
    bad_plugin = [str(p) for key in ("agents", "skills")
                  for p in plugin.get(key, [])
                  if not (base / str(p)).exists()]
    record("插件清单路径有效", not bad_plugin, f"失效引用 {bad_plugin}")

    # 3) MCP 工具与 CLI 参数
    tools = _mcp_tools(base)
    record("MCP 工具注册唯一", len(tools) == len(set(tools)) and len(tools) >= 12,
           f"注册 {len(tools)}，去重 {len(set(tools))}")
    skill_text = _read(base, "SKILL.md")
    doc_tools = {t for t in tools
                 if f"`{t}`" in readme and f"`{t}`" in skill_text}
    counts = {int(n) for n in re.findall(r"(\d+)\s*个?[工mcp]*工具",
                                        re.sub(r"\s+", "", readme + _read(base, "SKILL.md")))}
    record("MCP 工具清单一致", len(doc_tools) == len(tools)
           and counts == {len(tools)},
           f"双文档齐全 {len(doc_tools)}/{len(tools)}；声明数 {sorted(counts)}")

    args = sorted(set(_cli_args(base)) - {"--help"})
    documented = _documented_cli_args(base)
    miss_args = sorted(set(args) - set(documented))
    extra_args = sorted(set(documented) - set(args))
    record("CLI 参数双向对齐", not miss_args and not extra_args,
           f"文档漏写 {miss_args}；文档多写 {extra_args}")

    # 4) 数据规模（静态读取字面量）
    cities = _literal(base, "bazi/cities.py", "CITIES")
    tiaohou = _literal(base, "bazi/analysis.py", "TIAO_HOU")
    lunar = _literal(base, "bazi/lunar_table.py", "LUNAR_YEARS")
    terms = _literal(base, "bazi/solar_terms.py", "TERMS")
    got = {
        "城市数": len(cities) if isinstance(cities, dict) else -1,
        "调候条": sum(len(v) for v in tiaohou.values()) if isinstance(tiaohou, dict) else -1,
        "农历年数": len(lunar) if isinstance(lunar, dict) else -1,
        "节气条目": sum(len(v) // 8 for v in terms.values()) if isinstance(terms, dict) else -1,
    }
    mismatch = [f"{k}={v}≠{EXPECTED[k]}" for k, v in got.items()
                if v != EXPECTED[k]]
    record("数据规模与声明吻合", not mismatch,
           "; ".join(mismatch) or f"{got}；扫描 {EXPECTED['历法扫描天数']:,} 天")
    gen = _read(base, "scripts/build_data.py")
    record("数据生成器注释口径", "每串192字符" in gen and "96字符" not in gen,
           "节气串为 24×MMDDHHmm=192 字符")

    # 5) 交付卫生（忽略本次 pytest 会话内新生成的缓存）
    bad: List[str] = []
    for p in base.rglob("*"):
        if not p.is_file() or _session_new(p):
            continue
        if p.suffix in BYCODE_EXTS or p.suffix in BINARY_EXTS:
            bad.append(str(p.relative_to(base)))
        elif not p.suffix and not p.name.startswith(".") and p.name not in ("LICENSE",):
            bad.append(str(p.relative_to(base)) + "（无扩展名）")
    for pat in ("__pycache__", ".pytest_cache"):
        for p in base.rglob(pat):
            if p.is_dir() and not _session_new(p):
                bad.append(str(p.relative_to(base)))
    record("交付卫生", not bad, f"违规文件 {sorted(set(bad))}")

    passed = sum(1 for c in checks if c["ok"])
    return {
        "schema": "bazi-master/consistency@1",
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
