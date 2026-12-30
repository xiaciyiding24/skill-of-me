# -*- coding: utf-8 -*-
"""党课讲稿/宣讲提纲/评论员文章（generators/essay.py）与学习笔记（generators/notes.py）
的边界与红线补充用例。

test_writers.py 里已有的 8 条和 test_cli_mcp.py 的离线冒烟锁的是"正常路径跑得通"；
这一份专门锁"出错时不许糊过去"：字数分配塌成 0 字一节、知识包年份没带出来、
占位符没删就出门、文体写错被静默替换、Word 引擎缺失时抛栈、摘录出处被编造。
这些失败在用户手上才会暴露，所以每条都写成"少了这个就会返工"的样子。

零网络：事实全部来自 knowledge/*.json 与 tests/support.py 的本地素材；
落盘只进 DANGJIAN_DATA_DIR（conftest 已经把它指到临时目录）。
"""
import re
import sys
from pathlib import Path

import pytest

import cli
from core import knowledge as K
from core import store, terms, util
from generators import docx_build, essay, notes
from support import article

# essay.py 的默认篇幅（build_essay 签名 length=1500，且 length 为 0/None 时按 1500 兜底）。
DEFAULT_LENGTH = 1500

_PLACEHOLDER_MARKS = ("未找到原文", "未摘到任何原文", "TODO", "待补充占位", "{{", "未知来源")


def _bad_heading_lines(md):
    """行首之外的 # 是 Markdown 残骸：docx 转换器只认行首标题，句中的 # 会原样印进 Word。"""
    return [l for l in md.split("\n") if "#" in l and not l.startswith("#")]


def _body_texts(e):
    """产物里"会被人读到的正文句子"：摘记、引文、概念解释、体会、gap。"""
    out = []
    for s in e["sections"]:
        out += [q["text"] for q in s["quotes"]]
        if s.get("lead_quote"):
            out.append(s["lead_quote"]["text"])
    return out


# ------------------------------------------------------------------ 1. 字数分配


def test_split_length_targets_add_up_to_the_requested_total():
    """各节 target_words 之和必须等于用户要的篇幅（±每节 int 截断的 1 字）。

    防的真实失败：写按 ratio 分配时把"约"字当成可以随便偏——1500 字的党课讲稿
    配出 1200 字目标，讲的人照着准备，上台十分钟就讲完了，交付当天才发现字数不足。
    """
    targets = essay._split_length("党课讲稿", 1500)
    assert targets == [180, 450, 480, 270, 120], targets
    assert sum(targets) == 1500, "党课讲稿的 ratio 已归一（合计 1.0），1500 字应一分不差"

    for kind in essay.available_kinds():
        n = len(essay.KINDS[kind]["sections"])
        got = essay._split_length(kind, 2000)
        assert sum(got) <= 2000, f"{kind}：目标字数不能凭空超出用户给的 2000"
        assert sum(got) >= 2000 - n, (f"{kind}：每节 int() 截断最多丢 1 字，"
                                      f"合计不该比 2000 少 {2000 - sum(got)} 字")


def test_split_length_clamps_each_section_to_at_least_40_words():
    """篇幅再小也不出现 0 字小节。

    防的真实失败：length=100 时按 0.12 算出开头只有 12 字、收尾 8 字，
    渲染出来是"目标字数：约 0 字"的空壳小节，看着像生成坏了。
    """
    for kind in essay.available_kinds():
        for length in (300, 100, 50):
            got = essay._split_length(kind, length)
            assert 0 not in got, f"{kind} length={length} 出现了 0 字小节：{got}"
            assert min(got) >= 40, f"{kind} length={length}：每节下限是 40 字，实得 {got}"
            # 上限来自"下限钳制"：小篇幅时每节最多被抬到 40，所以总额外超出有界
            assert sum(got) <= length + 39 * len(got), f"{kind} length={length}：{got}"

    assert essay._split_length("党课讲稿", 100) == [40, 40, 40, 40, 40]


@pytest.mark.parametrize("length", [0, None, ""])
def test_build_essay_falls_back_to_default_length_for_empty_length(length):
    """length 给空值（0 / None / ""）时回落到源码默认 1500，而不是 0 字骨架。

    防的真实失败：调用方从表单取字数，空字符串进来 → int("") 直接抛，
    或者 0 传下去配出五个 0 字小节，用户拿到一份"看起来生成完了"的空壳。
    """
    e = essay.build_essay("党纪学习教育", length=length)
    assert e["length"] == DEFAULT_LENGTH, e["length"]
    assert sum(s["target_words"] for s in e["sections"]) == DEFAULT_LENGTH


