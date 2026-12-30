# -*- coding: utf-8 -*-
"""包内本地知识库：语料生成、同步门禁、检索质量、CLI/MCP 入口。

这一层容易烂掉的方式有三种，测试各盯一种：

1. **语料过期。** knowledge_base/ 是 knowledge/ 的渲染物，改了真值不重跑
   kb-build，用户读到的就是过期讲解。`corpus_problems` 逐字节比对，这里
   断言源码树里的语料与真值一致——这条测试就是"改了 knowledge/ 必须重跑
   kb-build"的强制执行者。
2. **检索把人引错页。** 检索跑在真值记录上，命中要回指语料位置；经典术语
   （侧袋机制、杜邦分析法）的第一命中必须是对的那条考点。
3. **渲染器漏内容。** 同步门禁靠字节比对，渲染器自己漏一条考点它发现不了
   （生成的"错"和盘上的"错"一模一样），所以节数要独立数。
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from core import kbdocs, store
from core.model import Curriculum

ROOT = Path(store.PKG_ROOT)


# ---------------------------------------------------------------- 语料生成

def test_expected_files_cover_every_chapter_and_point(cur: Curriculum):
    exp = kbdocs.expected_files(cur)
    assert len(exp) == len(cur.chapters) + 2, "每章一个文件 + 索引 + README"
    for ch in cur.chapters.values():
        text = exp[f"{kbdocs.CORPUS_DIR}/{kbdocs.chapter_filename(ch)}"]
        for k in ch.knowledge_points:
            assert f"### {k.uid}　" in text, f"{k.uid} 没有落成独立小节"
        assert "needs-verify" in text and "官方不公布真题" in text


def test_corpus_in_source_tree_is_in_sync(cur: Curriculum):
    """改了 knowledge/ 不重跑 kb-build，这条就会红——这是刻意的。"""
    problems = kbdocs.corpus_problems(cur)
    assert not problems, "knowledge_base/ 与真值不同步，跑 py -3.14 cli.py kb-build：" \
                         + "；".join(problems[:3])


def test_generation_is_deterministic(cur: Curriculum):
    """两次渲染必须逐字节相同：语料里不许有时间戳之类的随机源。"""
    a = kbdocs.expected_files(cur)
    b = kbdocs.expected_files(cur)
    assert a.keys() == b.keys()
    for k in a:
        assert a[k] == b[k], f"{k} 两次渲染结果不一致"


def test_write_corpus_creates_repairs_and_sweeps_orphans(cur: Curriculum, tmp_path: Path):
    r = kbdocs.write_corpus(cur, root=tmp_path)
    assert r["files"] == 37 and (tmp_path / kbdocs.CORPUS_DIR).is_dir()

    target = next(p for p in (tmp_path / kbdocs.CORPUS_DIR).glob("S2-C*.md"))
    target.write_text(target.read_text(encoding="utf-8") + "\n<!-- 手改 -->\n", encoding="utf-8")
    stray = tmp_path / kbdocs.CORPUS_DIR / "S9-C99_孤儿文件.md"
    stray.write_text("孤儿", encoding="utf-8")

    problems = kbdocs.corpus_problems(cur, root=tmp_path)
    assert any("真值不一致" in p for p in problems), "篡改没被抓到"
    assert any("不在生成清单里" in p for p in problems), "孤儿文件没被抓到"

    r2 = kbdocs.write_corpus(cur, root=tmp_path)
    assert r2["created"] == 1, "只该重写被篡改的那一个文件"
    assert not stray.exists(), "孤儿文件该被清理"
    assert kbdocs.corpus_problems(cur, root=tmp_path) == []


def test_index_lists_every_uid(cur: Curriculum):
    idx = kbdocs.index_text(cur)
    missing = [k.uid for k in cur.all_kps() if f"`{k.uid}`" not in idx]
    assert not missing, f"索引漏了 {len(missing)} 条：{missing[:5]}"


# ---------------------------------------------------------------- 渲染防线

def test_heading_injection_is_neutralized(cur: Curriculum):
    """往讲解里粘一段带 markdown 标题的文本，不许冒充语料的层级。"""
    kp = cur.kp_index()["S2-15.1.c"]
    poisoned = replace(kp, explanation=kp.explanation + "\n## 伪造的二级标题\n正文")
    out = kbdocs.kp_section(cur, poisoned)
    assert "\n## 伪造的二级标题" not in out, "内容里的行首 # 没被转义"
    assert "\\## 伪造的二级标题" in out


def test_table_cells_escape_pipes(cur: Curriculum):
    kp = cur.kp_index()["S2-15.1.c"]
    poisoned = replace(kp, numbers=[{"item": "费率|上限", "value": "1.5%\n分两档"}])
    out = kbdocs.kp_section(cur, poisoned)
    assert "| 费率\\|上限 | 1.5%<br>分两档 |" in out


# ---------------------------------------------------------------- 检索

def test_search_hits_the_right_point_for_classic_terms(cur: Curriculum):
    cases = [("侧袋机制", "S2", "S2-15.1.c"),
             ("杜邦分析法", None, "S2-3.2.c"),
             ("私募基金备案", "S1", "S1-5.3.b")]
    for q, subj, want in cases:
        r = kbdocs.search(q, subject=subj, top=5, cur=cur)
        top = r["hits"][0]["uid"] if r["hits"] else None
        assert top == want, f"检索「{q}」首位命中 {top}，期望 {want}"


def test_search_exact_uid_and_tolerant_lookup(cur: Curriculum):
    r = kbdocs.search("S1-4.5.c", top=3, cur=cur)
    assert r["hits"] and r["hits"][0]["uid"] == "S1-4.5.c"
    assert kbdocs.find_uid(" s2-15.1.A ", cur) == "S2-15.1.a"


def test_search_filters_and_shape(cur: Curriculum):
    r = kbdocs.search("估值", subject="S2", level="掌握", top=5, cur=cur)
    assert r["scanned"] == len(cur.all_kps())
    for h in r["hits"]:
        assert h["subject"] == "S2" and h["level"] == "掌握"
        assert h["file"].startswith(kbdocs.CORPUS_DIR + "/") and h["anchor"].startswith("### ")
        assert "needs-verify" == h["confidence"]


def test_search_rejects_bad_input(cur: Curriculum):
    with pytest.raises(kbdocs.KbError):
        kbdocs.search("   ", cur=cur)
    with pytest.raises(kbdocs.KbError):
        kbdocs.search("估值", subject="S9", cur=cur)
    with pytest.raises(kbdocs.KbError):
        kbdocs.search("估值", chapter="S2-C99", cur=cur)
    with pytest.raises(kbdocs.KbError):
        kbdocs.search("估值", level="精通", cur=cur)


def test_point_text_returns_full_section(cur: Curriculum):
    pt = kbdocs.point_text("S2-15.1.c", cur=cur)
    assert pt["file"].startswith(kbdocs.CORPUS_DIR + "/")
    assert "### S2-15.1.c　" in pt["markdown"]
    assert pt["questions"] == len(cur.questions_of(kp_uid="S2-15.1.c"))
    with pytest.raises(kbdocs.KbError):
        kbdocs.point_text("S2-99.9.z", cur=cur)


# ---------------------------------------------------------------- CLI 与 MCP 入口

def test_cli_parser_registers_kb_commands():
    import cli
    ap = cli.build_parser()
    ns = ap.parse_args(["kb-search", "侧袋机制", "--subject", "S2", "--top", "3"])
    assert ns.cmd == "kb-search" and ns.subject == "S2" and ns.top == 3
    ns = ap.parse_args(["kb-read", "S2-15.1.c"])
    assert ns.uid == "S2-15.1.c"
    ns = ap.parse_args(["kb-build", "--check"])
    assert ns.check is True


def test_cli_kb_search_and_read(cur: Curriculum):
    import cli
    r = cli.do_kb_search("侧袋机制", subject="S2", top=3)
    assert r["ok"] and r["data"]["hits"][0]["uid"] == "S2-15.1.c"
    assert any("读它" in ln for ln in r["lines"])
    r2 = cli.do_kb_read("S2-15.1.c")
    assert r2["ok"] and "### S2-15.1.c" in "\n".join(r2["lines"])
    bad = cli.do_kb_read("不存在")
    assert not bad["ok"]
    empty = cli.do_kb_search("")
    assert not empty["ok"] and "示例" in "".join(empty["lines"])


def test_cli_kb_build_check_is_read_only(cur: Curriculum):
    import cli
    before = {p.name: p.stat().st_mtime_ns
              for p in (ROOT / kbdocs.CORPUS_DIR).glob("*.md")}
    r = cli.do_kb_build(check=True)
    assert r["ok"], r["lines"][:3]
    after = {p.name: p.stat().st_mtime_ns
             for p in (ROOT / kbdocs.CORPUS_DIR).glob("*.md")}
    assert before == after, "--check 不许写盘"


def test_cli_content_reports_corpus_status(cur: Curriculum):
    import cli
    r = cli.do_content()
    assert r["ok"]
    assert r["data"].get("corpus_ok") is True


def test_mcp_tools_cover_kb_search_and_read(cur: Curriculum):
    import mcp_server
    names = {t["name"] for t in mcp_server.TOOLS}
    assert {"exam_kb_search", "exam_kb_read"} <= names
    r = mcp_server._call("exam_kb_search", {"query": "侧袋机制", "subject": "S2", "top": 3})
    assert r["ok"] and r["data"]["hits"][0]["uid"] == "S2-15.1.c"
    r2 = mcp_server._call("exam_kb_read", {"uid": "S2-15.1.c"})
    assert r2["ok"] and "侧袋机制" in r2["data"]["markdown"]
