# -*- coding: utf-8 -*-
"""Word 学习材料渲染器。

Word 版按"文档"排，不按幻灯片排——同一份大纲在这里会展开成带小标题、
配图、图注、引文块和文末参考资料的学习材料，比把 PPT 页面直接搬过来可读得多。

没装 python-docx 时退化成 Markdown（render_markdown 始终可用），
不静默产出一个打不开的 .docx。
"""
from pathlib import Path

from core import terms
from core.util import OUTPUT_DIR, ensure_dirs, now_cn, slug, truncate

from . import outline as OL

try:
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor
    HAS_DOCX = True
except ImportError:
    HAS_DOCX = False

FONT = "微软雅黑"
FONT_BODY = "宋体"
RED = RGBColor(0x8C, 0x12, 0x18)
GOLD = RGBColor(0xA8, 0x83, 0x2E)
INK = RGBColor(0x2D, 0x2D, 0x30)
GREY = RGBColor(0x6B, 0x6B, 0x70)
BLUE = RGBColor(0x1C, 0x4E, 0x84)


def docx_available():
    return HAS_DOCX


def _run(p, text, size=12, bold=False, color=INK, font=FONT_BODY, italic=False):
    r = p.add_run(text)
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.italic = italic
    r.font.color.rgb = color
    r.font.name = font
    # 只设 font.name 时中文会回落到主题字体，宋体只作用于西文——必须补 eastAsia
    rPr = r._element.get_or_add_rPr()
    rf = rPr.find(qn("w:rFonts"))
    if rf is None:
        rf = rPr.makeelement(qn("w:rFonts"), {})
        rPr.append(rf)
    rf.set(qn("w:eastAsia"), font)
    rf.set(qn("w:ascii"), font)
    rf.set(qn("w:hAnsi"), font)
    return r


def _para(doc, text="", size=12, bold=False, color=INK, font=FONT_BODY, align=None,
          space_after=6, space_before=0, line=1.5, indent=None, italic=False):
    p = doc.add_paragraph()
    if align is not None:
        p.alignment = align
    pf = p.paragraph_format
    pf.space_after = Pt(space_after)
    pf.space_before = Pt(space_before)
    pf.line_spacing = line
    if indent:
        pf.left_indent = Cm(indent)
    if text:
        _run(p, text, size, bold, color, font, italic)
    return p


def _heading(doc, text, level=1):
    sizes = {0: 22, 1: 16, 2: 13.5}
    colors = {0: RED, 1: RED, 2: INK}
    p = _para(doc, "", space_after=6, space_before=14 if level else 0)
    _run(p, text, sizes.get(level, 13), True, colors.get(level, INK), FONT)
    return p


def _image(doc, img, width_cm=13.5):
    if not img or not img.get("local"):
        return False
    p = Path(img["local"])
    if not p.is_file():
        return False
    try:
        doc.add_picture(str(p), width=Cm(width_cm))
    except Exception:
        return False
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap = img.get("alt") or ""
    if img.get("generated"):
        cap = (cap + "　" if cap else "") + "（本图由素材数据生成）"
    if cap:
        _para(doc, f"图：{truncate(cap, 80, '')}", size=9, color=GREY,
              align=WD_ALIGN_PARAGRAPH.CENTER, space_after=10, font=FONT)
    return True


def _link(p, text, url):
    """python-docx 没有超链接 API，得自己拼 OOXML。

    结构必须是 <w:p><w:hyperlink r:id><w:r>…</w:r></w:hyperlink></w:p>——
    把 w:hyperlink 塞进 w:rPr 里 Word 会直接判文件损坏。
    """
    if not url:
        _run(p, text, 10.5, False, BLUE, FONT_BODY)
        return
    try:
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        from docx.oxml import OxmlElement
        r_id = p.part.relate_to(url, RT.HYPERLINK, is_external=True)
    except Exception:
        _run(p, text, 10.5, False, BLUE, FONT_BODY)
        return
    try:
        hl = OxmlElement("w:hyperlink")
        hl.set(qn("r:id"), r_id)
        r = OxmlElement("w:r")
        rPr = OxmlElement("w:rPr")
        rf = OxmlElement("w:rFonts")
        for a in ("w:ascii", "w:hAnsi", "w:eastAsia"):
            rf.set(qn(a), FONT_BODY)
        rPr.append(rf)
        col = OxmlElement("w:color"); col.set(qn("w:val"), "1C4E84"); rPr.append(col)
        sz = OxmlElement("w:sz"); sz.set(qn("w:val"), "21"); rPr.append(sz)
        u = OxmlElement("w:u"); u.set(qn("w:val"), "single"); rPr.append(u)
        r.append(rPr)
        t = OxmlElement("w:t")
        t.set(qn("xml:space"), "preserve")
        t.text = text
        r.append(t)
        hl.append(r)
        p._p.append(hl)
    except Exception:
        _run(p, text, 10.5, False, BLUE, FONT_BODY)


