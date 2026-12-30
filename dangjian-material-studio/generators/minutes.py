# -*- coding: utf-8 -*-
"""会议纪要生成：从腾讯会议信息 + 转写文本出规范纪要。

一条铁律：**决议和待办是"候选"，不是"结论"。**
本模块靠关键词从转写里抽句子，抽出来的每条都保留原话、标 needs_confirmation，
渲染时用醒目标记提示核对。把猜出来的东西写成"会议决定"，比不写危险得多。
"""
import re

from core import store, terms
from core.util import norm_ws, now_cn, today_cn, truncate

from . import outline as OL

_DECISION = re.compile(r"(会议决定|决定|同意|审议通过|通过|原则同意|原则通过|批准|明确要求|一致认为|形成共识)")
_ACTION = re.compile(r"(负责|牵头|落实|抓紧|尽快|下周|本月|月底|年前|日前|之前完成|报送|提交|反馈|督办|整改)")
_DUE = re.compile(r"(\d{1,2}\s*月\s*\d{1,2}\s*日?前|本月底前?|下?月底前|年底前|下周[一二三四五日]?"
                  r"|\d{1,2}\s*(?:个)?工作?日内|\d{1,2}\s*天?内|尽快|抓紧)")
_OWNER = re.compile(r"(?:由|请|指定|安排)([\u4e00-\u9fff]{2,4}?)(?:同志)?"
                    r"(?:负责|牵头|落实|组织|承担|抓好|推进)")
# 触发词必须是显式指派：允许"由/请"缺失的话，"报送上级党组负责口径"里就会抠出一个不存在的责任人
_OWNER_TIMEISH = set("月日前周内底")
_TOPIC_MARK = re.compile(r"^(第[一二三四五六七八九十]+[项个议题]|议题[一二三四五六七八九十\d]*|"
                         r"[一二三四五六七八九十]+[、.．]|下面|接下来|首先|然后|最后)")
_SPEAKER = re.compile(r"^([\u4e00-\u9fffA-Za-z]{1,12})[：:]\s*(.+)$", re.S)
_TS = re.compile(r"^\s*\[?\d{1,2}:\d{2}(?::\d{2})?\]?\s*$")


def split_turns(text):
    """把转写文本切成 (发言人, 内容)。切不出发言人就整段归为"未标注发言人"。"""
    text = norm_ws(text)
    turns, cur_speaker, buf = [], "", []
    for line in text.split("\n"):
        line = line.strip()
        if not line or _TS.match(line):
            continue
        m = _SPEAKER.match(line)
        if m and len(m.group(1)) <= 12 and not m.group(1).endswith(("的", "了", "和", "在", "是")):
            if buf:
                turns.append({"speaker": cur_speaker, "text": " ".join(buf)})
            cur_speaker, buf = m.group(1), [m.group(2).strip()]
        else:
            buf.append(line)
    if buf:
        turns.append({"speaker": cur_speaker, "text": " ".join(buf)})
    for t in turns:
        if not t["speaker"]:
            t["speaker"] = "未标注发言人"
    return turns


def _sentences(text):
    return OL.sentences(text, lo=10, hi=220)


def _owner_of(sentence):
    """从一句话里取被指派的人；取不到就留空，让 build_minutes 把它记成待补。"""
    for m in _OWNER.finditer(sentence):
        if not (set(m.group(1)) & _OWNER_TIMEISH):
            return m.group(1)
    return ""


def extract_candidates(text, turns=None):
    """抽决议/待办候选。每条都带原话和发言人，供人工核对。"""
    turns = turns if turns is not None else split_turns(text)
    decisions, actions = [], []
    for t in turns:
        for s in _sentences(t["text"]):
            if _DECISION.search(s):
                decisions.append({"text": s, "speaker": t["speaker"], "verbatim": True,
                                  "needs_confirmation": True})
            if _ACTION.search(s):
                owner = _owner_of(s)
                due = ""
                m2 = _DUE.search(s)
                if m2:
                    due = m2.group(1).strip()
                actions.append({"text": s, "speaker": t["speaker"], "owner": owner,
                                "due": due, "verbatim": True, "needs_confirmation": True})
    return _dedupe(decisions), _dedupe(actions)


def _dedupe(rows):
    out, seen = [], []
    for r in rows:
        if any(OL._near_dup(r["text"], s) for s in seen):
            continue
        seen.append(r["text"])
        out.append(r)
    return out


def split_topics(turns):
    """按"第一项/接下来"这类口播标记切议题。切不出来就整体当一个议题。"""
    topics, cur = [], {"title": "", "turns": []}
    for t in turns:
        m = _TOPIC_MARK.match(t["text"])
        if m and cur["turns"]:
            topics.append(cur)
            cur = {"title": truncate(t["text"], 30, ""), "turns": []}
        elif m and not cur["title"]:
            cur["title"] = truncate(t["text"], 30, "")
        cur["turns"].append(t)
    if cur["turns"]:
        topics.append(cur)
    return [t for t in topics if t["turns"]]


