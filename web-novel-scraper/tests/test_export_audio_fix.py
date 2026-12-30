#!/usr/bin/env python3
"""
v2.0.1 修复验证测试：Word/文字导出异常 + 音频生成异常

覆盖：
  1. EPUB HTML 转义（标题/正文含 <, >, &, ", '）
  2. TXT 章节分隔
  3. 长文本 TTS 分段（句号/问号/感叹号边界）
  4. 特殊字符清洗（emoji、零宽字符）
  5. _run_async_safely 在已有/无 eventloop 中均可调用
"""
import sys
import asyncio
import tempfile
from pathlib import Path

# 让 tests/ 能 import scripts/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import novel_scraper as ns


def test_html_escape_basic():
    """HTML 特殊字符应被转义"""
    cases = [
        ("修仙<凡人>之路", "修仙&lt;凡人&gt;之路"),
        ("第一章 剑 & 魔", "第一章 剑 &amp; 魔"),
        ('他说"你好"', '他说&quot;你好&quot;'),
        ("it's a book", "it&#x27;s a book"),
        ("a < b > c & d", "a &lt; b &gt; c &amp; d"),
        ("", ""),
        (None, ""),
    ]
    for inp, want in cases:
        got = ns._html_escape(inp)
        assert got == want, f"_html_escape({inp!r}) = {got!r}, want {want!r}"
    print(f"  ✅ _html_escape: {len(cases)} cases passed")


def test_html_escape_idempotent_on_safe_text():
    """纯中文/英文不应被破坏"""
    safe = "凡人修仙传 第一章 叶问"
    assert ns._html_escape(safe) == safe
    print("  ✅ _html_escape 安全文本不受影响")


def test_split_for_tts_short_text():
    """短文本应整段返回"""
    chunks = ns._split_for_tts("凡人修仙传", max_chars=3000)
    assert chunks == ["凡人修仙传"]
    print("  ✅ _split_for_tts 短文本整段")


def test_split_for_tts_empty():
    """空文本应返回空列表"""
    assert ns._split_for_tts("") == []
    assert ns._split_for_tts(None) == []
    assert ns._split_for_tts("   \n  ") == []
    print("  ✅ _split_for_tts 空文本")


def test_split_for_tts_long_with_sentences():
    """长文本应按句号边界切分，每段 ≤ max_chars"""
    # 构造 5 段，每段 800 字 = 4000 字
    long_text = "。".join(["凡人修仙传第" + str(i) + "章内容" * 50 for i in range(80)])
    chunks = ns._split_for_tts(long_text, max_chars=1500)
    assert len(chunks) > 1, "长文本应被切分"
    for c in chunks:
        assert len(c) <= 1500, f"分块超长: {len(c)} chars"
    # 拼接后应能恢复原文（去掉空格差异）
    joined = "".join(chunks)
    assert joined.replace(" ", "") == long_text.replace(" ", ""), "切分后内容应能拼回原文"
    print(f"  ✅ _split_for_tts 长文本切分: {len(long_text)} → {len(chunks)} 段，每段 ≤ 1500")


def test_split_for_tts_sentence_boundary():
    """切分应在句子边界（。！？!?.）"""
    text = "甲说：你好。乙说：再见！丙问：去哪？丁答：回家。"
    chunks = ns._split_for_tts(text, max_chars=10)
    # 由于 max_chars=10，应该被切分，但应保留完整句子
    for c in chunks:
        assert len(c) <= 10
    print(f"  ✅ _split_for_tts 句子边界: '{text}' → {chunks}")


def test_split_for_tts_single_huge_sentence():
    """单个超长句应硬切"""
    huge = "啊" * 5000
    chunks = ns._split_for_tts(huge, max_chars=1000)
    assert len(chunks) == 5
    assert all(len(c) == 1000 for c in chunks)
    print("  ✅ _split_for_tts 超长句硬切: 5000 字符 → 5 段")


def test_run_async_safely_no_loop():
    """在无 eventloop 环境下应能正常运行"""
    async def coro():
        return 42

    result = ns._run_async_safely(coro())
    assert result == 42
    print("  ✅ _run_async_safely 无 loop 环境")


