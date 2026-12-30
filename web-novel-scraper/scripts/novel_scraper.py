#!/usr/bin/env python3
"""
全网网文爬虫与阅读管家 v2.3.0 - 主 CLI

全链路：发现(搜索) → 添加(add-novel) → 爬取正文(crawl) → 导出(download) / 听书(tts) / 知识库同步(kb-sync)
一键流程：listen / wizard / continue

混合平台策略：笔趣阁聚合站爬正文（主力）+ 起点/纵横爬元信息 + 可选 Playwright + 69shu + 番茄小说。

v2.3.0 优化/新增：
  - 性能：搜索多平台并发（3 并发，≈省一半等待）；TTS 章节并发合成（默认 2）；
          list 改单条聚合 SQL（书架 N 本从 N 次查询降到 1 次）
  - 修复：listen 误用书名片段反查失败并关闭共享 DB 连接（新增 get_novel_by_url）
  - 新增：update 不限单本（--book 可选，无参=批量追更全部书架）
  - 新增：阅读进度记录 + continue 自动续读下一章
  - 新增：EPUB 封面/作品信息页/元数据；爬取失败清单落盘 + 结束复盘提示
  - 新增：本地知识库全文检索（标题+正文，带命中片段）；kb-sync 支持章节范围/正文同步
  - 新增配置：chapter_retries / tts_concurrency / search_concurrency

v2.2.0 新增：
  - 知识库同步：IMA/Dify/本地适配器，支持将小说同步到主流知识库
  - 爬取源扩展：新增 69shu.pro、biquge.tv、biquge.info 镜像
  - 番茄小说正式支持：FanqieCrawler（需 Playwright）
  - 配置项：kb_adapter/kb_auto_sync/kb_novel_tags

v2.1.0 优化/修复：
  - 性能：章节正文线程池并发爬取（默认 3 并发，约 3× 提速）；DB 连接复用（每章 5 次连接 → 0）
  - 修复：爬取进度改为"连续前缀"语义，失败章节不再被 update 永久跳过；单章失败自动重试 1 次
  - 修复：tts 跳过已生成的音频（--force 强制重生成），失败不再残留不完整 mp3 导致下次误跳过
  - 修复：download/tts 章节范围优先按"章节号"匹配（与 crawl 一致）；重叠范围去重防重复导出/爬取
  - 修复：搜索解析器 lxml 缺失时降级，不再崩溃；全部脚本补 .pyc 防护

v2.0.1 修复：
  - Word/EPUB 文字导出：HTML 特殊字符 (<, >, &, ", ') 转义 + 中文 CSS 样式
  - 音频生成：长文本按句子边界分段 + 网络失败指数退避重试 + Jupyter eventloop 兼容
"""
import sys
sys.dont_write_bytecode = True  # 禁止生成 .pyc/__pycache__（交付防护）

import argparse
import asyncio
import html as html_lib
import json
import re
from pathlib import Path

import storage
import config
import ui
import crawlers
from crawlers import (BiqugeCrawler, QidianCatalogCrawler, ZonghengCrawler,
                      GenericCrawler, PlaywrightCrawler, detect_platform,
                      get_crawler, BIQUGE_MIRRORS, test_mirror, ChapterMeta,
                      make_soup, HAS_BS4)
from search_engine import FuzzySearchEngine, ALL_PLATFORMS


# ── HTML 安全转义（v2.0.1 修复 Word 文字导出 Bug）──
def _html_escape(text):
    """转义 HTML 特殊字符 (<, >, &, ", ')，避免破坏 EPUB/HTML 结构。

    修复前：章节标题含 "<"、">"、"&" 会让 Word/EPUB 阅读器显示乱码或整章丢失。
    """
    return html_lib.escape(text or "", quote=True)


# ── 文本分段（用于 TTS 长文本分段）──
_SENTENCE_SPLIT = re.compile(r'(?<=[。！？!?\.])\s*')


def _split_for_tts(text, max_chars=3000):
    """按句子边界切分长文本，每段 ≤ max_chars 字符。

    edge-tts 单次请求有 ~4096-10000 字符上限（实测），长章节会失败。
    修复前：text_to_speech 整段传入，> 5000 字符章节会 NoAudioReceived 失败。
    """
    text = text or ""
    if len(text) <= max_chars:
        return [text] if text.strip() else []
    parts, cur = [], ""
    for sent in _SENTENCE_SPLIT.split(text):
        sent = sent.strip()
        if not sent:
            continue
        # 单句超长：硬切
        while len(sent) > max_chars:
            parts.append(sent[:max_chars])
            sent = sent[max_chars:]
        # 累加超阈值则开新段
        if len(cur) + len(sent) > max_chars:
            if cur:
                parts.append(cur)
            cur = sent
        else:
            cur = (cur + sent) if cur else sent
    if cur:
        parts.append(cur)
    return parts


# ── 爬取进度与章节筛选（v2.1.0 修复）──
def _contiguous_progress(catalog_nums, downloaded_nums, floor=0):
    """连续爬取进度：目录起始章到 n 全部已下载时的最大 n。

    修复 Bug：v2.0.x 直接取 max(本次尝试的章节号)，中间有失败章时 update 会因
    `chapter_num > last_crawled` 永远跳过失败章（数据丢失）。改为只推进连续段。
    """
    progress = floor
    for n in sorted(catalog_nums):
        if n in downloaded_nums:
            progress = max(progress, n)
        else:
            break
    return progress


def _filter_chapters_by_spec(chapters, spec):
    """按范围筛选章节：优先按章节号匹配（与 crawl 语义一致）；一个都没命中时
    退化为按已爬列表的位置序号匹配（兼容旧行为，如只爬了 100-200 后导出前 10 章）。
    """
    if not spec or not chapters:
        return list(chapters)
    max_num = max(int(c["chapter_num"]) for c in chapters)
    nums = set(ui.parse_chapter_range(spec, max(max_num, len(chapters))))
    sel = [c for c in chapters if int(c["chapter_num"]) in nums]
    if sel:
        return sel
    pos = set(ui.parse_chapter_range(spec, len(chapters)))
    return [c for i, c in enumerate(chapters, 1) if i in pos]


# ── 元信息解析 ──
def parse_novel_meta(url, html_text, platform):
    """从详情页 HTML 解析小说元信息（书名/作者/简介）"""
    info = {"platform": platform, "url": url, "catalog_url": url}

    if platform == "起点中文网":
        info.update(QidianCatalogCrawler().parse_meta(url, html_text))
        if not info.get("title"):
            info["title"] = url.rstrip('/').split('/')[-1][:30]
        return info

    if platform == "笔趣阁" and HAS_BS4:
        soup = make_soup(html_text)
        h1 = soup.select_one("#info h1, .info h1, h1")
        if h1:
            info["title"] = h1.get_text(strip=True)
        # 作者：支持"作者：""作 者："（含空格）等多种写法
        for sel in ["#info p", ".info p", ".author", "#author", "meta[name=author]"]:
            node = soup.select_one(sel)
            if not node:
                continue
            text = node.get("content") or node.get_text(" ", strip=True)
            m = re.search(r'作\s*者\s*[：:]\s*(.+)', text)
            if m:
                author = re.split(r'\s+(?:状态|分类|字数|类型|更新|最后|点击|最新)', m.group(1))[0].strip()
                if author:
                    info["author"] = author
                    break
            elif "作者" not in text and "作 " not in text and len(text) < 20:
                info["author"] = text
                break
        intro = soup.select_one("#intro, .intro, #bookintro, .description")
        if intro:
            intro_text = intro.get_text(" ", strip=True)
            # 去掉导航性文字
            intro_text = re.sub(r'手机阅读.*?(?:免费阅读|全文阅读)\s*', '', intro_text)
            info["description"] = intro_text[:500]
    elif HAS_BS4:
        # 通用解析
        soup = make_soup(html_text)
        h1 = soup.select_one("h1")
        if h1:
            info["title"] = h1.get_text(strip=True)
        author_node = soup.select_one("meta[name=author]")
        if author_node:
            info["author"] = author_node.get("content", "").strip()
        else:
            for sel in [".author", ".info .author", "#author"]:
                node = soup.select_one(sel)
                if node:
                    info["author"] = node.get_text(strip=True)
                    break
        for sel in [".intro", ".description", "#intro", "#desc", "#bookintro"]:
            node = soup.select_one(sel)
            if node:
                info["description"] = node.get_text(" ", strip=True)[:500]
                break

    if not info.get("title"):
        info["title"] = url.rstrip('/').split('/')[-1][:30] or "未知书名"
    return info


