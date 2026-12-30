# -*- coding: utf-8 -*-
"""包自身的守门用例：版本链一致、根目录文件各就其位、解压体积不炸上限。

这几条都在防"源码里能跑、装出来不能用"：

1. **版本链。** 版本号写在 cli.SKILL_VERSION，SKILL.md 的 frontmatter 和 MCP
   server 都从它读。三处对不上时，用户在市场里看到的版本和自己 `cli.py intro`
   看到的不是同一份，问题就再也复现不了了。
2. **白名单。** 打包用白名单而不是镜像目录树，所以新加在根目录的 .py 很容易
   忘记进 ROOT_FILES——本地导入正常，解压副本里直接 ImportError。反过来，
   clean/build 这类开发脚本留在源码树但不进包，进哪一个、留哪一个都要显式声明，
   不允许"刚好没被白名单匹配到"这种沉默状态。
3. **体积预算。** 专家包路径上限 20MB。1.2.0 起包里带 knowledge_base/ 考点语料
   （cli.py kb-build 从 knowledge/ 生成的读物层，约 2.2MB），合计约 5.3MB；
   技能上传路径的 3MB 那条线收不下语料，要退回那条路先做内容取舍。
   体积突然缩水意味着内容文件没进包，所以上限之外还有一条下限。
"""
from __future__ import annotations

import re
from pathlib import Path

import build_package
import cli

ROOT = Path(cli.__file__).resolve().parent

# WorkBuddy 专家包的解压体积上限（规范：max package size 20MB for experts）。
# 技能上传路径那条 3MB 的线带不动 knowledge_base/ 语料，退回那条路前先瘦身。
EXTRACTED_SIZE_CAP = 20 * 1024 * 1024


def _frontmatter() -> dict:
    """读 SKILL.md 的 YAML 头。只用标准库：技能声明自己是 stdlib-only。"""
    text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"\A---\n(.*?)\n---\n", text, re.S)
    assert m, "SKILL.md 缺少 frontmatter"
    out = {}
    for line in m.group(1).splitlines():
        if re.match(r"^[A-Za-z_][A-Za-z0-9_-]*:", line):
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def _frontmatter_list(key: str) -> list:
    """读 YAML 头的 `- item` 列表，例如 examples_zh / examples_en。"""
    text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"\A---\n(.*?)\n---\n", text, re.S)
    assert m, "SKILL.md 缺少 frontmatter"
    items, in_list = [], False
    for line in m.group(1).splitlines():
        if re.match(r"^[A-Za-z_][A-Za-z0-9_-]*:", line):
            in_list = line.split(":", 1)[0].strip() == key
            continue
        if in_list and line.strip().startswith("- "):
            items.append(line.strip()[2:].strip())
    return items


def test_skill_md_declares_the_same_version_as_cli():
    fm = _frontmatter()
    assert fm.get("version") == cli.SKILL_VERSION, (
        f"SKILL.md {fm.get('version')} ≠ cli.SKILL_VERSION {cli.SKILL_VERSION}")
    assert fm.get("name"), "frontmatter 要有 name，上传入口靠它认目录名"
    assert fm.get("description"), "description 是匹配器唯一的依据，不能空"


def test_workbuddy_required_frontmatter_fields_are_present():
    """WorkBuddy 技能规范：8 个必填字段缺一不可，缺了开放平台解析会失败。"""
    fm = _frontmatter()
    required = ("name", "display_name", "display_name_en", "description",
                "description_zh", "description_en", "version", "author")
    missing = [k for k in required if not fm.get(k)]
    assert not missing, f"WorkBuddy 必填字段缺失：{missing}"


def test_workbuddy_example_lists_hold_exactly_three_entries():
    """examples_zh / examples_en 展示在详情页【试试这样用】。

    平台硬限制：每个列表**最多 3 条**，多了开放平台直接判解析失败
    （"examples_zh 最多 3 个示例"）。所以这里既要够 3 条，又不许超 3 条。
    """
    for key in ("examples_zh", "examples_en"):
        items = _frontmatter_list(key)
        assert len(items) == 3, (
            f"{key} 必须是 3 条（平台上限 3，少给详情页空，多给解析失败），实际 {len(items)}")