def test_build_essay_falls_back_to_default_length_for_negative_length():
    """负数字数是脏输入，应当和空值一样回落到默认篇幅。"""
    assert essay.build_essay("党纪学习教育", length=-500)["length"] == DEFAULT_LENGTH


def test_build_essay_still_gives_usable_word_targets_for_negative_length():
    """脏字数不能留下半份骨架：抬头写的篇幅目标和小节目标之和必须对上。

    之前是"抬头 -500 字 + 五节各 40 字"，两个数字互相打脸，作者照着写一定跑题。
    """
    e = essay.build_essay("党纪学习教育", length=-500)
    targets = [s["target_words"] for s in e["sections"]]
    assert all(t >= 40 for t in targets), targets
    assert sum(targets) == e["length"] == DEFAULT_LENGTH, (targets, e["length"])


# ------------------------------------------------------------------ 2. 事实核对表


def test_facts_carry_the_congress_name_and_a_dated_timeline_entry():
    """主题写"二十大"时，党代会全称和带日期的条目都要进表。

    防的真实失败：正文要写"党的二十大"，表里只有一句没有年份的名称，
    写作者顺手凭印象补了个开会年份——这正是本模块开头声明要防的那类硬伤。
    """
    facts = essay._facts("二十大")
    names = {f["value"] for f in facts if f["claim"] == "党代会"}
    assert any("中国共产党第二十次全国代表大会" in v for v in names), names
    # 年份目前只能由 timeline.json 的条目带出来（date 字段）
    dated = {f["value"] for f in facts if f["claim"] == "党史事件"}
    assert any(v.startswith("2022-10-16") for v in dated), dated


def test_generic_topics_do_not_flood_the_fact_table_with_every_congress():
    """"党的/中国"是 20 届党代会全称的公共子串：用它去扫名字，核对表里会塞进 18 条党代会，
    素材原文被 rows 截断整批挤掉。只认主题点名的届次。"""
    rows = [f for f in essay._facts("学习贯彻党的二十大会议精神") if f["claim"] == "党代会"]
    assert [f["value"] for f in rows] == [
        "中国共产党第二十次全国代表大会（2022-10-16召开）"], rows
    assert not [f for f in essay._facts("中国共产党历史") if f["claim"] == "党代会"]


def test_congress_fact_value_includes_the_year():
    """党代会那行的可用表述必须自带年份，否则核对表就是在催作者猜。"""
    facts = [f for f in essay._facts("二十大") if f["claim"] == "党代会"
             and "第二十次" in f["value"]]
    assert facts
    assert "2022" in facts[0]["value"], facts[0]["value"]


def test_calendar_anniversary_string_follows_the_given_year_not_the_clock(monkeypatch):
    """周年串按显式年份算：把 today_cn 钉死后断言，换机器换日期结果不变。

    防的真实失败：'五四运动 107 周年'这类串如果只在一台机器上测过，
    跨年后全都错——而周年数写错是党建材料里最常见的公开事故。
    """
    def pin(year):
        stamp = f"{year}-01-01"
        monkeypatch.setattr(essay, "today_cn", lambda: stamp)
        # 周年数在 knowledge.anniversary 里算，它用的是 core.knowledge 自己的 today_cn
        monkeypatch.setattr(K, "today_cn", lambda: stamp)

    pin(2049)
    got = [f["value"] for f in essay._facts("五四青年节") if f["claim"] == "日历节点"]
    assert got == ["五四青年节（1919年事件，2049年是130周年）"], got

    pin(2026)
    got = [f["value"] for f in essay._facts("五四青年节") if f["claim"] == "日历节点"]
    assert got == ["五四青年节（1919年事件，2026年是107周年）"], got


