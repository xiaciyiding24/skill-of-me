"""检索脚本测试。运行：python tests/test_kb_search.py"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kb_search as kb  # noqa: E402

KB = os.path.join(ROOT, "scripts", "kb_search.py")
ITEMS = kb.load_items()


def test_get_item():
    it = kb.get_item("2.1", ITEMS)
    assert it and "戒烟" in it["title"]
    assert it["evidence"] == "A"
    assert kb.get_item("99.99", ITEMS) is None
    assert kb.get_item("bad", ITEMS) is None


def test_get_item_tuple():
    it = kb.get_item((8, 17), ITEMS)
    assert it and it["chapter"] == 8 and it["item"] == 17


def test_search_finds_helmet():
    res = kb.search("头盔", ITEMS)
    assert res and res[0]["ref"] == "1.2"


def test_search_multi_term():
    res = kb.search("戒烟 成功率", ITEMS)
    assert any("戒烟" in r["title"] for r in res)


def test_search_empty():
    assert kb.search("   ", ITEMS) == []
    # 纯标点切不出任何检索词
    assert kb.search("，。、", ITEMS) == []


def test_filter_evidence_a():
    res = kb.filter_items(ITEMS, evidence="A", limit=1000)
    assert len(res) == 438
    assert all(r["evidence"] == "A" for r in res)


def test_filter_ratio_extreme():
    res = kb.filter_items(ITEMS, ratio="极高", limit=1000)
    assert len(res) == 114
    assert all(r["ratio"] == "极高" for r in res)


def test_filter_lens_and_chapter():
    res = kb.filter_items(ITEMS, lens="自由", chapter=9, limit=100)
    assert res and all(r["chapter"] == 9 and r["label"]["口径"] == "自由" for r in res)


def test_filter_cost_free():
    res = kb.filter_items(ITEMS, money="0", time="少", will="否", limit=1000)
    assert res and all(r["label"]["钱"] == "0" for r in res)


def test_chapters_count():
    chs = kb.list_chapters(ITEMS)
    assert len(chs) == 34
    assert sum(c["count"] for c in chs) == 675


def test_stats():
    s = kb.stats(ITEMS)
    assert s["total"] == 675 and s["chapters"] == 34


def test_tokenize_cjk_bigram():
    phrases, tokens = kb._tokenize("被裁员补偿")
    assert phrases == ["被裁员补偿"]
    assert tokens == ["被裁", "裁员", "员补", "补偿"]


def test_tokenize_mixed_and_ascii():
    phrases, tokens = kb._tokenize("打 HPV 疫苗")
    assert "hpv" in tokens
    assert "疫苗" in tokens


def test_tokenize_single_cjk_kept():
    _, tokens = kb._tokenize("癌")
    assert tokens == ["癌"]


def test_search_recall_without_exact_phrase():
    # 整词「被裁员补偿」在正文里并不连续出现，靠 2-gram 也要召回
    res = kb.search("被裁员补偿", ITEMS)
    assert res, "被裁员补偿 无召回"
    assert any(r["chapter"] == 19 for r in res), "应召回第 19 节离职补偿条目"
    res = kb.search("租房押金", ITEMS)
    assert res and any(r["chapter"] == 15 for r in res), "应召回第 15 节租房押金条目"


def test_search_title_beats_body():
    # 标题含「押金」的 15.1 应排在只在正文提到押金的条目之前
    res = kb.search("押金", ITEMS)
    assert res[0]["ref"] == "15.1"


def test_search_relevant_first_sudden_death():
    # 「猝死」应召回真正写婴儿猝死的条目，且排在最前
    res = kb.search("猝死", ITEMS)
    assert res
    assert res[0]["ref"] in ("27.4", "20.1")


def test_search_phrase_boost():
    # 整词「替人担保」命中标题的 8.18 应排第一
    res = kb.search("替人担保", ITEMS)
    assert res[0]["ref"] == "8.18"


def test_search_rare_term_beats_common_term():
    """「通勤两小时」里"小时"到处都有，"通勤"才稀有权重高，4.18 应压过午睡条目。"""
    res = kb.search("通勤两小时", ITEMS, limit=5)
    assert res[0]["ref"] == "4.18", [(x["ref"], round(x["_score"])) for x in res]


def test_search_ubiquitous_bigram_does_not_lead():
    """「老人摔倒 要不要扶」里"要不要"是高噪声词（34 条都有），
    真正命中的 13.2 要明显高于只靠常见词撑起来的条目。"""
    res = kb.search("老人摔倒 要不要扶", ITEMS, limit=5)
    assert res[0]["ref"] == "13.2"
    top = res[0]["_score"]
    assert all(x["_score"] < top for x in res[1:])


def test_idf_weights_are_normalized():
    hays = [kb._hay(it) for it in ITEMS]
    w = kb._idf(["通勤", "要不要", "zzz不存在"], hays)
    assert w["zzz不存在"] > w["要不要"]
    assert w["通勤"] > w["要不要"], "稀有词权重必须高于满_corpus 的常见词"
    assert 0 < w["通勤"] <= 1.5


def test_check_filters_accepts_domains():
    norm, bad = kb.check_filters(ITEMS, evidence="a", ratio="极高", money="0",
                                 time="少", will="否", chapter=8)
    assert not bad, bad
    assert norm == {"evidence": "A", "ratio": "极高", "money": "0",
                    "time": "少", "will": "否", "chapter": 8}


def test_check_filters_rejects_unknown_values():
    _norm, bad = kb.check_filters(ITEMS, lens="面子")
    assert [b["field"] for b in bad] == ["lens"]
    assert set(bad[0]["valid"]) == set(kb.LENS_VALUES)
    _n2, bad2 = kb.check_filters(ITEMS, ratio="超级")
    assert [b["field"] for b in bad2] == ["ratio"]
    _n3, bad3 = kb.check_filters(ITEMS, chapter=99)
    assert [b["field"] for b in bad3] == ["chapter"]
    _n4, bad4 = kb.check_filters(ITEMS, chapter="八")
    assert [b["field"] for b in bad4] == ["chapter"]


def test_check_filters_normalizes_lens_alias():
    for alias, target in (("寿命", "死亡率"), ("时间精力", "时间"),
                          ("人身自由", "自由"), ("钱", "金钱")):
        norm, bad = kb.check_filters(ITEMS, lens=alias)
        assert not bad and norm["lens"] == target, alias


def test_filter_items_accepts_alias_without_check():
    res = kb.filter_items(ITEMS, lens="人身自由", limit=500)
    assert res and {it["label"].get("口径") for it in res} == {"自由"}


def _run(*argv):
    return subprocess.run([sys.executable, KB] + list(argv), capture_output=True,
                          text=True, encoding="utf-8", timeout=120)


def test_cli_filter_bad_value_exits_2():
    r = _run("filter", "--lens", "面子")
    assert r.returncode == 2, (r.returncode, r.stdout[:200])
    assert "参数没认出来" in r.stdout
    assert "金钱" in r.stdout
    assert r.stderr.strip() == "", r.stderr[:200]


def test_cli_filter_ok_counts_match_library():
    r = _run("filter", "--ratio", "极高", "-n", "500")
    assert r.returncode == 0 and r.stdout.startswith("命中 %d 条" % len(
        [it for it in ITEMS if it["ratio"] == "极高"]))


def test_cli_version_reports_real_numbers():
    r = _run("version", "--json")
    assert r.returncode == 0 and r.stderr.strip() == "", r.stderr[:200]
    d = json.loads(r.stdout)
    st = kb.stats(ITEMS)
    assert d["name"] == "how-to-live-better-guide"
    assert d["version"] == kb.VERSION
    assert d["total"] == st["total"] and d["chapters"] == st["chapters"]


# ---------------- docs/ 长文 ----------------

DOCS = kb.load_docs()


def test_load_docs_count():
    assert len(DOCS) == 9
    for d in DOCS:
        assert d["title"], d["key"]
        assert d["sections"], d["key"]
        assert d["chars"] > 500


def test_find_docs_exact_and_partial():
    assert kb.find_docs("结婚划不划算", DOCS)[0]["key"] == "结婚划不划算"
    assert kb.find_docs("结婚", DOCS)[0]["key"] == "结婚划不划算"
    assert kb.find_docs("生物钟", DOCS)[0]["key"] == "生物钟和夜班"
    assert kb.find_docs("不存在", DOCS) == []


def test_find_docs_ambiguous_returns_all_hits():
    keys = {d["key"] for d in kb.find_docs("办", DOCS)}
    assert len(keys) >= 2 and "做平台要办哪些证" in keys


def test_doc_search_finds_cooling_off():
    res = kb.search_docs("离婚 冷静期", DOCS, limit=3)
    assert res and res[0]["doc_key"] == "结婚划不划算"
    top = res[0]
    assert "冷静期" in top["heading"] or "冷静期" in top["body"]
    assert top["_score"] > 0


def test_doc_search_empty_query():
    assert kb.search_docs("  ", DOCS) == []
    assert kb.search_docs("，。", DOCS) == []


def test_get_doc_section_filter():
    d = kb.get_doc("被裁", section="补偿", docs=DOCS)
    assert d and not d.get("ambiguous")
    assert d["matched"] == len(d["sections"]) and d["matched"] > 0
    for s in d["sections"]:
        assert "补偿" in s["heading"] or "补偿" in s["body"]


def test_get_doc_ambiguous():
    d = kb.get_doc("办", docs=DOCS)
    assert d and d.get("ambiguous") and len(d["matches"]) >= 2


def test_cli_search_multiword_ok():
    """search 支持空格分隔多关键词（文档口径），不能报 unrecognized arguments。"""
    r = _run("search", "担保", "借条", "-n", "1", "--json")
    assert r.returncode == 0, (r.returncode, r.stdout[:200], r.stderr[:200])
    assert json.loads(r.stdout)


def test_cli_docs_lists_nine():
    r = _run("docs")
    assert r.returncode == 0 and r.stderr.strip() == "", r.stderr[:200]
    assert len(r.stdout.strip().splitlines()) == 9


def test_cli_dsearch_json():
    r = _run("dsearch", "应急", "装备", "--json", "-n", "2")
    assert r.returncode == 0 and r.stderr.strip() == "", r.stderr[:200]
    res = json.loads(r.stdout)
    assert res and res[0]["doc_key"] == "家庭应急装备清单"


def test_cli_dget_missing_exits_2():
    r = _run("dget", "不存在")
    assert r.returncode == 2, (r.returncode, r.stdout[:200])
    assert "找不到长文" in r.stdout


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("PASS", fn.__name__)
    print("共 %d 项检索测试全部通过" % len(fns))
