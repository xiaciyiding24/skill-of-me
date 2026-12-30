# -*- coding: utf-8 -*-
"""可打印学习材料生成：手册 / 日课单 / 速记卡 / 计划总表 / 成绩单 / 错题本。

这一层只做"把已有数据排成纸"，不生产新结论。三条硬约束：

1. **诚实标注跟着走。** 讲解与题目全是 needs-verify（自主撰写、未与教材核对），
   所以每份材料首页和页脚都要出现这句免责声明，不允许生成"权威讲义"观感的文档。
2. **卷面与答案分离。** 练习卷默认不含答案；带解析的版本必须显式 `with_answers=True`，
   且文件名里写清"含解析"，避免用户把答案版当模拟卷发出去。
3. **只依赖 render 层。** 想改排版就改 render.py 的 CSS，这里不拼 HTML 字符串。
"""
from __future__ import annotations

import re
from datetime import datetime

from . import render, store

ANSWER_NOTE = ("讲解与题目均为技能依据官方考试大纲自主撰写，标记为 needs-verify，"
               "尚未与现行官方统编教材逐条核对。请把它当学习地图，不当权威结论；"
               "关键数字、时限、费率与法规口径请回查教材与法规原文后再据此备考。")
PASS_LINE_NOTE = "官方不公布真题、题库与样题；本材料所有题目均为按大纲自主命题的练习题。"
CRAM_DAY_ROWS = 60        # 日课单里速记段每类最多列几条
TYPE_LABEL = {"single": "单选题", "calc": "计算单选题", "case": "材料/组合型单选题",
              "multiple": "多选题（自测）", "judge": "判断题（自测）"}


# ------------------------------------------------------------------ 小工具


def _task_label(curriculum, t: dict) -> str:
    """任务在纸上的名字。

    手写/导入的计划常常没有 title，这时只剩 type 字符串可印，用户对着
    "study" 是不知道该翻到哪一章的——所以回落到章节号与章名。
    """
    label = t.get("title") or t.get("note")
    if label:
        return label
    ch = curriculum.chapters.get(t.get("chapter") or "")
    if ch:
        return f"{ch.id} {ch.title}"
    return t.get("type", "")


def _kp_chapter_no(uid: str) -> int:
    """S2-12.2.d → 12。考点编号的第一段就是章号。"""
    m = re.match(r"[A-Za-z]\d*-(\d+)", uid or "")
    return int(m.group(1)) if m else 0


def _subject_of(uid: str) -> str:
    return (uid or "")[:2]


FMT_ALIASES = {"md": "md", "markdown": "md", "html": "html", "htm": "html",
               "docx": "docx", "doc": "docx", "word": "docx"}


def _fmt_of(fmt) -> str:
    """格式白名单 + 常见别名。

    以前 `_out` 用三元表达式猜扩展名，任何拼错的 fmt 都会静默出成 docx：
    用户要 md，拿到一个 .docx 还以为是技能坏了。
    """
    key = str(fmt or "docx").strip().lower().lstrip(".")
    if key not in FMT_ALIASES:
        raise ValueError(f"未知输出格式 {fmt!r}，可选 md / html / docx")
    return FMT_ALIASES[key]


def _out(name: str, model: dict, fmt: str) -> str:
    """落盘到 outputs/，返回实际写出的路径。fmt 决定 md / html / docx。

    缺 python-docx 时按 render 层承诺回落到 md，返回值里的扩展名就是回落的信号。
    """
    want = _fmt_of(fmt)
    target = store.output_dir() / f"{name}.{want}"
    if want == "md":
        target.write_text(render.to_md(model), encoding="utf-8")
        return str(target)
    if want == "html":
        target.write_text(render.to_html(model), encoding="utf-8")
        return str(target)
    try:
        return render.to_docx(model, target)
    except render.DocumentError:
        fallback = store.output_dir() / f"{name}.md"
        fallback.write_text(render.to_md(model), encoding="utf-8")
        return str(fallback)


def _disclaimer(blocks) -> None:
    blocks.append(render.note(ANSWER_NOTE, "verify"))
    blocks.append(render.note(PASS_LINE_NOTE, "info"))


# ------------------------------------------------------------------ 考点素材


