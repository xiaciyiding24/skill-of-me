# -*- coding: utf-8 -*-
"""CLI 边界：认不出的输入要说清楚，不许炸 traceback，也不许当成另一种意思。

这一层是用户和模型直接打交道的地方，四条不变量：

1. 解析不出的日期、不存在的卷号/章节/科目，一律 `ok=False` 且带上能照抄的示例；
2. **失败不许当成功** —— review.annotate 返回的是 `{"ok": False, "error": ...}`，
   老代码按 `is None` 判断，等于任何失败都印"已更新"；
3. 参数写错时不能静默换语义：`--subjects S9` 不能变成"出一本空手册"，
   `--target S1-C99` 不能变成"出整本三科"；
4. 每个子命令都吃 `--json`（content/where 以前漏了 parent，直接 exit 2）。
"""
from __future__ import annotations

import pytest

import cli
from core import kbexport, progress, quiz, review, store


@pytest.fixture()
def with_plan(plan):
    store.write_json(store.state_path("plan.json"), plan)
    return plan


# ---------------------------------------------------------------- 日期


def test_unparsable_date_for_today_is_an_error_not_a_crash(with_plan):
    """`today --date 随便写的东西` 以前是 AttributeError + "未预期错误"。"""
    res = cli.do_today(on_date="not-a-date")
    assert res["ok"] is False and "日期无法解析" in res["summary"]
    assert any("2026-10-20" in ln for ln in res["lines"]), "要给出能照抄的写法"


def test_today_without_a_date_uses_the_real_clock(with_plan):
    """不传 --date 就是"今天"，而且这个今天取自真实时钟，不是硬编码的样例日期。"""
    today = store.today().isoformat()
    assert cli.do_today()["summary"] == cli.do_today(on_date=today)["summary"]
    first_day = min(d["date"] for d in with_plan["days"])
    assert cli.do_today(on_date=first_day)["ok"] is True


@pytest.mark.parametrize("raw", ["2026-10-20", "2026/10/20", "2026.10.20", "2026年10月20日"])
def test_common_date_spellings_all_resolve(with_plan, raw):
    assert cli.do_today(on_date=raw)["ok"] is True


def test_unparsable_date_for_a_rest_day_is_still_rejected(with_plan):
    assert cli.do_today(on_date="2026-13-45")["ok"] is False


def test_study_refuses_a_bad_date_instead_of_marking_today(with_plan):
    """认不出的日期不能悄悄落在今日——那等于用户说别天，技能记在今天。"""
    res = cli.do_study("S1-C05", on_date="next tuesday")
    assert res["ok"] is False and "日期无法解析" in res["summary"]
    assert progress.load()["chapters"] == {}, "解析失败时一个字都不该写进进度"


def test_docs_day_rejects_bad_date_and_missing_plan(cur):
    assert cli.do_docs("day", date_="20 10 2026")["ok"] is False
    res = cli.do_docs("day", date_="2026-10-20")
    assert res["ok"] is False and "没有计划" in res["summary"]


# ---------------------------------------------------------------- 卷号


def test_unknown_attempt_id_still_points_the_user_somewhere(cur):
    for res in (cli.do_submit("A-nope", "1=A"), cli.do_report("A-nope"),
                cli.do_docs("report", attempt_id="A-nope")):
        assert res["ok"] is False
        assert "找不到卷号" in res["summary"]
        assert any("history" in ln for ln in res["lines"])


def test_docs_report_needs_an_attempt_id(cur):
    assert "卷号" in cli.do_docs("report")["summary"]


def test_report_of_an_unsubmitted_paper_is_refused(cur):
    p = quiz.build_chapter_quiz(cur, "S1-C05", seed=3)
    quiz.start(p)
    res = cli.do_docs("report", attempt_id=p["id"])
    assert res["ok"] is False and "还没交卷" in res["summary"]


# ---------------------------------------------------------------- 批注契约


