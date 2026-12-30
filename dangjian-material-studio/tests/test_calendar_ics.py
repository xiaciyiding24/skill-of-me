# -*- coding: utf-8 -*-
"""党建日历的日期与 ICS 导出契约。

日历是发给支部的：DTSTAMP 写错时区会被客户端整条丢、折行把中文切开会让说明
变乱码、农历节点没换算公历就导出会把活动安排到错误的日子、周年数算错就是
政治性差错。test_writers 只测了 build_calendar 主干和一条 ICS 结构检查，
这里把上面这些"一错就是事故"的分支逐条锁死。
"""
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from core import knowledge as K
from core import util
from generators import calendar, docx_build


def _fake_cal(entries, lunar_pending=None):
    cal = {"year": 2026, "entries": entries, "gaps": [], "stats": {}}
    if lunar_pending is not None:
        cal["lunar_pending"] = lunar_pending
    return cal


def _read_ics(path):
    """原样读 ICS（newline='' 保住 CRLF），返回 (逻辑行文本, 原始文本)。

    折行的还原规则就一条：CRLF+空格是续行标记，吃掉后拼回逻辑行；
    其余 CRLF 是行尾，统一换成 \n 方便按行断言。"""
    raw = Path(path).read_text(encoding="utf-8", newline="")
    return raw.replace("\r\n ", "").replace("\r\n", "\n"), raw


# ---------------------------------------------------------------- ICS 时间戳