def _names(vals):
    """参会人既可能是 '张三' 这样的字符串，也可能是 normalize_meeting() 给的
    {'name': '张三', 'role': '主持人'}。只按 dict 取会直接在字符串上炸掉。"""
    out = []
    for v in vals or []:
        if isinstance(v, dict):
            v = v.get("name") or v.get("UserName") or v.get("nick") or ""
        v = norm_ws(str(v or ""))
        if v and v not in out:
            out.append(v)
    return out


def build_minutes(meeting, transcript="", recorder="", decisions=None, actions=None,
                  agenda=None, absent=None, item_ids=None, max_items=4, keywords=""):
    """meeting 用 core.tencent_meet.normalize_meeting()/manual_meeting() 的返回值。"""
    meeting = meeting or {}
    turns = split_turns(transcript) if transcript else []
    auto_dec, auto_act = extract_candidates(transcript, turns) if transcript else ([], [])
    dec = list(decisions or [])
    for d in auto_dec:
        if not any(OL._near_dup(d["text"], x.get("text", "")) for x in dec):
            dec.append(d)
    act = list(actions or [])
    for a in auto_act:
        if not any(OL._near_dup(a["text"], x.get("text", "")) for x in act):
            act.append(a)
    for a in act:
        a.setdefault("needs_confirmation", bool(a.get("verbatim")))
        a.setdefault("status", "待落实")

    refs = []
    if item_ids or keywords:
        hits = store.search(keywords or (meeting.get("subject") or ""), limit=max_items,
                            need_fulltext=True)
        ids = list(item_ids or []) + [iid for iid, _s, _r in hits if iid not in (item_ids or [])]
        refs = store.bibliography(ids[:max_items])

    mins = {
        "title": meeting.get("subject") or "会议纪要",
        "date": meeting.get("date") or (meeting.get("start") or "")[:10] or today_cn(),
        "start": meeting.get("start") or "", "end": meeting.get("end") or "",
        "duration_min": meeting.get("duration_min"),
        "location": meeting.get("location") or ("腾讯会议" if meeting.get("source") != "manual" else ""),
        "meeting_code": meeting.get("meeting_code") or "",
        "host": meeting.get("host") or "", "recorder": recorder,
        "attendees": _names(meeting.get("attendees")),
        "attendee_count": meeting.get("attendee_count") or len(_names(meeting.get("attendees"))),
        "absent": _names(absent),
        "agenda": agenda or [],
        "topics": split_topics(turns),
        "transcript_chars": len(transcript or ""),
        "decisions": dec, "actions": act,
        "references": refs,
        "data_source": meeting.get("source") or "manual",
        "data_source_note": _source_note(meeting),
        "transcript_note": meeting.get("transcript_note") or "",
        "created_at": now_cn(),
    }
    mins["gaps"] = _gaps(mins)
    return mins


def _source_note(meeting):
    src = meeting.get("source")
    if src == "api":
        return "会议基本信息来自腾讯会议开放接口；发言内容由提供的转写文本抽取。"
    if src == "manual":
        return "会议信息为人工登记，未经腾讯会议接口核对，请经办人复核后再下发。"
    return "数据来源未标注，请人工确认。"


def _gaps(m):
    g = []
    if not m["attendees"]:
        g.append("缺出席人员名单：纪要必须记明出席/缺席，请补齐。")
    if not m["transcript_chars"] and not m["decisions"]:
        g.append("没有转写文本也没有人工填写的决议事项：当前纪要只有会议信息框架，"
                 "不能直接下发。腾讯会议接口不提供转写文本，请在客户端开启智能录制后导出，"
                 "或人工补录决议。")
    if m["decisions"] and all(d.get("needs_confirmation") for d in m["decisions"]):
        g.append("全部决议事项均为关键词自动抽取的候选，未经人工确认，下发前必须逐条核对。")
    if m["actions"] and not any(a.get("owner") for a in m["actions"]):
        g.append("待办事项均未识别到责任人，无法闭环跟踪，请补充。")
    if not m["host"]:
        g.append("缺主持人。")
    if not m["recorder"]:
        g.append("缺记录人。")
    return g


def save(minutes, rid=None):
    return store.save_record("minutes", dict(minutes, id=rid or "", title=minutes.get("title", "")))


def load(rid):
    return store.get_record("minutes", rid)