def test_annotate_on_a_question_that_is_not_in_the_book_fails_loudly(cur):
    qid = cur.questions_of(chapter="S1-C05")[0].id
    res = cli.do_annotate(qid, note="我当时看错了题干")
    assert res["ok"] is False, "题没错过就不该报'已更新'"
    assert "错题本里没有" in res["summary"]


def test_annotate_reports_the_status_in_words(cur):
    qid = cur.questions_of(chapter="S1-C05")[0].id
    paper = quiz.build_from_ids(cur, [qid], kind="error")
    quiz.start(paper)
    quiz.submit(paper, {qid: "Z"})                 # 必然答错，题进错题本
    res = cli.do_annotate(qid, status="cleared")
    assert res["ok"] is True
    assert review.STATUS_LABEL["cleared"] in "\n".join(res["lines"])
    bad = cli.do_annotate(qid, status="done")
    assert bad["ok"] is False, "不在状态表里的值要说出来，不能当成功"


# ---------------------------------------------------------------- 材料层参数


def _outputs() -> set:
    d = store.output_dir()
    return set(d.glob("*")) if d.is_dir() else set()


def test_unknown_subject_never_generates_an_empty_book(cur):
    before = _outputs()
    res = cli.do_docs("handbook", subjects=["S9"], fmt="md")
    assert res["ok"] is False and "科目码不认识" in res["summary"]
    assert _outputs() == before, "失败时不许留下半成品文件"


def test_handbook_target_must_be_a_real_chapter(cur):
    res = cli.do_docs("handbook", target="S1-C99", fmt="md")
    assert res["ok"] is False and "章节不存在" in res["summary"]


def test_a_good_handbook_target_still_works(cur):
    res = cli.do_docs("handbook", target="S1-C05", fmt="md")
    assert res["ok"] is True, res["summary"]


def test_unknown_doc_kind_lists_the_choices(cur):
    res = cli.do_docs("nope", fmt="md")
    assert res["ok"] is False and "handbook" in res["summary"]


def test_unknown_practice_paper_kind_is_not_silently_mixed(cur):
    """--paper nonsense 以前落到 else，出一张跨章混合卷。"""
    res = cli.do_docs("paper", paper="nonsense", target="S1-C05", fmt="md")
    assert res["ok"] is False and "未知练习卷类型" in res["summary"]


def test_bad_format_name_is_rejected_rather_than_becoming_docx(cur):
    res = cli.do_docs("cram", fmt="docx9")
    assert res["ok"] is False and "输出格式" in res["summary"]
    assert cli.do_docs("cram", fmt="markdown")["ok"] is True, "常见别名要认"


# ---------------------------------------------------------------- 知识库导出


def test_kb_rejects_unknown_targets(cur):
    res = cli.do_kb(targets=("obsidian", "nope"))
    assert res["ok"] is False and "不认识导出目标" in res["summary"]


def test_kb_reports_total_failure_as_failure(cur, monkeypatch):
    """三个目标全挂还回 ok:true，模型就会告诉用户已经导入好了。"""
    monkeypatch.setattr(kbexport, "export_all",
                        lambda *a, **k: {t: {"error": "磁盘满了"}
                                         for t in ("obsidian", "dify", "ima")})
    res = cli.do_kb()
    assert res["ok"] is False and "全部失败" in res["summary"]


def test_kb_partial_failure_is_visible(cur, monkeypatch):
    def fake(curriculum, subjects=None, targets=("obsidian", "dify", "ima")):
        out = {}
        for t in targets:
            if t == "ima":
                out[t] = {"error": "没有写权限"}
            elif t == "obsidian":
                out[t] = {"vault": "v", "kp_notes": 1, "chapter_notes": 1, "error_notes": 0}
            else:
                out[t] = {"dir": "d", "documents": 1, "error_documents": 0}
        return out

    monkeypatch.setattr(kbexport, "export_all", fake)
    res = cli.do_kb()
    assert res["ok"] is False and "部分导出失败" in res["summary"]


