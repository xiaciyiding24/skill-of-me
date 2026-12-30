#!/usr/bin/env python3
"""
v2.3.0 优化升级回归测试（全离线，零网络）

覆盖：
  1. URL 精确反查（listen 修复：不再用书名片段猜、不再关共享连接）
  2. 搜索多平台并发（真并发验证 + 异常隔离 + 结果顺序稳定）
  3. 配置钳制：chapter_retries / tts_concurrency / search_concurrency
  4. 爬取失败清单落盘 + 全部成功后自动清理
  5. update 批量追更（不带 --book 遍历全部书架）
  6. 阅读进度记录与 continue 续读
  7. EPUB 作品信息页（转义）+ 封面嵌入 + 元数据
  8. list 聚合查询（N+1 → 1）
  9. 本地知识库全文检索（正文命中 + 片段 + 相关度排序）
 10. kb-sync 正文同步内容构建 + kb_novel_tags 配置生效
 11. 版本同步（v2.3.0）
"""
import argparse
import sys
import threading
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import config
import storage
import novel_scraper as ns
from crawlers import ChapterMeta
from search_engine import SearchResult, FuzzySearchEngine

_SKILL_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    """临时 DB + 临时输出目录，结束后还原全局单例连接"""
    old_path, old_conn = storage.DB_PATH, storage._CONN
    storage.DB_PATH = tmp_path / "v230.db"
    storage.reset_connection()
    monkeypatch.setattr(storage, "get_output_dir", lambda: tmp_path / "novels")
    yield tmp_path
    storage.reset_connection()
    storage.DB_PATH = old_path
    storage._CONN = old_conn


@pytest.fixture
def fast_crawl(monkeypatch):
    """关掉礼貌延时与重试等待，让离线用例秒级完成"""
    from crawlers import BaseContentCrawler
    monkeypatch.setattr(BaseContentCrawler, "polite_sleep", lambda self: None)
    monkeypatch.setattr(config, "get_chapter_retries", lambda: 0)
    monkeypatch.setattr(config, "get_concurrency", lambda: 1)


# ── 1. URL 反查（listen 修复）──

def test_get_novel_by_url_variants(tmp_db):
    url = "http://www.xbiqugu.la/134/134375/"
    storage.upsert_novel({"title": "夜无疆", "url": url, "platform": "笔趣阁"})

    assert storage.get_novel_by_url(url)["title"] == "夜无疆", "精确匹配失败"
    assert storage.get_novel_by_url(url.rstrip("/"))["title"] == "夜无疆", "尾斜杠差异未兼容"
    assert storage.get_novel_by_url(url + "8888888.html")["title"] == "夜无疆", \
        "阅读页 URL 未通过前缀命中书目"
    assert storage.get_novel_by_url("http://other.host/new-domain/134/134375/")["title"] == "夜无疆", \
        "域名改写后末段兜底失效"
    assert storage.get_novel_by_url("http://nope.la/1/2/") is None
    assert storage.get_novel_by_url("") is None


def test_get_novel_by_url_keeps_shared_connection(tmp_db):
    """旧版 listen 直接 conn.close()，会关掉进程级缓存连接；新版必须保持可用"""
    url = "http://www.xbiqugu.la/1/1/"
    storage.upsert_novel({"title": "连接测试", "url": url, "platform": "笔趣阁"})
    conn = storage.get_db()
    storage.get_novel_by_url(url)
    assert storage.get_db() is conn, "共享连接被重置，说明中途被关闭"
    assert conn.execute("SELECT 1").fetchone()[0] == 1


# ── 2. 搜索并发 ──

class _FakeProvider:
    """可控的假搜索平台（可设屏障验证真并发 / 抛异常验证隔离）"""

    requires_cdp = False

    def __init__(self, name, titles=(), barrier=None, fail=False):
        self.platform_name = name
        self.titles = list(titles)
        self.barrier = barrier
        self.fail = fail
        self.last_error = None
        self.active = 0
        self._lock = threading.Lock()

    def search(self, query, max_results):
        with self._lock:
            self.active += 1
        try:
            if self.barrier is not None:
                self.barrier.wait(timeout=3)  # 串行执行会 BrokenBarrierError
            if self.fail:
                raise RuntimeError("模拟平台异常")
            return [SearchResult(title=t, platform=self.platform_name, url=f"http://x/{t}")
                    for t in self.titles]
        finally:
            with self._lock:
                self.active -= 1

    def get_error_message(self):
        return ""


def _engine_with(providers):
    eng = FuzzySearchEngine(platforms=[], timeout=1.0)
    eng.providers = list(providers)
    return eng


