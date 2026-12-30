# -*- coding: utf-8 -*-
"""sources/dispatcher.py 采集调度的直接覆盖。

这个文件回答的是最交付的一件事：用户敲 `collect`，到底能不能抓回东西、
抓回来的是不是能进课件的东西。锁的事故类型：
- 同一篇转载被重复入库、跑题素材混进课件（指纹去重 + 相关度闸门）；
- 列表页里的 error 行白吃 max_articles 额度，整批只抓回 0 篇正文；
- 门户页 0 条文章链接导致颗粒无收（_expand_portal 顺栏目展开，且有深度上限）；
- 一个站点被封导致整条命令挂掉（skip/errors 分账，其余站点照常）；
- 坏站点没被体检拦住就登记进批次（verify_site 的分档判定）。

零网络：所有站点对象都是桩——patch sources.dispatcher 命名空间里的
get_source / net.Fetcher / images.localize_images，配置走 patch 的 load_config。
入库走真实 store（conftest 已把 DANGJIAN_DATA_DIR 指到临时目录）。
"""
import pytest

from core import dom, store
from core.models import make_item
from sources import dispatcher
from sources.base import ApiSearchSource, CollectResult, HtmlSource
from support import BODY_DISCIPLINE

TOPIC = "党纪学习教育"

# 与 TOPIC 没有任何 ≥4 字公共片段（relevance.ok 的自适应门槛 need=4），必被闸门拦下
OFF_TOPIC_BODY = (
    "国务院办公厅印发关于加强烟花爆竹全链条安全监管的通知，"
    "要求严厉打击非法生产、运输、销售行为，各地要压实责任，"
    "完善溯源管理，坚决遏制重特大事故发生。"
)


def _art(url, title="高质量开展党纪学习教育", content=None, **kw):
    """造一条与 HtmlSource.fetch_article 同形状的素材 dict（走真实 make_item）。"""
    kw.setdefault("source_id", "fake")
    kw.setdefault("source_name", "假站点")
    kw.setdefault("published", "2026-01-02")
    if content is None:
        content = BODY_DISCIPLINE + "\n" + url  # url 拼进正文 → 不同 url 指纹不同
    return make_item(url=url, title=title, content=content, **kw)


def _thin(url):
    return _art(url, content="短句。" * 5)  # 15 字 < 120，verify_site 应判薄


class FakeSource:
    """按 sources/base.py 的公共形状造桩：site_id/name/site/channels()/
    list_channel()/search()/fetch_article()/_tree()，并记录各方法调用。"""

    def __init__(self, site_id="fake", name="假站点", channel_rows=(), search_rows=(),
                 articles=None, raise_on_fetch=(), channels_=None,
                 tree_pages=None, raise_on_tree=(), search_raises=False):
        self.site_id = site_id
        self.name = name
        self.site = {"link_pattern": r"\.html?$"}
        self.channel_rows = list(channel_rows)
        self.search_rows = list(search_rows)
        self.articles = dict(articles or {})
        self.raise_on_fetch = list(raise_on_fetch)
        self._channels = list(channels_) if channels_ is not None else []
        self.tree_pages = dict(tree_pages or {})
        self.raise_on_tree = list(raise_on_tree)
        self.search_raises = search_raises
        self.list_calls = []
        self.search_calls = []
        self.fetch_calls = []
        self.tree_calls = []

    def channels(self):
        return self._channels

    def list_channel(self, channel_id="", limit=12):
        self.list_calls.append({"channel_id": channel_id, "limit": limit})
        return [dict(r) for r in self.channel_rows][:limit]

    def search(self, query, limit=10, page=1):
        self.search_calls.append({"query": query, "limit": limit, "page": page})
        if self.search_raises:
            raise RuntimeError("检索接口挂了")
        return [dict(r) for r in self.search_rows][:limit]

    def fetch_article(self, url, column="", known_title=""):
        self.fetch_calls.append(url)
        if url in self.raise_on_fetch:
            raise RuntimeError(f"模拟抓取失败：{url}")
        art = self.articles.get(url)
        if art is not None:
            return dict(art)
        return _art(url)

    def _tree(self, url, referer=None):
        self.tree_calls.append(url)
        if url in self.raise_on_tree:
            raise RuntimeError(f"模拟子页抓取失败：{url}")
        html = self.tree_pages.get(url, "<html><body>无链接</body></html>")
        return dom.parse(html, url), None


