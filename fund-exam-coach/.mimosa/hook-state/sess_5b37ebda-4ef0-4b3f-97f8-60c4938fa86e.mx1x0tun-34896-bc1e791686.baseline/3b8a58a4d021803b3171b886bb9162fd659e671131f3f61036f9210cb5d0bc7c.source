# -*- coding: utf-8 -*-
"""内容契约测试：三科/35 章/官方考点/题库的结构不变量。

这一组用例把 scripts/check_content.py 门禁的"会让考生受害"的规则固化下来：
答案必须落在选项里、讲解不能声称有真题、每条官方考点都有讲解且有题、
自撰内容默认 needs-verify。断言写的是不变量（覆盖率、集合包含、值域），
不是"恰好 413 条"这种一改内容就炸的脆数字——只有 35 章/三科这种来自配置的
契约才写死。
"""
from __future__ import annotations

import collections
import re

import pytest

from core import model

SUBJECTS = ("S1", "S2", "S3")
CHAPTER_TOTAL = 35                        # config 声明：8 + 18 + 9
KP_TOTAL_MIN = 400                        # 内容规模下限（当前 413），防止无声缩水
QUESTION_TOTAL_MIN = 1000                 # 同上（当前 1087）
ID_RE = re.compile(r"^S\d-C\d{2}-Q\d{3}$")
KP_UID_RE = re.compile(r"^S\d-\d+\.\d+(?:-\d+)?(?:\.\d+)*\.[a-z]$")
# 官方卷面只有四选一单选（含组合型/材料型）；multiple/judge 是自测辅助题型。
OPTION_COUNT = {"single": (4, 4), "calc": (4, 4), "case": (4, 4),
                "multiple": (4, 5), "judge": (2, 2)}
SINGLE_ANSWER_TYPES = ("single", "calc", "case", "judge")
TRUTH_Q = re.compile(r"真题|原卷|历年试卷|官方题库")
PLACEHOLDER = re.compile(r"待补充|待定|TODO|TBD|占位|XXX|此处省略", re.I)
DOMINANT_ANSWER_SHARE = 0.55              # 与 check_content.BARS 同源


# ---------------------------------------------------------------- 装载与规模


def test_strict_load_has_no_contract_issues(cur):
    assert cur.issues == [], f"契约问题：{cur.issues[:5]}"
    assert cur.stats()["issues"] == 0


def test_three_subjects_all_loaded(cur):
    assert sorted(cur.subjects()) == list(SUBJECTS)
    st = cur.stats()["subjects"]
    assert set(st) == set(SUBJECTS)


def test_chapter_count_matches_config_declared(cur):
    """35 章不是随手写的数字：它等于 config 各科声明的章节数之和。"""
    declared = {s["code"]: len(s.get("chapters", [])) for s in cur.config["subjects"]}
    actual = {code: len(cur.subject_chapters(code)) for code in SUBJECTS}
    assert actual == declared
    assert len(cur.chapters) == CHAPTER_TOTAL == sum(declared.values())


def test_curriculum_scale_is_not_silently_shrinking(cur):
    st = cur.stats()
    assert st["outline_kps_total"] >= KP_TOTAL_MIN
    assert st["questions_total"] >= QUESTION_TOTAL_MIN
    assert st["explained_kps_total"] == st["outline_kps_total"]
    assert len(cur.chapters) == st["chapters"]
    assert sum(c.kp_count for c in cur.chapters.values()) == len(cur.all_kps())


def test_paper_config_carries_official_exam_facts(cur):
    """考试事实：每科 100 道单选、每题 1 分、60 分合格、120 分钟。"""
    for code in SUBJECTS:
        pc = cur.paper_config(code)
        assert pc["total_questions"] == 100, code
        assert pc["duration_minutes"] == 120, code
        assert pc["pass_score"] == 60, code
        assert pc.get("points_per_question", cur.config["paper"]["points_per_question"]) == 1


# ---------------------------------------------------------------- 考点层


def test_every_official_kp_has_explanation(cur):
    """官方考点全覆盖讲解：explained_count == kp_count（逐章）。"""
    gaps = [c.id for c in cur.chapters.values() if c.explained_count != c.kp_count]
    assert not gaps, f"有章节讲解未覆盖全部考点：{gaps[:5]}"
    unexplained = [k.uid for k in cur.all_kps() if not k.explained]
    assert not unexplained, f"未讲解考点：{unexplained[:5]}"


def test_explained_kp_bodies_are_substantive(cur):
    thin = [k.uid for k in cur.all_kps() if k.explained and len(k.explanation.strip()) < 40]
    assert not thin, f"讲解正文不足 40 字：{thin[:5]}"