def test_calendar_node_without_event_year_gets_no_anniversary(monkeypatch):
    """只有 established_year（纪念日设立年份）的节点不许被写成"事件周年"。

    防的真实失败：calendar.json 明写"不许从描述文字里抠年份"，
    把 2015 年设立的全民国家安全教育日算成"11周年"，是把制度史当战史写。
    """
    monkeypatch.setattr(essay, "today_cn", lambda: "2049-01-01")
    monkeypatch.setattr(K, "today_cn", lambda: "2049-01-01")
    node = [n for n in K.calendar_nodes("fixed") if n["name"] == "全民国家安全教育日"][0]
    assert "event_year" not in node and node.get("established_year") == 2015, node
    got = [f["value"] for f in essay._facts("全民国家安全教育日")
           if f["claim"] == "日历节点" and "全民国家安全教育日" in f["value"]]
    assert got == ["全民国家安全教育日"], got
    assert not any("周年" in v for v in got), got


def test_facts_include_library_items_and_dedupe_by_value(seeded):
    """素材库里的原文标题要进核对表（带出处 URL），同一表述只留一条。

    防的真实失败：同一篇稿子被两个站点转载，表里出现两行一模一样的"可用表述"，
    作者以为有两个来源可以互相印证，其实是一条。
    """
    lib = [f for f in essay._facts("党纪学习教育") if f["claim"] == "素材原文"]
    assert {f["value"] for f in lib} <= {r["title"] for r in seeded}
    assert any(f["value"] == "高质量开展党纪学习教育" for f in lib), lib

    dup = [article(title="同一篇标题", url="http://www.qstheory.cn/a/1.htm"),
           article(title="同一篇标题", url="http://www.qstheory.cn/a/2.htm")]
    store.reset_cache()
    store.save_items(dup)
    store.rebuild_index()
    same = [f for f in essay._facts("同一篇标题") if f["value"] == "同一篇标题"]
    assert len(same) == 1, f"同 value 必须去重，实得 {len(same)} 条：{same}"


def test_verify_flagged_facts_go_to_gaps_not_into_the_body_as_safe(seeded):
    """带 verify 标记的事实必须被写进 gaps 要求回查，且在表里标"⚠ 是"。

    防的真实失败：知识包自己声明"引用前必须核对"的条目，被当成定论直接印进讲稿。
    """
    e = essay.build_essay("党纪学习教育", kind="党课讲稿", length=800)
    pending = [f for f in e["facts"] if f["verify"]]
    assert pending, "congresses/timeline 里带 verify=true 的条目应当出现在核对表里"
    gap = [g for g in e["gaps"] if "待核实" in g]
    assert len(gap) == 1, e["gaps"]
    assert str(len(pending)) in gap[0], (len(pending), gap[0])
    assert "回查" in gap[0], gap[0]

    md = essay.to_markdown(e)
    row = [l for l in md.split("\n") if l.startswith("|") and "⚠ 是" in l]
    assert len(row) == len(pending), "核对表里每一条待核实事实都要有 ⚠ 标记行"


# ------------------------------------------------------------------ 3. 不代写红线


def test_reflection_kind_keeps_a_must_write_it_yourself_gap(seeded):
    """"学习体会"这类文体必须留一条"正文请本人撰写"的 gap，且每节都挂本人撰写标记。

    防的真实失败：机器代写的体会在组织生活会上念出来，署的是使用者的名。
    """
    e = essay.build_essay("党纪学习教育", kind="学习体会")
    assert e["mode"] == "extractive-skeleton"
    assert any("本人撰写" in g and "不代写" in g for g in e["gaps"]), e["gaps"]
    md = essay.to_markdown(e)
    # 每节一个标记，抬头那句说明里还有一个，合计 = 节数 + 1
    assert md.count("【本人撰写】") == len(e["sections"]) + 1, md.count("【本人撰写】")
    assert "工具不代拟" in md


def test_check_blocks_draft_that_filled_the_body_but_left_the_placeholder_tail():
    """成稿里残留"据统计："这种没删干净的占位尾巴，strict 检查必须拦住。

    防的真实失败：作者把论述补完了却忘了删骨架里的空指向数据提示，
    "据统计："后面跟着自己的话，读起来像真有出处。
    """
    draft = ("针对本支部的纪律风险，我们要增强大局意识、政治意识、核心意识、看齐意识。"
             "据统计：党员人数大幅增长。\n【本人撰写】需要写清：责任人、时间。")
    with pytest.raises(terms.TermsViolation) as exc:
        essay.check(draft, strict=True)
    assert "data_source" in str(exc.value), str(exc.value)

    rep = essay.check(draft, strict=False)
    assert {"data_source"} <= {i["id"] for i in rep["issues"]["errors"]}, rep["issues"]["errors"]
    assert rep["report"], "非严格模式要把问题渲染成人能看懂的行号清单，否则作者找不到改哪"
    assert rep["words"] > 0
    assert any("顺序写错" in x for x in rep["forbidden_reminder"]), "红线提醒要随检查结果给到人"


