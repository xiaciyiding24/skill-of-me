# -*- coding: utf-8 -*-
"""本地知识库接入：Obsidian / Dify / ima / 任意目录，以及跨库入库。

这一层的价值全在"诚实"上：没配置要说没配置，连不通要说连不通，
ima 没有上传 API 就只生成导入包——绝不能编一个接口出来假装存进去了。
"""
import json
import zipfile
from pathlib import Path

import pytest

from core import local_kb as L
from core import store
from core.util import DATA_DIR

BODY_FILLER = "深入学习党纪学习教育的重要内容，全面落实从严治党的具体要求。" * 12

NOTE = (
    "---\n"
    "title: 党纪学习教育笔记\n"
    "tags: [党建, 纪律]\n"
    "created: 2024-05-20\n"
    "aliases:\n"
    "  - 纪律学习\n"
    "  - 党纪笔记\n"
    "draft: false\n"
    "read_count: 3\n"
    "---\n"
    "\n# 为什么学\n\n"
    "开头这一段是导语，写得很套话，真正有用的内容在后面。\n"
    + BODY_FILLER + "\n"
    "\n## 怎么学\n\n"
    "坚持个人自学与集中学习相结合，紧扣政治纪律、组织纪律、廉洁纪律、\n"
    "群众纪律、工作纪律、生活纪律进行研讨。参见[[党史百年潮]]和[[二十大报告]]。\n"
    "\n#纪律建设\n"
)


# ------------------------------------------------------------------ 假响应/假抓取器
class _Resp:
    def __init__(self, payload, status=200):
        self._payload, self.status = payload, status
        self.headers = {}

    def text(self):
        return json.dumps(self._payload, ensure_ascii=False)

    def json(self):
        return self._payload


class _Fetcher:
    """只记录请求，绝不真联网。"""

    def __init__(self, responses=None):
        self.responses = responses or {}
        self.calls = []

    def _pick(self, url):
        for key, val in self.responses.items():
            if key in url:
                return val
        return _Resp({"data": [], "has_more": False})

    def get(self, url, headers=None, site=None, timeout=None):
        self.calls.append(("GET", url, headers))
        return self._pick(url)

    def post_json(self, url, payload, headers=None, site=None, timeout=None):
        self.calls.append(("POST", url, payload, headers))
        return self._pick(url)


# ------------------------------------------------------------------ 配置工厂
def cfg(vaults=(), folders=(), **over):
    c = {
        "obsidian": {"enabled": True, "vaults": list(vaults),
                     "exclude_folders": [".obsidian", ".trash"]},
        "dify": {"enabled": True, "top_k": 3},
        "ima": {"enabled": True, "import_dir": "data/ima_import"},
        "local_folders": {"enabled": True, "folders": list(folders),
                          "extensions": [".md", ".markdown", ".txt", ".docx", ".pdf"]},
    }
    c.update(over)
    return c


def ima_cfg(tmp_path, name="i"):
    return {**cfg(), "ima": {"enabled": True, "import_dir": str(tmp_path / name)}}


@pytest.fixture
def vault(tmp_path):
    d = tmp_path / "vault"
    (d / "党纪").mkdir(parents=True)
    (d / ".obsidian").mkdir()
    (d / "党纪" / "note.md").write_text(NOTE, encoding="utf-8")
    (d / ".obsidian" / "workspace.json").write_text("{}", encoding="utf-8")
    (d / ".obsidian" / "leak.md").write_text("# 不要读这个\n配置目录里的笔记\n", encoding="utf-8")
    return d


@pytest.fixture
def ob(vault):
    return L.ObsidianBackend(cfg(vaults=[str(vault)]))


# ------------------------------------------------------------------ 通用行结构
def test_make_row_is_the_one_shape_every_backend_returns():
    r = L.make_row("  标题  ", "正文", "obsidian", "a.md", score="3")
    assert set(r) == {"title", "text", "chars", "backend", "ref", "score", "meta"}
    assert r["title"] == "标题" and r["chars"] == 2 and r["score"] == 3.0
    assert r["meta"] == {}
    assert L.make_row("", "x", "folder", "y")["title"] == "(无标题)"


