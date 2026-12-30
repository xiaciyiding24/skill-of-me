# -*- coding: utf-8 -*-
"""文档模型与多目标渲染（Markdown / HTML / Word）。

为什么先有"块"再渲染：学习手册、日课单、速记卡、成绩单、错题本的内容
是同一套，要同时落到 Obsidian（Markdown）、打印用 Word（docx）、离线浏览
用 HTML。写三套渲染逻辑必然漂移，所以统一成 block 模型，一处组稿、三处落地。

docx 是可选依赖：缺 python-docx 时 to_docx 抛 DocumentError，调用方回落到
md/html 并在返回值里说明——不能因为少了个包就让整个交付失败。
"""
from __future__ import annotations

import html as _html
from datetime import datetime

BLOCK_TYPES = ("h1", "h2", "h3", "p", "bullets", "numbered", "table", "quote",
               "note", "pagebreak", "kv", "answer_block")


class DocumentError(RuntimeError):
    pass


def doc(title: str, blocks: list, meta: dict | None = None) -> dict:
    return {"title": title, "blocks": blocks, "meta": meta or {},
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}


def h1(t): return {"type": "h1", "text": t}
def h2(t): return {"type": "h2", "text": t}
def h3(t): return {"type": "h3", "text": t}
def p(t): return {"type": "p", "text": t}
def bullets(items): return {"type": "bullets", "items": [str(i) for i in items]}
def numbered(items): return {"type": "numbered", "items": [str(i) for i in items]}
def quote(t): return {"type": "quote", "text": t}
def note(t, level="info"): return {"type": "note", "text": t, "level": level}
def pagebreak(): return {"type": "pagebreak"}
def kv(pairs, headers=("项目", "内容")):
    return {"type": "table", "headers": list(headers),
            "rows": [[str(k), str(v)] for k, v in pairs]}
def table(headers, rows):
    return {"type": "table", "headers": list(headers),
            "rows": [[("" if c is None else str(c)) for c in r] for r in rows]}
def answer_block(text, analysis=None, extra=None):
    """答案与解析单独成块，好让三种渲染器统一加粗、加色，也统一做"卷面/答案分离"。"""
    b = {"type": "answer_block", "text": str(text)}
    if analysis:
        b["analysis"] = str(analysis)
    if extra:
        b["extra"] = str(extra)
    return b


def _unknown_block(t) -> DocumentError:
    # kv 只是 table 的语法糖，渲染器里没有独立分支，所以不列进"已支持"
    supported = [x for x in BLOCK_TYPES if x != "kv"]
    return DocumentError(f"渲染器不支持的块类型 {t!r}，已支持的类型："
                         f"{'、'.join(supported)}。新增类型要在三种渲染里都实现，"
                         f"不能让内容静默消失。")


# ---------------------------------------------------------------- Markdown


def _md_text(t) -> str:
    """正文转义。

    .md 是给 Obsidian 直接渲染的，题干里混进来的 <script> 不转义就等于把注入面
    写进用户的仓库；HTML 那条路有 html.escape，Markdown 这条以前没有。
    """
    return (str(t).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace("\r\n", "\n").strip("\n"))


def _md_cell(t) -> str:
    """表格单元格：裸 | 会把列撑破，换行会把整张表切断。"""
    return _md_text(t).replace("|", "\\|").replace("\n", "<br>")