def to_markdown(m):
    L = [f"# {m.get('title','')}　会议纪要", ""]
    rows = [
        ("会议时间", "　".join(x for x in [m.get("date"), m.get("start")[-5:] if m.get("start") else "",
                                          ("至 " + m["end"][-5:]) if m.get("end") else "",
                                          (f"（{m['duration_min']} 分钟）" if m.get("duration_min") else "")] if x)),
        ("会议地点", m.get("location") + (f"　会议号：{m['meeting_code']}" if m.get("meeting_code") else "")),
        ("主持人", m.get("host")), ("记录人", m.get("recorder")),
        ("出席人员", f"（{m.get('attendee_count') or len(m.get('attendees') or [])} 人）"
                     + "、".join(m.get("attendees") or [])),
    ]
    if m.get("absent"):
        rows.append(("缺席人员", "、".join(m["absent"])))
    for k, v in rows:
        L.append(f"- **{k}**：{v or '（待补）'}")
    L += ["", f"> 数据来源：{m.get('data_source_note','')}", ""]

    if m.get("agenda"):
        L += ["## 一、会议议题", ""] + [f"{i}. {a}" for i, a in enumerate(m["agenda"], 1)] + [""]

    n = 2
    if m.get("topics"):
        L += [f"## {_cn(n)}、发言要点", ""]
        for t in m["topics"]:
            if t.get("title"):
                L.append(f"### {t['title']}")
            for turn in t["turns"][:8]:
                L.append(f"- **{turn['speaker']}**：{truncate(turn['text'], 200, '')}")
            L.append("")
        n += 1

    L += [f"## {_cn(n)}、决议事项", ""]
    if not m.get("decisions"):
        L.append("（本次会议未记录决议事项）")
    for i, d in enumerate(m["decisions"], 1):
        flag = "　⚠**待人工确认**（关键词自动抽取）" if d.get("needs_confirmation") else ""
        L.append(f"{i}. {terms.check_or_raise(d['text'], autofix=True)}{flag}")
        if d.get("speaker"):
            L.append(f"   - 提出：{d['speaker']}")
    L.append("")
    n += 1

    L += [f"## {_cn(n)}、待办事项", "", "| 序号 | 事项 | 责任人 | 时限 | 状态 |", "|---|---|---|---|---|"]
    if not m.get("actions"):
        L.append("| — | 未识别到待办 | — | — | — |")
    for i, a in enumerate(m["actions"], 1):
        flag = "⚠" if a.get("needs_confirmation") else ""
        L.append(f"| {i} | {flag}{truncate(a['text'], 90, '')} | {a.get('owner') or '待定'} "
                 f"| {a.get('due') or '待定'} | {a.get('status','待落实')} |")
    L.append("")
    n += 1

    if m.get("gaps"):
        L += [f"## {_cn(n)}、⚠ 下发前必须补齐", ""] + [f"- {g}" for g in m["gaps"]] + [""]
        n += 1
    if m.get("references"):
        L += [f"## {_cn(n)}、相关学习材料", ""] + m["references"] + [""]
    L += ["---", "", f"生成时间：{m.get('created_at','')}｜转写文本 {m.get('transcript_chars',0)} 字",
          "本纪要由 dangjian-material-studio 抽取生成，标注⚠的内容需经办人核对后方可下发。"]
    return "\n".join(L)


_CN_NUM = "零一二三四五六七八九十"


def _cn(n):
    return _CN_NUM[n] if 0 <= n <= 10 else str(n)


def render(m, fmt="md", name=None):
    """输出 .md 或 .docx。docx 需要 python-docx，没有就退回 md 并说明。"""
    from core.util import OUTPUT_DIR, ensure_dirs, slug
    ensure_dirs()
    stem = slug(name or m.get("title") or "minutes", 40)
    text = to_markdown(m)
    terms.check_or_raise(text, autofix=True)
    fell_back = False
    if fmt in ("docx", "word"):
        try:
            from docx import Document
            from docx.shared import Pt
        except ImportError:
            fell_back = True
        else:
            from .docx_build import _para, _heading, FONT
            doc = Document()
            for line in text.split("\n"):
                if line.startswith("# "):
                    _para(doc, line[2:], size=20, bold=True, font=FONT, space_after=12)
                elif line.startswith("## "):
                    _heading(doc, line[3:], 1)
                elif line.startswith("### "):
                    _heading(doc, line[4:], 2)
                elif line.startswith("|"):
                    _para(doc, line.replace("|", " ").strip(), size=10.5, space_after=2, line=1.3)
                elif line.startswith("- ") or re.match(r"^\d+\.\s", line):
                    _para(doc, line, size=11.5, space_after=4, line=1.5, indent=0.5)
                elif line.strip():
                    _para(doc, line, size=11.5, space_after=6, line=1.5)
            path = OUTPUT_DIR / f"{stem}-会议纪要-{today_cn()}.docx"
            doc.save(str(path))
            return {"path": str(path), "engine": "python-docx", "gaps": m.get("gaps") or []}
    path = OUTPUT_DIR / f"{stem}-会议纪要-{today_cn()}.md"
    path.write_text(text, encoding="utf-8", newline="\n")
    return {"path": str(path), "engine": "markdown",
            "note": "未安装 python-docx，已输出 Markdown" if fell_back else "",
            "gaps": m.get("gaps") or []}
