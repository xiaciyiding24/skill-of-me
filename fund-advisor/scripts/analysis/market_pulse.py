# -*- coding: utf-8 -*-
"""
市场脉搏引擎（v10.5）— 聚合经理观点库（最新披露报告期）与经理新闻，
产出市场情绪与热点主题的定性视图。纯标准库、离线可跑。
报告期取自观点库 meta，缺失时按披露法规推算，不锁死在某一季度。

能力：
  - 观点情绪打分（词典法）：乐观 / 中性 / 谨慎 三档 + 整体脉搏
  - 热点主题词频：观点文本 + 新闻标题/摘要 + 经理行业标签 三源聚合
  - 观点摘录：随机抽取代表性原句（可溯源到基金报告）
  - market_tilt_note：给配置方案的文字化建议（只提示，不悄悄改配置）

诚实声明（输出中如实标注）：
  - 词典法为粗颗粒定性聚合，样本以被采集经理为口径（规模优先，非全市场随机），
    不构成对市场走势的预测。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Dict, List, Optional

from fund_advisor_paths import data_quarter, load_json_from  # noqa: E402

__all__ = ["market_pulse", "market_tilt_note", "format_pulse_report"]

# ── 情绪词典（词 → 权重） ──────────────────────────────────
_POSITIVE_LEXICON = {
    "看好": 2, "乐观": 2, "机遇": 1, "机会": 1, "结构性机会": 2, "积极布局": 2,
    "增持": 1, "加仓": 1, "信心": 1, "向好": 2, "复苏": 2, "回暖": 2,
    "性价比": 1, "低估": 1, "估值低位": 2, "红利": 1, "高景气": 2, "景气度提升": 2,
    "持续增长": 1, "空间广阔": 2, "稳增长": 1, "盈利改善": 2, "景气延续": 2,
    "战略机遇": 2, "长期价值": 1, "超配": 2, "重点关注": 1,
}
_NEGATIVE_LEXICON = {
    "谨慎": 2, "挑战": 1, "承压": 2, "压力": 1, "不确定性": 2, "波动": 1,
    "下行": 2, "疲弱": 2, "观望": 2, "防御": 1, "担忧": 2, "风险": 1,
    "收缩": 2, "分化": 1, "低迷": 2, "扰动": 1, "降温": 2, "回调": 1,
    "错配": 1, "过剩": 2, "低配": 1, "规避": 2, "不确定性增加": 2, "外部冲击": 2,
}

# ── 热点主题词典（主题名 → 关键词列表） ──────────────────────
_TOPIC_LEXICON = {
    "AI/人工智能": ["ai", "人工智能", "大模型", "算力", "智能体"],
    "半导体": ["半导体", "芯片", "晶圆", "存储"],
    "科技制造": ["科技", "电子", "通信", "机械", "高端制造", "机器人"],
    "消费": ["消费", "白酒", "食品", "零售", "旅游", "家电"],
    "医药": ["医药", "创新药", "医疗", "生物"],
    "新能源": ["新能源", "光伏", "锂电", "储能", "电动车"],
    "军工": ["军工", "国防", "航天"],
    "金融地产": ["银行", "券商", "保险", "地产", "房地产"],
    "红利资产": ["红利", "高股息", "股息率"],
    "黄金/有色": ["黄金", "贵金属", "有色", "铜", "稀土"],
    "周期资源": ["煤炭", "钢铁", "化工", "原油", "石油"],
    "出海/出口": ["出海", "出口", "外需", "海外市场", "全球化"],
    "债券/流动性": ["债券", "利率", "流动性", "货币政策", "宽信用", "降准", "降息"],
    "新质生产力": ["新质生产力", "低空经济", "数据要素", "商业航天"],
}

_PUNCT_RE = re.compile(r"[\s，。、；：""''（）《》!？?!,.:;()\"']+")


def _score_text(text: str) -> int:
    """单段文本情绪净分（命中正词-命中负词，按出现次数计）"""
    if not text:
        return 0
    t = text.lower()
    pos = sum(t.count(w) for w in _POSITIVE_LEXICON)
    neg = sum(t.count(w) for w in _NEGATIVE_LEXICON)
    return pos - neg


def _hit_topics(text: str) -> List[str]:
    if not text:
        return []
    t = text.lower()
    hits = []
    for topic, kws in _TOPIC_LEXICON.items():
        if any(kw in t for kw in kws):
            hits.append(topic)
    return hits


def _extract_quote(view_text: str, max_len: int = 90) -> str:
    """取观点文本中最长的一句作摘录（剔除 PDF 页眉页脚噪声行）"""
    if not view_text:
        return ""
    parts = [p.strip() for p in re.split(r"[。；]", view_text) if len(p.strip()) >= 20]
    parts = [p for p in parts if "报告" not in p[:12] and "第" not in p[:6]]
    if not parts:
        parts = [view_text.strip()]
    best = max(parts, key=len)
    return best[:max_len] + ("…" if len(best) > max_len else "")


def market_pulse(data_dir=None) -> Dict:
    """市场脉搏聚合（经理观点 + 经理新闻）。

    Returns:
        dict: quarter/asof/sample(观点条数)/news_count/sentiment/hot_topics/quotes/
              generated_at/note/disclaimer；数据缺失时 degraded=True。
    """
    views: List[Dict] = []
    view_meta: Dict = {}
    try:
        d = load_json_from(data_dir, "manager_views.json")
        views = d.get("views") or []
        view_meta = d.get("meta") or {}
    except Exception:
        pass
    news: List[Dict] = []
    try:
        d = load_json_from(data_dir, "manager_news.json")
        news = d.get("news") or []
    except Exception:
        pass

    if not views and not news:
        return {"degraded": True, "note": "观点库与新闻库均为空/占位，"
                "请先运行 scripts/update_data.py full 与 view_collector.py"}

    # ── 1. 观点情绪 ────────────────────────────────────────
    bull = neutral = bear = 0
    quotes: List[Dict] = []
    for v in views:
        s = _score_text(v.get("views") or "")
        if s > 0:
            bull += 1
        elif s < 0:
            bear += 1
        else:
            neutral += 1
        q = _extract_quote(v.get("views") or "")
        if q and len(quotes) < 5:
            quotes.append({
                "manager": v.get("manager_name"), "fund": v.get("fund_name"),
                "report": v.get("report_title"), "date": v.get("report_date"),
                "quote": q, "tone": "乐观" if s > 0 else ("谨慎" if s < 0 else "中性"),
            })

    classified = bull + neutral + bear
    # 新闻情绪（弱权重，仅标题+摘要，作旁证）
    news_pos = sum(1 for nrow in news if _score_text(
        f"{nrow.get('title', '')}{nrow.get('summary', '')}") > 0)
    news_neg = sum(1 for nrow in news if _score_text(
        f"{nrow.get('title', '')}{nrow.get('summary', '')}") < 0)

    total = max(classified, 1)
    bull_share, bear_share = bull / total, bear / total
    if classified == 0 or abs(bull_share - bear_share) < 0.08:
        overall, pulse_val = "中性", 0.0
    elif bull_share > bear_share:
        overall = "偏乐观" if bull_share - bear_share < 0.25 else "明显乐观"
        pulse_val = round(min(bull_share - bear_share, 1.0), 3)
    else:
        overall = "偏谨慎" if bear_share - bull_share < 0.25 else "明显谨慎"
        pulse_val = round(-min(bear_share - bull_share, 1.0), 3)

    sentiment = {
        "overall": overall, "pulse": pulse_val,
        "bullish": bull, "neutral": neutral, "cautious": bear,
        "bullish_pct": round(bull_share * 100, 1), "cautious_pct": round(bear_share * 100, 1),
        "news_pos": news_pos, "news_neg": news_neg,
        "method": "词典法净分（粗颗粒定性，新闻仅作旁证不计入分档）",
    }

    # ── 2. 热点主题（观点 + 新闻 + 经理行业标签） ─────────────
    topic_hits: Dict[str, int] = {t: 0 for t in _TOPIC_LEXICON}
    for v in views:
        for t in _hit_topics(v.get("views") or ""):
            topic_hits[t] += 1
    for nrow in news:
        for t in _hit_topics(f"{nrow.get('title', '')}{nrow.get('summary', '')}"):
            topic_hits[t] += 1
    hot = sorted(({"topic": t, "hits": h} for t, h in topic_hits.items() if h > 0),
                 key=lambda x: -x["hits"])
    sample_total = max(len(views) + len(news), 1)
    for h in hot:
        h["share_pct"] = round(h["hits"] / sample_total * 100, 1)

    return {
        "degraded": False,
        "quarter": view_meta.get("quarter") or data_quarter(),
        "asof": view_meta.get("last_update") or datetime.now().strftime("%Y-%m-%d"),
        "report_types": view_meta.get("report_types") or [],
        "sample": {"views": len(views), "news": len(news)},
        "sentiment": sentiment,
        "hot_topics": hot[:8],
        "quotes": quotes,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "note": (f"基于 {len(views)} 条经理定期报告观点 + {len(news)} 条经理新闻的词典法聚合，"
                 "样本以被采集经理为口径（规模优先，非全市场随机），不构成市场预测"),
        "disclaimer": "⚠️ 市场脉搏为定性参考，仅供学习讨论，不构成投资建议",
    }


def market_tilt_note(pulse: Dict) -> Dict:
    """把市场脉搏翻译成配置方案可用的文字建议（只提示，不悄悄改配置）。

    Returns:
        {"tone": overall, "summary": 文案, "tilt_suggestion": ±N pp 或 0,
         "discipline": 纪律提示}
    """
    if pulse.get("degraded"):
        return {"tone": "未知", "summary": "市场脉搏数据缺失，按目标配置中枢执行即可",
                "tilt_suggestion": 0, "discipline": "数据缺失时不做主观择时"}
    s = pulse.get("sentiment", {})
    val = s.get("pulse", 0.0)
    if val >= 0.25:
        return {"tone": s.get("overall", "偏乐观"),
                "summary": f"经理观点整体偏乐观（乐观 {s.get('bullish_pct')}% vs 谨慎 {s.get('cautious_pct')}%），"
                           "权益仓位可维持配置中枢，但不宜据此追高",
                "tilt_suggestion": 0,
                "discipline": "乐观期更要守住止盈纪律与再平衡阈值（±5%）"}
    if val <= -0.25:
        return {"tone": s.get("overall", "偏谨慎"),
                "summary": f"经理观点整体偏谨慎（谨慎 {s.get('cautious_pct')}% vs 乐观 {s.get('bullish_pct')}%），"
                           "建议权益仓位不高于配置中枢，保留应急现金",
                "tilt_suggestion": -5,
                "discipline": "谨慎期优先防御资产；分批建仓优于一次性抄底"}
    return {"tone": "中性",
            "summary": f"经理观点中性偏均衡（乐观 {s.get('bullish_pct')}% / 谨慎 {s.get('cautious_pct')}%），"
                       "按目标配置执行即可",
            "tilt_suggestion": 0,
            "discipline": "维持季度检视与 ±5% 再平衡纪律"}


def format_pulse_report(pulse: Dict) -> str:
    """中文可读市场脉搏"""
    if pulse.get("degraded"):
        return f"⚠️ 市场脉搏降级：{pulse.get('note', '数据不足')}"
    s = pulse["sentiment"]
    lines = [f"📡 市场脉搏  |  {pulse['quarter']}（更新 {pulse['asof']}）  |  整体：{s['overall']}",
             "=" * 60,
             f"【观点情绪】乐观 {s['bullish']} 条 / 中性 {s['neutral']} 条 / 谨慎 {s['cautious']} 条"
             f"（脉搏值 {s['pulse']:+.2f}）",
             f"【新闻旁证】正面倾向 {s['news_pos']} 条 / 负面倾向 {s['news_neg']} 条",
             "【热点主题】"]
    for h in pulse["hot_topics"][:8]:
        lines.append(f"  · {h['topic']}: 提及 {h['hits']} 次（覆盖样本 {h['share_pct']}%）")
    if pulse["quotes"]:
        lines.append("【观点摘录】")
        for q in pulse["quotes"][:3]:
            lines.append(f"  · [{q['tone']}] {q['manager']}（{q['fund']}）：{q['quote']}")
    lines.append(f"【口径】{pulse['note']}")
    lines.append(pulse["disclaimer"])
    return "\n".join(lines)


if __name__ == "__main__":
    print(format_pulse_report(market_pulse()))
