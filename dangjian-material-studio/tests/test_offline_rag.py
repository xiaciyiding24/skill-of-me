# -*- coding: utf-8 -*-
"""离线 RAG：解析、建库、检索、生成，以及 CLI/MCP 接线。

这一层的价值全在"诚实"上，跟 local_kb 一个路子：
- 检索不到就说检索不到，不许拿模型的知识补；
- 模型输出没有可核对的引注编号，就退回原文直出，不当答案收下；
- 本地模型连不上，链路要能降级而不是整条炸掉。

全程零网络：向量服务用假实现打桩，不碰任何 socket。
"""
import json

import pytest

import cli
import mcp_server
from core import offline_llm, offline_rag
from core import store
from core.util import DATA_DIR


@pytest.fixture(autouse=True)
def _no_llm_network(monkeypatch):
    """默认把本地模型链路打桩成"连不上"，避免用例误连真服务。"""
    def _boom(*a, **kw):
        raise offline_llm.LLMError("测试里不允许真连本地模型")
    monkeypatch.setattr(offline_llm, "chat", _boom)
    monkeypatch.setattr(offline_llm, "embeddings", _boom)
    monkeypatch.setattr(offline_llm, "list_models", _boom)


@pytest.fixture
def seeded_library():
    from support import three_rows
    rows = three_rows()
    store.save_items(rows)
    return rows


# ------------------------------------------------------------------ M1 文档解析
def test_parse_segments_reads_library_items(seeded_library):
    segs = offline_rag.parse_segments()
    assert segs, "素材库有内容时必须解析出段落"
    assert all(s["text"].strip() for s in segs)
    assert all(s["id"] and s["title"] for s in segs)
    # 每段都要能回指出处——这是"要点必须是原文摘录"的底座
    assert all(s["cite"] for s in segs)


def test_parse_segments_skips_thin_and_navigation_items():
    """导航页和空壳条目不能进证据池：它们进课件会变成"网站首页"。"""
    from support import article, NAV_BODY
    store.save_item(article(title="空壳条目", content="太短"))
    store.save_item(article(title="导航页", content=NAV_BODY,
                            url="http://www.qstheory.cn/nav.htm"))
    segs = offline_rag.parse_segments()
    texts = " ".join(s["text"] for s in segs)
    assert "共产党员网首页" not in texts


def test_split_text_overlaps_and_keeps_paragraphs():
    long_text = "\n".join(f"第{i}段内容，讲述党纪学习教育的具体要求与落实办法。" for i in range(40))
    chunks = offline_rag._split_text(long_text)
    assert len(chunks) > 1
    assert all(len(c) >= 20 for c in chunks)


# ------------------------------------------------------------------ M2 知识库构建
def test_build_index_writes_files_and_reports(seeded_library):
    idx = offline_rag.build_index(use_vectors=False)
    assert idx["chunk_count"] > 0
    assert offline_rag.INDEX_PATH.is_file()
    assert offline_rag.CHUNKS_PATH.is_file()
    st = offline_rag.index_status()
    assert st["ok"] is True
    assert st["chunk_count"] == idx["chunk_count"]


def test_build_index_survives_missing_embedding_service(seeded_library, monkeypatch):
    """向量服务不可用时建库不能失败——那台机器没起模型不代表检索不能用。"""
    def _boom(*a, **kw):
        raise offline_llm.LLMError("没有本地模型")
    monkeypatch.setattr(offline_llm, "embeddings", _boom)
    idx = offline_rag.build_index(use_vectors=True)
    assert idx["chunk_count"] > 0
    assert idx["with_vectors"] is False


def test_index_status_reports_missing_index_before_build():
    st = offline_rag.index_status()
    assert st["ok"] is False
    assert st["state"] == "missing"


# ------------------------------------------------------------------ M3 语义检索
def test_retrieve_finds_relevant_segment(seeded_library):
    offline_rag.build_index(use_vectors=False)
    hits = offline_rag.retrieve("党纪学习教育怎么开展")
    assert hits, "库里有党纪学习教育的素材，必须检索得到"
    top = hits[0]
    assert top["score"] > 0
    assert top["cite"]
    assert top["text"]


def test_retrieve_returns_empty_for_unknown_query(seeded_library):
    """查不到就是查不到：返回空列表，让上层如实说 gaps。"""
    offline_rag.build_index(use_vectors=False)
    hits = offline_rag.retrieve("量子纠缠与拓扑绝缘体")
    assert hits == []


def test_retrieve_without_index_returns_empty():
    assert offline_rag.retrieve("任何问题") == []


# ------------------------------------------------------------------ M4 问答生成
def test_answer_without_evidence_reports_gaps_and_never_calls_model(seeded_library):
    offline_rag.build_index(use_vectors=False)
    res = offline_rag.answer("量子纠缠与拓扑绝缘体")
    assert res["answered"] is False
    assert res["gaps"]
    assert res["text"] == ""
    assert res["llm"] == "skipped"


def test_answer_falls_back_to_verbatim_evidence_when_model_unavailable(seeded_library):
    """模型不可用不是致命错误：退回到原文直出，材料照样能用。"""
    offline_rag.build_index(use_vectors=False)
    res = offline_rag.answer("党纪学习教育怎么开展")
    assert res["answered"] is True
    assert res["llm"] == "unavailable"
    assert res["evidence"]
    assert res["citations"]
    # 退回态必须给的是原文，不是模型改写
    assert "党纪" in res["text"]