def test_relative_config_paths_stay_under_data():
    got = L._resolve_data_path("data/ima_import")
    assert got == (DATA_DIR / "ima_import").resolve(), "配置写相对路径时不许落到技能目录里去"
    assert L._resolve_data_path("D:/别处/包") == Path("D:/别处/包")


# ------------------------------------------------------------------ frontmatter
def test_frontmatter_three_shapes_and_raw():
    fm, body = L.parse_frontmatter(NOTE)
    assert fm["title"] == "党纪学习教育笔记"
    assert fm["tags"] == ["党建", "纪律"]
    assert fm["aliases"] == ["纪律学习", "党纪笔记"]
    assert fm["draft"] is False and fm["read_count"] == 3
    assert fm["_raw"], "解析不了的行要留在 _raw 里，不能静默丢弃"
    assert body.startswith("# 为什么学") and "---" not in body


def test_frontmatter_absent_returns_whole_text():
    fm, body = L.parse_frontmatter("普通段落，没有头")
    assert fm == {} and body == "普通段落，没有头"


def test_inline_tags_ignore_quote_blocks_and_pure_numbers():
    assert L._inline_tags("#党建 有效\n> 引用里的 #旧标签 不算\n#2024 数字不算标签\n") == ["党建"]


# ------------------------------------------------------------------ Obsidian
def test_obsidian_reads_structure_not_just_text(ob):
    notes = ob.list_notes()
    assert len(notes) == 1
    n = notes[0]
    assert n["rel"].replace("\\", "/") == "党纪/note.md"
    assert n["title"] == "党纪学习教育笔记" and n["created"] == "2024-05-20"
    assert set(n["tags"]) >= {"党建", "纪律", "纪律建设"}
    assert n["links"] == ["二十大报告", "党史百年潮"]
    assert n["headings"] == ["为什么学", "怎么学"]
    assert n["chars"] > 400
    assert n["frontmatter"]["draft"] is False and "_raw" not in n["frontmatter"]


def test_obsidian_skips_the_editors_hidden_folder(ob):
    assert ob.available() and ob.status()["ok"] and ob.status()["notes"] == 1
    assert not any("leak" in n["path"] for n in ob.list_notes()), ".obsidian 里的文件不该被当笔记读"


def test_obsidian_search_excerpts_around_the_hit_not_the_head(ob):
    rows = ob.search("生活纪律")
    assert len(rows) == 1
    text = rows[0]["text"]
    assert "生活纪律" in text, "长文开头是导语，摘要必须绕着命中词截"
    assert "开头这一段是导语" not in text
    assert rows[0]["ref"].replace("\\", "/").endswith("党纪/note.md")
    assert rows[0]["meta"]["tags"] and rows[0]["meta"]["chars"] > 0 and rows[0]["score"] > 0
    assert ob.search("这个词仓库里没有") == []


def test_obsidian_title_hit_outranks_body_hit(ob, vault):
    """两篇正文完全相同，只有标题命中——排序必须靠标题加权，否则没有依据。"""
    body = "# 摘抄\n\n纪律是管党治党的尺子。\n" * 4
    (vault / "纪律建设.md").write_text(body, encoding="utf-8")
    (vault / "另一篇.md").write_text(body, encoding="utf-8")
    rows = ob.search("纪律建设")
    assert [r["title"] for r in rows] == ["纪律建设", "党纪学习教育笔记"]
    assert rows[0]["score"] > rows[1]["score"]
    assert "另一篇" not in "".join(r["title"] for r in rows), "一个词都没命中的笔记不该出现在结果里"


def test_obsidian_read_accepts_rel_and_abs(ob, vault):
    fm, body, path = ob.read("党纪/note.md")
    assert fm["title"] == "党纪学习教育笔记" and Path(path) == vault / "党纪" / "note.md"
    assert "# 为什么学" in body and ob.full_text("党纪/note.md").startswith("# 为什么学")
    with pytest.raises(FileNotFoundError):
        ob.read("不存在.md")


