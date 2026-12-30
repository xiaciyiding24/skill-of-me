# -*- coding: utf-8 -*-
"""模糊推演层：生辰信息不全时的概率化推演与大事反推校时。

场景与策略：
- 时辰未知：遍历十二时辰排 12 盘，跨盘提取稳定结论与
  多数结论（高概率），分歧项如实列出；
- 时段模糊（"上午/傍晚"）：映射候选时辰子集，缩小遍历范围；
- 日期模糊（"十五还是十六记不清"）：候选日逐日排盘；
- 大事反推校时：用户给出已发生大事（年份+类型），对每个候选盘检验
  该年对应分域的吉凶是否吻合，按吻合度排序给出推荐时辰与置信度。

完全确定性：同输入输出恒定。所有结论附候选数与置信口径，不作绝对化保证。
"""
import re

try:
    from . import pillar as P
    from . import analysis as A
    from . import dayun as D
    from . import fortune as F
    from . import elements as E
    from .calendar_cn import GAN, ZHI
except ImportError:
    import pillar as P  # type: ignore
    import analysis as A  # type: ignore
    import dayun as D  # type: ignore
    import fortune as F  # type: ignore
    import elements as E  # type: ignore
    from calendar_cn import GAN, ZHI  # type: ignore

# ---------------------------------------------------------------- 时段词 → 时辰

# 口语时段 → 候选时辰支序
# （支序时段：子23-1 丑1-3 寅3-5 卯5-7 辰7-9 巳9-11 午11-13
#    未13-15 申15-17 酉17-19 戌19-21 亥21-23）
TIME_RANGE_WORDS = {
    "凌晨": [0, 1, 2], "清晨": [3], "早上": [3, 4], "早晨": [3, 4],
    "上午": [5, 6], "中午": [6], "午后": [7], "下午": [7, 8, 9],
    "傍晚": [9], "黄昏": [9], "晚上": [10, 11], "夜里": [11, 0],
    "夜晚": [10, 11], "半夜": [0], "深夜": [0, 1],
}
SHICHEN_NAMES = ["子时", "丑时", "寅时", "卯时", "辰时", "巳时",
                 "午时", "未时", "申时", "酉时", "戌时", "亥时"]
SHICHEN_CENTER_HOUR = [0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22]


def candidate_shichens(text):
    """从口语里提取候选时辰支序；无时段词返回 None（=全遍历）。"""
    if not text:
        return None
    t = re.sub(r"\s+", "", text)
    m = re.search(r"([子丑寅卯辰巳午未申酉戌亥])时", t)
    if m:
        return ["子丑寅卯辰巳午未申酉戌亥".index(m.group(1))]
    hits = []
    for w, zs in TIME_RANGE_WORDS.items():
        if w in t:
            hits.extend(zs)
    if hits:
        return sorted(set(hits))
    if any(k in t for k in ("不知道", "不清楚", "忘了", "没记", "不确定")):
        return None
    return None


# ---------------------------------------------------------------- 大事解析

# 事件类型 → (分域, 方向)；move 用驿马标志判定
EVENT_KINDS = {
    "结婚": ("marriage", "+"), "领证": ("marriage", "+"),
    "恋爱": ("marriage", "+"), "订婚": ("marriage", "+"),
    "分手": ("marriage", "-"), "离婚": ("marriage", "-"),
    "生子": ("children", "+"), "添丁": ("children", "+"),
    "生娃": ("children", "+"), "怀孕": ("children", "+"),
    "升职": ("career", "+"), "加薪": ("career", "+"),
    "考上": ("career", "+"), "升学": ("career", "+"),
    "入职": ("career", "+"), "失业": ("career", "-"),
    "降职": ("career", "-"), "被裁": ("career", "-"),
    "离职": ("career", "-"),
    "发财": ("wealth", "+"), "中奖": ("wealth", "+"),
    "大赚": ("wealth", "+"), "破财": ("wealth", "-"),
    "亏钱": ("wealth", "-"), "被骗": ("wealth", "-"),
    "大病": ("health", "-"), "手术": ("health", "-"),
    "住院": ("health", "-"), "车祸": ("health", "-"),
    "搬家": ("move", ""), "迁动": ("move", ""),
    "出国": ("move", ""), "换城市": ("move", ""),
}