# ── EPUB 生成（v2.0.1 修复：HTML 转义 + 中文样式）──
EPUB_CSS = """
@namespace epub "http://www.idpf.org/2007/ops";
body { font-family: "Microsoft YaHei", "PingFang SC", "Hiragino Sans GB", sans-serif;
       line-height: 1.7; margin: 1em; }
h1, h2 { font-family: "Microsoft YaHei", "PingFang SC", sans-serif;
         page-break-before: always; }
h2 { font-size: 1.3em; color: #333; border-bottom: 1px solid #ccc;
     padding-bottom: 0.3em; }
p { text-indent: 2em; margin: 0.4em 0; }
"""


def generate_epub(novel, chapters_with_content, output_path, cover_bytes=None):
    """生成 EPUB；chapters_with_content = [{title, chapter_num, content}]

    v2.0.1 修复：HTML 特殊字符 (<, >, &, ", ') 全部转义，避免破坏结构。
                 增加中文 CSS 样式（字体/行距/段落缩进），Word/阅读器排版更美观。
    v2.3.0 增强：新增「作品信息」页（书名/作者/平台/字数/简介）与封面图，
                 并写入 dc:description / dc:publisher 元数据，阅读器书架更完整。
    """
    try:
        from ebooklib import epub
        book = epub.EpubBook()
        book.set_identifier(f"novel-{_row_get(novel, 'id', 0)}-{len(chapters_with_content)}")
        book.set_title(novel["title"])
        book.set_language('zh-CN')
        author = _row_get(novel, "author")
        platform = _row_get(novel, "platform")
        description = _row_get(novel, "description")
        if author:
            book.add_author(author)
        if description:
            book.add_metadata('DC', 'description', description)
        if platform:
            book.add_metadata('DC', 'publisher', platform)

        # 注入中文 CSS 样式
        css_item = epub.EpubItem(
            uid="style",
            file_name="style/main.css",
            media_type="text/css",
            content=EPUB_CSS,
        )
        book.add_item(css_item)

        # 封面（可选）：作为图片资源嵌入作品信息页
        cover_item = None
        if cover_bytes:
            cover_item = epub.EpubItem(
                uid="cover-img", file_name="images/cover.jpg",
                media_type="image/jpeg", content=cover_bytes,
            )
            book.add_item(cover_item)

        spine = ['nav']
        toc = []

        # 作品信息页（v2.3.0）：方便阅读器里直接看到简介与来源
        info_page = _build_epub_info_page(novel, len(chapters_with_content),
                                          has_cover=cover_item is not None, epub=epub)
        info_page.add_item(css_item)
        book.add_item(info_page)
        spine.append(info_page)
        toc.append(info_page)

        for ch in chapters_with_content:
            # 修复 Bug：转义标题和正文中可能含的 <, >, &, ", ' 等 HTML 特殊字符
            safe_title = _html_escape(ch["title"])
            paragraphs = (ch["content"] or "").split('\n')
            html_body = "".join(
                f"<p>{_html_escape(p.strip())}</p>"
                for p in paragraphs if p.strip()
            )
            c = epub.EpubHtml(title=safe_title,
                              file_name=f"chap_{int(ch['chapter_num']):04d}.xhtml",
                              lang='zh-CN')
            c.content = f"<h2>{safe_title}</h2>{html_body}"
            # 关联 CSS
            c.add_item(css_item)
            book.add_item(c)
            spine.append(c)
            toc.append(c)

        book.toc = tuple(toc)
        book.add_item(epub.EpubNcx())
        book.add_item(epub.EpubNav())
        book.spine = spine

        output_path.parent.mkdir(parents=True, exist_ok=True)
        epub.write_epub(str(output_path), book)
        return True
    except ImportError:
        ui.error("缺少依赖: ebooklib 未安装")
        ui.info("运行: pip install ebooklib")
        return False
    except Exception as e:
        ui.error(f"EPUB 生成失败: {e}")
        return False


def _row_get(row, key, default=""):
    """兼容 sqlite3.Row 与 dict 的取值（EPUB 元数据用）"""
    try:
        if key in row.keys():
            return row[key] or default
    except AttributeError:
        if isinstance(row, dict):
            return row.get(key) or default
    return default


def _build_epub_info_page(novel, chapter_count, has_cover=False, epub=None):
    """构建「作品信息」XHTML 页（v2.3.0）"""
    title = _row_get(novel, "title", "未知书名")
    author = _row_get(novel, "author") or "未知"
    platform = _row_get(novel, "platform") or "未知"
    status = _row_get(novel, "status") or "连载中"
    description = _row_get(novel, "description") or ""
    words = _row_get(novel, "total_words", 0)

    parts = [f"<h2>{_html_escape(title)}</h2>",
             f"<p>作者：{_html_escape(author)}</p>",
             f"<p>来源：{_html_escape(platform)}</p>",
             f"<p>状态：{_html_escape(status)}</p>",
             f"<p>本书收录：{chapter_count} 章" +
             (f" / 约 {int(words) // 10000} 万字" if words else "") + "</p>"]
    if has_cover:
        parts.insert(0, '<p><img src="images/cover.jpg" alt="封面" /></p>')
    if description:
        parts.append("<h2>简介</h2>")
        parts.extend(f"<p>{_html_escape(p.strip())}</p>"
                     for p in description.split('\n') if p.strip())

    page = epub.EpubHtml(title="作品信息", file_name="info.xhtml", lang='zh-CN')
    page.content = "".join(parts)
    return page


def download_cover(cover_url, timeout=10):
    """下载封面图片字节（失败返回 None，不影响导出）。v2.3.0 新增。"""
    if not cover_url or not str(cover_url).lower().startswith(("http://", "https://")):
        return None
    import ssl
    import urllib.request
    try:
        req = urllib.request.Request(cover_url, headers={"User-Agent": "Mozilla/5.0"})
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        proxy = config.get_proxy()
        if proxy:
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler(proxy),
                urllib.request.HTTPSHandler(context=ctx))
        else:
            opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx))
        with opener.open(req, timeout=timeout) as resp:
            data = resp.read()
        return data if len(data) > 1024 else None
    except Exception:
        return None


def generate_txt(chapters_with_content, output_path):
    """生成 TXT；章节之间留一行空行，便于阅读"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    blocks = []
    for ch in chapters_with_content:
        sep = '=' * 40
        blocks.append(f"{sep}\n{ch['title']}\n{sep}\n\n{ch['content'] or '(无内容)'}\n")
    # 用 \n\n 在章节块之间再插一行空行，便于阅读
    output_path.write_text("\n".join(blocks), encoding="utf-8")
    return True


# ── TTS（v2.0.1 修复：长文本分段 + 重试 + 异步安全）──
_TTS_MAX_CHARS = 3000          # edge-tts 单次安全字符数（实测 ≤ 4096）
_TTS_MAX_RETRIES = 3           # 网络失败重试次数
_TTS_RETRY_BASE_DELAY = 1.5    # 重试退避基数（秒）

# 零宽/不可见字符列表（防止 edge-tts 拒收）
# 零宽/不可见字符列表（防止 edge-tts 拒收）
# 用 chr() 显式构造，避免 Python 自动拼接相邻字符串字面量导致 U+200B 丢失
ZW_CHARS = tuple(
    chr(c) for c in (
        0x200B,  # ZERO WIDTH SPACE
        0x200C,  # ZERO WIDTH NON-JOINER
        0x200D,  # ZERO WIDTH JOINER
        0x200E,  # LEFT-TO-RIGHT MARK
        0x200F,  # RIGHT-TO-LEFT MARK
        0xFEFF,  # BOM / ZERO WIDTH NO-BREAK SPACE
        0x00AD,  # SOFT HYPHEN
        0x2060,  # WORD JOINER
        0x2028,  # LINE SEPARATOR
        0x2029,  # PARAGRAPH SEPARATOR
    )
)


def _run_async_safely(coro):
    """在已有 eventloop 中也能安全运行的 async 执行器。

    修复 Bug：在 Jupyter/Notebook 等已运行 eventloop 的环境调用 asyncio.run() 会抛
    RuntimeError。这里检测是否在 loop 中，若是则在新线程中跑 asyncio.run，
    避免在正在运行的 loop 上嵌套 run_until_complete（Python 3.10+ 也禁止）。
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop is None:
        return asyncio.run(coro)
    # 已在 eventloop 中（如 Jupyter）：在独立线程跑新 loop
    import threading
    result_box = {}
    err_box = {}

    def _runner():
        try:
            result_box["v"] = asyncio.run(coro)
        except Exception as e:  # noqa: BLE001
            err_box["e"] = e

    t = threading.Thread(target=_runner, daemon=True)
    t.start()
    t.join()
    if "e" in err_box:
        raise err_box["e"]
    return result_box.get("v")


