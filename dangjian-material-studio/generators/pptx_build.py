# -*- coding: utf-8 -*-
"""python-pptx 课件渲染器：图文并茂 + 视频链接页。

没装 python-pptx 时不要硬撑，明确告诉调用方改用 deck_html——静默产出一个
打不开的 .pptx 比直接报错糟糕得多。

中文字体必须同时设 latin 和 eastAsia：只设 run.font.name 的话，PowerPoint
对中文回落到默认字体，微软雅黑只作用于英文和数字，整份课件中西文粗细不一致。
"""
from pathlib import Path

from core import terms
from core.util import OUTPUT_DIR, ensure_dirs, now_cn, slug, truncate

try:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.oxml.ns import qn
    from pptx.util import Emu, Inches, Pt
    HAS_PPTX = True
except ImportError:
    HAS_PPTX = False

SLIDE_W, SLIDE_H = 13.333, 7.5
RED = (0x8C, 0x12, 0x18)
DEEP_RED = (0xC4, 0x1E, 0x26)
GOLD = (0xC9, 0xA2, 0x4A)
INK = (0x2D, 0x2D, 0x30)
GREY = (0x6B, 0x6B, 0x70)
BG = (0xFC, 0xFA, 0xF7)
FONT = "微软雅黑"


def pptx_available():
    return HAS_PPTX


def _require():
    if not HAS_PPTX:
        raise RuntimeError(
            "未安装 python-pptx，无法生成 .pptx。请先 `pip install python-pptx`，"
            "或改用 HTML 课件（generators/deck_html.py，可直接打印为 PDF）。")


def _font(run, size=18, bold=False, color=INK, name=FONT):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = name
    run.font.color.rgb = RGBColor(*color)
    rPr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rPr.find(qn(tag))
        if el is None:
            el = rPr.makeelement(qn(tag), {})
            rPr.append(el)
        el.set("typeface", name)


def _rect(slide, x, y, w, h, color, line=None):
    sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    sh.fill.solid()
    sh.fill.fore_color.rgb = RGBColor(*color)
    if line:
        sh.line.color.rgb = RGBColor(*line)
        sh.line.width = Pt(0.75)
    else:
        sh.line.fill.background()
    sh.shadow.inherit = False
    return sh


def _textbox(slide, x, y, w, h, anchor=MSO_ANCHOR.TOP):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    return tf


def _para(tf, text, size=18, bold=False, color=INK, first=False, space_after=8,
          align=PP_ALIGN.LEFT, line=1.25):
    p = tf.paragraphs[0] if first else tf.add_paragraph()
    p.alignment = align
    p.space_after = Pt(space_after)
    p.line_spacing = line
    r = p.add_run()
    r.text = text
    _font(r, size, bold, color)
    return p


def _img_ok(img):
    if not img or not img.get("local"):
        return None
    p = Path(img["local"])
    return p if p.is_file() else None


def _fit(path, max_w, max_h):
    """按原图比例缩放，绝不拉伸——党旗党徽变形是不可接受的。"""
    w = h = None
    try:
        from PIL import Image
        with Image.open(path) as im:
            w, h = im.size
    except Exception:
        pass
    if not w or not h:
        return max_w, max_h
    r = min(max_w / w, max_h / h)
    return w * r, h * r


def _add_image(slide, img, x, y, max_w, max_h):
    p = _img_ok(img)
    if p is None:
        return False
    w, h = _fit(str(p), max_w, max_h)
    slide.shapes.add_picture(str(p), Inches(x + (max_w - w) / 2), Inches(y + (max_h - h) / 2),
                             Inches(w), Inches(h))
    return True


def _hyperlink(run, url):
    if not url:
        return
    try:
        run.hyperlink.address = url
    except Exception:
        pass


def _header(slide, title, part="", idx=None):
    _rect(slide, 0, 0, SLIDE_W, 0.12, DEEP_RED)
    _rect(slide, 0, 0.12, SLIDE_W * 0.62, 0.035, GOLD)
    tf = _textbox(slide, 0.75, 0.42, SLIDE_W - 1.5, 0.95)
    label = f"{idx}　{title}" if idx not in (None, "") else title
    _para(tf, truncate(label, 40, "") + (part or ""), size=30, bold=True, color=RED, first=True)
    _rect(slide, 0.78, 1.42, 1.05, 0.055, GOLD)