class FakeFetcher:
    """替掉 sources.dispatcher 里的 net.Fetcher：构造与 site_for_url 都不碰网络。"""
    constructed = None      # 类级计数器，测试里重置
    site_map = {}           # url 子串 -> (site_id, site dict)

    def __init__(self, config=None, verbose=False, **kw):
        type(self).constructed += 1

    def site_for_url(self, url):
        for frag, sid in type(self).site_map.items():
            if frag in url:
                return sid, {"host": frag}
        return "", {}


@pytest.fixture(autouse=True)
def _reset_fake_fetcher(monkeypatch):
    monkeypatch.setattr(FakeFetcher, "constructed", 0)
    monkeypatch.setattr(FakeFetcher, "site_map", {})


def _stub_fetcher(monkeypatch):
    monkeypatch.setattr(dispatcher.net, "Fetcher", FakeFetcher)
    return FakeFetcher


def _stub_config(monkeypatch, cfg):
    """collect_channels/collect_topic/search_all/verify_site/fetch_single/status
    都自己调 load_config()，所以必须 patch dispatcher 命名空间里的这个引用。"""
    monkeypatch.setattr(dispatcher, "load_config", lambda name="sites.json": cfg)


def _stub_get_source(monkeypatch, by_id, errors=None):
    calls = []

    def fake_get_source(site_id, fetcher=None, config=None):
        calls.append(site_id)
        if errors and site_id in errors:
            raise errors[site_id]
        return by_id[site_id]

    monkeypatch.setattr(dispatcher, "get_source", fake_get_source)
    return calls


def _sub_page(names):
    links = "".join(f'<a href="c_{n}.html">文章{n}</a>' for n in names)
    return f"<html><body>{links}</body></html>"


def _root_page(subs):
    links = "".join(f'<a href="{s}/index.html">栏目{s}</a>' for s in subs)
    return f"<html><body>{links}</body></html>"


# ------------------------------------------------------------------ 1. 去重/闸门/失败分账
def test_fetch_and_collect_routes_duplicate_offtopic_and_failed_links(monkeypatch):
    """防的事故：同一篇转载被入库两次、跑题素材混进课件、抓取抛异常被吞掉。

    喂 5 条链接：两条内容同指纹（重复）、一条明显跑题（relevance 不过）、
    一条 fetch_article 抛异常、一条 url 为空（列表页的 error 行）。
    断言 saved/skipped/failures 各归各位，且库里真的只有 1 条。
    """
    u1 = "http://fake.test/n1/2026/0101/c_1001.html"
    u2 = "http://fake.test/n1/2026/0102/c_1002.html"
    u_off = "http://fake.test/n1/2026/0103/c_1003.html"
    u_boom = "http://fake.test/n1/2026/0104/c_1004.html"
    arts = {
        u1: _art(u1, content=BODY_DISCIPLINE),
        u2: _art(u2, content=BODY_DISCIPLINE),  # 标题正文与 u1 一致 → 同指纹
        u_off: _art(u_off, title="烟花爆竹全链条安全监管通知", content=OFF_TOPIC_BODY),
    }
    src = FakeSource(articles=arts, raise_on_fetch=[u_boom])
    monkeypatch.setattr(dispatcher, "get_source",
                        lambda sid, fetcher=None, config=None: src)
    F = _stub_fetcher(monkeypatch)
    links = [{"url": u1, "source_id": "fake"}, {"url": u2, "source_id": "fake"},
             {"url": u_off, "source_id": "fake"}, {"url": u_boom, "source_id": "fake"},
             {"url": "", "error": "fake/list: Timeout 模拟"}]
    result = CollectResult("t")

    dispatcher._fetch_and_collect(F(), links, 30, False, True, result, {},
                                  False, True, topic=TOPIC)

    assert [i["url"] for i in result.items] == [u1], "同指纹转载不该被入库两次"
    skip_urls = {s["url"] for s in result.skipped}
    assert skip_urls == {u2, u_off}, f"重复条与跑题条都该进 skipped：{result.skipped}"
    dup_row = next(s for s in result.skipped if s["url"] == u2)
    assert "指纹" in dup_row["reason"], f"重复的跳过原因要说明是指纹重复：{dup_row}"
    off_row = next(s for s in result.skipped if s["url"] == u_off)
    assert "最长公共片段" in off_row["reason"], f"跑题原因要给出相关度依据：{off_row}"
    assert len(result.failures) == 2, result.failures
    boom_row = next(f for f in result.failures if f["url"] == u_boom)
    assert "RuntimeError" in boom_row["reason"]
    dropped = next(f for f in result.failures if f["url"] == "(无链接)")
    assert "Timeout" in dropped["reason"], "列表页 error 行缺 url 也要进 failures 留痕"
    # 真落库：只有 kept 那条在库里
    assert store.stats()["items"] == 1, "跑题/重复/失败的任何一条都不许进库"
    assert store.get_item_by_url(u1), "kept 那条必须查得到"
    assert store.get_item_by_url(u2) is None, "同指纹的第二条不许落库"
    tm = result.items[0]["extra"]["topic_match"]
    assert tm["accepted"] and tm["topic"] == TOPIC, "入库条目要留下主题判定痕迹"