async def _synthesize_one(text, voice, output_path, max_retries=_TTS_MAX_RETRIES):
    """合成单段语音，含指数退避重试"""
    import edge_tts
    last_err = None
    for attempt in range(max_retries):
        try:
            communicate = edge_tts.Communicate(text, voice)
            await communicate.save(str(output_path))
            return True, None
        except Exception as e:  # noqa: BLE001 —— edge-tts 抛多种异常
            last_err = e
            err_msg = str(e).lower()
            # 不可重试的错误：NoAudioReceived + 文本长度超限
            try:
                no_audio_cls = getattr(
                    __import__("edge_tts.exceptions", fromlist=["NoAudioReceived"]),
                    "NoAudioReceived", Exception,
                )
                if isinstance(e, no_audio_cls) and "length" in err_msg:
                    return False, f"音频生成被拒（文本长度超限）: {e}"
            except ImportError:
                pass
            if attempt < max_retries - 1:
                delay = _TTS_RETRY_BASE_DELAY * (2 ** attempt)
                ui.warn(f"TTS 失败，第 {attempt + 1}/{max_retries} 次重试（等待 {delay:.1f}s）: {e}")
                await asyncio.sleep(delay)
    return False, last_err


def _merge_audio_segments(segments, output_path):
    """合并多段 TTS 生成的 mp3 片段为单文件"""
    try:
        from pydub import AudioSegment
        combined = AudioSegment.empty()
        for seg in segments:
            if Path(seg).exists():
                combined += AudioSegment.from_mp3(str(seg))
        output_path.parent.mkdir(parents=True, exist_ok=True)
        combined.export(str(output_path), format="mp3")
        return True
    except ImportError:
        # 二进制拼接兜底
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'wb') as out:
            for seg in segments:
                if Path(seg).exists():
                    with open(seg, 'rb') as inp:
                        out.write(inp.read())
        return True


def text_to_speech(text, output_path, voice="zh-CN-XiaoxiaoNeural"):
    """edge-tts 文本转语音（v2.0.1 修复版）。

    修复 Bug：
      1. 长文本（> 4096 字符）按句号/问号/感叹号切段，每段单独生成再合并
      2. 网络失败自动重试 3 次（指数退避）
      3. 在已有 eventloop（Jupyter/Notebook）中调用不报错
      4. edge-tts 特定异常（NoAudioReceived+长度超限）不重试
    """
    # 清洗：去掉可能让 TTS 失败的特殊字符（emoji、零宽字符、BOM、控制字符）
    cleaned = text or ""
    for zw in ZW_CHARS:
        cleaned = cleaned.replace(zw, "")
    # 去掉 emoji（覆盖面部、符号、表情等）
    cleaned = re.sub(
        r'[\U0001F000-\U0001FFFF\U00002600-\U000027BF\U0001F300-\U0001F9FF]',
        "",
        cleaned,
    )
    # 去掉控制字符（保留 \\n \\r \\t）
    cleaned = re.sub(r'[\x00-\x08\x0b-\x0c\x0e-\x1f\x7f]', "", cleaned)
    cleaned = cleaned.strip()
    if not cleaned:
        ui.warn("文本为空，跳过 TTS")
        return False

    chunks = _split_for_tts(cleaned, max_chars=_TTS_MAX_CHARS)
    if len(chunks) > 1:
        ui.info(f"长文本已切分为 {len(chunks)} 段")

    # 单段：直接合成
    if len(chunks) == 1:
        async def _one():
            return await _synthesize_one(chunks[0], voice, output_path)
        ok, err = _run_async_safely(_one())
        if not ok:
            # 修复：失败时清理不完整音频，避免下次被误认为“已生成”而跳过/拼进合集
            try:
                _p = Path(output_path)
                if _p.exists():
                    _p.unlink()
            except OSError:
                pass
            ui.error(f"TTS失败: {err}")
            if err and ("connect" in str(err).lower()
                        or "timeout" in str(err).lower()
                        or "websocket" in str(err).lower()):
                ui.info("edge-tts 需访问微软云，请设代理: config set proxy http://127.0.0.1:7890")
        return ok

    # 多段：分别生成临时 mp3，最后合并
    output_path = Path(output_path)
    tmp_dir = output_path.parent / f"_tts_tmp_{output_path.stem}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_files = []
    success_count = 0

    async def _all():
        results = []
        for i, chunk in enumerate(chunks):
            tmp = tmp_dir / f"{i:04d}.mp3"
            ok, err = await _synthesize_one(chunk, voice, tmp)
            results.append((tmp, ok, err))
            if ok:
                nonlocal success_count  # noqa: F824
                success_count += 1
        return results

    results = _run_async_safely(_all())
    tmp_files = [str(p) for (p, ok, _) in results if ok]

    if not tmp_files:
        ui.error("TTS失败: 所有分段都未生成成功")
        return False

    # 合并所有成功段
    try:
        _merge_audio_segments(tmp_files, output_path)
        ui.success(f"已合并 {len(tmp_files)}/{len(chunks)} 段音频")
    except Exception as e:
        ui.error(f"音频合并失败: {e}")
        return False
    finally:
        # 清理临时片段
        for tf in tmp_files:
            try:
                Path(tf).unlink()
            except Exception:
                pass
        try:
            tmp_dir.rmdir()
        except Exception:
            pass
    return True


def merge_mp3(files, output_path):
    """合并多个 MP3：优先 pydub，降级二进制拼接"""
    try:
        from pydub import AudioSegment
        combined = AudioSegment.empty()
        for f in files:
            if Path(f).exists():
                combined += AudioSegment.from_mp3(str(f))
        output_path.parent.mkdir(parents=True, exist_ok=True)
        combined.export(str(output_path), format="mp3")
        return True
    except ImportError:
        ui.warn("未安装 pydub，使用二进制拼接（建议 pip install pydub 获更佳效果）")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'wb') as out:
            for f in files:
                if Path(f).exists():
                    with open(f, 'rb') as inp:
                        out.write(inp.read())
        return True
    except Exception as e:
        ui.error(f"合并失败: {e}")
        return False


# ── 命令实现 ──

def cmd_add_novel(args):
    url = args.url
    platform = detect_platform(url)
    crawler = get_crawler(url, platform)

    ui.step(f"访问: {url}")
    page_html, err = crawler.fetch(url)
    if err:
        ui.error(f"无法访问: {err}")
        ui.info("可能原因：网络不稳定、网站需登录、URL已失效、或需代理")
        ui.info("建议：浏览器打开该URL确认可访问后重试")
        return

    info = parse_novel_meta(url, page_html, platform)
    info["source_site"] = platform
    novel_id = storage.upsert_novel(info)
    ui.success(f"已添加: {info['title']} ({platform})" +
               (f" - {info.get('author','')}" if info.get('author') else ""))
    if info.get('description'):
        desc = info['description'][:100] + ('...' if len(info['description']) > 100 else '')
        print(f"   📖 {desc}")

    if args.crawl:
        print()
        chapters_spec = getattr(args, 'chapters', None) or "1-10"
        crawl_args = argparse.Namespace(book=info['title'], chapters=chapters_spec,
                                         from_=None)
        cmd_crawl(crawl_args)


