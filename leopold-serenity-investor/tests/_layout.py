#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试路径解析：同时支持「源目录平铺」与「专家包下沉」两种布局。

为什么要单独一个模块：build_expert_package.py 把技能文件下沉到
``<pkg>/skills/<name>/``，而 ``agents/``、``.codebuddy-plugin/`` 留在包根。
测试若按 ``Path(__file__).parent.parent`` 一套路径通吃，交付副本里就会一半文件找不到——
解压验收也因此跑不起来。本模块向上逐级查找，两种布局都用同一份测试。

零依赖：仅标准库。
"""

from pathlib import Path

PACKAGE_NAME = "leopold-serenity-investor"
AGENT_FILE = f"{PACKAGE_NAME}.md"
AGENT_PATH = f"agents/{AGENT_FILE}"
PLUGIN_PATH = ".codebuddy-plugin/plugin.json"

_HERE = Path(__file__).resolve().parent


def _walk_up():
    """当前目录 → 各级父目录（技能根在上、包根也在上，一次都看到）。"""
    for parent in _HERE.parents:
        yield parent


def skill_dir() -> Path:
    """含 SKILL.md 的目录：平铺布局是仓库根，下沉布局是 skills/<name>/。"""
    for d in _walk_up():
        if (d / "SKILL.md").exists():
            return d
    raise FileNotFoundError("未找到含 SKILL.md 的目录（测试被移出包外了？）")


def package_root() -> Path:
    """含 .codebuddy-plugin/plugin.json 与 agents/ 的专家包根目录。

    平铺布局与 skill_dir() 同一个目录；下沉布局是其上两级。
    """
    for d in [skill_dir(), *_walk_up()]:
        if (d / PLUGIN_PATH).exists() or (d / "agents" / AGENT_FILE).exists():
            return d
    return skill_dir()


def dev_script(name: str) -> Path:
    """开发脚本一律与 SKILL.md 同级：分发副本不打包它们，调用方须先 .exists() 再决定 skip。"""
    return SKILL_DIR / name


SKILL_DIR = skill_dir()
PKG_ROOT = package_root()
REFS_DIR = SKILL_DIR / "references"
SCRIPTS_DIR = SKILL_DIR / "scripts"
TESTS_DIR = SKILL_DIR / "tests"

SKILL_MD = SKILL_DIR / "SKILL.md"
README_MD = SKILL_DIR / "README.md"
CHECKLIST_MD = SKILL_DIR / "DATA_REFRESH_CHECKLIST.md"
PYTEST_INI = SKILL_DIR / "pytest.ini"
AGENT_MD = PKG_ROOT / AGENT_PATH
PLUGIN_JSON = PKG_ROOT / PLUGIN_PATH
BUILD_PY = dev_script("build_expert_package.py")
STRUCTURE_PY = TESTS_DIR / "test_expert_structure.py"
GATE_PY = TESTS_DIR / "test_version_consistency.py"