# ------------------------------------------------------------------ 4. 署名与引注


def test_signature_and_date_appear_in_the_header(seeded):
    """author/org/date 落在抬头；不给 date 时按当天补，不许留空。

    防的真实失败：材料打印出来没有落款单位与日期，走流程时被退回重排。
    """
    e = essay.build_essay("党纪学习教育", kind="党课讲稿", length=800,
                          author="张三", org="机关第一党支部", date="2026-06-01",
                          audience="全体党员")
    md = essay.to_markdown(e)
    head = [l for l in md.split("\n") if l.startswith("> ") and "机关第一党支部" in l]
    assert len(head) == 1, md.split("\n")[:6]
    assert "张三" in head[0] and "2026-06-01" in head[0] and "全体党员" in head[0], head[0]

    before = util.today_cn()
    no_date = essay.build_essay("党纪学习教育", author="李四")
    assert before <= no_date["date"] <= util.today_cn(), "缺日期时按北京时间当天补齐"


def test_reference_list_appears_only_when_there_are_references(seeded):
    """参考资料一节与 references 一一对应：没有引证就不许凭空冒出一节。

    防的真实失败：正文一条引文都没有，文末却挂着"参考资料"，
    读者以为材料有出处，实际全凭作者发挥。
    """
    e = essay.build_essay("党纪学习教育", kind="党课讲稿", length=800)
    assert e["references"], "有素材时应当产出引注"
    md = essay.to_markdown(e)
    assert "## 参考资料" in md
    listed = [l for l in md.split("\n") if re.match(r"^\[\d+\] ", l)]
    assert [l.split("]")[0][1:] for l in listed] == [str(i) for i in
                                                range(1, len(e["references"]) + 1)], listed

    assert "## 参考资料" not in essay.to_markdown(dict(e, references=[])), \
        "references 为空时不许渲染出空的参考资料一节"


def test_ref_numbers_are_unique_across_sections_and_start_at_one(seeded):
    """引注编号全文唯一、从 1 起、按编号能找回被引文章。

    防的真实失败：每节各自从 [1] 开始编号，读者按文末 [1] 去查，
    查到的是另一篇文章——整份材料的引证可信度当场作废。
    """
    e = essay.build_essay("党纪学习教育", kind="党课讲稿", length=800)
    used = [q["ref"] for s in e["sections"] for q in s["quotes"]]
    used += [s["lead_quote"]["ref"] for s in e["sections"] if s["lead_quote"]]
    assert used, "用例依赖有引文的骨架，素材库为空时这条锁不住编号"
    assert min(used) == 1, f"编号必须从 1 起，实得 {sorted(set(used))}"
    assert set(used) <= set(range(1, len(e["references"]) + 1)), used
    for s in e["sections"]:
        for q in s["quotes"]:
            assert e["references"][q["ref"] - 1].startswith(q["title"]), \
                f"[{q['ref']}] 指回的不是《{q['title']}》"

    # 只给一篇素材时：多处引文都指向同一个编号，绝不出现第二个 [1]
    only = essay.build_essay("党纪学习教育", kind="党课讲稿", length=800,
                             item_ids=[seeded[0]["id"]])
    refs = {q["ref"] for s in only["sections"] for q in s["quotes"]}
    assert refs == {1} and len(only["references"]) == 1, (refs, only["references"])