def test_obsidian_tag_filter_and_moc(vault):
    (vault / "无标签.md").write_text("# 别的主题\n跟纪律无关\n", encoding="utf-8")
    ob = L.ObsidianBackend(cfg(vaults=[str(vault)]))
    assert len(ob.list_notes()) == 2 and len(ob.search("纪律", tag="党建")) == 1
    moc = ob.moc()
    assert moc.startswith("# 党建资料索引") and "## 党建（1 篇）" in moc
    assert "[[note|纪律学习]]" in moc, "有别名就用别名，这是 Obsidian 的写法"
    assert "[[无标签|无标签]]" in moc and "未分类" in moc


def test_obsidian_missing_or_disabled_is_reported_not_crashing(tmp_path):
    b = L.ObsidianBackend(cfg(vaults=[str(tmp_path / "没有这个目录")]))
    assert not b.available()
    assert "未配置仓库路径" in b.status()["reason"]
    assert b.search("党纪") == []
    off = L.ObsidianBackend({**cfg(), "obsidian": {"enabled": False, "vaults": []}})
    assert "禁用" in off.status()["reason"]


def test_obsidian_honours_env_vault_and_file_cap(monkeypatch, vault):
    monkeypatch.setenv("OBSIDIAN_VAULT", str(vault))
    assert L.ObsidianBackend(cfg()).vaults == [vault], "没写 vaults 时要回落到环境变量"
    monkeypatch.delenv("OBSIDIAN_VAULT")
    (vault / "第二篇.md").write_text("# 第二篇\n内容。\n", encoding="utf-8")
    assert len(L.ObsidianBackend(cfg(vaults=[str(vault)])).list_notes()) == 2
    capped = L.ObsidianBackend({**cfg(), "obsidian": {"enabled": True, "vaults": [str(vault)],
                                                      "max_files": 1}})
    assert len(capped.list_notes()) == 1, "文件数必须设上限，否则一个十万篇的仓库会把整份读进内存"


# ------------------------------------------------------------------ 任意本地目录
def _write_docx(path, text):
    """手搓一个最小 docx：_read_docx 只吃 word/document.xml，不需要 python-docx。"""
    xml = ('<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
           'wordprocessingml/2006/main"><w:body>'
           + "".join(f'<w:p><w:r><w:t>{line}</w:t></w:r></w:p>' for line in text.split("\n"))
           + "</w:body></w:document>")
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", xml)
        zf.writestr("[Content_Types].xml", "<Types/>")


def test_folder_backend_reads_md_txt_docx_and_keeps_date(tmp_path):
    f = tmp_path / "f"
    f.mkdir()
    (f / "a.txt").write_text("主题党月活动方案\n内容：组织党员观看教育片并研讨。\n", encoding="utf-8")
    (f / "b.md").write_text("---\ntitle: 支部工作计划\ndate: 2026-03-01\n---\n# 计划\n发展党员两名。\n",
                            encoding="utf-8")
    _write_docx(f / "c.docx", "入党誓词\n我志愿加入中国共产党。")
    (f / "ignore.xlsx").write_bytes(b"PK\x03\x04junk")
    b = L.FolderBackend(cfg(folders=[str(f)]))
    assert b.available() and b.status()["files"] == 3 and b.status()["unreadable"] == {}
    rows = b.search("入党誓词")
    assert rows and rows[0]["title"] == "c" and "我志愿加入中国共产党" in rows[0]["text"]
    plan = {r["title"]: r for r in b.search("支部")}["支部工作计划"]
    assert plan["meta"]["date"] == "2026-03-01", "本地文档也必须带得出日期"
    assert plan["meta"]["suffix"] == ".md"
    assert b.full_text(str(f / "b.md")).startswith("# 计划")


def test_folder_backend_falls_back_to_mtime_when_no_frontmatter(tmp_path):
    f = tmp_path / "mt"
    f.mkdir()
    (f / "旧方案.txt").write_text("纪律教育方案一份。\n", encoding="utf-8")
    row = L.FolderBackend(cfg(folders=[str(f)])).search("纪律")[0]
    assert len(row["meta"]["date"]) == 10, "没有 frontmatter 也要给出可核验的日期"