# ── 爬取失败清单（v2.3.0：失败章节可复盘、可补爬）──
def _failures_path(novel):
    return (storage.get_output_dir() / storage.safe_filename(novel["title"])
            / "failed_chapters.json")


def _save_failures(novel, failures):
    """把失败章节写盘，便于事后复盘/补爬；失败不阻断主流程"""
    path = _failures_path(novel)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(failures, ensure_ascii=False, indent=2),
                        encoding="utf-8")
        return path
    except OSError:
        return None


def load_failures(novel):
    """读取失败章节清单，返回 [{num,title,url}]（无清单返回 []）"""
    path = _failures_path(novel)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


# ── 爬取执行器（v2.1.0 并发 + v2.3.0 失败清单）──
def _crawl_and_save(crawler, novel, to_crawl, catalog):
    """爬取章节正文并落盘，返回 (成功数, 失败清单)。并发数由 config.concurrency 控制。

    性能：线程池并发抓取（每线程自带礼貌延时）；
    正确性：进度只推进连续段，失败章留给 update 重爬；
    可观测：失败章节写入 <书名>/failed_chapters.json（v2.3.0）。
    """
    workers = config.get_concurrency()
    parallel = workers > 1 and len(to_crawl) > 1
    ui.step(f"开始爬取正文: {len(to_crawl)} 章" + (f"（并发 {workers}）" if parallel else ""))

    errors = [""] * len(to_crawl)
    if parallel:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        contents = [""] * len(to_crawl)
        with ThreadPoolExecutor(max_workers=workers) as ex:
            future_idx = {ex.submit(crawler.fetch_chapter_robust, cm): i
                          for i, cm in enumerate(to_crawl)}
            done = 0
            for fut in as_completed(future_idx):
                i = future_idx[fut]
                try:
                    contents[i] = fut.result() or ""
                except Exception as e:  # noqa: BLE001
                    contents[i] = ""
                    # 并发下 crawler.last_error 会被其他线程覆盖，这里只记本线程异常
                    errors[i] = f"{type(e).__name__}: {str(e)[:60]}"
                done += 1
                ui.progress_bar(done, len(to_crawl),
                                f"第{int(to_crawl[i].num)}章 {to_crawl[i].title[:15]}")
    else:
        contents = []
        for i, cm in enumerate(to_crawl, 1):
            ui.progress_bar(i, len(to_crawl), f"第{int(cm.num)}章 {cm.title[:15]}")
            contents.append(crawler.fetch_chapter_robust(cm))
            if not contents[-1] or len(contents[-1]) <= 50:
                errors[i - 1] = crawler.last_error or ""

    success_count = 0
    failures = []
    for cm, content, err in zip(to_crawl, contents, errors):
        if content and len(content) > 50:
            storage.save_chapter_content(novel["id"], cm.num, cm.title, content, cm.url)
            success_count += 1
        else:
            print()
            ui.warn(f"第{int(cm.num)}章 正文为空或过短，跳过" + (f"（{err}）" if err else ""))
            failures.append({
                "num": cm.num,
                "title": cm.title,
                "url": cm.url,
                "error": err,
            })

    print()
    downloaded_nums = {c["chapter_num"] for c in
                       storage.list_chapters(novel["id"], only_downloaded=True)}
    last_num = _contiguous_progress({cm.num for cm in catalog}, downloaded_nums,
                                    floor=novel["last_crawled_chapter"] or 0)
    storage.update_novel_progress(novel["id"], last_num, len(catalog))

    # 失败清单：本次有失败则覆盖写入，全部成功则清理旧清单
    if failures:
        _save_failures(novel, failures)
    else:
        path = _failures_path(novel)
        if path.exists():
            try:
                path.unlink()
            except OSError:
                pass
    return success_count, failures


def cmd_crawl(args):
    novel = storage.get_novel(args.book)
    if not novel:
        ui.error(f"未找到包含「{args.book}」的小说，先用 add-novel <URL> 添加")
        return

    crawler = get_crawler(novel["url"], novel["platform"])
    ui.step(f"爬取目录: {novel['title']}")
    catalog = crawler.fetch_catalog(novel)
    if not catalog:
        ui.error(f"目录爬取失败: {crawler.last_error or '未知原因'}")
        if novel["platform"] == "起点中文网":
            ui.info("起点目录为 JS 渲染，建议：① 用笔趣阁源搜同名书；② config set enable_browser true")
        return

    metas = [(cm.num, cm.title, cm.url) for cm in catalog]
    storage.bulk_save_chapter_metas(novel["id"], metas)
    ui.success(f"目录共 {len(catalog)} 章")

    total = len(catalog)
    if args.chapters:
        target_nums = set(ui.parse_chapter_range(args.chapters, total))
    elif args.from_ is not None:
        target_nums = set(range(args.from_, total + 1))
    else:
        target_nums = set(range(1, total + 1))

    max_ch = config.get_max_chapters()
    if max_ch > 0 and len(target_nums) > max_ch:
        target_nums = set(sorted(target_nums)[:max_ch])
        ui.warn(f"单次最多爬取 {max_ch} 章（config: max_chapters_per_run），剩余请再次运行")

    all_chapters = storage.list_chapters(novel["id"])
    ch_map = {c["chapter_num"]: c for c in all_chapters}
    to_crawl = [cm for cm in catalog
                if cm.num in target_nums
                and not (ch_map.get(cm.num) and ch_map[cm.num]["is_downloaded"])]

    if not to_crawl:
        ui.success("所有目标章节已爬取，无需重复")
        return

    success_count, failures = _crawl_and_save(crawler, novel, to_crawl, catalog)
    ui.success(f"爬取完成: {success_count}/{len(to_crawl)} 章")
    if failures:
        ui.warn(f"{len(failures)} 章失败，已记录: {_failures_path(novel)}")
        ui.info("直接重跑 crawl 即可补爬（已爬章节自动跳过），失败清单为复盘参考")
    output_dir = storage.get_output_dir() / storage.safe_filename(novel["title"]) / "chapters"
    ui.info(f"正文保存在: {output_dir}")
    ui.info(f"导出 EPUB: download --book \"{novel['title']}\" --format epub")
    ui.info(f"转语音:   tts --book \"{novel['title']}\" --chapters 1-10")


def _update_one(novel):
    """增量更新单本小说，返回新爬章节数（v2.3.0 从 cmd_update 抽出以支持批量）"""
    crawler = get_crawler(novel["url"], novel["platform"])
    ui.step(f"检查新章节: {novel['title']}")
    catalog = crawler.fetch_catalog(novel)
    if not catalog:
        ui.error(f"{novel['title']} 目录获取失败: {crawler.last_error or '未知原因'}")
        return 0
    old_chapters = storage.list_chapters(novel["id"])
    old_nums = {c["chapter_num"] for c in old_chapters}
    downloaded_nums = {c["chapter_num"] for c in old_chapters if c["is_downloaded"]}
    new_metas = [(cm.num, cm.title, cm.url) for cm in catalog if cm.num not in old_nums]
    if new_metas:
        storage.bulk_save_chapter_metas(novel["id"], new_metas)
        ui.success(f"发现 {len(new_metas)} 个新章节")
    else:
        ui.info("未发现新章节")

    last_crawled = novel["last_crawled_chapter"] or 0
    # 性能：O(n²) any() 查找 → O(1) 集合判断；失败章（未下载）会被重新爬取（v2.1.0 修复）
    to_crawl = [cm for cm in catalog
                if cm.num > last_crawled and cm.num not in downloaded_nums]
    if not to_crawl:
        ui.success("无未爬取的新章节")
        return 0
    success, failures = _crawl_and_save(crawler, novel, to_crawl, catalog)
    if failures:
        ui.warn(f"{len(failures)} 章失败，已记录: {_failures_path(novel)}")
    ui.success(f"更新完成: 新爬 {success}/{len(to_crawl)} 章")
    return success