def _kp_blocks(blocks, kps) -> None:
    for k in kps:
        blocks.append(render.h3(f"{k.uid}〔{k.level}〕{k.title}"))
        if k.explanation:
            blocks.append(render.p(k.explanation))
        if k.key_points:
            blocks.append(render.numbered(k.key_points))
        if k.common_traps:
            blocks.append(render.h3("易错提醒"))
            blocks.append(render.bullets(k.common_traps))
        if k.memory_aids:
            blocks.append(render.bullets([f"记忆抓手：{m}" for m in k.memory_aids]))
        if k.numbers:
            blocks.append(render.table(["须记住的数值/口径", "内容"],
                                       [[str(n.get("item", "")), str(n.get("value", ""))]
                                        for n in k.numbers]))
        if k.formulas:
            blocks.append(render.table(["公式", "表达"],
                                       [[f.get("name", ""), f.get("expr", "")]
                                        for f in k.formulas]))
        if k.legal_basis:
            blocks.append(render.p("依据：" + "、".join(k.legal_basis)))
        if k.examples:
            blocks.append(render.bullets([f"例：{e}" for e in k.examples]))
        if k.tags:
            blocks.append(render.p("标签：" + " ".join(f"#{t}" for t in k.tags)))
        if k.confidence != "textbook-aligned":
            blocks.append(render.p(f"〔{k.confidence}〕"))


def _chapters(curriculum, subjects=None, chapters=None) -> list:
    """按科目/章节筛章。章节号写错要当场说清，不能默默出一份空材料。

    以前不认识的 id 只是被过滤掉：要一章出一章，结果整份材料只剩一句"覆盖 0 章"，
    看起来像内容层缺数据，其实是参数打错了。
    """
    if chapters:
        unknown = [c for c in chapters if c not in curriculum.chapters]
        if unknown:
            raise ValueError(f"章节不存在：{'、'.join(map(str, unknown))}（形如 S2-C15）")
    chs = curriculum.chapters_of(subjects)
    if chapters:
        want = set(chapters)
        chs = [c for c in chs if c.id in want]
    return chs


def _paper_blocks(blocks, paper, curriculum, with_answers=False) -> None:
    """把一张卷排进 blocks。with_answers 时才给答案与解析。"""
    from . import quiz
    for i, row in enumerate(paper["questions"], 1):
        if row.get("material"):
            blocks.append(render.quote(f"材料：{row['material']}"))
        blocks.append(render.p(f"{i}．{row['stem']}"
                               f"（{TYPE_LABEL.get(row['type'], row['type'])}）"))
        blocks.append(render.bullets([f"{k}．{v}" for k, v in sorted(row["options"].items())]))
        if with_answers:
            q = curriculum.questions.get(row["id"])
            shown = "".join(sorted(quiz._display_key(row, a)
                                   for a in paper["answer_key"].get(row["id"], [])))
            blocks.append(render.answer_block(
                f"答案：{shown}",
                (q.analysis if q and q.analysis else "（该题不在当前题库，没有解析可附）"),
                "挂靠考点：" + "、".join(row.get("kp_ids", []))))


def _review_cards(blocks, items, curriculum) -> None:
    for e in items:
        q = curriculum.questions.get(e["question_id"])
        blocks.append(render.h3(f"{e['question_id']}　错 {e.get('wrong_count',1)} 次　"
                                f"{review_status_label(e)}"))
        if q:
            blocks.append(render.p(q.stem))
            blocks.append(render.bullets([f"{k}．{v}" for k, v in sorted(q.options.items())]))


def review_status_label(entry: dict) -> str:
    from . import review
    return (f"{review.STATUS_LABEL.get(entry.get('status'), entry.get('status'))}"
            f"｜下次 {entry.get('next_review','')}")