# ---------------------------------------------------------------- 答卷档案完整性


def test_a_half_written_attempt_file_does_not_wipe_the_timeline(cur, submit):
    """断电留下的半截 JSON 只该丢掉那一份记录，不该让趋势/就绪度整体报错。"""
    good = submit(quiz.build_chapter_quiz(cur, "S1-C05", seed=4), ratio=0.5, seed=1)
    (store.state_path("attempts", "A-broken.json")).write_text('{"items": [', encoding="utf-8")
    assert [a["id"] for a in progress.attempts()] == [good["id"]]
    assert progress.damaged_attempts() == ["A-broken.json"]
    res = cli.do_status()
    assert res["ok"] is True and any("读不出来" in ln for ln in res["lines"])


# ---------------------------------------------------------------- --json 覆盖面


def _subcommand_names():
    ap = cli.build_parser()
    for action in ap._subparsers._group_actions:
        return sorted(action.choices)
    return []


def test_parser_lists_the_documented_commands():
    assert {"plan", "today", "submit", "content", "where", "kb"} <= set(_subcommand_names())


@pytest.mark.parametrize("name", _subcommand_names())
def test_every_subcommand_accepts_json(name):
    """cli.py content --json 以前直接 exit 2：这两个命令漏了公共 parent。

    只看子命令自己有没有挂上 --json，不去 parse_args——有必填位置参数的子命令
    （submit/mock/…）在只给 --json 时会先因为缺参数 exit 2，那是另一回事。
    """
    sub = cli.build_parser()._subparsers._group_actions[0].choices[name]
    assert any("--json" in getattr(a, "option_strings", []) for a in sub._actions), name


# ---------------------------------------------------------------- 作答解析


def _fake_paper():
    return {"questions": [{"id": "S1-C01-Q001"}, {"id": "S1-C01-Q002"},
                          {"id": "S1-C02-Q001"}]}


def test_parse_picks_rejects_blank_sides_of_equals():
    with pytest.raises(SystemExit, match="缺序号"):
        cli._parse_picks(_fake_paper(), "=B")
    with pytest.raises(SystemExit, match="空的"):
        cli._parse_picks(_fake_paper(), "1=")


def test_parse_picks_rejects_two_tokens_for_the_same_question():
    """序号与完整题号指向同一题时，后写的以前会悄悄覆盖先写的。"""
    with pytest.raises(SystemExit, match="两次"):
        cli._parse_picks(_fake_paper(), "1=A S1-C01-Q001=B")
    with pytest.raises(SystemExit, match="两次"):
        cli._parse_picks(_fake_paper(), "1=A 1=C")


def test_parse_picks_blank_marker_survives_the_empty_check():
    """∅ 是合法的"这题我空着"标记，判空检查不许把它误杀。"""
    got = cli._parse_picks(_fake_paper(), "1=A 2=∅")
    assert got == {"S1-C01-Q001": "A", "S1-C01-Q002": ""}


# ---------------------------------------------------------------- 计划参数


def test_plan_rejects_zero_or_negative_mock_count():
    res = cli.do_plan(None, ["S1"], "2026-10-14", "2026-12-25", 60,
                      {"mocks_per_subject": 0})
    assert res["ok"] is False and "模考" in res["summary"]
    res = cli.do_plan(None, ["S1"], "2026-10-14", "2026-12-25", 60,
                      {"mocks_per_subject": -3})
    assert res["ok"] is False


# ---------------------------------------------------------------- 错题本开关


def test_errorbook_switches_reach_documents_and_misuse_is_rejected():
    ok = cli.do_docs("errorbook", fmt="md", include_cleared=True, include_retired=True)
    assert ok["ok"] is True
    bad = cli.do_docs("handbook", target="S1-C01", fmt="md", include_cleared=True)
    assert bad["ok"] is False and "错题本" in bad["summary"]