def test_search_runs_platforms_concurrently():
    """两个平台用 Barrier 互相等待：串行实现会抛 BrokenBarrierError 导致空结果"""
    barrier = threading.Barrier(2)
    a = _FakeProvider("平台A", ["凡人修仙传"], barrier=barrier)
    b = _FakeProvider("平台B", ["凡人修仙之仙界篇"], barrier=barrier)
    res = _engine_with([a, b]).search("凡人")

    titles = {r.title for r in res["results"]}
    assert titles == {"凡人修仙传", "凡人修仙之仙界篇"}, f"并发搜索丢结果: {titles}"
    assert res["platforms_searched"] == 2
    assert res["platforms_skipped"] == {}, f"并发不应产生跳过: {res['platforms_skipped']}"


def test_search_isolates_provider_exception():
    ok = _FakeProvider("好平台", ["剑来"])
    bad = _FakeProvider("坏平台", fail=True)
    res = _engine_with([ok, bad]).search("剑来")

    assert {r.title for r in res["results"]} == {"剑来"}
    assert "坏平台" in res["platforms_skipped"]
    assert res["platforms_skipped"]["坏平台"].startswith("意外错误"), \
        "平台异常应被隔离为可读错误，而不是整次搜索失败"


def test_search_keeps_provider_order():
    """结果合并顺序按 provider 注册顺序，排序后同分项仍稳定"""
    a = _FakeProvider("A", ["同分书甲"])
    b = _FakeProvider("B", ["同分书乙"])
    res = _engine_with([a, b]).search("同分书")
    platforms = [r.platform for r in res["results"]]
    assert platforms == ["A", "B"], f"同分结果顺序不稳定: {platforms}"


# ── 3. 配置钳制 ──

def test_config_clamps_new_options(monkeypatch):
    cases = [
        ("chapter_retries", 1, [("0", 0), ("2", 2), ("99", 5), ("-1", 0), ("abc", 1)]),
        ("tts_concurrency", 2, [("1", 1), ("3", 3), ("9", 4), ("0", 1), ("x", 2)]),
        ("search_concurrency", 3, [("1", 1), ("5", 5), ("50", 5), ("bad", 3)]),
    ]
    getters = {
        "chapter_retries": config.get_chapter_retries,
        "tts_concurrency": config.get_tts_concurrency,
        "search_concurrency": config.get_search_concurrency,
    }
    for key, _default, pairs in cases:
        getter = getters[key]
        for raw, want in pairs:
            monkeypatch.setattr(config, "get", lambda k, _raw=raw: _raw)
            assert getter() == want, f"{key}={raw!r} 应钳制为 {want}"
        assert key in config.DEFAULTS, f"{key} 未注册为配置项"
        assert key in config.DESCRIPTIONS, f"{key} 缺少说明文案"


# ── 4. 失败清单 ──

class _FakeSeqCrawler:
    """按章节号返回固定正文的假爬虫"""

    def __init__(self, failing=()):
        self.failing = set(failing)
        self.last_error = ""

    def fetch_chapter_robust(self, cm, retries=None):
        if cm.num in self.failing:
            self.last_error = "HTTP 503"
            return ""
        return "这是一段足够长的正文内容，用于验证落盘与失败清单。" * 3


def _seed_novel(title="失败清单书", chapters=3):
    nid = storage.upsert_novel({
        "title": title, "url": f"http://fake/{title}", "platform": "笔趣阁",
    })
    catalog = [ChapterMeta(num=i, title=f"第{i}章", url=f"http://fake/{i}.html")
               for i in range(1, chapters + 1)]
    storage.bulk_save_chapter_metas(nid, [(c.num, c.title, c.url) for c in catalog])
    return storage.get_novel_by_id(nid), catalog


def test_crawl_writes_and_clears_failure_list(tmp_db, fast_crawl):
    novel, catalog = _seed_novel()

    crawler = _FakeSeqCrawler(failing={2})
    success, failures = ns._crawl_and_save(crawler, novel, catalog, catalog)
    assert success == 2
    assert [f["num"] for f in failures] == [2]
    assert failures[0]["error"] == "HTTP 503"

    path = ns._failures_path(novel)
    assert path.exists(), "失败章节清单未落盘"
    assert ns.load_failures(novel)[0]["num"] == 2

    # 补爬成功后清单应被清理，避免长期误导
    crawler2 = _FakeSeqCrawler()
    success2, failures2 = ns._crawl_and_save(crawler2, novel, [catalog[1]], catalog)
    assert success2 == 1 and failures2 == []
    assert not path.exists(), "全部成功后应清理失败清单"