def test_fetch_and_collect_books_empty_url_rows_as_failures(monkeypatch):
    """列表页的 error 行 url 为空：不能静默蒸发——这批损失要进 failures，
    交付汇报才如实（"隐形损失"会让"抓回 0 篇"永远查不出是哪一步丢的）。"""
    F = _stub_fetcher(monkeypatch)
    monkeypatch.setattr(dispatcher, "get_source",
                        lambda sid, fetcher=None, config=None: FakeSource())
    result = CollectResult("t")
    dispatcher._fetch_and_collect(F(), [{"url": "", "error": "boom"}], 30, False,
                                  True, result, {}, False, True)
    assert result.items == [] and result.skipped == []
    assert len(result.failures) == 1, result.failures
    assert "boom" in result.failures[0]["reason"], result.failures


# ------------------------------------------------------------------ 2. max_articles 截断
def test_collect_channels_error_rows_do_not_eat_max_articles_quota(monkeypatch):
    """防的事故：栏目列表里混着 {"url":"", "error":...} 的行，如果这些行也算额度，
    max_articles=3 时可能一篇正文都没抓到。error 行必须在截断前被滤掉。"""
    valid = [f"http://fake.test/n1/2026/01{d:02d}/c_{d}.html" for d in range(1, 11)]
    rows = [{"url": "", "title": "", "error": "index: Timeout 模拟"}]
    for i, u in enumerate(valid):
        rows.append({"url": u, "title": f"文章{i}"})
        if i == 3:
            rows.append({"url": "", "title": "", "error": "nav: 模拟"})
    src = FakeSource(channel_rows=rows)
    calls = _stub_get_source(monkeypatch, {"fake": src})
    F = _stub_fetcher(monkeypatch)
    _stub_config(monkeypatch, {"sites": {"fake": {"name": "假站点"}}})

    result = dispatcher.collect_channels(site_ids=["fake"], limit_per_channel=12,
                                         max_articles=3, download_images=False,
                                         quiet=True)
    F()  # 只是确保桩 Fetcher 可用（不断言构造次数）

    assert src.fetch_calls == valid[:3], (
        f"额度必须只花在真链接上：{src.fetch_calls}")
    assert len(result.items) == 3 and store.stats()["items"] == 3
    assert calls.count("fake") == 4, f"列表 1 次 + 每链接各 1 次构造，不该有额外重试：{calls}"


def test_collect_channels_records_channel_listing_failure_per_site(monkeypatch):
    """防的事故：某站栏目页超时导致整条 collect 命令崩掉。要按 {sid}/list 记进 failures。"""
    src = FakeSource()
    src.list_channel = lambda channel_id="", limit=12: (_ for _ in ()).throw(
        RuntimeError("模拟栏目页 503"))
    _stub_get_source(monkeypatch, {"fake": src})
    _stub_fetcher(monkeypatch)
    _stub_config(monkeypatch, {"sites": {"fake": {"name": "假站点"}}})

    result = dispatcher.collect_channels(site_ids=["fake"], quiet=True)
    assert len(result.failures) == 1, "栏目页失败必须留痕，不能静默"
    assert result.failures[0]["url"] == "fake/list"
    assert "RuntimeError" in result.failures[0]["reason"]


# ------------------------------------------------------------------ 3. 门户展开
def test_collect_channels_expands_portal_page_with_zero_article_links(monkeypatch):
    """防的事故：cpc.people 这类门户页本身 0 条文章链接，不展开子栏目就颗粒无收。"""
    root = "http://fake.test/GB/index.html"
    sub1 = "http://fake.test/GB/s1/index.html"
    sub2 = "http://fake.test/GB/s2/index.html"
    src = FakeSource(
        channel_rows=[],
        channels_=[{"id": "index", "url": root}],
        tree_pages={root: _root_page(["s1", "s2"]),
                    sub1: _sub_page(["1", "2"]),
                    sub2: _sub_page(["3"])},
    )
    _stub_get_source(monkeypatch, {"fake": src})
    _stub_fetcher(monkeypatch)
    _stub_config(monkeypatch, {"sites": {"fake": {"name": "假站点"}}})

    result = dispatcher.collect_channels(site_ids=["fake"], max_articles=30,
                                         download_images=False, quiet=True)
    got = {u.split("/")[-1] for u in src.fetch_calls}
    assert got == {"c_1.html", "c_2.html", "c_3.html"}, f"展开后应抓到 3 篇：{src.fetch_calls}"
    assert len(result.items) == 3 and store.stats()["items"] == 3