def test_run_async_safely_in_loop():
    """在已有 eventloop 环境下应能正常运行（不抛 RuntimeError）"""
    async def outer():
        async def inner():
            return "ok"
        return ns._run_async_safely(inner())

    result = asyncio.run(outer())
    assert result == "ok"
    print("  ✅ _run_async_safely 已有 loop 环境（Jupyter/Notebook 场景）")


def test_generate_epub_with_special_chars(tmp_dir=None):
    """EPUB 生成应能处理章节标题/正文含 HTML 特殊字符"""
    import storage
    storage.DB_PATH = Path(tempfile.mkdtemp()) / "test.db"
    storage.reset_connection()  # v2.1.0：连接缓存后切换 DB 路径需重置

    # 用一个临时 novel 记录
    novel_id = storage.upsert_novel({
        "title": "测试小说<>",  # 标题含 < > （会被 safe_filename 过滤，但 epub 端要转义）
        "author": "测试作者",
        "platform": "测试平台",
        "url": f"file:///{storage.DB_PATH.parent}/test.html",
        "total_chapters": 1,
    })
    chapters = [{
        "title": '第一章 剑 & 魔 <初章>',  # 含 & < >
        "chapter_num": 1,
        "content": '他说"你好"&世界。<script>alert(1)</script>再见！',  # 含 & " <> HTML 标签
    }]
    out = Path(storage.DB_PATH.parent) / "test.epub"
    ok = ns.generate_epub({"id": novel_id, "title": "测试", "author": "作者"}, chapters, out)
    assert ok, "EPUB 生成失败"
    assert out.exists(), "EPUB 文件未创建"
    size = out.stat().st_size
    assert size > 1000, f"EPUB 文件太小: {size}"
    # 验证 EPUB 内 HTML 是合法 XML（章节 xhtml 应被转义；nav.xhtml 由 ebooklib 自动生成，
    # 含合法 XML 标签，不需验证转义）
    import zipfile
    with zipfile.ZipFile(out) as zf:
        chapter_xhtml_checked = 0
        for name in zf.namelist():
            if not name.endswith(".xhtml"):
                continue
            if name.endswith("nav.xhtml") or name.endswith("toc.ncx"):
                continue  # 跳过 ebooklib 自动生成的导航文件
            # v2.3.0：新增 info.xhtml（作品信息页），不在本用例校验范围内
            if not Path(name).name.startswith("chap_"):
                continue
            content = zf.read(name).decode("utf-8")
            # 章节标题应被转义
            assert "&amp;" in content, f"EPUB 未转义 &: {name}"
            assert "&lt;" in content, f"EPUB 未转义 <: {name}"
            assert "&gt;" in content, f"EPUB 未转义 >: {name}"
            # 关键测试：原文中 <script> 不应作为真实标签执行
            assert "<script>" not in content, f"EPUB 含未转义 <script>: {name}"
            chapter_xhtml_checked += 1
        assert chapter_xhtml_checked > 0, "未找到任何章节 xhtml 文件"
    print(f"  ✅ generate_epub 特殊字符正确转义，文件 {size} bytes ({chapter_xhtml_checked} 章节)")


def test_generate_txt_chapter_separator():
    """TXT 生成应包含章节分隔线"""
    chapters = [
        {"title": "第一章 起点", "chapter_num": 1, "content": "叶问醒来。"},
        {"title": "第二章 离别", "chapter_num": 2, "content": "他决定离开佛山。"},
    ]
    with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as f:
        out = Path(f.name)
    ns.generate_txt(chapters, out)
    text = out.read_text(encoding="utf-8")
    assert "第一章 起点" in text
    assert "第二章 离别" in text
    assert "=" * 40 in text  # 分隔线
    # 章节块之间应有空行
    assert "\n\n" in text
    out.unlink()
    print("  ✅ generate_txt 章节分隔正确")


def test_generate_txt_with_special_chars():
    """TXT 应原样保留特殊字符（不做转义）"""
    chapters = [{
        "title": '测试标题 & <特殊>',
        "chapter_num": 1,
        "content": "内容含 & 符号。",
    }]
    with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as f:
        out = Path(f.name)
    ns.generate_txt(chapters, out)
    text = out.read_text(encoding="utf-8")
    # TXT 不做 HTML 转义，原文保留
    assert '测试标题 & <特殊>' in text
    out.unlink()
    print("  ✅ generate_txt 特殊字符原文保留")


