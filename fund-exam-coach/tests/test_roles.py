# -*- coding: utf-8 -*-
"""岗位路由 + 报考认定自查 + 画像日期规范化。

技能的第一条价值链是"先确认这个人该考哪几科"：科目组合考错了等于白学几十小时。
所以这里的重点是三件事：
1. 用户自述（"我在银行卖基金"）能路由到正确岗位，且首位命中可解释；
2. 岗位→科目组合与 config 一致（私募股权只考 S1+S3），结论必须要求用户确认；
3. 认定/免考自查只按自述推断：一律 self_declared=True，且写明以协会审核为准。
"""
from __future__ import annotations

import pytest

from core import roles

SUBJECTS = ("S1", "S2", "S3")
ROLE_CONFIDENCE_LEVELS = ("verified", "needs-verify")      # 岗位/规则层的口径，区别于内容层
R1_FACTS = {"full_time_bachelor_or_above": True, "institution_employment_offer": True,
            "passed_basic_knowledge_assessment": True}
R3_FACTS = {"passed_S1": True, "other_qualifications": ["法律职业资格", "注册会计师"]}


# ---------------------------------------------------------------- 岗位目录


def test_role_catalogue_is_readable_and_all_include_subject_one(cur):
    rs = roles.roles(cur)
    assert len(rs) >= 8
    assert len({r["code"] for r in rs}) == len(rs), "岗位代码重复"
    for r in rs:
        assert set(r["subjects"]) <= set(SUBJECTS), r["code"]
        assert r["subjects"] and r["subjects"][0] == "S1", f"{r['code']} 漏了科目一"
        assert r.get("keywords"), f"{r['code']} 没有关键词，自述无法路由"
    assert roles.get_role(cur, "pm_equity") is not None
    assert roles.get_role(cur, "no_such_role") is None


# ---------------------------------------------------------------- 自述命中


def test_bank_relationship_manager_routes_to_public_sales_first(cur):
    hits = roles.match_role(cur, "我在银行做理财经理，主要卖公募基金和代销")
    assert hits, "自述没能命中任何岗位"
    assert hits[0]["code"] == "sales_public"
    assert hits[0]["subjects"] == ["S1", "S2"]
    assert hits[0]["matched"], "命中必须给出理由（关键词）"
    assert set(hits[0]["matched"]) & {"理财经理", "银行", "代销"}


def test_equity_post_investment_management_hits_pm_equity(cur):
    hits = roles.match_role(cur, "私募股权基金的投后管理和项目退出")
    codes = [h["code"] for h in hits]
    assert "pm_equity" in codes
    top = next(h for h in hits if h["code"] == "pm_equity")
    assert "投后管理" in top["matched"] or "私募股权" in top["matched"]
    assert top["subjects"] == ["S1", "S3"]


def test_more_specific_self_report_ranks_above_generic(cur):
    """多关键词命中排在前面：命中数就是排序依据。"""
    hits = roles.match_role(cur, "私募股权 创投 投后管理 退出")
    assert hits[0]["code"] == "pm_equity"
    scores = [len(h["matched"]) for h in hits]
    assert scores == sorted(scores, reverse=True)


@pytest.mark.parametrize("text", ["", "   ", "今天天气不错", "完全无关的一句话"])
def test_unmatched_self_report_returns_empty_candidates_not_crash(cur, text):
    assert roles.match_role(cur, text) == []


# ---------------------------------------------------------------- 岗位→科目


@pytest.mark.parametrize("code,expected", [
    ("sales_public", ["S1", "S2"]),
    ("invest_public", ["S1", "S2"]),
    ("pm_equity", ["S1", "S3"]),
    ("equity_service", ["S1", "S3"]),
    ("executive_equity", ["S1", "S3"]),
])
def test_role_subject_combination(cur, code, expected):
    sp = roles.subject_plan(cur, code)
    assert sp["ok"] is True
    assert sp["subjects"] == expected


def test_subject_plan_gives_bank_capacity_and_focus_modules(cur):
    sp = roles.subject_plan(cur, "pm_equity")
    assert sp["focus_modules"], "岗位必须给出学习侧重"
    assert {d["code"] for d in sp["subject_detail"]} == {"S1", "S3"}
    for d in sp["subject_detail"]:
        assert d["chapters"] > 0 and d["questions"] > 0
        assert d["paper"]["total_questions"] == 100
    assert sp["role"]["code"] == "pm_equity"


