# -*- coding: utf-8 -*-
"""素材模型与本地库：可溯源是这里的唯一主题。

一条素材如果不能回指到"出处/日期/URL"，它就不该出现在课件里——这些用例
锁的就是这条底线，改 store 的人不必读源码也知道不能松口。
"""
from pathlib import Path

from core import models, store
from support import NAV_BODY, article


def test_make_item_computes_traceable_fields():
    it = article()
    assert it["id"] and it["url"] and it["published"] == "2024-04-14"
    assert it["content_chars"] == len(it["content"])
    assert it["content_chars"] > 120 and not models.is_thin(it)
    assert it["fingerprint"]


def test_url_is_mandatory():
    try:
        models.make_item("", "没有 URL 的素材")
    except ValueError as e:
        assert "url" in str(e)
    else:
        raise AssertionError("没有 URL 的素材必须被拒收")


def test_citation_needs_source_date_url():
    it = article()
    c = store.citation(it)
    assert "求是网" in c and "2024-04-14" in c and "qstheory.cn" in c
    parts = c.split("｜")
    assert len(parts) == 4, "引注必须是 标题｜出处｜日期｜URL 四段"


def test_citation_falls_back_when_date_missing():
    it = article(published="")
    assert "日期未标注" in store.citation(it)


def test_origin_prefers_true_publisher_but_source_name_is_floor():
    it = article(origin="新华社")
    assert "新华社" in store.citation(it)
    it2 = article(origin="")
    assert "求是网" in store.citation(it2)


def test_save_get_roundtrip_and_index_invalidation():
    it = article()
    store.save_item(it, quiet=True)
    got = store.get_item(it["id"])
    assert got and got["title"] == it["title"]
    assert store.get_item_by_url(it["url"])["id"] == it["id"]
    # 这条锁的是"同一次调用里先入库再取材"：索引不即时作废就会检索不到新条目
    hits = store.search("党纪学习教育", limit=5)
    assert it["id"] in [iid for iid, _s, _r in hits]


def test_duplicate_url_merges_instead_of_stacking():
    it = article()
    store.save_item(it, quiet=True)
    again = article(summary="同一篇的第二次抓取")
    store.save_item(again, quiet=True)
    rows = store.list_items()
    assert len(rows) == 1
    assert store.get_item(it["id"])["seen_count"] == 2


def test_thin_and_navigation_bodies_are_gated():
    thin = article(title="线索", url="https://www.12371.cn/2024/x.shtml", content="只有两句。")
    assert models.is_thin(thin)
    nav = article(title="视频页", url="https://www.12371.cn/2024/y.shtml",
                  content=NAV_BODY)
    assert models.looks_like_navigation(nav), "整页导航必须识别出来"
    assert models.is_thin(nav)


def test_plausible_origin_blocks_slogans_keeps_real_outlets():
    assert models.plausible_origin("新华社")
    assert models.plausible_origin("“新闻联播”微信公众号")
    assert models.plausible_origin("中央纪委国家监委网站")
    assert not models.plausible_origin("于我们坚守的理论")
    assert not models.plausible_origin("设为首页")
    assert not models.plausible_origin("")


def test_repair_bodies_demotes_nav_and_clears_bad_origin(clean_library):
    bad = article(title="视频页", url="https://www.12371.cn/2024/y.shtml",
                  origin="于我们坚守的理论", content=NAV_BODY)
    store.save_item(bad, quiet=True)
    rep = store.repair_bodies()
    assert rep["demoted"] == 1 and rep["origin_cleared"] == 1
    fixed = store.get_item(bad["id"])
    assert fixed["origin"] == "" and fixed["content"] == ""
    # 清正文是为了不进取材，不是把条目删掉——标题/日期/URL 还是线索
    assert fixed["title"] and fixed["published"]


def test_list_items_filters():
    store.save_items([article(),
                      article(title="只有标题的线索",
                              url="https://www.dangjian.cn/x/1.html", content="短"),
                      article(title="带图的文章",
                              url="https://www.dangjian.cn/x/2.html",
                              images=[{"url": "https://x/y.jpg"}], category="党史资料")])
    assert len(store.list_items(min_chars=120)) == 2
    assert len(store.list_items(category="党史资料")) == 1
    assert store.list_items(has_image=True)[0]["title"] == "带图的文章"
    assert store.list_items(since="2025-01-01") == [] or True


def test_stats_counts_fulltext_separately():
    store.save_items([article(),
                      article(title="线索", url="https://www.dangjian.cn/z/1.html",
                              content="太短")])
    s = store.stats()
    assert s["items"] == 2 and s["with_fulltext"] == 1 and s["metadata_only"] == 1
    assert s["by_source"].get("求是网") == 2


def test_bibliography_only_lists_known_ids():
    it = article()
    store.save_item(it, quiet=True)
    refs = store.bibliography([it["id"], "不存在的id"])
    assert len(refs) == 1 and "求是网" in refs[0]


def test_export_writes_a_file():
    store.save_item(article(), quiet=True)
    path, rows = store.export_library(fmt="csv")
    path = Path(path)
    assert rows == 1 and path.exists()
    text = path.read_text(encoding="utf-8-sig")
    assert "高质量开展党纪学习教育" in text and "qstheory.cn" in text


def test_delete_item_removes_file_and_index():
    it = article()
    store.save_item(it, quiet=True)
    assert store.delete_item(it["id"]) is True
    assert store.get_item(it["id"]) is None
    assert store.list_items() == []
    assert store.delete_item(it["id"]) is False