def test_answer_rejects_model_output_without_citations(seeded_library, monkeypatch):
    """模型编了一堆没有出处的句子——这种输出不能当答案收下。"""
    monkeypatch.setattr(offline_llm, "chat",
                        lambda *a, **kw: "党纪学习教育是加强党的纪律建设的重要举措，应当全面开展。")
    offline_rag.build_index(use_vectors=False)
    res = offline_rag.answer("党纪学习教育怎么开展")
    assert res["llm"] == "rejected"
    assert res["text"]
    assert res["citations"]


def test_answer_keeps_only_cited_lines(seeded_library, monkeypatch):
    """带合法编号的行留下，编号不存在的行丢掉。"""
    monkeypatch.setattr(
        offline_llm, "chat",
        lambda *a, **kw: "有出处的要点[1]。\n没有出处的一句编造。\n指向不存在段落的[99]。")
    offline_rag.build_index(use_vectors=False)
    res = offline_rag.answer("党纪学习教育怎么开展")
    assert res["llm"] == "ok"
    assert "[1]" in res["text"]
    assert "编造" not in res["text"]
    assert "[99]" not in res["text"]
    assert len(res["citations"]) == 1


def test_answer_citations_have_four_elements(seeded_library):
    """出处四要素：标题｜出处｜日期｜URL，缺项留空不编。"""
    offline_rag.build_index(use_vectors=False)
    res = offline_rag.answer("党纪学习教育怎么开展")
    for c in res["citations"]:
        assert "｜" in c


def test_status_reports_four_modules(seeded_library):
    st = offline_rag.status()
    for m in ("M1_parse", "M2_build", "M3_retrieve", "M4_generate"):
        assert m in st["modules"]
    assert st["offline"] is True


# ------------------------------------------------------------------ 本地模型客户端
def test_base_url_rejects_public_host(monkeypatch):
    """材料不该发到外部服务：公网地址直接拒绝。"""
    monkeypatch.setenv("DANGJIAN_LLM_BASE_URL", "http://api.example.com/v1")
    with pytest.raises(offline_llm.LLMError):
        offline_llm.base_url()


def test_base_url_accepts_loopback(monkeypatch):
    monkeypatch.setenv("DANGJIAN_LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    assert offline_llm.base_url() == "http://127.0.0.1:11434/v1"


def test_llm_can_be_disabled(monkeypatch):
    monkeypatch.setenv("DANGJIAN_LLM", "0")
    assert offline_llm.enabled() is False
    st = offline_llm.status()
    assert st["ok"] is False
    assert st["state"] == "disabled"


def test_timeout_reads_numeric_default(monkeypatch):
    """默认超时是数字，不能在 strip() 上炸——这类错误只有真调一次才暴露。"""
    monkeypatch.delenv("DANGJIAN_LLM_TIMEOUT", raising=False)
    assert offline_llm.timeout() == offline_llm.DEFAULT_TIMEOUT


def test_timeout_accepts_env_override(monkeypatch):
    monkeypatch.setenv("DANGJIAN_LLM_TIMEOUT", "300")
    assert offline_llm.timeout() == 300
    monkeypatch.setenv("DANGJIAN_LLM_TIMEOUT", "abc")
    assert offline_llm.timeout() == offline_llm.DEFAULT_TIMEOUT


def test_status_distinguishes_unreachable(monkeypatch):
    monkeypatch.setenv("DANGJIAN_LLM", "1")
    monkeypatch.setattr(offline_llm, "list_models", _raise("连不上"))
    st = offline_llm.status()
    assert st["state"] == "unreachable"
    assert st["reason"]


def _raise(msg):
    def _f(*a, **kw):
        raise offline_llm.LLMError(msg)
    return _f


# ------------------------------------------------------------------ CLI / MCP 接线
def test_cli_rag_actions(seeded_library):
    st = cli.run("rag", {"action": "status"})
    assert st["ok"] is True
    assert "modules" in st["rag"]

    built = cli.run("rag", {"action": "build", "no_vectors": True})
    assert built["ok"] is True
    assert built["built"] > 0

    hits = cli.run("rag", {"action": "search", "query": "党纪学习教育"})
    assert hits["ok"] is True
    assert hits["count"] > 0

    asked = cli.run("rag", {"action": "ask", "query": "党纪学习教育怎么开展", "no_llm": True})
    assert asked["ok"] is True
    assert asked["answered"] is True


def test_cli_rag_rejects_unknown_action():
    out = cli.run("rag", {"action": "nope"})
    assert out["ok"] is False
    assert "status|build|search|ask" in out["error"]


def test_cli_rag_ask_without_query_fails():
    out = cli.run("rag", {"action": "ask"})
    assert out["ok"] is False


def test_mcp_exposes_rag_tool():
    specs = mcp_server.tool_specs()
    assert any(s["name"] == "rag" for s in specs)


def test_cli_and_mcp_agree_on_rag_params():
    assert "rag" in cli.COMMANDS
    assert "rag" in mcp_server.PARAMS
    assert "rag" in mcp_server.USAGE
