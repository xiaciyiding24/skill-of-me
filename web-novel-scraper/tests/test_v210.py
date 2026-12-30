#!/usr/bin/env python3
"""
v2.1.0 优化升级回归测试

覆盖：
  1. 章节范围解析去重（防重复导出/爬取）
  2. 连续前缀进度语义（失败章节不再被 update 永久跳过）
  3. download/tts 章节范围「章节号优先、位置退化」筛选
  4. DB 连接复用与重置
  5. 单章爬取重试（空响应/过短自动重试一次）
  6. TTS 失败清理不完整音频 + 已有音频跳过复用
  7. 并发配置钳制
  8. 搜索解析器 lxml 缺失降级（离线解析验证）
  9. 交付守卫：零 .pyc/__pycache__/.pytest_cache 残留 + 全脚本字节码防护
 10. 版本同步（SKILL.md frontmatter ↔ novel_scraper 文档）
"""
import argparse
import sys
import tempfile
from pathlib import Path

# 让 tests/ 能 import scripts/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import config
import crawlers
import storage
import ui
import novel_scraper as ns
from crawlers import ChapterMeta
from search_engine import BiqugeSearchProvider

_SKILL_ROOT = Path(__file__).resolve().parent.parent


# ── 1. 章节范围解析去重 ──

def test_parse_chapter_range_dedup():
    """重叠范围 '1-3,2-4' 应去重保序，防止重复导出/爬取"""
    assert ui.parse_chapter_range("1-3,2-4", 10) == [1, 2, 3, 4]
    assert ui.parse_chapter_range("5,5,5", 10) == [5]
    assert ui.parse_chapter_range("1-10,3", 5) == [1, 2, 3, 4, 5]
    assert ui.parse_chapter_range("3,1-2", 5) == [3, 1, 2]  # 保序
    assert ui.parse_chapter_range("8-20", 10) == [8, 9, 10]  # 越界截断


# ── 2. 连续前缀进度 ──

def test_contiguous_progress_gap_stops():
    """中间有缺口时进度只推进到缺口前"""
    assert ns._contiguous_progress({1, 2, 3, 4, 5}, {1, 2, 3}) == 3
    assert ns._contiguous_progress({1, 2, 3, 4, 5}, {1, 2, 4, 5}) == 2  # 3 失败
    assert ns._contiguous_progress({1, 2, 3}, set()) == 0
    assert ns._contiguous_progress({1, 2, 3}, {1, 2, 3}) == 3


def test_contiguous_progress_floor_kept():
    """已有进度（floor）不会因扫描缺口被倒退"""
    assert ns._contiguous_progress({1, 2, 3, 4, 5}, {1, 2}, floor=4) == 4
    assert ns._contiguous_progress({1, 2, 3}, {1, 2, 3}, floor=1) == 3


# ── 3. 章节筛选：章节号优先，位置退化 ──

def test_filter_chapters_by_chapter_num():
    """spec 命中章节号时按章节号筛选（与 crawl 语义一致）"""
    chapters = [{"chapter_num": 100}, {"chapter_num": 101}, {"chapter_num": 102}]
    sel = ns._filter_chapters_by_spec(chapters, "100-101")
    assert [c["chapter_num"] for c in sel] == [100, 101]


def test_filter_chapters_position_fallback():
    """章节号全部未命中时退化为位置序号（兼容只爬了 100-200 后导出前几章）"""
    chapters = [{"chapter_num": 100}, {"chapter_num": 101}, {"chapter_num": 102}]
    sel = ns._filter_chapters_by_spec(chapters, "1-2")
    assert [c["chapter_num"] for c in sel] == [100, 101]


def test_filter_chapters_none_spec():
    chapters = [{"chapter_num": 1}, {"chapter_num": 2}]
    assert ns._filter_chapters_by_spec(chapters, None) == chapters
    assert ns._filter_chapters_by_spec([], "1-5") == []


# ── 4. DB 连接复用 ──