def test_expand_portal_survives_broken_subpage_and_keeps_found_links():
    """防的事故：展开到一半某子页抛异常，整批不该跟着崩——已拿到的链接要照常返回。"""
    root = "http://fake.test/GB/index.html"
    bad = "http://fake.test/GB/bad/index.html"
    ok_sub = "http://fake.test/GB/ok/index.html"
    src = FakeSource(channels_=[{"url": root}],
                     tree_pages={root: _root_page(["bad", "ok"]),
                                 ok_sub: _sub_page(["7"])},
                     raise_on_tree=[bad])
    out = dispatcher._expand_portal(src, [])
    assert [l["url"] for l in out] == ["http://fake.test/GB/ok/c_7.html"], (
        f"坏子页要跳过、好子页的链接要留下：{out}")
    assert out[0]["source_id"] == "fake", "展开出的链接必须带上来源归属，否则入库无出处"


def test_expand_portal_depth_is_capped():
    """防的事故：展开没有上限时会顺着导航无限抓下去（每页又几百个 index 链接）。"""
    root = "http://fake.test/GB/index.html"
    subs = [f"http://fake.test/GB/s{i}/index.html" for i in range(4)]
    pages = {root: _root_page([f"s{i}" for i in range(4)])}
    for i, u in enumerate(subs):
        pages[u] = _sub_page([f"{i}a", f"{i}b"])
    src = FakeSource(channels_=[{"url": root}], tree_pages=pages)

    out = dispatcher._expand_portal(src, [], extra_depth=2)
    assert src.tree_calls.count(root) == 1, "根栏目只该取一次"
    fetched_subs = [u for u in src.tree_calls if u != root]
    assert fetched_subs == subs[:2], f"展开深度必须受 extra_depth 限制：{fetched_subs}"
    assert len(out) == 4


def test_expand_portal_untouched_when_links_already_enough():
    """已有 >=3 条链接就不该再展开——防的是多抓 6 个子页白白拖慢采集。"""
    links = [{"url": f"http://fake.test/n1/2026/a{i}.html", "title": "t"} for i in range(3)]
    src = FakeSource(channels_=[{"url": "http://fake.test/GB/index.html"}])
    out = dispatcher._expand_portal(src, links)
    assert out == links and src.tree_calls == [], "够数时不许再碰 _tree"


def test_expand_portal_returns_original_links_when_channel_tree_fails():
    """根栏目页本身抛异常时返回原始 links，不炸整条采集。"""
    src = FakeSource(channels_=[{"url": "http://fake.test/GB/index.html"}],
                     raise_on_tree=["http://fake.test/GB/index.html"])
    assert dispatcher._expand_portal(src, []) == []


# ------------------------------------------------------------------ 4. 多站点容错
def test_collect_topic_survives_blocked_site_and_others_still_save(monkeypatch):
    """防的事故：一站被封（get_source 抛 ValueError）导致整条 collect 命令挂掉。
    被封站点只进 skipped，其余站点照常出结果入库。"""
    u1 = "http://b.test/n1/2026/0101/c_1.html"
    u2 = "http://b.test/n1/2026/0102/c_2.html"
    src_b = FakeSource(site_id="b", name="乙站", search_rows=[
        {"url": u1, "title": "文章一"}, {"url": u2, "title": "文章二"}])
    calls = _stub_get_source(monkeypatch, {"b": src_b},
                             errors={"a": ValueError("站点 a 不可用：WAF 拦截")})
    _stub_fetcher(monkeypatch)
    _stub_config(monkeypatch, {"sites": {"a": {}, "b": {}}})

    result = dispatcher.collect_topic(TOPIC, site_ids=["a", "b"],
                                      download_images=False, quiet=True)
    assert calls.count("a") == 1, f"被封站点只该在列站时试一次：{calls}"
    assert calls.count("b") == 3, "1 次列站 + 2 次按链接取源"
    assert len(result.items) == 2 and store.stats()["items"] == 2, "其余站点必须照常出结果"
    assert [s["url"] for s in result.skipped] == ["a"], f"被封站点要按站点记 skipped：{result.skipped}"
    assert "ValueError" in result.skipped[0]["reason"] and "WAF" in result.skipped[0]["reason"]


