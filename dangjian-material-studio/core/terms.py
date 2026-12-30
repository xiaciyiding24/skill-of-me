# -*- coding: utf-8 -*-
"""规范表述检查器：用 knowledge/terms.json 扫草稿，挡住政治表述硬伤。

三级处置：
  error —— 必须改，check_or_raise() 会直接抛错，生成器不允许输出；
  warn  —— 建议改，写进材料的"文风检查"附录；
  fix   —— fix_text() 能确定性替换的（错误语序、口语化简称），可自动改。

这个模块存在的理由：正式材料里最贵的错误不是错别字，而是固定搭配的语序写反、
把规范称谓写成口语简称、拿"据统计"糊数据。这些错误模型自己看不出来，必须用辞典卡。
"""
import re

from .knowledge import load

_SEP = "、"

_CACHE = {}


def _rules():
    if "rules" not in _CACHE:
        _CACHE["rules"] = load("terms").get("style_rules") or []
    return _CACHE["rules"]


def _canonical():
    if "canon" not in _CACHE:
        _CACHE["canon"] = load("terms").get("canonical") or []
    return _CACHE["canon"]


def reset_cache():
    _CACHE.clear()


def canonical(name):
    """按术语名查规范表述条目。"""
    key = re.sub(r"\s+", "", str(name or ""))
    for c in _canonical():
        if re.sub(r"\s+", "", c.get("term", "")) == key:
            return c
    for c in _canonical():
        if key and key in c.get("term", ""):
            return c
    return None


def canonical_text(name):
    c = canonical(name)
    return c.get("text") if c else None


def title_conventions():
    return load("terms").get("title_conventions") or {}


def forbidden():
    return load("terms").get("forbidden_in_output") or []


# ---------------------------------------------------------------- 检查

def check_text(text, include_warn=True):
    """扫全文，返回 {issues, errors, warnings, clean}。

    issue 结构：{id, kind, level, matched, good, note, line, context}
    kind ∈ {wrong_form, order, style}
    """
    text = str(text or "")
    issues = []
    issues += _check_wrong_forms(text)
    issues += _check_order(text)
    issues += _check_style(text)
    if not include_warn:
        issues = [i for i in issues if i["level"] != "warn"]
    issues.sort(key=lambda i: (i["line"], {"error": 0, "warn": 1}.get(i["level"], 2)))
    errors = [i for i in issues if i["level"] == "error"]
    warnings = [i for i in issues if i["level"] == "warn"]
    return {"issues": issues, "errors": errors, "warnings": warnings,
            "errors_count": len(errors), "warnings_count": len(warnings),
            "clean": not errors}


def _locate(text, pos):
    line = text.count("\n", 0, pos) + 1
    ls = text.rfind("\n", 0, pos) + 1
    le = text.find("\n", pos)
    if le < 0:
        le = len(text)
    ctx = text[ls:le].strip()
    if len(ctx) > 90:
        head = max(0, pos - ls - 30)
        ctx = "…" + ctx[head:head + 88] + "…"
    return line, ctx


def _mk(text, rid, kind, level, m, good="", note=""):
    line, ctx = _locate(text, m.start() if hasattr(m, "start") else 0)
    return {"id": rid, "kind": kind, "level": level,
            "matched": m.group(0) if hasattr(m, "group") else str(m),
            "good": good, "note": note, "line": line, "context": ctx}


def _mask(text, frags):
    """在等长副本里把 frags 遮成 \x00，遮掉的字符数不变，位置仍与原文一一对应。"""
    chars = list(text)
    for frag in sorted({f for f in frags if len(f) >= 2}, key=len, reverse=True):
        start = 0
        while True:
            i = text.find(frag, start)
            if i < 0:
                break
            for j in range(i, min(i + len(frag), len(chars))):
                chars[j] = "\x00"
            start = i + len(frag)
    return "".join(chars)


def _mask_for(text, w, canon):
    """只遮"包含这个 wrong 形式的规范全称"。

    遮多了会把真错误一起遮掉：早期版本按顿号把每条规范全称切成小段全遮，结果
    "政治意识、核心意识、大局意识、看齐意识"这种语序错永远匹配不到；反过来遮
    所有全称（含"全面 X 党"）又让"全面建成 X、…、全面 X 党"这条
    过时表述查不出来。误伤只发生在"正确长句里正好含这段短写"时，所以按 w 遮即可。
    """
    texts = [str(c.get("text") or "").strip() for c in _canonical()]
    return _mask(text, [canon] + [t for t in texts if w and w in t])