def _cram_blocks(blocks, chs, max_rows: int = None, disclaim=True) -> None:
    """速记内容：数值表 + 公式表 + 口诀，三类各一节，便于打印裁卡。

    max_rows 给日课单用：整科速记卡有上百页，塞进"今日 36 分钟"的任务里没法打印，
    所以日课单只列调用方排过序（薄弱在前）的前若干条，并说明完整版在哪。
    """
    num_rows, formula_rows, aid_rows = [], [], []
    for c in chs:
        for k in c.knowledge_points:
            for n in k.numbers:
                num_rows.append([k.uid, str(n.get("item", "")), str(n.get("value", ""))])
            for f in k.formulas:
                formula_rows.append([k.uid, str(f.get("name", "")), str(f.get("expr", ""))])
            for m in k.memory_aids:
                aid_rows.append([c.title, str(m)])
    total = (f"覆盖 {len(chs)} 章：数值/时限口径 {len(num_rows)} 条，"
             f"公式 {len(formula_rows)} 条，口诀 {len(aid_rows)} 条。")
    if max_rows:
        total += f"本单每类最多列 {max_rows} 条，完整速记卡请单独生成一份打印。"
    blocks.append(render.p(total))
    if disclaim:
        _disclaimer(blocks)
    blocks.append(render.h1("一、须记住的数值与时限"))
    blocks.append(render.table(["考点", "项目", "口径"], num_rows[:max_rows] if max_rows else num_rows))
    blocks.append(render.pagebreak())
    blocks.append(render.h1("二、公式"))
    blocks.append(render.table(["考点", "名称", "表达"],
                               formula_rows[:max_rows] if max_rows else formula_rows))
    blocks.append(render.pagebreak())
    blocks.append(render.h1("三、口诀与对比"))
    blocks.append(render.table(["章节", "记忆抓手"], aid_rows[:max_rows] if max_rows else aid_rows))


# ------------------------------------------------------------------ 六份材料


def handbook(curriculum, subjects=None, chapters=None, fmt="docx", name=None) -> str:
    """考点手册：按章排列全部官方考点与讲解。"""
    chs = _chapters(curriculum, subjects, chapters)
    blocks = [render.p(f"覆盖 {len(chs)} 章 / {sum(c.kp_count for c in chs)} 条官方考点，"
                       f"合计建议学习时长约 {sum(c.est_minutes for c in chs)} 分钟。")]
    _disclaimer(blocks)
    blocks.append(render.table(["科目", "章", "章名", "考点", "掌握级", "建议时长"],
                              [[c.subject, str(c.number), c.title, str(c.kp_count),
                                str(c.mastery_count), f"{c.est_minutes} 分钟"] for c in chs]))
    for c in chs:
        blocks.append(render.pagebreak())
        blocks.append(render.h1(f"{c.subject} 第 {c.number} 章　{c.title}"))
        if c.summary:
            blocks.append(render.p(c.summary))
        blocks.append(render.h2(f"考点讲解（{c.kp_count} 条）"))
        _kp_blocks(blocks, c.knowledge_points)
    return _out(name or f"handbook-{len(chs)}ch", render.doc("基金从业考试·考点手册", blocks), fmt)


