# -*- coding: utf-8 -*-
"""党建日历：把知识包里的节点排成某一年可执行的安排表，并导出 ICS。

三条硬规矩：
1. 农历节点（春节、端午、中秋）的公历日期逐年变动，这里**只登记不换算**——
   换算要靠当年万年历，机器按固定偏移猜出来的日期一旦写进通知就是事故。
2. "第 N 周年"只认 calendar.json 里的结构化年份字段（event_year / established_year），
   且标记 verify 的条目要提示回查权威表述。
3. 周期性工作（主题党日、支委会……）的具体日期由支部确定。DEFAULT_PLANS 给出的是
   **建议值**，排进日历的条目一律带 needs_confirmation，不能被当成已定事项。
"""
import re

from core import knowledge as K
from core import store
from core.util import today_cn, now_cn, parse_date

_MONTHLY = re.compile(r"每月")
_QUARTERLY = re.compile(r"每季度|每季")
_ANNUAL = re.compile(r"每年|年初|年末")

# 建议排期：月内日 / 月份。都是"建议"，使用者改一次就固定下来了。
DEFAULT_PLANS = {
    "themed_day": {"day": 10},
    "branch_committee": {"day": 5},
    "party_group": {"day": 12},
    "party_dues": {"day": 8},
    "member_meeting": {"quarter_month": 3, "day": 20},
    "party_lesson": {"quarter_month": 3, "day": 25},
    "ideology_report": {"quarter_month": 3, "day": 28},
    "study_group": {"day": 18},
    "organisational_life": {"month": 12, "day": 20},
    "democratic_appraisal": {"month": 12, "day": 25},
    "secretary_lecture": {"month": 7, "day": 1},
    "work_summary": {"month": 12, "day": 15},
    "annual_plan": {"month": 1, "day": 15},
    "two_sessions": {"month": 3, "day": 5},
}


def _days_in_month(year, month):
    if month == 2:
        return 29 if (year % 4 == 0 and year % 100 != 0) or year % 400 == 0 else 28
    return 31 if month in (1, 3, 5, 7, 8, 10, 12) else 30


def _iso(year, month, day):
    day = int(day or 1)
    return f"{int(year):04d}-{int(month):02d}-{int(max(1, min(day, _days_in_month(year, month)))):02d}"


def _coerce_month(m):
    """"七"、""、13 这类没法排月份的输入直接丢：一个脏月份让整个日历崩掉不值。"""
    try:
        n = int(m)
    except (TypeError, ValueError):
        return None
    return n if 1 <= n <= 12 else None


def _weekday_cn(datestr):
    import datetime
    try:
        y, m, d = [int(x) for x in datestr.split("-")]
        return "星期" + "一二三四五六日"[datetime.date(y, m, d).weekday()]
    except Exception:
        return ""


def _node_text(node):
    return " ".join([str(node.get(k, "")) for k in ("name", "party_angle", "type")])


def _node_keywords(node):
    """节点名去掉年份类标点，当作检索词。"""
    name = re.sub(r"[（(][^）)]*[）)]", "", str(node.get("name") or ""))
    out = [name]
    for kw in ("党史", "纪律", "作风", "乡村", "安全", "法治", "生态", "青年", "双拥",
               "扶贫", "国庆", "建党", "宪法", "学习", "烈士", "妇女"):
        if kw in _node_text(node):
            out.append(kw)
    return [x for x in out if x]


def _materials(node, limit=2):
    """给节点配素材：只从本地素材库检索，检索不到就留空并在 gaps 里说明。"""
    hits = []
    for kw in _node_keywords(node)[:3]:
        for iid, _score, row in store.search(kw, limit=limit * 2, need_fulltext=True):
            if any(h["id"] == iid for h in hits):
                continue
            hits.append({"id": iid, "title": row.get("title"),
                         "source": row.get("source_name"), "published": row.get("published"),
                         "url": row.get("url")})
            if len(hits) >= limit:
                break
        if len(hits) >= limit:
            break
    return hits


def _anniversary(node, year):
    """周年数只认结构化字段。返回 [(说法, 依据)]，没有字段就没有说法。"""
    out = []
    ev, est = node.get("event_year"), node.get("established_year")
    if ev:
        n = K.anniversary(ev, year)
        if n and n > 0:
            out.append((f"{node['name']}{n}周年", f"事件年 {ev}，{year}-{ev}={n}"))
    if est:
        n = year - int(est) + 1
        if n > 0:
            out.append((f"第{n}个{node['name']}", f"法定设立年 {est}，{year}-{est}+1={n}"))
    return out


