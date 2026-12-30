# -*- coding: utf-8 -*-
"""学习看板：把覆盖率/分数趋势/错题/复习负荷拼成一张可读的 PNG。

为什么单独一层：status 命令的文本输出信息密度高但**不直观**——35 章的覆盖
状态、几十次作答的分数走向，文本行里要读者自己在脑内画图。看板把这些拼成
一张 2x3 面板图，考生扫一眼就知道"学到哪、考得怎样、错题压不压垮冲刺期"。

两条硬约束：
1. **看板只可视化状态，不新增结论。** 所有数字都取自 progress/review/grading
   的现有输出，不在这里二次计算"你准备得怎么样"；判读语仍是 status 的 verdict。
2. **matplotlib 是可选依赖。** 缺包时 build_data 仍可用（纯数据，MCP 能吃），
   render_png 抛 RenderError 并给安装提示——不能因为缺包让 status 也坏掉。
"""
from __future__ import annotations

from collections import Counter

from . import store

# 图表语言跟着技能走：中文标签 + 负号不缺字
FONT_STACK = ["Microsoft YaHei", "SimHei", "PingFang SC", "Noto Sans CJK SC", "sans-serif"]

STATUS_COLOR = {"mastered": "#2e7d32", "quizzed": "#1565c0", "studied": "#90a4ae",
                "learning": "#f9a825", "todo": "#cfd8dc"}
STATUS_ZH = {"mastered": "已掌握", "quizzed": "已测验", "studied": "已精读",
             "learning": "学习中", "todo": "未开始"}
ERROR_TAG_COLORS = ["#c62828", "#ef6c00", "#f9a825", "#2e7d32", "#1565c0", "#6a1b9a"]


class RenderError(RuntimeError):
    pass


def build_data(curriculum, subjects=None) -> dict:
    """看板数据（纯数据层，不依赖 matplotlib）：MCP/CLI 都从这里拿数字。"""
    from . import grading, progress as prog, review

    plan = store.read_json(store.state_path("plan.json"), default={}) or {}
    subs = [s for s in (subjects or (plan.get("profile") or {}).get("subjects")
                        or sorted(curriculum.subjects())) if s]
    cov = prog.coverage(curriculum, subs)
    err = review.summary(subs)
    rd = grading.readiness(curriculum, subs, plan or None)
    trend_rows = []
    for att in prog._load_attempts():
        if att.get("kind") == "drill":
            continue          # 训练卷不进分数趋势：即时反馈练习不是水平测定
        if att.get("status") == "submitted" and att.get("score") is not None:
            trend_rows.append({"date": att.get("date"), "kind": att.get("kind"),
                               "subject": att.get("subject"), "score": att.get("score"),
                               "comparable": att.get("score_comparable", True)})
    trend_rows = trend_rows[-30:]
    # 逐章状态矩阵
    chapters = []
    for code in subs:
        for ch in curriculum.subject_chapters(code):
            st = (prog.load()["chapters"].get(ch.id) or {}).get("status", "todo")
            chapters.append({"subject": code, "chapter": ch.id,
                             "title": ch.title, "status": st})
    mock_rows = rd.get("subjects") or []
    tags = Counter()
    for e in review.all_entries():
        for t in (e.get("error_tags") or []):
            tags[t] += 1
    due = review.due_review(limit=200)
    upcoming = review.upcoming(days=14, subjects=subs)
    return {
        "generated_at": __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "subjects": subs,
        "coverage": cov,
        "readiness": {"level": rd.get("level"), "verdict": rd.get("verdict"),
                      "remaining_days": rd.get("remaining_days")},
        "errorbook": err,
        "trend": trend_rows,
        "chapters": chapters,
        "mock_rows": mock_rows,
        "error_tags": dict(tags),
        "due_today": len(due),
        "upcoming": upcoming,
    }