def test_cli_rejects_unknown_kind_instead_of_silently_swapping_it():
    """CLI 收到不认识的文体必须报错，不许静默回落成"党课讲稿"。

    防的真实失败：用户要"微党课"，拿到一份党课讲稿还以为是同名产物，
    开会时才发现结构完全不对（库内 build_essay 就是静默回落的，只能靠入口拦）。
    """
    got = cli.run("essay", {"topic": "党纪学习教育", "kind": "不知道的种类", "no_render": True})
    assert got["ok"] is False, got
    assert "不知道的种类" in got["error"] and "党课讲稿" in got["error"], got["error"]
    assert store.list_records("essay") == [], "拦在入口就不该已经落一条台账"

    assert essay.build_essay("党纪学习教育", kind="不知道的种类")["kind"] == "党课讲稿", \
        "库层是静默回落的（这正是入口必须拦的原因）"

    ok = cli.run("essay", {"topic": "党纪学习教育", "kind": "评论员文章", "no_render": True})
    assert ok["ok"] and ok["kind"] == "评论员文章", ok


# ------------------------------------------------------------------ 5. essay 落盘


def test_render_markdown_lands_under_the_data_dir(seeded):
    """fmt=md 要真的写出文件，且路径落在 DANGJIAN_DATA_DIR 下（不进源码目录）。

    防的真实失败：产物写进技能包安装目录，技能一更新就被清掉；
    或者只返回一个路径字符串、文件其实没落盘。
    """
    e = essay.build_essay("党纪学习教育", kind="党课讲稿", length=800)
    got = essay.render(e, fmt="md", name="边界用例讲稿")
    path = Path(got["path"])
    assert path.is_file(), got
    assert path.resolve().is_relative_to(util.DATA_DIR.resolve()), got
    assert path.suffix == ".md"
    assert path.read_text(encoding="utf-8").startswith("# ")
    assert got["engine"] == "markdown" and got["words"] > 0 and got["stats"]
    assert set(got["gaps"]) <= set(e["gaps"]), "render 要把待补一起回传，别让作者只拿文件"


def test_render_docx_without_python_docx_falls_back_to_markdown_with_a_note(seeded, monkeypatch):
    """python-docx 不可用时 fmt=docx 不许抛，要回落 md 并明确说明原因。

    防的真实失败：离线机器上没装 python-docx，一句 ImportError 让整篇讲稿白写；
    更糟的是"静默给了 md 却不吭声"，用户以为拿到 Word。
    注意：单靠 sys.modules["docx"]=None 拦不住——HAS_DOCX 在导入期就定死了，
    所以两处一起钉，才是"这台机器没装 python-docx"的真实形态。
    """
    e = essay.build_essay("党纪学习教育", kind="党课讲稿", length=800)
    monkeypatch.setattr(docx_build, "HAS_DOCX", False)
    monkeypatch.setitem(sys.modules, "docx", None)
    got = essay.render(e, fmt="docx", name="边界用例docx回落")
    assert Path(got["path"]).is_file() and got["path"].endswith(".md"), got
    assert got["engine"] == "markdown"
    assert got["docx"]["ok"] is False and "python-docx" in got["docx"]["error"], got["docx"]


# ------------------------------------------------------------------ 6. notes 输入边界


def test_build_note_requires_a_topic_and_refuses_half_results():
    """topic 为空（含纯空白）时抛 ValueError，不返回一份半成品笔记。

    防的真实失败：没有主题也照样组出一份"看起来完整"的笔记，
    摘录来自随机命中，作者签了名才发现学的不是自己要学的东西。
    """
    for bad in ("", "   ", None):
        with pytest.raises(ValueError):
            notes.build_note(bad)


def test_source_text_excerpts_are_verbatim_and_labelled_as_user_supplied(seeded):
    """粘进来的原文必须逐句原样收录，出处标"使用者提供的原文"，不许挂到库内文章上。

    防的真实失败：把用户自己粘的话标成"求是网"，笔记里每句都有出处，
    但那出处是编的——被追问时作者根本拿不出链接。
    """
    src = ("村党支部要把党员聚在产业链上，一件一件把事办到群众心里去。\n"
           "产业兴旺、生态宜居、乡风文明都要有人盯着干，不能只写在纸上。")
    n = notes.build_note("党纪学习教育", source_text=src)
    mine = [x for x in n["excerpts"] if x["source"] == "使用者提供的原文"]
    assert len(mine) >= 2, n["excerpts"]
    for x in mine:
        assert x["text"] in util.norm_ws(src), f"摘录被改写了：{x['text']}"
        assert x["url"] == "" and x["id"] == "", f"用户粘的原文不许挂库内出处：{x}"
    lib_sources = {r["source_name"] for r in seeded}
    assert not ({x["source"] for x in mine} & lib_sources), "出处不能张冠李戴"


