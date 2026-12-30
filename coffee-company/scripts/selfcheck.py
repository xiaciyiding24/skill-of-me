#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""安装自检(selfcheck.py)· 一人农业公司 skill

检查项:
1. SKILL.md 版本与脚本版本一致(v4.1.0)
2. scripts/*.py 与 meeting 包可导入
3. 23 张 memory 表注册完整
4. 包内无二进制/缓存文件
5. memory 健康(缺失可自动补建;损坏判失败)
6. 从 skill 根目录真实启动会议 CLI(捕获 import 路径回归)

Usage:
  python selfcheck.py          # 文本报告,失败退出码 1
  python selfcheck.py --json   # 机器可读
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(_THIS_DIR))
sys.dont_write_bytecode = True

import config
import state

if str(config.BASE_DIR) not in sys.path:
    sys.path.insert(0, str(config.BASE_DIR))

EXPECTED_VERSION = "4.1.0"
FORBIDDEN_SUFFIXES = {
    ".pptx", ".ppt", ".docx", ".doc", ".pdf", ".zip", ".mp4", ".mov",
    ".eml", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".csv", ".pyc",
}
FORBIDDEN_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache"}


def check_version() -> dict:
    skill_md = config.BASE_DIR / "SKILL.md"
    if not skill_md.exists():
        return {"name": "version", "ok": False, "detail": "SKILL.md 缺失"}
    text = skill_md.read_text(encoding="utf-8")
    m = re.search(r"^version:\s*(\S+)\s*$", text, re.MULTILINE)
    found = m.group(1) if m else ""
    ok = found == EXPECTED_VERSION
    return {
        "name": "version",
        "ok": ok,
        "detail": f"SKILL.md={found or '缺失'} / expected={EXPECTED_VERSION}",
    }


def check_imports() -> dict:
    failed = []
    count = 0
    for fp in sorted(_THIS_DIR.glob("*.py")):
        if fp.name == "__init__.py":
            continue
        count += 1
        spec = importlib.util.spec_from_file_location(f"_selfcheck_{fp.stem}", fp)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        try:
            spec.loader.exec_module(mod)
        except Exception as exc:  # noqa: BLE001 - 自检需要收集任意导入错误
            sys.modules.pop(spec.name, None)
            failed.append(f"{fp.name}: {exc}")
    try:
        import meeting.cli  # noqa: F401
        count += 1
    except Exception as exc:  # noqa: BLE001
        failed.append(f"meeting/cli.py: {exc}")
    return {
        "name": "imports",
        "ok": not failed,
        "detail": f"{count - len(failed)}/{count} importable" + (f"; {failed}" if failed else ""),
    }


def _seed_tables() -> set[str]:
    fp = _THIS_DIR / "seed.py"
    spec = importlib.util.spec_from_file_location("_selfcheck_seed", fp)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return {name[:-5] if name.endswith(".json") else name for name in mod.DEFAULTS}


def check_tables() -> dict:
    try:
        seeded = _seed_tables()
    except Exception as exc:  # noqa: BLE001
        return {"name": "tables", "ok": False, "detail": f"seed.py 无法加载: {exc}"}
    registered = set(state.VALID_TABLES)
    missing = sorted(seeded - registered)
    extra = sorted(registered - seeded)
    ok = not missing and not extra and len(seeded) == 23
    detail = f"seed={len(seeded)} / state={len(registered)}"
    if missing:
        detail += f"; 未注册: {missing}"
    if extra:
        detail += f"; 多余: {extra}"
    return {"name": "tables", "ok": ok, "detail": detail}


def check_binaries() -> dict:
    found = []
    for fp in config.BASE_DIR.rglob("*"):
        if fp.is_dir():
            if fp.name in FORBIDDEN_DIRS:
                found.append(str(fp.relative_to(config.BASE_DIR)))
            continue
        if fp.suffix.lower() in FORBIDDEN_SUFFIXES:
            found.append(str(fp.relative_to(config.BASE_DIR)))
    return {
        "name": "binaries",
        "ok": not found,
        "detail": "clean" if not found else f"发现 {len(found)} 个: {found[:10]}",
    }


def check_memory() -> dict:
    status = state.check()
    corrupt = [t for t, s in status.items() if s == "corrupt"]
    missing = [t for t, s in status.items() if s == "missing"]
    detail = f"ok={len(status) - len(corrupt) - len(missing)} / missing={len(missing)} / corrupt={len(corrupt)}"
    if missing:
        detail += "; 可运行 `python scripts/seed.py` 补建"
    return {"name": "memory", "ok": not corrupt, "detail": detail}


def _import_with_clean_path(module_name: str, initial_path: list[str]):
    """在隔离的 sys.path / sys.modules 下导入模块,模拟真实命令行启动。"""
    import importlib

    saved_path = list(sys.path)
    names = [k for k in sys.modules if k == "meeting" or k.startswith("meeting.")
             or k in ("config", "state")]
    saved_modules = {k: sys.modules.pop(k) for k in names}
    try:
        sys.path[:] = initial_path
        return importlib.import_module(module_name)
    finally:
        sys.path[:] = saved_path
        for k in list(sys.modules):
            if k == "meeting" or k.startswith("meeting.") or k in ("config", "state"):
                sys.modules.pop(k, None)
        sys.modules.update(saved_modules)


def check_cli() -> dict:
    """模拟 `python -m meeting.cli` 与兼容入口,捕获 sys.path 回归。"""
    failed = []
    root = str(config.BASE_DIR)
    scripts = str(_THIS_DIR)
    try:
        cli = _import_with_clean_path("meeting.cli", [root])
        if not hasattr(cli, "main"):
            failed.append("meeting.cli: 缺少 main()")
    except Exception as exc:  # noqa: BLE001 - 自检需要收集任意启动错误
        failed.append(f"meeting.cli: {exc}")
    try:
        spec = importlib.util.spec_from_file_location(
            "_selfcheck_meeting_automation", _THIS_DIR / "meeting_automation.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        if not hasattr(mod.cli, "main"):
            failed.append("meeting_automation.py: 缺少 main()")
    except Exception as exc:  # noqa: BLE001
        failed.append(f"meeting_automation.py: {exc}")
    finally:
        sys.modules.pop("_selfcheck_meeting_automation", None)
    return {
        "name": "cli",
        "ok": not failed,
        "detail": f"{2 - len(failed)}/2 入口可启动" + (f"; {failed}" if failed else ""),
    }


def run_checks() -> list[dict]:
    return [check_version(), check_imports(), check_tables(), check_binaries(),
            check_memory(), check_cli()]


def main() -> int:
    parser = argparse.ArgumentParser(description="一人农业公司 skill 安装自检")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    results = run_checks()
    passed = all(r["ok"] for r in results)
    if args.json:
        print(json.dumps({"ok": passed, "version": EXPECTED_VERSION, "checks": results},
                         ensure_ascii=False, indent=2))
    else:
        print(f"🧪 一人农业公司 · 自检 v{EXPECTED_VERSION}")
        print("─" * 52)
        for r in results:
            mark = "✅" if r["ok"] else "❌"
            print(f"{mark} {r['name']:<10} {r['detail']}")
        print("─" * 52)
        print("✅ 全部通过" if passed else "❌ 存在失败项,请先修复再使用")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
