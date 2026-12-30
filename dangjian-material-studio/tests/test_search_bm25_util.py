# -*- coding: utf-8 -*-
"""检索打分与基础工具：这两个文件出错，表现为"搜不到"和"日期/文件名不对"。

BM25 的坑都在记账上：同一条素材重复 add 会把 df 记成 2，idf 塌下去，
排序就成噪声；库空时 avg 若为 0，一除就整条命令崩。
util 的坑都在"宁缺勿造"上：parse_date 只给年月时不许拼出一个日，
slug 撞进 Windows 保留名时那条素材永远写不盘。
"""
import datetime as dt
import json
import math
import os

import pytest

from core import search as S
from core import util as U

# ------------------------------------------------------------------ 分词


def test_a_single_character_run_stays_a_token_because_dropping_it_loses_titles():
    assert S.tokenize("纪") == ["纪"]
    assert S.tokenize("纪律") == ["纪律"]
    assert S.tokenize("学纪知纪") == ["学纪", "纪知", "知纪"]


def test_stopword_only_text_yields_nothing_instead_of_matching_everything():
    """"年/月/日/和"这类单字段落在 STOP 里：整句只有它们时必须什么都不是，
    否则一条空查询能把全库都判成命中。"""
    assert S.tokenize("2024 年 月 日 和 与 及") == ["2024"]
    assert S.tokenize("年 月 日 和 与 及") == []


def test_bigram_off_keeps_the_whole_cjk_run():
    assert S.tokenize("党纪学习教育", bigram=False) == ["党纪学习教育"]


def test_noise_bigrams_survive_but_do_not_outrank_a_real_match():
    """跨词 bigram（"的建"）确实留在索引里——这是二元切分的固有代价。
    要锁的是它别把真正命中的那条挤下去：改切分规则时先看这条会不会红。"""
    noise = S.tokenize("党的建设的")
    assert "的建" in noise
    idx = S.BM25({"real": "深入开展党纪学习教育，严明政治纪律",
                  "noise": "党的建设的若干问题，取得新的建设成效"})
    assert idx.search("党纪学习教育", limit=2)[0][0] == "real"


# ------------------------------------------------------------------ BM25 记账


def test_re_adding_the_same_document_does_not_inflate_document_frequency():
    idx = S.BM25()
    idx.add("a", "党纪学习教育")
    once = dict(idx.df)
    idx.add("a", "党纪学习教育")
    assert idx.n == 1, "同一条素材重进索引不该把文档数算成 2"
    assert idx.df == once, "df 翻倍会把 idf 压成噪声，排序从此不可信"


def test_replacing_a_document_takes_its_old_terms_out_of_the_index():
    idx = S.BM25({"a": "延安整风运动", "b": "党纪学习教育"})
    idx.add("a", "学习内容更新了")
    assert "延安" not in idx.df, "改过的条目还留着旧词，检索就会命中已经不存在的内容"
    assert idx.search("延安整风运动") == []


def test_empty_index_answers_without_dividing_by_zero():
    """空库时 avg 是 0：score() 的 `not self.n` 短路就是唯一挡住 ZeroDivision 的东西。
    谁重构那段，这条会红。"""
    idx = S.BM25()
    assert idx.n == 0
    assert idx.score("党纪") == {} and idx.search("党纪") == []
    idx.add("a", "党纪学习教育")
    assert idx.avg == idx.doc_len["a"]
    assert idx.score("党纪"), "空过一次的索引必须还能继续用"


def test_unknown_term_has_no_idf_instead_of_a_made_up_one():
    assert S.BM25({"a": "党纪"}).idf("长征") == 0.0


def _idf_base(n, df):
    """BM25 的标准 idf，测试里自己算一遍，好把 0.35 这个降权系数单独比出来。"""
    return math.log(1 + (n - df + 0.5) / (df + 0.5))


def test_everyday_party_vocabulary_is_downweighted_to_35_percent():
    """"党建/建设/发展"几乎每篇都有：不降权的话所有结果并列，等于没有检索。
    这条把 0.35 这个系数钉死，改了系数就要一起改这里。"""
    docs = {f"d{i}": "党建工作非常重要，强调发展党建质量" for i in range(4)}
    docs["rare"] = "开展了党纪学习教育"
    idx = S.BM25(docs)
    idx.add("extra", "开展了党纪学习教育")
    assert idx.idf("党纪") > 0
    assert idx.idf("党建") == pytest.approx(
        _idf_base(idx.n, idx.df["党建"]) * 0.35), "万能词的降权系数被改动了"


