# -*- coding: utf-8 -*-
"""成品渲染：PPT / Word / HTML / 图表 / PDF。

图文并茂是用户点名的硬要求，所以这里不看"计划里有图"，
只看**文件里真的嵌进了图、真的能点开视频链接**。
"""
import json
import os
import re
from pathlib import Path

import pytest

from core import figures, store
from generators import deck, deck_html, docx_build, outline as O, pdf_build, pptx_build
from support import three_rows

HAS_PPTX = pptx_build.pptx_available()
HAS_DOCX = docx_build.docx_available()


@pytest.fixture(scope="module")
def deck_ready(tmp_path_factory):
    """一份真跑过图表渲染的完整课件底座（含图），本模块共用。"""
    from core import store as S
    S.save_items(three_rows())
    S.rebuild_index()
    o = O.build_outline("高质量开展党纪学习教育")
    slides = deck.plan(o)
    info = deck.render_figures(slides, o["topic"])
    return o, slides, info


def test_figures_are_real_png_files(deck_ready):
    paths = deck_ready[2]["paths"]
    assert paths, "有数据就要出图，一张图都没有说明图表链路断了"
    for p in paths:
        raw = Path(p).read_bytes()
        assert raw[:8] == b"\x89PNG\r\n\x1a\n" and len(raw) > 2000, p


def test_figure_kinds_are_diverse():
    for kind in ("bar", "pie", "timeline", "stat", "flow", "quote"):
        assert kind in figures.FIGURE_FUNCS


@pytest.mark.skipif(not HAS_PPTX, reason="未安装 python-pptx")
def test_pptx_embeds_figures_and_video_links(deck_ready):
    o, slides, _ = deck_ready
    got = pptx_build.render(slides, o, name="pytest-deck")
    path = Path(got["path"])
    assert path.is_file() and got["size_kb"] > 20 and not got["missing_images"]
    from pptx import Presentation
    prs = Presentation(str(path))
    assert len(prs.slides) == got["slides"]
    addrs = [r.hyperlink.address for s in prs.slides for sh in s.shapes
             if sh.has_text_frame for p in sh.text_frame.paragraphs for r in p.runs
             if r.hyperlink and r.hyperlink.address]
    http = [a for a in addrs if a.startswith("http")]
    assert http, "课件里的视频/来源链接必须是真超链接，不是打印出来的文字"
    pics = sum(1 for s in prs.slides for sh in s.shapes if sh.shape_type == 13)
    assert pics >= 1, "图文并茂：pptx 里必须真的嵌进了图片"


@pytest.mark.skipif(not HAS_PPTX, reason="未安装 python-pptx")
def test_pptx_reports_missing_image_instead_of_silently_dropping_it(deck_ready):
    o, slides, _ = deck_ready
    s = next(x for x in slides if x.get("image"))
    origin = s["image"]["local"]
    s["image"] = {"local": str(Path(origin).parent / "不存在.jpg"), "alt": "x"}
    got = pptx_build.render(slides, o, name="pytest-missing")
    assert got["missing_images"], "图文件不在时必须报出来，不能装作有图"


@pytest.mark.skipif(not HAS_DOCX, reason="未安装 python-docx")
def test_docx_carries_sections_and_reference_list(deck_ready):
    o, _s, _i = deck_ready
    got = docx_build.render(o, name="pytest-doc")
    path = Path(got["path"])
    assert path.is_file() and got["size_kb"] > 15
    from docx import Document
    doc = Document(str(path))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "参考资料" in text and "｜" in text
    assert "http" in text, "Word 材料里必须能看到可核验的 URL"


@pytest.mark.skipif(not HAS_DOCX, reason="未安装 python-docx")
def test_markdown_falls_back_to_docx_without_losing_text(deck_ready, tmp_path):
    o, _s, _i = deck_ready
    dst = tmp_path / "pytest-md2.docx"
    got = docx_build.markdown_to_docx(O.to_markdown(o), dst)
    assert got and Path(got["path"]).is_file(), "没有 python-docx 时该走不通，走到了就必须落盘"
    from docx import Document
    text = "\n".join(p.text for p in Document(str(dst)).paragraphs)
    assert len(text) > 200 and o["topic"][:6] in text, "Markdown 转 Word 不能把正文丢一半"


def test_html_deck_is_offline_readable_and_has_clickable_videos(deck_ready):
    o, slides, _ = deck_ready
    html, out_dir, assets = deck_html.render(slides, o, name="pytest-html")
    text = Path(html).read_text(encoding="utf-8")
    assert "<img" in text and assets, "HTML 版必须带图，而且图要真的拷进 assets 目录"
    assert 'src="assets/' in text, "资源要走相对路径，整个目录拷走还能打开"
    assert 'class="vcard"' in text, "科普视频要做成卡片，不能只在大纲里躺着"
    assert re.search(r'<a href="https?://', text), "视频链接必须能点开，不是纯文本 URL"
    for a in assets:
        assert Path(a).is_file()


def test_html_print_hint_points_at_the_right_file(deck_ready):
    hint = deck_html.to_pdf_hint("D:/x/y/index.html")
    assert "index.html" in hint and ("打印" in hint or "Ctrl" in hint)


def test_pdf_engines_report_what_this_machine_can_do():
    eng = pdf_build.engines()
    assert set(eng) >= {"office_com", "browser", "any_pdf"}
    assert isinstance(eng["any_pdf"], bool)


@pytest.mark.skipif(not pdf_build.engines()["any_pdf"], reason="本机没有可用的 PDF 引擎")
@pytest.mark.skipif(os.environ.get("DANGJIAN_TEST_PDF") != "1",
                    reason="PDF 要起 Office/浏览器进程，慢；显式设 DANGJIAN_TEST_PDF=1 才跑")
def test_pdf_is_produced_from_the_deck(deck_ready):
    o, slides, _ = deck_ready
    got = pdf_build.build_pdf(outline=o, slides=slides, name="pytest-pdf")
    assert Path(got["path"]).is_file() and got["pages"] >= 1