def test_user_reflections_empties_the_prompts_but_still_pass_the_terms_gate(seeded):
    """作者自己写了体会就不再留提示行，但每句都要过术语闸。

    防的真实失败：语序颠倒的"四个意识"从体会里原样出门（闸口只拦不改就是没闸），
    以及"据统计："这种空指向数据混进署名材料。
    """
    n = notes.build_note("党纪学习教育",
                         reflections=["要增强大局意识、政治意识、核心意识、看齐意识，"
                                      "把纪律挺在前面。"])
    assert n["prompts"] == [], "本人已经作答，提示行必须撤掉，否则成品里两套内容打架"
    md = notes.to_markdown(n)
    assert "政治意识、大局意识、核心意识、看齐意识" in md, "语序错必须被纠正掉，不许原样出门"
    assert "大局意识、政治意识" not in md, md

    bad = notes.build_note("党纪学习教育",
                           reflections=["据统计：党员人数大幅增长，我们要引以为戒。"])
    with pytest.raises(terms.TermsViolation):
        notes.to_markdown(bad)


@pytest.mark.parametrize("questions,actions,want", [
    (["这条纪律的边界到底在哪？"], [{"action": "每月一次纪律党课", "due": "2026-12",
                                   "check": "签到率100%"}],
     ["- 这条纪律的边界到底在哪？", "| 每月一次纪律党课 | 2026-12 | 签到率100% |"]),
    (["谁负责记录？"], ["把党费按月交清楚"], ["- 谁负责记录？", "| 把党费按月交清楚 |  |  |"]),
])
def test_questions_and_actions_accept_both_strings_and_dicts(seeded, questions, actions, want):
    """疑问/动作既收字符串也收字典：字典要给齐动作·时间·标准，字符串留空格子。

    防的真实失败：只支持字典时，用户传字符串就整条丢掉，笔记里"下一步打算"一节消失，
    检查时拿不出可核对的动作。
    """
    n = notes.build_note("党纪学习教育", questions=questions, actions=actions)
    md = notes.to_markdown(n)
    for line in want:
        assert line in md.split("\n"), [l for l in md.split("\n") if l.startswith(("-", "|"))]


def test_explicit_item_ids_use_only_the_given_items(seeded):
    """显式 item_ids 时只用指定素材，摘录与参考资料都不许混进别的文章。

    防的真实失败：指定了 A 篇却混进 B 篇的句子，笔记看起来素材丰富，
    实际作者根本没读过 B——被问到时答不上来。
    """
    wanted = seeded[1]
    n = notes.build_note("党纪学习教育", item_ids=[wanted["id"]])
    assert n["evidence_ids"] == [wanted["id"]], n["evidence_ids"]
    assert all(x["id"] == wanted["id"] for x in n["excerpts"] if x["id"]), n["excerpts"]
    assert len(n["references"]) == 1 and wanted["title"] in n["references"][0], n["references"]


def test_empty_library_note_says_the_material_has_to_be_collected():
    """库为空时 gaps 必须写清"要补采/粘原文"，而不是留一份空笔记。

    防的真实失败：一条摘录都没有，作者以为生成功能坏了，或者干脆自己编几句填上。
    """
    n = notes.build_note("乡村振兴中的党建")
    assert n["excerpts"] == [] and n["references"] == []
    assert any("先跑采集" in g and "source_text" in g for g in n["gaps"]), n["gaps"]
    assert "未摘到原文" in notes.to_markdown(n), "正文里也要有可见的空白提示"


# ------------------------------------------------------------------ 7. notes 关键概念


def test_concepts_build_the_regulation_sentence_from_adopted_by():
    """法规条目没有 note 时，用"类别｜发布日期｜通过会议"拼一句可用的说明。

    防的真实失败：概念栏只剩一个法规名（或者空着），作者只能凭印象补通过会议，
    而"党的十八届六中全会"这类届次正是最容易记错的。
    """
    cs = [c for c in notes._concepts("政治能力")
          if c["name"] == "关于新形势下党内政治生活的若干准则"]
    assert len(cs) == 1, [c["name"] for c in notes._concepts("政治能力")]
    assert cs[0]["text"] == "准则｜2016-10-27｜党的十八届六中全会通过", cs[0]
    assert cs[0]["kind"] == "党内法规"


