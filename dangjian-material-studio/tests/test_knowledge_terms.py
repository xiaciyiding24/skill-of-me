# -*- coding: utf-8 -*-
"""内置知识包与规范表述检查。

terms 这块是"防出事"的核心：既要把真的写错揪出来（语序、简称、过时表述），
更**不能把正确写法判成硬错误**——一旦误判，check_or_raise 会卡住整份材料的渲染。
"""
import pytest

from core import knowledge as K
from core import terms


# ---------------------------------------------------------------- 知识包


def test_every_knowledge_file_loads():
    for name, ok in K.available().items():
        assert ok, f"{name}.json 读不出来"
        assert K.load(name)


def test_missing_knowledge_file_returns_empty_and_records_it():
    got = K.load("不存在的知识包")
    assert got == {}
    assert "不存在的知识包" in K.missing()


def test_timeline_is_sorted_and_windowable():
    rows = K.timeline()
    assert rows and all(r.get("date") and r.get("title") for r in rows)
    assert [r["date"] for r in rows] == sorted(r["date"] for r in rows)
    window = K.timeline(start="1949-10-01", end="1978-12-31")
    assert window and all("1949-10-01" <= r["date"] <= "1978-12-31" for r in window)


def test_periods_are_four_named_stages():
    periods = K.load("timeline")["periods"]
    assert periods and all(p.get("name") and p.get("range") for p in periods)
    assert "1921" in periods[0]["range"], "第一个时期必须从建党起算"


def test_congress_lookup_by_number_and_abbr():
    a = K.congress(no=20)
    b = K.congress(abbr="二十大")
    assert a and b and a.get("name") == b.get("name")
    assert K.latest_congress().get("no") == max(c.get("no", 0) for c in K.congresses())


def test_spirit_lookup_is_fuzzy_but_bounded():
    assert K.spirit("建党精神") or K.spirit("伟大建党精神")
    assert K.party_building_spirit()
    assert not K.spirit("根本没有这个精神")


def test_regulations_search_finds_the_discipline_rule():
    hits = K.find_regulation("纪律处分条例")
    assert hits and any("纪律处分条例" in (h.get("name") or "") for h in hits)
    assert K.regulation_cats()


def test_calendar_nodes_are_valid_month_days():
    nodes = K.calendar_nodes()
    assert nodes and all(n.get("date") and n.get("name") for n in nodes)
    for n in nodes:
        mm, dd = n["date"].split("-")
        assert 1 <= int(mm) <= 12 and 1 <= int(dd) <= 31


def test_month_plan_has_structure_and_flags_lunar():
    plan = K.month_plan(2026, 7)
    assert {"year", "month", "anniversaries", "recurring", "focus"} <= set(plan)
    assert plan["anniversaries"], "7 月一定有建党纪念日"
    assert K.load("calendar").get("lunar"), "农历/浮动节日必须单独成表，不能硬编日期"


def test_video_columns_are_topic_scoped():
    all_cols = K.video_columns()
    assert all_cols and all(c.get("url") and c.get("name") for c in all_cols)
    assert K.video_link_patterns(), "没有链接形态就无法核验视频真伪"
    ds = K.video_columns(topic="党史")
    assert ds and len(ds) <= len(all_cols)


def test_verify_flags_point_at_a_concrete_entry():
    rows = K.check_verify()
    assert rows
    for row in rows:
        assert row["file"] and row["path"] and row["label"], "标了 verify 必须能定位到具体条目"


# ---------------------------------------------------------------- 规范表述


def test_canonical_text_is_reachable_by_short_name():
    assert "坚决维护" in terms.canonical_text("两个维护")
    assert terms.canonical("不存在的术语") is None


def test_wrong_order_is_an_error_and_is_auto_fixed():
    bad = "要增强政治意识、核心意识、大局意识、看齐意识。"
    rep = terms.check_text(bad)
    assert not rep["clean"] and {i["kind"] for i in rep["errors"]} & {"order", "wrong_form"}
    fixed, _ = terms.fix_text(bad)
    assert "政治意识、大局意识、核心意识、看齐意识" in fixed
    assert terms.check_text(fixed)["clean"], "修完必须过闸，否则材料发不出去"


def test_correct_order_passes():
    assert terms.check_text("增强政治意识、大局意识、核心意识、看齐意识")["clean"]


def test_outdated_four_comprehensives_is_still_caught():
    """遮罩不能把真错误一起遮掉：旧版"全面建成小康社会"必须还能查出来。"""
    rep = terms.check_text("全面建成小康社会、全面深化改革、全面依法治国、全面从严治党。")
    assert not rep["clean"] and rep["errors"][0]["good"]
    assert terms.check_text("全面建设社会主义现代化国家、全面深化改革、全面依法治国、全面从严治党。")["clean"]


def test_canonical_substring_is_never_a_hard_error():
    """正确写法不能被误判：这些句子都出自正式文本，一旦判错，整份材料渲染不出来。"""
    for ok in ("必须维护党中央权威和集中统一领导。",
               "坚决维护党中央权威和集中统一领导。",
               "全党坚定维护习近平同志党中央的核心、全党的核心地位。",
               "要坚持道路自信、理论自信、制度自信、文化自信。"):
        rep = terms.check_text(ok)
        assert rep["clean"], f"误判为硬错误：{ok} → {rep['errors']}"


def test_leader_short_title_is_fixed_not_mangled():
    fixed, fixes = terms.fix_text("习总书记在讲话中强调。")
    assert fixed == "习近平总书记在讲话中强调。" and fixes
    again, more = terms.fix_text(fixed)
    assert again == fixed and not more, "修复必须幂等，不能越改越长"


def test_partial_title_is_left_alone_but_org_name_is_report_only():
    """党委（党组）这类替换会把'党委书记'改坏，所以只报不改。"""
    text = "党委书记要履行第一责任人职责。"
    assert terms.fix_text(text)[0] == text
    assert any(i["id"] == "org_name" for i in terms.check_text(text)["issues"])


def test_unfixable_errors_block_output():
    with pytest.raises(terms.TermsViolation) as e:
        terms.check_or_raise("据统计，党员队伍不断壮大。")
    assert any(i["id"] == "data_source" for i in e.value.issues)
    assert terms.check_or_raise("全党团结一心。") == "全党团结一心。"


def test_check_or_raise_returns_a_plain_string():
    """返回值直接塞进 PPT/Word，回元组会把 repr 写进材料。"""
    out = terms.check_or_raise("习总书记强调全面从严治党。")
    assert isinstance(out, str) and "习近平总书" in out


def test_forbidden_list_is_plain_text_for_the_model():
    assert terms.forbidden() and all(isinstance(x, str) for x in terms.forbidden())
    assert terms.title_conventions()


def test_report_text_reads_like_a_checklist():
    assert "未发现规范表述问题" in terms.report_text("没问题的一段话。")
    assert "四个意识" in terms.report_text("要增强政治意识、核心意识、大局意识、看齐意识。")
