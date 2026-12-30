# -*- coding: utf-8 -*-
"""案头测试：时间固定，数据落在包外临时目录。"""
import sys as _sys

_sys.dont_write_bytecode = True

import json
from datetime import datetime

import pytest

from scripts import store
from scripts.meeting_manager import MeetingManager
from scripts.secretary_desk import SecretaryDesk, _parse_deadline, _parse_length
from scripts.task_scheduler import TaskScheduler
from scripts.work_analyzer import WorkAnalyzer
from scripts.work_journal import WorkJournal

FIXED = datetime(2026, 10, 29, 9, 30, tzinfo=store.CN_TZ)  # 周四


@pytest.fixture
def desk(monkeypatch, tmp_path):
    monkeypatch.setenv("CHIEF_OF_STAFF_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(store, "now", lambda: FIXED)
    return SecretaryDesk(meetings=MeetingManager(), scheduler=TaskScheduler(),
                         work=WorkAnalyzer(), journal=WorkJournal())


def test_desk_brief_collects_all_four_sources(desk):
    desk._meetings.plan_meeting(topic="周例会", start="2026-10-29 10:00",
                                attendees=["张三"], organizer="李四", confirm=True)
    desk._scheduler.add_task(name="交报表", when="2026-10-29 09:00")
    desk._scheduler.add_task(name="下午评审", when="2026-10-29 15:00")
    desk._work.assign(task="整理台账", assignee="张三", due="2026-10-28")
    desk._journal.add_open_item(text="催财务出报表", due="2026-10-27")
    desk._journal.add_open_item(text="回复客户邮件", due="2026-10-29")

    r = desk.desk_brief()
    c = r["counts"]
    assert r["ok"] is True and r["date"] == "2026-10-29"
    assert c["meetings_today"] == 1
    assert c["schedule_overdue"] == 1 and c["schedule_due"] == 0
    assert c["work_overdue"] == 1
    assert c["journal_overdue"] == 1 and c["journal_due"] == 1
    assert r["data_gaps"] == []
    assert "3 件已逾期" in r["headline"]
    assert [a["rank"] for a in r["top_actions"]] == list(range(1, len(r["top_actions"]) + 1))
    assert r["top_actions"][0]["kind"] == "日程逾期"
    assert "本机已登记" in r["caveat"]
    json.dumps(r, ensure_ascii=False)


def test_desk_brief_survives_broken_modules(desk):
    class BrokenMeeting:
        def list_meetings(self, **kwargs):
            raise RuntimeError("邮箱密码 password=hunter2 失效")

    class BadScheduler:
        def due_tasks(self, **kwargs):
            return {"ok": False, "reason": "调度台账损坏"}

    desk._meetings = BrokenMeeting()
    desk._scheduler = BadScheduler()
    r = desk.desk_brief()
    assert r["ok"] is True
    assert {g["module"] for g in r["data_gaps"]} == {"meeting", "schedule"}
    assert all(g["reason"] for g in r["data_gaps"])
    json.dumps(r, ensure_ascii=False)


def test_desk_intake_extracts_notice_essentials(desk):
    r = desk.desk_intake("明天下午三点前给集团发个会议通知")
    assert r["ok"] is True and r["type"] == "通知"
    assert r["audience"] == "集团"
    assert r["deadline"]["date"] == "2026-10-30"
    assert r["deadline"]["time"] == "15:00"
    assert r["suggested_tools"] and "deck_compose" in r["suggested_tools"]
    assert r["reference"] == "references/official-writing.md"
    assert 1 <= len(r["questions"]) <= 3
    assert any("地点" in q for q in r["questions"])
    json.dumps(r, ensure_ascii=False)


def test_desk_intake_honours_explicit_hints_and_flags_risk(desk):
    r = desk.desk_intake("给领导写一份处分通报", deadline="2026-11-05 17:00",
                         length="800字左右", audience="集团纪委")
    assert r["type"] == "通知"
    assert r["audience"] == "集团纪委"
    assert r["deadline"]["date"] == "2026-11-05" and r["deadline"]["time"] == "17:00"
    assert r["length"]["value"] == 800 and r["length"]["unit"] == "字"
    assert any("纪检" in x for x in r["risks"])
    assert r["deadline"]["confidence"] == "high"


def test_desk_intake_rejects_empty_and_does_not_guess_deadline(desk):
    bad = desk.desk_intake("")
    assert bad["ok"] is False and bad["need"] == ["text"]
    r = desk.desk_intake("写个汇报材料")
    assert r["type"] == "报告"
    assert r["deadline"]["confidence"] == "none"
    assert any("什么时候要" in q for q in r["questions"])


@pytest.mark.parametrize("raw,want_date,want_time", [
    ("本周五前", "2026-10-30", None),
    ("月底前", "2026-10-31", None),
    ("三天内", "2026-11-01", None),
    ("2026-11-08 09:30 前", "2026-11-08", "09:30"),
])
def test_parse_deadline_never_guesses(raw, want_date, want_time):
    got = _parse_deadline(raw, FIXED.date())
    assert got["date"] == want_date and got["time"] == want_time


def test_parse_length_units():
    assert _parse_length("三千字") is None  # 三千不在词表里，宁可不认
    assert _parse_length("3000字") == {"raw": "3000字", "value": 3000, "unit": "字"}
    assert _parse_length("半小时") == {"raw": "半小时", "value": 30, "unit": "分钟"}
    assert _parse_length("") is None


def test_desk_report_shape_is_fixed_and_honest(desk):
    r = desk.desk_report(
        completed=["通知已成稿", {"item": "报价表", "path": "D:/out/x.xlsx", "note": "含税价"}],
        sources=[{"source": "台账", "detail": "第3页"}],
        decisions=["发通知", "定报价", "约面谈", "改合同"],
        risks=[])
    assert r["ok"] is True
    text = r["text"]
    order = [text.index(x) for x in ("【已办】", "【怎么来的】", "【待您拍板】", "【我瞅见的风险】")]
    assert order == sorted(order)
    assert "报价表（D:/out/x.xlsx）——含税价" in text
    assert "1. 发通知" in text and "3. 约面谈" in text
    assert "另有 1 条未列入" in text and r["extra_decisions"] == ["改合同"]
    assert "暂无" in r["sections"]["risks"]
    assert "在下" not in text and "幕僚长" not in text
    json.dumps(r, ensure_ascii=False)


def test_desk_report_requires_completed_and_warns_missing_sources(desk):
    bad = desk.desk_report(completed=[])
    assert bad["ok"] is False and bad["need"] == ["completed"]
    r = desk.desk_report(completed="只改了一稿")
    assert r["ok"] is True and r["sections"]["completed"] == ["只改了一稿"]
    assert any("sources" in w for w in r["warnings"])
    assert "- 未注明来源" in r["text"]