def day_sheet(curriculum, day, fmt="docx", name=None, subjects=None) -> str:
    """日课单：把计划里的某一天展开成可打印的当日任务与练习。

    subjects 决定"速记回炉"展开哪些科目。不传就顺着当天任务里的科目走；当天
    什么科目都没有（比如最后一天只排错题清零）时回落到已存计划的画像，
    免得 `chapters_of([])` 把三科全部题海打印进一张日课单。
    """
    from . import planner, progress, quiz, review
    if "tasks" in day:
        day = planner.resolve_day(day, curriculum)
    day_subjects = sorted({t.get("subject", "") for t in day["tasks"] if t.get("subject")})
    sprint_subjects = (subjects or day_subjects
                       or (planner.load_plan().get("profile") or {}).get("subjects")
                       or [])
    blocks = [render.p(f"阶段：{day.get('phase','')}　距考试 {day.get('remaining_days','?')} 天　"
                       f"今日约 {day.get('minutes',0)} 分钟")]
    _disclaimer(blocks)
    blocks.append(render.table(["#", "任务", "时长", "类型"],
                              [[str(i), _task_label(curriculum, t),
                                f"{t.get('minutes', 0)} 分钟",
                                planner.TYPE_LABEL.get(t["type"], t["type"])]
                               for i, t in enumerate(day["tasks"], 1)]))
    for i, t in enumerate(day["tasks"], 1):
        kind = t["type"]
        if kind == "rest":
            continue
        blocks.append(render.pagebreak())
        blocks.append(render.h1(f"任务 {i}　{_task_label(curriculum, t)}"))
        if t.get("note"):
            blocks.append(render.p(t["note"]))
        if kind == "study":
            ch = curriculum.chapters.get(t.get("chapter", ""))
            if ch:
                picked = [k for k in ch.knowledge_points if k.uid in set(t.get("kp_ids", []))]
                _kp_blocks(blocks, picked or ch.knowledge_points)
        elif kind == "chapter_quiz":
            ch = curriculum.chapters.get(t.get("chapter", ""))
            if not ch:
                blocks.append(render.note(
                    f"任务指向的章节「{t.get('chapter') or '（无章节号）'}」不在大纲里，"
                    f"这一项跳过即可；`cli.py plan` 重新生成计划可修正。", "warn"))
            else:
                # 种子取"日期+章号"：同一天的日课单重复生成必须是同一张卷，
                # 否则今天打印的和明天打印的不是同一份，纸面批改版就无从对上。
                try:
                    paper = quiz.build_chapter_quiz(curriculum, ch.id, size=t.get("size"),
                                                    seed=f"{day['date']}|{ch.id}",
                                                    prefer_errors=False)
                except quiz.QuizError as exc:
                    # 这张纸是要打印的：某一章凑不齐题不能把整份日课单一起废掉
                    blocks.append(render.note(f"{ch.title} 章末测出不了题：{exc}"
                                              f"今天就地复习考点，明天再生成。", "warn"))
                else:
                    blocks.append(render.h2(f"{ch.title} 章末测（{paper['size']} 题）"))
                    _paper_blocks(blocks, paper, curriculum, with_answers=False)
                    blocks.append(render.note("纸面卷只用来练手：判分、错题入本和间隔复习都在技能里进行，"
                                              "请在技能里发起同章章末测后交卷。需要可批打的含解析版，"
                                              "另出练习卷（with_answers=True）。", "info"))
        elif kind in ("mock", "mock_review"):
            cfg = curriculum.paper_config(t.get("subject", ""))
            blocks.append(render.kv([("科目", t.get("subject", "")),
                                     ("题量", str(cfg.get("total_questions", 100))),
                                     ("时长", f"{cfg.get('duration_minutes', 120)} 分钟"),
                                     ("合格线", f"{cfg.get('pass_score', 60)} 分"),
                                     ("题型", str(cfg.get("question_types_official")
                                                 or "全部单选题（含组合型、材料型）"))]))
            blocks.append(render.note("全真模考请在技能里生成并交卷（cli.py mock S1），"
                                      "这样才会自动记分、生成成绩单并触发间隔复习。", "warn"))
            if kind == "mock_review":
                blocks.append(render.h2("复盘：本卷错题回看"))
                _review_cards(blocks, items := review.due_review(limit=30,
                                                                  subjects=[t.get("subject")]),
                              curriculum)
                if not items:
                    blocks.append(render.note("该科目错题本里今天没有到期的题。复盘请直接看成绩单"
                                              "的错题订正部分，不必等间隔到期。", "info"))
        elif kind == "error_clear":
            items = review.due_review(limit=t.get("limit", 20))
            blocks.append(render.h2(f"今日到期错题 {len(items)} 题"))
            if items:
                _review_cards(blocks, items, curriculum)
            else:
                s = review.summary()
                blocks.append(render.note(
                    f"今天没有到期待复习的错题（错题本共 {s.get('total', 0)} 题，"
                    f"待复习 {s.get('open', 0)} 题）。间隔按 1/2/4/7/15/30 天排期，"
                    f"没到期就不硬塞题，免得把时间花在已经会的题上；"
                    f"想现在多练可以说「重练错题」，会从待复习里提前抽。", "info"))
        elif kind == "special":
            blocks.append(render.h2(TYPE_LABEL.get(t.get("kind"), t.get("kind")) + "专项"))
            try:
                paper = quiz.build_special(curriculum, t.get("kind", "calc"),
                                           subjects=t.get("subjects") or day_subjects or None,
                                           size=10, seed=f"{day['date']}|{t.get('kind')}")
            except quiz.QuizError as exc:
                blocks.append(render.note(f"专项练出不了题：{exc}"
                                          f"改做本章章末测或错题回炉，别空着这一段。", "warn"))
            else:
                _paper_blocks(blocks, paper, curriculum, with_answers=False)
        elif kind == "mixed_quiz":
            ids = t.get("questions") or []
            if t.get("status") == "empty" or not ids:
                blocks.append(render.note(t.get("note") or "今日混合测无题可做", "warn"))
            else:
                try:
                    paper = quiz.build_from_ids(curriculum, ids, kind="mixed")
                except quiz.QuizError as exc:
                    # 计划里的题号可能因为换机/清库而失效。这张纸是要打印的，
                    # 不能因为一道题找不到就把整份日课单丢掉。
                    blocks.append(render.note(
                        f"题号失效，今日混合测无题可做：{exc}。"
                        f"这道练习跳过即可，不影响其他任务；想现在补练，"
                        f"在技能里发起一次跨章混合测（cli.py quiz --mixed）。", "warn"))
                else:
                    blocks.append(render.h2(f"跨章混合测（{paper['size']} 题）"))
                    if paper["meta"].get("missing_ids"):
                        blocks.append(render.note(
                            f"其中 {len(paper['meta']['missing_ids'])} 个题号已不在题库，"
                            f"本单只排出其余 {paper['size']} 题。", "warn"))
                    _paper_blocks(blocks, paper, curriculum, with_answers=False)
        elif kind == "weak_restudy":
            for row in t.get("chapters", []):
                ch = curriculum.chapters.get(row.get("chapter", ""))
                if not ch:
                    continue
                blocks.append(render.h2(f"{ch.title}（近期正确率 {row.get('accuracy','?')}）"))
                if ch.summary:
                    blocks.append(render.p(ch.summary))
                _kp_blocks(blocks, ch.knowledge_points[:6])
        elif kind == "sprint_notes":
            chs = _chapters(curriculum, sprint_subjects)
            tried = {r["key"] for r in progress.accuracy_by(curriculum, progress.load(), "chapter")}
            # 做过题的章排在前面：考前回炉先补短板，而不是从第一章从头念起
            chs = sorted(chs, key=lambda c: (c.id not in tried, c.subject, c.number))
            _cram_blocks(blocks, chs, max_rows=CRAM_DAY_ROWS, disclaim=False)
    return _out(name or f"day-{day['date']}",
                render.doc(f"日课单　{day['date']}", blocks, {"subtitle": day.get("phase", "")}), fmt)


