#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fund-exam-coach 的 MCP stdio 服务。

为什么要有这一层：技能在对话里被调用时，助手需要"交卷判分""今天学什么"这种
带状态的原子操作，而不是让用户自己去终端敲。CLI 已经有全部能力，这里只做协议
包装，绝不重复实现业务逻辑。

三条不能破的规矩：

1. **stdout 只能出协议帧。** 每个 `do_*()` 直接返回 dict，不经过打印；调用期间
   仍然把 stdout 临时改道到内存缓冲——万一某条路径里有人 print 了一句调试，
   那句话会被塞进结果的 `_stdout_capture` 而不是搅坏 JSON-RPC 帧。
   改道只发生在单次调用内，**不做导入期全局改道**（那样连 traceback 都看不见）。
2. **一行一帧**（换行分隔的 JSON-RPC 2.0），写完立刻 flush。
3. **错误也回帧**：业务失败用 `isError: true` + 人话说明，不抛异常把进程干掉。

启动：py -3.14 mcp_server.py（stdio）。调试用 `--inspect` 打印工具表到 stderr。
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cli                                            # noqa: E402
from core.model import ContentError                    # noqa: E402

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "fund-exam-coach"
SERVER_VERSION = cli.SKILL_VERSION


# ------------------------------------------------------------------ 工具表
# description 是给模型看的触发条件：写清"什么时候用这个"，不只是"这个干什么"。

def _t(name: str, desc: str, props: dict | None = None, required: list | None = None) -> dict:
    return {"name": name,
            "description": desc,
            "inputSchema": {"type": "object",
                            "properties": props or {},
                            "required": required or []}}


S = {"type": "string"}
I = {"type": "integer"}
B = {"type": "boolean"}

