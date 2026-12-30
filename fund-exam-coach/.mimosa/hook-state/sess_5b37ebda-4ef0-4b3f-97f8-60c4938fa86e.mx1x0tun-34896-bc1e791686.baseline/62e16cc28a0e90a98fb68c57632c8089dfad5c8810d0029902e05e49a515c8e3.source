# -*- coding: utf-8 -*-
"""渲染层与七份可打印材料。

材料层是用户真正拿到手的东西，所以这里的不变量都是"纸面上能不能出事"：

1. **转义。** 题干/讲解是数据不是版式，混进 `<script>` 时 HTML 必须转义；
   Markdown 也要转义，因为 Obsidian 会渲染 .md 里的内嵌 HTML。
2. **诚实标注跟着走。** needs-verify 与"官方不公布真题"两句话要出现在每一份材料里。
3. **卷面与答案分离。** 默认版不许出现答案/解析，含解析版必须在文件名上就写清。
4. **可复现。** 同一天的日课单重复生成必须是同一份（打印两份要对得上）。
5. **崩溃类回归。** 休息日、dict 型计划、失效题号——round-3 挨过的三连击都要有守门用例。
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path

import pytest

import cli                                        # noqa: E402  根目录，不在 core 包里
from core import documents, planner, quiz, render, review, roles, store

HTMLXSS = "<script>alert(1)</script>"
ESCAPED = "&lt;script&gt;alert(1)&lt;/script&gt;"
HONEST = ("needs-verify", "官方不公布真题")


@pytest.fixture()
def poisoned(cur):
    """把一条题干和一条讲解换成注入 payload，用完原样还回去。

    直接改 session 级 `cur` 是危险的，所以 teardown 无条件还原。
    """
    q = cur.questions_of(chapter="S1-C01")[0]
    kp = cur.chapters["S1-C01"].knowledge_points[0]
    before = (q.stem, q.analysis, kp.explanation)
    q.stem = HTMLXSS
    q.analysis = HTMLXSS
    kp.explanation = HTMLXSS
    yield {"question_id": q.id, "chapter": "S1-C01", "kp_uid": kp.uid}
    q.stem, q.analysis, kp.explanation = before


@pytest.fixture()
def book_attempt(cur, submit):
    """一张有错有对的模考卷：错题本、成绩单、日课单都要有东西可排。"""
    paper = quiz.build_mock(cur, "S1", size=20, seed=17)
    att = submit(paper, ratio=0.55, seed=17)
    assert att["wrong"] >= 3 and att["correct"] >= 3
    return att


@pytest.fixture()
def first_day(plan):
    return plan["days"][0]


def build_all(cur, plan, book_attempt, first_day, fmt="md"):
    """七份材料各生成一次，返回 {名字: 落盘文本}。"""
    made = {
        "handbook": documents.handbook(cur, subjects=["S1"], chapters=["S1-C01"], fmt=fmt),
        "cram_cards": documents.cram_cards(cur, subjects=["S1"], fmt=fmt),
        "plan_overview": documents.plan_overview(plan, curriculum=cur, fmt=fmt),
        "day_sheet": documents.day_sheet(cur, planner.resolve_day(first_day, cur), fmt=fmt),
        "report_doc": documents.report_doc(cur, book_attempt, fmt=fmt),
        "error_book": documents.error_book(cur, fmt=fmt),
        "practice_paper": documents.practice_paper(cur, kind="chapter", target="S1-C01",
                                                   size=5, fmt=fmt, seed=1),
    }
    assert len(made) == 7
    return {k: store_text(v) for k, v in made.items()}


def store_text(path):
    p = Path(path)
    assert p.is_file(), f"材料没落盘：{path}"
    return p.read_text(encoding="utf-8")


def rows_between(text, start_marker, end_marker=None):
    """数某个小标题之后、下一个标题之前的表格数据行。"""
    i = text.index(start_marker)
    j = text.index(end_marker) if end_marker else len(text)
    seg = text[i:j]
    lines = [ln for ln in seg.splitlines() if ln.startswith("| ")]
    return max(0, len(lines) - 2)          # 去掉表头与分隔行


# ---------------------------------------------------------------- render 层


def test_html_escapes_tags_coming_from_content():
    html = render.to_html(render.doc("题面", [render.p(f"1．{HTMLXSS}"),
                                              render.bullets([f"A．{HTMLXSS}"])]))
    assert HTMLXSS not in html, "内容里的尖括号必须转义，否则题面能注入脚本"
    assert ESCAPED in html


def test_html_carries_the_print_pagination_css():
    html = render.to_html(render.doc("分页", [render.h1("一"), render.pagebreak(),
                                              render.h1("二")]))
    assert "page-break-after:always" in html
    assert "@media print" in html
    assert "page-break-inside:avoid" in html
    assert "<div class='pagebreak'></div>" in html
    assert html.count("<h1>") == 2


def test_md_renders_every_block_type_it_declares():
    model = render.doc("清单", [
        render.h1("H1"), render.h2("H2"), render.h3("H3"), render.p("正文"),
        render.bullets(["甲", "乙"]), render.numbered(["一", "二"]),
        render.quote("引文"), render.note("提醒", "warn"),
        render.kv([("项目", "值")]), render.table(["A", "B"], [["1", None]]),
        render.pagebreak()])
    md = render.to_md(model)
    for expect in ("# 清单", "# H1", "## H2", "### H3", "正文", "- 甲", "1. 一",
                   "> 引文", "**[注意]** 提醒", "| 项目 | 值 |", "| A | B |",
                   "| 1 |  |", "---"):
        assert expect in md, expect
    assert "<" not in md.replace("<br>", "")


def test_kv_and_table_stringify_everything_they_are_given():
    kv = render.kv([("题量", 20), ("合格线", 60.0), ("备注", None)])
    assert kv["type"] == "table"
    assert kv["rows"] == [["题量", "20"], ["合格线", "60.0"], ["备注", "None"]]
    tab = render.table(["a"], [[None], [1.5], [True]])
    assert [r[0] for r in tab["rows"]] == ["", "1.5", "True"], "表格不许把 None 打成 'None'"


def test_md_also_escapes_content_tags():
    """Obsidian 会把 .md 里的内嵌 HTML 渲染出来，所以 md 这条路同样要转义。"""
    md = render.to_md(render.doc("题面", [render.p(HTMLXSS)]))
    assert HTMLXSS not in md
    assert ESCAPED in md, "转义成实体后仍能看到原文，不是把内容吞掉"
    assert ESCAPED in render.to_md(render.doc("题面", [render.h2(HTMLXSS),
                                                       render.note(HTMLXSS),
                                                       render.quote(HTMLXSS),
                                                       render.bullets([HTMLXSS])]))


def test_md_table_cells_cannot_break_the_table_shape():
    """裸 | 会把一列劈成两列，换行会把整张表切断。"""
    md = render.to_md(render.doc("配速", [render.table(
        ["项目", "内容"], [["A | B", "第一行\n第二行"]])]))
    assert "| A \\| B |" in md, md
    assert "| 第一行<br>第二行 |" in md, md
    assert len([ln for ln in md.splitlines() if ln.startswith("| A")]) == 1


def test_declared_block_types_are_actually_rendered():
    model = render.doc("卷面", [render.p("题干"),
                                {"type": "answer_block", "text": "答案：B"},
                                render.p("下一题")])
    assert "答案：B" in render.to_md(model)
    assert "答案：B" in render.to_html(model)


def test_undeclared_block_type_fails_loudly_instead_of_vanishing():
    """新增块类型只写一半时，宁可报错也不能让那一块内容从纸上消失。"""
    model = render.doc("卷面", [render.p("题干"), {"type": "callout", "text": "别丢了我"}])
    for name, fn in (("to_md", render.to_md), ("to_html", render.to_html)):
        with pytest.raises(render.DocumentError) as ei:
            fn(model)
        assert "callout" in str(ei.value), name
    pytest.importorskip("docx")
    with pytest.raises(render.DocumentError):
        render.to_docx(model, Path("unused-callout.docx"))


def test_answer_block_carries_analysis_and_extra_everywhere():
    model = render.doc("卷面", [render.answer_block("答案：B", "因为……", "挂靠考点：S1-C01-K02")])
    md, htm = render.to_md(model), render.to_html(model)
    assert "**答案：B**" in md and "解析：因为……" in md and "挂靠考点：S1-C01-K02" in md
    assert "答案：B" in htm and "解析：因为……" in htm and "class='ans'" in htm


# ---------------------------------------------------------------- 七份材料


def test_all_seven_materials_are_generated_in_md(cur, plan, book_attempt, first_day):
    made = build_all(cur, plan, book_attempt, first_day, fmt="md")
    for kind, text in made.items():
        assert len(text) > 300, f"{kind} 空得像没生成"


def test_every_material_carries_the_honest_labels(cur, plan, book_attempt, first_day):
    """needs-verify 与"没有真题"两条声明不许有漏网的材料。"""
    made = build_all(cur, plan, book_attempt, first_day, fmt="md")
    for kind, text in made.items():
        for note in HONEST:
            assert note in text, f"{kind} 少了「{note}」这条声明"
    html = build_all(cur, plan, book_attempt, first_day, fmt="html")
    for kind, text in html.items():
        assert all(note in text for note in HONEST), kind


def test_materials_land_in_the_state_dir_not_the_package(cur, plan, book_attempt, first_day):
    out = store.output_dir()
    paths = [
        documents.handbook(cur, subjects=["S1"], chapters=["S1-C01"], fmt="md"),
        documents.cram_cards(cur, subjects=["S1"], fmt="md"),
        documents.plan_overview(plan, curriculum=cur, fmt="md"),
        documents.day_sheet(cur, first_day, fmt="md"),
        documents.report_doc(cur, book_attempt, fmt="md"),
        documents.error_book(cur, fmt="md"),
        documents.practice_paper(cur, kind="chapter", target="S1-C01", size=5, fmt="md", seed=1),
    ]
    for p in paths:
        assert str(p).startswith(str(out)), f"{p} 没落在输出目录里"


def test_poisoned_content_never_reaches_html_raw(cur, plan, book_attempt, first_day, poisoned):
    made = build_all(cur, plan, book_attempt, first_day, fmt="html")
    assert all(HTMLXSS not in t for t in made.values()), "有一份材料把注入原样写进了 HTML"
    assert ESCAPED in made["handbook"]      # 考点讲解：手册一定展开被投毒的那条考点
    # 练习卷与成绩单抽到哪道题是随机的，"注入以实体出现"这两条得定点生成才测得到
    q = cur.questions[poisoned["question_id"]]
    paper_html = store_text(documents.practice_paper(
        cur, kind="chapter", target=q.chapter,
        size=len(cur.questions_of(chapter=q.chapter)), fmt="html", seed=1))
    assert ESCAPED in paper_html, "题干里的注入必须以实体形式出现"
    att = quiz.build_from_ids(cur, [q.id], kind="error")
    quiz.start(att)
    att = quiz.submit(att, {q.id: ""})              # 空白作答：进错题订正
    report_html = store_text(documents.report_doc(cur, att, fmt="html"))
    assert ESCAPED in report_html, "错题订正里的题干与解析必须以实体出现"


# ---------------------------------------------------------------- 练习卷：卷面/答案分离


def test_practice_paper_without_answers_hides_everything_gradable(cur):
    md = store_text(documents.practice_paper(cur, kind="chapter", target="S1-C01",
                                             size=8, fmt="md", seed=3))
    for leak in ("答案：", "解析：", "挂靠考点：", "key_map", "answer_key"):
        assert leak not in md, f"无答案版泄露了 {leak}"
    assert md.count("．") >= 8 * 2, "题号与选项都要在纸上"
    assert "needs-verify" in md and "官方不公布真题" in md


def test_practice_paper_with_answers_is_labelled_in_the_filename(cur):
    path = documents.practice_paper(cur, kind="chapter", target="S1-C01", size=6,
                                    fmt="md", with_answers=True, seed=3)
    assert path.endswith("（含解析）.md"), f"文件名要自带警示：{path}"
    md = store_text(path)
    assert "答案：" in md and "解析：" in md
    assert "挂靠考点：" in md
    assert "含解析" in md.splitlines()[0], "标题也要写明"


@pytest.mark.parametrize("kind,target,paper_kind", [
    ("chapter", "S1-C01", "chapter"),
    ("special", "calc", "special"),
    ("mixed", None, "mixed"),
    ("mock", "S1", "mock"),
])
def test_practice_paper_covers_the_four_paper_kinds(cur, kind, target, paper_kind):
    path = documents.practice_paper(cur, kind=paper_kind, target=target, size=6,
                                    fmt="md", seed=5)
    md = store_text(path)
    assert "题量" in md and "建议时长" in md
    assert "needs-verify" in md
    assert Path(path).name.startswith(f"paper-{paper_kind}")


def test_shrunk_mock_paper_says_so_on_the_cover(cur):
    """薄题库的模考：官方 100 题、实际 6 题，纸面上就得写清缺多少。"""
    path = documents.practice_paper(cur, kind="mock", target="S1", size=6, fmt="md", seed=5)
    md = store_text(path)
    assert "全真模考" in md.splitlines()[0]
    assert "缩卷" in md
    assert re.search(r"缺 \d+ 题", md), "缺题数要写脸上，否则用户以为在做全套模考"


# ---------------------------------------------------------------- 日课单


def test_day_sheet_expands_every_task_it_is_given(cur, plan, first_day):
    resolved = planner.resolve_day(first_day, cur)
    md = store_text(documents.day_sheet(cur, resolved, fmt="md"))
    assert f"日课单　{first_day['date']}" in md or first_day["date"] in md
    assert "阶段：" in md and "今日约" in md
    for t in resolved["tasks"]:
        if t["type"] == "rest":
            continue
        label = planner.TYPE_LABEL.get(t["type"], t["type"])
        assert label in md, f"{label} 任务没被展开"
    assert "章末测" in md or "精读" in md


def test_day_sheet_is_reproducible_for_the_same_date(cur, first_day):
    """同一张日课单打印两次必须是同一份，否则批改版对不上。"""
    a = store_text(documents.day_sheet(cur, first_day, fmt="md"))
    b = store_text(documents.day_sheet(cur, first_day, fmt="md"))
    assert a == b
    assert "章末测" in a


def test_sprint_notes_are_capped_in_the_day_sheet(cur, plan):
    sprint = next(d for d in plan["days"]
                  if any(t["type"] == "sprint_notes" for t in d["tasks"]))
    subs = (plan["profile"] or {}).get("subjects") or ["S1"]
    day_md = store_text(documents.day_sheet(cur, sprint, fmt="md", subjects=subs))
    assert f"本单每类最多列 {documents.CRAM_DAY_ROWS} 条" in day_md
    for marker, nxt in (("# 一、须记住的数值与时限", "# 二、公式"),
                        ("# 二、公式", "# 三、口诀与对比")):
        assert rows_between(day_md, marker, nxt) <= documents.CRAM_DAY_ROWS
    full = store_text(documents.cram_cards(cur, subjects=subs, fmt="md"))
    assert rows_between(full, "# 一、须记住的数值与时限", "# 二、公式") > documents.CRAM_DAY_ROWS, \
        "完整版都比 60 大，说明日课单里那一份确实被裁过"


def test_day_sheet_survives_a_rest_only_day(cur):
    """round-3 崩过的一脚：休息日任务的 note 是字符串，不能被当成列表展开。"""
    day = {"date": date.today().isoformat(), "phase": "三轮模考冲刺", "weekday": "日",
           "remaining_days": 3, "minutes": 0,
           "tasks": [{"type": "rest", "minutes": 0, "note": "休整"}]}
    md = store_text(documents.day_sheet(cur, day, fmt="md"))
    assert "休整" in md                       # 总览表里按类型标签出现
    assert "- 休" not in md and "- 整" not in md, "note 被逐字拆成列表了"
    assert "任务 1" not in md, "休息日不该再开一个正文段落"
    assert all(note in md for note in HONEST), "再短的一天也要带着两句声明"


def test_day_sheet_carries_a_rest_task_without_hiding_the_other_work(cur):
    day = {"date": date.today().isoformat(), "phase": "一轮基础", "weekday": "六",
           "remaining_days": 30, "minutes": 40,
           "tasks": [{"type": "study", "chapter": "S1-C01", "minutes": 40,
                      "kp_ids": [k.uid for k in cur.chapters["S1-C01"].knowledge_points[:2]]},
                     {"type": "rest", "minutes": 0, "note": "休整"}]}
    md = store_text(documents.day_sheet(cur, day, fmt="md"))
    assert "S1-C01" in md or cur.chapters["S1-C01"].title in md
    assert "休整" in md and "任务 2" not in md


def test_day_sheet_explains_an_empty_error_clear_queue(cur):
    day = {"date": date.today().isoformat(), "phase": "三轮模考冲刺", "remaining_days": 1,
           "minutes": 20, "tasks": [{"type": "error_clear", "minutes": 20, "limit": 20}]}
    md = store_text(documents.day_sheet(cur, day, fmt="md"))
    assert "今天没有到期的错题" in md or "没有到期" in md
    assert "1/2/4/7/15/30" in md


def test_day_sheet_degrades_a_mixed_quiz_with_dead_question_ids(cur):
    """题号失效时不许把整个 docs day 拖崩：这张纸是要打印的。"""
    day = {"date": date.today().isoformat(), "phase": "二轮强化", "remaining_days": 20,
           "minutes": 15, "tasks": [{"type": "mixed_quiz", "minutes": 15,
                                     "size": 1, "questions": ["S1-C99-Q999"]}]}
    md = store_text(documents.day_sheet(cur, day, fmt="md"))
    assert "找不到" not in md or "题号失效" in md
    assert "混合测" in md or "无题可做" in md


# ---------------------------------------------------------------- 计划总表


def test_plan_overview_shows_the_window_as_a_kv_table(cur, plan):
    md = store_text(documents.plan_overview(plan, curriculum=cur, fmt="md"))
    for label in ("开始", "考试", "学习日", "每日投入", "时间是否够"):
        assert f"| {label} |" in md, f"总表 kv 少了「{label}」"
    assert md.index("| 开始 |") < md.index("## 逐日安排"), "概览要在逐日前面"
    assert "逐日安排" in md and "| 日期 | 周 | 阶段 | 分钟 | 任务 |" in md
    assert str(plan["window"]["start"]) in md and str(plan["window"]["exam"]) in md


def test_plan_overview_survives_a_bare_plan_dict():
    """kv 走的是 dict.get 回退；空计划也要出得来一张纸，不能 KeyError。"""
    bare = {"days": [{"date": "2026-11-02", "phase": "一轮基础", "minutes": 30,
                      "tasks": [{"type": "study", "minutes": 30}]}], "feasible": True}
    md = store_text(documents.plan_overview(bare, fmt="md"))
    for label in ("开始", "考试", "学习日", "每日投入", "时间是否够"):
        assert f"| {label} |" in md
    assert "|  |" in md, "缺字段要渲染成空值而不是崩"


def test_plan_overview_shows_warnings_and_checkpoints(cur, plan):
    forced = dict(plan)
    forced["warnings"] = [{"level": "block", "message": "时间不够走完三轮"}]
    forced["checkpoints"] = [{"rule": "模考连续两次 ≥60 分"}]
    md = store_text(documents.plan_overview(forced, curriculum=cur, fmt="md"))
    assert "**[禁止]** 时间不够走完三轮" in md
    assert "里程碑" in md and "模考连续两次 ≥60 分" in md


# ---------------------------------------------------------------- 成绩单与错题本


def test_report_doc_answers_the_four_things_on_paper(cur, book_attempt):
    md = store_text(documents.report_doc(cur, book_attempt, fmt="md"))
    assert "全真模考" in md and "/ 100" in md
    assert "判定：" in md or "过线" in md
    assert "配速：" in md and "下一步：" in md
    assert "needs-verify" in md and "官方不公布真题" in md
    for dim in ("按题型", "薄弱考点", "错题订正"):
        assert dim in md
    assert md.count("解析：") >= 1, "错题订正要带解析，不然回炉看不出所以然"


def test_error_book_groups_by_chapter_and_shows_the_schedule(cur, book_attempt):
    md = store_text(documents.error_book(cur, fmt="md"))
    assert "待复习" in md and "今日到期" in md and "反复错" in md
    assert "1/2/4/7/15/30" in md
    assert "下次 " in md, "每条错题要写清下次复习日"
    assert "正确答案：" in md and "解析：" in md
    assert all(e["question_id"] in md for e in review.all_entries())


def test_error_book_leaves_retired_entries_out_by_default(cur, book_attempt):
    entries = review.all_entries()
    assert entries
    qid = entries[0]["question_id"]
    review.annotate(qid, status="retired", note="题目本身有问题")
    md = store_text(documents.error_book(cur, fmt="md"))
    assert qid not in md
    assert "1 题已停用" in md, "挡在门外的条目要在纸上说明数量，不许悄悄少一题"
    shown = store_text(documents.error_book(cur, fmt="md", include_retired=True))
    assert qid in shown, "停用题只由 include_retired 放回来"


def test_error_book_parameter_actually_controls_cleared_entries(cur, book_attempt):
    """参数叫 include_cleared，管的就必须是已掌握那一类——以前它过滤的其实是 retired。"""
    entries = review.all_entries()
    assert len(entries) >= 2
    cleared_qid, other_qid = entries[0]["question_id"], entries[1]["question_id"]
    review.annotate(cleared_qid, status="cleared")
    review.annotate(other_qid, status="retired")

    default = store_text(documents.error_book(cur, fmt="md"))
    assert cleared_qid not in default and other_qid not in default
    assert "1 题已掌握" in default and "1 题已停用" in default

    only_cleared = store_text(documents.error_book(cur, fmt="md", include_cleared=True))
    assert cleared_qid in only_cleared, "已掌握的题要能被 include_cleared 放回来"
    assert other_qid not in only_cleared, "include_cleared 不该顺手把停用题也带回来"

    only_retired = store_text(documents.error_book(cur, fmt="md", include_retired=True))
    assert other_qid in only_retired and cleared_qid not in only_retired


# ---------------------------------------------------------------- docx（可选依赖）


def test_to_docx_writes_a_readable_document(tmp_path):
    pytest.importorskip("docx")
    from docx import Document
    path = render.to_docx(render.doc("渲染测试", [
        render.h1("一、标题"), render.p("一段正文"), render.bullets(["甲", "乙"]),
        render.numbered(["一"]), render.note("注意这一点", "warn"),
        render.table(["项目", "值"], [["题量", "20"]]), render.pagebreak(),
        render.h1("二、下一页")], {"subtitle": "副标题"}), tmp_path / "sample.docx")
    d = Document(path)
    text = "\n".join(p.text for p in d.paragraphs)
    assert "渲染测试" in text and "一、标题" in text and "一段正文" in text
    assert "副标题" in text and "【注意】" in text
    assert d.tables[0].rows[1].cells[1].text == "20"
    assert d.tables[0].rows[0].cells[0].text == "项目"
    assert any("w:br" in r._element.xml and 'type="page"' in r._element.xml
               for p in d.paragraphs for r in p.runs), "pagebreak 要真的分页"


@pytest.mark.parametrize("kind", ["handbook", "cram_cards", "plan_overview", "day_sheet",
                                  "report_doc", "error_book", "practice_paper"])
def test_every_material_can_be_printed_as_docx(cur, plan, book_attempt, first_day, kind):
    pytest.importorskip("docx")
    from docx import Document
    from pathlib import Path
    args = {
        "handbook": dict(subjects=["S1"], chapters=["S1-C01"]),
        "cram_cards": dict(subjects=["S1"]),
        "plan_overview": dict(plan=plan, curriculum=cur),
        "day_sheet": dict(curriculum_=cur, day=first_day),
        "report_doc": dict(curriculum_=cur, attempt=book_attempt),
        "error_book": dict(),
        "practice_paper": dict(kind="chapter", target="S1-C01", size=5, seed=1),
    }[kind]
    fn = getattr(documents, kind)
    if kind == "day_sheet":
        path = fn(cur, first_day, fmt="docx")
    elif kind == "report_doc":
        path = fn(cur, book_attempt, fmt="docx")
    elif kind == "plan_overview":
        path = fn(plan, curriculum=cur, fmt="docx")
    else:
        path = fn(cur, **args, fmt="docx")
    p = Path(path)
    assert p.is_file() and p.suffix == ".docx" and p.stat().st_size > 1000
    d = Document(str(p))
    body = "\n".join(x.text for x in d.paragraphs)
    assert all(note in body for note in HONEST), f"{kind} 的 Word 版丢了诚实标注"


def test_docx_falls_back_loudly_when_python_docx_is_missing(monkeypatch, tmp_path):
    """缺依赖要说清并回落，不能让整个交付静默失败。"""
    import builtins
    real_import = builtins.__import__

    def no_docx(name, *a, **k):
        if name.startswith("docx"):
            raise ImportError("no python-docx here")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_docx)
    with pytest.raises(render.DocumentError) as ei:
        render.to_docx(render.doc("x", [render.p("y")]), tmp_path / "x.docx")
    assert "python-docx" in str(ei.value) and "回落" in str(ei.value)


# ---------------------------------------------------------------- cli 三条 docx 路径


def _cli_json(capsys, argv):
    code = cli.main(argv)
    out = capsys.readouterr().out
    import json as _json
    return code, _json.loads(out[out.index("{"):])


def test_cli_report_docx_writes_a_readable_file(cur, submit, capsys):
    pytest.importorskip("docx")
    from docx import Document
    att = submit(quiz.build_mock(cur, "S1", size=15, seed=9), ratio=0.6, seed=9)
    code, res = _cli_json(capsys, ["report", att["id"], "--docx", "--json"])
    assert code == 0 and res["ok"] is True, res
    path = res["data"]["document"]
    assert path.endswith(".docx")
    body = "\n".join(p.text for p in Document(path).paragraphs)
    assert "成绩单" in body and "needs-verify" in body


def test_cli_materials_docx_paths_write_readable_files(cur, plan, capsys):
    pytest.importorskip("docx")
    from docx import Document
    planner.build_plan(cur, plan["profile"], {"study_days_per_week": 6})   # 落 plan.json
    day_iso = plan["days"][0]["date"]
    cases = [["docs", "paper", "--target", "S1-C01", "--size", "5", "--docx", "--json"],
             ["docs", "handbook", "--target", "S1-C01", "--subjects", "S1", "--docx", "--json"],
             ["docs", "cram", "--subjects", "S1", "--docx", "--json"],
             ["docs", "plan", "--docx", "--json"],
             ["docs", "day", "--date", day_iso, "--docx", "--json"],
             ["docs", "errorbook", "--docx", "--json"]]
    for argv in cases:
        code, res = _cli_json(capsys, argv)
        assert code == 0 and res["ok"] is True, (argv, res.get("summary"))
        path = res["data"]["path"]
        assert path.endswith(".docx"), (argv, path)
        d = Document(path)
        text = "\n".join(p.text for p in d.paragraphs)
        assert all(note in text for note in HONEST), (argv, "缺诚实标注")
        assert d.paragraphs[0].text, argv


def test_cli_today_docx_and_kb_export_leave_no_half_files(cur, plan, capsys):
    pytest.importorskip("docx")
    from pathlib import Path
    planner.build_plan(cur, plan["profile"], {"study_days_per_week": 6})
    code, res = _cli_json(capsys, ["today", "--date", plan["days"][0]["date"],
                                   "--docx", "--json"])
    assert code == 0 and res["ok"] is True, res
    out = store.output_dir()
    produced = sorted(p.name for p in out.iterdir())
    assert any(n.endswith(".docx") for n in produced), produced
    assert not list(out.glob("*.tmp")), "原子写没留下半截文件"
    code, kb = _cli_json(capsys, ["kb", "--targets", "obsidian,dify,ima",
                                  "--subjects", "S1", "--json"])
    assert code == 0 and kb["ok"] is True, kb