def _wrong_form_hits(text):
    """产出 (条目, wrong, match)。检查与自动修共用这一份口径，两边判断不会走岔。"""
    for c in _canonical():
        canon = str(c.get("text") or "")
        for w in (c.get("wrong") or []):
            if not w or w == canon:
                continue
            if w in canon:
                # wrong 是规范全称里的一段时不能报错也不能替换：正式文本本来就常写
                # 不带修饰语的全称片段（如"维护集中统一领导"），就地塞全称会变成病句。
                continue
            masked = _mask_for(text, w, canon)
            for m in re.finditer(re.escape(w), masked):
                yield c, w, m


def _check_wrong_forms(text):
    return [_mk(text, f"wrong_form:{c.get('term', '')}", "wrong_form", "error", m,
                 good=c.get("text", ""), note=c.get("note", ""))
            for c, w, m in _wrong_form_hits(text)]


def _check_order(text):
    """order_locked 术语的语序检查：把顿号枚举串找出来，跟规范顺序比对。

    不靠穷举 wrong 列表——那种列表永远写不全，而语序错是最高频的硬伤。
    第一段允许带动词前缀（实测"要增强政治意识、核心意识、大局意识、看齐意识"
    因为首段是"要增强政治意识"而整条漏检），其余段必须正好等于规范条目，
    这样"坚定维护××的核心地位"这类合法写法不会被误伤。
    """
    out = []
    for w in _order_windows(text):
        m = re.compile(re.escape(w["bad"])).search(text, w["start"])
        if m is None:
            continue
        out.append(_mk(text, f"order:{w['term']}", "order", "error", m,
                       good=w["good"], note=w["note"]))
    return _dedupe(out)


def _order_windows(text):
    """找出"语序被打乱"的规范枚举，产出 {term, start, end, bad, good, note}。

    检查（_check_order）和自动修（fix_text）共用这一份口径：两边判断不一致的话，
    闸口报出来的错永远修不掉，材料就直接卡住发不出去。
    第一段允许带动词前缀（实测"要增强政治意识、核心意识、大局意识、看齐意识"
    因为首段是"要增强政治意识"而整条漏检），其余段必须正好等于规范条目，
    这样"坚定维护××的核心地位"这类合法写法不会被误伤。
    """
    out = []
    run_rx = re.compile(r"[^、，。；：,\n]{2,30}(?:、[^、，。；：,\n]{2,30})+")
    for c in _canonical():
        if not c.get("order_locked"):
            continue
        canon = [s.strip() for s in (c.get("text") or "").split(_SEP) if s.strip()]
        n = len(canon)
        if n < 2:
            continue
        cset = set(canon)
        joined = _SEP.join(canon)
        for run in run_rx.finditer(text):
            segs = [s.strip() for s in run.group(0).split(_SEP)]
            if len(segs) < n:
                continue
            for i in range(len(segs) - n + 1):
                win, prefix, ok = [], "", True
                for pos, seg in enumerate(segs[i:i + n]):
                    cand = [it for it in cset
                            if seg == it or (pos == 0 and len(seg) > len(it) and seg.endswith(it))]
                    if len(cand) != 1:
                        ok = False
                        break
                    if pos == 0:
                        prefix = seg[: len(seg) - len(cand[0])]
                    win.append(cand[0])
                if not ok or win == canon or len(set(win)) != n:
                    continue
                frag = _SEP.join(segs[i:i + n])
                start = text.find(frag, run.start())
                if start < 0:
                    continue
                out.append({"term": c.get("term", ""), "start": start, "end": start + len(frag),
                            "bad": frag, "good": prefix + joined, "note": c.get("note", "")})
    return _dedupe_windows(out)


def _dedupe_windows(windows):
    """同一处可能被多个术语命中，取覆盖最长的那个，避免重复替换。"""
    best = {}
    for w in sorted(windows, key=lambda x: (x["start"], -(x["end"] - x["start"]))):
        if any(w["start"] < b["end"] and b["start"] < w["end"] for b in best.values()):
            continue
        best[w["start"]] = w
    return sorted(best.values(), key=lambda x: x["start"])


def _dedupe(issues):
    seen, out = set(), []
    for i in issues:
        k = (i["id"], i["line"], i["matched"])
        if k in seen:
            continue
        seen.add(k)
        out.append(i)
    return out


def _check_style(text):
    out = []
    for r in _rules():
        bad = r.get("bad")
        if not bad:
            continue
        try:
            rx = re.compile(bad, re.M)
        except re.error:
            continue
        for m in rx.finditer(text):
            if not m.group(0):
                continue
            out.append(_mk(text, r.get("id", "style"), "style",
                           r.get("level", "warn"), m,
                           good=r.get("good", ""), note=r.get("note", "")))
    return _dedupe(out)


# ---------------------------------------------------------------- 自动修

# 只有这几条是"机械替换不会改坏句子"的。org_name（党委→党委（党组））看着像，
# 其实会把"党委书记"改成"党委（党组）书记"，所以只报不改。
_SAFE_STYLE_IDS = {"leader_title", "number_format", "meeting_full"}


