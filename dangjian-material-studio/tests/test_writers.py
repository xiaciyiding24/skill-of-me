# -*- coding: utf-8 -*-
"""写作类产物：学习笔记 / 会议纪要 / 党建日历 / 党建文章。

共同底线：**机器只能整理，不能代写本人的话**。凡是需要本人立场、
需要人工确认、或日期算不准的，都必须落到 gaps / needs_confirmation /
lunar_pending 里，而不是编一段漂亮话填上去。
"""
from pathlib import Path

import pytest

from generators import calendar, essay, minutes, notes
from support import three_rows
from core import store, terms


TRANSCRIPT = (
    "张三：本次会议决定开展党纪学习教育专题读书班，下周三开始。\n"
    "李四：同意，由组织委员负责登记学习时长。\n"
    "张三：好，会后由我起草实施方案，本周五前完成。")


def _meeting():
    return {"subject": "2026年第三季度党委会", "start": "2026-09-10 09:00",
            "end": "2026-09-10 10:00", "host": "张三",
            "attendees": ["张三", "李四", {"name": "王五", "role": "组织委员"}]}


# ---------------------------------------------------------------- 学习笔记


def test_note_is_built_from_stored_sources(seeded):
    n = notes.build_note("党纪学习教育", learner="张三", org="第一党小组")
    assert n["title"] and n["evidence_ids"] and n["references"]
    for e in n["excerpts"]:
        assert e["text"] and e["url"] and e["source"]


def test_note_never_writes_the_learners_own_reflection(seeded):
    n = notes.build_note("党纪学习教育", learner="张三")
    assert not n["reflections"], "学习体会必须本人写，机器代写就是作假"
    assert any("本人" in g or "代写" in g for g in n["gaps"])


def test_note_offers_prompts_instead_of_blank_pages(seeded):
    n = notes.build_note("党纪学习教育", learner="张三")
    assert n["prompts"], "空白处要给写作提示，不能只留个标题"


# ---------------------------------------------------------------- 会议纪要


def test_minutes_accept_plain_name_and_dict_attendees():
    m = minutes.build_minutes(_meeting(), transcript=TRANSCRIPT)
    assert m["attendees"] == ["张三", "李四", "王五"]
    assert m["attendee_count"] == 3


def test_minutes_extract_decisions_and_actions_but_flag_them():
    m = minutes.build_minutes(_meeting(), transcript=TRANSCRIPT, recorder="李四")
    assert m["decisions"] and m["actions"]
    assert all(d["needs_confirmation"] for d in m["decisions"]), "自动抽取的决议未经确认不许下发"
    assert any("核对" in g or "确认" in g for g in m["gaps"])
    assert any(a["owner"] for a in m["actions"]), "行动项要尽量把责任人从话里抠出来"


def test_minutes_record_the_source_of_the_data():
    m = minutes.build_minutes({**_meeting(), "source": "tencent_meeting",
                               "meeting_code": "123-456-789"})
    assert m["data_source"] == "tencent_meeting" and m["meeting_code"]
    assert m["data_source_note"]


def test_minutes_split_topics_only_when_there_is_a_transcript():
    assert minutes.build_minutes(_meeting())["topics"] == []
    assert minutes.build_minutes(_meeting(), transcript=TRANSCRIPT)["topics"]


def test_transcript_without_speakers_is_still_usable():
    turns = minutes.split_turns("没有说话人标记的一段话。\n第二句。")
    assert turns and all(t.get("text") for t in turns)


# ---------------------------------------------------------------- 党建日历


def test_calendar_entries_are_fixed_nodes_not_invented_dates():
    cal = calendar.build_calendar(year=2026, months=[7])
    assert cal["entries"] and cal["by_month"]
    e = cal["entries"][0]
    assert e["date"].startswith("2026-07") and e["name"] and e["party_angle"]


def test_calendar_computes_anniversary_from_the_event_year():
    cal = calendar.build_calendar(year=2026, months=[7])
    e = [x for x in cal["entries"] if x["date"] == "2026-07-01"][0]
    assert any("105周年" in a for a in e["anniversaries"]), "2026-1921=105，周年数必须算出来"