def test_collect_topic_deduplicates_same_url_across_sites(monkeypatch):
    """同一篇被两站检索都命中时，链接层面就该去重，只抓一次、只归第一个源。"""
    u = "http://fake.test/n1/2026/0101/c_9.html"
    u2 = "http://fake.test/n1/2026/0102/c_10.html"
    src_a = FakeSource(site_id="a", name="甲站", search_rows=[{"url": u, "title": "t"}])
    src_b = FakeSource(site_id="b", name="乙站",
                       search_rows=[{"url": u, "title": "t"}, {"url": u2, "title": "t2"}])
    _stub_get_source(monkeypatch, {"a": src_a, "b": src_b})
    _stub_fetcher(monkeypatch)
    _stub_config(monkeypatch, {"sites": {"a": {}, "b": {}}})

    result = dispatcher.collect_topic(TOPIC, site_ids=["a", "b"],
                                      download_images=False, quiet=True)
    assert src_a.fetch_calls == [u] and src_b.fetch_calls == [u2], (
        f"重复 url 不许在两站各抓一次：{src_a.fetch_calls} / {src_b.fetch_calls}")
    assert len(result.items) == 2


def test_search_all_isolates_failed_site_and_keeps_total_honest(monkeypatch):
    """防的事故：`search --web` 一站报错就整条崩，或把失败站也计进 total 虚报命中。
    失败站进 errors，total 只数真命中，hits 带 source_id/source_name。"""
    u = "http://b.test/n1/2026/0101/c_1.html"
    src_b = FakeSource(site_id="b", name="乙站", search_rows=[{"url": u, "title": "命中一条"}])
    calls = _stub_get_source(monkeypatch, {"b": src_b},
                             errors={"a": ValueError("站点 a 已被封禁")})
    _stub_fetcher(monkeypatch)
    _stub_config(monkeypatch, {"sites": {"a": {}, "b": {}}})

    got = dispatcher.search_all(TOPIC, site_ids=["a", "b"])
    assert got["total"] == 1 and len(got["hits"]) == 1, "total 不许把失败站算成命中"
    assert got["errors"][0]["site"] == "a" and "ValueError" in got["errors"][0]["error"] \
        and "已被封禁" in got["errors"][0]["error"], f"失败站要留完整原因：{got['errors']}"
    assert got["hits"][0]["source_id"] == "b" and got["hits"][0]["source_name"] == "乙站"


def test_search_all_honors_site_ids_filter(monkeypatch):
    """site_ids 过滤必须生效——防的是"只搜某个站"的选项把未点名的站也打了。"""
    src_b = FakeSource(site_id="b", name="乙站")
    calls = _stub_get_source(monkeypatch, {"a": FakeSource(site_id="a"), "b": src_b})
    _stub_fetcher(monkeypatch)
    _stub_config(monkeypatch, {"sites": {"a": {}, "b": {}}})

    dispatcher.search_all(TOPIC, site_ids=["b"])
    assert calls == ["b"], f"只该访问点名的站点：{calls}"


# ------------------------------------------------------------------ 5. fetch_single
def test_fetch_single_rejects_unregistered_domain(monkeypatch):
    """防的事故：随手贴一个没登记过的 URL 也入库，课件引用无法核验。
    拒绝时还要提示先跑体检再登记（源码话术里带 verify_site）。"""
    F = _stub_fetcher(monkeypatch)
    _stub_config(monkeypatch, {"sites": {}})
    with pytest.raises(ValueError) as ei:
        dispatcher.fetch_single("http://unknown.example.com/n1/a.html")
    msg = str(ei.value)
    assert "已登记站点" in msg and "verify_site" in msg, f"要给出可操作的补救提示：{msg}"
    assert store.stats()["items"] == 0


def test_fetch_single_rejects_site_id_not_in_config(monkeypatch):
    """给了 --site-id 但档案里没有这个站：当场抛 ValueError，不许静默退化。"""
    _stub_fetcher(monkeypatch)
    _stub_config(monkeypatch, {"sites": {"fake": {"name": "假站点", "host": "fake.test"}}})
    with pytest.raises(ValueError) as ei:
        dispatcher.fetch_single("http://fake.test/a.html", site_id="ghost")
    assert "未知站点" in str(ei.value) and "ghost" in str(ei.value)