def _fix_wrong_forms(text, fixes):
    """把 wrong 形式换成规范全称，跳过已经写在规范全称内部的那些命中。

    需要跑两遍：简称类风格规则会把新的 wrong 形式拼出来，
    只在风格规则之前扫一遍就会漏。
    """
    spans = [(m.start(), m.end(), c.get("text") or "", c.get("term", ""))
             for c, w, m in _wrong_form_hits(text)]
    spans.sort()
    cut, pieces = 0, []
    for s, e, canon, term in spans:
        if s < cut or not canon:      # 已被前一次替换覆盖，跳过，避免嵌套改坏
            continue
        pieces.append(text[cut:s])
        pieces.append(canon)
        fixes.append({"id": f"wrong_form:{term}", "from": text[s:e], "to": canon})
        cut = e
    pieces.append(text[cut:])
    return "".join(pieces)


def fix_text(text):
    """只做确定性替换：错误语序 → 规范语序，以及少数可机械替换的简称/数字格式。

    不碰 no_quote_fabrication / sensitive_overreach / data_source —— 这些必须由人
    补真实来源，自动"修好"等于把假话洗白。
    """
    text = str(text or "")
    fixes = []
    text = _fix_wrong_forms(text, fixes)

    windows = _order_windows(text)
    for w in windows:
        fixes.append({"id": f"order:{w['term']}", "from": w["bad"], "to": w["good"]})
    if windows:
        cut, pieces = 0, []
        for w in windows:      # _dedupe_windows 已保证窗口互不重叠
            pieces.append(text[cut:w["start"]])
            pieces.append(w["good"])
            cut = w["end"]
        pieces.append(text[cut:])
        text = "".join(pieces)

    for r in _rules():
        if r.get("id") not in _SAFE_STYLE_IDS or not r.get("good"):
            continue
        good = r["good"].split(" / ")[0].strip()
        if not good:
            continue
        try:
            rx = re.compile(r["bad"], re.M)
        except re.error:
            continue
        for m in rx.finditer(text):
            frag = m.group(0)
            if frag and frag != good:
                fixes.append({"id": r["id"], "from": frag, "to": good})
        text = rx.sub(lambda mm, g=good: g if mm.group(0) != g else mm.group(0), text)

    text = _fix_wrong_forms(text, fixes)
    return text, _dedupe_fixes(fixes)


def _dedupe_fixes(fixes):
    seen, out = set(), []
    for f in fixes:
        k = (f["id"], f["from"], f["to"])
        if k in seen:
            continue
        seen.add(k)
        out.append(f)
    return out


# ---------------------------------------------------------------- 出口

class TermsViolation(Exception):
    """草稿含 error 级表述问题，不允许输出成品材料。"""

    def __init__(self, issues):
        self.issues = issues
        super().__init__(self.render())

    def render(self):
        lines = [f"{i['id']}｜第{i['line']}行｜{i['matched'][:40]}"
                 + (f" → 应为：{i['good'][:60]}" if i.get("good") else "")
                 + (f"（{i['note'][:60]}）" if i.get("note") else "")
                 for i in self.issues]
        return "文风硬规则未通过：\n" + "\n".join(lines)


def check_or_raise(text, autofix=True):
    """成品材料出门前的最后一道闸。返回最终文本；有 error 级硬伤直接抛 TermsViolation。

    只回文本、不回 (文本, 报告)：所有调用点都是 `_para(doc, check_or_raise(x))` 这种把
    返回值直接当字符串用的写法，回元组会把 repr 塞进 PPT 和 Word。要看报告请调 check_text()。
    """
    report = check_text(text)
    if report["clean"]:
        return text
    if autofix:
        fixed, fixes = fix_text(text)
        report = check_text(fixed)
        report["autofix_applied"] = fixes
        if report["clean"]:
            return fixed
    raise TermsViolation(report["errors"])


def report_text(text, title="文风检查"):
    """把人能看懂的检查结果渲染成一段文本，附在材料末尾。"""
    r = check_text(text)
    lines = [f"## {title}", ""]
    if not r["issues"]:
        lines.append("未发现规范表述问题。")
        return "\n".join(lines)
    lines.append(f"错误 {r['errors_count']} 处（必须改）、提示 {r['warnings_count']} 处（建议改）。")
    lines.append("")
    for i in r["errors"]:
        lines.append(f"- [错误] {i['id']} 第{i['line']}行：`{i['matched'][:50]}`"
                     + (f" → {i['good'][:60]}" if i.get("good") else ""))
    for i in r["warnings"]:
        lines.append(f"- [提示] {i['id']} 第{i['line']}行：`{i['matched'][:50]}`"
                     + (f" → {i['good'][:60]}" if i.get("good") else ""))
    return "\n".join(lines)
