# -*- coding: utf-8 -*-
"""岗位路由与报考/免考自查。

技能的第一条价值链是：**先确认这个人该考哪几科**。基金从业的科目组合是按
从业机构类型和岗位决定的，考错了科目等于白学几十小时——所以选题、排计划
之前必须先跑这一层，并把结论的依据摆出来让用户确认，而不是替用户拍板。

免考判定用规则引擎而不是写死的 if：法规条文会变，规则放 config，
每条带 `basis`（依据文件名+条款）和 `confidence`（是否与现行规定一致）。
"""
from __future__ import annotations

from datetime import datetime

from . import store

FACT_OPS = {
    "truthy": lambda actual, expect: bool(actual),
    "falsy": lambda actual, expect: not actual,
    "eq": lambda actual, expect: actual == expect,
    "in": lambda actual, expect: actual in (expect or []),
    "any_in": lambda actual, expect: bool(set(actual or []) & set(expect or [])),
    "gte": lambda actual, expect: _to_num(actual) >= _to_num(expect),
}


def _to_num(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def roles(curriculum) -> list:
    return list(curriculum.config.get("roles", []))


def get_role(curriculum, code: str) -> dict | None:
    for r in roles(curriculum):
        if r["code"] == code:
            return r
    return None


def match_role(curriculum, text: str) -> list:
    """按用户自述短语找最可能的岗位，返回带命中理由的候选。

    用户说的是"我在银行卖基金"这种话，不是岗位代码。这里做关键词匹配，
    命中多个时一律返回候选列表让用户选——科目组合不能由猜决定。
    """
    text = (text or "").strip()
    scored = []
    for r in roles(curriculum):
        hits = [kw for kw in r.get("keywords", []) if kw and kw in text]
        if hits:
            scored.append({"role": r, "hits": hits, "score": len(hits)})
    scored.sort(key=lambda x: -x["score"])
    return [{"code": s["role"]["code"], "name": s["role"]["name"],
             "subjects": s["role"].get("subjects", []), "matched": s["hits"]}
            for s in scored]


def subject_plan(curriculum, role_code: str) -> dict:
    """岗位 → 应考科目 + 学习侧重 + 该科目下必须重点覆盖的章节关键词。"""
    role = get_role(curriculum, role_code)
    if not role:
        return {"ok": False, "error": f"未知岗位 {role_code}", "candidates":
                [{"code": r["code"], "name": r["name"]} for r in roles(curriculum)]}
    subjects = role.get("subjects", [])
    detail = []
    for code in subjects:
        s = curriculum.subjects().get(code, {})
        detail.append({
            "code": code,
            "name": s.get("name", code),
            "paper": curriculum.paper_config(code),
            "chapters": len(curriculum.subject_chapters(code)),
            "questions": len(curriculum.questions_of(subject=code)),
        })
    return {
        "ok": True,
        "role": {"code": role["code"], "name": role["name"],
                 "typical_duties": role.get("typical_duties", [])},
        "subjects": subjects,
        "subject_detail": detail,
        "focus_modules": role.get("focus_modules", []),
        "role_specific_regulations": role.get("role_specific_regulations", []),
        "why": role.get("why", ""),
        "basis": role.get("basis", ""),
        "confidence": role.get("confidence", "needs-verify"),
        "confirm_required": True,
    }


# ---------------------------------------------------------------- 免考自查


def evaluate_rule(rule: dict, facts: dict) -> dict:
    """按用户声明的事实判断一条免考规则是否成立。

    这里**不校验用户是否真的持证**，只是按自述推断。所以输出一律带
    `self_declared: true`，并要求以协会审核结果为准。
    """
    reasons, matched = [], True
    for cond in rule.get("when", []):
        fact = cond.get("fact")
        op = cond.get("op", "truthy")
        fn = FACT_OPS.get(op)
        if fn is None:
            return _rule_result(rule, False, [f"规则条件算子未知：{op}"])
        actual = facts.get(fact)
        ok = fn(actual, cond.get("value"))
        # 不 break：用户要看"还缺哪一条"，只看第一条失败等于没做完自查
        reasons.append(f"{cond.get('label', fact)} → {'满足' if ok else '不满足'}"
                       + ("" if ok or actual is None else f"（你填 {actual}）"))
        matched = matched and ok
    return _rule_result(rule, matched, reasons)


def _rule_result(rule: dict, matched: bool, reasons: list) -> dict:
    return {"id": rule.get("id"), "name": rule.get("name"), "exempts": rule.get("exempts"),
            "satisfied": matched, "reasons": reasons, "basis": rule.get("basis", ""),
            "confidence": rule.get("confidence", "needs-verify"), "self_declared": True}


def exemption_check(curriculum, facts: dict) -> dict:
    rules = curriculum.config.get("recognition_rules", [])
    results = [evaluate_rule(r, facts) for r in rules]
    granted = [r for r in results if r["satisfied"]]
    return {
        "facts": facts,
        "rules_evaluated": len(results),
        "exemptions_claimed": [{"exempts": g["exempts"], "rule": g["name"],
                                 "basis": g["basis"]} for g in granted],
        "results": results,
        "warning": ("免考资格由中国证券投资基金业协会在报名/注册环节审核，本结果基于用户自述事实"
                    "推断，不构成资格认定；请以协会公告与报名系统校验为准。"),
    }


def eligibility_questions(curriculum) -> list:
    """从规则集反推需要问用户的事实清单，避免问一堆用不上的问题。"""
    needed = {}
    for rule in curriculum.config.get("recognition_rules", []):
        for cond in rule.get("when", []):
            fact = cond.get("fact")
            if fact and fact not in needed:
                needed[fact] = {"fact": fact, "label": cond.get("label", fact),
                                "op": cond.get("op", "truthy"),
                                "value": cond.get("value"),
                                "ask": cond.get("ask", f"{cond.get('label', fact)}？")}
    return list(needed.values())


# ---------------------------------------------------------------- 画像


def make_profile(role_code: str, subjects: list, start_date, exam_date,
                 daily_minutes: int, **extra) -> dict:
    """构建/规范化用户画像。日期在这里就规范化，后面排计划不必再解析。

    宽容接受 2026/11/8、2026年11月8日 等写法（考生手输就是这样），但给了
    字符串却解析不出来时必须报错——静默当成"没填"会把计划排到错误的天数上。
    """
    def _d(text, label):
        if text in (None, ""):
            return None
        parsed = store.parse_date(text)
        if parsed is None:
            raise ValueError(f"{label} 日期格式无法识别：{text!r}（建议 2026-11-08）")
        return parsed

    start = _d(start_date, "start_date")
    exam = _d(exam_date, "exam_date")
    profile = {
        "role": role_code,
        "subjects": list(subjects or []),
        "start_date": start.isoformat() if start else None,
        "exam_date": exam.isoformat() if exam else None,
        "daily_minutes": int(daily_minutes or 60),
        "exam_count": extra.get("exam_count", 1),
        "prior_attempt": extra.get("prior_attempt"),
        "weakest_topics": extra.get("weakest_topics", []),
        "facts": extra.get("facts", {}),
        "notes": extra.get("notes", ""),
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    if start and exam and exam < start:
        raise ValueError(f"考试日期 {profile['exam_date']} 早于开始日期 {profile['start_date']}")
    return profile