def _fixed_entries(year, months, with_materials, max_materials):
    rows = []
    for node in K.calendar_nodes("fixed"):
        mm = re.match(r"^(\d{2})-(\d{2})$", str(node.get("date") or ""))
        if not mm:
            continue
        month, day = int(mm.group(1)), int(mm.group(2))
        if months and month not in months:
            continue
        date = _iso(year, month, day)
        anns = _anniversary(node, year)
        row = {
            "date": date, "kind": "节点", "name": node.get("name"),
            "type": node.get("type"), "party_angle": node.get("party_angle"),
            "anniversaries": [a[0] for a in anns],
            "anniversary_basis": [f"{s} ← {b}" for s, b in anns],
            "verify": bool(node.get("verify")),
            "weekday": _weekday_cn(date),
            "export": True,
        }
        if with_materials:
            row["materials"] = _materials(node, max_materials)
        rows.append(row)
    return sorted(rows, key=lambda r: r["date"])


def _duty_frequency(item):
    text = str(item.get("frequency") or "")
    if _MONTHLY.search(text):
        return "monthly"
    if _QUARTERLY.search(text):
        return "quarterly"
    if _ANNUAL.search(text):
        m = re.search(r"(\d{1,2})月", text)
        return "annual" + (f":{int(m.group(1))}" if m else "")
    return "unschedulable"