def test_dtstamp_is_utc_z_form_not_offset(tmp_path):
    """DTSTAMP 写成 +0800 偏移会被日历客户端判非法行整条丢——支部收到的日历是空的。"""
    cal = calendar.build_calendar(year=2026, months=[7], with_materials=False)
    got = calendar.to_ics(cal, path=tmp_path / "dj.ics")
    text, _raw = _read_ics(got["path"])
    stamps = re.findall(r"^DTSTAMP:(.+)$", text, re.M)
    assert stamps, "每个 VEVENT 都必须带 DTSTAMP"
    for s in stamps:
        assert re.fullmatch(r"\d{8}T\d{6}Z", s), f"DTSTAMP 必须是 UTC 的 YYYYMMDDTHHMMSSZ：{s}"
        assert "+" not in s, "带 +0800 偏移的行会被严格客户端整条丢弃"
    assert set(stamps) == {stamps[0]}, "同一份导出的 DTSTAMP 应当一致"
    parsed = datetime.strptime(stamps[0], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    drift = abs((datetime.now(timezone.utc) - parsed).total_seconds())
    assert drift < 300, "Z 结尾就必须真是 UTC 时刻，拿北京时间墙钟加 Z 同样是错的时间"


# ---------------------------------------------------------------- 转义


def test_ics_escape_protects_separator_backslash_and_newline():
    """条目名里的 ; , \\ 换行不转义会让导入端行解析错乱，整条事件报废。"""
    raw = "a;b,c\\d\ne"
    esc = calendar._ics_escape(raw)
    assert esc == "a\\;b\\,c\\\\d\\ne", "分号/逗号/反斜杠/换行必须分别转成 \\; \\, \\\\ \\n"
    assert calendar._ics_escape(None) == "" and calendar._ics_escape("") == ""


def test_ics_summary_and_calname_carry_escaped_text(tmp_path):
    """自定义条目名字带分隔符时，SUMMARY 与 X-WR-CALNAME 都得是转义后的安全文本。"""
    cal = calendar.build_calendar(year=2026, months=[7], with_materials=False, activities=[
        {"date": "2026-07-07", "name": "民主评议;总结,报告\\定稿\n附:名单"}])
    got = calendar.to_ics(cal, path=tmp_path / "esc.ics")
    _text, raw = _read_ics(got["path"])
    assert "\n" not in raw.replace("\r\n", ""), "名字里的换行不许变成真换行，否则 VEVENT 结构被截断"
    text = _text
    target = [l for l in text.split("\n") if l.startswith("SUMMARY:") and "民主评议" in l]
    assert target, "自定义条目应进 SUMMARY"
    s = target[0]
    assert "\\;" in s and "\\," in s and "\\\\定稿" in s and "\\n附" in s, f"SUMMARY 未转义：{s}"
    assert "X-WR-CALNAME:2026年党建日历" in text, "日历名必须过 _ics_escape 后原样可读"


# ---------------------------------------------------------------- 折行


def test_fold_wraps_by_bytes_and_is_lossless():
    """中文 UTF-8 占 3 字节，按字符数折行会把多字节字符切开、或把内容折丢——
    导入后说明文字缺字没人会发现。这里按 ICS 规则展开回去，必须与原文一字不差。"""
    assert calendar._fold("ABC") == "ABC", "75 字节以内的行不该被改动"
    line = "DESCRIPTION: 党建" + "主题党日学习 " * 15
    assert len(line.encode("utf-8")) > 75, "样本必须长到需要折行"
    folded = calendar._fold(line)
    phys = folded.split("\r\n")
    assert len(phys) > 1, "长行必须被折叠成多行"
    for p in phys:
        assert len(p.encode("utf-8")) <= 75, f"物理行超过 75 字节：{len(p.encode())}"
    assert all(p.startswith(" ") for p in phys[1:]), "续行必须以空格开头"
    assert folded.replace("\r\n ", "") == line, "折行必须无损：展开回去要一字不差"
    for p in phys:
        p.encode("utf-8").decode("utf-8")  # 中文没被从字节中间切开，否则这里就炸


# ---------------------------------------------------------------- to_ics 导出取舍


def test_to_ics_skips_undated_and_nonexport_entries(tmp_path):
    """没有确定公历日、或明确标了不导出的条目混进 ICS，就是把没核实的日期
    塞进支部的手机日历。"""
    entries = [
        {"date": "2026-07-01", "kind": "节点", "name": "中国共产党成立纪念日",
         "type": "核心节点", "export": True},
        {"date": "2026-07-10", "kind": "工作", "name": "主题党日",
         "frequency": "每月相对固定1天", "export": True, "needs_confirmation": True},
        {"date": "", "kind": "关注", "name": "中央全会", "export": False},
        {"date": "2026-09-25", "kind": "节点", "name": "中秋（农历待换算）", "export": False},
    ]
    got = calendar.to_ics(_fake_cal(entries), path=tmp_path / "s.ics")
    assert got["events"] == 2 and got["skipped_no_date"] == 2, "跳过的两条必须如实计数"
    text, _raw = _read_ics(got["path"])
    assert "中央全会" not in text and "中秋" not in text, "被跳过的条目一个字都不该出现在 ICS 里"
    dtstarts = re.findall(r"^DTSTART;VALUE=DATE:(.+)$", text, re.M)
    for d in dtstarts:
        assert re.fullmatch(r"\d{8}", d), f"全天事件日期必须是 8 位数字，got {d}"
    assert "SUMMARY:主题党日【待确认】" in text, "建议排期导入后必须看得出待确认"
    assert "SUMMARY:中国共产党成立纪念日（核心节点）" in text
    assert got["note"] == "", "cal 里没有 lunar_pending 时不该给误导性说明"


def test_to_ics_uid_stable_across_runs_and_unique_per_event(tmp_path):
    """UID 变了客户端会当新事件重复推送；UID 撞了两条日程会互相覆盖。"""
    entries = [
        {"date": "2026-07-01", "kind": "节点", "name": "建党", "export": True},
        {"date": "2026-07-10", "kind": "工作", "name": "主题党日", "export": True},
    ]
    cal = _fake_cal(entries)
    uids = []
    for i in (1, 2):
        got = calendar.to_ics(cal, path=tmp_path / f"u{i}.ics")
        text, _raw = _read_ics(got["path"])
        found = re.findall(r"^UID:(.+)$", text, re.M)
        assert len(found) == 2 and len(set(found)) == 2, "两条事件必须各有一个唯一 UID"
        assert all(u.endswith("@dangjian-material-studio") for u in found)
        uids.append(found)
    assert uids[0] == uids[1], "同一份日历重跑导出，UID 不许变"
    assert "2026-07-01" in uids[0][0], "UID 里带日期，条目挪走后旧 UID 不会顶替新事件"


def test_lunar_and_watch_entries_never_reach_ics(tmp_path):
    """农历节日和"每届若干次"的工作没有核实过的公历日，导进手机日历就是事故。"""
    cal = calendar.build_calendar(year=2026, months=[7])
    got = calendar.to_ics(cal, path=tmp_path / "l.ics")
    text, _raw = _read_ics(got["path"])
    summaries = "".join(l for l in text.split("\n") if l.startswith("SUMMARY:"))
    for name in ("春节", "元宵", "端午", "七夕", "中秋", "重阳", "中央全会"):
        assert name not in summaries, f"{name} 的公历日期没换算/没排定，不该出现在日历文件里"
    assert "万年历" in got["note"], "有农历节点被挡在门外时必须告知使用者"


# ---------------------------------------------------------------- 日期底层


def test_iso_clamps_impossible_days_to_month_end():
    """_iso 钳位出错的话，"2月30日"会直接 ValueError 崩掉整份日历，
    或者更坏——原样写进 ICS 发给支部。"""
    assert calendar._iso(2025, 2, 30) == "2025-02-28", "平年 2 月 30 日必须钳到 2 月末"
    assert calendar._iso(2024, 2, 30) == "2024-02-29", "闰年 2 月 30 日钳到 29"
    assert calendar._iso(2024, 2, 29) == "2024-02-29", "闰年合法的 2 月 29 日不许被动过"
    assert calendar._iso(2025, 12, 31) == "2025-12-31", "正常月末日期应原样通过"
    assert calendar._iso(2025, 4, 31) == "2025-04-30", "小月 31 日钳到 30"
    assert calendar._iso(2025, 6, 0) == "2025-06-01", "day=0 兜底到 1 号而不是崩"
    assert calendar._iso("2025", "7", 8) == "2025-07-08", "year/month 传字符串数字也要补齐零"


def test_days_in_month_leap_rules():
    """闰年规则里 100/400 年份是真实坑：2100 不是闰年，算错整年 2 月排期。"""
    assert calendar._days_in_month(2024, 2) == 29, "2024 闰年 2 月 29 天"
    assert calendar._days_in_month(2025, 2) == 28, "2025 平年 2 月 28 天"
    assert calendar._days_in_month(2000, 2) == 29, "能被 400 整除是闰年"
    assert calendar._days_in_month(2100, 2) == 28, "能被 100 整除但不能被 400 整除不是闰年"
    assert calendar._days_in_month(1, 1) == 31 and calendar._days_in_month(4, 4) == 30


def test_weekday_cn_maps_real_calendar_and_degrades_quietly():
    """星期标错一天，党员跑错日子。坏输入则不许把整个生成流程带崩。"""
    want = "星期" + "一二三四五六日"[date(2026, 7, 1).weekday()]
    assert calendar._weekday_cn("2026-07-01") == want, "星期必须和真实万年历一致"
    assert calendar._weekday_cn("不是日期") == "", "解析不了就留空，不许猜一个星期几"


# ---------------------------------------------------------------- 周年表述


def test_anniversary_counts_from_event_year_only():
    """'建党100周年'这类表述错一位就是政治事故，只认 event_year 结构化字段。"""
    node = {"name": "中国共产党成立纪念日", "event_year": 1921}
    got = dict(calendar._anniversary(node, 2021))
    assert got == {"中国共产党成立纪念日100周年": "事件年 1921，2021-1921=100"}, "建党百年必须写 100周年"
    assert any("105周年" in s for s, _ in calendar._anniversary(node, 2026))
    assert calendar._anniversary(node, 1921) == [], "当年不产 '0周年'/'1周年' 的错误表述"
    assert calendar._anniversary({"name": "未来节点", "event_year": 2030}, 2026) == []


def test_anniversary_established_year_uses_nth_sequence():
    """法定设立纪念日要说'第 N 个'，不是'N周年'——口径来自设立年份加一。"""
    node = {"name": "全民国家安全教育日", "established_year": 2015}
    got = dict(calendar._anniversary(node, 2026))
    assert got == {"第12个全民国家安全教育日": "法定设立年 2015，2026-2015+1=12"}
    both = {"name": "全国防灾减灾日", "event_year": 2008, "established_year": 2009}
    texts = calendar._anniversary(both, 2026)
    assert any(s.endswith("18周年") for s, _ in texts) and any(s.startswith("第18个") for s, _ in texts)


def test_verify_node_demands_human_recheck_not_a_conclusion():
    """带 verify 的纪念日（学雷锋、抗战胜利等）官方口径可能不按简单减法，
    直接当结论下发就是替支部拍板没核实过的表述。"""
    cal = calendar.build_calendar(year=2026, months=[3])
    lx = [e for e in cal["entries"] if e["date"] == "2026-03-05"][0]
    assert lx["verify"] is True, "节点上的 verify 标记必须透传到条目"
    assert any("核对" in g or "核实" in g for g in cal["gaps"]), \
        "有 verify 节点时必须落一条要人工回查权威表述的 gap"


# ---------------------------------------------------------------- 月份筛选


def test_month_filter_keeps_only_requested_month():
    cal = calendar.build_calendar(year=2026, months=[7])
    others = [e["date"] for e in cal["entries"] if e["date"] and not e["date"].startswith("2026-07")]
    assert not others, f"只要 7 月却混进了别的月份：{others}"
    assert set(cal["by_month"]) <= {7, 0}, "by_month 也只剩 7 月（0 是无日期的关注条目）"


def test_out_of_range_months_are_dropped_not_a_crash():
    """CLI 传来的月份五花八门，13、0 这种越界值应被丢弃而不是把生成打断。"""
    cal = calendar.build_calendar(year=2026, months=[13, 0, "7", "13"])
    assert cal["months"] == [7], "越界丢弃、数字字符串归一"
    assert all(not e["date"] or e["date"].startswith("2026-07") for e in cal["entries"])


def test_default_covers_the_full_year():
    cal = calendar.build_calendar(year=2026, with_materials=False)
    assert cal["months"] == list(range(1, 13)), "不挑月份就是全年"
    dated = {e["date"][5:7] for e in cal["entries"] if e["date"]}
    assert "01" in dated and "12" in dated, "1 月和 12 月的条目都应排出来"


# ---------------------------------------------------------------- 固定节点与自定义条目


def test_fixed_entries_fields_sorted_and_materials_off():
    rows = calendar._fixed_entries(2026, [7], False, 2)
    assert len(rows) == 1, "7 月只有建党纪念日一个固定节点"
    r = rows[0]
    assert r["date"] == "2026-07-01" and r["export"] is True and r["verify"] is False
    assert "materials" not in r, "with_materials=False 时不许挂素材"
    year_rows = calendar._fixed_entries(2026, list(range(1, 13)), False, 2)
    dates = [x["date"] for x in year_rows]
    assert dates == sorted(dates), "条目必须按日期排好，支部照着看"
    assert all("materials" not in x for x in year_rows)


def test_custom_activities_parsed_and_org_theme_passthrough():
    """使用者已经把某场活动定了日子，工具要原样并入；解析不出日期的口头安排
    只能丢弃，不许编一个日期出来。"""
    cal = calendar.build_calendar(
        year=2026, months=[7, 8], with_materials=False, org="第一党支部", theme="党纪学习教育",
        activities=[
            {"date": "2026-07-07", "name": "红色观影", "note": "党小组承办"},
            {"day": "2026年8月12日", "name": "临时专题学习"},
            {"name": "口头议定还没定日子"},
        ])
    assert cal["org"] == "第一党支部" and cal["theme"] == "党纪学习教育"
    assert cal["stats"]["custom"] == 2, "有日期的两条并入，没日期的一条丢弃"
    customs = {e["name"]: e for e in cal["entries"] if e.get("kind") == "自定"}
    assert set(customs) == {"红色观影", "临时专题学习"}
    assert customs["临时专题学习"]["date"] == "2026-08-12", "date 缺失时要从 day 里解析出完整日期"
    assert customs["红色观影"]["weekday"] == calendar._weekday_cn("2026-07-07")
    assert "口头议定还没定日子" not in [e["name"] for e in cal["entries"]]
    md = calendar.to_markdown(cal)
    assert "第一党支部｜党纪学习教育" in md, "org/theme 要出现在日历抬头"


# ---------------------------------------------------------------- 周期性工作铺排


def _recur_items():
    return {i["key"]: i for i in K.calendar_nodes("recurring")}


def test_duty_monthly_lands_in_every_requested_month():
    rows = calendar._duty_entries(2026, [_recur_items()["branch_committee"]],
                                  list(range(1, 13)), {})
    assert len(rows) == 12, "每月的支委会全年要铺 12 条"
    assert {e["date"][5:7] for e in rows} == {f"{m:02d}" for m in range(1, 13)}
    assert all(e["needs_confirmation"] is True and e["export"] for e in rows), \
        "建议排期不是已定事项，条条都得带待确认"


def test_duty_quarterly_only_lands_in_quarter_months():
    items = [_recur_items()["member_meeting"]]
    rows = calendar._duty_entries(2026, items, list(range(1, 13)), {})
    assert sorted(e["date"][5:7] for e in rows) == ["03", "06", "09", "12"], \
        "每季度只落季末月（quarter_month=3），铺成 12 条就是虚报工作量"
    july = calendar._duty_entries(2026, items, [7], {})
    assert len(july) == 1 and july[0]["date"] == "2026-07-20", \
        "只要 7 月时党员大会必须落回 7 月，不能推到季末 9 月后整条消失"


def test_duty_annual_month_comes_from_node_text():
    """知识文本写"每年5月"的专项，没有建议排期时月份要从文本里读出来。"""
    item = [{"key": "special_report", "name": "半年专项报告", "frequency": "每年5月", "output": "报告"}]
    rows = calendar._duty_entries(2026, item, list(range(1, 13)), {})
    assert len(rows) == 1 and rows[0]["date"].startswith("2026-05"), "5 月排的专项就该落在 5 月"
    assert calendar._duty_entries(2026, item, [7], {}) == [], "5 月的专项不该出现在只要 7 月的日历里"


def test_duty_unschedulable_becomes_watch_entry_not_a_fake_date():
    """'每届中央委员会召开7次全体会议'没法按年铺日期，硬配一天就是编造。"""
    rows = calendar._duty_entries(2026, [_recur_items()["plenary"]], list(range(1, 13)), {})
    assert len(rows) == 1
    e = rows[0]
    assert e["kind"] == "关注" and e["date"] == "" and e["export"] is False
    assert e["note"], "要留下'按实际通知安排'的说明"


def test_duty_user_plan_override_clears_needs_confirmation():
    """组织已经把固定日定下来了，就不该再被标成待确认。"""
    items = [_recur_items()["themed_day"], _recur_items()["branch_committee"]]
    rows = calendar._duty_entries(2026, items, [7], {"themed_day": {"day": 10}})
    themed = [e for e in rows if e["name"] == "主题党日"][0]
    other = [e for e in rows if e["name"] == "党支部委员会会议"][0]
    assert themed["date"] == "2026-07-10" and themed["needs_confirmation"] is False
    assert other["needs_confirmation"] is True, "没被覆盖的仍按建议排期标待确认"


# ---------------------------------------------------------------- plans 归一


def test_normalize_plans_accepts_names_dicts_and_ignores_unknown():
    """CLI/MCP 传来的 plans 可能是名字列表、可能是带 day 的字典列表，
    历史上这里假设它必是字典，给列表就 AttributeError 崩在生成中途。"""
    recur = K.calendar_nodes("recurring")
    assert calendar._normalize_plans(None, recur) == {}
    passthrough = {"themed_day": {"day": 5}}
    assert calendar._normalize_plans(passthrough, recur) is passthrough, "字典原样透传"
    assert calendar._normalize_plans(["主题党日", "党课", "不认识的项"], recur) \
        == {"themed_day": {}, "party_lesson": {}}, "只点名也要反查回 key，不认识的整体忽略"
    assert calendar._normalize_plans([{"name": "主题党日", "day": 15, "bogus": 1}], recur) \
        == {"themed_day": {"day": 15}}, "dict 带 name 时反查 key，未知字段丢弃"
    assert calendar._normalize_plans([{"key": "party_dues", "month": 6, "day": 3}], recur) \
        == {"party_dues": {"month": 6, "day": 3}}


# ---------------------------------------------------------------- 素材关联


def test_materials_hit_library_and_leave_no_fake_placeholder(seeded):
    """库里有对口素材就必须挂上引用；检索不到就返回空，不许硬凑一条不相干的。"""
    node = {"name": "严肃党纪", "party_angle": "纪律建设、学纪知纪明纪守纪", "type": "学习"}
    hits = calendar._materials(node)
    assert hits, "seeded 库里有'党纪学习教育'，'纪律'检索必须命中"
    for h in hits:
        assert h["title"] and h["url"] and h["source"], "素材引用的标题/链接/来源必须齐全"
    off_topic = {"name": "六月六送瘟神", "party_angle": "卫生动员", "type": "宣传日"}
    assert calendar._materials(off_topic) == [], "库里没有的题材返回空，让 gaps 去说明"


def test_missing_materials_written_into_gaps(seeded):
    """检索不到要写进 gaps 让支部补采，'（暂无）'式空占位会把缺素材蒙混过去。"""
    cal = calendar.build_calendar(year=2026, months=[3], with_materials=True)
    lx = [e for e in cal["entries"] if e["date"] == "2026-03-05"][0]
    assert lx.get("materials"), "学雷锋纪念日关键词'学习'在 seeded 库有命中，应挂上素材"
    md = calendar.to_markdown(cal)
    assert "（暂无）" not in md and "(暂无)" not in md, "空占位冒充内容是不合格的交付"


def test_empty_library_gap_lists_nodes_needing_materials():
    cal = calendar.build_calendar(year=2026, months=[6])
    assert any("检索不到" in g and "补采" in g for g in cal["gaps"]), \
        "空库里每个节点都缺素材，必须点名列进 gaps"


# ---------------------------------------------------------------- Markdown 输出


def test_markdown_flags_lunar_confirmation_and_anniversary_basis():
    """发给支部的 Markdown 里：农历必须写明留人工核实；建议排期必须带
    【待确认】；周年表述必须附依据，让看的人能回查。"""
    cal = calendar.build_calendar(year=2026, months=[3, 7])
    md = calendar.to_markdown(cal)
    assert "## 农历节点（未排日期）" in md and "万年历" in md, "农历章节要明说必须人工查万年历再填"
    assert "【待确认】" in md, "未核实的组织生活条目必须带待确认标记"
    assert "事件年 1921，2026-1921=105" in md, "建党 105 周年要写清是哪一年发生的事算出来的"
    assert "第48个植树节" in md, "植树节按法定设立年 1979 说'第 48 个'"
    assert " ⚠" in md, "verify 节点的警示标记要透传到 Markdown"
    assert "## 周年表述依据" in md


# ---------------------------------------------------------------- render 落盘


def test_render_both_writes_markdown_and_ics(tmp_path, monkeypatch):
    out_dir = tmp_path / "outputs"
    monkeypatch.setattr(util, "OUTPUT_DIR", out_dir)
    cal = calendar.build_calendar(year=2026, months=[7], with_materials=False)
    got = calendar.render(cal, fmt="both", name="七月日历")
    md = Path(got["path"])
    ics = Path(got["ics"]["path"])
    assert str(md).startswith(str(tmp_path)) and md.is_file(), "md 必须真的落盘且路径回传"
    assert md.read_text(encoding="utf-8").startswith("# 2026年党建日历")
    assert ics.is_file() and "BEGIN:VCALENDAR" in ics.read_text(encoding="utf-8")


def test_render_docx_falls_back_to_md_and_ics_without_python_docx(tmp_path, monkeypatch):
    """没装 python-docx 的机器上，日历要照常出 md+ics 并说明原因，
    不能 ImportError 把整次生成炸掉。"""
    monkeypatch.setattr(util, "OUTPUT_DIR", tmp_path / "outputs")
    monkeypatch.setattr(docx_build, "HAS_DOCX", False)
    monkeypatch.setitem(sys.modules, "docx", None)
    cal = calendar.build_calendar(year=2026, months=[7], with_materials=False)
    got = calendar.render(cal, fmt="docx", name="日历docx")
    assert "docx" not in got, "docx 不可用就不该回传 docx 路径"
    assert "python-docx" in got.get("note", ""), "回落时必须说明原因"
    assert Path(got["path"]).is_file() and Path(got["ics"]["path"]).is_file()


# ---------------------------------------------------------------- 回归：分析核验出的缺陷


def test_fold_never_emits_a_76_byte_continuation_line():
    """续行带一个前导空格：内容段恰满 75 字节时，旧实现把它原样当续行输出，
    物理行就成了 76 字节，超过 RFC 5545 的 75 上限——严格客户端会整条丢弃。"""
    line = "DESCRIPTION:" + "x" * 63 + "党" * 25 + "结尾说明文字写在这里"
    assert len(line.encode("utf-8")) > 150
    folded = calendar._fold(line)
    phys = folded.split("\r\n")
    assert len(phys) >= 3, "这个样本必须折出至少两条续行"
    for p in phys:
        assert len(p.encode("utf-8")) <= 75, f"物理行 {len(p.encode())} 字节：{p!r}"
    assert folded.replace("\r\n ", "") == line, "折行必须无损"


def test_materials_attach_up_to_limit_items_with_real_ids():
    """store.search 的 row 里没有 id 字段：拿 row.get('id') 去重等于 None==None，
    第二条命中永远被误杀——每个节点最多挂 1 条素材，max_materials 形同虚设。"""
    from core import store
    from support import article
    rows = [article(title=f"支部主题党日交流发言材料（{i}）",
                    url=f"https://www.12371.cn/2024-05-2{i}/ARTI{i}.shtml",
                    content="支部主题党日交流发言，围绕学习教育谈认识体会。" * 12)
            for i in range(1, 4)]
    store.save_items(rows)
    store.rebuild_index()
    hits = calendar._materials({"name": "主题党日活动", "party_angle": "", "type": "组织生活"},
                               limit=2)
    assert len(hits) == 2, hits
    assert len({h["id"] for h in hits}) == 2 and all(h["id"] for h in hits), hits
    assert all(h["title"] and h["url"] for h in hits), "素材引用的标题/链接必须齐全"


def test_months_with_junk_entries_do_not_crash_the_whole_calendar():
    """"七"、13、"" 这类没法排月份的输入直接丢：一个脏月份让整个日历命令崩掉不值。"""
    cal = calendar.build_calendar(year=2026, months=[3, "七", 13, ""], with_materials=False)
    assert cal["months"] == [3], cal["months"]


def test_activities_accept_slashed_dates_and_normalize_them():
    """调用方从表单/表格里粘来的 "2026/09/01" 要落成 ISO：原样透传会让
    weekday 变空串，日历上少一列星期，支部照抄就会订错日子。"""
    cal = calendar.build_calendar(year=2026, months=[9], with_materials=False, activities=[
        {"date": "2026/09/01", "name": "三季度组织生活会"}])
    rows = [e for e in cal["entries"] if e.get("kind") == "自定"]
    assert len(rows) == 1 and rows[0]["date"] == "2026-09-01" and rows[0]["weekday"], rows