def cmd_update(args):
    """增量更新：指定 --book 更新单本；不带 --book 批量更新全部追更（v2.3.0）"""
    book_kw = getattr(args, "book", None)
    if book_kw:
        novel = storage.get_novel(book_kw)
        if not novel:
            ui.error(f"未找到包含「{book_kw}」的小说")
            return
        _update_one(novel)
        return

    novels = storage.list_novels(only_tracking=True)
    if not novels:
        ui.info("追更列表为空，先用 add-novel <URL> 添加小说")
        return

    ui.section(f"🔄 批量追更（{len(novels)} 本）")
    total_new = 0
    failed_books = []
    for i, novel in enumerate(novels, 1):
        print(f"\n[{i}/{len(novels)}] {novel['title']}")
        try:
            total_new += _update_one(novel)
        except Exception as e:  # noqa: BLE001 —— 单本异常不应中断整批
            ui.error(f"{novel['title']} 更新异常: {type(e).__name__}: {str(e)[:60]}")
            failed_books.append(novel["title"])

    ui.success(f"批量追更完成: 共新爬 {total_new} 章")
    if failed_books:
        ui.warn(f"{len(failed_books)} 本更新失败: {', '.join(failed_books)}")


def _print_chapter(novel, ch):
    """终端输出一章（必要时自动补爬），并记录阅读进度（v2.3.0）"""
    if not ch["is_downloaded"]:
        ui.warn(f"第 {int(ch['chapter_num'])} 章未爬取，正在自动爬取...")
        crawler = get_crawler(novel["url"], novel["platform"])
        cm = ChapterMeta(num=ch["chapter_num"], title=ch["title"], url=ch["url"])
        content = crawler.fetch_chapter_robust(cm)
        if not content or len(content) <= 50:
            ui.error("爬取失败")
            return False
        storage.save_chapter_content(novel["id"], ch["chapter_num"], ch["title"],
                                     content, ch["url"])
        ch = storage.get_chapter_by_num(novel["id"], ch["chapter_num"])
    content = storage.read_chapter_content(ch)
    if not content:
        ui.error("正文文件丢失，请重新 crawl")
        return False
    ui.section(f"{novel['title']} · 第{int(ch['chapter_num'])}章 {ch['title']}")
    print(content)
    storage.mark_chapter_read(ch["id"])
    storage.set_last_read(novel["id"], ch["chapter_num"])
    return True


def cmd_read(args):
    novel = storage.get_novel(args.book)
    if not novel:
        ui.error(f"未找到包含「{args.book}」的小说")
        return
    ch = storage.get_chapter_by_num(novel["id"], args.chapter)
    if not ch:
        ui.error(f"第 {args.chapter} 章不在目录中，先运行 crawl --book \"{args.book}\"")
        return
    _print_chapter(novel, ch)


def cmd_continue(args):
    """继续阅读：从上次读到的章节往后读一章（v2.3.0 新增）"""
    novel = storage.get_novel(args.book)
    if not novel:
        ui.error(f"未找到包含「{args.book}」的小说")
        return
    last = novel["last_read_chapter"] or 0
    ch = storage.get_next_chapter(novel["id"], last)
    if not ch:
        if last:
            ui.success(f"《{novel['title']}》已读到最后一章（第 {int(last)} 章）")
            ui.info("可用 update 追更后继续，或 read --chapter N 回看")
        else:
            ui.info("尚未开始阅读，可用 read --book <书名> --chapter 1 开始")
        return
    ui.info(f"上次读到第 {int(last)} 章，继续第 {int(ch['chapter_num'])} 章")
    _print_chapter(novel, ch)


def cmd_download(args):
    novel = storage.get_novel(args.book)
    if not novel:
        ui.error(f"未找到包含「{args.book}」的小说")
        return
    chapters = storage.list_chapters(novel["id"], only_downloaded=True)
    if not chapters:
        ui.error("数据库中尚无已爬取章节")
        ui.info(f"先运行: crawl --book \"{novel['title']}\"")
        return
    if args.chapters:
        # 修复 v2.1.0：优先按章节号匹配（与 crawl 语义一致），无命中时退化为位置序号
        chapters = _filter_chapters_by_spec(chapters, args.chapters)
    if not chapters:
        ui.error("指定范围内无已爬取章节")
        return

    output_dir = Path(args.output) if args.output else storage.get_output_dir() / storage.safe_filename(novel["title"])
    output_dir.mkdir(parents=True, exist_ok=True)
    chapters_content = []
    for c in chapters:
        chapters_content.append({
            "title": c["title"], "chapter_num": c["chapter_num"],
            "content": storage.read_chapter_content(c),
        })

    if args.format == "epub":
        out = output_dir / f"{storage.safe_filename(novel['title'])}.epub"
        ui.step(f"生成 EPUB: {out}")
        # v2.3.0：尝试下载封面（失败不影响导出）
        cover = None
        cover_url = _row_get(novel, "cover_url")
        if cover_url:
            cover = download_cover(cover_url)
            if not cover:
                ui.info("封面下载失败，跳过封面（不影响正文）")
        if generate_epub(novel, chapters_content, out, cover_bytes=cover):
            ui.success(f"已生成: {out} ({len(chapters_content)} 章, {out.stat().st_size//1024} KB)")
    else:
        out = output_dir / f"{storage.safe_filename(novel['title'])}.txt"
        ui.step(f"生成 TXT: {out}")
        if generate_txt(chapters_content, out):
            ui.success(f"已生成: {out} ({len(chapters_content)} 章, {out.stat().st_size//1024} KB)")


def cmd_tts(args):
    novel = storage.get_novel(args.book)
    if not novel:
        ui.error(f"未找到包含「{args.book}」的小说")
        return
    chapters = storage.list_chapters(novel["id"], only_downloaded=True)
    if not chapters:
        ui.error("尚无已爬取章节，无法转语音")
        ui.info(f"先运行: crawl --book \"{novel['title']}\"")
        return
    if args.chapters:
        chapters = _filter_chapters_by_spec(chapters, args.chapters)
    if not chapters:
        ui.error("指定范围内无已爬取章节")
        return

    voice = args.voice or config.get("tts_voice")
    output_dir = Path(args.output) if args.output else storage.get_output_dir() / storage.safe_filename(novel["title"]) / "audio"
    output_dir.mkdir(parents=True, exist_ok=True)

    workers = config.get_tts_concurrency()
    force = getattr(args, "force", False)
    ui.step(f"TTS 转换: {novel['title']} ({len(chapters)}章, 语音={voice}"
            + (f", 并发 {workers}" if workers > 1 else "") + ")")

    mp3_files = []
    pending = []       # [(chapter, mp3_path, text)]
    success = 0
    skipped = 0

    # 第一轮：复用已有音频，收集待合成任务（主线程写 DB，避免多线程碰连接）
    for c in chapters:
        mp3 = output_dir / f"{int(c['chapter_num']):04d}_{storage.safe_filename(c['title'])}.mp3"
        # 修复：已生成过的音频直接复用（v2.0.x 每次全量重转，重跑 listen 浪费数分钟）
        if not force and mp3.exists() and mp3.stat().st_size > 0:
            storage.mark_chapter_listened(c["id"], str(mp3))
            mp3_files.append(mp3)
            success += 1
            skipped += 1
            continue
        content = storage.read_chapter_content(c)
        if not content:
            ui.warn(f"第{int(c['chapter_num'])}章 正文缺失，跳过")
            continue
        pending.append((c, mp3, f"{c['title']}。{content}"))

    total = len(chapters)
    done = skipped

    def _on_done(chapter):
        nonlocal success, done
        mp3 = output_dir / f"{int(chapter['chapter_num']):04d}_{storage.safe_filename(chapter['title'])}.mp3"
        if mp3.exists() and mp3.stat().st_size > 0:
            storage.mark_chapter_listened(chapter["id"], str(mp3))
            mp3_files.append(mp3)
            success += 1
        done += 1
        ui.progress_bar(done, total, f"第{int(chapter['chapter_num'])}章")

    # 第二轮：合成（v2.3.0 章节级并发；edge-tts 走 WebSocket，默认 2 并发）
    if workers > 1 and len(pending) > 1:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futures = {ex.submit(text_to_speech, text, mp3, voice): c
                       for (c, mp3, text) in pending}
            for fut in as_completed(futures):
                chapter = futures[fut]
                try:
                    fut.result()
                except Exception as e:  # noqa: BLE001
                    ui.warn(f"第{int(chapter['chapter_num'])}章 合成异常: {str(e)[:60]}")
                _on_done(chapter)
    else:
        for (c, mp3, text) in pending:
            try:
                text_to_speech(text, mp3, voice)
            except Exception as e:  # noqa: BLE001
                ui.warn(f"第{int(c['chapter_num'])}章 合成异常: {str(e)[:60]}")
            _on_done(c)
    print()
    if skipped:
        ui.info(f"已跳过 {skipped} 章已有音频（--force 可强制重生成）")
    if not pending:
        ui.info("全部章节均已有音频，无需重新合成")
    if args.merge and mp3_files:
        merged = output_dir.parent / f"{storage.safe_filename(novel['title'])}.mp3"
        ui.step(f"合并 {len(mp3_files)} 个音频 -> {merged}")
        if merge_mp3(mp3_files, merged):
            ui.success(f"已合并: {merged}")
    ui.success(f"TTS 完成: {success}/{len(chapters)} 章生成音频")
    ui.info(f"音频目录: {output_dir}")


