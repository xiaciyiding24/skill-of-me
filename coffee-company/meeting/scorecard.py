#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""面试评分卡(纯标准库启发式):从转写文本对候选人做 5 维评分。

score_interview(transcript, role, override) -> {dim: {score, evidence, source}}
- 五维:基础背景 / 实操表现 / 文化契合 / 稳定性 / 表达逻辑,每维 1-5 分
- 启发式:基础分 3.0,按证据命中数与独家强证据上调,无证据下调,bound [1,5]
- override 传入的维度直接采用人工评分(source=manual,标注"人工评分")
⚠️ 启发式评分仅供参考,老板需结合录制复核。
"""
from __future__ import annotations
import re
import sys
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _THIS_DIR.parent / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

# ---------------------------------------------------------------------------
# 五维关键词表:keywords 普通证据;strong 独家强证据(命中额外加分)
# ---------------------------------------------------------------------------
DIMENSION_KEYWORDS = {
    "基础背景": {
        "keywords": ("年", "经验", "干过", "负责过", "之前", "做过"),
        "strong": ("负责过", "管理经验"),
    },
    "实操表现": {
        "keywords": ("分级", "采收", "育苗", "移栽", "施肥", "灌溉", "病虫害",
                     "出栏", "饲喂", "防疫", "消毒", "存活率", "料肉比", "大棚"),
        "strong": ("病虫害", "防疫", "出栏"),
    },
    "文化契合": {
        "keywords": ("团队", "学习", "吃苦", "早起", "加班", "驻", "基地"),
        "strong": ("吃苦", "早起"),
    },
    "稳定性": {
        "keywords": ("长期", "稳定", "打算", "离家", "家庭", "规划", "定居"),
        "strong": ("长期", "打算"),
    },
    "表达逻辑": {
        "keywords": ("因为", "所以", "首先", "其次", "然后", "最后"),
        "strong": ("首先", "其次"),
        "regex": r"\d",  # 具体数字也算表达逻辑的证据
    },
}

_BASE_SCORE = 3.0
_PER_HIT = 0.5      # 每条证据句加分(最多计 3 条)
_MAX_HITS = 3
_STRONG_BONUS = 0.5  # 命中独家强证据额外加分
_NO_EVIDENCE = 2.5   # 无证据下调到该分
_MAX_EVIDENCE = 3    # 每维最多保留的证据句数

# 面试官侧发言前缀(评分只采候选人答句,提问不计入证据)
# 注意:不含"我"——候选人自述常以"我:..."开头,若列为面试官前缀会误删答句
_INTERVIEWER_PREFIXES = ("老板", "HR", "面试官", "销售")


def _candidate_lines(transcript: str) -> list[str]:
    """过滤掉面试官提问行,只留候选人答句(无前缀行保留)。"""
    out = []
    for raw in transcript.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^([^：:]{1,10})[：:]", line)
        if m and any(m.group(1).strip().startswith(p) for p in _INTERVIEWER_PREFIXES):
            continue
        out.append(line)
    return out


def _bound(score: float) -> float:
    return round(max(1.0, min(5.0, score)), 1)


def score_interview(transcript: str, role: str = "", override: dict | None = None) -> dict:
    """对面试转写做 5 维启发式评分。

    override: {维度名: 分数} 人工覆盖,命中维度直接采用(source=manual,标注"人工评分")。
    返回 {dim: {"score": x, "evidence": [...], "source": "heuristic"|"manual"}}
    """
    lines = _candidate_lines(transcript)
    override = override or {}
    result = {}

    for dim, table in DIMENSION_KEYWORDS.items():
        manual_score = None
        if dim in override:
            try:
                manual_score = float(override[dim])
            except (TypeError, ValueError):
                print(f"[WARN] 忽略非法人工评分 {dim}={override[dim]!r},回退启发式",
                      file=sys.stderr)
        if manual_score is not None:
            result[dim] = {
                "score": _bound(manual_score),
                "evidence": ["人工评分(老板/面试官覆盖)"],
                "source": "manual",
            }
            continue

        evidence = []
        strong_hit = False
        for line in lines:
            matched = any(kw in line for kw in table["keywords"])
            if not matched and table.get("regex"):
                matched = bool(re.search(table["regex"], line))
            if matched:
                evidence.append(line[:60])
                if any(kw in line for kw in table["strong"]):
                    strong_hit = True

        if not evidence:
            score = _NO_EVIDENCE
        else:
            score = _BASE_SCORE + _PER_HIT * min(len(evidence), _MAX_HITS)
            if strong_hit:
                score += _STRONG_BONUS
        result[dim] = {
            "score": _bound(score),
            "evidence": evidence[:_MAX_EVIDENCE],
            "source": "heuristic",
        }
    return result
