"""文本检查：原创性 + AI 概率 + 引用侵权 + 商标词扫描 + 隐私 + 虚假信息 + SEO。

可作为模块被 menu_router 调用，也可在命令行直接运行：
  python text_checker.py --self-test
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True  # 禁止生成 .pyc（平台禁止上传二进制文件）

import hashlib
import json
import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path

# 容错导入（含 API 能力探测：旧版 jieba 如 0.34 无 lcut，只有 cut）
try:
    import jieba  # type: ignore
    HAS_JIEBA = hasattr(jieba, "lcut") or hasattr(jieba, "cut")
except ImportError:
    jieba = None
    HAS_JIEBA = False


# ===== 工具函数 =====

def sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()[:16]


def sent_split(text: str) -> list[str]:
    """按多语言标点切句。"""
    raw = re.split(r"(?<=[。！？!?；;.…\n])", text)
    return [s.strip() for s in raw if s.strip() and len(s.strip()) >= 2]


def words(text: str) -> list[str]:
    """中英文分词。

    修复:过滤纯符号/标点 token,保证 jieba 与无 jieba 两条路径一致
    (纯符号文本不应被当作大量单字符内容词)。
    """
    def _meaningful(t: str) -> bool:
        return bool(re.search(r"[A-Za-z0-9一-鿿]", t))

    if HAS_JIEBA:
        # lcut 为 jieba>=0.39 API；旧版（如 0.34）仅提供 cut（生成器）
        if hasattr(jieba, "lcut"):
            tokens = jieba.lcut(text)
        else:
            tokens = list(jieba.cut(text))
        return [w for w in tokens if _meaningful(w)]
    en = re.findall(r"[A-Za-z0-9]+", text)
    zh = re.findall(r"[一-鿿]{1,}", text)
    return en + zh


def ngrams(tokens: list[str], n: int = 5) -> list[tuple]:
    return [tuple(tokens[i:i + n]) for i in range(len(tokens) - n + 1)]


# ===== 语言检测 =====

def detect_language(text: str) -> dict:
    """检测文本主要语言。"""
    total = len(text)
    if total == 0:
        return {"primary": "unknown", "details": {}}
    cjk = len(re.findall(r"[一-鿿]", text))
    hiragana = len(re.findall(r"[぀-ゟ]", text))
    katakana = len(re.findall(r"[゠-ヿ]", text))
    hangul = len(re.findall(r"[가-힯]", text))
    latin = len(re.findall(r"[A-Za-z]", text))

    scores = {"zh": cjk, "ja": hiragana + katakana, "ko": hangul, "en": latin}
    primary = max(scores, key=scores.get)

    # 检测是否为多语言混合文本
    significant = {k: v for k, v in scores.items() if v / max(total, 1) >= 0.1}
    if len(significant) >= 2:
        primary = "mixed"
    elif scores[primary] / max(total, 1) < 0.1:
        primary = "mixed"

    return {"primary": primary, "char_counts": {"cjk": cjk, "hiragana": hiragana, "katakana": katakana, "hangul": hangul, "latin": latin}, "details": {"zh": cjk, "ja": hiragana + katakana, "ko": hangul, "en": latin, "mixed_signals": len([s for s in (cjk, hiragana + katakana, hangul, latin) if s > 0])}}


# ===== 原创性 =====

def originality_score(text: str) -> dict:
    """基于 n-gram 重复率的原创性自检。"""
    tokens = words(text)
    if len(tokens) < 20:
        return {
            "available": False,
            "reason": "内容过短，跳过原创性自检",
            "token_count": len(tokens),
        }

    five_grams = ngrams(tokens, 5)
    if not five_grams:
        return {"available": False, "reason": "无 n-gram 可比"}

    counter = Counter(five_grams)
    total = len(five_grams)
    repeated = sum(c for c in counter.values() if c > 1)
    repeat_rate = repeated / total if total > 0 else 0
    unique_ratio = len(counter) / total if total > 0 else 1

    # 判定
    if repeat_rate < 0.05:
        verdict, risk = "low", "green"
    elif repeat_rate < 0.15:
        verdict, risk = "medium", "yellow"
    elif repeat_rate < 0.30:
        verdict, risk = "high", "orange"
    else:
        verdict, risk = "critical", "red"

    return {
        "available": True,
        "token_count": len(tokens),
        "five_gram_count": total,
        "unique_ratio": round(unique_ratio, 4),
        "self_repeat_rate": round(repeat_rate, 4),
        "verdict": verdict,
        "risk": risk,
        "note": "无外部对照库，结果仅反映内部重复。建议补充 web 搜索对照网络公开内容。",
    }


# ===== AI 概率启发式 (v2.0 增强版) =====

def ai_probability(text: str) -> dict:
    """基于 7 维度的增强版启发式 AI 概率。"""
    sentences = sent_split(text)
    if len(sentences) < 5:
        return {"available": False, "reason": "句子数过少（需 >= 5）"}

    # 1. 句长方差（突发度代理）— 权重 15%
    sent_lens = [len(s) for s in sentences]
    mean_len = sum(sent_lens) / len(sent_lens)
    variance = sum((l - mean_len) ** 2 for l in sent_lens) / len(sent_lens)
    score_burstiness = max(0, 1 - variance / 40)  # 方差越低分越高（越可疑）

    # 2. 短语模板化 — 权重 20%
    template_phrases = [
        "首先", "其次", "再次", "最后",
        "综上所述", "总而言之", "值得注意的是",
        "在当今社会", "随着.*的发展",
        "具有重要意义", "发挥着重要作用",
        "与此同时", "不仅.*而且",
        "此外", "另外", "并且",
        "It is important to note", "In conclusion",
        "Furthermore", "Moreover", "One of the key",
        "In today's", "Due to the fact that",
        "一方面", "另一方面", "不可否认",
        "众所周知", "毫无疑问",
    ]
    template_hits = sum(1 for p in template_phrases if re.search(p, text))
    template_rate = template_hits / max(1, len(sentences))
    score_template = min(1.0, template_rate * 5)

    # 3. Token 重复率 — 权重 15%
    tokens = words(text)
    five_grams = ngrams(tokens, 5)
    if five_grams:
        counter = Counter(five_grams)
        repeat_rate = sum(c - 1 for c in counter.values()) / len(five_grams)
    else:
        repeat_rate = 0.0
    score_repetition = min(1.0, repeat_rate / 0.05)

    # 4. 情感/观点浓度 — 权重 15%
    opinion_words = [
        "我认为", "我觉得", "在我看来", "我的经验", "我曾经",
        "我认为", "其实", "说实话", "说真的",
        "I think", "I believe", "in my opinion", "in my experience",
        "personally", "frankly", "honestly",
    ]
    opinion_hits = sum(1 for w in opinion_words if w in text)
    opinion_rate = opinion_hits / max(1, len(sentences))
    score_opinion = max(0, 1 - opinion_rate * 5)  # 观点少分高（越可疑）

    # 5. 具体数据/案例密度 — 权重 15%
    numbers = len(re.findall(r"\d+(?:\.\d+)?%?", text))
    named_entities = len(re.findall(r"[A-Z][a-z]+ [A-Z][a-z]+", text))  # 英文人名
    data_density = (numbers + named_entities) / max(1, len(sentences))
    score_data = max(0, 1 - data_density)  # 缺少具体数据分高

    # 6. 标点多样性 — 权重 10%
    punctuation_types = set(re.findall(r"[，,。！!？?；;：:、…—\-\.·\"\"''「」『』（）()]", text))
    score_punctuation = max(0, 1 - len(punctuation_types) / 10)

    # 7. 段落首句模式 — 权重 10%
    first_sents = [s[:10] for s in sentences[:min(20, len(sentences))]]
    first_pattern = Counter(first_sents)
    first_repeat = sum(c - 1 for c in first_pattern.values()) / max(1, len(first_sents))
    score_first = min(1.0, first_repeat * 3)

    # 加权综合
    score = round(
        score_burstiness * 0.15 +
        score_template * 0.20 +
        score_repetition * 0.15 +
        score_opinion * 0.15 +
        score_data * 0.15 +
        score_punctuation * 0.10 +
        score_first * 0.10,
        4
    )
    score = min(1.0, score)

    # 判定
    if score < 0.35:
        verdict = "likely_human"
    elif score < 0.60:
        verdict = "uncertain"
    elif score < 0.80:
        verdict = "likely_ai"
    else:
        verdict = "very_likely_ai"

    return {
        "available": True,
        "score": score,
        "verdict": verdict,
        "dimensions": {
            "burstiness_variance": round(variance, 2),
            "score_burstiness": round(score_burstiness, 4),
            "template_phrase_hits": template_hits,
            "score_template": round(score_template, 4),
            "ngram_repeat_rate": round(repeat_rate, 4),
            "score_repetition": round(score_repetition, 4),
            "opinion_density": round(opinion_rate, 4),
            "score_opinion": round(score_opinion, 4),
            "data_density": round(data_density, 4),
            "score_data": round(score_data, 4),
            "punctuation_types": len(punctuation_types),
            "score_punctuation": round(score_punctuation, 4),
            "first_sentence_repeat_rate": round(first_repeat, 4),
            "score_first": round(score_first, 4),
        },
        "sentence_count": len(sentences),
        "note": "7 维度启发式估计，非定论。非母语/学术等正式文体天然偏高。重要场景请用 GPTZero/Originality.ai 复核。",
    }


# ===== 引用规范性 =====

def quote_compliance(text: str, long_quote_threshold: int = 50) -> dict:
    """检查长引用是否标注。"""
    # 匹配各种引号内的文本
    # 收集所有引号类型的内容（修复：原逻辑用 if not quoted 导致短路，只匹配第一种）
    all_quoted: list[str] = []
    all_quoted.extend(re.findall(r"[“]([^”]{10,})[”]", text))   # 中文双引号
    all_quoted.extend(re.findall(r"[‘]([^’]{10,})[’]", text))   # 中文单引号
    all_quoted.extend(re.findall(r"[「]([^」]{10,})[」]", text))  # 日文引号
    all_quoted.extend(re.findall(r"[\"]([^\"]{50,})[\"]", text))  # 英文双引号
    # 英文单引号：要求引号外侧不是字母/数字，避免 don't/it's 等撇号被当作引号
    all_quoted.extend(re.findall(r"(?<![A-Za-z0-9])[']([^']{50,})['](?![A-Za-z0-9])", text))
    quoted = all_quoted

    long_quotes = [q for q in quoted if len(q) > long_quote_threshold]

    issues = []
    for q in long_quotes:
        idx = text.find(q)
        if idx < 0:
            continue
        window = text[max(0, idx - 50):idx + len(q) + 200]
        if not re.search(r"(出处|来源|作者|摘自|引自|根据|参考|—|\(\d{4}\)|\[\d+\]|\[@)", window):
            issues.append({
                "quote_preview": q[:80] + ("..." if len(q) > 80 else ""),
                "quote_length": len(q),
                "reason": f"长引用 > {long_quote_threshold} 字但未在前后注明出处",
            })

    # 检查参考文献列表
    has_bibliography = bool(re.search(r"(参考文献|References|Bibliography|引用文献|Works Cited)", text, re.IGNORECASE))

    return {
        "available": True,
        "long_quote_count": len(long_quotes),
        "has_bibliography": has_bibliography,
        "issues": issues,
        "verdict": (
            "ok" if not issues
            else "review" if len(issues) <= 2
            else "risk"
        ),
    }


# ===== 商标词扫描 =====

def trademark_scan(text: str, trademark_db_path: str) -> dict:
    """扫描文本中出现的注册商标词。"""
    p = Path(trademark_db_path) if trademark_db_path else Path()
    if not p.is_file():
        return {"available": False, "reason": f"未找到商标库 {trademark_db_path}"}

    with p.open(encoding="utf-8") as f:
        db = json.load(f)

    hits = []
    for tm in db.get("trademarks", []):
        word = tm.get("word", "")
        if not word:
            continue
        if word in text:
            ctx = _context(text, word)
            # 判断使用上下文
            context_type = _trademark_context(ctx, word)
            hits.append({
                "word": word,
                "owner": tm.get("owner"),
                "regions": tm.get("regions", []),
                "classes": tm.get("classes", []),
                "risk": tm.get("risk"),
                "context_type": context_type,
                "context_preview": ctx,
            })

    return {
        "available": True,
        "hit_count": len(hits),
        "hits": hits,
        "verdict": (
            "ok" if not hits
            else "review" if all(h.get("context_type") in ("reporting", "discussion") for h in hits)
            else "risk" if any(h.get("context_type") in ("product_use", "domain_use") for h in hits)
            else "review"
        ),
    }


def _trademark_context(ctx: str, word: str) -> str:
    """判断商标词的使用上下文。"""
    if re.search(r"(报道|新闻|据|透露|发布|宣布|公告)", ctx):
        return "reporting"
    if re.search(r"(评论|分析|解读|讨论|比较|对比)", ctx):
        return "discussion"
    if re.search(r"(我们|产品|服务|平台|应用|软件|系统)", ctx):
        return "product_use"
    if re.search(r"(官网|下载|注册|登录)", ctx):
        return "domain_use"
    return "neutral_mention"


def _context(text: str, word: str, window: int = 30) -> str:
    idx = text.find(word)
    if idx < 0:
        return ""
    start = max(0, idx - window)
    end = min(len(text), idx + len(word) + window)
    return text[start:end].replace("\n", " ")


# ===== 隐私信息检测 [NEW v2.0] =====

# ===== 隐私校验器（privacy_patterns.json 的 validator 字段） =====

def _luhn_check(value: str) -> bool:
    """标准 Luhn（模 10）校验，用于银行卡/信用卡号。"""
    digits = [int(c) for c in value if c.isdigit()]
    if len(digits) < 12:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


_ID_WEIGHTS = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
_ID_CHECK_MAP = "10X98765432"


def _id_checksum_check(value: str) -> bool:
    """18 位身份证校验码：前 17 位加权求和 mod 11，映射到末位。"""
    if len(value) != 18 or not value[:17].isdigit():
        return False
    s = sum(int(value[i]) * _ID_WEIGHTS[i] for i in range(17))
    return _ID_CHECK_MAP[s % 11] == value[17].upper()


def _date_range_check(value: str) -> bool:
    """身份证出生日期段合法性：18 位取第 7-14 位 YYYYMMDD；15 位取第 7-12 位 YYMMDD（19xx）。"""
    if not value[:6].isdigit():
        return False
    if len(value) == 18:
        y, m, d = int(value[6:10]), int(value[10:12]), int(value[12:14])
    elif len(value) == 15:
        y, m, d = 1900 + int(value[6:8]), int(value[8:10]), int(value[10:12])
    else:
        return False
    if not (1900 <= y <= datetime.now().year):
        return False
    try:
        date(y, m, d)
    except ValueError:
        return False
    return True


_VALIDATORS = {
    "luhn_algorithm": _luhn_check,
    "checksum_mod11_weighted": _id_checksum_check,
    "date_range_check": _date_range_check,
    # 其余 validator（prefix_check / domain_valid / context_check / range_check /
    # prefix_format_check / checksum_mod31 / country_code_check）暂未实现，
    # 对应匹配项不做降级，保持原有判定行为。
}

_SEVERITY_DOWNGRADE = {"critical": "high", "high": "medium", "medium": "low", "low": "low"}
_RISK_DOWNGRADE = {"red": "orange", "orange": "yellow", "yellow": "yellow"}


def _run_validator(validator_name: str, value: str):
    """执行声明的校验器。返回 True/False；未实现的校验器返回 None（不干预判定）。"""
    fn = _VALIDATORS.get(validator_name)
    if fn is None:
        return None
    try:
        return bool(fn(value))
    except Exception:
        return False


def privacy_scan(text: str, privacy_db_path: str = "") -> dict:
    """扫描个人隐私信息。"""
    db_path = Path(privacy_db_path) if privacy_db_path else Path(__file__).resolve().parent.parent / "data" / "privacy_patterns.json"
    if not db_path.exists():
        # 无数据库时使用内置正则
        return _privacy_scan_builtin(text)

    with db_path.open(encoding="utf-8") as f:
        db = json.load(f)

    # 收集所有测试号码用于过滤
    test_numbers: set[str] = set()
    for pattern in db.get("patterns", []):
        for tn in pattern.get("test_numbers", []):
            test_numbers.add(str(tn))

    findings = []
    for pattern in db.get("patterns", []):
        regex = pattern.get("regex", "")
        for match in re.finditer(regex, text):
            m = match.group(0)
            # 纯数字匹配若嵌在更长的数字串中（如 15 位身份证/国际电话正则
            # 命中 18 位身份证号的子串），属于正则边界缺失导致的误报 → 跳过
            if m.isdigit():
                s, e = match.span()
                if (s > 0 and text[s - 1].isdigit()) or (e < len(text) and text[e].isdigit()):
                    continue
            # 跳过已知测试/示例号码
            if m in test_numbers:
                continue
            # 执行 pattern 声明的 validator：校验不通过 → 降级为"疑似"，不报 critical
            severity = pattern.get("severity", "unknown")
            risk_level = pattern.get("risk_level", "yellow")
            note = pattern.get("note", "")
            validator_name = pattern.get("validator", "")
            if validator_name and _run_validator(validator_name, m) is False:
                severity = _SEVERITY_DOWNGRADE.get(severity, severity)
                risk_level = _RISK_DOWNGRADE.get(risk_level, risk_level)
                note = (note + f" [校验未通过（{validator_name}），疑似非真实号码，已降级]").strip()
            # 去重（同一模式的值去重）
            masked = _mask_value(m, pattern.get("mask_pattern", "***"))
            findings.append({
                "type": pattern.get("name", pattern.get("id", "")),
                "pattern_id": pattern.get("id", ""),
                "severity": severity,
                "risk_level": risk_level,
                "masked_value": masked,
                "note": note,
                "law_reference": pattern.get("law_reference", ""),
            })

    # 去重：同一值被多个模式命中时，保留 severity 最高的模式
    # 按 severity 优先级排序: critical > high > medium > low
    sev_priority = {"critical": 4, "high": 3, "medium": 2, "low": 1, "unknown": 0}
    findings.sort(key=lambda f: sev_priority.get(f["severity"], 0), reverse=True)
    seen_values: set[str] = set()
    unique_findings: list[dict] = []
    for f in findings:
        if f["masked_value"] not in seen_values:
            seen_values.add(f["masked_value"])
            unique_findings.append(f)

    # 风险判定
    critical = sum(1 for f in unique_findings if f["risk_level"] == "red")
    high = sum(1 for f in unique_findings if f["severity"] == "high")
    has_critical = any(f["severity"] == "critical" for f in unique_findings)

    if not unique_findings:
        verdict = "ok"
    elif has_critical or critical >= 3:
        verdict = "critical"
    elif high >= 2:
        verdict = "risk"
    elif unique_findings:
        verdict = "review"
    else:
        verdict = "ok"

    return {
        "available": True,
        "finding_count": len(unique_findings),
        "findings": unique_findings[:20],
        "verdict": verdict,
        "note": "检测基于正则模式匹配，可能漏报/误报。重要隐私信息请在报告中脱敏处理。",
    }


def _privacy_scan_builtin(text: str) -> dict:
    """无数据库时的内置隐私检测（含测试号码过滤）。"""
    # 已知测试/示例号码（不应标记为真实泄露，仅 IANA 预留/公认示例）
    test_numbers = {
        "13800138000", "13900139000", "18888888888",
        "110101199001011234", "123456789012345678",
        "test@example.com", "example@example.com",
    }

    patterns = [
        ("cn_id_card", r"[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx]", "critical"),
        ("cn_phone", r"(?<![0-9])1[3-9]\d{9}(?![0-9])", "high"),
        ("email", r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", "medium"),
        ("ip_v4", r"\b(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\b", "low"),
    ]

    findings = []
    for name, regex, severity in patterns:
        matches = re.findall(regex, text)
        for m in matches[:5]:  # 每种类型最多5个
            # 跳过已知测试/示例号码
            if m in test_numbers:
                continue
            findings.append({
                "type": name,
                "severity": severity,
                "masked_value": _mask_value(m, "***"),
                "note": "内置检测，建议安装 privacy_patterns.json 数据文件获得更完整检测",
            })

    return {
        "available": True,
        "finding_count": len(findings),
        "findings": findings,
        "verdict": "review" if findings else "ok",
        "note": "内置正则，覆盖有限。建议加载完整 privacy_patterns.json 数据库。",
    }


def _mask_value(value: str, pattern: str) -> str:
    """按模板脱敏。

    模板语法（对应 data/privacy_patterns.json 的 mask_pattern 字段）：
    - `*` 与其他字面字符：原样输出（字面字符若与原值当前位相同则推进游标）
    - `{n}`（纯数字）：模板末位时表示保留原值末 n 位；
      位于中间时表示保留原值到第 n 位（1 起始，含）。如 1{3}****{4} → 138****5678
    - `{firstK}` / `{lastK}`：保留前/后 K 个字符
    - 命名段：{domain}（@ 后部分）、{type}/{province}（首字符）、{letter}（第 2 字符）、
      {first}/{second}（按 . 分段的第 1/2 段）、{YYYYMMDD}/{YYMMDD}（身份证出生日期段）、
      {province_city}（地址到首个市/区/县）、{country}（国际区号数字）
    模板无法解析时回退为通用首尾保留脱敏。
    """
    if not pattern or pattern == "***":
        if len(value) <= 6:
            return value[:2] + "***"
        return value[:3] + "****" + value[-4:]
    rendered = _render_mask_template(value, pattern)
    if rendered is not None:
        return rendered
    # 默认简单脱敏
    if len(value) <= 4:
        return "*" * len(value)
    return value[:2] + "*" * (len(value) - 4) + value[-2:]


def _render_mask_template(value: str, template: str):
    """渲染脱敏模板。无法解析时返回 None。"""
    tokens = re.split(r"(\{[^{}]+\})", template)
    out: list[str] = []
    cursor = 0  # 已保留到原值的第几位（0 起始的下一位置）
    last_idx = max(i for i, t in enumerate(tokens) if t)  # 最后一个非空 token
    for i, tok in enumerate(tokens):
        if not tok:
            continue
        if tok.startswith("{") and tok.endswith("}"):
            seg = _mask_segment(tok[1:-1], value, cursor, i == last_idx)
            if seg is None:
                return None
            text, cursor = seg
            out.append(text)
        else:
            for ch in tok:
                out.append(ch)
                if ch != "*" and cursor < len(value) and value[cursor] == ch:
                    cursor += 1
    return "".join(out)


def _mask_segment(key: str, value: str, cursor: int, is_last: bool):
    """解析单个 {…} 段，返回 (保留文本, 新游标)；无法识别返回 None。"""
    if key.isdigit():
        n = int(key)
        if is_last:
            return (value[-n:] if n <= len(value) else value), len(value)
        if n <= cursor:
            return "", cursor
        return value[cursor:n], n
    m = re.fullmatch(r"first(\d+)", key)
    if m:
        n = int(m.group(1))
        return value[:n], max(cursor, n)
    m = re.fullmatch(r"last(\d+)", key)
    if m:
        return value[-int(m.group(1)):], len(value)

    def _province_city(v: str):
        mm = re.search(r"[市区县]", v)
        return v[:mm.end()] if mm else v[:6]

    def _country(v: str):
        mm = re.match(r"\+?(\d{1,3})", v)
        return mm.group(1) if mm else None

    named = {
        "domain": lambda v: v.split("@", 1)[1] if "@" in v else None,
        "type": lambda v: v[:1],
        "province": lambda v: v[:1],
        "letter": lambda v: v[1:2],
        "first": lambda v: v.split(".")[0] if "." in v else None,
        "second": lambda v: (v.split(".")[1] if len(v.split(".")) > 1 else None),
        "YYYYMMDD": lambda v: v[6:14] if len(v) >= 14 else None,
        "YYMMDD": lambda v: v[6:12] if len(v) >= 12 else None,
        "province_city": _province_city,
        "country": _country,
    }
    fn = named.get(key)
    if fn is None:
        return None
    text = fn(value)
    if text is None:
        return None
    return text, cursor


# ===== 虚假信息检测 [NEW v2.0] =====

def misinformation_check(text: str) -> dict:
    """检测虚假/错误信息特征。"""
    indicators = []

    # 1. 无来源声明
    vague_sources = re.findall(
        r"(?:据(?:悉|闻|了解|调查|统计|研究|报道|消息|透露))"
        r"|(?:有(?:专家|学者|研究|调查|数据|消息|人)[表称说指]?)"
        r"|(?:某(?:专家|研究|调查|机构|人士))"
        r"|(?:According to (?:experts|studies|reports|sources|research))",
        text,
        re.IGNORECASE
    )
    if len(vague_sources) >= 3:
        indicators.append({
            "type": "vague_sources",
            "count": len(vague_sources),
            "severity": "medium",
            "description": f"存在 {len(vague_sources)} 处模糊引用，未提供具体来源",
        })

    # 2. 情绪操控/传播诱导
    emotional_patterns = [
        (r"！{2,}", "过度感叹号"),
        (r"(?:转发|扩散|速看|速转|紧急通知|重要通知)", "传播诱导"),
        (r"(?:(?:让更多人|大家都要|一定要)知道)", "传播呼吁"),
        (r"(?:不看后悔|删前速看|马上就被删)", "紧迫感制造"),
    ]
    for pattern, d_type in emotional_patterns:
        matches = re.findall(pattern, text)
        if matches:
            indicators.append({
                "type": "emotional_manipulation",
                "subtype": d_type,
                "count": len(matches),
                "severity": "low",
                "description": f"发现 {d_type} 模式",
            })

    # 3. 伪科学/奇迹疗法
    pseudoscience = re.findall(
        r"(?:治愈率\s*(?:10)?0%)|(?:根治)|(?:特效)|(?:秘方)"
        r"|(?:量子(?:波动|共振|能量))|(?:酸碱体质)"
        r"|(?:神医)|(?:祖传)|(?:包治百病)"
        r"|(?:cure[- ]all)|(?:miracle cure)|(?:ancient secret)",
        text,
        re.IGNORECASE
    )
    if pseudoscience:
        indicators.append({
            "type": "pseudoscience",
            "count": len(pseudoscience),
            "severity": "high",
            "description": f"发现 {len(pseudoscience)} 处伪科学/奇迹疗法表述",
            "examples": pseudoscience[:5],
        })

    # 4. 阴谋论叙事
    conspiracy = re.findall(
        r"(?:(?:他们|有人|政府|官方)(?:不想让你知道|隐瞒了|在掩盖))"
        r"|(?:被(?:刻意|故意|长期)隐瞒)"
        r"|(?:they (?:don't want you to know|are hiding))"
        r"|(?:hidden truth)|(?:what they're not telling you)",
        text,
        re.IGNORECASE
    )
    if conspiracy:
        indicators.append({
            "type": "conspiracy_narrative",
            "count": len(conspiracy),
            "severity": "medium",
            "description": "发现阴谋论叙事模式",
        })

    # 判定
    if not indicators:
        return {"available": True, "indicators": [], "verdict": "ok", "note": "未发现明显虚假信息特征"}

    has_high = any(i.get("severity") == "high" for i in indicators)
    count = sum(i.get("count", 1) for i in indicators)

    verdict = "critical" if has_high else "risk" if count >= 5 else "review"

    return {
        "available": True,
        "indicators": indicators,
        "indicator_count": len(indicators),
        "verdict": verdict,
        "note": "检测虚假信息特征，非定论。重要声明请使用事实核查网站交叉验证。",
    }


# ===== SEO 垃圾内容检测 [NEW v2.0] =====

def seo_spam_score(text: str) -> dict:
    """检测 SEO 垃圾内容特征。"""
    issues = []

    # 1. 关键词密度
    tokens = words(text)
    total_tokens = len(tokens)
    if total_tokens > 0:
        word_freq = Counter(tokens)
        # Top 10 关键词占比
        top10 = word_freq.most_common(10)
        top10_total = sum(c for _, c in top10)
        top10_density = top10_total / total_tokens

        if top10_density > 0.12:
            issues.append({
                "type": "keyword_stuffing",
                "severity": "high",
                "detail": f"Top 10 关键词密度 {top10_density:.1%}（> 12%）",
                "top_keywords": [w for w, _ in top10[:5]],
            })
        elif top10_density > 0.08:
            issues.append({
                "type": "keyword_stuffing",
                "severity": "medium",
                "detail": f"Top 10 关键词密度 {top10_density:.1%}（> 8%）",
            })

    # 2. 信息密度
    sentences = sent_split(text)
    specific_info = len(re.findall(r"\d+(?:\.\d+)?%?", text))
    info_density = specific_info / max(1, len(sentences))
    if info_density < 0.5:
        issues.append({
            "type": "low_information_density",
            "severity": "medium",
            "detail": f"平均每句具体信息点 {info_density:.2f}（< 0.5）",
        })

    # 3. 重复段落检测
    if len(sentences) >= 10:
        seen_segments = set()
        dup_count = 0
        for s in sentences:
            segment = s[:30]  # 用前 30 字符作为指纹
            if segment in seen_segments:
                dup_count += 1
            seen_segments.add(segment)
        dup_rate = dup_count / len(sentences)
        if dup_rate > 0.15:
            issues.append({
                "type": "duplicate_content",
                "severity": "high",
                "detail": f"重复段落率 {dup_rate:.1%}（> 15%）",
            })

    if not issues:
        return {"available": True, "issues": [], "verdict": "ok"}

    severity = "high" if any(i["severity"] == "high" for i in issues) else "medium"
    return {
        "available": True,
        "issues": issues,
        "verdict": "risk" if len(issues) >= 2 else "review",
        "note": "SEO 垃圾内容评估。注意区分 SEO 优化和垃圾内容之间的界限。",
    }


# ===== 广告法合规检测 [NEW v2.1] =====

_AD_LAW_DB = str(Path(__file__).resolve().parent.parent / "data" / "ad_law_words.json")


def advertising_law_check(text: str, ad_law_db_path: str = "") -> dict:
    """广告法违禁词/绝对化表述检测。

    命中 ≠ 必然违法：新闻报道/转述/有依据比较等豁免情形不计入。
    检测为提示性，重要文案请人工复核。
    """
    p = Path(ad_law_db_path) if ad_law_db_path else Path(_AD_LAW_DB)
    if not p.exists():
        return {"available": False, "reason": f"未找到广告法库 {p}"}

    with p.open(encoding="utf-8") as f:
        db = json.load(f)

    findings = []
    seen_spans: set[tuple] = set()
    for rule in db.get("prohibited_patterns", []):
        rx = rule.get("pattern", "")
        if not rx:
            continue
        for m in re.finditer(rx, text, re.IGNORECASE):
            # 上下文窗口判断是否豁免（报道/转述/比较）
            ctx = _context(text, m.group(0), window=25)
            if any(re.search(exp, ctx) for exp in db.get("exemption_contexts", [])):
                continue
            # 去重：同一位置只报一次
            key = (m.start(), m.group(0))
            if key in seen_spans:
                continue
            seen_spans.add(key)
            findings.append({
                "term": m.group(0),
                "reason": rule.get("reason", ""),
                "severity": rule.get("severity", "medium"),
                "law": rule.get("law", ""),
                "context_preview": ctx,
            })

    if not findings:
        return {"available": True, "finding_count": 0, "findings": [], "verdict": "ok",
                "note": "未发现广告法违禁词/绝对化表述（提示性检测）"}

    has_high = any(f["severity"] == "high" for f in findings)
    return {
        "available": True,
        "finding_count": len(findings),
        "findings": findings,
        "verdict": "risk" if has_high else "review",
        "note": "广告法违禁词/绝对化表述检测（提示性）。命中≠必然违法：新闻报道/转述/有依据比较属豁免，请人工复核上下文。",
    }


# ===== 文本加载 =====

def _load_text(input_path: str) -> str:
    """从文件/粘贴文本/URL 加载。"""
    if input_path.startswith("file:"):
        return Path(input_path[5:]).read_text(encoding="utf-8", errors="ignore")
    p = Path(input_path)
    if p.exists() and p.is_file():
        ext = p.suffix.lower()
        if ext in {".txt", ".md"}:
            return p.read_text(encoding="utf-8", errors="ignore")
        if ext == ".docx":
            return _read_docx(p)
        if ext == ".pdf":
            return _read_pdf(p)
    if input_path.startswith("http://") or input_path.startswith("https://"):
        return _fetch_url(input_path)
    # 当作直接粘贴文本
    return input_path


def _read_docx(p: Path) -> str:
    try:
        import docx  # type: ignore
        d = docx.Document(str(p))
        return "\n".join(par.text for par in d.paragraphs)
    except ImportError:
        return f"[需要 python-docx 来读取 {p}]"


def _read_pdf(p: Path) -> str:
    for mod_name in ("PyPDF2", "pypdf", "pdfplumber"):
        try:
            mod = __import__(mod_name)
            if mod_name in {"PyPDF2", "pypdf"}:
                reader = mod.PdfReader(str(p))
                return "\n".join(page.extract_text() or "" for page in reader.pages)
            if mod_name == "pdfplumber":
                with mod.open(str(p)) as pdf:
                    return "\n".join(page.extract_text() or "" for page in pdf.pages)
        except ImportError:
            continue
    return f"[需要 PyPDF2 / pypdf / pdfplumber 来读取 {p}]"


def _fetch_url(url: str) -> str:
    """增强版 URL fetch：重试 + 超时 + chunked handling。"""
    try:
        import requests  # type: ignore
        for attempt in range(3):
            try:
                r = requests.get(
                    url,
                    timeout=(5, 20),
                    headers={
                        "User-Agent": "content-integrity-auditor/2.0 (compliance check; contact via GitHub)",
                        "Accept": "text/html,text/plain,*/*",
                    },
                    stream=True,
                )
                r.raise_for_status()
                # 限制最大读取量
                raw = ""
                for chunk in r.iter_content(chunk_size=8192, decode_unicode=True):
                    if chunk:
                        raw += chunk if isinstance(chunk, str) else chunk.decode("utf-8", errors="ignore")
                    if len(raw) > 1_000_000:
                        raw += "\n[内容过长，已截断至 1MB]"
                        break
                text = re.sub(r"<[^>]+>", " ", raw)
                return re.sub(r"\s+", " ", text).strip()
            except Exception:
                if attempt == 2:
                    raise
        return "[URL 抓取失败]"
    except ImportError:
        return f"[需要 requests 来抓取 URL: {url}]"
    except Exception as e:
        return f"[URL 抓取失败: {e}]"


# ===== 主流程 =====

def run(input_path: str, cfg: dict) -> dict:
    """主入口：被 menu_router 调用。"""
    text = _load_text(input_path)
    text_hash = sha16(text)

    lang = detect_language(text)

    # 数据目录默认值(cfg 未提供时用 skill 自带数据)
    data_dir = Path(__file__).resolve().parent.parent / "data"

    # 原有检查
    originality = originality_score(text)
    ai = ai_probability(text)
    quotes = quote_compliance(text, cfg.get("long_quote_threshold", 50))
    trademarks = trademark_scan(text, cfg.get("trademark_db", str(data_dir / "trademark_db.json")))

    # v2.0 新增检查
    privacy = privacy_scan(text, cfg.get("privacy_db", str(data_dir / "privacy_patterns.json")))
    misinformation = misinformation_check(text)
    seo = seo_spam_score(text)

    # v2.1 新增:广告法合规
    ad_law = advertising_law_check(text, cfg.get("ad_law_db", str(data_dir / "ad_law_words.json")))

    # 综合风险评级
    checks = {
        "originality": originality,
        "ai_probability": ai,
        "quote_compliance": quotes,
        "trademark_words": trademarks,
        "privacy_leak": privacy,
        "misinformation": misinformation,
        "seo_spam": seo,
        "advertising_law": ad_law,
    }

    risk_levels = []
    for name, check in checks.items():
        v = check.get("verdict", "")
        if name == "advertising_law" and v == "risk":
            # 广告法违禁词:提示性检测,定为橙色(不过度升级为红)
            risk_levels.append("orange")
        elif v in ("critical",):
            risk_levels.append("black")
        elif v in ("risk",):
            risk_levels.append("red")
        elif v in ("review",):
            risk_levels.append("orange" if name in ("privacy_leak", "advertising_law") else "yellow")
        elif name == "originality":
            # originality verdict: low/medium/high/critical（high=内部重复率 15-30%）
            if v == "high":
                risk_levels.append("orange")
            elif v == "medium":
                risk_levels.append("yellow")
        elif name == "ai_probability":
            # ai_probability verdict: likely_human/uncertain/likely_ai/very_likely_ai
            if v == "very_likely_ai":
                risk_levels.append("orange")
            elif v == "likely_ai":
                risk_levels.append("yellow")

    overall = "green"
    if "black" in risk_levels:
        overall = "black"
    elif "red" in risk_levels:
        overall = "red"
    elif risk_levels.count("orange") >= 2:
        # 2+ 项橙色（含 privacy_leak 或其他严重 review 项）升级为橙色
        overall = "orange"
    elif "orange" in risk_levels and risk_levels.count("yellow") >= 2:
        # 1 项橙色 + 2 项黄色也升级为橙色
        overall = "orange"
    elif "orange" in risk_levels or "yellow" in risk_levels:
        # 单项橙色（如 very_likely_ai）至少为黄色，不能回落到绿色
        overall = "yellow"

    return {
        "type": "text",
        "report_id": text_hash[:8],
        "content_hash": text_hash,
        "input_summary": (text[:200] + "...") if len(text) > 200 else text,
        "input_chars": len(text),
        "language": lang,
        "checks": checks,
        "overall_risk": overall,
        "summary": _summarize(overall, checks),
    }


def _summarize(overall: str, checks: dict) -> str:
    risk_emoji = {"green": "🟢", "yellow": "🟡", "orange": "🟠", "red": "🔴", "black": "⚫"}
    parts = []

    orig = checks.get("originality", {})
    if orig.get("available"):
        parts.append(f"原创性自检重复率 {orig.get('self_repeat_rate', 0):.1%}")

    ai = checks.get("ai_probability", {})
    if ai.get("available"):
        parts.append(f"AI 概率 {ai.get('score', 0):.0%}（{ai.get('verdict', '')}）")

    quotes = checks.get("quote_compliance", {})
    if quotes.get("issues"):
        parts.append(f"长引用 {len(quotes.get('issues', []))} 处未注明出处")

    tm = checks.get("trademark_words", {})
    if tm.get("hit_count", 0) > 0:
        parts.append(f"命中商标词 {tm.get('hit_count')} 个")

    priv = checks.get("privacy_leak", {})
    if priv.get("finding_count", 0) > 0:
        parts.append(f"发现隐私信息 {priv.get('finding_count')} 条")

    mis = checks.get("misinformation", {})
    if mis.get("indicator_count", 0) > 0:
        parts.append(f"虚假信息特征 {mis.get('indicator_count')} 个")

    seo = checks.get("seo_spam", {})
    if seo.get("issues"):
        parts.append(f"SEO 问题 {len(seo.get('issues', []))} 处")

    ad_law = checks.get("advertising_law", {})
    if ad_law.get("finding_count", 0) > 0:
        parts.append(f"广告法违禁词 {ad_law.get('finding_count')} 处")

    detail = "；".join(parts) if parts else "未发现明显风险"
    return f"{risk_emoji.get(overall, '⚪')} [{overall.upper()}] {detail}"


# ===== CLI =====

def _self_test() -> dict:
    """增强烟雾测试。"""
    sample = """
    随着人工智能的快速发展，AI 技术在各个领域都发挥着重要作用。
    首先，AI 在医疗领域具有重要意义。其次，在教育领域也产生了深远影响。
    综上所述，AI 的发展将改变我们的生活方式。值得注意的是，"Apple"公司
    也在积极布局 AI 战略。值得注意的是，富士康作为重要供应链企业也参与其中。
    根据某专家的说法，AI 将带来革命性的变化。有数据显示，相关投资增长了300%。
    联系电话：13812345678，邮箱：test@example.com。
    """
    cfg = {
        "long_quote_threshold": 50,
        "trademark_db": str(Path(__file__).resolve().parent.parent / "data" / "trademark_db.json"),
        "privacy_db": str(Path(__file__).resolve().parent.parent / "data" / "privacy_patterns.json"),
    }
    return run(sample, cfg)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--input", help="文件路径或粘贴文本")
    args = ap.parse_args()

    if args.self_test:
        result = _self_test()
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.input:
        cfg = {
            "long_quote_threshold": 50,
            "trademark_db": str(Path(__file__).resolve().parent.parent / "data" / "trademark_db.json"),
            "privacy_db": str(Path(__file__).resolve().parent.parent / "data" / "privacy_patterns.json"),
        }
        print(json.dumps(run(args.input, cfg), ensure_ascii=False, indent=2))
    else:
        ap.print_help()