def test_load_failures_handles_broken_file(tmp_db):
    novel, _ = _seed_novel("坏清单书", chapters=1)
    path = ns._failures_path(novel)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json", encoding="utf-8")
    assert ns.load_failures(novel) == []


# ── 5. update 批量追更 ──

def test_update_batch_walks_all_tracking_novels(tmp_db, monkeypatch):
    for name in ("书甲", "书乙", "书丙"):
        storage.upsert_novel({"title": name, "url": f"http://fake/{name}", "platform": "笔趣阁"})

    seen = []

    def fake_update_one(novel):
        seen.append(novel["title"])
        return 1

    monkeypatch.setattr(ns, "_update_one", fake_update_one)
    ns.cmd_update(argparse.Namespace(book=None))

    assert sorted(seen) == sorted(["书甲", "书乙", "书丙"]), f"批量追更遍历异常: {seen}"


def test_update_with_book_only_touches_one(tmp_db, monkeypatch):
    for name in ("单本甲", "单本乙"):
        storage.upsert_novel({"title": name, "url": f"http://fake/{name}", "platform": "笔趣阁"})
    seen = []
    monkeypatch.setattr(ns, "_update_one", lambda n: seen.append(n["title"]) or 0)
    ns.cmd_update(argparse.Namespace(book="单本甲"))
    assert seen == ["单本甲"]


# ── 6. 阅读进度与续读 ──

def test_last_read_and_next_chapter(tmp_db, fast_crawl):
    nid = storage.upsert_novel({"title": "续读书", "url": "http://fake/cont", "platform": "笔趣阁"})
    for i in (1, 2, 3):
        storage.save_chapter_content(nid, i, f"第{i}章", "正文。" * 40, f"http://fake/cont/{i}")

    novel = storage.get_novel_by_id(nid)
    assert (novel["last_read_chapter"] or 0) == 0, "新书阅读进度应为 0"

    storage.set_last_read(nid, 1)
    assert storage.get_novel_by_id(nid)["last_read_chapter"] == 1
    assert storage.get_next_chapter(nid, 1)["chapter_num"] == 2
    assert storage.get_next_chapter(nid, 3) is None, "最后一章之后应返回 None"


def test_cmd_continue_advances_position(tmp_db, fast_crawl, capsys):
    nid = storage.upsert_novel({"title": "续读命令书", "url": "http://fake/c2", "platform": "笔趣阁"})
    for i in (1, 2):
        storage.save_chapter_content(nid, i, f"第{i}章", "正文。" * 40, f"http://fake/c2/{i}")
    storage.set_last_read(nid, 1)

    ns.cmd_continue(argparse.Namespace(book="续读命令书"))
    out = capsys.readouterr().out
    assert "第2章" in out, f"应续读第 2 章，实际输出: {out[:200]}"
    assert storage.get_novel_by_id(nid)["last_read_chapter"] == 2, "续读后应推进阅读位置"


# ── 7. EPUB 增强 ──

def test_epub_info_page_and_cover(tmp_db):
    pytest.importorskip("ebooklib")
    novel = {"id": 99, "title": "剑 & 魔 <传>", "author": "某作者",
             "platform": "笔趣阁", "status": "连载中",
             "description": "简介里含 <标签> 和 & 符号。", "total_words": 123456}
    chapters = [{"title": "第一章 起", "chapter_num": 1, "content": "正文。" * 20}]
    out = tmp_db / "info.epub"
    cover = b"\xff\xd8\xff\xe0" + b"\x00" * 2048

    assert ns.generate_epub(novel, chapters, out, cover_bytes=cover), "EPUB 生成失败"

    with zipfile.ZipFile(out) as zf:
        names = zf.namelist()
        info_name = next(n for n in names if n.endswith("info.xhtml"))
        info = zf.read(info_name).decode("utf-8")
        assert "作品信息" in info
        assert "&amp;" in info and "&lt;" in info, "作品信息页未转义特殊字符"
        assert "<标签>" not in info, "作品信息页含未转义标签"
        assert "images/cover.jpg" in " ".join(names), "封面未嵌入"
        assert any(n.endswith("chap_0001.xhtml") for n in names)


def test_download_cover_ignores_non_http():
    assert ns.download_cover("") is None
    assert ns.download_cover("file:///tmp/a.jpg") is None
    assert ns.download_cover(None) is None


# ── 8. list 聚合 ──

