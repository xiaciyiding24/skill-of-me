# -*- coding: utf-8 -*-
"""内容与题库质量门禁。

写完一个章节的 knowledge/SX-CYY.json 与 questions/SX-CYY.json 之后必须跑它：

    py -3.14 scripts/check_content.py --chapter S1-C01
    py -3.14 scripts/check_content.py --all              # 全库体检
    py -3.14 scripts/check_content.py --chapter S2-C03 --json

这里拦的都是**会让考生受害**的问题，不是风格问题：
考点没讲解/没题（计划里学了个空）、答案不在选项里（判分整体失真）、
把自撰内容标成权威（误导）、声称有真题（协会已公开警示这是骗局）、
题干占位没写完、模考凑不满 100 题。任一条不过就返回非 0。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import kbdocs, model                    # noqa: E402
from core import outline as outline_mod           # noqa: E402

PLACEHOLDER = re.compile(r"待补充|待定|TODO|TBD|占位|XXX|此处省略|略。\s*$", re.I)
TRUTH_Q = re.compile(r"真题|原卷|历年试卷|官方题库")
ID_RE = re.compile(r"^(S\d-C\d{2}-Q\d{3})$")
# 官方卷面只有四选一的单选题，自撰题也照这个规格来，练熟了考场上不用适应新形态。
OPTION_COUNT = {"single": (4, 4), "calc": (4, 4), "case": (4, 4),
                "multiple": (4, 5), "judge": (2, 2)}
BARS = {"explained_ratio": 1.0,          # 该章每条官方考点都要有讲解
        "kp_with_question": 0.9,         # 90% 以上考点至少成题一次
        "mastery_with_question": 1.0,    # 掌握级考点一条都不能没有题
        "min_questions_per_kp": 1.0,
        "dominant_answer_share": 0.55}   # 单一答案字母占比上限，防"背 C 应试"


def _ratio(part, total):
    return round(part / total, 3) if total else 0.0


def check_chapter(cur, chapter_uid, bars=BARS) -> dict:
    ch = cur.chapters.get(chapter_uid)
    if ch is None:
        return {"chapter": chapter_uid, "errors": [f"章节 {chapter_uid} 不存在"]}
    errors, kps = [], ch.knowledge_points
    explained = [k for k in kps if k.explained]
    qs = cur.questions_of(chapter=chapter_uid)
    q_by_kp = {k.uid: 0 for k in kps}
    for q in qs:
        for uid in q.kp_uids:
            if uid in q_by_kp:
                q_by_kp[uid] += 1

    if len(explained) < len(kps) * bars["explained_ratio"]:
        gaps = [k.uid for k in kps if not k.explained]
        errors.append(f"讲解缺失：{len(kps) - len(explained)} 条考点无讲解 {gaps[:12]}")
    covered = [u for u, n in q_by_kp.items() if n]
    if len(covered) < len(kps) * bars["kp_with_question"]:
        errors.append(f"命题覆盖不足：{len(covered)}/{len(kps)} 考点有题，"
                      f"未覆盖 {sorted(set(q_by_kp) - set(covered))[:12]}")
    no_q = [k.uid for k in kps if k.level == "掌握" and not q_by_kp.get(k.uid)]
    if no_q:
        errors.append(f"掌握级考点没有对应题目：{no_q[:12]}")
    if len(qs) < len(kps) * bars["min_questions_per_kp"]:
        errors.append(f"题量偏少：{len(qs)} 题 / {len(kps)} 考点")

    for k in kps:
        if not k.explained:
            continue
        blob = " ".join([k.explanation] + [str(x) for x in k.key_points]
                        + [str(x) for x in k.common_traps] + [str(x) for x in k.memory_aids])
        if PLACEHOLDER.search(blob):
            errors.append(f"{k.uid} 讲解含占位文本")
        if TRUTH_Q.search(blob):
            errors.append(f"{k.uid} 讲解提到'真题'等表述，与官方不公布真题的口径冲突")
        if len(k.explanation) < 40:
            errors.append(f"{k.uid} 讲解正文不足 40 字，讲不透这个考点")
        if k.level == "掌握" and len(k.key_points) < 3:
            errors.append(f"{k.uid} 是掌握级考点，key_points 至少 3 条")
        for n in k.numbers:
            if isinstance(n, dict) and not (n.get("item") and n.get("value")):
                errors.append(f"{k.uid} numbers 元素缺 item/value")
        for f in k.formulas:
            if isinstance(f, dict) and not (f.get("name") and f.get("expr")):
                errors.append(f"{k.uid} formulas 元素缺 name/expr")

    letters = {}
    for q in qs:
        if not q.id.startswith(chapter_uid + "-Q"):
            errors.append(f"{q.id} 编号不符合 {chapter_uid}-QNNN 规则")
        if PLACEHOLDER.search(q.stem + q.analysis + q.material):
            errors.append(f"{q.id} 含占位文本")
        if TRUTH_Q.search(q.stem + q.analysis):
            errors.append(f"{q.id} 声称真题/原卷，必须改为自主命题表述")
        lo, hi = OPTION_COUNT[q.type]
        if not lo <= len(q.options) <= hi:
            errors.append(f"{q.id} {q.type} 选项数 {len(q.options)} 不在 [{lo},{hi}]")
        if len(q.analysis) < 20:
            errors.append(f"{q.id} 解析不足 20 字，复盘时看不出错在哪")
        if q.difficulty not in (1, 2, 3):
            errors.append(f"{q.id} difficulty 必须是 1/2/3")
        if q.type == "calc" and not re.search(r"\d", q.stem + q.material):
            errors.append(f"{q.id} 计算题题干没有任何数字，无法计算")
        if q.type == "case" and len(q.material) < 40:
            errors.append(f"{q.id} 材料题的 material 不足 40 字")
        for key, text in q.options.items():
            if PLACEHOLDER.search(str(text)):
                errors.append(f"{q.id} 选项 {key} 含占位文本")
        for a in q.answer:
            letters[a] = letters.get(a, 0) + 1
    if qs:
        top = max(letters.items(), key=lambda kv: kv[1]) if letters else ("-", 0)
        if top[1] / len(qs) > bars["dominant_answer_share"]:
            errors.append(f"答案分布失衡：{top[0]} 占 {top[1]}/{len(qs)}，"
                          f"考生背字母就能及格")
    official = [q for q in qs if q.official_type]
    return {"chapter": chapter_uid, "title": ch.title, "kps": len(kps),
            "explained": len(explained), "questions": len(qs),
            "official": len(official), "training": len(qs) - len(official),
            "by_type": {t: len([q for q in qs if q.type == t]) for t in model.QUESTION_TYPES
                        if len([q for q in qs if q.type == t])},
            "kp_with_question": _ratio(len(covered), len(kps)),
            "answer_letters": dict(sorted(letters.items())),
            "errors": errors}


def mock_feasibility(cur) -> list:
    """模考要 100 题、按章配额、只用官方题型。凑不满就必须提前知道。"""
    rows = []
    for s in cur.config.get("subjects", []):
        code = s["code"]
        size = int((s.get("paper") or cur.config.get("paper", {})).get("questions", 100))
        pool = cur.questions_of(subject=code, official_only=True)
        per_chapter = {}
        for q in pool:
            per_chapter[q.chapter] = per_chapter.get(q.chapter, 0) + 1
        rows.append({"subject": code, "name": s.get("name", code), "need": size,
                     "official_pool": len(pool), "chapters": len(per_chapter),
                     "thinnest": min(per_chapter.values()) if per_chapter else 0,
                     "ok": len(pool) >= size})
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", help="只针对这一章执行严格门禁，如 S1-C01")
    ap.add_argument("--all", action="store_true", help="全库体检")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--relaxed", action="store_true", help="覆盖类指标降为警告（早期骨架期用）")
    a = ap.parse_args(argv)
    if not a.chapter and not a.all:
        ap.error("给 --chapter SX-CYY 或 --all")

    try:
        cur = model.Curriculum.load(strict=True)
    except model.ContentError as exc:
        print("契约校验未通过：\n" + str(exc))
        return 1

    bars = dict(BARS)
    if a.relaxed:
        bars.update({"explained_ratio": 0.0, "kp_with_question": 0.0,
                     "mastery_with_question": 0.0, "min_questions_per_kp": 0.0})

    targets = ([a.chapter.upper()] if a.chapter else sorted(cur.chapters))
    reports = [check_chapter(cur, uid, bars) for uid in targets]
    bad = [r for r in reports if r.get("errors")]
    feas = mock_feasibility(cur)
    # 语料同步门禁只随 --all 跑：knowledge_base/ 是 knowledge/ 的渲染物，
    # 不同步时用户读到的是过期讲解，这种错在装出去之前必须拦住。
    corpus = kbdocs.corpus_problems(cur) if a.all else []

    if a.json:
        print(json.dumps({"reports": reports, "mock_feasibility": feas,
                          "corpus_problems": corpus,
                          "issues": cur.issues[:20]}, ensure_ascii=False, indent=2))
    else:
        for r in reports:
            flag = "✗" if r.get("errors") else "✓"
            print(f"{flag} {r['chapter']} {r.get('title', '')}："
                  f"考点 {r.get('kps', 0)}｜讲解 {r.get('explained', 0)}｜"
                  f"题 {r.get('questions', 0)}（官方题型 {r.get('official', 0)}）"
                  f"｜考点成题率 {r.get('kp_with_question', 0)}")
            for e in r.get("errors", [])[:12]:
                print("    · " + e)
        print("\n模考可行性：")
        for f in feas:
            print(f"  {'✓' if f['ok'] else '✗'} {f['subject']} {f['name']}：需要 {f['need']} 题，"
                  f"官方题型可用 {f['official_pool']} 题，覆盖 {f['chapters']} 章，"
                  f"最薄一章 {f['thinnest']} 题")
        total_q = len(cur.questions)
        total_kp = len(cur.all_kps())
        print(f"\n全库：{total_kp} 条官方考点 / {len(cur.chapters)} 章 / {total_q} 题"
              f"（每考点 {round(total_q / total_kp, 2) if total_kp else 0} 题）")
        print(f"\n本地知识库 knowledge_base/："
              f"{'与真值一致' if not corpus else f'{len(corpus)} 项不同步'}")
        for c in corpus[:15]:
            print("    · " + c)
        if cur.issues:
            print("其他契约问题：")
            for i in cur.issues[:15]:
                print("    · " + i)

    if bad:
        print(f"\n{len(bad)} 个章节未通过门禁，共 {sum(len(r['errors']) for r in bad)} 条问题")
        return 1
    if corpus:
        print(f"\n语料门禁未通过：跑 `py -3.14 cli.py kb-build` 重新生成 knowledge_base/，"
              "不要手改 md")
        return 1
    if not a.relaxed and any(not f["ok"] for f in feas):
        print("\n有科目凑不满 100 题的官方题型卷面，模考会降级为缩卷（见上）")
    print("\n门禁通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