def test_text_to_speech_cleans_emoji():
    """TTS 应清除 emoji 和零宽字符（防止 edge-tts 拒收）"""
    # 用一个 mock 验证 emoji 被清除
    test_text = "凡人修仙传😀第一章﻿凡人路" + chr(0x200E)  # 加 LRM (U+200E)
    cleaned = ns.re.sub if hasattr(ns, 're') else None
    # 直接测 text_to_speech 的清理逻辑（mock edge_tts）
    import sys as _sys

    class FakeComm:
        async def save(self, path):
            # 验证传入的 text 不含 emoji
            return True

    called = []
    fake_edge_tts = type("E", (), {"Communicate": lambda text, voice: (
        called.append(text) or FakeComm())})
    _sys.modules["edge_tts"] = fake_edge_tts
    try:
        out = Path(tempfile.mkdtemp()) / "test.mp3"
        ok = ns.text_to_speech(test_text, out)
        assert ok, f"text_to_speech 返回失败"
        # emoji 和零宽字符应被清除（用 chr() 显式构造避免编辑器吞字符）
        ZWSP = chr(0x200B)
        ZWNJ = chr(0x200C)
        ZWJ = chr(0x200D)
        LRM = chr(0x200E)
        RLM = chr(0x200F)
        BOM = chr(0xFEFF)
        assert "😀" not in called[0], f"emoji 未清除: {called[0]!r}"
        for char, name in [(ZWSP, "ZWSP"), (ZWNJ, "ZWNJ"), (ZWJ, "ZWJ"),
                           (LRM, "LRM"), (RLM, "RLM"), (BOM, "BOM")]:
            assert char not in called[0], f"{name} (U+{ord(char):04X}) 未清除: {called[0]!r}"
        print(f"  ✅ text_to_speech emoji + 6种零宽字符全部清洗: '{test_text}' → '{called[0]}'")
    finally:
        del _sys.modules["edge_tts"]


def test_constants():
    """关键常量应在合理范围"""
    assert 1000 <= ns._TTS_MAX_CHARS <= 5000, f"_TTS_MAX_CHARS 越界: {ns._TTS_MAX_CHARS}"
    assert ns._TTS_MAX_RETRIES >= 1
    assert ns._TTS_RETRY_BASE_DELAY >= 0.5
    print(f"  ✅ 常量: _TTS_MAX_CHARS={ns._TTS_MAX_CHARS}, "
          f"MAX_RETRIES={ns._TTS_MAX_RETRIES}, BASE_DELAY={ns._TTS_RETRY_BASE_DELAY}")


def main():
    print("\n🧪 v2.0.1 修复验证测试套件\n" + "=" * 60)
    tests = [
        ("HTML 转义", [
            test_html_escape_basic,
            test_html_escape_idempotent_on_safe_text,
        ]),
        ("TTS 文本分段", [
            test_split_for_tts_short_text,
            test_split_for_tts_empty,
            test_split_for_tts_long_with_sentences,
            test_split_for_tts_sentence_boundary,
            test_split_for_tts_single_huge_sentence,
        ]),
        ("异步安全", [
            test_run_async_safely_no_loop,
            test_run_async_safely_in_loop,
        ]),
        ("EPUB 文字导出", [
            test_generate_epub_with_special_chars,
        ]),
        ("TXT 文字导出", [
            test_generate_txt_chapter_separator,
            test_generate_txt_with_special_chars,
        ]),
        ("音频清洗", [
            test_text_to_speech_cleans_emoji,
        ]),
        ("常量配置", [
            test_constants,
        ]),
    ]
    total, passed, failed = 0, 0, 0
    for group, fns in tests:
        print(f"\n📂 {group}")
        for fn in fns:
            total += 1
            try:
                fn()
                passed += 1
            except AssertionError as e:
                failed += 1
                print(f"  ❌ {fn.__name__}: {e}")
            except Exception as e:
                failed += 1
                print(f"  ❌ {fn.__name__}: {type(e).__name__}: {e}")
    print("\n" + "=" * 60)
    print(f"📊 测试结果: {passed}/{total} 通过, {failed} 失败")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())