# ------------------------------------------------------------------ 主渲染
def render(outline, name=None, include_gaps=True):
    """outline -> .docx。所有正文先过 terms.check_or_raise。"""
    if not HAS_DOCX:
        return render_markdown(outline, name=name, ext=".md")
    ensure_dirs()
    doc = Document()
    for sec in doc.sections:
        sec.orientation = WD_ORIENT.PORTRAIT
        sec.top_margin = sec.bottom_margin = Cm(2.4)
        sec.left_margin = sec.right_margin = Cm(2.6)
    cp = doc.core_properties
    cp.title = outline.get("topic", "")
    cp.author = "dangjian-material-studio"
    cp.comments = f"抽取式生成于 {now_cn()}；每条要点均标注出处"

    _para(doc, outline.get("topic", ""), size=24, bold=True, color=RED, font=FONT,
          align=WD_ALIGN_PARAGRAPH.CENTER, space_after=10, space_before=24)
    meta = []
    if outline.get("audience"):
        meta.append(f"学习对象：{outline['audience']}")
    if outline.get("duration_min"):
        meta.append(f"建议时长：{outline['duration_min']} 分钟")
    meta.append(f"证据材料：{len(outline.get('evidence_ids') or [])} 篇")
    meta.append(f"整理时间：{now_cn()[:10]}")
    _para(doc, "　　".join(meta), size=11, color=GREY, align=WD_ALIGN_PARAGRAPH.CENTER,
          space_after=4, font=FONT)
    _para(doc, "本材料为抽取式整理：所有论述均摘自公开党媒原文并标注出处，未作改写与推测。",
          size=10, color=GREY, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=18, font=FONT)

    _heading(doc, "目录", 1)
    for s in outline.get("sections") or []:
        if s.get("kind") == "video":
            continue
        _para(doc, f"{s.get('no')}. {s.get('title')}", size=12, space_after=3, indent=0.6, font=FONT)

    for s in outline.get("sections") or []:
        if s.get("kind") == "video":
            _heading(doc, f"{s.get('no', '')}. {s.get('title', '延伸学习·视频')}", 1)
            _para(doc, "以下视频链接于生成时从视频栏目页面实时抓取。视频页可能下架，"
                       "使用前请点开确认。不下载、不转存、不二次上传。",
                  size=10.5, color=GREY, space_after=10)
            for i, v in enumerate(s.get("videos") or [], 1):
                t = v.get("title") or ""
                title = t if t and not t.startswith("VIDE") else "（未取到标题，请点开链接确认）"
                _para(doc, f"{i}. {terms.check_or_raise(title, autofix=True)}", size=12,
                      bold=True, space_after=2, font=FONT)
                bits = [x for x in [v.get("column", ""), v.get("site", ""), v.get("published", "")] if x]
                state = ("已回访确认可访问" if v.get("reachable") is True
                         else "回访失败，链接可能已失效" if v.get("reachable") is False
                         else "未回访")
                bits.append(state)
                _para(doc, "　".join(bits), size=10, color=GREY, space_after=2, indent=0.6)
                p = _para(doc, "", space_after=10, indent=0.6)
                _link(p, truncate(v.get("url", ""), 90, ""), v.get("url", ""))
            continue

        _heading(doc, f"{s.get('no', '')}. {s.get('title', '')}", 1)
        if not s.get("bullets"):
            _para(doc, "【本节在素材库中未找到可直接引用的原文。请补采材料后重新生成，"
                       "或由备课人自行撰写并另行标注出处。】", size=11, color=GOLD,
                  space_after=10, indent=0.4)
        for i, b in enumerate(s.get("bullets") or [], 1):
            _para(doc, f"（{i}）{terms.check_or_raise(b['text'], autofix=True)}",
                  size=12, space_after=2, line=1.6, indent=0.4)
            p = _para(doc, "", size=9.5, space_after=10, indent=0.8, line=1.3)
            _run(p, f"出处：{truncate(b.get('source',''), 40, '')}｜{b.get('published') or '无日期'}｜",
                 9.5, False, GREY, FONT_BODY)
            _link(p, truncate(b.get("url", ""), 60, ""), b.get("url", ""))
        for q in s.get("quotes") or []:
            _para(doc, f"“{terms.check_or_raise(q['text'], autofix=True)}”", size=12, italic=False,
                  color=RED, space_before=6, space_after=2, indent=1.0, line=1.6)
            _para(doc, f"—— {truncate(q.get('cite',''), 90, '')}", size=9.5, color=GREY,
                  space_after=12, indent=1.0, align=WD_ALIGN_PARAGRAPH.RIGHT)
        _image(doc, s.get("image"))

    if include_gaps and outline.get("gaps"):
        _heading(doc, "使用本材料前请先补齐", 1)
        for g in outline["gaps"]:
            _para(doc, f"· {g}", size=11, color=GOLD, space_after=5, indent=0.4)
    if outline.get("image_errors"):
        _heading(doc, "配图抓取失败清单", 1)
        for e in outline["image_errors"][:15]:
            _para(doc, f"· {e['title']}：{e['error']}", size=10, color=GREY, space_after=4, indent=0.4)
        _para(doc, "缺图部分已改用文字表述或数据图，不影响内容准确性。", size=10, color=GREY,
              space_after=8, indent=0.4)
    if outline.get("references"):
        _heading(doc, "参考资料", 1)
        for r in outline["references"]:
            _para(doc, r, size=10, color=INK, space_after=5, line=1.4)

    stem = slug(name or outline.get("topic") or "material", 40)
    path = OUTPUT_DIR / f"{stem}-学习材料-{now_cn()[:10]}.docx"
    doc.save(str(path))
    return {"path": str(path), "engine": "python-docx",
            "size_kb": round(Path(path).stat().st_size / 1024, 1),
            "sections": len(outline.get("sections") or []),
            "bullets": sum(len(s.get("bullets") or []) for s in outline.get("sections") or []),
            "images": sum(1 for s in outline.get("sections") or [] if s.get("image"))}


