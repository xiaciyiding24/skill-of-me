# -*- coding: utf-8 -*-
"""v12.6 一致性闸回归：版本链/工具清单/元数据路径/数据计数任一漂移都要被抓到。"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
import sys  # noqa: E402
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import consistency_check  # noqa: E402

TEXT_FILES = [
    "SKILL.md", "README.md", "USER-GUIDE.md", "_meta.json", ".skillhub.json",
    "pyproject.toml", "mcp_server.py", "references/tool_catalog.md",
    "references/module_map.md", "references/database_schema.md",
    ".claude-plugin/plugin.json", ".codebuddy-plugin/plugin.json",
]
DATA_REPORTS = ["data/data_quality.json", "data/data_freshness.json", "data/update_meta.json"]


def _fixture_root(tmp_path: Path) -> Path:
    base = tmp_path / "skill"
    base.mkdir()
    for rel in TEXT_FILES + DATA_REPORTS:
        src, dst = ROOT / rel, base / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    meta = json.loads((base / "_meta.json").read_text(encoding="utf-8"))
    # 元数据引用的路径只需存在，内容由真实包提供；这里造空文件让路径闸可独立判定。
    extra = list(meta.get("modules", {}).values()) + list(meta.get("database", {}).values())
    quality = json.loads((base / "data" / "data_quality.json").read_text(encoding="utf-8"))
    extra += [f"data/{v.get('name', '')}" for v in quality.get("files", {}).values()]
    for rel in extra:
        if str(rel).endswith(".py") or str(rel).startswith("data/"):
            p = base / str(rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.touch(exist_ok=True)
    return base


def _failing(report, name):
    return [c for c in report["checks"] if c["name"] == name and not c["ok"]]


def test_shipped_tree_is_consistent():
    report = consistency_check.check(ROOT)
    assert report["ok"], json.dumps([c for c in report["checks"] if not c["ok"]],
                                     ensure_ascii=False, indent=2)
    assert report["passed"] == len(report["checks"])


def test_version_drift_is_detected(tmp_path):
    base = _fixture_root(tmp_path)
    path = base / "README.md"
    path.write_text(re.sub(r"^#\s+fund-advisor\s+v[\d.]+", "# fund-advisor v9.9.9",
                           path.read_text(encoding="utf-8"), count=1, flags=re.M),
                    encoding="utf-8")
    assert _failing(consistency_check.check(base), "版本链一致")


def test_stale_meta_welcome_is_detected(tmp_path):
    base = _fixture_root(tmp_path)
    path = base / "_meta.json"
    meta = json.loads(path.read_text(encoding="utf-8"))
    current = "v" + meta["version"].rsplit(".", 1)[0]
    assert current in meta["welcome"]  # 前置：正常树的 welcome 口径正确
    meta["welcome"] = meta["welcome"].replace(current, "v12.4")
    path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    assert _failing(consistency_check.check(base), "welcome 版本口径")


def test_stale_distribution_description_is_detected(tmp_path):
    """分发元数据 description 的首句版本落后于实现（v12.5 与 v12.7 并存的真实事故）。"""
    base = _fixture_root(tmp_path)
    path = base / ".skillhub.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    current = "v" + json.loads((base / "_meta.json").read_text(encoding="utf-8"))[
        "version"].rsplit(".", 1)[0]
    data["description"] = data["description"].replace(current, "v12.5", 1)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert _failing(consistency_check.check(base), "描述版本口径")


def test_stale_description_tool_count_is_detected(tmp_path):
    base = _fixture_root(tmp_path)
    total = len(consistency_check._registered_tools(base))
    path = base / ".skillhub.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["description"] = data["description"].replace(f"{total} 个 MCP 工具",
                                                      f"{total - 1} 个 MCP 工具")
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert _failing(consistency_check.check(base), "描述工具数口径")


def test_undocumented_module_is_detected(tmp_path):
    """新增模块忘了登记进 references/module_map.md 必须被抓到。"""
    base = _fixture_root(tmp_path)
    ghost = base / "scripts" / "analysis" / "ghost_module.py"
    ghost.parent.mkdir(parents=True, exist_ok=True)
    ghost.write_text("# 未登记的模块\n", encoding="utf-8")
    assert _failing(consistency_check.check(base), "模块文档覆盖")


def test_missing_guide_tool_is_detected(tmp_path):
    base = _fixture_root(tmp_path)
    path = base / "USER-GUIDE.md"
    text = path.read_text(encoding="utf-8")
    line = next(l for l in text.splitlines() if "`run_backtest`" in l)
    path.write_text(text.replace(line + "\n", ""), encoding="utf-8")
    assert _failing(consistency_check.check(base), "USER-GUIDE 工具表完整")


def test_data_count_drift_is_detected(tmp_path):
    base = _fixture_root(tmp_path)
    path = base / "data" / "data_quality.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    report["counts"]["products"] += 1
    path.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    result = consistency_check.check(base)
    assert _failing(result, "元数据与质量报告计数一致")
    assert _failing(result, "新鲜度报告计数一致")


def test_cli_strict_exit_code(tmp_path):
    base = _fixture_root(tmp_path)
    assert consistency_check.main(["--root", str(base), "--strict"]) == 0
    path = base / "data" / "data_quality.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    report["files"]["holdings"]["rows"] = 0
    path.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    assert consistency_check.main(["--root", str(base), "--strict"]) == 1