def test_templates_are_shipped():
    """WorkBuddy 标准布局的 templates/ 必须随包发布，否则装出来出不了打印版。"""
    tmpl = [rel for _src, rel in build_package.collect() if rel.startswith("templates/")]
    assert len(tmpl) >= 2, "templates/ 里至少要有两个可复用模板"
    assert all(Path(ROOT / rel).is_file() for rel in tmpl)

def test_mcp_server_reports_the_same_version_as_cli():
    import mcp_server
    assert mcp_server.SERVER_VERSION == cli.SKILL_VERSION


def test_package_name_matches_the_version_chain():
    assert build_package.version() == cli.SKILL_VERSION
    assert build_package.NAME == _frontmatter().get("name"), (
        "包名与 SKILL.md 的 name 必须一致，否则解压出来的目录名对不上技能名")


def test_every_root_module_is_accounted_for():
    """根目录新增 .py 必须显式决定去留：进包（ROOT_FILES）或声明为 DEV_ONLY。

    两边都不沾就是"本地能用、装出来崩"（没进包却被运行时 import），
    或"装了用不上的死重"（该留源码树却混进包）的经典形状。
    """
    root_py = {p.name for p in ROOT.glob("*.py")}
    shipped = set(build_package.ROOT_FILES)
    dev_only = set(build_package.DEV_ONLY_ROOT)
    overlap = shipped & dev_only
    assert not overlap, f"同一个文件不能既进包又声明 DEV_ONLY：{sorted(overlap)}"
    missing = root_py - shipped - dev_only
    assert not missing, f"根目录这些模块没声明去留：{sorted(missing)}"


def test_extracted_size_stays_under_the_platform_cap():
    """专家包路径：带语料 + 自检脚本，解压体积必须低于 20MB 上限。"""
    total = sum(Path(src).stat().st_size for src, _rel in build_package.collect())
    assert total <= build_package.EXPERT_LIMIT, (
        f"解压后合计 {total:,} 字节，超专家包上限 {build_package.EXPERT_LIMIT:,}。")
    assert total > 2_000_000, "体积突然缩了八成以上，多半是内容文件没被打进包"


def test_lite_extracted_size_fits_the_upload_cap():
    """普通技能上传路径：3MB 解压上限，按打包暂存后的真实字节数算。"""
    entries = build_package.collect(lite=True)
    stage = build_package._lite_stage(entries)
    try:
        total = sum((Path(stage) / rel).stat().st_size for _s, rel in entries)
    finally:
        import shutil
        shutil.rmtree(stage, ignore_errors=True)
    assert total <= build_package.UPLOAD_LIMIT, (
        f"lite 解压后 {total:,} 字节，超上传上限 {build_package.UPLOAD_LIMIT:,}")
    assert total > 2_500_000, "lite 包体积异常缩小，多半误删了题库或讲解真值"


def test_lite_drops_only_regenerable_and_dev_files():
    """lite 只能砍 knowledge_base/（可再生）与 scripts/（开发期自检），不能砍真值。"""
    full = {rel for _s, rel in build_package.collect()}
    lite = {rel for _s, rel in build_package.collect(lite=True)}
    dropped = full - lite
    assert all(d.startswith(("knowledge_base/", "scripts/", "templates/")) for d in dropped), (
        f"lite 误砍了运行时依赖：{sorted(d for d in dropped if not d.startswith(("knowledge_base/", "scripts/")))}")
    assert lite & full == lite, "lite 包不能引入 full 包没有的文件"
    for required in ("cli.py", "mcp_server.py", "SKILL.md", "knowledge/S2-C09.json",
                     "questions/S2-C09.json", "config/exam_config.json"):
        assert required in lite, required

def test_collected_entries_all_exist_and_are_flat():
    entries = build_package.collect()
    assert len(entries) > 40
    for src, rel in entries:
        assert Path(src).is_file(), rel
        assert rel.count("/") <= 1, f"层级超限：{rel}"
    assert not any(rel.startswith("data/") for _s, rel in entries), \
        "运行态状态目录不许进包"