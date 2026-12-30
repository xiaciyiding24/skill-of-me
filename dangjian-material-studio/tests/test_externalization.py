# -*- coding: utf-8 -*-
"""数据包外置：测试 knowledge / config / dom / build_package 的缺包降级行为。

这些用例必须不依赖真实的 knowledge/*.json 和 config/sites.json——通过
monkeypatch 重定向路径来模拟"包没导入"的场景。
"""
import json
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from core import dom, knowledge as K, util

ROOT = Path(__file__).resolve().parent.parent


# ================================================================ knowledge

def test_load_returns_empty_dict_when_file_is_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(K, "KNOWLEDGE_DIR", tmp_path)
    monkeypatch.setattr(K, "_CACHE", {})
    monkeypatch.setattr(K, "_MISSING", [])
    assert K.load("timeline") == {}
    assert "timeline" in K.missing()


def test_load_caches_empty_result(monkeypatch, tmp_path):
    monkeypatch.setattr(K, "KNOWLEDGE_DIR", tmp_path)
    monkeypatch.setattr(K, "_CACHE", {})
    monkeypatch.setattr(K, "_MISSING", [])
    K.load("congresses")
    K.load("congresses")
    assert K.missing().count("congresses") == 1, "不重复记录"


def test_reset_cache_clears_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(K, "KNOWLEDGE_DIR", tmp_path)
    monkeypatch.setattr(K, "_CACHE", {})
    monkeypatch.setattr(K, "_MISSING", [])
    K.load("terms")
    assert "terms" in K.missing()
    K.reset_cache()
    assert K.missing() == []


def test_available_reports_no_files_when_dir_is_empty(monkeypatch, tmp_path):
    monkeypatch.setattr(K, "KNOWLEDGE_DIR", tmp_path)
    assert all(v is False for v in K.available().values())


def test_stats_works_with_empty_knowledge(monkeypatch, tmp_path):
    monkeypatch.setattr(K, "KNOWLEDGE_DIR", tmp_path)
    monkeypatch.setattr(K, "_CACHE", {})
    monkeypatch.setattr(K, "_MISSING", [])
    st = K.stats()
    assert st["events"] == 0
    assert st["congresses"] == 0
    assert st["canonical_terms"] == 0


# ================================================================ terms gate inert

def test_terms_gate_passes_when_no_rules_loaded(monkeypatch, tmp_path):
    from core import terms
    monkeypatch.setattr(K, "KNOWLEDGE_DIR", tmp_path)
    monkeypatch.setattr(K, "_CACHE", {})
    monkeypatch.setattr(K, "_MISSING", [])
    terms.reset_cache()
    report = terms.check_text("随意写一段话，不会被拦。")
    assert report["clean"]
    assert report["errors"] == []


# ================================================================ dom clean_title fallback

def test_clean_title_strips_generic_columns_when_config_is_empty(monkeypatch, tmp_path):
    monkeypatch.setattr(util, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(util, "_CONFIG_MISSING", [])
    dom.reset_strip_cache()
    try:
        got = dom.clean_title("推动学习走深走实————要闻")
        assert got == "推动学习走深走实", "通用词「要闻」被剥掉"
        got2 = dom.clean_title("重大事项公示————头条——专题")
        assert got2 == "重大事项公示", "多个通用词依次剥掉"
    finally:
        dom.reset_strip_cache()


def test_clean_title_keeps_real_word_when_config_is_empty(monkeypatch, tmp_path):
    monkeypatch.setattr(util, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(util, "_CONFIG_MISSING", [])
    dom.reset_strip_cache()
    try:
        got = dom.clean_title("重要法规全文————某个网站")
        assert got == "重要法规全文————某个网站", "「某个网站」不在通用词列表，不剥"
    finally:
        dom.reset_strip_cache()


# ================================================================ build_package

def test_whitelist_excludes_tests_dir():
    from build_package import PKG_DIRS
    assert "tests" not in PKG_DIRS


def test_whitelist_excludes_pytest_ini():
    from build_package import ROOT_FILES
    assert "pytest.ini" not in ROOT_FILES


def test_whitelist_knowledge_only_has_readme():
    from build_package import PKG_DIRS
    assert PKG_DIRS["knowledge"] == ("README.md",)


def test_whitelist_config_only_has_local_kb():
    from build_package import PKG_DIRS
    assert PKG_DIRS["config"] == ("local_kb.json",)


def test_data_files_include_sites_json():
    from build_package import DATA_FILES
    assert "config/sites.json" in DATA_FILES
    assert any("knowledge/timeline.json" in d for d in DATA_FILES)


def test_collect_refuses_empty_knowledge_dir(monkeypatch, tmp_path):
    """knowledge/ 没有 README.md 时 collect 报错（每个 PKG_DIR 必须有文件）。"""
    from build_package import collect
    fake_root = tmp_path / "proj"
    fake_root.mkdir()
    (fake_root / "knowledge").mkdir()
    (fake_root / "core").mkdir()
    (fake_root / "generators").mkdir()
    (fake_root / "sources").mkdir()
    (fake_root / "config").mkdir()
    (fake_root / "references").mkdir()
    (fake_root / "scripts").mkdir()
    for f in ("SKILL.md", "cli.py", "mcp_server.py", "requirements.txt",
              "clean.py", "build_package.py"):
        (fake_root / f).write_text("x", encoding="utf-8")
    for d in ("core", "generators", "sources"):
        (fake_root / d / "dummy.py").write_text("x", encoding="utf-8")
    (fake_root / "config" / "local_kb.json").write_text("{}", encoding="utf-8")
    (fake_root / "references" / "dummy.md").write_text("x", encoding="utf-8")
    (fake_root / "scripts" / "smoke.py").write_text("x", encoding="utf-8")
    monkeypatch.setattr("build_package.ROOT", fake_root)
    with pytest.raises(SystemExit, match="README.md"):
        collect()


# ================================================================ outline pack fallback

def test_outline_builds_with_empty_knowledge(monkeypatch, seeded):
    """知识包缺失时 outline 仍能构建，sections 存在，from_pack 为 0。"""
    from generators import outline
    monkeypatch.setattr(K, "KNOWLEDGE_DIR", _nonexistent("none"))
    monkeypatch.setattr(K, "_CACHE", {})
    monkeypatch.setattr(K, "_MISSING", [])
    o = outline.build_outline("理论学习", with_videos=False, use_pack=True, max_items=3)
    assert "sections" in o
    assert o.get("from_pack", 0) == 0, "没有知识包，from_pack 应为 0"


# ================================================================ cli status

def test_cmd_status_includes_pack_field(seeded):
    from cli import run
    r = run("status", {})
    assert r.get("ok")
    assert "pack" in r
    assert "knowledge_files_missing" in r["pack"]
    assert "sites_config_missing" in r["pack"]
    assert isinstance(r["pack"]["ready"], bool)


# ================================================================ helpers

def _nonexistent(name):
    """给 monkeypatch 提供一个不存在的路径（确保 load() 落入 missing 分支）。"""
    import tempfile, os
    p = Path(tempfile.mkdtemp(prefix=f"ext-{name}-"))
    os.rmdir(p)
    return p