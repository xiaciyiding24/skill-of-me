"""v2.0.4 回归测试：覆盖 v2.0.4 批次修复（46/46 保持通过基础上的新增项）。

测试项：
1.  menu_router._comprehensive：checks 为 dict 型（不再是 list），report_builder 全消费点渲染不崩；
    空目录 → yellow"未识别到可检查的内容"；粘贴文本输入 → 走 text_checker
2.  report_builder 防御：畸形 checks（list / 混合类型）在 _md/_html/_docx/_pdf/_risk_details/
    summarize_report/build/build_comparison 全部降级不崩
3.  _cross_border_runner：checks 规范嵌套 {"cross_border_scan": {...}}；两份跨境报告
    build_comparison 对比不崩
4.  text_checker overall_risk 聚合：高模板化 AI 文本 → 非 green；单 orange 不回落 green
5.  text_checker 隐私校验器：非法校验码身份证降级不报 critical；合法校验码身份证报 critical；
    Luhn 非法卡号降级；纯数字相邻数字子串跳过
6.  text_checker._mask_value 模板渲染（1{3}****{4} / {first2}***@{domain} 等）
7.  text_checker 英文单引号长引用需外侧非字母数字（don't 不误报）
8.  image_checker.run 对伪装 .svg / 损坏 .png 优雅降级 available=False
9.  audio_checker 广告正则 \\bads?\\b 词边界（"download the app" 不算广告标识）
10. sha16_file 分块哈希与整读一致（audio_checker / video_extractor / patent_checker）
11. db_manager.PATENT_REGION_ALIASES（EP/EPO→EU、CNIPA→CN、WO/WIPO/PCT→GLOBAL）
12. report_builder.VERSION == "2.0.4"
13. data/platform_rules.json 合法 JSON 且含 7 平台
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _cfg() -> dict:
    """最小可用配置（数据文件指向仓库 data/）。"""
    return {
        "long_quote_threshold": 50,
        "trademark_db": str(DATA_DIR / "trademark_db.json"),
        "privacy_db": str(DATA_DIR / "privacy_patterns.json"),
        "fonts_db": str(DATA_DIR / "fonts_db.json"),
        "image_sources_db": str(DATA_DIR / "image_sources_db.json"),
        "music_sources_db": str(DATA_DIR / "music_sources_db.json"),
        "patent_databases": str(DATA_DIR / "patent_databases.json"),
        "cc_licenses": str(DATA_DIR / "cc_licenses.json"),
        "license_compatibility_db": str(DATA_DIR / "license_compatibility.json"),
        "platform_rules_db": str(DATA_DIR / "platform_rules.json"),
    }


# ============================================================
# 1. _comprehensive：dict 型 checks + 空目录 + 粘贴文本
# ============================================================

def test_comprehensive_mixed_dir_checks_is_dict_and_renders(tmp_path):
    """v2.0.4 修复：_comprehensive 的 checks 从 list 改 dict（旧 list 导致报告 100% 崩溃）。

    对含 .md + .png 的临时目录跑综合检查，checks 必须是 dict，
    且 report_builder._md/_risk_details/summarize_report/_html 渲染不崩。
    """
    from menu_router import _comprehensive
    import report_builder

    (tmp_path / "说明文档.md").write_text(
        "周三下午，我在城南的旧书店翻到一本 1987 年版的植物图鉴。"
        "店主是位退休的中学教师，他说这本书跟了他三十多年。"
        "我们聊了半个下午，临走时他执意只收我五块钱。",
        encoding="utf-8",
    )
    # 伪装 png（非真实图像）→ image_checker 优雅降级 available=False
    (tmp_path / "插图.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"fake" * 64)

    result = _comprehensive(str(tmp_path), _cfg())

    assert isinstance(result["checks"], dict), (
        f"checks 必须是 dict（旧 list 会让 report_builder 崩溃）: {type(result['checks'])}"
    )
    assert len(result["checks"]) >= 2, f"应有 text + image 两个子检查项: {result['checks'].keys()}"
    for name, check in result["checks"].items():
        assert isinstance(check, dict), f"检查项 {name} 必须是 dict: {type(check)}"
        assert "verdict" in check, f"检查项 {name} 缺 verdict: {check}"

    # 渲染不崩
    md = report_builder._md(result)
    assert "内容合规审计报告" in md
    assert isinstance(report_builder._risk_details(result), str)
    summary = report_builder.summarize_report(result)
    assert "comprehensive" in summary
    assert isinstance(report_builder._html(result), str)


def test_comprehensive_empty_dir_yellow_not_silent_green(tmp_path):
    """v2.0.4 修复：目录存在但无可识别文件 → yellow，不再静默 green 误导用户。"""
    from menu_router import _comprehensive

    (tmp_path / "随便一个.bin").write_bytes(b"\x00\x01\x02")
    result = _comprehensive(str(tmp_path), _cfg())

    assert result["overall_risk"] == "yellow", f"空目录应 yellow: {result['overall_risk']}"
    assert "未识别到可检查的内容" in result["summary"]


def test_comprehensive_pasted_text_goes_to_text_checker():
    """v2.0.4 修复：输入既不是文件也不是目录（粘贴文本）→ 走 text_checker。"""
    from menu_router import _comprehensive

    result = _comprehensive("这是一段直接粘贴的文本，不是任何文件路径，应当按文本检查处理。", _cfg())
    assert result["type"] == "text", f"粘贴文本应路由到 text_checker: {result['type']}"
    assert "综合检查" in result["summary"]
    assert isinstance(result["checks"], dict)


# ============================================================
# 2. report_builder 防御：畸形 checks 全消费点降级不崩
# ============================================================

def _malformed_reports() -> list[dict]:
    base = {
        "type": "text",
        "report_id": "deadbeef",
        "content_hash": "deadbeefcafe0000",
        "overall_risk": "green",
        "summary": "畸形 checks 测试",
    }
    return [
        {**base, "checks": [1, 2, 3]},                    # v2.0.4 修复前 _comprehensive 的实际形态
        {**base, "checks": None},
        {**base, "checks": "not a dict"},
        {**base, "checks": {"good": {"verdict": "risk", "hits": [{"word": "x"}]},
                            "bad_list": ["not", "a", "dict"],
                            "bad_str": "oops",
                            "bad_none": None}},           # 混合型
    ]


def test_report_builder_all_sinks_survive_malformed_checks(tmp_path):
    """v2.0.4 修复：checks 非 dict / 检查项非 dict 时所有输出格式降级不崩。"""
    import report_builder

    cfg = {"reports_dir": str(tmp_path / "reports_out")}
    for i, report in enumerate(_malformed_reports()):
        report["report_id"] = f"bad{i:04d}"
        assert isinstance(report_builder._md(report), str)
        assert isinstance(report_builder._html(report), str)
        assert isinstance(report_builder._risk_details(report), str)
        assert isinstance(report_builder.summarize_report(report), str)
        for fmt in ("markdown", "html", "docx", "pdf"):
            out = report_builder.build(report, cfg, fmt)
            assert Path(out.split(" （")[0]).exists(), f"{fmt} 报告未生成: {out}"


def test_report_builder_defensive_helpers():
    """_checks()/_verdict_of() 防御 helper 的边界行为。"""
    from report_builder import _checks, _verdict_of

    assert _checks({"checks": [1]}) == {}
    assert _checks({"checks": None}) == {}
    assert _checks("not a report") == {}
    assert _checks({"checks": {"a": {"verdict": "ok"}}}) == {"a": {"verdict": "ok"}}
    assert _verdict_of(["x"]) == "N/A"
    assert _verdict_of(None) == "N/A"
    assert _verdict_of({"verdict": "risk"}) == "risk"


# ============================================================
# 3. cross_border：规范嵌套 checks + build_comparison 对比
# ============================================================

def test_cross_border_nested_checks_and_comparison(tmp_path):
    """v2.0.4 修复：cross_border 的 checks 必须是 {"cross_border_scan": {...}} 嵌套 dict，
    旧结构把 issues(list)/verdict(str) 混在顶层，build_comparison 对 list 调 .get 崩溃。
    """
    from menu_router import _cross_border_runner
    import report_builder

    hot = _cross_border_runner(
        "Our app collects personal data under GDPR with user consent. "
        "同时涉及个人信息保护与数据出境安全评估。We use AES encryption for storage.",
        _cfg(),
    )
    scan = hot["checks"]["cross_border_scan"]
    assert set(scan) >= {"verdict", "issue_count", "issues"}, f"checks 结构不规范: {scan.keys()}"
    assert scan["issue_count"] >= 3, f"GDPR+PIPL+出口管制应命中 3+ 条: {scan['issue_count']}"
    assert scan["verdict"] == "critical"
    assert hot["overall_risk"] == "red"

    calm = _cross_border_runner("今天天气不错，我们一起去公园散步。", _cfg())
    assert calm["checks"]["cross_border_scan"]["verdict"] == "ok"

    # 两份报告对比不崩，且能检出 cross_border_scan 的 verdict 变化
    cfg = {"reports_dir": str(tmp_path / "reports_out")}
    out = report_builder.build_comparison(hot, calm, cfg)
    content = Path(out).read_text(encoding="utf-8")
    assert "cross_border_scan" in content
    # 反向（畸形 + 跨境）混合对比也不崩
    out2 = report_builder.build_comparison(_malformed_reports()[0], hot, cfg)
    assert Path(out2).exists()
    # 整份报告可 JSON 序列化（历史报告对比依赖）
    json.dumps(hot, ensure_ascii=False)


# ============================================================
# 4. text_checker overall_risk：AI/originality 纳入聚合
# ============================================================

# 高模板化文本：大量模板短语 + 均匀句长 + 无数据 + 无观点 + 单一标点
_AI_HEAVY_TEXT = (
    "首先，这项技术在当今社会具有重要意义。其次，随着行业的不断发展，它发挥着重要作用。"
    "与此同时，它不仅提升了整体效率，而且优化了内部流程。此外，值得注意的是，这一趋势日益明显。"
    "另外，众所周知，相关领域正在快速变化。再次，毫无疑问，各方都在积极推进落地。"
    "一方面，市场需求持续增长，另一方面，供给能力同步提升。不可否认，这带来了深远影响。"
    "并且，综上所述，未来前景十分广阔。最后，总而言之，这一现象值得持续关注。"
    "首先，这一模式在当今社会具有重要意义。其次，随着应用的不断深化，它发挥着重要作用。"
)


def test_overall_risk_ai_heavy_text_not_green():
    """v2.0.4 修复：ai_probability(very_likely_ai→orange/likely_ai→yellow) 纳入 overall_risk 聚合。

    旧逻辑只看 verdict in (critical/risk/review)，likely_ai/very_likely_ai 完全不影响总评级，
    高模板化 AI 文本会静默 green。
    """
    from text_checker import run

    result = run(_AI_HEAVY_TEXT, _cfg())
    ai = result["checks"]["ai_probability"]
    assert ai["verdict"] in ("likely_ai", "very_likely_ai"), (
        f"测试文本应被判定为疑似 AI: {ai['verdict']} (score={ai.get('score')})"
    )
    assert result["overall_risk"] in ("yellow", "orange", "red", "black"), (
        f"AI 痕迹文本不应 green: {result['overall_risk']}, ai={ai['verdict']}"
    )


def test_overall_risk_single_orange_not_green():
    """v2.0.4 修复可达性 bug：单项 orange（如 very_likely_ai）无 yellow 陪跑时，
    旧聚合链可能回落 green；修复后至少为 yellow。"""
    from text_checker import run

    result = run(_AI_HEAVY_TEXT, _cfg())
    if result["checks"]["ai_probability"]["verdict"] == "very_likely_ai":
        # 单项 orange 场景：无论是否升级 orange，都绝不能回落 green
        assert result["overall_risk"] != "green", (
            f"单 orange 回落 green 的 bug 复现: {result['overall_risk']}"
        )


def test_originality_high_contributes_to_overall_risk():
    """v2.0.4 修复：originality high→orange / medium→yellow 纳入聚合。"""
    from text_checker import run, originality_score

    # 内部大段重复的文本 → 自重复率高
    para = "这项技术在当今社会具有重要意义，随着行业的不断发展，它发挥着重要作用。"
    text = para * 8
    orig = originality_score(text)
    assert orig["verdict"] in ("medium", "high", "critical"), f"重复文本原创性应告警: {orig}"
    result = run(text, _cfg())
    assert result["overall_risk"] in ("yellow", "orange", "red", "black"), (
        f"高重复文本不应 green: {result['overall_risk']}"
    )


# ============================================================
# 5. text_checker 隐私校验器（luhn / 身份证校验码 / 日期段）
# ============================================================

def _make_valid_id() -> str:
    """用算法自造一个校验码合法的 18 位身份证号。"""
    from text_checker import _ID_CHECK_MAP, _ID_WEIGHTS

    body = "11010119900101123"  # 前 17 位
    s = sum(int(body[i]) * _ID_WEIGHTS[i] for i in range(17))
    return body + _ID_CHECK_MAP[s % 11]


def test_id_checksum_validator():
    """v2.0.4 落地：_id_checksum_check 权重 7,9,10,5,8,4,2,1,6,3,7,9,10,5,8,4,2 + 10X98765432。"""
    from text_checker import _id_checksum_check

    assert _id_checksum_check(_make_valid_id()) is True
    assert _id_checksum_check("110101199001011234") is False  # 经典伪例：校验码非法
    assert _id_checksum_check("11010119900101123") is False   # 长度不足
    assert _id_checksum_check("abcdefghijklmnopqr1") is False


def test_luhn_validator():
    """v2.0.4 落地：_luhn_check 标准模 10 校验。"""
    from text_checker import _luhn_check

    assert _luhn_check("4111111111111111") is True   # Visa 公开测试号
    assert _luhn_check("4111111111111112") is False  # 改一位即失效
    assert _luhn_check("12345") is False             # 太短


def test_privacy_invalid_id_checksum_downgraded_not_critical():
    """v2.0.4 修复：110101199001011234（校验码非法）降级不报 critical（不删 finding）。"""
    from text_checker import privacy_scan

    result = privacy_scan("用户张三的身份证号是 110101199001011234，请存档。", str(DATA_DIR / "privacy_patterns.json"))
    id_findings = [f for f in result["findings"] if f["pattern_id"] == "cn_id_card"]
    assert id_findings, f"降级不是删除，finding 应保留: {result['findings']}"
    assert all(f["severity"] != "critical" for f in result["findings"]), (
        f"校验码非法不应报 critical: {result['findings']}"
    )
    assert id_findings[0]["severity"] == "high", f"critical 应降一档到 high: {id_findings[0]}"
    assert "校验未通过" in id_findings[0]["note"]
    assert result["verdict"] != "critical"


def test_privacy_valid_checksum_id_is_critical():
    """v2.0.4 回归对照：算法自造合法校验码身份证号必须报 critical。"""
    from text_checker import privacy_scan

    valid_id = _make_valid_id()
    result = privacy_scan(f"用户李四的身份证号是 {valid_id}，请存档。", str(DATA_DIR / "privacy_patterns.json"))
    id_findings = [f for f in result["findings"] if f["pattern_id"] == "cn_id_card"]
    assert id_findings and id_findings[0]["severity"] == "critical", (
        f"合法身份证号 {valid_id} 应报 critical: {result['findings']}"
    )
    assert result["verdict"] == "critical"
    # 脱敏值不应泄露完整号码
    assert valid_id not in json.dumps(result["findings"], ensure_ascii=False)


def test_privacy_luhn_invalid_card_downgraded():
    """v2.0.4 修复：Luhn 非法卡号降级（severity/risk 各降一档）；合法卡号保持 high。

    用 62 开头号段避开 credit_card_international（Visa/MC/AmEx/Discover 前缀）的抢占。"""
    from text_checker import _luhn_check, privacy_scan

    # 动态构造：同一号体，分别取使 Luhn 合法/非法的尾位
    body = "62220212345678901"  # 17 位
    valid = next(body + str(d) for d in range(10) if _luhn_check(body + str(d)))
    invalid = next(body + str(d) for d in range(10) if not _luhn_check(body + str(d)))

    bad = privacy_scan(f"卡号 {invalid} 请记录。", str(DATA_DIR / "privacy_patterns.json"))
    bad_cards = [f for f in bad["findings"] if f["pattern_id"] == "cn_bank_card"]
    assert bad_cards and bad_cards[0]["severity"] == "medium", (
        f"Luhn 非法应 high→medium: {bad['findings']}"
    )
    assert "校验未通过" in bad_cards[0]["note"]

    good = privacy_scan(f"卡号 {valid} 请记录。", str(DATA_DIR / "privacy_patterns.json"))
    good_cards = [f for f in good["findings"] if f["pattern_id"] == "cn_bank_card"]
    assert good_cards and good_cards[0]["severity"] == "high", (
        f"Luhn 合法不应降级: {good['findings']}"
    )


def test_privacy_digit_substring_match_skipped():
    """v2.0.4 修复：纯数字匹配相邻是数字则跳过（15 位身份证正则命中 18 位号子串等误报）。"""
    from text_checker import privacy_scan

    valid_id = _make_valid_id()
    result = privacy_scan(f"身份证号 {valid_id}。", str(DATA_DIR / "privacy_patterns.json"))
    old_id_hits = [f for f in result["findings"] if f["pattern_id"] == "cn_id_card_15"]
    assert not old_id_hits, f"18 位号内部的 15 位子串不应误报: {old_id_hits}"


# ============================================================
# 6. _mask_value 模板渲染
# ============================================================

def test_mask_value_templates():
    """v2.0.4 修复：mask_pattern 模板渲染（旧逻辑原样拼接模板字符串）。"""
    from text_checker import _mask_value

    assert _mask_value("13812345678", "1{3}****{4}") == "138****5678"
    assert _mask_value("test@example.com", "{first2}***@{domain}") == "te***@example.com"
    assert _mask_value("6222021234567890", "**** **** **** {4}") == "**** **** **** 7890"
    assert _mask_value("110101199001011234", "******{YYYYMMDD}****") == "******19900101****"
    assert _mask_value("192.168.1.100", "{first}.{second}.*.*") == "192.168.*.*"
    assert _mask_value("京A12345", "{province}{letter}****") == "京A****"
    # 空模板/默认脱敏
    assert _mask_value("13812345678", "***") == "138****5678"
    assert _mask_value("abc", "") == "ab***"


# ============================================================
# 7. 英文单引号长引用需外侧非字母数字
# ============================================================

def test_english_apostrophe_words_not_long_quote():
    """v2.0.4 修复：don't/it's 等撇号不再被当作英文单引号长引用。"""
    from text_checker import quote_compliance

    text = (
        "I don't think it's necessary, and we won't rush it. "
        "The team said they couldn't agree, but that isn't the whole story here. "
        "It's a long paragraph full of contractions like don't, won't, can't, and it's. "
        "We keep writing sentences so the apostrophes span more than fifty characters total."
    )
    result = quote_compliance(text, 50)
    assert result["long_quote_count"] == 0, (
        f"撇号被误判为引号: {result['issues']}"
    )
    assert not result["issues"]


def test_english_single_quoted_long_quote_still_detected():
    """回归对照：外侧非字母数字的英文单引号长引用仍应检出。"""
    from text_checker import quote_compliance

    text = (
        "He wrote: 'this is a genuinely long quotation in english that clearly exceeds "
        "fifty characters and has no attribution anywhere nearby at all.' Then he left."
    )
    result = quote_compliance(text, 50)
    assert result["long_quote_count"] == 1, f"真实长引用应检出: {result}"
    assert result["verdict"] in ("review", "risk")


# ============================================================
# 8. image_checker：伪装 .svg / 损坏文件优雅降级
# ============================================================

def test_image_checker_fake_svg_graceful(tmp_path):
    """v2.0.4 修复：Pillow 无法解析 SVG → available=False 而非抛异常。"""
    from image_checker import run

    svg = tmp_path / "图标.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><rect width="10" height="10"/></svg>',
                   encoding="utf-8")
    result = run(str(svg), _cfg())
    assert result["available"] is False, f"SVG 应优雅降级: {result}"
    assert result["type"] == "image"
    assert result["overall_risk"] == "yellow"


def test_image_checker_corrupted_png_graceful(tmp_path):
    """v2.0.4 修复：损坏图像文件同样优雅降级。"""
    from image_checker import run

    bad = tmp_path / "broken.png"
    bad.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 4)
    result = run(str(bad), _cfg())
    assert result["available"] is False, f"损坏文件应优雅降级: {result}"


# ============================================================
# 9. audio_checker 广告正则 \bads?\b 词边界
# ============================================================

def test_ad_regex_download_the_app_not_ad_label():
    """v2.0.4 修复：\\bads?\\b 词边界 — "download"/"read"/"leader" 里的 'ad' 不算广告标识。

    旧正则裸 "ad" 子串匹配："download the app" 会被当作含广告标识，
    导致含促销词的内容漏报 missing_ad_label。
    """
    from audio_checker import ad_compliance_check

    # 含促销词但无真实广告标识 → 应报 missing_ad_label（download 不算标识）
    result = ad_compliance_check("点击链接购买，快 download the app 享受限时优惠")
    assert any(i["type"] == "missing_ad_label" for i in result["issues"]), (
        f"'download' 不应被当作广告标识导致漏报: {result}"
    )

    # 干净文本不应误报
    clean = ad_compliance_check("download the app and read the leaderboard")
    assert clean["issues"] == [], f"干净文本误报: {clean}"
    assert clean["verdict"] == "ok"

    # 真写了 "ad"/"广告" 的仍算标识
    labelled = ad_compliance_check("点击购买，本内容为广告")
    assert not any(i["type"] == "missing_ad_label" for i in labelled["issues"])


# ============================================================
# 10. sha16_file 分块哈希与整读一致（三个模块）
# ============================================================

def test_sha16_file_chunked_matches_whole_read(tmp_path):
    """v2.0.4 修复：video_extractor/audio_checker/patent_checker 改 1MB 分块哈希。
    用 >1MB 文件验证分块结果与整读 sha256 一致（跨块边界）。"""
    import audio_checker
    import patent_checker
    import video_extractor

    # 确定性内容：1MB + 777 字节，确保跨 2 个块
    data = (bytes(range(256)) * 4096) + b"tail" * 194 + b"x"
    f = tmp_path / "big_二进制文件.bin"  # 顺便验证 unicode 文件名
    f.write_bytes(data)
    expected = hashlib.sha256(data).hexdigest()[:16]

    assert audio_checker.sha16_file(str(f)) == expected
    assert video_extractor.sha16_file(str(f)) == expected
    assert patent_checker.sha16_file(str(f)) == expected

    # 小文件边界
    small = tmp_path / "small.bin"
    small.write_bytes(b"")
    assert audio_checker.sha16_file(str(small)) == hashlib.sha256(b"").hexdigest()[:16]


# ============================================================
# 11. db_manager 专利局别名
# ============================================================

def test_patent_region_aliases():
    """v2.0.4 新增：PATENT_REGION_ALIASES（EP/EPO→EU、CNIPA→CN、WO/WIPO/PCT→GLOBAL）。"""
    from db_manager import LocalDB

    db = LocalDB(str(DATA_DIR))
    eu = db.lookup_patent_db("EP")
    assert eu and all(d["region"] == "EU" for d in eu), f"EP 应命中 EU 库: {eu}"
    assert db.lookup_patent_db("EPO") == eu

    cn = db.lookup_patent_db("CNIPA")
    assert cn and all(d["region"] == "CN" for d in cn), f"CNIPA 应命中 CN 库: {cn}"

    for alias in ("WO", "WIPO", "PCT"):
        hits = db.lookup_patent_db(alias)
        assert hits and all(d["region"] == "GLOBAL" for d in hits), f"{alias} 应命中 GLOBAL: {hits}"

    # 原生 region 不受影响
    assert db.lookup_patent_db("US")


# ============================================================
# 12. 版本常量
# ============================================================

def test_report_builder_version_synced_with_skill_md():
    """v2.0.5 引入、v2.1.2 强化：VERSION 常量必须与 SKILL.md frontmatter 版本同步。

    旧版断言写死 "2.0.5"，导致 SKILL.md 升到 2.1.1 后 VERSION 漂移无人发现；
    改为解析 SKILL.md 动态断言，从根源防止版本号漂移。
    """
    import re
    import report_builder

    skill_md = Path(__file__).resolve().parent.parent / "SKILL.md"
    m = re.search(r"^version:\s*([\d.]+)", skill_md.read_text(encoding="utf-8"), re.MULTILINE)
    assert m, "SKILL.md frontmatter 缺 version 字段"
    assert report_builder.VERSION == m.group(1), (
        f"report_builder.VERSION={report_builder.VERSION} 与 SKILL.md "
        f"version={m.group(1)} 不同步，升版时两者必须一起改"
    )
    assert report_builder.VERSION in report_builder._md({"type": "text", "checks": {}})


# ============================================================
# 13. data/platform_rules.json
# ============================================================

def test_platform_rules_json_valid_7_platforms():
    """v2.0.4 新增：platform_rules.json（7 平台规则库）。"""
    p = DATA_DIR / "platform_rules.json"
    assert p.exists(), "缺 data/platform_rules.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    platforms = data.get("platforms", [])
    assert len(platforms) == 7, f"应有 7 平台: {len(platforms)}"
    ids = {pl["id"] for pl in platforms}
    assert ids == {"wechat_official", "douyin", "xiaohongshu", "youtube",
                   "facebook_instagram", "app_store", "google_play"}, f"平台 id 不符: {ids}"
    for pl in platforms:
        assert pl.get("name") and pl.get("key_rules"), f"平台条目不完整: {pl.get('id')}"


# ============================================================
# 14. DOCX/PDF 强制同名 Markdown 副本（v2.0.4 补充）
# ============================================================

def test_docx_pdf_build_forces_md_twin(tmp_path):
    """平台禁止二进制附件：build(docx/pdf) 必须同时生成同名 .md 副本。"""
    import report_builder as rb

    cfg = {"reports_dir": str(tmp_path)}
    report = {"report_id": "twin", "type": "text", "overall_risk": "green",
              "content_hash": "abcd1234", "summary": "副本测试", "checks": {}}

    for fmt, suffix in [("docx", ".docx"), ("pdf", ".pdf")]:
        out = rb.build(report, cfg, fmt)
        if not out.endswith(suffix):
            continue  # 库缺失降级为 Markdown 的环境，跳过副本断言
        assert Path(out).exists()
        twin = Path(out).with_suffix(".md")
        assert twin.exists(), f"{fmt} 未生成同名 Markdown 副本"
        content = twin.read_text(encoding="utf-8")
        assert "内容合规审计报告" in content
        assert twin.stat().st_size > 100

    # 返回值仍是干净的二进制路径（单行、可被 zipfile/pdfplumber 直接使用）
    assert "\n" not in out and "（" not in out


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])