def test_a_briefer_document_outranks_a_long_one_with_the_same_hit():
    idx = S.BM25({"short": "党纪学习教育",
                  "long": "党纪学习教育" + "，推动全面从严治党向纵深发展" * 8})
    ranked = idx.search("党纪学习教育")
    assert [r[0] for r in ranked] == ["short", "long"], "长度归一（BM25 的 B）失效就是在奖励灌水"


def test_weights_change_the_order_but_not_the_score():
    """weights 只进排序键。客户端要是把分值当绝对分数读，就会在加权时读错。"""
    idx = S.BM25({"a": "延安整风运动 历史记录", "b": "延安整风运动 经验启示"})
    base = dict(idx.score("延安整风运动"))
    ranked = idx.search("延安整风运动", weights={"b": 10.0})
    assert ranked[0][0] == "b"
    assert ranked[0][1] == pytest.approx(base["b"]), "返回值仍是原始分值，加权只改排序"


def test_limit_zero_returns_nothing_and_limit_caps_the_list():
    idx = S.BM25({f"d{i}": "党纪学习教育" for i in range(5)})
    assert idx.search("党纪", limit=0) == []
    assert len(idx.search("党纪", limit=2)) == 2


def test_a_query_that_tokenizes_to_nothing_scores_nothing():
    """score() 的空 tokens 分支：空查询必须返回空，不能把整库按文档顺序吐出来。"""
    idx = S.BM25({"a": "党的建设的若干问题"})
    assert idx.score("年 月 日") == {}
    assert idx.search("") == []


# ------------------------------------------------------------------ 日期


@pytest.mark.parametrize("text", [
    "2024年12月",                      # 只有年月：拼出"1月2日"就是编日期
    "2024年度12篇",
    "（2024年3月）",
    "2024-04",
    "2024",
    "",
    "   ",
    None,
    "VIDE1790319624153700",            # 视频编号不是日期
    "c_1130109114",
    "20240414123045",                  # 14 位时间戳不在我们见过的形态里，宁缺
])
def test_parse_date_refuses_to_invent_a_day(text):
    assert U.parse_date(text) is None, f"凭空造日期进了 published：{text!r}"


@pytest.mark.parametrize(("text", "want"), [
    ("2024-04-14", "2024-04-14"),
    ("2024/04/14", "2024-04-14"),
    ("2024.04.14", "2024-04-14"),
    ("2024年4月14日", "2024-04-14"),
    ("2024年12月5日", "2024-12-05"),
    ("发布时间：2024-03-01", "2024-03-01"),
    ("2024-4-5", "2024-04-05"),
    ("2024-04/14", "2024-04-14"),
    ("http://www.qstheory.cn/qshyjx/2024-04/14/c_1130109114.htm", "2024-04-14"),
    ("https://www.ccdi.gov.cn/bqsm/202004/t20200426_17825.html", "2020-04-26"),
    ("https://www.12371.cn/2026/09/25/VIDE1790319624153700.shtml", "2026-09-25"),
    ("20240414", "2024-04-14"),
    ("2026-10-13T08:30:00+08:00", "2026-10-13"),
    ("1921年7月1日", "1921-07-01"),
    ("1949-10-01", "1949-10-01"),
    ("2024-04-14 至 2024-05-14", "2024-04-14"),
])
def test_parse_date_accepts_the_shapes_the_sites_actually_use(text, want):
    assert U.parse_date(text) == want


@pytest.mark.parametrize("text", ["2024-04-31", "2023-02-29", "2024-13-01", "1921-02-30"])
def test_an_impossible_day_is_not_a_date(text):
    assert U.parse_date(text) is None


# ------------------------------------------------------------------ 文件名与 id


@pytest.mark.parametrize("name", ["CON", "PRN", "AUX", "NUL", "COM1", "LPT9", "con"])
def test_slug_avoids_windows_reserved_names(name, tmp_path):
    """slug("CON") 直接当文件名的话，Windows 上写盘必炸，且炸点离原因很远。"""
    out = tmp_path / f"{U.slug(name)}.json"
    out.write_text("{}", encoding="utf-8")
    assert U.slug(name) != name
    assert out.is_file()


