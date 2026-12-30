# -*- coding: utf-8 -*-
"""kb_sync 测试：Obsidian 生成 / ima 导入包 / Dify 干跑与 mock 同步（不触真实网络）。"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import kb_sync


@pytest.fixture(autouse=True)
def no_real_env(monkeypatch):
    monkeypatch.delenv("DIFY_BASE_URL", raising=False)
    monkeypatch.delenv("DIFY_API_KEY", raising=False)


def _min_refs(tmp_path, monkeypatch):
    ref = tmp_path / "references"
    ref.mkdir()
    (ref / "01-test.md").write_text("# 测试文件一\n\n内容A", encoding="utf-8")
    (ref / "02-safety.md").write_text("# 安全\n\n内容B", encoding="utf-8")
    (ref / "note.md").write_text("无编号不入库", encoding="utf-8")
    monkeypatch.setattr(kb_sync, "REF_DIR", ref)
    return ref


def test_obsidian_generates_frontmatter_and_index(tmp_path, monkeypatch):
    _min_refs(tmp_path, monkeypatch)
    vault = tmp_path / "vault"
    vault.mkdir()
    assert kb_sync.main(["obsidian", "--vault", str(vault)]) == 0
    kb = vault / kb_sync.KB_NAME
    text = (kb / "01-test.md").read_text(encoding="utf-8")
    assert text.startswith("---\n") and "tags:" in text and "孙思邈" in text
    assert "内容A" in text
    idx = (kb / "00_索引.md").read_text(encoding="utf-8")
    assert "[[01-test]]" in idx and "[[02-safety]]" in idx
    assert not (kb / "note.md").exists()


def test_obsidian_respects_local_modifications(tmp_path, monkeypatch):
    _min_refs(tmp_path, monkeypatch)
    vault = tmp_path / "vault"
    vault.mkdir()
    kb_sync.main(["obsidian", "--vault", str(vault)])
    target = vault / kb_sync.KB_NAME / "01-test.md"
    target.write_text("用户手写笔记", encoding="utf-8")
    kb_sync.main(["obsidian", "--vault", str(vault)])
    assert target.read_text(encoding="utf-8") == "用户手写笔记"   # 默认不覆盖
    kb_sync.main(["obsidian", "--vault", str(vault), "--force"])
    assert "tags:" in target.read_text(encoding="utf-8")          # force 才覆盖


def test_obsidian_missing_vault_fails(tmp_path):
    assert kb_sync.main(["obsidian", "--vault", str(tmp_path / "不存在")]) == 2


def test_ima_package(tmp_path, monkeypatch):
    _min_refs(tmp_path, monkeypatch)
    out = tmp_path / "ima包"
    assert kb_sync.main(["ima", "--out", str(out)]) == 0
    names = {p.name for p in out.iterdir()}
    assert {"01-test.md", "02-safety.md", "00_目录索引.md", "导入说明.md"} <= names
    guide = (out / "导入说明.md").read_text(encoding="utf-8")
    assert "暂无公开的文档上传 API" in guide


def test_dify_requires_env(monkeypatch, capfd):
    assert kb_sync.main(["dify"]) == 2
    assert "环境变量" in capfd.readouterr().err


def test_dify_dry_run_no_network(monkeypatch, capfd):
    monkeypatch.setenv("DIFY_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("DIFY_API_KEY", "dataset-fake")
    assert kb_sync.main(["dify", "--dry-run"]) == 0


def test_dify_upsert_with_mock(monkeypatch, tmp_path, capfd):
    _min_refs(tmp_path, monkeypatch)
    monkeypatch.setenv("DIFY_BASE_URL", "http://mock/v1")
    monkeypatch.setenv("DIFY_API_KEY", "dataset-fake")
    calls = []

    def fake_req(base, key, method, path, body=None, timeout=30):
        calls.append((method, path))
        if path.startswith("/datasets?"):
            return {"data": [], "has_more": False}
        if path == "/datasets":
            return {"id": "ds1"}
        if path.startswith("/datasets/ds1/document/create-by-text"):
            assert body["name"].endswith(".md") and "text" in body
            return {"result": "success"}
        raise AssertionError(f"unexpected {method} {path}")

    monkeypatch.setattr(kb_sync, "_dify_req", fake_req)
    assert kb_sync.main(["dify"]) == 0
    out = capfd.readouterr().out
    assert "新建 2" in out


def test_dify_update_existing_doc(monkeypatch, tmp_path, capfd):
    _min_refs(tmp_path, monkeypatch)
    monkeypatch.setenv("DIFY_BASE_URL", "http://mock/v1")
    monkeypatch.setenv("DIFY_API_KEY", "dataset-fake")

    def fake_req(base, key, method, path, body=None, timeout=30):
        if path.startswith("/datasets?"):
            return {"data": [{"id": "ds1", "name": kb_sync.KB_NAME}], "has_more": False}
        if path.startswith("/datasets/ds1/documents?"):
            return {"data": [{"name": "01-test.md", "id": "doc1"}], "has_more": False}
        if path == "/datasets/ds1/document/create-by-text":
            return {"result": "success"}
        if path == "/datasets/ds1/documents/doc1/index":
            assert "内容A" in body["data"]
            return {"result": "success"}
        raise AssertionError(f"unexpected {method} {path}")

    monkeypatch.setattr(kb_sync, "_dify_req", fake_req)
    assert kb_sync.main(["dify"]) == 0
    out = capfd.readouterr().out
    assert "更新 1" in out and "新建 1" in out