def cmd_listen(args):
    """一键听书：自动 add(若是URL) + crawl + tts"""
    target = args.url_or_book
    if target.startswith("http"):
        ui.step("第1步: 添加小说")
        cmd_add_novel(argparse.Namespace(url=target, crawl=False, chapters=None))
        # v2.3.0 修复：按 URL 精确反查（旧版用书名片段反查经常查不到，且 close() 关掉了共享连接）
        novel = storage.get_novel_by_url(target)
        if not novel:
            ui.error("添加失败，无法继续")
            return
        book = novel["title"]
    else:
        book = target
        novel = storage.get_novel(book)
        if not novel:
            ui.error(f"未找到「{book}」，先用 add-novel 添加或提供URL")
            return

    # 检查是否已爬取
    chapters = storage.list_chapters(novel["id"], only_downloaded=True)
    if not chapters:
        ui.step("第2步: 爬取正文")
        crawl_args = argparse.Namespace(book=book, chapters=args.chapters, from_=None)
        cmd_crawl(crawl_args)
    else:
        ui.info(f"已有 {len(chapters)} 章正文，跳过爬取")
    print()
    ui.step("最后: 转语音")
    cmd_tts(argparse.Namespace(book=book, chapters=args.chapters,
                               voice=args.voice, merge=False, output=None,
                               force=False))


def cmd_list(args):
    novels = storage.list_novels_with_progress(only_tracking=not args.all)
    if not novels:
        ui.info("追更列表为空，先用 add-novel <URL> 添加小说")
        return
    rows = []
    for i, n in enumerate(novels, 1):
        # v2.3.0：进度来自聚合 SQL，不再每本单查一次 chapters（N+1 → 1）
        crawled = n["crawled_count"] or 0
        total = n["total_chapters"] or n["catalog_count"] or 0
        progress = f"{crawled}/{total}" if total else "-"
        wc = f"{n['total_words']//10000}万" if n["total_words"] else "-"
        read_at = f"{int(n['last_read_chapter'])}" if n["last_read_chapter"] else "-"
        rows.append([str(i), n["title"][:18], (n["author"] or "")[:10],
                     n["platform"][:8], n["status"][:4], progress, wc, read_at])
    ui.section(f"📚 追更列表（{len(novels)} 本）")
    ui.table(["#", "书名", "作者", "平台", "状态", "爬取进度", "字数", "读至"], rows)
    print()
    ui.info("crawl --book <书名>    爬取正文")
    ui.info("continue --book <书名> 从上次位置继续读")
    ui.info("update                 批量追更全部书架")
    ui.info("download --book <书名> 导出EPUB/TXT")
    ui.info("tts --book <书名>      转语音")


def cmd_stats(args):
    s = storage.get_stats()
    print(f"""
📊 网文阅读统计
━━━━━━━━━━━━━━━━━━━━━
📖 总小说:   {s['total_novels']} 本 (追更中: {s['tracking']})
📄 章节记录: {s['total_chapters']} 条
✅ 已爬取:   {s['downloaded']} 章
👁️  已读:     {s['read']} 章
🎧 已听:     {s['listened']} 章
📝 爬取字数: {s['total_words']:,} 字 ({s['total_words']//10000} 万)
💾 数据库:   {s['db_path']}
""")


def cmd_remove(args):
    novel = storage.remove_novel(args.book)
    if not novel:
        ui.error(f"未找到包含「{args.book}」的小说")
        return
    ui.success(f"已删除: {novel['title']} (含其章节记录)")
    ui.info(f"正文文件保留在: {storage.get_output_dir() / storage.safe_filename(novel['title'])}")