def test_folder_backend_reports_documents_it_cannot_parse(tmp_path, monkeypatch):
    f = tmp_path / "f2"
    f.mkdir()
    (f / "x.pdf").write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(L, "_has_reader", lambda ext: False)
    b = L.FolderBackend(cfg(folders=[str(f)]))
    st = b.status()
    assert st["ok"] and st["files"] == 0 and st["unreadable"] == {".pdf": 1}, \
        "缺解析器要如实报告，不能当成'这个目录没资料'"


def test_folder_backend_rejects_unknown_extension(tmp_path):
    b = L.FolderBackend(cfg(folders=[str(tmp_path)]))
    with pytest.raises(ValueError):
        b.read_file(tmp_path / "a.rar")


def test_folder_backend_gone_is_silent_degradation():
    b = L.FolderBackend(cfg(folders=["D:/不可能存在的目录啊"]))
    assert not b.available() and "未配置目录" in b.status()["reason"]
    assert b.search("党建") == []


# ------------------------------------------------------------------ Dify
def test_dify_without_credentials_names_the_missing_env_var():
    b = L.DifyBackend(cfg())
    assert not b.available()
    r = b.status()["reason"]
    assert "DIFY_BASE_URL" in r and "DIFY_API_KEY" in r and "环境变量" in r
    assert b.search("党建") == [], "没配密钥时检索要空手回来，不能抛异常打断整条流水线"


@pytest.fixture
def dify_ready(monkeypatch):
    monkeypatch.setenv("DIFY_BASE_URL", "https://api.dify.ai/v1")
    monkeypatch.setenv("DIFY_API_KEY", "dataset-secret-token")
    monkeypatch.delenv("DIFY_DATASET_IDS", raising=False)
    return monkeypatch


def test_dify_search_maps_records_and_never_leaks_the_key(dify_ready):
    body = {"data": [{"id": "ds-1", "name": "党建库"}], "has_more": False}
    ret = {"records": [{"score": 0.82,
                        "segment": {"content": "党纪学习教育要原原本本学。", "position": 1,
                                    "word_count": 16,
                                    "document": {"id": "doc-1", "name": "学习通知"}}}]}
    f = _Fetcher({"/retrieve": _Resp(ret), "/datasets?page": _Resp(body)})
    b = L.DifyBackend(cfg(), fetcher=f)
    st = b.status()
    assert st["ok"] and st["datasets"] == 1 and st["names"] == ["党建库"]
    assert "dataset-secret-token" not in json.dumps(st, ensure_ascii=False), "状态输出里不能漏出密钥"
    rows = b.search("党纪学习教育")
    assert len(rows) == 1 and rows[0]["score"] == pytest.approx(0.82)
    assert rows[0]["ref"] == "ds-1:doc-1" and rows[0]["backend"] == "dify"
    assert rows[0]["meta"]["document_id"] == "doc-1"
    assert rows[0]["meta"]["document_name"] == "学习通知", "retrieve 返回的是文档名，别当成库名"
    assert rows[0]["meta"]["dataset_id"] == "ds-1"
    posts = [c for c in f.calls if c[0] == "POST"]
    assert posts[0][1].endswith("/datasets/ds-1/retrieve")
    assert posts[0][2]["query"] == "党纪学习教育"
    assert posts[0][2]["retrieval_model"]["top_k"] == 3
    assert posts[0][3]["Authorization"] == "Bearer dataset-secret-token"
    assert b.full_text(rows[0]["ref"], rows[0]) == rows[0]["text"], "Dify 只有片段，别假装能取全文"


def test_dify_dataset_ids_env_short_circuits_the_list(dify_ready):
    dify_ready.setenv("DIFY_DATASET_IDS", "a1, b2 ")
    f = _Fetcher()
    assert [d["id"] for d in L.DifyBackend(cfg(), fetcher=f).datasets()] == ["a1", "b2"]
    assert not [c for c in f.calls if c[0] == "GET"], "指定了 id 就不必再列表，省一次请求"