def test_lunar_festival_dates_are_left_for_a_human():
    """农历对应公历逐年变动，工具不许猜——猜错就把通知发到错的日子。"""
    cal = calendar.build_calendar(year=2026, months=[7])
    assert cal["lunar_pending"]
    assert all(p.get("reason") for p in cal["lunar_pending"])


def test_calendar_ties_duties_to_plans():
    """只点名"这半年要抓主题党日和党课"也要能出条目（名字要反查回 key）。"""
    cal = calendar.build_calendar(year=2026, months=[7], plans=["主题党日", "党课"])
    names = [e["name"] for e in cal["entries"]]
    assert "主题党日" in names
    assert any("党课" in n for n in names)
    assert any(e.get("needs_confirmation") for e in cal["entries"]), "点了名但没给日期，必须标待确认"


def test_calendar_plans_still_accept_the_detailed_dict():
    cal = calendar.build_calendar(year=2026, months=[7],
                                  plans={"themed_day": {"day": 15}})
    assert any(e["name"] == "主题党日" and e["date"] == "2026-07-15" for e in cal["entries"])


def test_essay_check_blocks_unfinished_drafts():
    draft = "习总书记强调，据统计：党员人数大幅增长。"
    with pytest.raises(terms.TermsViolation):
        essay.check(draft, strict=True)
    rep = essay.check(draft, strict=False)
    assert {"leader_title", "data_source"} <= {i["id"] for i in rep["issues"]["errors"]}
    assert rep["forbidden_reminder"], "还要把'不许写什么'一并提醒给写的人"
    assert essay.check("全党团结一心抓落实。", strict=True)["words"] > 0


def test_ics_is_valid_enough_for_a_calendar_app(tmp_path):
    cal = calendar.build_calendar(year=2026, months=[7])
    got = calendar.to_ics(cal, path=tmp_path / "dj.ics")
    assert got["events"] > 0 and got["path"]
    text = Path(got["path"]).read_text(encoding="utf-8")
    assert text.startswith("BEGIN:VCALENDAR") and "END:VCALENDAR" in text
    assert "DTSTART" in text and "UID:" in text
    assert max(len(line.encode("utf-8")) for line in text.replace("\r\n", "\n").split("\n")) <= 75, \
        "RFC5545 要求每行不超过 75 字节"


# ---------------------------------------------------------------- 党建文章


def test_essay_sections_carry_prompts_and_word_targets():
    e = essay.build_essay("党纪学习教育", kind="党课讲稿", length=800)
    assert e["sections"] and e["title"]
    for s in e["sections"]:
        assert s["prompts"] and s["target_words"] > 0


def test_essay_facts_are_traced_or_marked_gap():
    e = essay.build_essay("党纪学习教育", kind="党课讲稿", length=800)
    for f in e["facts"]:
        assert f.get("url") or f.get("source"), "写进文章的事实必须能回指来源"
    assert isinstance(e["gaps"], list)


def test_essay_modes_include_reference_list():
    e = essay.build_essay("党纪学习教育", kind="党课讲稿")
    assert all(r.count("｜") == 3 for r in e["references"]), "参考资料必须四要素齐全"


def test_essay_kinds_are_limited_to_the_supported_list():
    assert {"党课讲稿"} <= set(essay.available_kinds())
    for kind in essay.available_kinds():
        assert essay.build_essay("党纪学习教育", kind=kind)["kind"] == kind


def test_note_concepts_match_short_topic_words():
    """主题写"党纪学习教育"也要挑得出《纪律处分条例》。

    _keywords 是长词优先的，早期版本拿前 8 个（全是整句长短语）去匹配知识包名字，
    结果关键概念整批为空——名字匹配要的是"党纪"这种 2~3 字短词。
    """
    cs = notes._concepts("党纪学习教育")
    assert cs, "关键概念为空说明主题词没匹配上知识包"
    assert any("纪律" in c["name"] for c in cs), [c["name"] for c in cs]
    assert all(c["name"] and c["text"] and c["kind"] for c in cs)


def test_essay_facts_reach_congress_entries():
    e = essay.build_essay("学习贯彻党的二十届三中全会精神", kind="党课讲稿", length=800)
    assert "党代会" in {f["claim"] for f in e["facts"]}, [f["claim"] for f in e["facts"]]
    assert all(f["source"] or f["url"] for f in e["facts"])

