# -*- coding: utf-8 -*-
"""内置党史/党政知识库的读取层。

这里只提供"查得到"的能力，不提供"写得对"的保证：凡是带 verify 标记的条目，
调用方在把它写进成品材料之前，必须用采集到的原文核对。check_verify() 会把
待核对清单一次性列出来，生成器应当在输出前调用它并把结果写进材料末尾的
"待核对项"附录——让使用者看见风险，而不是替他拍板。
"""
import re

from .util import KNOWLEDGE_DIR, parse_date, read_json, today_cn

_CACHE = {}
_MISSING = []

_FILES = ("timeline", "congresses", "spirits", "regulations", "terms",
          "organisation", "calendar", "videos")


def load(name):
    """读取 knowledge/<name>.json，带缓存。文件缺失不抛错，返回 {} 并记入
    missing()——知识包随领域数据包下发，没导入时引擎要能用（查不到就是查不到，
    生成器如实写 gaps），不能整条流水线炸掉。"""
    if name in _CACHE:
        return _CACHE[name]
    data = read_json(KNOWLEDGE_DIR / f"{name}.json")
    if data is None:
        if name not in _MISSING:
            _MISSING.append(name)
        return {}
    _CACHE[name] = data
    return data


def missing():
    """哪些知识文件还没导入（按发现顺序）。"""
    return sorted(_MISSING)


def reset_cache():
    _CACHE.clear()
    _MISSING.clear()


def available():
    """当前装了哪些知识文件（缺失的不报错，只如实反映）。"""
    out = {}
    for n in _FILES:
        p = KNOWLEDGE_DIR / f"{n}.json"
        out[n] = p.is_file()
    return out


# ---------------------------------------------------------------- 时间轴

def timeline(start=None, end=None, limit=None, period=None):
    """按日期区间/时期取党史事件。日期用 YYYY-MM-DD 或 YYYY。"""
    events = load("timeline").get("events") or []
    lo = _norm_date(start)
    hi = _norm_date(end, upper=True)
    out = []
    for e in events:
        d = _norm_date(e.get("date") or e.get("year"))
        if d is None:
            continue
        if lo and d < lo:
            continue
        if hi and d > hi:
            continue
        if period and period not in (e.get("period") or ""):
            continue
        row = dict(e)
        row["_date"] = d
        out.append(row)
    out.sort(key=lambda r: r["_date"])
    if limit:
        out = out[:limit]
    return out


def _norm_date(v, upper=False):
    if v is None:
        return None
    s = str(v).strip()
    if re.fullmatch(r"\d{4}", s):
        return f"{s}-12-31" if upper else f"{s}-01-01"
    d = parse_date(s)
    return d or (s if re.fullmatch(r"\d{4}-\d{2}", s) else None)


def timeline_search(query, limit=10):
    """在时间轴里按关键词找事件（标题+详情）。"""
    q = re.sub(r"\s+", "", str(query or "")).lower()
    if not q:
        return []
    scored = []
    for e in load("timeline").get("events") or []:
        blob = f"{e.get('title','')}{e.get('detail','')}{e.get('period','')}".lower()
        hits = sum(1 for t in _bigrams(q) if t in blob)
        if hits:
            scored.append((hits, e))
    scored.sort(key=lambda x: -x[0])
    return [e for _, e in scored[:limit]]


def _bigrams(s):
    s = re.sub(r"[^\w\u4e00-\u9fff]", "", s)
    if len(s) <= 2:
        return [s] if s else []
    return [s[i:i + 2] for i in range(len(s) - 1)]


def periods():
    return load("timeline").get("periods") or []


def anniversary(event_year, base_year=None):
    """算周年数。写'建党105周年'这类表述前必须用它，不要手算。"""
    try:
        return int(base_year or today_cn()[:4]) - int(event_year)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- 党代会

def congresses():
    return load("congresses").get("congresses") or []


def congress(no=None, abbr=None, name=None):
    """按届次号、简称或名称查党代会。查不到返回 None，不猜。"""
    for c in congresses():
        if no is not None and str(c.get("no")) == str(no):
            return c
        if abbr and abbr in (c.get("abbr") or ""):
            return c
        if name and (name in (c.get("name") or "") or name in (c.get("abbr") or "")):
            return c
    return None


def latest_congress():
    cs = [c for c in congresses() if str(c.get("no", "")).isdigit()]
    return max(cs, key=lambda c: int(c["no"])) if cs else None


# ---------------------------------------------------------------- 精神谱系

def party_building_spirit():
    return load("spirits").get("party_building_spirit") or {}


def spirits():
    return load("spirits").get("spirits") or []


def spirit(name):
    """按名称查精神。支持去掉'精神'二字后匹配。"""
    key = re.sub(r"精神$", "", str(name or "").strip())
    if not key:
        return None
    pbs = party_building_spirit()
    if pbs and key and key in (pbs.get("name") or ""):
        return pbs
    for s in spirits():
        nm = re.sub(r"精神$", "", s.get("name") or "")
        if key == nm or key in (s.get("name") or ""):
            return s
    return None


# ---------------------------------------------------------------- 党内法规

def regulations():
    return load("regulations").get("documents") or []


def regulation_cats():
    return load("regulations").get("categories") or []