def test_concepts_match_term_names_not_their_long_definitions():
    """规范术语只按术语名比对，正文里出现的字不能把无关条目捞进来。

    防的真实失败："四个意识"的定义里就有"政治意识"，
    主题写"政治能力培训"也把它捞进关键概念，笔记变成不相干的辞典摘抄。
    """
    cs = notes._concepts("政治能力")
    assert all(c["kind"] != "规范术语" for c in cs), [c["name"] for c in cs]
    assert "四个意识" not in {c["name"] for c in cs}
    assert "政治意识" in terms.canonical_text("四个意识"), "前提：这段字确实在定义里，只是不该被拿去匹配"


def test_concepts_drops_entries_without_an_explanation(monkeypatch):
    """没有解释文字的条目直接丢掉，不许生成一条只有名字的"概念"。

    防的真实失败：笔记里出现"- **某某条目**（规范术语）："后面空白，
    比少列一条更像一个坏掉的产物，作者会以为程序漏了内容而反复重跑。
    """
    real_load = K.load

    def fake_load(name):
        data = real_load(name)
        if name == "terms":
            data = dict(data, canonical=list(data["canonical"]) + [
                {"term": "空条目测试", "text": "", "note": "知识包没给释义"},
                {"term": "有释义测试", "text": "这是一句来自知识包的解释"},
            ])
        return data

    monkeypatch.setattr(K, "load", fake_load)
    cs = notes._concepts("空条目测试 有释义测试")
    names = [c["name"] for c in cs]
    assert "空条目测试" not in names, names
    assert "有释义测试" in names, names


def test_concepts_default_limit_is_six():
    """概念条数默认截到 6，别把笔记头版变成辞典。

    防的真实失败：主题写"支部工作条例"时知识包里二十多部法规全命中，
    关键列成一屏，真正的摘录被挤到第二页。
    """
    assert len(notes._concepts("支部工作条例")) == 6
    assert len(notes._concepts("支部工作条例", limit=20)) > 6


def test_verify_concept_produces_a_recheck_gap():
    """概念带 verify 标记时必须有"引用前回查原文"的 gap。

    防的真实失败：知识包自己声明待核实的法规日期，被当定论抄进笔记。
    """
    n = notes.build_note("党纪学习教育")
    assert any(c["verify"] for c in n["concepts"]), [c["name"] for c in n["concepts"]]
    assert any("待核实" in g and "回查原文" in g for g in n["gaps"]), n["gaps"]
    assert "⚠待核实" in notes.to_markdown(n), "概念行上也要有可见标记，不能只写在文末待补里"


# ------------------------------------------------------------------ 8. notes 落盘与台账


def test_note_render_writes_markdown_under_the_data_dir(seeded):
    """学习笔记 md 落在 DANGJIAN_DATA_DIR/outputs 下，内容就是 to_markdown 的全文。

    防的真实失败：render 返回了路径但文件为空/落在源码目录里，用户找不到成品。
    """
    n = notes.build_note("党纪学习教育", learner="张三", org="第一党小组")
    got = notes.render(n, fmt="md", name="边界用例笔记")
    path = Path(got["path"])
    assert got["engine"] == "markdown" and path.is_file(), got
    assert path.resolve().is_relative_to(util.DATA_DIR.resolve()), got
    assert path.read_text(encoding="utf-8") == notes.to_markdown(n)
    assert got["gaps"] == n["gaps"]


def test_note_docx_without_python_docx_falls_back_instead_of_crashing(seeded, monkeypatch):
    """没装 python-docx 时 fmt=docx 不许抛栈，要给出 md。

    防的真实失败：离线机器（技能包默认环境）上直接 ImportError，整篇笔记白写。
    """
    n = notes.build_note("党纪学习教育", learner="张三")
    monkeypatch.setitem(sys.modules, "docx", None)
    got = notes.render(n, fmt="docx", name="边界用例笔记docx")
    assert Path(got["path"]).is_file() and got["path"].endswith(".md"), got
    assert got["engine"] == "markdown"


def test_note_docx_fallback_says_why_word_is_missing(seeded, monkeypatch):
    """回落要说话：让使用者知道是缺 python-docx，而不是"功能坏了"。"""
    n = notes.build_note("党纪学习教育", learner="张三")
    monkeypatch.setitem(sys.modules, "docx", None)
    got = notes.render(n, fmt="docx", name="边界用例笔记说明")
    assert "python-docx" in got["note"], got