@pytest.mark.parametrize("save", [True, False])
def test_fetch_single_persists_only_when_save_requested(monkeypatch, save):
    """collect --url 的两种用法都要对：--no-save 探路时不许污染素材库，
    默认 save=True 时必须真落盘；带图时图片本地化要按 referer 触发。"""
    u = "http://fake.test/n1/2026/0101/c_50.html"
    art = _art(u, images=[{"url": "http://fake.test/p1.jpg", "alt": "会议现场"}])
    src = FakeSource(articles={u: art})
    _stub_get_source(monkeypatch, {"fake": src})
    F = _stub_fetcher(monkeypatch)
    F.site_map = {"fake.test": "fake"}
    _stub_config(monkeypatch, {"sites": {"fake": {"name": "假站点", "host": "fake.test"}}})
    localize_calls = []

    def fake_localize(item, fetcher=None, referer="", **kw):
        localize_calls.append({"url": item["url"], "referer": referer})
        item["images_local"] = list(item.get("images") or [])

    monkeypatch.setattr(dispatcher.images, "localize_images", fake_localize)

    # 不传 site_id：走 fetcher.site_for_url 自动认站
    item = dispatcher.fetch_single(u, download_images=True, save=save)
    assert item["url"] == u
    assert localize_calls == [{"url": u, "referer": u}], "带图必须触发本地化且带 referer"
    in_store = store.get_item_by_url(u)
    if save:
        assert in_store, "save=True 必须真落盘"
        assert in_store["images_local"], "本地化结果要随条目一起入库"
    else:
        assert in_store is None, "save=False（探路）不许写库"


# ------------------------------------------------------------------ 6. verify_site
def _verify_cfg(site):
    return {"sites": {"s": dict({"name": "体检站", "host": "s.test"}, **site)}}


def test_verify_site_skips_blocked_site_without_building_source(monkeypatch):
    """档案已标 blocked 的站直接跳过体检——防的是对已知死站重复发起抓取。"""
    _stub_fetcher(monkeypatch)
    _stub_config(monkeypatch, _verify_cfg({"blocked": True, "reason": "SPA 无正文"}))
    touched = []
    monkeypatch.setattr(dispatcher, "get_source",
                        lambda *a, **k: touched.append(1))

    rep = dispatcher.verify_site("s")
    assert rep["ok"] is False
    assert rep["steps"] == ["跳过：SPA 无正文"], f"要如实说明跳过原因：{rep['steps']}"
    assert touched == [], "blocked 分支不许走到 get_source"


def test_verify_site_search_first_uses_search_not_channel_pages(monkeypatch):
    """配了 search_first 的站直接走检索接口——gov.cn 政策库栏目页 403 但检索是好的，
    防的是拿栏目页失败误判整站不可用。"""
    _stub_fetcher(monkeypatch)
    _stub_config(monkeypatch, _verify_cfg(
        {"search": {"endpoint": "http://s.test/api"}, "search_first": True,
         "channels": [{"id": "a", "url": "http://s.test/a/index.html"}]}))
    u = "http://s.test/n1/2026/a.html"
    src = FakeSource(search_rows=[{"url": u}], articles={u: _art(u)})
    _stub_get_source(monkeypatch, {"s": src})

    rep = dispatcher.verify_site("s")
    assert src.list_calls == [], f"search_first 时不该碰栏目页：{src.list_calls}"
    assert src.search_calls and src.search_calls[0]["query"] == "党建"
    assert rep["ok"] is True, rep["steps"]


def test_verify_site_falls_back_to_search_when_channel_has_no_links(monkeypatch):
    """栏目页抓回 0 条链接时回落检索接口，检索命中且有正文就算站可用。"""
    _stub_fetcher(monkeypatch)
    _stub_config(monkeypatch, _verify_cfg(
        {"search": {"endpoint": "http://s.test/api"},
         "channels": [{"id": "a", "url": "http://s.test/a/index.html"}]}))
    u = "http://s.test/n1/2026/b.html"
    src = FakeSource(channel_rows=[], search_rows=[{"url": u}], articles={u: _art(u)})
    _stub_get_source(monkeypatch, {"s": src})

    rep = dispatcher.verify_site("s")
    assert any("检索接口命中 1 条" in s for s in rep["steps"]), rep["steps"]
    assert rep["ok"] is True


def test_verify_site_no_links_at_all_reports_honestly(monkeypatch):
    """栏目、检索都拿不到链接：ok=False 且明说'拿不到任何文章链接'，不许含糊通过。"""
    _stub_fetcher(monkeypatch)
    _stub_config(monkeypatch, _verify_cfg({"channels": [{"id": "a", "url": "http://s.test/a/"}]}))
    src = FakeSource(channel_rows=[])
    _stub_get_source(monkeypatch, {"s": src})
    rep = dispatcher.verify_site("s")
    assert rep["ok"] is False
    assert rep["steps"][-1] == "拿不到任何文章链接"