def cram_cards(curriculum, subjects=None, chapters=None, fmt="docx", name=None) -> str:
    """速记卡：数值、公式、口诀三段，考前反复刷这一份。"""
    blocks = []
    _cram_blocks(blocks, _chapters(curriculum, subjects, chapters))
    return _out(name or "cram-cards", render.doc("基金从业考试·速记卡", blocks), fmt)


def plan_overview(plan, curriculum=None, fmt="docx", name=None) -> str:
    """计划总表：逐日任务一页看全。

    逐日行一律用 .get：手写或导入的计划经常缺 date/phase/tasks，一处 KeyError
    会让整份总表出不来。传 curriculum 时任务名回落到章节名，纸面上不再是光秃秃
    一个 "study"。
    """
    w = plan.get("window", {})
    cap = plan.get("capacity", {})
    blocks = [render.kv([("开始", w.get("start", "")), ("考试", w.get("exam", "")),
                         ("学习日", f"{w.get('study_days', 0)} 天"),
                         ("每日投入", f"{cap.get('daily_minutes', 0)} 分钟"),
                         ("时间是否够", "够走完全部三轮" if plan.get("feasible") else "不足，见下方警示")])]
    _disclaimer(blocks)
    for wr in plan.get("warnings", []):
        if not isinstance(wr, dict):
            blocks.append(render.note(str(wr), "warn"))
            continue
        blocks.append(render.note(wr.get("message") or "（这条警示没写文案）",
                                  wr.get("level") or "warn"))
    if plan.get("checkpoints"):
        blocks.append(render.h2("里程碑"))
        blocks.append(render.bullets([(c.get("rule") or str(c)) if isinstance(c, dict) else str(c)
                                      for c in plan["checkpoints"]]))
    blocks.append(render.h2("逐日安排"))
    rows = []

    def label(t):
        if curriculum is not None:
            return _task_label(curriculum, t)
        return t.get("title") or t.get("note") or t.get("type", "")

    for d in plan.get("days") or []:
        rows.append([d.get("date", ""), d.get("weekday", ""), d.get("phase", ""),
                     str(d.get("minutes", 0)),
                     "；".join(label(t)[:22] for t in (d.get("tasks") or [])
                               if t.get("type") != "rest")[:90]])
    if not rows:
        blocks.append(render.note("这份计划里没有逐日安排（days 为空），"
                                  "重新 `cli.py plan` 生成后再出总表。", "warn"))
    blocks.append(render.table(["日期", "周", "阶段", "分钟", "任务"], rows))
    return _out(name or "plan-overview", render.doc("备考计划总表", blocks), fmt)