def test_db_connection_reuse():
    """get_db 应复用同一连接（性能优化），reset_connection 后可重开"""
    old_path, old_conn = storage.DB_PATH, storage._CONN
    try:
        storage.DB_PATH = Path(tempfile.mkdtemp()) / "reuse.db"
        storage.reset_connection()
        c1 = storage.get_db()
        c2 = storage.get_db()
        assert c1 is c2, "连接应被复用"
        storage.reset_connection()
        c3 = storage.get_db()
        assert c3 is not c1, "reset 后应新开连接"
    finally:
        storage.reset_connection()
        storage.DB_PATH = old_path
        storage._CONN = old_conn


# ── 5. 单章爬取重试 ──

class _FakeCrawler(crawlers.BaseContentCrawler):
    """按序列返回正文的假爬虫，用于验证重试"""
    platform_name = "假"

    def __init__(self, seq):
        super().__init__(delay=0)
        self.seq = list(seq)
        self.calls = 0

    def fetch_chapter(self, chapter_meta):
        self.calls += 1
        if self.seq:
            return self.seq.pop(0)
        return "正文内容足够长。" * 10


def test_fetch_chapter_robust_retries_on_empty():
    """首次空响应应自动重试一次并成功"""
    long_content = "这是足够长的正文内容，用于测试重试机制的成功路径，必须超过五十个字符阈值。" * 2
    fc = _FakeCrawler(["", long_content])
    cm = ChapterMeta(num=1, title="第1章", url="http://fake/1.html")
    content = fc.fetch_chapter_robust(cm)
    assert len(content) > 50, "重试后应拿到正文"
    assert content == long_content
    assert fc.calls == 2, f"应重试 1 次，实际调用 {fc.calls} 次"


def test_fetch_chapter_robust_gives_up_after_retry():
    """重试后仍失败应返回空串（不再无限重试）"""
    fc = _FakeCrawler(["", ""])
    cm = ChapterMeta(num=1, title="第1章", url="http://fake/1.html")
    content = fc.fetch_chapter_robust(cm)
    assert content == ""
    assert fc.calls == 2, "首次 + 1 次重试后放弃"


# ── 6. TTS 失败清理 + 已有音频跳过 ──

def test_tts_failure_cleans_partial_file(monkeypatch):
    """TTS 失败时应删除不完整音频，避免下次被误认为已生成"""
    class _FailComm:
        def __init__(self, text, voice):
            pass

        async def save(self, path):
            # 模拟 edge-tts 写入部分内容后抛错
            Path(path).write_bytes(b"\xff\xfb\x90\x00partial")
            raise RuntimeError("模拟网络中断")

    monkeypatch.setitem(sys.modules, "edge_tts",
                        type("E", (), {"Communicate": _FailComm}))
    monkeypatch.setattr(ns, "_TTS_RETRY_BASE_DELAY", 0.01)  # 加速重试退避

    out = Path(tempfile.mkdtemp()) / "fail.mp3"
    ok = ns.text_to_speech("测试文本，用于验证失败清理。", out)
    assert not ok, "合成应失败"
    assert not out.exists(), "失败后不完整音频应被清理"


def test_cmd_tts_skips_existing_audio(monkeypatch, tmp_path):
    """已有音频应直接复用，不再调用 TTS（--force 除外）"""
    old_path, old_conn = storage.DB_PATH, storage._CONN
    try:
        storage.DB_PATH = tmp_path / "skip.db"
        storage.reset_connection()
        storage.set_setting("output_dir", str(tmp_path / "novels"))

        novel_id = storage.upsert_novel({
            "title": "跳过测试书", "url": "http://fake/skip", "platform": "笔趣阁",
        })
        storage.save_chapter_content(novel_id, 1, "第一章", "正文内容。" * 30,
                                     "http://fake/skip/c1")
        # 预置已有音频
        audio_dir = tmp_path / "novels" / "跳过测试书" / "audio"
        audio_dir.mkdir(parents=True)
        mp3 = audio_dir / "0001_第一章.mp3"
        mp3.write_bytes(b"ID3" + b"\x00" * 100)

        called = []

        class _SpyComm:
            def __init__(self, text, voice):
                called.append(text)

            async def save(self, path):
                Path(path).write_bytes(b"audio")

        monkeypatch.setitem(sys.modules, "edge_tts",
                            type("E", (), {"Communicate": _SpyComm}))

        ns.cmd_tts(argparse.Namespace(book="跳过测试书", chapters=None, voice=None,
                                      merge=False, output=None, force=False))
        assert not called, f"已有音频不应重新生成，但 TTS 被调用了 {len(called)} 次"
        ch = storage.get_chapter_by_num(novel_id, 1)
        assert ch["is_listened"] == 1, "复用已有音频也应标记已听"
    finally:
        storage.reset_connection()
        storage.DB_PATH = old_path
        storage._CONN = old_conn