def render_png(data: dict, path) -> str:
    """把看板数据渲染成 PNG；matplotlib 缺失时抛 RenderError。"""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise RenderError(
            f"缺少 matplotlib（{exc}），画不了看板 PNG。pip install matplotlib 后重试；"
            "数据仍在返回值里，文本摘要不受影响。") from exc
    from datetime import datetime
    matplotlib.rcParams["font.sans-serif"] = FONT_STACK
    matplotlib.rcParams["axes.unicode_minus"] = False
    fig, axes = plt.subplots(2, 3, figsize=(16.5, 9))
    fig.suptitle(f"基金从业备考看板　{data.get('generated_at', '')}", fontsize=15)

    # 1 分数趋势
    ax = axes[0][0]
    rows = data.get("trend") or []
    if rows:
        xs = list(range(len(rows)))
        ys = [r["score"] for r in rows]
        ax.plot(xs, ys, marker="o", color="#1565c0", linewidth=1.5, label="得分")
        mocks = [(i, r["score"]) for i, r in enumerate(rows) if r["kind"] == "mock"]
        if mocks:
            mx, my = zip(*mocks)
            ax.scatter(mx, my, s=90, color="#c62828", zorder=3, label="全真模考")
        ax.axhline(60, color="#999", linestyle="--", linewidth=1, label="合格线 60")
        ax.set_xticks(xs[::max(1, len(xs) // 8)])
        ax.set_xticklabels([r.get("date", "")[5:] for r in rows][::max(1, len(xs) // 8)],
                           rotation=45, fontsize=8)
        ax.set_ylim(0, 105)
        ax.legend(fontsize=8)
    else:
        ax.text(0.5, 0.5, "还没有作答记录\n(cli.py quiz / mock)",
                ha="center", va="center", fontsize=11, color="#666")
    ax.set_title("分数趋势（非训练卷）")
    ax.grid(alpha=0.3)

    # 2 各科模考均分 vs 合格线
    ax = axes[0][1]
    mock_rows = data.get("mock_rows") or []
    if mock_rows:
        labels = [r["subject"] for r in mock_rows]
        vals = [r["mock_average_recent"] or 0 for r in mock_rows]
        bars = ax.bar(labels, vals, color=["#2e7d32" if (v or 0) >= 60 else "#c62828"
                                           for v in vals])
        ax.axhline(60, color="#999", linestyle="--", linewidth=1)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 1, f"{v:g}" if v else "无样本",
                    ha="center", fontsize=9)
    else:
        ax.text(0.5, 0.5, "还没有模考样本", ha="center", va="center", fontsize=11, color="#666")
    ax.set_title("各科模考均分 vs 合格线")
    ax.set_ylim(0, 100)
    ax.grid(alpha=0.3, axis="y")

    # 3 章节状态（按科目堆叠条形）
    ax = axes[0][2]
    chapters = data.get("chapters") or []
    if chapters:
        order = ["mastered", "quizzed", "studied", "learning", "todo"]
        subs = data.get("subjects") or []
        bottom = [0] * len(subs)
        for st in order:
            vals = [sum(1 for c in chapters if c["subject"] == s and c["status"] == st)
                    for s in subs]
            ax.barh(subs, vals, left=bottom, color=STATUS_COLOR[st],
                    label=STATUS_ZH[st])
            bottom = [b + v for b, v in zip(bottom, vals)]
        ax.legend(fontsize=8, loc="lower right")
    else:
        ax.text(0.5, 0.5, "还没有计划", ha="center", va="center", fontsize=11, color="#666")
    ax.set_title("章节状态（学过/测过/掌握）")
    ax.grid(alpha=0.3, axis="x")

    # 4 错题状态饼
    ax = axes[1][0]
    eb = data.get("errorbook") or {}
    parts = [("待复习", eb.get("open", 0), "#c62828"),
             ("今日到期", eb.get("due_today", 0), "#ef6c00"),
             ("已掌握", eb.get("cleared", 0), "#2e7d32"),
             ("已停用", eb.get("retired", 0), "#90a4ae")]
    parts = [(l, v, c) for l, v, c in parts if v > 0]
    if parts:
        ax.pie([v for _, v, _ in parts], labels=[l for l, _, _ in parts],
               colors=[c for _, _, c in parts], autopct=lambda p: f"{round(p / 100 * sum(x[1] for x in parts)):.0f} 题",
               startangle=90, textprops={"fontsize": 9})
    else:
        ax.text(0.5, 0.5, "错题本是空的\n先做几章章末测", ha="center", va="center",
                fontsize=11, color="#666")
    ax.set_title(f"错题本（共 {eb.get('total', 0)} 题）")

    # 5 错因分布
    ax = axes[1][1]
    tags = data.get("error_tags") or {}
    if tags:
        items = sorted(tags.items(), key=lambda kv: -kv[1])[:6]
        ax.barh([k for k, _ in items], [v for _, v in items], color=ERROR_TAG_COLORS[:len(items)])
        for i, (k, v) in enumerate(items):
            ax.text(v + 0.05, i, str(v), va="center", fontsize=9)
    else:
        ax.text(0.5, 0, "还没有错因批注\n(annotate --tag 概念不清)",
                ha="center", va="center", fontsize=11, color="#666")
    ax.set_title("错因分布")
    ax.grid(alpha=0.3, axis="x")

    # 6 未来 14 天复习负荷
    ax = axes[1][1 + 1]
    up = data.get("upcoming") or []
    if up:
        keys = [k for k, _ in up][:14]
        vals = [v for _, v in up][:14]
        ax.barh(["已逾期" if k == "已逾期" else k[5:] for k in keys], vals,
                color=["#c62828" if k == "已逾期" else "#1565c0" for k in keys])
    else:
        ax.text(0.5, 0.5, "未来 14 天没有错题到期", ha="center", va="center",
                fontsize=11, color="#666")
    ax.set_title("复习负荷（未来 14 天）")
    ax.grid(alpha=0.3, axis="x")

    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return str(path)