TOOLS = [
    _t("exam_intro",
       "首次使用或用户问'这个技能能干什么/要怎么开始'时调用。返回要先确认的四件事"
       "（岗位、起止日期、每天可投入时间、已有资格）、岗位清单、认定自查要问的事实，"
       "以及内置内容与题库的体量。不需要参数。",
       {"placeholder": S}),
    _t("exam_roles",
       "把用户的岗位自述翻译成该考哪几科。用户说了职业/岗位/日常工作内容时调用，"
       "传 text；不给 text 则返回全部岗位画像。",
       {"text": S}),
    _t("exam_eligibility_check",
       "按用户自述的事实判断能否免考/认定部分科目（学历、机构聘用、应知应会考核、"
       "从业年限、已过科目、管理规模等）。只出初判，结果自带'以协会审核为准'的警示。"
       "facts 用 exam_intro 列出的事实名做键。",
       {"facts": {"type": "object", "description": "如 {\"full_time_bachelor_or_above\": true}"}}),
    _t("exam_plan",
       "生成三阶段逐日学习计划与测试计划并写入状态目录。用户确定了岗位（或科目）、"
       "开始日期、考试日期、每天可学多少分钟之后调用。会覆盖已有 plan.json。",
       {"role": S, "subjects": {"type": "array", "items": S},
        "start": S, "exam": S, "minutes": I, "days_per_week": I,
        "mocks_per_subject": I, "quiz_min": I, "quiz_max": I, "notes": S},
       ["start"]),
    _t("exam_today",
       "用户问'今天学什么/今日任务'时调用。返回当天逐条任务与对应命令；"
       "传 fmt=docx 可同时拿到可打印日课单路径。休息日或计划外日期会返回最近的学习日。",
       {"date": S, "fmt": {"type": "string", "enum": ["docx", "md", "html", "none"]}}),
    _t("exam_days",
       "列出计划里的全部学习日（概览或某阶段）。用户要看整体节奏、还剩几天时调用。",
       {"phase": {"type": "string", "enum": ["一轮基础", "二轮强化", "三轮模考冲刺"]},
        "limit": I}),
    _t("exam_mark_studied",
       "用户说'某章学完了/看完了'时调用，记录学习日期并更新覆盖率。只记事实，不做评价。",
       {"chapter": S, "date": S}, ["chapter"]),
    _t("exam_quiz",
       "出一张章末测/跨章混合测/单考点专项卷（5-20 题）。用户学完一章要做题时调用。"
       "返回卷面文本与卷号；答案不在返回里，判分必须走 exam_submit。",
       {"chapter": S, "subjects": {"type": "array", "items": S}, "size": I,
        "kp": S, "ids": {"type": "array", "items": S}}),
    _t("exam_mock",
       "出全真模考卷（按官方卷面：单选题为主、100 题/120 分钟/60 分合格；"
       "题库不足时自动缩卷并说明差额）。一轮或二轮结束时用户要模考时调用。",
       {"subject": {"type": "string", "enum": ["S1", "S2", "S3"]}, "size": I},
       ["subject"]),
    _t("exam_drills",
       "出参数化计算训练卷（kind='drill'）：22 个训练器（复利/EAR/CAPM/夏普/久期凸性/"
       "VaR/申购份额/除权价等）按随机数出题，判分走 exam_submit 同一管线，"
       "但错题不入错题本；逐步解答在 exam_report 里看。用户要练计算、刷公式、"
       "'同一公式换数字再练'时调用；kind 给训练器 id（exam_drills_list 可列全部），"
       "不给就混合出卷。另可用 exam_drills_list 查训练器清单。",
       {"kind": S, "size": I, "subjects": {"type": "array", "items": S}}),
    _t("exam_drills_list",
       "列出全部参数化计算训练器（id、名称、练什么）并校验锚点。"
       "用户问'有哪些计算训练/公式专项'时调用。",
       {}),
    _t("exam_submit",
       "交卷判分。answers 按卷面序号作答，如 '1=B 2=AC'（也接受完整题号）。"
       "判分后自动：写作答记录、更新章节掌握度、把错题按 1/2/4/7/15/30 天入错题本。"
       "用户报答案时必须调用这个，不要自己算分。",
       {"attempt_id": S, "answers": S, "seconds": I}, ["attempt_id", "answers"]),
    _t("exam_report",
       "取某张卷的成绩单：得分、过线判定、用时与配速、按题型/章节的正确率、最弱考点、"
       "逐题错题订正（含解析）。fmt=docx 同时产出可打印成绩单。",
       {"attempt_id": S, "fmt": {"type": "string", "enum": ["docx", "md", "html", "none"]}},
       ["attempt_id"]),
    _t("exam_history", "列最近的作答记录（卷号、类型、日期、得分）。用户问'我考过几次/上回多少分'时调用。",
         {"limit": I}),
    _t("exam_errors",
       "读错题本：存量、待复习、今日到期、反复错的题，以及逐条错题。用户问"
       "'我错了哪些题'时调用。",
       {"subject": S, "limit": I}),
    _t("exam_review",
       "间隔复习调度。mode=due 看今天该复习哪些错题，mode=upcoming 看未来 14 天负荷，"
       "mode=retest 把待复习错题组成一张复习卷（出卷后仍用 exam_submit 判分）。",
       {"mode": {"type": "string", "enum": ["due", "upcoming", "retest"]},
        "subject": S, "limit": I, "size": I}),
    _t("exam_annotate",
       "给错题加一句错因批注（如'看漏了除权日'）、打错因标签（概念不清/审题失误/"
       "计算失误/考点混淆/记忆偏差/时间不够）或改状态（open/cleared/retired）。"
       "用户解释自己为什么错时调用，批注与标签会进错题本、看板与导出材料。",
       {"question_id": S, "note": S, "tag": S,
        "status": {"type": "string", "enum": ["open", "cleared", "retired"]}},
       ["question_id"]),
    _t("exam_status",
       "总体进度与可考性：章节/考点覆盖率、错题存量、模考均分、剩余天数、最薄弱章节、"
       "分数趋势。用户问'我准备得怎么样了'时调用。",
       {}),
    _t("exam_dashboard",
       "生成学习看板 PNG（分数趋势/各科模考均分/章节状态/错题构成/错因分布/"
       "未来 14 天复习负荷六面板）并返回数据摘要与文件路径。用户要可视化、"
       "'看看我的进度图'时调用。缺 matplotlib 时返回数据但注明画不了图。",
       {}),
    _t("exam_ics",
       "把学习计划、模考场次、错题复习到期日（和考试日）导出为手机日历可导入的 .ics。"
       "用户说'导到日历/加到手机日历/提醒我复习'时调用。需要已有计划（exam_plan）。",
       {"weeks": I, "out": S}),
    _t("exam_docs",
       "生成可打印学习材料并返回文件路径。kind=handbook 学习手册（按章讲解，可选单章）、"
       "cram 速记卡（数值/时限/公式/口诀）、plan 计划总览、day 日课单、"
       "paper 练习卷（--paper 决定 target 是章号/科目码/专项题型）、"
       "errorbook 错题本（include_cleared/include_retired 决定是否把已掌握、已停用的条目放回本子）、"
       "report 成绩单。fmt 默认 docx（Word，可直接打印）。",
       {"kind": {"type": "string",
                 "enum": ["handbook", "cram", "plan", "day", "paper", "errorbook", "report"]},
        "target": S,
        "paper": {"type": "string", "enum": ["chapter", "mixed", "special", "mock"]},
        "subjects": {"type": "array", "items": S}, "size": I, "with_answers": B,
        "date": S, "attempt_id": S,
        "include_cleared": B, "include_retired": B,
        "fmt": {"type": "string", "enum": ["docx", "md", "html"]}},
       ["kind"]),
    _t("exam_kb_export",
       "把知识点、章节结构与错题本导出成四家知识库可导入的目录：Obsidian（一考点一页、"
       "双链、图谱）、Dify（一章一文档，按 '## ' 分块）、ima（平铺 .md + 导入清单）、"
       "Anki（TSV 卡组：数值/公式/口诀/概念/错题五类卡）。"
       "用户要求'整理进知识库/做记忆卡'时调用；导出文件一律带 needs-verify 与"
       "'官方不公布真题'声明。",
       {"targets": {"type": "array", "items": {"type": "string",
                                               "enum": ["obsidian", "dify", "ima", "anki"]}},
        "subjects": {"type": "array", "items": S}}),
    _t("exam_kb_search",
       "在包内本地知识库（knowledge_base/，413 条官方考点的自撰讲解语料）里检索考点。"
       "用户问某个考点/概念/术语讲什么、在哪一章，或出题前要先取考点讲解时调用。"
       "返回编号、能力等级、摘要与该读的语料文件及锚点；拿到 uid 后用 exam_kb_read 取整条。",
       {"query": S, "subject": {"type": "string", "enum": ["S1", "S2", "S3"]},
        "chapter": S, "level": {"type": "string", "enum": ["掌握", "理解", "了解"]},
        "top": I},
       ["query"]),
    _t("exam_kb_read",
       "按官方考点编号读一条考点的完整讲解（大纲表述、讲解、要点、易错提醒、数值、公式、"
       "口诀、举例、配套练习）。编号形如 S2-15.1.a；编号不确定就先 exam_kb_search。",
       {"uid": S}, ["uid"]),
    _t("exam_content_check",
       "内容与题库体检：大纲版本、各科章/考点/题量、needs-verify 计数、结构问题。"
       "用户质疑题目数量或内容覆盖时调用，也用于自检。",
       {}),
    _t("exam_data_location",
       "报告状态目录、生成材料目录、用户导入题目/考点该放哪里（JSON 落盘位置）。"
       "用户问'文件在哪/我想自己加题'时调用。",
       {}),
]