def test_dify_configured_but_unreachable_says_so(dify_ready):
    """配了密钥但连不通：status 要报原因，检索把异常交给 Hub 记账，而不是吞掉。"""
    b = L.DifyBackend(cfg(), fetcher=_Fetcher({"/datasets?page": _Resp({"message": "forbidden"}, 403)}))
    st = b.status()
    assert not st["ok"] and "连不通" in st["reason"] and "403" in st["reason"]
    with pytest.raises(RuntimeError):
        b.search("党建")


def test_dify_retrieve_failure_is_dropped_but_others_survive(dify_ready):
    ret = {"records": [{"score": 0.5, "segment": {"content": "可用片段",
                                                  "document": {"id": "d", "name": "一篇"}}}]}
    f = _Fetcher({"/datasets?page": _Resp({"data": [{"id": "bad", "name": "坏"},
                                                    {"id": "good", "name": "好"}],
                                           "has_more": False}),
                   "bad/retrieve": _Resp({"message": "boom"}, 500),
                   "good/retrieve": _Resp(ret)})
    rows = L.DifyBackend(cfg(), fetcher=f).search("党建")
    assert [r["ref"] for r in rows] == ["good:d"], "一个库挂了不能把整次检索变成空结果"


# ------------------------------------------------------------------ ima
def test_ima_never_claims_an_upload_api(tmp_path, monkeypatch):
    monkeypatch.delenv("IMA_EXPORT_DIR", raising=False)
    b = L.ImaBackend(ima_cfg(tmp_path, "imp"))
    st = b.status()
    assert st["ok"] and st["mode"] == "manual-import-only"
    assert "未开放上传" in st["note"] and "手动导入" in st["note"]
    assert st["read_dir"] is None
    got = b.build_import_package([
        {"title": "党章学习", "content": "中国共产党章程全文。" * 10, "source": "共产党员网",
         "url": "https://www.12371.cn/x.shtml", "date": "2026-03-01"},
        {"title": "主题党日方案", "content": "每月一次，面向全体党员。" * 8},
    ], name="pytest-ima", note="供第九支部使用")
    assert got["count"] == 2 and len(got["files"]) == 3 and Path(got["zip"]).is_file()
    first = Path(got["files"][0]).read_text(encoding="utf-8")
    assert 'title: "党章学习"' in first and 'url: "https://www.12371.cn/x.shtml"' in first
    assert "> 原文：https" in first, "导入包里每篇都要带出处，否则进了 ima 就查不到源头"
    assert any("手动" in s for s in got["how_to_import"])
    assert "供第九支部使用" in Path(got["files"][-1]).read_text(encoding="utf-8")
    with zipfile.ZipFile(got["zip"]) as zf:
        assert len([n for n in zf.namelist() if n.endswith(".md")]) == 3


def test_ima_reads_only_an_exported_dir(tmp_path):
    exp = tmp_path / "export"
    exp.mkdir()
    (exp / "旧笔记.md").write_text("---\ntitle: 二十大精神\n---\n高质量发展是首要任务。\n",
                                  encoding="utf-8")
    assert L.ImaBackend(ima_cfg(tmp_path)).search("高质量发展") == []
    b = L.ImaBackend({**ima_cfg(tmp_path),
                      "ima": {"enabled": True, "import_dir": str(tmp_path / "i3"),
                              "read_dir": str(exp)}})
    assert b.status()["read_dir"] == str(exp)


def test_ima_export_env_dir_is_searchable(tmp_path, monkeypatch):
    exp = tmp_path / "export"
    exp.mkdir()
    (exp / "旧笔记.md").write_text("---\ntitle: 二十大精神\n---\n高质量发展是首要任务。\n",
                                  encoding="utf-8")
    monkeypatch.setenv("IMA_EXPORT_DIR", str(exp))
    b = L.ImaBackend(ima_cfg(tmp_path, "i4"))
    rows = b.search("高质量发展")
    assert rows and rows[0]["title"] == "二十大精神" and rows[0]["meta"]["source"] == "ima-export"
    assert b.full_text(rows[0]["ref"]).strip() == rows[0]["text"]
    assert b.search("查无此文") == []