def test_verify_site_ok_when_second_article_has_body(monkeypatch):
    """第一条可能是图集/说明页（<120 字），第二条达标就该判 ok——
    防的是"第一条恰好是壳页"把整站误杀。"""
    _stub_fetcher(monkeypatch)
    _stub_config(monkeypatch, _verify_cfg({"channels": [{"id": "a", "url": "http://s.test/a/"}]}))
    u1 = "http://s.test/n1/a1.html"
    u2 = "http://s.test/n1/a2.html"
    src = FakeSource(channel_rows=[{"url": u1}, {"url": u2}],
                    articles={u1: _thin(u1), u2: _art(u2)})
    _stub_get_source(monkeypatch, {"s": src})

    rep = dispatcher.verify_site("s")
    assert rep["ok"] is True, f"第二条正文达标就该通过：{rep['steps']}"
    assert src.fetch_calls == [u1, u2], "第一条失败后要多试一条再判生死"


def test_verify_site_fails_after_three_thin_articles(monkeypatch):
    """连续 3 条正文都不足 120 字：判 fail 并提示正文选择器可能失效——
    防的是"壳站"被登记进批次，整批抓回没有正文的空壳素材。"""
    _stub_fetcher(monkeypatch)
    _stub_config(monkeypatch, _verify_cfg({"channels": [{"id": "a", "url": "http://s.test/a/"}]}))
    urls = [f"http://s.test/n1/a{i}.html" for i in range(1, 4)]
    src = FakeSource(channel_rows=[{"url": u} for u in urls],
                     articles={u: _thin(u) for u in urls})
    _stub_get_source(monkeypatch, {"s": src})

    rep = dispatcher.verify_site("s")
    assert rep["ok"] is False
    assert "连续 3 条" in rep["steps"][-1] and "120" in rep["steps"][-1], rep["steps"]
    assert src.fetch_calls == urls, "三条都该试过才许下结论，不能只试一条"


def test_verify_site_fetch_exception_is_a_step_not_a_crash(monkeypatch):
    """体检时正文抓取抛异常要记成步骤继续下一条，整个体检不许崩。"""
    _stub_fetcher(monkeypatch)
    _stub_config(monkeypatch, _verify_cfg({"channels": [{"id": "a", "url": "http://s.test/a/"}]}))
    u1 = "http://s.test/n1/boom.html"
    u2 = "http://s.test/n1/good.html"
    src = FakeSource(channel_rows=[{"url": u1}, {"url": u2}],
                     raise_on_fetch=[u1], articles={u2: _art(u2)})
    _stub_get_source(monkeypatch, {"s": src})

    rep = dispatcher.verify_site("s")
    assert any("正文抓取失败" in s for s in rep["steps"]), rep["steps"]
    assert rep["ok"] is True


# ------------------------------------------------------------------ 7. get_source
def test_get_source_blocked_raises_and_records_reason_without_reprobing(monkeypatch):
    """blocked 站点：第一次抛 ValueError 并把原因写进 _SKIP_REASONS；
    第二次直接同因抛出。源码的"不再重复探测"靠的是纯配置查表（不构造 Fetcher、
    不联网），本用例锁住：两次调用都不许触碰 Fetcher。"""
    monkeypatch.setattr(dispatcher, "_SKIP_REASONS", {})
    F = _stub_fetcher(monkeypatch)
    cfg = {"sites": {"spa": {"name": "学习强国", "host": "app.xuexi.cn",
                             "blocked": True, "reason": "SPA 页面无正文"}}}
    with pytest.raises(ValueError) as e1:
        dispatcher.get_source("spa", None, cfg)
    assert "SPA 页面无正文" in str(e1.value)
    assert dispatcher._SKIP_REASONS["spa"] == "SPA 页面无正文"
    with pytest.raises(ValueError) as e2:
        dispatcher.get_source("spa", None, cfg)
    assert str(e2.value) == str(e1.value), "第二次必须同因抛出，不许换姿势重试"
    assert F.constructed == 0, "跳过原因来自档案查表，任何一次调用都不该构造新 Fetcher"


def test_get_source_unknown_site_lists_registered_ids(monkeypatch):
    """未登记的站点 id 要当场拒绝，并把已登记名单打出来供用户自纠。"""
    cfg = {"sites": {"fake": {"name": "假站点", "host": "fake.test"}}}
    with pytest.raises(ValueError) as ei:
        dispatcher.get_source("ghost", None, cfg)
    assert "未知站点" in str(ei.value) and "fake" in str(ei.value)