def parse_events(text):
    """解析大事年表：'2018年结婚，2020生子' → [(2018, '结婚', ('marriage','+'))]。"""
    out = []
    if not text:
        return out
    for m in re.finditer(r"(\d{4})\s*年?\s*([^，,；;\d]{1,6})", text):
        year = int(m.group(1))
        frag = m.group(2)
        for kw, kind in EVENT_KINDS.items():
            if kw in frag:
                out.append((year, kw, kind))
                break
    return out


# ---------------------------------------------------------------- 候选盘构建

def build_candidates(name, gender, year, month, day, calendar="solar",
                     leap=False, city_name=None, zhi_list=None, days=None,
                     hour=None, minute=0, zishi="midnight"):
    """构建候选盘列表。

    zhi_list：候选时辰支序（None=12时辰全遍历，除非给了确定 hour）；
    days：候选日列表（与时辰候选做笛卡尔积，上限 24 盘）。
    """
    if days:
        day_list = days
    else:
        day_list = [day]
    if hour is not None:
        combos = [(d, P.hour_zhi_index(hour), hour) for d in day_list]
    elif zhi_list:
        combos = [(d, z, SHICHEN_CENTER_HOUR[z]) for d in day_list
                  for z in zhi_list]
    else:
        combos = [(d, z, SHICHEN_CENTER_HOUR[z]) for d in day_list
                  for z in range(12)]
    combos = combos[:24]
    cands = []
    for d, z, h in combos:
        ch = P.build_chart(name, gender, year, month, d, h, minute,
                           calendar=calendar, leap=leap, city_name=city_name,
                           zishi=zishi)
        ann = A.analyze(ch)
        cands.append({
            "label": (f"{month}月{d}日 {SHICHEN_NAMES[z]}"
                      if days else SHICHEN_NAMES[z]),
            "day": d, "zhi": z, "hour": h,
            "chart": ch, "ann": ann,
            "day_gz": ch.gz_names[2],
            "use": ann["yongshen"]["use"],
            "strength": ann["strength"]["label"],
            "strength_score": ann["strength"]["score"],
            "pattern": ann["pattern"]["name"],
        })
    return cands


# ---------------------------------------------------------------- 跨盘稳定结论

def _tally(cands, key):
    from collections import Counter
    c = Counter(x[key] for x in cands)
    top, n = c.most_common(1)[0]
    return top, n, len(cands)


def stable_conclusions(cands):
    """跨候选盘稳定性：全部一致=稳定结论，≥2/3=高概率，其余=分歧。"""
    n = len(cands)
    out = {"definite": [], "likely": [], "divergent": []}
    for key, label in (("use", "用神五行"), ("strength", "旺衰"),
                       ("pattern", "格局")):
        top, cnt, total = _tally(cands, key)
        if cnt == total:
            out["definite"].append(f"{label}={top}（{total}盘全一致）")
        elif cnt * 3 >= total * 2:
            out["likely"].append(f"{label}={top}（{cnt}/{total}盘）")
        else:
            detail = {}
            for c_ in cands:
                detail.setdefault(c_[key], []).append(c_["label"])
            txt = "；".join(f"{k}：{'、'.join(v[:3])}{'…' if len(v) > 3 else ''}"
                            for k, v in sorted(detail.items(),
                                               key=lambda x: -len(x[1])))
            out["divergent"].append(f"{label}存分歧（{txt}）")
    return out


# ---------------------------------------------------------------- 大事反推校时

def _event_hit(cand, year, kind):
    dom, sign = kind
    ch, ann = cand["chart"], cand["ann"]
    runs = D.calc_dayun(ch)[1]
    e = F.year_entry(ch, ann, year, runs)
    if dom == "move":
        ym_zhi = D.liunian_gz(year) % 12
        for b in (ann["branches"][0], ann["branches"][2]):
            ma = E.SHENSHA_TABLES["驿马"][E._sanhe_group(b)]
            if ym_zhi == ma or E.LIU_CHONG(ym_zhi, ma):
                return True, e["total"]
        return False, e["total"]
    sc = e["scores"][dom]
    hit = sc >= 66 if sign == "+" else sc <= 42
    return hit, sc