# ------------------------------------------------------------------ Hub
@pytest.fixture
def hub_env(tmp_path, monkeypatch):
    for k in ("OBSIDIAN_VAULT", "IMA_EXPORT_DIR", "DIFY_BASE_URL", "DIFY_API_KEY",
              "DIFY_DATASET_IDS"):
        monkeypatch.delenv(k, raising=False)
    v = tmp_path / "vault"
    (v / "党纪").mkdir(parents=True)
    (v / "党纪" / "note.md").write_text(NOTE, encoding="utf-8")
    d = tmp_path / "docs"
    d.mkdir()
    (d / "同一篇.md").write_text(NOTE, encoding="utf-8")
    (d / "短信条.md").write_text("纪律要严。\n", encoding="utf-8")
    return cfg(vaults=[str(v)], folders=[str(d)])


def test_hub_reports_unconfigured_backends_separately(hub_env):
    h = L.Hub(hub_env)
    assert h.ready() == ["obsidian", "ima", "folder"], "Dify 没配密钥不该出现在可用列表里"
    dify = [s for s in h.status() if s["backend"] == "dify"][0]
    assert not dify["ok"] and "环境变量" in dify["reason"]


def test_hub_search_groups_by_backend_instead_of_mixing_scores(hub_env):
    res = L.hub(hub_env).search("纪律", limit=3)
    # dify 因没有密钥直接缺席；ima 虽"启用"但没有导出目录，会以空列表出现——这两种"没结果"含义不同
    assert set(res["by_backend"]) == {"obsidian", "ima", "folder"}, "未配置密钥的后端不该出现在结果里"
    assert res["by_backend"]["ima"] == []
    assert res["total"] == 3 and res["errors"] == [] and res["ready"] == ["obsidian", "ima", "folder"]
    assert all(r["backend"] == n for n, rows in res["by_backend"].items() for r in rows)
    assert res["at"].endswith("+08:00")
    flat = L.hub(hub_env).collect_for_topic("纪律", limit=3)
    assert {r["_backend"] for r in flat} == {"obsidian", "folder"}


def test_hub_search_captures_backend_exceptions(hub_env, monkeypatch):
    h = L.hub(hub_env)
    monkeypatch.setattr(h.backends["folder"], "search",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("磁盘掉了")))
    res = h.search("纪律")
    assert res["by_backend"]["folder"] == []
    assert res["errors"] == [{"backend": "folder", "error": "OSError: 磁盘掉了"}]
    assert res["by_backend"]["obsidian"], "一个后端炸了不能拖累其它后端"


def test_hub_only_knows_the_four_documented_backends(hub_env):
    h = L.hub(hub_env)
    assert sorted(h.backends) == ["dify", "folder", "ima", "obsidian"]
    with pytest.raises(ValueError):
        h.get("notion")


def test_ingest_stores_full_text_and_dedups_across_backends(hub_env):
    got = L.hub(hub_env).ingest_into_library(query="纪律", limit=10)
    assert got["ingested"] == 1, "同一篇笔记在 Obsidian 和资料目录里各命中一次，只能入库一份"
    item = store.get_item(got["ids"][0])
    assert item["source_id"] == "local" and item["kind"] == "local" and item["source_name"] == "本地·obsidian"
    assert item["content_chars"] > 400, "入库必须是全文，把 300 字摘要当整篇存会误导后面的课件"
    assert "生活纪律" in item["content"] and item["title"] == "党纪学习教育笔记"
    assert item["url"].startswith("local://obsidian/")
    assert item["published"] == "2024-05-20"
    reasons = [s["reason"] for s in got["skipped"]]
    assert any("指纹" in r for r in reasons) and any("内容仅" in r for r in reasons)


def test_ingested_local_items_join_scraped_ones_in_search(hub_env):
    from support import article
    store.save_item(article())
    store.rebuild_index()
    got = L.hub(hub_env).ingest_into_library(query="纪律", limit=10)
    hits = [iid for iid, _s, _r in store.search("党纪学习教育", limit=10)]
    assert got["ids"][0] in hits, "本地素材要能和党媒素材一起被检索——这是两者合流的落点"