def test_list_uses_single_aggregate_query(tmp_db, fast_crawl):
    nid = storage.upsert_novel({"title": "聚合书", "url": "http://fake/agg", "platform": "笔趣阁"})
    storage.bulk_save_chapter_metas(nid, [(i, f"第{i}章", f"http://fake/agg/{i}") for i in (1, 2, 3)])
    storage.save_chapter_content(nid, 1, "第1章", "正文。" * 30, "http://fake/agg/1")

    rows = storage.list_novels_with_progress()
    row = next(r for r in rows if r["title"] == "聚合书")
    assert row["crawled_count"] == 1, f"已爬统计错误: {row['crawled_count']}"
    assert row["catalog_count"] == 3, f"目录统计错误: {row['catalog_count']}"

    ns.cmd_list(argparse.Namespace(all=False))  # 不应抛异常


# ── 9/10. 知识库全文检索与正文同步 ──

def test_local_kb_fulltext_search(tmp_path):
    from knowledge_sync import LocalKnowledgeAdapter, KnowledgeNote

    adapter = LocalKnowledgeAdapter(base_dir=str(tmp_path / "kb"))
    adapter.push(KnowledgeNote(title="凡人修仙传 资料", content="主角韩立，从山村出发。"))
    adapter.push(KnowledgeNote(title="另一本小说 资料", content="开篇写叶问在佛山学拳。"))
    adapter.push(KnowledgeNote(title="无关笔记", content="完全无关的内容。"))

    res = adapter.search("叶问")
    assert len(res) == 1, f"正文命中失败: {res}"
    assert res[0]["title"].endswith("资料")
    assert "叶问" in res[0]["snippet"], f"未返回命中片段: {res[0]['snippet']}"
    assert res[0]["score"] < 1.0, "正文命中权重应低于标题命中"

    titled = adapter.search("凡人")
    assert titled and titled[0]["title"].startswith("凡人修仙传"), "标题命中应排第一"
    assert titled[0]["score"] == 1.0


def test_local_kb_overwrites_same_title_with_new_content(tmp_path):
    """正文更新后重复同步不应堆积重复笔记（旧版用内容哈希归档，每同步一次多一份）"""
    from knowledge_sync import LocalKnowledgeAdapter, KnowledgeNote

    adapter = LocalKnowledgeAdapter(base_dir=str(tmp_path / "kb"))
    first = adapter.push(KnowledgeNote(title="《追更书》- 作者", content="第一版资料"))
    second = adapter.push(KnowledgeNote(title="《追更书》- 作者", content="第二版资料（已更新）"))

    assert first["key"] == second["key"], "同一标题应命中同一归档键"
    assert len(adapter.list_all()) == 1, "重复同步不应产生多条索引记录"
    assert len(list((tmp_path / "kb").glob("*.md"))) == 1, "磁盘上不应残留重复 md"
    assert "第二版资料" in (tmp_path / "kb").joinpath(Path(second["file"]).name).read_text(encoding="utf-8")


def test_kb_sync_builds_chapter_content():
    from knowledge_sync import KnowledgeSyncManager

    manager = KnowledgeSyncManager(adapters=[])
    content = manager._build_novel_content(
        {"title": "正文书", "author": "作者", "description": "一句话简介"},
        [{"chapter_num": 1, "title": "开端", "content": "第一章正文内容。"},
         {"chapter_num": 2, "title": "发展"}],
    )
    assert "## 章节正文（1 章）" in content, "带正文时应输出章节正文段"
    assert "第一章正文内容。" in content
    assert "### 第1章 开端" in content


def test_kb_tags_read_from_config(monkeypatch):
    from knowledge_sync import _resolve_tags

    monkeypatch.setattr(config, "get", lambda k: "自定义标签,测试" if k == "kb_novel_tags" else None)
    tags = _resolve_tags({"platform": "笔趣阁", "author": "某作者"})
    assert tags[:2] == ["自定义标签", "测试"], f"kb_novel_tags 未生效: {tags}"
    assert "笔趣阁" in tags and "某作者" in tags


# ── 11. 版本同步 ──

def test_version_is_230():
    import re
    skill_md = (_SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    m = re.search(r"^version:\s*([\d.]+)", skill_md, re.MULTILINE)
    assert m, "SKILL.md frontmatter 缺 version 字段"
    assert m.group(1) == "2.3.0", f"SKILL.md 版本未升级: {m.group(1)}"
    assert "v2.3.0" in ns.__doc__, "novel_scraper 文档应包含 v2.3.0"


def test_new_commands_registered():
    """新增命令必须可被 argparse 识别（写死清单，防止只加函数忘了注册）"""
    assert callable(getattr(ns, "cmd_continue", None)), "缺少 continue 命令实现"
    src = (_SKILL_ROOT / "scripts" / "novel_scraper.py").read_text(encoding="utf-8")
    for token in ('"continue": cmd_continue', '--with-content', 'sub.add_parser("continue"'):
        assert token in src, f"CLI 未注册: {token}"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v", "--tb=short"]))