# ------------------------------------------------------------------ 调用

def _norm_args(raw: dict) -> dict:
    """把 MCP arguments 里的数组转成 cli 期望的形状（cli 内部用逗号串）。"""
    out = dict(raw or {})
    if isinstance(out.get("subjects"), list):
        out["subjects"] = ",".join(str(x) for x in out["subjects"])
    if isinstance(out.get("targets"), list):
        out["targets"] = ",".join(str(x) for x in out["targets"])
    if isinstance(out.get("ids"), list):
        out["ids"] = ",".join(str(x) for x in out["ids"])
    if out.get("fmt") in ("none", "", None):
        out.pop("fmt", None)
    return out


def _call(tool: str, args: dict) -> dict:
    a = _norm_args(args)
    if tool == "exam_intro":
        return cli.do_intro()
    if tool == "exam_roles":
        return cli.do_roles(a.get("text"))
    if tool == "exam_eligibility_check":
        facts = a.get("facts")
        if isinstance(facts, str):
            facts = json.loads(facts)
        return cli.do_check(facts or {})
    if tool == "exam_plan":
        subs = [x.strip() for x in (a.get("subjects") or "").split(",") if x.strip()] or None
        opts = {"study_days_per_week": a.get("days_per_week", 6),
                "mocks_per_subject": a.get("mocks_per_subject", 2),
                "quiz_min": a.get("quiz_min", 5), "quiz_max": a.get("quiz_max", 20),
                "notes": a.get("notes", "")}
        return cli.do_plan(a.get("role"), subs, a.get("start"), a.get("exam"),
                           a.get("minutes", 90), opts)
    if tool == "exam_today":
        return cli.do_today(a.get("date"), a.get("fmt"))
    if tool == "exam_days":
        return cli.do_days(a.get("phase"), a.get("limit", 20))
    if tool == "exam_mark_studied":
        return cli.do_study(a["chapter"], a.get("date"))
    if tool == "exam_quiz":
        ids = a.get("ids")
        return cli.do_quiz(a.get("chapter"), a.get("size"), a.get("kp"), ids,
                           [x for x in (a.get("subjects") or "").split(",") if x] or None)
    if tool == "exam_mock":
        return cli.do_mock(a["subject"], a.get("size"))
    if tool == "exam_drills":
        return cli.do_drills(a.get("kind"), a.get("size", 10),
                             a.get("subjects"))          # 逗号串或 None，do_drills 自拆
    if tool == "exam_drills_list":
        return cli.do_drills(list_only=True)
    if tool == "exam_submit":
        return cli.do_submit(a["attempt_id"], a["answers"], a.get("seconds"))
    if tool == "exam_report":
        return cli.do_report(a["attempt_id"], a.get("fmt"))
    if tool == "exam_history":
        return cli.do_history(a.get("limit", 10))
    if tool == "exam_errors":
        return cli.do_errors(a.get("subject"), a.get("limit", 30))
    if tool == "exam_review":
        return cli.do_review(a.get("mode", "due"), a.get("subject"),
                             a.get("limit", 20), a.get("size"))
    if tool == "exam_annotate":
        return cli.do_annotate(a["question_id"], a.get("note"), a.get("status"),
                               a.get("tag"))
    if tool == "exam_status":
        return cli.do_status()
    if tool == "exam_dashboard":
        return cli.do_dashboard()
    if tool == "exam_ics":
        return cli.do_ics(weeks=a.get("weeks", 26), out=a.get("out"))
    if tool == "exam_docs":
        subs = [x for x in (a.get("subjects") or "").split(",") if x] or None
        return cli.do_docs(a["kind"], target=a.get("target"), subjects=subs,
                           fmt=a.get("fmt", "docx"), size=a.get("size"),
                           with_answers=bool(a.get("with_answers")),
                           date_=a.get("date"), attempt_id=a.get("attempt_id"),
                           paper=a.get("paper", "chapter"),
                           include_cleared=bool(a.get("include_cleared")),
                           include_retired=bool(a.get("include_retired")))
    if tool == "exam_kb_export":
        targets = tuple(x for x in (a.get("targets") or "obsidian,dify,ima").split(",") if x)
        subs = [x for x in (a.get("subjects") or "").split(",") if x] or None
        return cli.do_kb(targets, subs)
    if tool == "exam_kb_search":
        return cli.do_kb_search(a["query"], subject=a.get("subject"),
                                chapter=a.get("chapter"), level=a.get("level"),
                                top=a.get("top", 8))
    if tool == "exam_kb_read":
        return cli.do_kb_read(a["uid"])
    if tool == "exam_content_check":
        return cli.do_content()
    if tool == "exam_data_location":
        return cli.do_where()
    raise KeyError(f"未知工具 {tool}")