def cmd_fuzzy_search(args):
    platforms = None
    if args.platform:
        platforms = [p.strip() for p in args.platform.split(",")]
        invalid = [p for p in platforms if p not in ALL_PLATFORMS]
        if invalid:
            ui.warn(f"未知平台: {', '.join(invalid)}")
            ui.info(f"可用平台: {', '.join(ALL_PLATFORMS)}")
            return
    engine = FuzzySearchEngine(platforms=platforms, timeout=args.timeout,
                               max_per_platform=max(args.max_results // 3, 3))
    result = engine.search(args.query)
    if args.format == "json":
        print(engine.format_json(result))
    elif args.format == "simple":
        print(engine.format_simple(result))
    else:
        print(engine.format_table(result))


def cmd_wizard(args):
    """交互式向导：搜书 -> 添加 -> 爬取 -> 听书"""
    ui.section("📚 网文管家向导")
    print("跟随提示一步步完成，随时可 Ctrl+C 退出\n")

    # 1. 搜书
    query = ui.input_with_default("① 输入书名关键词搜索", "")
    if not query:
        ui.warn("未输入关键词，退出向导")
        return
    engine = FuzzySearchEngine(timeout=10.0, max_per_platform=5)
    result = engine.search(query)
    results = result["results"]
    if not results:
        ui.error("未找到相关小说")
        ui.info("可尝试: ① 换关键词; ② 直接提供URL用 add-novel 添加")
        return
    print()
    options = [f"{r.title} - {r.author} [{r.platform}]" for r in results[:8]]
    idx = ui.choose("② 选择要添加的小说", options)
    if idx < 0:
        ui.info("已取消")
        return
    chosen = results[idx]
    print()
    ui.success(f"已选: {chosen.title}")

    # 2. 添加
    ui.step("③ 添加到追更")
    cmd_add_novel(argparse.Namespace(url=chosen.url, crawl=False, chapters=None))

    # 3. 爬取
    print()
    if ui.confirm("④ 是否立即爬取正文？", default=True):
        range_choice = ui.choose("选择爬取范围",
                                 ["前10章", "前50章", "全部章节", "指定范围"], allow_cancel=True)
        spec = None
        if range_choice == 0: spec = "1-10"
        elif range_choice == 1: spec = "1-50"
        elif range_choice == 2: spec = None
        elif range_choice == 3:
            spec = ui.input_with_default("输入范围(如 1-30)", "1-30")
        if range_choice >= 0:
            cmd_crawl(argparse.Namespace(book=chosen.title, chapters=spec, from_=None))

    # 4. 听书
    print()
    if ui.confirm("⑤ 是否转成有声书？", default=False):
        voice_choice = ui.choose("选择语音", list(config.TTS_VOICES.keys()), allow_cancel=True)
        if voice_choice >= 0:
            voice = list(config.TTS_VOICES.values())[voice_choice]
            cmd_tts(argparse.Namespace(book=chosen.title, chapters="1-10",
                                       voice=voice, merge=False, output=None,
                                       force=False))

    print()
    ui.success("向导完成！后续可用 list/stats/download/tts 继续管理")


def cmd_config(args):
    if args.action == "list":
        ui.section("⚙️ 当前配置")
        rows = [[k, v, config.DESCRIPTIONS.get(k, "")] for k, v in config.list_all().items()]
        ui.table(["配置项", "当前值", "说明"], rows)
        return
    if args.action == "get":
        if not args.key:
            ui.error("请指定配置项: config get <key>")
            return
        val = config.get(args.key)
        print(f"{args.key} = {val}")
        return
    if args.action == "set":
        if not args.key or args.value is None:
            ui.error("用法: config set <key> <value>")
            ui.info(f"可用配置: {', '.join(config.DEFAULTS.keys())}")
            return
        try:
            config.set(args.key, args.value)
            ui.success(f"已设置: {args.key} = {args.value}")
        except KeyError as e:
            ui.error(str(e))


def cmd_mirrors(args):
    if args.action == "list":
        ui.section("🪞 笔趣阁镜像列表")
        current = config.get_mirror_index()
        rows = []
        for i, m in enumerate(BIQUGE_MIRRORS):
            mark = "👉" if i == current else "  "
            rows.append([mark, str(i), m["name"], m["base"]])
        ui.table(["", "#", "名称", "地址"], rows)
        print()
        ui.info("切换: mirrors use <索引>")
        ui.info("测试: mirrors test")
    elif args.action == "test":
        ui.section("🧪 测试镜像可用性")
        for i, m in enumerate(BIQUGE_MIRRORS):
            ok, msg = test_mirror(i)
            print(f"  {msg}")
    elif args.action == "use":
        if args.index is None or args.index >= len(BIQUGE_MIRRORS):
            ui.error("请提供有效索引: mirrors use <0-{}>".format(len(BIQUGE_MIRRORS)-1))
            return
        config.set("mirror_index", str(args.index))
        m = BIQUGE_MIRRORS[args.index]
        ui.success(f"已切换到镜像: {m['name']} ({m['base']})")


def cmd_doctor(args):
    ui.section("🔍 环境诊断")
    # 依赖
    print("\n📦 依赖检查:")
    from importlib import util as _u
    deps = [
        ("requests", "核心爬虫(可选,默认urllib)"),
        ("bs4", "HTML解析(推荐)"),
        ("lxml", "快速解析(可选)"),
        ("ebooklib", "EPUB导出"),
        ("edge_tts", "TTS听书"),
        ("pydub", "音频合并(可选)"),
    ]
    for name, desc in deps:
        ok = _u.find_spec(name) is not None
        print(f"  {'✅' if ok else '❌'} {name:12} {desc}")
    try:
        ok = _u.find_spec("playwright") is not None
        print(f"  {'✅' if ok else '❌'} playwright    浏览器渲染(可选,需config开启)")

    except Exception:
        print("  ❌ playwright    浏览器渲染(可选)")

    # 网络/镜像
    print("\n🌐 笔趣阁镜像检查:")
    any_ok = False
    for i, m in enumerate(BIQUGE_MIRRORS):
        ok, msg = test_mirror(i)
        print(f"  {msg}")
        if ok:
            any_ok = True
    if not any_ok:
        ui.warn("所有镜像不可用，可用 mirrors use N 切换或自行添加")

    # DB
    print("\n💾 数据库:")
    try:
        s = storage.get_stats()
        print(f"  ✅ {s['db_path']}")
        print(f"     小说 {s['total_novels']} 本, 章节 {s['total_chapters']} 条, 已爬 {s['downloaded']} 章")
    except Exception as e:
        print(f"  ❌ DB 异常: {e}")

    # 配置
    print("\n⚙️ 当前配置:")
    for k, v in config.list_all().items():
        print(f"  {k}: {v}")

    # v2.2.0 新增：知识库状态
    print("\n📚 知识库适配器:")
    try:
        from knowledge_sync import KnowledgeSyncManager
        manager = KnowledgeSyncManager()
        for name, available in manager.list_adapters().items():
            status = "✅ 可用" if available else "❌ 未配置"
            print(f"  {name:12} {status}")
    except Exception as e:
        print(f"  ❌ 知识库模块加载失败: {e}")

    print("\n💡 提示:")
    print("  - 缺失依赖: pip install requests beautifulsoup4 lxml ebooklib edge-tts")
    print("  - 镜像全红: mirrors use N 切换，或浏览器找到可用笔趣阁域名后修改 crawlers.py")
    print("  - TTS国内失败: config set proxy http://127.0.0.1:7890")
    print("  - 知识库配置: kb-probe 检查适配器状态")


# ── v2.2.0 新增：知识库命令 ──
def cmd_kb_probe(args):
    """探针：测试知识库适配器可用性"""
    from knowledge_sync import KnowledgeSyncManager
    manager = KnowledgeSyncManager()
    ui.section("📚 知识库适配器状态")
    for name, available in manager.list_adapters().items():
        status = "✅ 可用" if available else "❌ 未配置"
        print(f"  {name:12} {status}")
    print("\n💡 配置方法:")
    print("  IMA:   设置环境变量 IMA_CLIENT_ID/IMA_API_KEY 或 ~/.config/ima/{client_id,api_key}")
    print("  Dify:  设置环境变量 DIFY_API_KEY")
    print("  Local: 默认可用，数据存储在 knowledge_base/（支持正文全文检索）")


def cmd_kb_sync(args):
    """同步小说到知识库（v2.3.0：支持章节范围与正文同步）"""
    from knowledge_sync import KnowledgeSyncManager
    novel = storage.get_novel(args.book)
    if not novel:
        ui.error(f"未找到包含「{args.book}」的小说")
        return

    manager = KnowledgeSyncManager()
    target = args.target or config.get("kb_adapter") or "local"

    all_chapters = storage.list_chapters(novel["id"], only_downloaded=True)
    if not all_chapters:
        ui.error("尚无已爬取章节，先 crawl 再同步")
        return
    chapters = _filter_chapters_by_spec(all_chapters, getattr(args, "chapters", None))
    limit = getattr(args, "limit", None) or 50
    chapters = chapters[:limit]

    with_content = bool(getattr(args, "with_content", False))
    # 正文全量塞进一个笔记会很大，带正文时默认只同步少量章节，除非显式 --limit
    if with_content and not getattr(args, "limit", None):
        chapters = chapters[:5]
        ui.info("--with-content 默认同步前 5 章正文，可用 --limit 调整")

    chapter_dicts = []
    for c in chapters:
        item = dict(c)
        if with_content:
            item["content"] = storage.read_chapter_content(c)
        chapter_dicts.append(item)

    ui.step(f"同步小说到知识库: {novel['title']} "
            f"({len(chapter_dicts)} 章{'，含正文' if with_content else ''}, 目标: {target})")

    results = manager.sync_novel(dict(novel), chapter_dicts, target=target)

    # 统计结果
    success = sum(1 for r in results.values() if r.get("success"))
    total = len(results)
    if total == 0:
        ui.warn(f"目标适配器 {target} 不可用，检查 kb-probe 或改用 --target local")
        return
    ui.success(f"同步完成: {success}/{total} 个适配器成功")


def cmd_kb_search(args):
    """搜索知识库（v2.3.0：展示相关度与命中片段）"""
    from knowledge_sync import KnowledgeSyncManager
    manager = KnowledgeSyncManager()
    target = args.target or config.get("kb_adapter") or "local"

    ui.step(f"搜索知识库: {args.query} (目标: {target})")
    results = manager.search(args.query, target=target, limit=args.limit)

    if not results or not any(results.values()):
        ui.info("未找到相关结果")
        return

    for adapter_name, items in results.items():
        if not items:
            continue
        print(f"\n📚 {adapter_name} ({len(items)} 条):")
        for i, item in enumerate(items[:10], 1):
            title = item.get("title", "未知")
            score = item.get("score")
            head = f"  {i}. {title[:50]}"
            if isinstance(score, (int, float)):
                head += f"  (相关度 {score:.2f})"
            print(head)
            snippet = (item.get("snippet") or "").strip()
            if snippet:
                print(f"     ↳ {snippet[:120]}")


def cmd_kb_sync_chapter(args):
    """同步单个章节到知识库"""
    from knowledge_sync import KnowledgeSyncManager
    novel = storage.get_novel(args.book)
    if not novel:
        ui.error(f"未找到包含「{args.book}」的小说")
        return

    chapter = storage.get_chapter_by_num(novel["id"], args.chapter)
    if not chapter:
        ui.error(f"第 {args.chapter} 章不存在")
        return

    content = storage.read_chapter_content(chapter)
    if not content:
        ui.error(f"第 {args.chapter} 章未爬取正文")
        return

    manager = KnowledgeSyncManager()
    target = args.target or config.get("kb_adapter") or "local"

    chapter_info = dict(chapter)
    chapter_info["content"] = content
    results = manager.sync_chapter(novel["title"], chapter_info, target=target)

    success = sum(1 for r in results.values() if r.get("success"))
    ui.success(f"章节同步完成: {success}/{len(results)} 个适配器成功")


def main():
    parser = argparse.ArgumentParser(
        description="📚 全网网文爬虫与阅读管家 v2.3.0\n\n"
                    "全链路: 搜索 → 添加 → 爬取 → 导出/听书/知识库同步\n"
                    "一键:   listen / wizard / continue\n\n"
                    "快速上手:\n"
                    "  wizard                              交互式向导(推荐新手)\n"
                    "  fuzzy-search -q 凡人修仙传          搜索小说\n"
                    "  add-novel <URL>                     添加追更\n"
                    "  crawl --book 书名 --chapters 1-50   爬取正文\n"
                    "  update                              批量追更全部书架\n"
                    "  continue --book 书名                从上次位置继续读\n"
                    "  download --book 书名                导出EPUB(含封面/简介)\n"
                    "  tts --book 书名 --chapters 1-10     转语音(并发合成)\n"
                    "  kb-sync --book 书名                 同步到知识库\n"
                    "  kb-probe                            知识库状态\n"
                    "  doctor                              环境诊断",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command")

    # add-novel
    p = sub.add_parser("add-novel", help="添加小说到追更")
    p.add_argument("url", help="小说URL（详情页或目录页）")
    p.add_argument("--crawl", action="store_true", help="添加后立即爬取正文")
    p.add_argument("--chapters", help="--crawl 时爬取的章节范围，默认 1-10")

    # crawl
    p = sub.add_parser("crawl", help="爬取章节正文")
    p.add_argument("--book", required=True, help="书名关键词")
    p.add_argument("--chapters", help="章节范围，如 1-50 或 1-10,20,30-40")
    p.add_argument("--from", dest="from_", type=int, help="从第N章开始爬取")

    # update
    p = sub.add_parser("update", help="增量更新新章节（不带 --book 则批量更新全部）")
    p.add_argument("--book", help="书名关键词；省略则批量更新所有追更小说")

    # continue
    p = sub.add_parser("continue", help="从上次阅读位置继续读下一章")
    p.add_argument("--book", required=True, help="书名关键词")

    # read
    p = sub.add_parser("read", help="终端阅读某章")
    p.add_argument("--book", required=True)
    p.add_argument("--chapter", type=int, required=True, help="章节号")

    # download
    p = sub.add_parser("download", help="导出 EPUB/TXT")
    p.add_argument("--book", required=True)
    p.add_argument("--format", choices=["epub", "txt"], default="epub")
    p.add_argument("--chapters", help="只导出指定范围")
    p.add_argument("--output", help="输出目录")

    # tts
    p = sub.add_parser("tts", help="TTS 转语音")
    p.add_argument("--book", required=True)
    p.add_argument("--chapters", help="章节范围")
    p.add_argument("--voice", help="语音（默认配置 tts_voice）")
    p.add_argument("--merge", action="store_true", help="合并为单个MP3")
    p.add_argument("--force", action="store_true", help="强制重新生成已有音频")
    p.add_argument("--output", help="输出目录")

    # listen (一键)
    p = sub.add_parser("listen", help="一键听书 (自动 add+crawl+tts)")
    p.add_argument("url_or_book", help="URL(自动add) 或 已有书名")
    p.add_argument("--chapters", default="1-10", help="章节范围，默认 1-10")
    p.add_argument("--voice", help="语音")

    # list
    p = sub.add_parser("list", help="追更列表")
    p.add_argument("--all", action="store_true", help="显示所有（含未追更）")

    # stats
    sub.add_parser("stats", help="阅读统计")

    # remove
    p = sub.add_parser("remove", help="删除小说")
    p.add_argument("--book", required=True, help="书名关键词")

    # fuzzy-search
    p = sub.add_parser("fuzzy-search", help="跨平台搜索小说",
        epilog='示例:\n  fuzzy-search -q "剑来"\n  fuzzy-search -q "修真 穿越" -n 10\n'
               '  fuzzy-search -q "系统" -p 笔趣阁,起点中文网 --format json')
    p.add_argument("-q", "--query", required=True)
    p.add_argument("-p", "--platform", help="指定平台（逗号分隔）")
    p.add_argument("-n", "--max-results", type=int, default=20)
    p.add_argument("--format", choices=["table", "json", "simple"], default="table")
    p.add_argument("--timeout", type=float, default=10.0)

    # wizard
    sub.add_parser("wizard", help="交互式向导（推荐新手）")

    # config
    p = sub.add_parser("config", help="配置管理")
    p.add_argument("action", choices=["get", "set", "list"])
    p.add_argument("key", nargs="?")
    p.add_argument("value", nargs="?")

    # mirrors
    p = sub.add_parser("mirrors", help="笔趣阁镜像管理")
    p.add_argument("action", choices=["list", "test", "use"])
    p.add_argument("index", nargs="?", type=int)

    # doctor
    sub.add_parser("doctor", help="环境诊断")

    # ── v2.2.0 新增：知识库命令 ──
    # kb-probe
    sub.add_parser("kb-probe", help="测试知识库适配器可用性")

    # kb-sync
    p = sub.add_parser("kb-sync", help="同步小说到知识库（v2.3.0 支持章节范围/正文）")
    p.add_argument("--book", required=True, help="书名关键词")
    p.add_argument("--target", help="目标适配器（local/ima/dify/all）")
    p.add_argument("--chapters", help="只同步指定章节范围，如 1-10")
    p.add_argument("--limit", type=int, help="最多同步多少章（默认 50；--with-content 默认 5）")
    p.add_argument("--with-content", action="store_true",
                   help="连同章节正文一起同步（知识库可检索剧情）")

    # kb-search
    p = sub.add_parser("kb-search", help="搜索知识库")
    p.add_argument("--query", required=True, help="搜索关键词")
    p.add_argument("--target", help="目标适配器")
    p.add_argument("--limit", type=int, default=10, help="返回结果数")

    # kb-sync-chapter
    p = sub.add_parser("kb-sync-chapter", help="同步单个章节到知识库")
    p.add_argument("--book", required=True, help="书名关键词")
    p.add_argument("--chapter", type=int, required=True, help="章节号")
    p.add_argument("--target", help="目标适配器")

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return

    commands = {
        "add-novel": cmd_add_novel,
        "crawl": cmd_crawl,
        "update": cmd_update,
        "read": cmd_read,
        "continue": cmd_continue,
        "download": cmd_download,
        "tts": cmd_tts,
        "listen": cmd_listen,
        "list": cmd_list,
        "stats": cmd_stats,
        "remove": cmd_remove,
        "fuzzy-search": cmd_fuzzy_search,
        "wizard": cmd_wizard,
        "config": cmd_config,
        "mirrors": cmd_mirrors,
        "doctor": cmd_doctor,
        # ── v2.2.0 新增：知识库命令 ──
        "kb-probe": cmd_kb_probe,
        "kb-sync": cmd_kb_sync,
        "kb-search": cmd_kb_search,
        "kb-sync-chapter": cmd_kb_sync_chapter,
    }
    cmd = commands.get(args.command)
    if cmd:
        cmd(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()