def test_note_round_trips_through_save_and_load(seeded):
    """笔记按 id 存进台账后必须原样读回，摘录一条不少。

    防的真实失败：save 只存了标题（或 payload 序列化时丢了嵌套结构），
    第二天接着写时摘录全没了，作者只能重学一遍原文。
    """
    n = notes.build_note("党纪学习教育", learner="张三", org="第一党小组",
                         questions=["这条纪律怎么界定？"],
                         actions=[{"action": "每月一次纪律党课", "due": "2026-12",
                                   "check": "签到率100%"}])
    rid, path = notes.save(n)
    assert Path(path).is_file() and Path(path).resolve().is_relative_to(util.DATA_DIR.resolve())
    back = notes.load(rid)
    assert back is not None and back["id"] == rid
    assert len(back["excerpts"]) == len(n["excerpts"]), "摘录不许在往返中丢失"
    assert back["concepts"] == n["concepts"] and back["references"] == n["references"]
    assert back["questions"] == n["questions"] and back["actions"] == n["actions"]
    assert back["gaps"] == n["gaps"]
    assert notes.to_markdown(back) == notes.to_markdown(n), "读回来的笔记要能渲染出同一份东西"

    assert notes.load("不存在的编号") is None, "读不到就返回 None，别回一份空笔记冒充成功"
    again, _ = notes.save(n, rid="固定编号")
    assert notes.load("固定编号")["id"] == "固定编号"


# ------------------------------------------------------------------ 9. 跨层契约


def test_artifacts_carry_no_markdown_debris_or_internal_placeholders(seeded):
    """讲稿与笔记的产物里不许出现未渲染的 Markdown 残骸，也不许漏出内部占位串。

    防的真实失败：转 Word 后正文里看见 `**`、`#`；或者内部兜底句
    （"未找到原文""未知来源"）跟着进成品，读的人一眼看出这是机器残渣。
    """
    e = essay.build_essay("党纪学习教育", kind="党课讲稿", length=800)
    n = notes.build_note("党纪学习教育", learner="张三",
                         reflections=["把纪律挺在前面，落到每一件事上。"])
    emd, nmd = essay.to_markdown(e), notes.to_markdown(n)

    assert emd.count("**") == 0, "讲稿骨架按约定不用行内加粗，出现 ** 就是上游没清干净"
    for label, md in (("essay", emd), ("notes", nmd)):
        assert _bad_heading_lines(md) == [], f"{label}：句中的 # 是未渲染的标题残骸"
        for mark in _PLACEHOLDER_MARKS:
            assert mark not in md, f"{label}：内部占位串 {mark!r} 漏进了成品"

    for text in _body_texts(e) + [c["text"] for c in n["concepts"]] + n["reflections"]:
        assert "**" not in text and "\n#" not in f"\n{text}", f"摘录自带标记：{text[:40]}"


def test_every_quote_in_the_artifacts_has_a_traceable_source(seeded):
    """凡是引文都要能回访：要么带素材库里的真实 URL，要么写明"内置知识包"。

    防的真实失败：URL 由模型顺手编一个（看着能点，其实 404），
    或者出处一栏空着，作者被追问时拿不出任何东西。
    """
    lib_urls = {r["url"] for r in seeded}
    e = essay.build_essay("党纪学习教育", kind="党课讲稿", length=800)
    for s in e["sections"]:
        for q in s["quotes"]:
            assert q["url"] in lib_urls, f"引文 URL 不在素材库里，可能是编的：{q}"
        if s["lead_quote"]:
            assert s["lead_quote"]["cite"], "引文行必须带 cite（标题｜出处｜日期｜URL）"
    for ref in e["references"]:
        assert "http" in ref or "内置知识包" in ref, ref

    for f in e["facts"]:
        assert f["url"] == "" or f["url"] in lib_urls, f
        assert f["source"], f"事实条目没有出处就进不了正文：{f['claim']}"

    n = notes.build_note("党纪学习教育")
    for x in n["excerpts"]:
        assert x["url"] in lib_urls or x["source"] == "使用者提供的原文", x
    for ref in n["references"]:
        assert "http" in ref or "内置知识包" in ref, ref