def test_subject_plan_never_decides_alone(cur):
    """科目组合是给用户确认的，不是替他拍板的。"""
    sp = roles.subject_plan(cur, "sales_public")
    assert sp["confirm_required"] is True
    assert sp["basis"] and sp["why"]
    # 岗位层的 confidence 词表是 verified / needs-verify（内容层才是 textbook-aligned），
    # 见 config/exam_config.json 的 roles[].confidence，与 model.CONFIDENCE_LEVELS 不同源。
    assert sp["confidence"] in ROLE_CONFIDENCE_LEVELS, sp["confidence"]


def test_recognition_rules_are_marked_unverified(cur):
    """法规口径会变：认定规则一律 needs-verify，靠 basis 回指原文。"""
    for r in cur.config["recognition_rules"]:
        assert r.get("confidence") == "needs-verify", r["id"]
        assert r.get("basis"), f"{r['id']} 缺依据"


def test_unknown_role_returns_candidates_instead_of_raising(cur):
    bad = roles.subject_plan(cur, "not_a_role")
    assert bad["ok"] is False
    assert bad["error"] and "not_a_role" in bad["error"]
    codes = {c["code"] for c in bad["candidates"]}
    assert codes >= {"sales_public", "pm_equity"}


# ---------------------------------------------------------------- 认定自查


def test_rules_live_under_recognition_rules_key(cur):
    """键名是 recognition_rules（早期一版误写成 exemption_rules，导致认定永远查不到规则）。"""
    assert "recognition_rules" in cur.config
    rules = cur.config["recognition_rules"]
    assert rules, "认定规则集不能是空的"
    assert all(r.get("id") and r.get("when") and r.get("exempts") for r in rules)
    assert "exemption_rules" not in cur.config


def test_eligibility_questions_are_derived_from_the_rules(cur):
    qs = roles.eligibility_questions(cur)
    assert len(qs) >= 4
    facts = {q["fact"] for q in qs}
    assert {"full_time_bachelor_or_above", "passed_S1", "other_qualifications"} <= facts
    assert all(q.get("ask") for q in qs), "每个事实都要有可直接问用户的话术"


def test_exemption_check_evaluates_every_rule(cur):
    ex = roles.exemption_check(cur, dict(R1_FACTS, **R3_FACTS, relevant_years=12))
    assert ex["rules_evaluated"] == len(cur.config["recognition_rules"])
    assert len(ex["results"]) == ex["rules_evaluated"]


def test_satisfied_facts_grant_exemption(cur):
    ex = roles.exemption_check(cur, R1_FACTS)
    granted = ex["exemptions_claimed"]
    assert granted, "满足全部条件却没认定成功"
    assert {"rule", "exempts", "basis"} <= set(granted[0])
    assert [g["exempts"] for g in granted] == [["S1", "S2", "S3"]], "学历认定应豁免全部三科"


def test_exemption_results_are_always_self_declared(cur):
    for facts in (R1_FACTS, R3_FACTS, {}, {"full_time_bachelor_or_above": False},
                  dict(R1_FACTS, **R3_FACTS)):
        ex = roles.exemption_check(cur, facts)
        assert ex["facts"] == facts
        assert all(r["self_declared"] is True for r in ex["results"]), "认定结论必须标自述"


def test_missing_facts_do_not_grant_exemption(cur):
    assert roles.exemption_check(cur, {})["exemptions_claimed"] == []
    assert roles.exemption_check(cur, {"full_time_bachelor_or_above": False})["exemptions_claimed"] == []
    # 只满足"已通过科目一"而没有可认定的其他资格，不能豁免 S2/S3
    assert roles.exemption_check(cur, {"passed_S1": True})["exemptions_claimed"] == []
    # 学历认定差一条（未通过应知应会考核）就不成立
    partial = {"full_time_bachelor_or_above": True, "institution_employment_offer": True}
    assert roles.exemption_check(cur, partial)["exemptions_claimed"] == []