def to_md(model: dict) -> str:
    def s(t):
        return _md_text(t)

    out = [f"# {s(model['title'])}", ""]
    meta = model.get("meta") or {}
    if meta.get("subtitle"):
        out += [f"> {s(meta['subtitle'])}", ""]
    for b in model["blocks"]:
        t = b["type"]
        if t == "h1":
            out += [f"# {s(b['text'])}", ""]
        elif t == "h2":
            out += [f"## {s(b['text'])}", ""]
        elif t == "h3":
            out += [f"### {s(b['text'])}", ""]
        elif t == "p":
            out += [s(b["text"]), ""]
        elif t == "bullets":
            out += [f"- {s(i)}" for i in b["items"]] + [""]
        elif t == "numbered":
            out += [f"{i}. {s(v)}" for i, v in enumerate(b["items"], 1)] + [""]
        elif t == "quote":
            out += [f"> {s(b['text'])}", ""]
        elif t == "note":
            mark = {"info": "说明", "warn": "注意", "block": "禁止", "verify": "待核对"}.get(
                b.get("level", "info"), "说明")
            out += [f"**[{mark}]** {s(b['text'])}", ""]
        elif t == "answer_block":
            lines = [f"**{s(b['text'])}**"]
            if b.get("analysis"):
                lines.append(f"解析：{s(b['analysis'])}")
            if b.get("extra"):
                lines.append(s(b["extra"]))
            out += lines + [""]
        elif t == "pagebreak":
            out += ["---", ""]
        elif t == "table":
            head = b["headers"]
            out += ["| " + " | ".join(_md_cell(h) for h in head) + " |",
                    "| " + " | ".join(["---"] * len(head)) + " |"]
            out += ["| " + " | ".join(_md_cell(c) for c in r) + " |"
                    for r in b["rows"]] + [""]
        else:
            raise _unknown_block(t)
    return "\n".join(out).rstrip() + "\n"


# ---------------------------------------------------------------- HTML


_CSS = """
body{font-family:-apple-system,"Microsoft YaHei",sans-serif;max-width:900px;margin:2rem auto;
padding:0 1rem;line-height:1.7;color:#1c2430}
h1{border-bottom:2px solid #1f5c8b;padding-bottom:.3rem}
h2{color:#1f5c8b;margin-top:1.6rem}
table{border-collapse:collapse;width:100%;margin:.8rem 0}
th,td{border:1px solid #ccd6e0;padding:.45rem .6rem;text-align:left;vertical-align:top}
th{background:#eef4f9}
blockquote{border-left:4px solid #1f5c8b;margin:.6rem 0;padding:.2rem .8rem;background:#f6f9fc}
.note{border-left:4px solid #b8860b;background:#fdf8ec;padding:.5rem .8rem;margin:.7rem 0}
.note.block{border-color:#b3261e;background:#fdf1f0}
.note.verify{border-color:#7a5cc0;background:#f6f2fd}
.ans{color:#1f5c8b;font-weight:600}
hr{margin:2rem 0;border:0;border-top:1px solid #ccd6e0}
.pagebreak{page-break-after:always;break-after:page}
@media print{
  body{max-width:none;margin:0;padding:0;font-size:10.5pt}
  .pagebreak{margin:0}
  table,.note,blockquote,h2,h3{page-break-inside:avoid}
  a{color:inherit;text-decoration:none}
}
"""


def to_html(model: dict) -> str:
    def esc(t):
        return _html.escape(str(t))
    parts = [f"<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>"
             f"<title>{esc(model['title'])}</title><style>{_CSS}</style></head><body>"]
    for b in model["blocks"]:
        t = b["type"]
        if t == "h1":
            parts.append(f"<h1>{esc(b['text'])}</h1>")
        elif t == "h2":
            parts.append(f"<h2>{esc(b['text'])}</h2>")
        elif t == "h3":
            parts.append(f"<h3>{esc(b['text'])}</h3>")
        elif t == "p":
            parts.append(f"<p>{esc(b['text'])}</p>")
        elif t == "bullets":
            parts.append("<ul>" + "".join(f"<li>{esc(i)}</li>" for i in b["items"]) + "</ul>")
        elif t == "numbered":
            parts.append("<ol>" + "".join(f"<li>{esc(i)}</li>" for i in b["items"]) + "</ol>")
        elif t == "quote":
            parts.append(f"<blockquote>{esc(b['text'])}</blockquote>")
        elif t == "note":
            parts.append(f"<div class='note {esc(b.get('level','info'))}'>{esc(b['text'])}</div>")
        elif t == "answer_block":
            parts.append(f"<p class='ans'>{esc(b['text'])}</p>")
            if b.get("analysis"):
                parts.append(f"<p>解析：{esc(b['analysis'])}</p>")
            if b.get("extra"):
                parts.append(f"<p>{esc(b['extra'])}</p>")
        elif t == "pagebreak":
            parts.append("<div class='pagebreak'></div>")
        elif t == "table":
            parts.append("<table><thead><tr>" +
                         "".join(f"<th>{esc(h)}</th>" for h in b["headers"]) +
                         "</tr></thead><tbody>" +
                         "".join("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in r) + "</tr>"
                                 for r in b["rows"]) + "</tbody></table>")
        else:
            raise _unknown_block(t)
    parts.append("</body></html>")
    return "".join(parts)