def reverse_verify(cands, events):
    """大事反推：返回 [{label, shichen, hits, total, detail}] 按命中排序。"""
    rows = []
    for cand in cands:
        hits = 0
        detail = []
        for year, kw, kind in events:
            hit, sc = _event_hit(cand, year, kind)
            if hit:
                hits += 1
            detail.append(f"{year}{kw}{'✓' if hit else '✗'}({sc}分)")
        rows.append({"label": cand["label"], "shichen": cand["label"],
                     "day_gz": cand["day_gz"], "hits": hits,
                     "use": cand["use"], "detail": "；".join(detail)})
    rows.sort(key=lambda r: (-r["hits"], r["label"]))
    for i, r in enumerate(rows):
        r["rank"] = i + 1
    return rows


# ---------------------------------------------------------------- 主入口

def fuzzy_report(name, gender, year, month, day, calendar="solar", leap=False,
                 city_name=None, period_text=None, days=None, hour=None,
                 minute=0, events_text=None, zishi="midnight"):
    """模糊推演主入口：候选盘 → 稳定结论 → 大事反推 → 置信声明。"""
    zhi_list = candidate_shichens(period_text) if hour is None else None
    if hour is None and zhi_list is None and not days:
        zhi_list = list(range(12))
    cands = build_candidates(name, gender, year, month, day, calendar, leap,
                             city_name, zhi_list=zhi_list, days=days,
                             hour=hour, minute=minute, zishi=zishi)
    stable = stable_conclusions(cands)
    events = parse_events(events_text)
    ranking = reverse_verify(cands, events) if events else None
    recommended = None
    confidence = "低"
    if ranking:
        top = ranking[0]
        second_hits = ranking[1]["hits"] if len(ranking) > 1 else -1
        if top["hits"] == len(events) and top["hits"] > second_hits:
            confidence = "高" if len(events) >= 2 else "中"
            recommended = top
        elif top["hits"] > 0 and top["hits"] > second_hits:
            confidence = "中"
            recommended = top
        elif top["hits"] == second_hits:
            confidence = "低（多候选并列，需更多大事佐证）"
    scope = ("时段『" + period_text + "』→ " +
             "、".join(c["label"] for c in cands)) if period_text else None
    return {"candidates": cands, "n": len(cands), "stable": stable,
            "events": events, "ranking": ranking,
            "recommended": recommended, "confidence": confidence,
            "scope": scope,
            "disclaimer": "模糊推演为概率化参考：时辰/日期不同结论会变，"
                          "请以稳定结论为主，分歧结论待确认生辰后再细看。"}


# ---------------------------------------------------------------- 报告章节

def md_fuzzy_section(fz):
    """Markdown 章节行列表。"""
    L = ["## 十六、模糊推演（生辰信息不全）", ""]
    L.append(f"> 共推演 **{fz['n']} 个候选盘**"
             + (f"（{fz['scope']}）" if fz["scope"] else "")
             + "；结论按跨盘稳定性分级。")
    L.append("")
    st = fz["stable"]
    if st["definite"]:
        L.append("**稳定结论（所有候选盘一致）**：")
        for x in st["definite"]:
            L.append(f"- {x}")
        L.append("")
    if st["likely"]:
        L.append("**高概率结论（≥2/3 候选盘一致）**：")
        for x in st["likely"]:
            L.append(f"- {x}")
        L.append("")
    if st["divergent"]:
        L.append("**分歧项（取决于时辰/日期，需确认后细看）**：")
        for x in st["divergent"]:
            L.append(f"- {x}")
        L.append("")
    if fz["ranking"]:
        L.append("**大事反推校时**（按吻合度排序，前5名）：")
        L.append("")
        L.append("| 名次 | 候选 | 日柱 | 用神 | 命中 | 逐事核对 |")
        L.append("|---|---|---|---|---|---|")
        for r in fz["ranking"][:5]:
            L.append(f"| {r['rank']} | {r['label']} | {r['day_gz']} | "
                     f"{r['use']} | {r['hits']}/{len(fz['events'])} | "
                     f"{r['detail']} |")
        L.append("")
        if fz["recommended"]:
            r = fz["recommended"]
            L.append(f"**推荐时辰：{r['label']}**（置信度{fz['confidence']}，"
                     f"命中 {r['hits']}/{len(fz['events'])} 件大事）")
        else:
            L.append(f"**暂无法推荐**（置信度{fz['confidence']}）："
                     "候选并列，建议再补充一两件有年份的大事。")
        L.append("")
    L.append(f"> {fz['disclaimer']}")
    L.append("")
    return L
