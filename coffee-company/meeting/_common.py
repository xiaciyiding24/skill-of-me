#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""meeting 包共享辅助:路径、文件名、输出解析、Markdown 写入、memory 读写、会议知识库沉淀。

所有 meeting 子模块统一复用本模块 + config + state,杜绝重复实现。
"""
from __future__ import annotations
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

# 让本包能找到同目录上层的 config.py / state.py
_THIS_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _THIS_DIR.parent / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import config
import state

# 可选依赖:python-docx(缺失时只生成 md)
HAS_DOCX = False
try:
    from docx import Document
    from docx.shared import Inches as DocxInches, Pt, RGBColor
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    HAS_DOCX = True
except Exception:
    pass

# ── 字体常量 ──
CN_TITLE_FONT = "Microsoft YaHei"
CN_BODY_FONT = "宋体"
EN_FONT = "Arial"

# 路径快捷引用(来自 config)
BASE_DIR = config.BASE_DIR
MEMORY_DIR = config.MEMORY_DIR
ASSETS_DIR = config.MEETINGS_ASSETS_DIR
OUTPUTS_DIR = config.OUTPUTS_DIR
RECORDINGS_DIR = config.RECORDINGS_DIR
TRANSCRIPTS_DIR = config.TRANSCRIPTS_DIR


# ---------------------------------------------------------------------------
# 文件名 / 输出路径 / Markdown 写入
# ---------------------------------------------------------------------------
def safe_filename(name: str) -> str:
    """把任意字符串转为安全的文件名片段。"""
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in str(name))


def resolve_output_paths(
    output_path: Path | None,
    default_stem: str,
    fmt: str,
) -> tuple[Path | None, Path | None]:
    """根据 format 返回 (docx_path, md_path)。无 python-docx 时回退到 md。"""
    if output_path:
        stem = output_path.stem
        parent = output_path.parent
    else:
        stem = default_stem
        parent = OUTPUTS_DIR
    parent.mkdir(parents=True, exist_ok=True)

    md_path = parent / f"{stem}.md"
    if fmt == "md" or not HAS_DOCX:
        return None, md_path
    docx_path = parent / f"{stem}.docx"
    if fmt == "docx":
        return docx_path, None
    return docx_path, md_path  # both


def write_md(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# memory 读写(委托给 state 模块,统一 IO)
# ---------------------------------------------------------------------------
def read_memory(table: str) -> Any:
    return state.read(table)


def write_memory(table: str, data: Any) -> None:
    state.write(table, data)


def append_memory(table: str, record: dict) -> None:
    """追加记录到 list 表,state.append 自动补 ts。"""
    state.append(table, record)


def write_meeting_kb(
    meeting_id: str,
    meeting_type: str,
    date: str,
    decisions: list[str],
    actions: list[dict],
    risks: list[str],
    people: list[str] | None = None,
    tags: list[str] | None = None,
) -> None:
    """把会议决策/行动/风险沉淀到 meeting_kb 知识库。"""
    append_memory("meeting_kb", {
        "meeting_id": meeting_id,
        "type": meeting_type,
        "date": date,
        "decisions": decisions,
        "actions": actions,
        "risks": risks,
        "people": people or [],
        "tags": tags or [],
    })


def append_alert(level: str, agent: str, msg: str, due: str = "", title: str = "") -> None:
    """追加一条告警到 alerts,归属指定 Agent。level: info/urgent。"""
    append_memory("alerts", {
        "level": level,
        "source": agent,
        "title": title or msg[:40],
        "detail": msg,
        "due": due,
        "resolved": False,
    })


def owner_of(meeting_type: str) -> str:
    """会议类型 -> 牵头 Agent。"""
    return config.owner_of(meeting_type)


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _set_doc_default_fonts(doc) -> None:
    """设置 Word 文档的默认中文字体。"""
    if not HAS_DOCX:
        return
    try:
        normal = doc.styles["Normal"]
        normal.font.name = EN_FONT
        normal.font.size = Pt(11)
        rpr = normal.element.get_or_add_rPr()
        for ea in rpr.findall(qn("w:rFonts")):
            rpr.remove(ea)
        rfonts = OxmlElement("w:rFonts")
        rfonts.set(qn("w:ascii"), EN_FONT)
        rfonts.set(qn("w:hAnsi"), EN_FONT)
        rfonts.set(qn("w:eastAsia"), CN_BODY_FONT)
        rfonts.set(qn("w:cs"), EN_FONT)
        rpr.append(rfonts)
    except Exception:
        pass

    for h_idx, h_size, h_color in [(1, 18, (0, 51, 102)),
                                     (2, 14, (0, 51, 102)),
                                     (3, 12, (51, 51, 51))]:
        try:
            heading = doc.styles[f"Heading {h_idx}"]
            heading.font.name = EN_FONT
            heading.font.size = Pt(h_size)
            heading.font.bold = True
            heading.font.color.rgb = RGBColor(*h_color)
            rpr = heading.element.get_or_add_rPr()
            for ea in rpr.findall(qn("w:rFonts")):
                rpr.remove(ea)
            rfonts = OxmlElement("w:rFonts")
            rfonts.set(qn("w:ascii"), EN_FONT)
            rfonts.set(qn("w:hAnsi"), EN_FONT)
            rfonts.set(qn("w:eastAsia"), CN_TITLE_FONT)
            rfonts.set(qn("w:cs"), EN_FONT)
            rpr.append(rfonts)
        except KeyError:
            pass


def _set_run_font(run, size_pt=None, bold=None, color=None, cn_font=None) -> None:
    """设置 Word run 的字体。"""
    if not HAS_DOCX:
        return
    if cn_font is None:
        cn_font = CN_BODY_FONT
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color
    run.font.name = EN_FONT
    try:
        rpr = run._element.get_or_add_rPr()
        for ea in rpr.findall(qn("w:rFonts")):
            rpr.remove(ea)
        rfonts = OxmlElement("w:rFonts")
        rfonts.set(qn("w:ascii"), EN_FONT)
        rfonts.set(qn("w:hAnsi"), EN_FONT)
        rfonts.set(qn("w:eastAsia"), cn_font)
        rpr.append(rfonts)
    except Exception:
        pass


def add_docx_heading(doc, text: str, level: int = 1) -> None:
    """安全地向 docx document 添加标题(需 python-docx),设置中文字体。"""
    if not HAS_DOCX:
        return
    heading = doc.add_heading(text, level=level)
    # 设置标题的中文字体
    for run in heading.runs:
        _set_run_font(run, cn_font=CN_TITLE_FONT)