def _duty_entries(year, items, months, plans):
    """把周期性工作按建议排期铺成日期条目。"""
    rows = []
    for item in items:
        key = item.get("key")
        freq = _duty_frequency(item)
        plan = dict(plans.get(key) or DEFAULT_PLANS.get(key) or {})
        if freq.startswith("annual:") and "month" not in plan:
            plan["month"] = int(freq.split(":")[1])
        if freq == "unschedulable" or not plan:
            rows.append({"date": "", "kind": "关注", "name": item.get("name"),
                         "frequency": item.get("frequency"), "output": item.get("output"),
                         "export": False,
                         "note": "无固定日期，需按实际通知安排"})
            continue
        if freq == "monthly":
            spans = list(months)
        elif freq == "quarterly":
            spans = sorted({(m - 1) // 3 + 1 for m in months})
        else:
            spans = [plan.get("month") or 12]
        for span in spans:
            if freq == "quarterly":
                # 季度内挑哪个月：quarter_month 是季内序号（1=首月）。用户只要 7 月时，
                # 党课/党员大会必须落在 7 月，不能按"季末"推到 9 月后整条消失。
                qmonths = [m for m in range((span - 1) * 3 + 1, (span - 1) * 3 + 4)
                           if m in months]
                if not qmonths:
                    continue
                idx = max(0, min(len(qmonths) - 1, int(plan.get("quarter_month") or 3) - 1))
                month = qmonths[idx]
            else:
                month = span
                if month not in months:
                    continue
            date = _iso(year, month, int(plan.get("day") or 1))
            rows.append({"date": date, "kind": "工作", "name": item.get("name"),
                         "frequency": item.get("frequency"), "output": item.get("output"),
                         "weekday": _weekday_cn(date),
                         "needs_confirmation": not plans.get(key),
                         "export": True})
    return sorted(rows, key=lambda r: (r["date"] or "9999", r["name"] or ""))


def _normalize_plans(plans, recur):
    """把 plans 归一成 {key: {...}}。

    直接 plans.get(key) 假设了它是字典，但调用方常常只给一串名字（"主题党日"），
    那样会在生成日历时抛 AttributeError。名字要按周期性工作表反查回 key，
    查不到的忽略——用户点名的项目多半已经出现在固定节点里。
    """
    if isinstance(plans, dict):
        return plans
    by_name = {}
    for item in recur or []:
        for alias in (item.get("key"), item.get("name")):
            if alias:
                by_name[str(alias)] = item.get("key")
    out = {}
    for p in plans or []:
        if isinstance(p, dict):
            key = by_name.get(str(p.get("key") or p.get("name") or ""))
            if key:
                out[key] = {k: v for k, v in p.items() if k in ("day", "month", "date", "frequency")}
            continue
        key = by_name.get(str(p or "").strip())
        if key:
            out.setdefault(key, {})
    return out


def build_calendar(year=None, months=None, org="", theme="", plans=None,
                   with_materials=True, max_materials=2, activities=None):
    """生成某一年（或指定几个月）的党建日历。

    plans 传 {key: {"day": N}} 或 {key: {"month": M, "day": N}} 覆盖建议排期；
    也接受 ["主题党日", "党课"] 这种只点名要做哪几项的写法（CLI/MCP 走的就是这条）。
    activities 传调用方已确定的具体安排 [{date, name, note}]，直接并入。
    """
    year = int(year or today_cn()[:4])
    months = sorted({m for m in (_coerce_month(x) for x in (months or [])) if m}) or list(range(1, 13))

    entries = _fixed_entries(year, months, with_materials, max_materials)
    recur = K.calendar_nodes("recurring")
    plans = _normalize_plans(plans, recur)
    entries += _duty_entries(year, recur, months, plans)

    custom = []
    for act in (activities or []):
        raw = str(act.get("date") or act.get("day") or "")
        date = parse_date(raw) or (raw if len(raw) == 10 and raw[:4].isdigit() else "")
        if len(date) == 10 and date[:4].isdigit():
            custom.append({"date": date, "kind": "自定", "name": act.get("name") or "自定义安排",
                           "note": act.get("note", ""), "weekday": _weekday_cn(date), "export": True})
    entries += custom

    lunar = []
    for node in K.calendar_nodes("lunar"):
        lunar.append({"lunar": node.get("lunar"), "name": node.get("name"),
                      "party_angle": node.get("party_angle"),
                      "reason": "农历节日的公历日期逐年变动，需查当年万年历后手工填入，"
                                "本工具不猜测——猜错就会把通知发到错误的日子。"})

    no_material = [e for e in entries if e.get("kind") == "节点" and with_materials
                   and not e.get("materials")]
    gaps = [
        f"农历节点 {len(lunar)} 个未排入日期：{('、'.join(x['name'] for x in lunar[:6]))}"
        if lunar else "",
        "以下周期性工作没有按建议排期生成日期，需支部确认固定日："
        + "、".join(e["name"] for e in entries if e.get("kind") == "关注")
        if any(e.get("kind") == "关注" for e in entries) else "",
        f"{len([e for e in entries if e.get('needs_confirmation')])} 条工作日程用的是建议日期，"
        "已在导出文件里标注【待确认】，采用前请改为支部实际固定日。"
        if any(e.get("needs_confirmation") for e in entries) else "",
        f"以下节点在本地素材库里检索不到对应材料，需补采：{('、'.join(e['name'] for e in no_material[:8]))}"
        if no_material else "",
        "标注 verify 的节点在写'第 N 个/周年'表述前，"
        "必须与权威来源的现行表述核对。" if any(e.get("verify") for e in entries) else "",
    ]

    focus = (K.load("calendar").get("planning_hints") or {})
    cal = {
        "year": year, "months": months, "org": org, "theme": theme,
        "created_at": now_cn(), "mode": "extractive+planning",
        "entries": entries,
        "lunar_pending": lunar,
        "focus": {k: focus.get(k) for k in ("monthly_template", "july_focus",
                                            "year_end_focus", "year_begin_focus") if focus.get(k)},
        "gaps": [g for g in gaps if g],
        "stats": {
            "entries": len(entries),
            "nodes": len([e for e in entries if e.get("kind") == "节点"]),
            "duties": len([e for e in entries if e.get("kind") == "工作"]),
            "custom": len(custom),
            "with_materials": len([e for e in entries if e.get("materials")]),
            "pending_lunar": len(lunar),
            "needs_confirmation": len([e for e in entries if e.get("needs_confirmation")]),
        },
    }
    cal["by_month"] = _by_month(cal)
    return cal


def _by_month(cal):
    out = {}
    for e in cal["entries"]:
        m = int(e["date"][5:7]) if e.get("date") else 0
        out.setdefault(m, []).append(e)
    return dict(sorted(out.items()))


def save(cal, rid=None):
    return store.save_record("calendar", dict(cal, id=rid or "",
                                              title=f"{cal.get('year')}年党建日历"
                                                    f"{'（' + cal.get('org') + '）' if cal.get('org') else ''}"))


def load(rid):
    return store.get_record("calendar", rid)


def to_markdown(cal):
    L = [f"# {cal.get('year')}年党建日历", ""]
    head = [x for x in [cal.get("org"), cal.get("theme")] if x]
    if head:
        L.append("｜".join(head))
        L.append("")
    L.append(f"> 生成时间 {cal.get('created_at','')}。节点来自内置党建日历库（"
             f"共 {cal['stats'].get('nodes')} 条日期化节点）；工作日程为按频次铺开的建议排期。")
    L.append("")

    if cal.get("focus", {}).get("monthly_template"):
        L += ["## 每月固定动作模板", ""] + [f"- {x}" for x in cal["focus"]["monthly_template"]] + [""]
    for key, label in (("july_focus", "七一重点"), ("year_begin_focus", "年初重点"),
                       ("year_end_focus", "年末重点")):
        if cal.get("focus", {}).get(key):
            L.append(f"- **{label}**：{cal['focus'][key]}")
    if any(x in cal.get("focus", {}) for x in ("july_focus", "year_begin_focus", "year_end_focus")):
        L.append("")

    L += ["## 分月安排", ""]
    for m, rows in (cal.get("by_month") or {}).items():
        if m == 0:
            continue
        L.append(f"### {cal['year']}年{m}月")
        L.append("")
        L.append("| 日期 | 星期 | 类别 | 事项 | 周年表述 | 可用素材 |")
        L.append("|---|---|---|---|---|---|")
        for e in rows:
            mats = "；".join(f"[{x['title']}]({x['url']})" for x in (e.get("materials") or [])[:2]) or "—"
            ann = "；".join(e.get("anniversaries") or []) or "—"
            name = e.get("name") or ""
            if e.get("needs_confirmation"):
                name += "【待确认】"
            flag = " ⚠" if e.get("verify") else ""
            extra = e.get("party_angle") or e.get("frequency") or e.get("note") or ""
            L.append(f"| {e.get('date') or '—'} | {e.get('weekday') or '—'} | {e.get('kind')} | "
                     f"{name}{flag}<br>{extra} | {ann} | {mats} |")
        L.append("")

    unscheduled = [e for e in cal["entries"] if not e.get("date")]
    if unscheduled:
        L += ["## 无固定日期、需按通知安排", ""]
        for e in unscheduled:
            L.append(f"- **{e.get('name')}**：{e.get('frequency')}｜产出：{e.get('output','—')}")
        L.append("")

    if cal.get("lunar_pending"):
        L += ["## 农历节点（未排日期）", "",
              "> 这些节日的公历日期每年不同，必须查当年万年历后再填入。此处不给日期，"
              "是因为猜错会把活动安排到错误的日子。", ""]
        for x in cal["lunar_pending"]:
            L.append(f"- **{x['name']}**（{x['lunar']}）：{x.get('party_angle','')}")
        L.append("")

    if cal.get("gaps"):
        L += ["## ⚠ 待补 / 待确认", ""] + [f"- {g}" for g in cal["gaps"]] + [""]

    basis = [e["anniversary_basis"] for e in cal["entries"] if e.get("anniversary_basis")]
    if basis:
        L += ["## 周年表述依据", "", "> 每一条都能回查算法与年份来源，未列出的表述不要写。", ""]
        for group in basis:
            for b in group:
                L.append(f"- {b}")
        L.append("")
    return "\n".join(L)


def _ics_escape(text):
    return (str(text or "").replace("\\", "\\\\").replace(";", "\\;")
            .replace(",", "\\,").replace("\n", "\\n"))


def _fold(line):
    """RFC 5545 要求行长按 octet 计，超过 75 必须折行。中文 UTF-8 占 3 字节，
    按字符数折会留隐患，所以这里按字节累加。"""
    if len(line.encode("utf-8")) <= 75:
        return line
    out, cur, limit = [], "", 75
    for ch in line:
        if len((cur + ch).encode("utf-8")) > limit:
            out.append(cur)
            cur = ch
            limit = 74          # 续行带一个前导空格：满 75 字节的内容段会变成 76 字节行
        else:
            cur += ch
    out.append(cur)
    return "\r\n ".join(out)


def to_ics(cal, path=None, product="dangjian-material-studio"):
    """导出 ICS。只导出日期确定的条目——农历节点不进日历文件，因为日期本身没换算出来。

    建议排期的条目照常导出，但 SUMMARY 带【待确认】：使用者导入手机日历后
    能一眼看出哪些要先改。
    """
    from core.util import OUTPUT_DIR, ensure_dirs
    ensure_dirs()
    stamp = today_cn().replace("-", "")
    path = path or OUTPUT_DIR / f"党建日历-{cal.get('year')}-{stamp}.ics"
    # DTSTAMP 必须是 UTC 的 Z 形式，写 +0800 会被日历客户端判成非法行整条丢掉。
    from datetime import datetime, timedelta, timezone
    dtstamp = datetime.now(timezone(timedelta(hours=8))).astimezone(timezone.utc) \
        .strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0",
             f"PRODID:-//{product}//CN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             f"X-WR-CALNAME:{_ics_escape(str(cal.get('year')) + '年党建日历')}",
             "X-WR-TIMEZONE:Asia/Shanghai"]
    count = skipped = 0
    for i, e in enumerate(cal["entries"], 1):
        if not e.get("date") or not e.get("export"):
            skipped += 1
            continue
        desc = [x for x in [e.get("party_angle"), e.get("frequency"), e.get("output"),
                            e.get("note")] if x]
        ann = "；".join(e.get("anniversaries") or [])
        if ann:
            desc.append("周年表述：" + ann)
        for m in (e.get("materials") or [])[:2]:
            desc.append(f"素材：{m.get('title')} {m.get('url')}")
        if e.get("verify"):
            desc.append("该节点标记为需核实，写表述前回查权威来源。")
        if e.get("needs_confirmation"):
            desc.append("日期为本工具建议排期，采用前请改为支部实际固定日。")
        uid = f"djcal-{cal.get('year')}-{i}-{e['date']}@{product}"
        summary = e.get("name") or "党建安排"
        summary += "【待确认】" if e.get("needs_confirmation") else ""
        if e.get("kind") == "节点":
            summary += f"（{e.get('type')}）"
        lines += ["BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{dtstamp}",
                  f"DTSTART;VALUE=DATE:{e['date'].replace('-', '')}",
                  f"SUMMARY:{_ics_escape(summary)}",
                  f"DESCRIPTION:{_ics_escape('｜'.join(desc))}",
                  f"CATEGORIES:{_ics_escape(e.get('kind'))}", "END:VEVENT"]
        count += 1
    lines += ["END:VCALENDAR", ""]
    text = "\r\n".join(_fold(x) for x in lines)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return {"path": str(path), "events": count, "skipped_no_date": skipped,
            "note": "农历节点未导出（公历日期需查当年万年历）" if cal.get("lunar_pending") else ""}


def render(cal, fmt="md", name=None):
    """fmt: md / ics / both / docx / pdf（docx、pdf 会同时给出 ics）。"""
    from core.util import OUTPUT_DIR, ensure_dirs, slug
    ensure_dirs()
    stem = slug(name or f"党建日历{cal.get('year')}", 40)
    if fmt == "ics":
        return to_ics(cal)
    text = to_markdown(cal)
    path = OUTPUT_DIR / f"{stem}-党建日历-{today_cn()}.md"
    path.write_text(text, encoding="utf-8", newline="\n")
    out = {"path": str(path), "engine": "markdown", "gaps": cal.get("gaps") or [],
           "stats": cal.get("stats")}
    if fmt in ("md", "markdown"):
        return out
    out["ics"] = to_ics(cal, OUTPUT_DIR / f"{stem}-党建日历-{today_cn()}.ics")
    if fmt in ("docx", "word", "pdf"):
        from . import docx_build
        got = docx_build.markdown_to_docx(text, OUTPUT_DIR / f"{stem}-党建日历-{today_cn()}.docx")
        if got:
            out["docx"] = got
        else:
            out["note"] = "未安装 python-docx，只给出 Markdown 与 ICS。"
    if fmt == "pdf":
        from . import pdf_build
        if out.get("docx"):
            out["pdf"] = pdf_build.from_office(
                out["docx"]["path"], str(OUTPUT_DIR / f"{stem}-党建日历-{today_cn()}.pdf"))
        else:
            out["pdf"] = {"ok": False, "error": "没有 docx 可转，PDF 需要 python-docx 或"
                                                "改用 deck_html 渲染 HTML 后用浏览器打印"}
    return out