def report_doc(curriculum, attempt, fmt="docx", name=None) -> str:
    """成绩单：分数、配速、分项正确率、薄弱考点与下一步。"""
    from . import grading
    card = grading.report_card(attempt, curriculum)
    blocks = [render.kv([("卷别", str(card.get("kind_label"))),
                         ("得分", f"{card.get('score')} / 100"),
                         ("答对", f"{card.get('correct')} / {card.get('total')}"),
                         ("空题", str(card.get("blank"))),
                         ("用时", f"{card.get('elapsed_minutes') or '?'} 分钟"),
                         ("判定", str(card.get("pass_label"))),
                         ("可比性", ("全卷卷面" if card.get("score_comparable", True)
                                    else "缩卷卷面，分数不与官方 100 题卷面比较"))])]
    for c in card.get("caveats", []):
        blocks.append(render.note(c, "verify"))
    # 成绩单是最容易被当成"官方水平测定"的一份：无真题、内容未经教材核对
    # 这两条都要写在脸上，不能只在碰巧有 caveat 时才出现。
    blocks.append(render.note(ANSWER_NOTE, "verify"))
    blocks.append(render.note(PASS_LINE_NOTE, "info"))
    if card.get("time_advice"):
        blocks.append(render.p("配速：" + card["time_advice"]))
    if card.get("next_action"):
        blocks.append(render.note("下一步：" + card["next_action"], "warn"))
    for dim, key in (("按题型", "by_type"), ("按章节", "by_chapter"), ("薄弱考点", "weak_points")):
        rows = card.get(key) or []
        if not rows:
            continue
        blocks.append(render.h2(dim))
        blocks.append(render.table(["项目", "答对/总数", "正确率"],
                                   [[r.get("label") or r.get("key"),
                                     f"{r.get('correct')}/{r.get('total')}",
                                     f"{round(r.get('accuracy', 0) * 100)}%"] for r in rows]))
    wrong = grading.wrong_items(attempt, curriculum)
    if wrong:
        blocks.append(render.h2("错题订正"))
        for w in wrong:
            blocks.append(render.h3(f"{w['question_id']}　{w.get('answered_display') or '未作答'}"
                                    f" → 正确 {''.join(w.get('correct_answer_display', []))}"))
            blocks.append(render.p(w.get("stem", "")))
            blocks.append(render.bullets([f"{k}．{v}" for k, v in sorted(w.get("options", {}).items())]))
            blocks.append(render.p("解析：" + (w.get("analysis") or "")))
    return _out(name or f"report-{attempt.get('id','')}",
                render.doc(f"成绩单　{card.get('kind_label','')}　{card.get('score')} 分", blocks), fmt)


def error_book(curriculum, subjects=None, fmt="docx", name=None,
               include_cleared=False, include_retired=False) -> str:
    """错题本：按章归并，含正确答案、解析与复习状态。

    两个开关只管自己那一个状态：include_cleared 放"已掌握"，include_retired 放
    "已停用"。以前 include_cleared 过滤的其实是 retired，调用方按字面传参会拿到
    相反的东西。被挡在门外的一律在开头说明数量，不许悄悄少几题。
    """
    from . import review
    rows = [e for e in review.all_entries()
            if not subjects or e.get("subject") in set(subjects)]
    out_cleared = [e for e in rows if e.get("status") == "cleared" and not include_cleared]
    out_retired = [e for e in rows if e.get("status") == "retired" and not include_retired]

    def keep(e):
        st = e.get("status")
        return not ((st == "cleared" and not include_cleared)
                    or (st == "retired" and not include_retired))

    entries = [e for e in rows if keep(e)]
    blocks = [render.p(f"共 {len(entries)} 题。间隔复习按 1/2/4/7/15/30 天推进，"
                       f"连对 3 次且走完最长间隔才标记为已掌握。")]
    if out_cleared or out_retired:
        blocks.append(render.note(
            f"另有 {len(out_cleared)} 题已掌握、{len(out_retired)} 题已停用，没有排进本子里。"
            f"已掌握的题想回炉就打开 include_cleared，停用的题打开 include_retired"
            f"（停用通常是题目本身有问题，放回来看也不解决）。", "info"))
    _disclaimer(blocks)

    s = review.summary(subjects)
    blocks.append(render.kv([("待复习", str(s.get("open", 0))),
                             ("今日到期", str(s.get("due_today", 0))),
                             ("已掌握", str(s.get("cleared", 0))),
                             ("反复错（≥3 次）", str(s.get("repeat_offenders", 0)))]))
    by_ch = {}
    for e in entries:
        by_ch.setdefault(e.get("chapter", ""), []).append(e)
    for cid in sorted(by_ch):
        ch = curriculum.chapters.get(cid)
        blocks.append(render.pagebreak())
        blocks.append(render.h1(f"{ch.title if ch else cid}（{len(by_ch[cid])} 题）"))
        for e in by_ch[cid]:
            q = curriculum.questions.get(e["question_id"])
            blocks.append(render.h3(f"{e['question_id']}　错 {e.get('wrong_count',1)} 次　"
                                    f"{review_status_label(e)}"))
            if not q:
                blocks.append(render.note("该题已不在当前题库（可能来自导入层或被删除）。", "warn"))
                continue
            blocks.append(render.p(q.stem))
            blocks.append(render.bullets([f"{k}．{v}" for k, v in sorted(q.options.items())]))
            blocks.append(render.p(f"正确答案：{''.join(q.answer)}　你的作答："
                                   f"{''.join(e.get('answered_display', []))}"))
            blocks.append(render.p("解析：" + q.analysis))
            if e.get("note"):
                blocks.append(render.p("我的批注：" + e["note"]))
    return _out(name or "error-book", render.doc("错题本", blocks), fmt)