def _footer(slide, text, no, total):
    if text:
        tf = _textbox(slide, 0.75, SLIDE_H - 0.78, SLIDE_W - 2.1, 0.62)
        _para(tf, truncate(text, 150, ""), size=10.5, color=GREY, first=True, line=1.15)
    tf = _textbox(slide, SLIDE_W - 1.35, SLIDE_H - 0.62, 0.7, 0.36)
    _para(tf, f"{no} / {total}", size=11, color=GREY, first=True, align=PP_ALIGN.RIGHT)


def _blank(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _rect(s, 0, 0, SLIDE_W, SLIDE_H, BG)
    return s


# ------------------------------------------------------------------ 各页型
def _s_title(sl, s):
    _rect(sl, 0, 0, SLIDE_W, 0.16, DEEP_RED)
    _rect(sl, 0, SLIDE_H - 0.16, SLIDE_W, 0.16, DEEP_RED)
    if _img_ok(s.get("image")):
        _add_image(sl, s["image"], SLIDE_W - 5.1, 1.25, 4.35, 4.35)
        tw = SLIDE_W - 6.1
    else:
        tw = SLIDE_W - 1.6
    tf = _textbox(sl, 0.85, 2.05, tw, 2.6, anchor=MSO_ANCHOR.MIDDLE)
    _para(tf, truncate(s.get("title"), 46, ""), size=42, bold=True, color=RED, first=True, line=1.22)
    _rect(sl, 0.9, 4.35, 1.5, 0.07, GOLD)
    tf2 = _textbox(sl, 0.85, 4.7, tw, 1.5)
    bits = [b.strip() for b in str(s.get("subtitle") or "").split("　") if b.strip()]
    for i, bit in enumerate(bits):
        _para(tf2, bit, size=16, color=GREY, first=(i == 0), space_after=6)
    _footer(sl, s.get("footer"), s.get("no"), s.get("total"))


def _s_toc(sl, s):
    _header(sl, s.get("title"))
    items = s.get("items") or []
    tf = _textbox(sl, 1.0, 1.85, SLIDE_W - 2.0, 5.0)
    for i, it in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(15)
        r = p.add_run(); r.text = f"{it.get('no')}　"
        _font(r, 20, True, GOLD)
        r2 = p.add_run(); r2.text = str(it.get("title", ""))
        _font(r2, 21, True, INK)
        r3 = p.add_run(); r3.text = f"　　{it.get('count', 0)} 条要点"
        _font(r3, 13, False, GREY)
    _footer(sl, s.get("footer"), s.get("no"), s.get("total"))


def _s_section(sl, s):
    _rect(sl, 0, 0, SLIDE_W, 0.16, DEEP_RED)
    tf = _textbox(sl, 1.0, 2.2, SLIDE_W - 2.0, 3.0, anchor=MSO_ANCHOR.MIDDLE)
    _para(tf, str(s.get("no_label") or ""), size=88, bold=True, color=GOLD, first=True,
          align=PP_ALIGN.CENTER, space_after=4)
    _para(tf, truncate(s.get("title"), 30, ""), size=38, bold=True, color=RED,
          align=PP_ALIGN.CENTER)
    _rect(sl, SLIDE_W / 2 - 0.75, 5.45, 1.5, 0.06, GOLD)
    _footer(sl, s.get("footer"), s.get("no"), s.get("total"))


def _s_bullets(sl, s):
    _header(sl, truncate(s.get("title"), 34, ""), part=s.get("part"))
    has_img = _img_ok(s.get("image")) is not None
    bw = SLIDE_W - 6.0 if has_img else SLIDE_W - 1.6
    tf = _textbox(sl, 0.85, 1.75, bw, 4.9)
    for i, b in enumerate(s.get("items") or []):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(6)
        p.line_spacing = 1.28
        r = p.add_run(); r.text = "◆ "
        _font(r, 13, True, DEEP_RED)
        r2 = p.add_run(); r2.text = terms.check_or_raise(b.get("text", ""), autofix=True)
        _font(r2, 17, False, INK)
        pc = tf.add_paragraph()
        pc.space_after = Pt(15)
        rc = pc.add_run(); rc.text = f"出处：{truncate(b.get('cite',''), 60, '')}"
        _font(rc, 10.5, False, GREY)
        _hyperlink(rc, b.get("url"))
    if has_img:
        _add_image(sl, s["image"], SLIDE_W - 4.95, 1.85, 4.15, 3.6)
        cap = _textbox(sl, SLIDE_W - 4.95, 5.55, 4.15, 0.95)
        _para(cap, truncate(s["image"].get("alt") or "配图", 60, ""), size=11, color=GREY,
              first=True, align=PP_ALIGN.CENTER, line=1.2)
    _footer(sl, s.get("footer"), s.get("no"), s.get("total"))


def _s_quote(sl, s):
    _header(sl, truncate(s.get("title"), 34, ""))
    _rect(sl, 1.0, 2.05, 0.14, 3.5, DEEP_RED)
    _rect(sl, 1.14, 2.05, SLIDE_W - 2.2, 3.5, (255, 255, 255))
    tf = _textbox(sl, 1.7, 2.4, SLIDE_W - 3.2, 2.5, anchor=MSO_ANCHOR.MIDDLE)
    _para(tf, "“" + terms.check_or_raise(s.get("text", ""), autofix=True) + "”",
          size=23, bold=False, color=INK, first=True, line=1.6)
    tf2 = _textbox(sl, 1.7, 4.85, SLIDE_W - 3.2, 0.55)
    _para(tf2, "—— " + truncate(s.get("cite", ""), 90, ""), size=13, color=GREY, first=True,
          align=PP_ALIGN.RIGHT)
    _footer(sl, s.get("footer"), s.get("no"), s.get("total"))


def _s_figure(sl, s):
    _header(sl, truncate(s.get("title"), 34, ""))
    if _img_ok(s.get("image")):
        _add_image(sl, s["image"], 1.4, 1.8, SLIDE_W - 2.8, 4.55)
        cap = _textbox(sl, 1.4, 6.45, SLIDE_W - 2.8, 0.5)
        _para(cap, truncate(s["image"].get("alt") or "", 80, ""), size=12, color=GREY,
              first=True, align=PP_ALIGN.CENTER)
    else:
        tf = _textbox(sl, 1.4, 2.6, SLIDE_W - 2.8, 2.0, anchor=MSO_ANCHOR.MIDDLE)
        _para(tf, s.get("figure_skipped") or "本页无可用配图", size=18, color=GREY, first=True,
              align=PP_ALIGN.CENTER)
    _footer(sl, s.get("footer"), s.get("no"), s.get("total"))


def _s_video(sl, s):
    """视频页：链接做成可点击超链接。

    不把视频文件塞进 pptx——站方播放器接口随时会变，本地存的副本既占体积又会过期，
    讲课现场点开原页面播放才是可靠做法。
    """
    _header(sl, truncate(s.get("title"), 34, ""))
    y = 1.8
    for c in (s.get("cards") or [])[:3]:
        _rect(sl, 0.9, y, SLIDE_W - 1.8, 1.42, (255, 255, 255), line=(0xE3, 0xDD, 0xD4))
        _rect(sl, 0.9, y, 0.09, 1.42, DEEP_RED)
        badge = _textbox(sl, 1.15, y + 0.36, 0.7, 0.7, anchor=MSO_ANCHOR.MIDDLE)
        _para(badge, "▶", size=26, bold=True, color=DEEP_RED, first=True, align=PP_ALIGN.CENTER)
        tf = _textbox(sl, 2.05, y + 0.16, SLIDE_W - 3.1, 1.15)
        _para(tf, truncate(c.get("title"), 44, ""), size=17, bold=True, color=INK, first=True,
              space_after=4)
        state = ("✓ 采集时已确认可访问" if c.get("reachable") is True
                 else "✗ 采集时已失效，请勿使用" if c.get("reachable") is False
                 else "未回访，请点开确认")
        meta = "　".join(x for x in [c.get("column", ""), c.get("published", ""), state] if x)
        _para(tf, truncate(meta, 70, ""), size=11, color=GREY, space_after=3)
        p = tf.add_paragraph()
        r = p.add_run(); r.text = truncate(c.get("url", ""), 76, "")
        _font(r, 10.5, False, (0x1C, 0x4E, 0x84))
        _hyperlink(r, c.get("url"))
        y += 1.62
    _footer(sl, s.get("footer"), s.get("no"), s.get("total"))


def _s_note(sl, s):
    _header(sl, truncate(s.get("title"), 34, ""))
    _rect(sl, 0.9, 1.85, SLIDE_W - 1.8, 4.5, (0xFF, 0xF8, 0xE6), line=(0xE8, 0xD9, 0xA8))
    tf = _textbox(sl, 1.35, 2.2, SLIDE_W - 2.7, 3.9)
    if s.get("text"):
        _para(tf, terms.check_or_raise(s["text"], autofix=True), size=18, color=(0x5A, 0x4A, 0x1A),
              first=True, line=1.55)
    for i, it in enumerate(s.get("items") or []):
        p = tf.paragraphs[0] if (i == 0 and not s.get("text")) else tf.add_paragraph()
        p.space_after = Pt(11)
        p.line_spacing = 1.4
        r = p.add_run(); r.text = "· "
        _font(r, 15, True, GOLD)
        r2 = p.add_run(); r2.text = truncate(it, 130, "")
        _font(r2, 15, False, (0x5A, 0x4A, 0x1A))
    _footer(sl, s.get("footer"), s.get("no"), s.get("total"))


def _s_refs(sl, s):
    _header(sl, truncate(s.get("title"), 34, ""), part=s.get("part"))
    tf = _textbox(sl, 0.9, 1.8, SLIDE_W - 1.8, 4.7)
    for i, r in enumerate(s.get("items") or []):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(12)
        p.line_spacing = 1.3
        run = p.add_run(); run.text = truncate(r, 150, "")
        _font(run, 12.5, False, (0x4A, 0x4A, 0x4E))
    _footer(sl, s.get("footer"), s.get("no"), s.get("total"))


def _s_closing(sl, s):
    _rect(sl, 0, 0, SLIDE_W, 0.16, DEEP_RED)
    _rect(sl, 0, SLIDE_H - 0.16, SLIDE_W, 0.16, DEEP_RED)
    tf = _textbox(sl, 1.0, 2.5, SLIDE_W - 2.0, 2.6, anchor=MSO_ANCHOR.MIDDLE)
    _para(tf, s.get("text") or "谢谢观看", size=58, bold=True, color=RED, first=True,
          align=PP_ALIGN.CENTER, space_after=16)
    _rect(sl, SLIDE_W / 2 - 0.75, 4.95, 1.5, 0.06, GOLD)
    _para(tf, truncate(s.get("title"), 40, ""), size=20, color=GREY, align=PP_ALIGN.CENTER)
    _footer(sl, s.get("footer"), s.get("no"), s.get("total"))


_RENDERERS = {"title": _s_title, "toc": _s_toc, "section": _s_section, "bullets": _s_bullets,
              "quote": _s_quote, "figure": _s_figure, "video": _s_video, "note": _s_note,
              "refs": _s_refs, "closing": _s_closing}


def render(slides, outline, name=None):
    """slides -> .pptx。所有文本先过 terms.check_or_raise，术语硬伤直接抛错不出文件。"""
    _require()
    ensure_dirs()
    prs = Presentation()
    prs.slide_width = Emu(int(Inches(SLIDE_W)))
    prs.slide_height = Emu(int(Inches(SLIDE_H)))
    prs.core_properties.title = outline.get("topic", "")
    prs.core_properties.author = "dangjian-material-studio"
    prs.core_properties.comments = f"抽取式生成于 {now_cn()}；每条要点均标注出处，可回溯核验"
    missing = []
    made = 0
    for s in slides:
        fn = _RENDERERS.get(s.get("kind"))
        if fn is None:
            continue
        fn(_blank(prs), s)
        made += 1
        img = s.get("image")
        if img and img.get("local") and not Path(img["local"]).is_file():
            missing.append({"slide": s.get("no"), "image": img["local"]})
    stem = slug(name or outline.get("topic") or "deck", 40)
    path = OUTPUT_DIR / f"{stem}-课件-{now_cn()[:10]}.pptx"
    prs.save(str(path))
    return {"path": str(path), "slides": made,
            "missing_images": missing, "engine": "python-pptx",
            "size_kb": round(Path(path).stat().st_size / 1024, 1)}