def test_slug_keeps_chinese_and_drops_punctuation():
    assert U.slug("高质量开展党纪学习教育——评论员文章") == "高质量开展党纪学习教育-评论员文章"
    assert U.slug("！！！") == "untitled"
    assert U.slug("") == "untitled"
    assert U.slug(None) == "untitled"
    assert len(U.slug("纪" * 80, 40)) == 40


def test_item_id_survives_whitespace_but_not_a_scheme_change():
    """协议不同就是两条记录：这是现状，不是疏忽——库里已有按 http 抓的条目，
    改成忽略协议会让老 id 全部对不上。真要合并得连带做一次迁移，别顺手改这里。"""
    url = "https://www.12371.cn/2024-05-24/ARTI1.shtml"
    assert U.item_id(url) == U.item_id("  " + url + " ")
    assert U.item_id(url) != U.item_id(url.replace("https://", "http://"))
    assert len(U.item_id(url)) == 12


# ------------------------------------------------------------------ 读写


def test_atomic_write_leaves_no_temp_file_behind_when_it_fails(tmp_path, monkeypatch):
    """半途失败还留着 .tmp_*，下次 clean 会把它当残留；留下半截目标文件更糟——
    素材库有一条坏 JSON 就等于整库检索开始丢条目。"""
    target = tmp_path / "items" / "a.json"
    target.parent.mkdir(parents=True)
    target.write_text('{"keep": 1}', encoding="utf-8")

    def boom(*_a, **_kw):
        raise OSError("磁盘满了")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        U.atomic_write(target, '{"keep": 2}')
    assert json.loads(target.read_text(encoding="utf-8")) == {"keep": 1}
    assert not list((tmp_path / "items").glob(".tmp_*")), "失败后临时文件必须清掉"


def test_atomic_write_never_puts_carriage_returns_in_the_json(tmp_path):
    p = tmp_path / "a.json"
    U.write_json(p, {"content": "第一行\n第二行\n"})
    assert b"\r" not in p.read_bytes(), "Windows 上写出 CRLF，正文里就多了看不见的字符"


@pytest.mark.parametrize("payload", [b"{half-written", "党建学习教育".encode("gbk")])
def test_read_json_gives_the_default_instead_of_bringing_the_library_down(payload, tmp_path):
    p = tmp_path / "b.json"
    p.write_bytes(payload)
    assert U.read_json(p, default=[]) == []
    assert U.read_json(tmp_path / "missing.json", default=None) is None


def test_load_config_returns_empty_dict_when_file_is_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(U, "CONFIG_DIR", tmp_path)
    assert U.load_config() == {}
    assert "sites.json" in U.missing_config()


# ------------------------------------------------------------------ 杂项


def test_norm_ws_flattens_the_full_width_mess_pages_carry():
    assert U.norm_ws("党建　学习\u00a0安排\r\n\r\n\r\n\r\n结束") == "党建 学习 安排\n\n结束"
    assert U.norm_ws(None) == ""


def test_truncate_leaves_a_trace_of_what_it_cut():
    assert U.truncate("短句子") == "短句子"
    cut = U.truncate("纪" * 150, 120)
    assert len(cut) == 121 and cut.endswith("…")
    assert U.truncate(None) == ""


@pytest.mark.parametrize(("n", "want"), [(0, "0B"), (999, "999B"), (1024, "1.0KB"),
                                         (5 * 1024 ** 2, "5.0MB"), (3 * 1024 ** 3, "3.0GB")])
def test_human_size_switches_units_at_1024(n, want):
    assert U.human_size(n) == want


def test_beijing_time_does_not_follow_the_machine_timezone():
    """素材采集时间、日历默认年份都靠这个时钟。按本机时区走的话，
    同一份包在 UTC 机器上会把"今天"算成昨天。"""
    got = U._now_cn_dt()
    utc = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    assert abs((got - utc) - dt.timedelta(hours=8)) < dt.timedelta(minutes=5)


def test_today_and_now_read_the_same_beijing_clock(monkeypatch):
    """零点前后最怕"日历写昨天、素材时间写今天"：两个助手得共用同一个时钟。"""
    frozen = dt.datetime(2026, 10, 13, 23, 59, 59)
    monkeypatch.setattr(U, "_now_cn_dt", lambda: frozen)
    assert U.today_cn() == "2026-10-13"
    assert U.now_cn() == "2026-10-13T23:59:59+08:00"