def render_markdown(outline, name=None, ext=".md"):
    """python-docx 不可用时的兜底：同一份大纲输出 Markdown，内容一致、只是排版朴素。"""
    ensure_dirs()
    stem = slug(name or outline.get("topic") or "material", 40)
    path = OUTPUT_DIR / f"{stem}-学习材料-{now_cn()[:10]}{ext}"
    path.write_text(OL.to_markdown(outline), encoding="utf-8", newline="\n")
    return {"path": str(path), "engine": "markdown-fallback",
            "note": "未安装 python-docx，已输出 Markdown。可用 Word 打开后另存为 .docx，"
                    "或 pip install python-docx 后重新生成。",
            "size_kb": round(path.stat().st_size / 1024, 1),
            "sections": len(outline.get("sections") or [])}


def markdown_to_docx(text, path, title=""):
    """把一份 Markdown 文本（日历、笔记这类非大纲材料）渲成 docx。

    只认 # / ## / ### 标题、- 列表、| 表格行和普通段落——够用即可，
    不做通用 Markdown 引擎；粗体标记在写材料时是给人看的，不是给渲染器看的。
    """
    if not docx_available():
        return None
    doc = Document()
    for line in (text or "").split("\n"):
        raw = line.rstrip()
        if not raw.strip():
            continue
        if raw.startswith("# "):
            _para(doc, raw[2:].strip(), size=20, bold=True, font=FONT, space_after=12)
        elif raw.startswith("## "):
            _heading(doc, raw[3:].strip(), 1)
        elif raw.startswith("### "):
            _heading(doc, raw[4:].strip(), 2)
        elif raw.startswith("|"):
            cells = [c.strip() for c in raw.strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in cells if c):
                continue
            _para(doc, "　".join(c.replace("<br>", "｜") for c in cells),
                  size=10, space_after=2)
        elif raw.startswith("> "):
            _para(doc, raw[2:].strip(), size=10.5, color=GREY, italic=True, space_after=6)
        elif raw[:2] in ("- ", "· ") or (raw[:1] == "-" and len(raw) > 2):
            _para(doc, "• " + raw[2:].strip(), size=11.5, space_after=4, line=1.5)
        else:
            clean = raw.replace("**", "").replace("<br>", "｜")
            _para(doc, clean, size=11.5, space_after=6, line=1.6)
    doc.save(str(path))
    return {"path": str(path), "engine": "python-docx",
            "size_kb": round(Path(path).stat().st_size / 1024, 1)}