def _text(r: dict) -> str:
    body = "\n".join(str(l) for l in (r.get("lines") or []))
    head = r.get("summary", "")
    return f"{head}\n{body}".strip() if body else head


def handle_request(msg: dict) -> dict | None:
    """一条 JSON-RPC 请求 → 一条响应（通知返回 None，不回帧）。"""
    method = msg.get("method")
    mid = msg.get("id")
    params = msg.get("params") or {}

    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": params.get("protocolVersion") or PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION}}}
    if method in ("notifications/initialized", "initialized"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = params.get("name")
        if not any(t["name"] == name for t in TOOLS):
            return {"jsonrpc": "2.0", "id": mid, "error": {
                "code": -32602, "message": f"未知工具 {name!r}"}}
        sink = io.StringIO()
        try:
            with contextlib.redirect_stdout(sink):
                r = _call(name, params.get("arguments") or {})
        except ContentError as exc:
            r = {"ok": False, "summary": f"内容装载失败：{exc}", "lines": [], "data": None}
        except KeyError as exc:
            r = {"ok": False, "summary": f"缺参数：{exc}", "lines": [], "data": None}
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            r = {"ok": False, "summary": f"参数不对：{type(exc).__name__}: {exc}",
                 "lines": [], "data": None}
        except Exception as exc:                                   # noqa: BLE001
            r = {"ok": False, "summary": f"未预期错误：{type(exc).__name__}: {exc}",
                 "lines": [], "data": None}
        captured = sink.getvalue().strip()
        if captured:
            # 有人往 stdout 印了东西：救回协议帧，把那句话挪到结果里，别让请求静默丢字段
            r.setdefault("data", {})
            if isinstance(r.get("data"), dict):
                r["data"]["_stdout_capture"] = captured
        payload = {"ok": bool(r.get("ok")), "summary": r.get("summary", ""),
                   "lines": r.get("lines") or [], "data": r.get("data"),
                   "skill_version": SERVER_VERSION}
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "content": [{"type": "text", "text": _text(r)}],
            "structuredContent": payload,
            "isError": not bool(r.get("ok"))}}
    if mid is None:                                   # 未知通知：不回帧
        return None
    return {"jsonrpc": "2.0", "id": mid, "error": {
        "code": -32601, "message": f"不支持的方法 {method!r}"}}


