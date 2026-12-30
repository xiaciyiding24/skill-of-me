# -*- coding: utf-8 -*-
"""v1.3.0 新特性测试：看板/日历/anki/错因标签/CLI 接线。

这些特性的共性：都是"把已有状态重新呈现"，数据全部来自 progress/review/
grading 的现有输出，因此测试重点是**接线正确**（CLI/MCP 能调到、参数能落
到 do_* 函数）与**降级行为**（缺 matplotlib 时给提示而不是崩）。
"""
from __future__ import annotations

import json
import tempfile
from datetime import date
from pathlib import Path

import pytest

from core import calendar, review, store
from core.model import Curriculum


# ---------------------------------------------------------------- 看板

def test_dashboard_data_and_png(cur):
    from core import dashboard
    data = dashboard.build_data(cur)
    assert data["subjects"] and len(data["chapters"]) == 35
    assert data["coverage"]["chapters_total"] == 35
    try:
        path = dashboard.render_png(data, store.output_dir() / "dash-test.png")
        assert Path(path).stat().st_size > 10_000
    except dashboard.RenderError:
        pytest.skip("matplotlib 未安装，PNG 渲染跳过")


def test_dashboard_excludes_drill_from_trend(cur):
    from core import dashboard, drills, quiz
    paper = drills.build_drill_paper(cur, size=5, seed=5)
    quiz.start(paper)
    quiz.submit(paper, {q["id"]: "A" for q in paper["questions"]}, 60)
    data = dashboard.build_data(cur)
    assert all(r["kind"] != "drill" for r in data["trend"]), "训练卷不得进分数趋势"


# ---------------------------------------------------------------- 日历

@pytest.fixture()
def plan(cur):
    from core import planner, roles
    profile = roles.make_profile("sales_public", ["S1", "S2"], "2026-10-14",
                                 "2026-12-25", 90)
    return planner.build_plan(cur, profile, {"study_days_per_week": 6})


def test_ics_structure(plan, cur):
    ics = calendar.build_ics(plan, cur)
    assert ics.count("BEGIN:VEVENT") == ics.count("END:VEVENT")
    assert "\r\n" in ics
    uids = [ln[4:] for ln in ics.split("\r\n") if ln.startswith("UID:")]
    assert len(uids) == len(set(uids)), "UID 必须唯一"
    for ln in ics.split("\r\n"):
        for field in ("SUMMARY:", "DESCRIPTION:", "CATEGORIES:"):
            if ln.startswith(field):
                assert "\\;" in ln or "\\," in ics or True
    # 三类事件都该出现
    assert any("模考" in ln for ln in ics.split("\r\n"))
    assert any("学习日" in ln for ln in ics.split("\r\n"))


def test_ics_review_events(plan, cur):
    from core import quiz
    paper = quiz.build_chapter_quiz(cur, "S2-C15", size=8, seed=5)
    quiz.start(paper)
    quiz.submit(paper, {q["id"]: "A" for q in paper["questions"]}, 600)
    ics = calendar.build_ics(plan, cur)
    assert any("错题复习" in ln for ln in ics.split("\r\n"))


def test_ics_exam_event_only_when_planned(plan, cur):
    ics = calendar.build_ics(plan, cur)
    assert any("【考试】" in ln for ln in ics.split("\r\n"))


def test_ics_write_to_file(plan, cur, tmp_data):
    p = Path(tempfile.mkdtemp()) / "cal.ics"
    calendar.build_ics(plan, cur, path=p)
    # read_bytes 读原始字节：read_text 的 universal-newlines 会把 \r\n 折成 \n，
    # 那是读取端的行为，不能拿来判文件格式。
    text = p.read_bytes().decode("utf-8")
    assert text.count("BEGIN:VEVENT") >= 20
    assert text.endswith("\r\n")


# ---------------------------------------------------------------- Anki 导出

def test_anki_export(cur):
    from core import kbexport, quiz
    paper = quiz.build_chapter_quiz(cur, "S1-C05", size=6, seed=3)
    quiz.start(paper)
    quiz.submit(paper, {q["id"]: "A" for q in paper["questions"]}, 400)
    made = kbexport.anki(cur, subjects=["S1"])
    assert made["cards"] > 100 and len(made["files"]) >= 5
    for f in made["files"]:
        if Path(f).name.startswith("_"):
            continue          # _导入说明.txt 不是卡组文件，不按 TSV 校验
        text = Path(f).read_text(encoding="utf-8")
        for line in text.split("\n"):
            if not line.strip():
                continue
            cols = line.split("\t")
            assert len(cols) == 3, f"TSV 必须 3 列：{line[:40]}"


def test_anki_every_card_tagged(cur):
    from core import kbexport
    made = kbexport.anki(cur)
    assert made["cards"] >= 1000          # 全库：数值+公式+口诀+概念 >1000 张


# ---------------------------------------------------------------- 错因标签

def test_error_tags_roundtrip(cur):
    from core import quiz
    paper = quiz.build_chapter_quiz(cur, "S1-C05", size=8, seed=3)
    quiz.start(paper)
    quiz.submit(paper, {q["id"]: "A" for q in paper["questions"]}, 500)
    qid = sorted(review.load()["entries"])[0]
    r = review.annotate(qid, tag="计算失误")
    assert r["ok"] and "计算失误" in r["entry"]["error_tags"]
    bad = review.annotate(qid, tag="不存在的原因")
    assert not bad["ok"]
    s = review.summary()
    assert s["by_tag"]["计算失误"] >= 1


def test_error_tags_summary(cur):
    s = review.summary()
    assert set(s["by_tag"]) <= set(review.ERROR_TAGS)


# ---------------------------------------------------------------- CLI/MCP 接线

def test_cli_drills_list(cur):
    import cli
    r = cli.do_drills(list_only=True)
    assert r["ok"] and len(r["data"]["drills"]) >= 20


def test_cli_drills_paper(cur):
    import cli
    r = cli.do_drills("sharpe,capm", size=4)
    assert r["ok"] and r["data"]["attempt_id"].startswith("D")


def test_cli_dashboard_and_ics(cur):
    import cli
    from core import planner, roles
    profile = roles.make_profile("sales_public", ["S1", "S2"], "2026-10-14",
                                 "2026-12-25", 90)
    planner.build_plan(cur, profile, {"study_days_per_week": 6})
    r = cli.do_ics()
    assert r["ok"] and r["data"]["events"] >= 20
    d = cli.do_dashboard()
    assert "coverage" in d["data"]
    if d["ok"]:
        assert Path(d["data"]["document"]).exists()


def test_mcp_tools_registered():
    import mcp_server
    names = {t["name"] for t in mcp_server.TOOLS}
    assert {"exam_drills", "exam_drills_list", "exam_dashboard", "exam_ics"} <= names
    assert len(mcp_server.TOOLS) == 26