def practice_paper(curriculum, kind="chapter", target=None, size=None, subjects=None,
                   with_answers=False, fmt="docx", name=None, seed=None) -> str:
    """练习卷：章末测 / 跨章混合 / 题型专项 / 全真模考，可选批改版。"""
    from . import quiz
    if kind == "chapter":
        paper = quiz.build_chapter_quiz(curriculum, target, size=size, seed=seed)
        head = f"{curriculum.chapters[target].title} 章末测"
    elif kind == "mock":
        paper = quiz.build_mock(curriculum, target, size=size, seed=seed)
        head = f"{curriculum.subjects().get(target, {}).get('name', target)} 全真模考"
    elif kind == "special":
        paper = quiz.build_special(curriculum, target or "calc", subjects=subjects,
                                   size=size or 20, seed=seed)
        head = f"{TYPE_LABEL.get(target, target)}专项练习"
    elif kind == "mixed":
        paper = quiz.build_mixed_quiz(curriculum, subjects=subjects, size=size or 20, seed=seed)
        head = "跨章混合练习"
    else:
        # 以前未知 kind 落到 else，被当成 mixed 悄悄出一张混合卷：
        # 用户要 mock 却拿到 20 题练习，还以为是题量配置坏了。
        raise ValueError(f"未知练习卷类型 {kind!r}，可选 chapter / mixed / special / mock")
    meta = paper.get("meta", {})
    rows = [("本卷题量", f"{paper['size']} 题"),
            ("建议时长", f"{meta.get('duration_minutes') or round(paper['size'] * 1.2)} 分钟"),
            ("生成时间", paper["created_at"])]
    official = int(meta.get("official_questions") or 0)
    if kind == "mock" and official:
        rows.insert(1, ("官方卷面", f"{official} 题"))
    blocks = [render.kv(rows)]
    blocks.append(render.note(ANSWER_NOTE, "verify"))
    blocks.append(render.note(PASS_LINE_NOTE, "info"))
    if kind == "mock" and official and paper["size"] < official:
        # 缺多少题必须写在封面上：只说"缩卷"而不说差距，用户仍会把它当成全套模考打分
        short = official - paper["size"]
        missing_chs = meta.get("chapters_without_bank") or []
        blocks.append(render.note(
            f"本卷缺 {short} 题（官方 {official} 题，实际 {paper['size']} 题）。"
            f"题库覆盖不足时按真实可得题量出卷，不做重复填充，所以这份缩卷模考的分数"
            f"只能当阶段性参考，不能当作官方 100 题卷的水平测定。"
            + (f"该科目暂无题目的章：{'、'.join(missing_chs)}。" if missing_chs else ""), "warn"))
    elif meta.get("note"):
        blocks.append(render.p(meta["note"]))
    _paper_blocks(blocks, paper, curriculum, with_answers=with_answers)
    suffix = "（含解析）" if with_answers else ""
    # 文件名也带后缀：用户把两份文件都丢进打印队列时，只有名字能防误打
    base = (name or f"paper-{kind}")
    return _out(base + suffix, render.doc(head + suffix, blocks), fmt)