def study_campaigns():
    return load("regulations").get("study_campaigns") or []


def find_regulation(query, cat=None):
    """按名称关键词查党内法规，返回所有命中（同名文件可能有多个版本）。"""
    q = re.sub(r"[\s《》]", "", str(query or ""))
    out = []
    for d in regulations():
        if cat and d.get("cat") != cat:
            continue
        nm = re.sub(r"[\s《》]", "", d.get("name") or "")
        if q and (q in nm or nm in q):
            out.append(d)
    return out


# ---------------------------------------------------------------- 组织生活

def organisation(key=None):
    data = load("organisation")
    if not key:
        return data
    return data.get(key)


def san_hui_yi_ke():
    return (load("organisation").get("san_hui_yi_ke") or {}).get("items") or []


def organisational_life(key=None):
    rows = load("organisation").get("organisational_life") or []
    if not key:
        return rows
    for r in rows:
        if r.get("key") == key or key in (r.get("name") or ""):
            return r
    return None


def developing_stages():
    return (load("organisation").get("developing_members") or {}).get("stages") or []


# ---------------------------------------------------------------- 日历

def calendar_nodes(kind=None, month=None):
    """取日历节点。month 传 1-12，只筛 fixed。"""
    data = load("calendar")
    if kind == "recurring":
        return data.get("recurring") or []
    if kind == "lunar":
        return data.get("lunar") or []
    rows = data.get("fixed") or []
    if month:
        mm = f"{int(month):02d}"
        rows = [r for r in rows if str(r.get("date", "")).startswith(mm + "-")]
    return rows


def month_plan(year, month):
    """某个月要做哪些事：固定纪念日 + 周期性组织生活 + 当月重点提示。"""
    data = load("calendar")
    nodes = calendar_nodes(month=month)
    recur = data.get("recurring") or []
    hints = data.get("planning_hints") or {}
    extra = []
    if month == 7:
        extra.append(hints.get("july_focus", ""))
    if month == 12:
        extra.append(hints.get("year_end_focus", ""))
    if month == 1:
        extra.append(hints.get("year_begin_focus", ""))
    return {
        "year": int(year), "month": int(month),
        "anniversaries": [dict(n, _year=str(year)) for n in nodes],
        "recurring": recur,
        "focus": [x for x in extra if x],
        "monthly_template": hints.get("monthly_template") or [],
        "note": "节点只有月-日，没有起始年份；要写'第 N 周年'必须先用 anniversary() 配上"
                "已核实的起始年份，不要在这里推算。",
    }


# ---------------------------------------------------------------- 视频

def video_columns(topic=None, site_id=None, limit=None):
    """视频栏目注册表。返回栏目页，具体视频链接必须实时抓取。"""
    cols = load("videos").get("columns") or []
    if site_id:
        cols = [c for c in cols if c.get("site_id") == site_id]
    if topic:
        t = str(topic)
        cols = [c for c in cols
                if t in (c.get("name") or "") or any(t in x for x in (c.get("topic") or []))]
    cols = sorted(cols, key=lambda c: (c.get("priority") or 9, -(c.get("verified_video_count") or 0)))
    return cols[:limit] if limit else cols


def video_link_patterns():
    return load("videos").get("link_patterns") or {}


def video_rules():
    r = load("videos").get("_rule")
    return r if isinstance(r, list) else [r]


# ---------------------------------------------------------------- 待核对

def check_verify(only=None):
    """列出所有 verify=true 的条目，生成器应把它们写进材料的'待核对'附录。"""
    out = []
    files = only or ["congresses", "spirits", "regulations", "timeline", "organisation", "calendar"]
    for n in files:
        try:
            data = load(n)
        except FileNotFoundError:
            continue
        _walk_verify(data, n, "", out)
    return out


def _walk_verify(node, fname, path, out):
    if isinstance(node, dict):
        if node.get("verify"):
            label = node.get("name") or node.get("title") or node.get("term") or node.get("date") or path
            out.append({"file": fname, "path": path or "(root)", "label": str(label),
                        "note": node.get("note") or ""})
        for k, v in node.items():
            if k.startswith("_"):
                continue
            _walk_verify(v, fname, f"{path}.{k}" if path else k, out)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _walk_verify(v, fname, f"{path}[{i}]", out)


def stats():
    out = {"files": {}}
    for n, ok in available().items():
        if not ok:
            continue
        try:
            d = load(n)
        except FileNotFoundError:
            continue
        cnt = 0
        for k, v in d.items():
            if isinstance(v, list):
                cnt += len(v)
            elif isinstance(v, dict):
                cnt += 1
        out["files"][n] = cnt
    out["verify_pending"] = len(check_verify())
    out["events"] = len(load("timeline").get("events") or []) if available().get("timeline") else 0
    out["congresses"] = len(congresses()) if available().get("congresses") else 0
    out["spirits"] = len(spirits()) + (1 if party_building_spirit() else 0) if available().get("spirits") else 0
    out["regulations"] = len(regulations()) if available().get("regulations") else 0
    out["canonical_terms"] = len(load("terms").get("canonical") or []) if available().get("terms") else 0
    out["video_columns"] = len(video_columns()) if available().get("videos") else 0
    return out