def test_kp_uid_shape_and_chapter_consistency(cur):
    """uid 形如 S2-12.2.d：科目-章号.节号[.条目]，章号必须与所在章一致。"""
    for ch in cur.chapters.values():
        for k in ch.knowledge_points:
            assert KP_UID_RE.match(k.uid), f"{k.uid} 不符合官方考点编号形态"
            head = k.uid.split("-", 1)[1].split(".", 1)[0]
            assert k.uid[:2] == ch.subject, f"{k.uid} 科目与所在章 {ch.id} 不符"
            assert int(head) == ch.number, f"{k.uid} 章号与所在章 {ch.id} 不符"
            assert k.chapter == ch.id and k.subject == ch.subject


def test_kp_uids_are_unique_per_subject(cur):
    uids = [k.uid for k in cur.all_kps()]
    assert len(uids) == len(set(uids))
    assert len(cur.kp_index()) == len(uids)


def test_every_level_is_official_wording(cur):
    assert set(k.level for k in cur.all_kps()) <= set(model.LEVELS)
    assert set(k.level for k in cur.all_kps()) == set(model.LEVELS)


# ---------------------------------------------------------------- 题库层


def test_every_kp_has_at_least_one_question(cur):
    missing = []
    for ch in cur.chapters.values():
        covered = {u for q in cur.questions_of(chapter=ch.id) for u in q.kp_uids}
        missing += [k.uid for k in ch.knowledge_points if k.uid not in covered]
    assert not missing, f"没有对应题目的官方考点：{missing[:5]}"


def test_questions_per_chapter_meets_kp_count(cur):
    thin = [c.id for c in cur.chapters.values()
            if len(cur.questions_of(chapter=c.id)) < c.kp_count]
    assert not thin, f"题量少于考点数的章节：{thin[:5]}"


def test_question_ids_unique_and_wellformed(cur):
    ids = list(cur.questions)
    assert len(ids) == len(set(ids)) == len(cur.questions)
    bad = [i for i in ids if not ID_RE.match(i)]
    assert not bad, f"题目编号不合规：{bad[:5]}"
    for q in cur.questions.values():
        assert q.id.startswith(q.chapter + "-Q"), f"{q.id} 与挂靠章节 {q.chapter} 不一致"


def test_answer_keys_are_valid_option_keys(cur):
    bad = [(q.id, q.answer, sorted(q.options)) for q in cur.questions.values()
           if not set(q.answer) <= set(q.options)]
    assert not bad, f"答案不在选项里：{bad[:3]}"


def test_answer_count_matches_question_type(cur):
    for q in cur.questions.values():
        assert q.type in model.QUESTION_TYPES, q.id
        if q.type in SINGLE_ANSWER_TYPES:
            assert len(q.answer) == 1, f"{q.id} {q.type} 答案必须唯一：{q.answer}"
        elif q.type == "multiple":
            assert len(q.answer) >= 2, f"{q.id} 多选题答案至少 2 项"
        else:
            pytest.fail(f"{q.id} 未知题型 {q.type}")


def test_option_sets_follow_official_spec(cur):
    for q in cur.questions.values():
        lo, hi = OPTION_COUNT[q.type]
        assert lo <= len(q.options) <= hi, f"{q.id} {q.type} 选项数 {len(q.options)}"
        assert all(str(t).strip() for t in q.options.values()), f"{q.id} 有空选项"
        if q.type == "judge":
            assert sorted(q.options) == ["A", "B"], q.id
        else:
            assert set(q.options) <= set(model.OPTION_KEYS), q.id
        if q.type == "case":
            assert len(q.material) >= 40, f"{q.id} 材料题 material 太短"


def test_confidence_defaults_to_needs_verify(cur):
    """自撰内容在没有逐条对照教材前，一律 needs-verify，绝不自称权威。"""
    untrusted_q = [q.id for q in cur.questions.values()
                   if q.confidence not in model.CONFIDENCE_LEVELS]
    untrusted_k = [k.uid for k in cur.all_kps()
                   if k.confidence not in model.CONFIDENCE_LEVELS]
    assert not untrusted_q and not untrusted_k
    assert not any(q.trusted for q in cur.questions.values()), "有题目自称 textbook-aligned"
    assert not any(k.trusted for k in cur.all_kps() if k.explained)
    assert all(not q.trusted for q in cur.questions.values())


def test_no_truth_claim_wording_in_content(cur):
    """官方不公布真题：题干/解析/材料/选项/讲解里都不许出现"真题/原卷/历年试卷/官方题库"。"""
    for q in cur.questions.values():
        blob = q.stem + q.analysis + q.material + " ".join(map(str, q.options.values()))
        assert not TRUTH_Q.search(blob), f"{q.id} 声称真题/原卷：{blob[:60]}"
    for k in cur.all_kps():
        blob = (k.explanation or "") + " ".join(map(
            str, k.key_points + k.common_traps + k.memory_aids + k.examples + k.legal_basis))
        assert not TRUTH_Q.search(blob), f"{k.uid} 提到真题口径：{blob[:60]}"