def serve() -> int:
    """行分隔 JSON-RPC over stdio。stdout 只写响应，诊断一律走 stderr。"""
    log = lambda s: print(f"[fund-exam-coach] {s}", file=sys.stderr, flush=True)   # noqa: E731
    log(f"MCP stdio 已启动，{len(TOOLS)} 个工具，v{SERVER_VERSION}")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {
                "code": -32700, "message": f"不是合法 JSON：{exc}"}}) + "\n")
            sys.stdout.flush()
            continue
        batch = msg if isinstance(msg, list) else [msg]
        for one in batch:
            if not isinstance(one, dict):
                continue
            try:
                resp = handle_request(one)
            except Exception as exc:                              # noqa: BLE001
                resp = {"jsonrpc": "2.0", "id": one.get("id"), "error": {
                    "code": -32603, "message": f"服务内部错误 {type(exc).__name__}: {exc}"}}
            if resp is not None:
                sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                sys.stdout.flush()
    log("stdin 结束，退出")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="fund-exam-coach MCP stdio server")
    ap.add_argument("--inspect", action="store_true", help="把工具表打到 stderr 后退出")
    ns = ap.parse_args(argv)
    if ns.inspect:
        for t in TOOLS:
            print(f"{t['name']:<22} {t['description'][:60]}", file=sys.stderr)
        print(f"共 {len(TOOLS)} 个工具 / v{SERVER_VERSION}", file=sys.stderr)
        return 0
    return serve()


if __name__ == "__main__":
    sys.exit(main())