# ---------------------------------------------------------------- Word


def to_docx(model: dict, path) -> str:
    try:
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml.ns import qn
        from docx.shared import Pt
    except Exception as exc:          # pragma: no cover - 取决于本机是否装包
        raise DocumentError(f"缺少 python-docx（{exc}），无法输出 Word，已回落 md/html") from exc

    d = Document()
    style = d.styles["Normal"]
    style.font.name = "微软雅黑"
    style.font.size = Pt(10.5)
    rpr = style.element.get_or_add_rPr()
    rpr.rFonts.set(qn("w:eastAsia"), "微软雅黑")

    title_p = d.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title_p.add_run(model["title"])
    run.bold = True
    run.font.size = Pt(20)
    meta = model.get("meta") or {}
    if meta.get("subtitle"):
        sub = d.add_paragraph()
        sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
        sub.add_run(meta["subtitle"]).font.size = Pt(11)
    d.add_paragraph(f"生成时间：{model.get('generated_at','')}")

    for b in model["blocks"]:
        t = b["type"]
        if t == "h1":
            d.add_heading(b["text"], level=1)
        elif t == "h2":
            d.add_heading(b["text"], level=2)
        elif t == "h3":
            d.add_heading(b["text"], level=3)
        elif t == "p":
            d.add_paragraph(b["text"])
        elif t == "bullets":
            for i in b["items"]:
                d.add_paragraph(i, style="List Bullet")
        elif t == "numbered":
            for i in b["items"]:
                d.add_paragraph(i, style="List Number")
        elif t == "quote":
            p_ = d.add_paragraph(b["text"])
            p_.paragraph_format.left_indent = Pt(18)
            p_.runs[0].italic = True
        elif t == "note":
            p_ = d.add_paragraph()
            label = {"info": "说明", "warn": "注意", "block": "禁止",
                     "verify": "待核对"}.get(b.get("level", "info"), "说明")
            head = p_.add_run(f"【{label}】 ")
            head.bold = True
            p_.add_run(b["text"])
        elif t == "pagebreak":
            d.add_page_break()
        elif t == "answer_block":
            p_ = d.add_paragraph()
            p_.add_run(b["text"]).bold = True
            if b.get("analysis"):
                d.add_paragraph(f"解析：{b['analysis']}")
            if b.get("extra"):
                d.add_paragraph(b["extra"])
        elif t == "table":
            headers, rows = b["headers"], b["rows"]
            tbl = d.add_table(rows=1, cols=len(headers))
            tbl.style = "Table Grid"
            for i, h in enumerate(headers):
                cell = tbl.rows[0].cells[i]
                cell.text = str(h)
                for r in cell.paragraphs[0].runs:
                    r.bold = True
            for row in rows:
                cells = tbl.add_row().cells
                for i, value in enumerate(row[:len(headers)]):
                    cells[i].text = str(value)
        else:
            raise _unknown_block(t)
    path = str(path)
    d.save(path)
    return path