@pytest.mark.parametrize("kind,cls", [("html", HtmlSource), ("search_api", ApiSearchSource),
                                      ("js_feed", dispatcher.JsFeedSource)])
def test_get_source_instantiates_class_by_kind(monkeypatch, kind, cls):
    """kind 到类的不匹配会让整站的解析方式都错（拿 HTML 解析器啃 JS 壳），必须按档案装配。"""
    _stub_fetcher(monkeypatch)
    cfg = {"sites": {"s": {"name": "某站", "host": "s.test", "kind": kind}}}
    src = dispatcher.get_source("s", None, cfg)
    assert isinstance(src, cls)
    assert src.site_id == "s" and src.name == "某站"


# ------------------------------------------------------------------ 8. 站点档案 / status
def test_known_sites_and_active_site_ids_exclude_skip_and_blocked():
    """tier=skip / blocked 的站不许混进采集批次——防的是把已确认拿不到正文的
    站点（学习强国）默认带着跑，白耗时间还产 0 字素材。"""
    cfg = {"sites": {
        "good": {"name": "好站", "host": "g.test", "tier": "primary",
                 "search": {"endpoint": "x"}, "channels": [{"id": "a"}, {"id": "b"}],
                 "pace_seconds": 0.4},
        "old": {"name": "旧版", "host": "o.test", "tier": "skip"},
        "spa": {"name": "强国", "host": "s2.test", "blocked": True},
    }}
    rows = dispatcher.known_sites(cfg)
    assert [r["id"] for r in rows] == ["good", "old", "spa"]
    good = rows[0]
    assert good["kind"] == "html", "缺省 kind 必须落到 html，否则整站解析走错类"
    assert good["channels"] == ["a", "b"] and good["has_search"] is True
    assert good["pace_seconds"] == 0.4 and good["blocked"] is False
    assert dispatcher.active_site_ids(cfg) == ["good"]


def test_status_is_offline_and_never_treats_unconfigured_as_failure(monkeypatch):
    """status 是"我现在能不能干活"的面板：字段必须齐全、零网络，
    检索接口没配只是列表为空，不算失败；已排除站点要列出来。"""
    F = _stub_fetcher(monkeypatch)
    cfg = {"sites": {
        "good": {"name": "好站", "host": "g.test", "tier": "primary",
                 "search": {"endpoint": "x"}},
        "spa": {"name": "强国", "host": "s2.test", "blocked": True, "tier": "skip"},
    }}
    _stub_config(monkeypatch, cfg)

    info = dispatcher.status(quiet=True)
    assert info["sites"] == 2 and info["active"] == 1
    assert info["blocked"] == ["spa"]
    assert info["with_search_api"] == ["good"]
    assert info["transport"] in ("requests", "urllib"), "传输层要如实报告"
    assert isinstance(info["pil"], bool)
    assert info["library"]["items"] == 0, "临时库为空时如实报 0，不许虚报"
    assert info["now"]
    assert F.constructed == 0, "status 不该构造抓取器，它必须完全离线"


# ------------------------------------------------------------------ 9. figure_for
def test_figure_for_returns_none_without_pillow(monkeypatch):
    """Pillow 装不上是常见部署状态：figure_for 必须安静返回 None，
    而不是把整条生成链炸在 ImportError 上。"""
    monkeypatch.setattr(dispatcher.figures, "figures_available", lambda: False)

    def boom(*a, **k):
        raise AssertionError("PIL 不可用时不该尝试渲染")
    monkeypatch.setattr(dispatcher.figures, "render", boom)

    assert dispatcher.figure_for({"id": "x"}, kind="timeline") is None


def test_figure_for_renders_data_chart_for_imageless_item(monkeypatch):
    """素材一张图都没有（党媒评论员文章常态）时，调度层照样要出数据图——
    这是"图文并茂"的主力路径；render 收到的 name 要带上素材 id 防覆盖。"""
    seen = []

    def rec_render(spec, name=None):
        seen.append({"spec": spec, "name": name})
        return f"out/{name}.png"

    monkeypatch.setattr(dispatcher.figures, "figures_available", lambda: True)
    monkeypatch.setattr(dispatcher.figures, "render", rec_render)
    item = {"id": "abc123", "images": [], "images_local": []}

    got = dispatcher.figure_for(item, kind="timeline", data=[{"t": "2024", "v": 1}],
                                title="沿革")
    assert got == "out/abc123-timeline.png"
    assert seen[0]["spec"] == {"kind": "timeline", "data": [{"t": "2024", "v": 1}],
                               "title": "沿革"}
    assert seen[0]["name"] == "abc123-timeline", "图名必须挂素材 id，防互相覆盖"
