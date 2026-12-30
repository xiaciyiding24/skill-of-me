# -*- coding: utf-8 -*-
"""检索与相关性闸。

搜不到不等于素材不存在，相关性不够更不等于可以用——生成材料前这一关
必须挡住"主题无关但字数很多"的条目，否则课件里会出现答非所问的整段。
"""
from core import relevance, search, store
from support import article


def test_cjk_bigrams_make_short_queries_hit():
    toks = search.tokenize("党纪学习教育")
    assert "党纪" in toks and "纪律" in " ".join(search.tokenize("党的纪律建设"))


def test_tokenize_drops_stopwords_only_when_alone():
    assert "的" not in search.tokenize("党的建设要求")


def test_bm25_ranks_the_matching_doc_first(seeded):
    hits = store.search("党纪学习教育", limit=5)
    assert hits and "党纪" in hits[0][2]["title"]
    scores = [s for _, s, _ in hits]
    assert scores == sorted(scores, reverse=True)


def test_search_returns_brief_rows_not_tuples(seeded):
    rows = store.search("理论创新", limit=5)
    assert rows and all(isinstance(r, tuple) and len(r) == 3 for r in rows)
    iid, score, row = rows[0]
    assert iid and score > 0 and row["title"]


def test_unmatched_query_returns_nothing_instead_of_guessing(seeded):
    assert store.search("完全不在库里的主题词", limit=5) == []


def test_empty_query_is_not_a_crash(seeded):
    assert store.search("", limit=5) == []


def test_relevance_gate_rejects_off_topic_long_body():
    off = article(title="某地天气通知", content="今天天气不错，适合户外活动。" * 30)
    assert off["content_chars"] > 120
    passed, got, frag = relevance.ok("党纪学习教育", off)
    assert not passed, "长但无关的正文必须挡住"
    assert got < 4 and frag not in ("党纪学习教育",)


def test_relevance_gate_reports_the_matched_fragment():
    passed, got, frag = relevance.ok("党纪学习教育", article())
    assert passed and got >= 4 and frag in "党纪学习教育"


def test_relevance_gate_accepts_on_topic():
    assert relevance.ok("党纪学习教育", article())[0]


def test_longest_common_reports_length_and_phrase():
    assert relevance.longest_common("党纪学习教育", "高质量开展党纪学习教育") == (6, "党纪学习教育")


def test_rebuild_index_after_manual_edit(seeded):
    iid = seeded[0]["id"]
    store.save_item({**store.get_item(iid), "title": "重新生成的标题"}, quiet=True)
    store.rebuild_index()
    hits = store.search("重新生成", limit=5)
    assert hits and hits[0][0] == iid