# ── 7. 并发配置钳制 ──

def test_concurrency_clamped(monkeypatch):
    cases = [("1", 1), ("3", 3), ("8", 8), ("99", 8), ("0", 1), ("-2", 1), ("abc", 3)]
    for raw, want in cases:
        monkeypatch.setattr(config, "get", lambda k, _raw=raw: _raw)
        assert config.get_concurrency() == want, f"concurrency={raw!r} 应钳制为 {want}"
    assert "concurrency" in config.DEFAULTS, "concurrency 应注册为配置项"


# ── 8. 搜索解析离线验证（含 lxml 降级路径） ──

def test_biquge_search_parse_offline():
    """笔趣阁搜索结果解析（离线，lxml 或降级解析器均可工作）"""
    html = """
    <html><body>
    <div class="result-item">
      <a href="/book/123/">凡人修仙传</a>
      <span class="author">忘语</span>
    </div>
    <div class="result-item">
      <a href="/book/456/">凡人修仙之仙界篇</a>
    </div>
    </body></html>
    """
    p = BiqugeSearchProvider()
    p._mirror = {"base": "https://www.example.la",
                 "search_url": "https://www.example.la/s?q={query}",
                 "encoding": "utf-8"}
    results = p._parse_results(html, "凡人", 5)
    assert len(results) >= 1, "应解析出结果"
    assert results[0].title == "凡人修仙传"
    assert results[0].url.startswith("https://www.example.la"), "URL 应拼接 base"


# ── 9. 交付守卫 ──

def _session_start() -> float:
    import os
    try:
        return float(os.environ.get("WNS_SESSION_START", "0"))
    except ValueError:
        return 0.0


def _is_session_artifact(p: Path) -> bool:
    """会话内被 pytest 强制生成的产物（由会话结束清理兜底），不算历史残留"""
    try:
        return p.stat().st_mtime >= _session_start() - 1.0
    except OSError:
        return False


def test_no_pyc_or_cache_in_package():
    """交付包内不应有历史遗留的 .pyc / __pycache__ / .pytest_cache"""
    offenders = []
    for p in _SKILL_ROOT.rglob("*.pyc"):
        if not _is_session_artifact(p):
            offenders.append(str(p))
    for name in ("__pycache__", ".pytest_cache"):
        for p in _SKILL_ROOT.rglob(name):
            if p.is_dir() and not _is_session_artifact(p):
                offenders.append(str(p))
    assert not offenders, f"发现缓存残留: {offenders}"


def test_all_scripts_have_bytecode_guard():
    """所有 scripts/*.py 都应有 sys.dont_write_bytecode 防护"""
    scripts = list((_SKILL_ROOT / "scripts").glob("*.py"))
    assert len(scripts) >= 6, f"脚本数量异常: {len(scripts)}"
    missing = [p.name for p in scripts
               if "dont_write_bytecode" not in p.read_text(encoding="utf-8")]
    assert not missing, f"缺少字节码防护的脚本: {missing}"


# ── 10. 版本同步 ──

def test_version_synced_with_skill_md():
    """novel_scraper 文档版本应与 SKILL.md frontmatter 一致"""
    import re
    skill_md = (_SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    m = re.search(r"^version:\s*([\d.]+)", skill_md, re.MULTILINE)
    assert m, "SKILL.md frontmatter 缺 version 字段"
    ver = m.group(1)
    assert f"v{ver}" in ns.__doc__, f"novel_scraper 文档应包含 v{ver}"
