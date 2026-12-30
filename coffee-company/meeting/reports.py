#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""会议报告生成:面试报告、会议纪要、巡检记录、审片结论、应急任务清单。

输出格式:默认 .md(纯文本),有 python-docx 且 --format docx/both 时附加 .docx。
"""
from __future__ import annotations
import sys
from datetime import datetime
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _THIS_DIR.parent / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from . import _common


def _as_list(x):
    """把单值/字符串/None 规范成 list,避免 join 出错。"""
    if x is None:
        return []
    return list(x) if isinstance(x, (list, tuple)) else [x]


def _todo_str(t) -> str:
    """把 todo 条目规范成文本(容忍 dict 或字符串),避免 t.get 崩溃。"""
    if isinstance(t, dict):
        return f"{t.get('date', '?')} | {t.get('owner', '?')} | {t.get('task', '?')}"
    return f"? | ? | {t}"


def _as_items(value, key: str) -> list[dict]:
    """把 list[str] / list[dict] 统一规范成 list[dict],避免裸字符串 .get 崩溃。"""
    out = []
    for item in _as_list(value):
        if isinstance(item, dict):
            out.append(item)
        else:
            out.append({key: item})
    return out


def generate_interview_report(
    candidate: str, role: str, scores: dict, summary: str,
    recommendation: str, risks: list[str] | None = None,
    output_path: Path | None = None, fmt: str = "md",
    evidence: dict | None = None, note: str | None = None,
) -> dict[str, str]:
    """面试分析报告(评分/综合表现/风险/录用建议)。

    evidence: {维度: [证据句,...]},有则在每维评分下展示;note: 报告末尾附加说明行。
    """
    stem = _common.safe_filename(candidate)
    docx_path, md_path = _common.resolve_output_paths(
        output_path, f"interview_report_{stem}_{datetime.now().strftime('%Y%m%d')}", fmt)

    lines = [
        f"# 面试情况分析报告 - {candidate}",
        f"**岗位:** {role}  ",
        f"**日期:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "## 评分",
    ]
    for k, v in scores.items():
        lines.append(f"- {k}: {v}/5")
        for ev in (evidence or {}).get(k, []):
            lines.append(f"  - 证据:{ev}")
    lines += ["## 综合表现", summary, "## 风险点"]
    for r in risks or ["暂无"]:
        lines.append(f"- {r}")
    lines += ["## 录用建议", recommendation]
    if note:
        lines += ["---", note]

    if docx_path:
        doc = _common.Document()
        _common._set_doc_default_fonts(doc)
        _common.add_docx_heading(doc,f"面试情况分析报告 - {candidate}", 1)
        doc.add_paragraph(f"岗位:{role}")
        doc.add_paragraph(f"日期:{datetime.now().strftime('%Y-%m-%d %H:%M')}")
        doc.add_paragraph()
        _common.add_docx_heading(doc,"评分", 2)
        for k, v in scores.items():
            doc.add_paragraph(f"{k}: {v}/5", style="List Bullet")
            for ev in (evidence or {}).get(k, []):
                doc.add_paragraph(f"证据:{ev}", style="List Bullet 2")
        _common.add_docx_heading(doc,"综合表现", 2)
        doc.add_paragraph(summary)
        _common.add_docx_heading(doc,"风险点", 2)
        for r in risks or ["暂无"]:
            doc.add_paragraph(r, style="List Bullet")
        _common.add_docx_heading(doc,"录用建议", 2)
        doc.add_paragraph(recommendation)
        if note:
            doc.add_paragraph(note)
        doc.save(str(docx_path))
    if md_path:
        _common.write_md(md_path, lines)
    return {"docx": str(docx_path) if docx_path else None, "md": str(md_path) if md_path else None}


def generate_minutes(
    partner: str, attendees: list[str], agreements: list[str],
    unresolved: list[str], todos: list[dict],
    decisions: list[str] | None = None, risks: list[str] | None = None,
    output_path: Path | None = None, fmt: str = "md",
) -> dict[str, str]:
    """会议纪要(决策/共识/未决/风险/待办)。"""
    attendees = _as_list(attendees)
    todos = _as_list(todos)
    stem = _common.safe_filename(partner)
    docx_path, md_path = _common.resolve_output_paths(
        output_path, f"meeting_minutes_{stem}_{datetime.now().strftime('%Y%m%d')}", fmt)

    lines = [
        f"# 会议纪要 - {partner}",
        f"**日期:** {datetime.now().strftime('%Y-%m-%d %H:%M')}  \n**出席人:** {', '.join(attendees)}",
    ]
    if decisions:
        lines += ["## 已确认决策"] + [f"- {d}" for d in decisions]
    lines += ["## 已达成共识"] + [f"- {a}" for a in agreements]
    lines += ["## 未决事项"] + [f"- {u}" for u in unresolved]
    if risks:
        lines += ["## 风险点"] + [f"- {r}" for r in risks]
    lines += ["## 下一步待办"]
    for t in todos:
        lines.append(f"- {_todo_str(t)}")

    if docx_path:
        doc = _common.Document()
        _common._set_doc_default_fonts(doc)
        _common.add_docx_heading(doc,f"会议纪要 - {partner}", 1)
        doc.add_paragraph(f"日期:{datetime.now().strftime('%Y-%m-%d %H:%M')}")
        doc.add_paragraph(f"出席人:{', '.join(attendees)}")
        doc.add_paragraph()
        if decisions:
            _common.add_docx_heading(doc,"已确认决策", 2)
            for d in decisions:
                doc.add_paragraph(d, style="List Bullet")
        _common.add_docx_heading(doc,"已达成共识", 2)
        for a in agreements:
            doc.add_paragraph(a, style="List Bullet")
        _common.add_docx_heading(doc,"未决事项", 2)
        for u in unresolved:
            doc.add_paragraph(u, style="List Bullet")
        if risks:
            _common.add_docx_heading(doc,"风险点", 2)
            for r in risks:
                doc.add_paragraph(r, style="List Bullet")
        _common.add_docx_heading(doc,"下一步待办", 2)
        for t in todos:
            doc.add_paragraph(_todo_str(t), style="List Bullet")
        doc.save(str(docx_path))
    if md_path:
        _common.write_md(md_path, lines)
    return {"docx": str(docx_path) if docx_path else None, "md": str(md_path) if md_path else None}


def generate_mou_draft(
    partner: str, terms: dict,
    output_path: Path | None = None, fmt: str = "md",
) -> dict[str, str]:
    """合作备忘录 MOU 草稿(背景/模式/投入/价格分成/排他期限/行动项/待确认声明)。"""
    stem = _common.safe_filename(partner)
    docx_path, md_path = _common.resolve_output_paths(
        output_path, f"mou_draft_{stem}_{datetime.now().strftime('%Y%m%d')}", fmt)

    todos = terms.get("todos", [])
    lines = [
        f"# 合作备忘录(MOU)草稿 - 与 {partner}",
        f"**生成时间:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "## 一、合作背景",
        terms.get("background", f"双方基于优势互补原则,就 {terms.get('topic', '农产品业务合作')} 达成初步合作意向。"),
        "## 二、合作模式",
        terms.get("model", "待定(经销 / 联名 / 寄售 / 定制)"),
        "## 三、双方投入",
        f"- 我方投入:{terms.get('our_input', '待定')}",
        f"- 对方投入:{terms.get('their_input', '待定')}",
        "## 四、价格或分成框架",
        terms.get("price_framework", "待定"),
        "## 五、排他与期限",
        f"- 排他条款:{terms.get('exclusivity', '无(默认互不排他)')}",
        f"- 合作期限:{terms.get('duration', '待定')} ",
        "## 六、行动项",
    ]
    if todos:
        for t in _as_list(todos):
            if isinstance(t, dict):
                lines.append(f"- {t.get('task', '?')} | 责任人:{t.get('owner', '?')} | 截止:{t.get('date', t.get('due', '?'))}")
            else:
                lines.append(f"- {t}")
    else:
        lines.append("- 待会上确认")
    lines += [
        "## 七、声明",
        "> 本备忘录为合作意向框架,不具法律约束力;正式条款以双方签署的合同为准。",
        "> 【等老板确认】后方可对外发送。",
    ]

    if docx_path:
        doc = _common.Document()
        _common._set_doc_default_fonts(doc)
        _common.add_docx_heading(doc,f"合作备忘录(MOU)草稿 - 与 {partner}", 1)
        doc.add_paragraph(f"生成时间:{datetime.now().strftime('%Y-%m-%d %H:%M')}")
        for line in lines[2:]:
            if line.startswith("## "):
                _common.add_docx_heading(doc, line[3:], 2)
            elif line.startswith("- "):
                doc.add_paragraph(line[2:], style="List Bullet")
            elif line.startswith("> "):
                doc.add_paragraph(line[2:])
            elif line:
                doc.add_paragraph(line)
        doc.save(str(docx_path))
    if md_path:
        _common.write_md(md_path, lines)
    return {"docx": str(docx_path) if docx_path else None, "md": str(md_path) if md_path else None}


def generate_inspection_report(
    batch: str, block: str, checklist: list[dict], actions: list[dict],
    output_path: Path | None = None, fmt: str = "md",
) -> dict[str, str]:
    """远程巡检记录(检查项/行动清单)。"""
    stem = _common.safe_filename(batch)
    docx_path, md_path = _common.resolve_output_paths(
        output_path, f"inspection_report_{stem}_{datetime.now().strftime('%Y%m%d')}", fmt)

    checklist = _as_items(checklist, "item")
    lines = [
        f"# 远程巡检记录 - {batch}",
        f"**地块:** {block}  \n**日期:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "## 检查项",
    ]
    for c in checklist:
        lines.append(f"- **{c.get('item')}**: {c.get('status')} - {c.get('note')}")
    lines += ["## 行动清单"]
    for a in _as_list(actions):
        lines.append(f"- {_todo_str(a)}")

    if docx_path:
        doc = _common.Document()
        _common._set_doc_default_fonts(doc)
        _common.add_docx_heading(doc,f"远程巡检记录 - {batch}", 1)
        doc.add_paragraph(f"地块:{block}")
        doc.add_paragraph(f"日期:{datetime.now().strftime('%Y-%m-%d %H:%M')}")
        _common.add_docx_heading(doc,"检查项", 2)
        for c in checklist:
            doc.add_paragraph(f"{c.get('item')}: {c.get('status')} - {c.get('note')}", style="List Bullet")
        _common.add_docx_heading(doc,"行动清单", 2)
        for a in _as_list(actions):
            doc.add_paragraph(_todo_str(a), style="List Bullet")
        doc.save(str(docx_path))
    if md_path:
        _common.write_md(md_path, lines)
    return {"docx": str(docx_path) if docx_path else None, "md": str(md_path) if md_path else None}


def generate_creative_review_report(
    items: list[dict],
    output_path: Path | None = None, fmt: str = "md",
) -> dict[str, str]:
    """营销审片结论(每素材 go/kill/modify + 修改点/负责人/截止)。"""
    docx_path, md_path = _common.resolve_output_paths(
        output_path, f"creative_review_{datetime.now().strftime('%Y%m%d')}", fmt)

    items = _as_items(items, "name")
    lines = ["# 营销审片结论"]
    for item in items:
        lines += [
            f"## {item.get('name', '未命名素材')}",
            f"- **结论:** {item.get('verdict', 'modify')}",
            f"- **修改点:** {item.get('changes', '无')}",
            f"- **负责人:** {item.get('owner', '?')}",
            f"- **截止:** {item.get('due', '?')}",
        ]

    if docx_path:
        doc = _common.Document()
        _common._set_doc_default_fonts(doc)
        _common.add_docx_heading(doc,"营销审片结论", 1)
        for item in items:
            _common.add_docx_heading(doc,item.get("name", "未命名素材"), 2)
            doc.add_paragraph(f"结论:{item.get('verdict', 'modify')}")
            doc.add_paragraph(f"修改点:{item.get('changes', '无')}")
            doc.add_paragraph(f"负责人:{item.get('owner', '?')}")
            doc.add_paragraph(f"截止:{item.get('due', '?')}")
        doc.save(str(docx_path))
    if md_path:
        _common.write_md(md_path, lines)
    return {"docx": str(docx_path) if docx_path else None, "md": str(md_path) if md_path else None}


def generate_emergency_report(
    alert: str, tasks: list[dict],
    output_path: Path | None = None, fmt: str = "md",
) -> dict[str, str]:
    """灾害应急任务清单(优先级/日期/负责人/任务)。"""
    stem = _common.safe_filename(alert)
    docx_path, md_path = _common.resolve_output_paths(
        output_path, f"emergency_plan_{stem}_{datetime.now().strftime('%Y%m%d')}", fmt)

    lines = [
        f"# 灾害应急任务清单 - {alert}",
        f"**生成时间:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
    ]
    for t in _as_list(tasks):
        if isinstance(t, dict):
            lines.append(f"- **[{t.get('priority','高')}]** {t.get('date','?')} | {t.get('owner','?')} | {t.get('task','?')}")
        else:
            lines.append(f"- **[]** {t}")

    if docx_path:
        doc = _common.Document()
        _common._set_doc_default_fonts(doc)
        _common.add_docx_heading(doc,f"灾害应急任务清单 - {alert}", 1)
        doc.add_paragraph(f"生成时间:{datetime.now().strftime('%Y-%m-%d %H:%M')}")
        for t in _as_list(tasks):
            if isinstance(t, dict):
                doc.add_paragraph(
                    f"[{t.get('priority','高')}] {t.get('date','?')} | {t.get('owner','?')} | {t.get('task','?')}",
                    style="List Bullet")
            else:
                doc.add_paragraph(t, style="List Bullet")
        doc.save(str(docx_path))
    if md_path:
        _common.write_md(md_path, lines)
    return {"docx": str(docx_path) if docx_path else None, "md": str(md_path) if md_path else None}