def test_no_placeholder_text_in_content(cur):
    for q in cur.questions.values():
        assert not PLACEHOLDER.search(q.stem + q.analysis + q.material), q.id
    for k in cur.all_kps():
        assert not PLACEHOLDER.search(k.explanation or ""), k.uid


def test_analysis_is_long_enough_to_support_review(cur):
    short = [q.id for q in cur.questions.values() if len(q.analysis.strip()) < 20]
    assert not short, f"解析不足 20 字：{short[:5]}"


def test_answer_letter_distribution_within_gate(cur):
    """单一答案字母占比不超过 55%，否则背字母就能及格。"""
    worst, worst_chapter = 0.0, ""
    for ch in cur.chapters.values():
        qs = cur.questions_of(chapter=ch.id)
        if not qs:
            continue
        letters = collections.Counter(a for q in qs for a in q.answer)
        share = max(letters.values()) / len(qs)
        if share > worst:
            worst, worst_chapter = share, ch.id
    assert worst <= DOMINANT_ANSWER_SHARE, f"{worst_chapter} 答案分布失衡 {worst:.2f}"


def test_questions_link_to_existing_official_kps(cur):
    for ch in cur.chapters.values():
        known = {k.uid for k in ch.knowledge_points}
        for q in cur.questions_of(chapter=ch.id):
            assert set(q.kp_uids) <= known, f"{q.id} 挂到不存在的考点 {set(q.kp_uids) - known}"


def test_difficulty_values_are_on_documented_scale(cur):
    assert {q.difficulty for q in cur.questions.values()} <= {1, 2, 3}


def test_official_type_pool_can_fill_a_full_mock(cur):
    """每科的官方题型题量必须够组一张 100 题全真模考，否则模考只能缩卷。"""
    for code in SUBJECTS:
        pool = cur.questions_of(subject=code, official_only=True)
        need = cur.paper_config(code)["total_questions"]
        assert len(pool) >= need, f"{code} 官方题型 {len(pool)} < {need}"
        per_chapter = collections.Counter(q.chapter for q in pool)
        assert len(per_chapter) == len(cur.subject_chapters(code))


def test_training_types_exist_but_are_marked_as_non_official(cur):
    """多选/判断是自测题型：official_type 必须为假，否则会混进模考。"""
    training = [q for q in cur.questions.values() if q.type in model.TRAINING_TYPES]
    official = [q for q in cur.questions.values() if q.type in model.OFFICIAL_TYPES]
    assert training and official
    assert all(not q.official_type for q in training)
    assert all(q.official_type for q in official)


# ---------------------------------------------------------------- 查询 API


def test_questions_of_filters_are_consistent(cur):
    for code in SUBJECTS:
        by_subject = cur.questions_of(subject=code)
        assert all(q.subject == code for q in by_subject)
        assert len(by_subject) == sum(len(cur.questions_of(chapter=c.id))
                                      for c in cur.subject_chapters(code))
    assert len(cur.questions) == sum(len(cur.questions_of(subject=c)) for c in SUBJECTS)


def test_questions_of_returns_ids_sorted_and_deduplicated(cur):
    rows = cur.questions_of(subject="S2", chapter="S2-C12")
    assert [q.id for q in rows] == sorted(q.id for q in rows)
    assert len({q.id for q in rows}) == len(rows)


def test_chapters_of_and_subject_chapters_agree(cur):
    assert len(cur.chapters_of(list(SUBJECTS))) == CHAPTER_TOTAL
    for code in SUBJECTS:
        chs = cur.chapters_of([code])
        assert [c.number for c in chs] == sorted(c.number for c in chs)
        assert len(chs) == len(cur.subject_chapters(code))
    assert len(cur.chapters_of([])) == CHAPTER_TOTAL       # 空筛选＝全部


def test_all_kp_filters_nest(cur):
    mastery = cur.all_kps(subject="S2", level="掌握")
    assert mastery and all(k.level == "掌握" and k.subject == "S2" for k in mastery)
    assert len(cur.all_kps(explained_only=True)) == len(cur.all_kps())
    assert len(cur.all_kps(chapter="S2-C12")) == cur.chapters["S2-C12"].kp_count


def test_question_count_by_chapter_matches_questions_of(cur):
    counts = cur.question_count_by_chapter(official_only=True)
    for cid, n in counts.items():
        assert n == len(cur.questions_of(chapter=cid, official_only=True))
    assert sum(counts.values()) == sum(1 for q in cur.questions.values() if q.official_type)
    total = cur.question_count_by_chapter()
    assert sum(total.values()) == len(cur.questions)