def test_qualification_rule_needs_both_branches(cur):
    """R3 是"已过科目一 + 持有可认定资格"两条都要满足。"""
    ex = roles.exemption_check(cur, R3_FACTS)
    got = ex["exemptions_claimed"]
    assert len(got) == 1 and got[0]["exempts"] == ["S2", "S3"]
    other = roles.exemption_check(cur, {"passed_S1": True,
                                        "other_qualifications": ["不存在的证书"]})
    assert other["exemptions_claimed"] == []


def test_years_threshold_is_numeric(cur):
    assert roles.exemption_check(cur, {"pm_equity_exec_candidate": True,
                                       "relevant_years": 12})["exemptions_claimed"]
    assert roles.exemption_check(cur, {"pm_equity_exec_candidate": True,
                                       "relevant_years": 3})["exemptions_claimed"] == []
    assert roles.exemption_check(cur, {"pm_equity_exec_candidate": True,
                                       "relevant_years": "12"})["exemptions_claimed"]


def test_evaluate_rule_reports_which_condition_failed(cur):
    rules = cur.config["recognition_rules"]
    r1 = next(r for r in rules if r["exempts"] == ["S1", "S2", "S3"])
    res = roles.evaluate_rule(r1, {"full_time_bachelor_or_above": True})
    assert res["satisfied"] is False
    assert res["reasons"], "要给出逐条判定理由"
    assert any("不满足" in x for x in res["reasons"])
    assert res["self_declared"] is True


def test_exemption_warning_defers_to_the_association(cur):
    """协会复核：本技能只做自述推断，不构成资格认定。"""
    ex = roles.exemption_check(cur, R1_FACTS)
    assert "协会" in ex["warning"]
    assert any(w in ex["warning"] for w in ("审核", "复核", "校验"))
    assert "不构成资格认定" in ex["warning"]


def test_unknown_operator_fails_closed(cur):
    res = roles.evaluate_rule({"id": "X", "name": "测试", "exempts": ["S1"],
                               "when": [{"fact": "a", "op": "regex", "value": ".*"}]},
                              {"a": True})
    assert res["satisfied"] is False and "未知" in res["reasons"][0]


# ---------------------------------------------------------------- 画像


def test_make_profile_normalizes_loose_date_spellings():
    for start, exam in [("2026/11/8", "2026年11月8日"), ("20261108", "2026-11-08")]:
        p = roles.make_profile("sales_public", ["S1", "S2"], start, exam, 60)
        assert p["start_date"] == "2026-11-08" and p["exam_date"] == "2026-11-08"


def test_make_profile_keeps_inputs_and_defaults():
    p = roles.make_profile("pm_equity", ["S1", "S3"], "2026-10-14", "2026-12-25", 90,
                           facts={"passed_S1": False}, notes="工作日 90 分钟")
    assert p["role"] == "pm_equity" and p["subjects"] == ["S1", "S3"]
    assert p["daily_minutes"] == 90 and p["facts"] == {"passed_S1": False}
    assert p["notes"] and p["created_at"]
    # daily_minutes 是必填位参，但给了假值/字符串会回落到 60 分钟口径
    assert roles.make_profile("sales_public", ["S1"], "2026-10-14", "2026-12-25", 0)["daily_minutes"] == 60
    assert roles.make_profile("sales_public", ["S1"], "2026-10-14", "2026-12-25", "75")["daily_minutes"] == 75
    assert roles.make_profile("sales_public", ["S1"], "2026-10-14", "2026-12-25", 90)["subjects"] == ["S1"]


def test_make_profile_rejects_unparsable_date():
    with pytest.raises(ValueError):
        roles.make_profile("sales_public", ["S1"], "2026/13/45", "2026-12-25", 60)
    with pytest.raises(ValueError) as exc:
        roles.make_profile("sales_public", ["S1"], "下个月吧", "2026-12-25", 60)
    assert "日期格式" in str(exc.value)


def test_make_profile_rejects_exam_before_start():
    with pytest.raises(ValueError) as exc:
        roles.make_profile("sales_public", ["S1"], "2026-12-25", "2026-10-01", 60)
    assert "早于" in str(exc.value)


def test_make_profile_allows_missing_dates_for_later_confirmation():
    p = roles.make_profile("undecided", ["S1", "S2"], None, None, 45)
    assert p["start_date"] is None and p["exam_date"] is None
