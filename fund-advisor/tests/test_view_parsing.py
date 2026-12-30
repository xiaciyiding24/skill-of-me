"""test_view_parsing.py — 定报正文解析的离线回归

这一层此前完全没测试，于是 `_extract_section`（staticmethod 里引用 `self`）
的 NameError 被 `fetch_report_content` 的 `except Exception: pass` 吞掉，
表现成"每只基金都没有观点"——采集跑了几小时，一条新记录都不落。
这里用合成正文把口径钉住：标题变体、章节边界、页眉页脚、目录页残留。
"""
from __future__ import annotations

import pytest

vc = pytest.importorskip('data_collection.view_collector',
                         reason='需 requests/PyPDF2 可选依赖')


def _collector():
    return vc.ViewCollector(workers=1, delay=0, quarter='2026Q3')


# 各家写法不统一：华夏系没有「的」，易方达系有
Q3_TEXT_NO_DE = """
4.4 报告期内基金投资策略和运作分析
2026年第三季度,A股整体走出震荡下行走势,市场呈现极致结构性分化格局,
投资风格由科技成长赛道系统性切换至大盘价值与防御方向。价值类指数表现强势。
本基金根据收益率空间调整稳定收益和成长类个股的比重，对有个股治理改善逻辑
和有预期差的成长方向进行了配置。
华夏国企改革灵活配置混合型证券投资基金2026年第3季度报告 第 4 页 共 12 页
4.5 报告期内基金的业绩表现
截至2026年9月30日，本基金份额净值为1.517元，本报告期份额净值增长率为-8.45%，
同期业绩比较基准增长率为-5.79%，基金跑输基准主要源于三季度成长板块的集中回撤。
"""

Q3_TEXT_WITH_DE = """
4.4 报告期内基金的投资策略和运作分析
报告期内，我们维持了较高的权益仓位，重点关注消费与医药板块的估值修复机会，
同时对前期涨幅过大的科技成长进行了减仓，以保持组合的风险收益比合理。
4.5 报告期内基金的投资策略和业绩表现说明
本基金份额净值增长率为-3.21%。
"""

Q3_TEXT_OUTLOOK = """
4.4 报告期内基金投资策略和运作分析
本季度组合以防御为主，降低了对高估值成长板块的暴露，增加红利资产的配置比例。
管理人对宏观经济、证券市场及行业走势的简要展望
后续我们预计市场仍将维持震荡格局，结构分化有望延续。一方面，国内政策仍处于
从托底转向提质的过渡期，企业盈利修复需要时间验证；另一方面，海外流动性边际
变化对成长估值的压制尚未完全解除。因此我们继续看好国产替代与高股息方向，
同时留意出口链在关税不确定性下的波动风险。
4.6 报告期内基金持有人数或基金资产净值预警说明
报告期内，本基金未出现连续二十个工作日基金份额持有人数量不满二百人的情形。
"""


def test_analysis_extracted_without_de_in_heading():
    """无「的」的标题变体必须能抽出——它决定三季报观点能不能采到"""
    parsed = _collector().parse_report_text(Q3_TEXT_NO_DE)
    assert '震荡下行' in parsed['analysis']
    assert parsed['analysis'].startswith('2026年第三季度')


def test_analysis_extracted_with_de_in_heading():
    parsed = _collector().parse_report_text(Q3_TEXT_WITH_DE)
    assert '较高的权益仓位' in parsed['analysis']


def test_section_stops_at_next_numbered_heading():
    """4.5 之后的业绩文字不能混进运作分析"""
    parsed = _collector().parse_report_text(Q3_TEXT_NO_DE)
    assert '份额净值为1.517' not in parsed['analysis']
    assert '1.517' in parsed['performance']


def test_page_furniture_is_scrubbed():
    """页码与紧贴的报告抬头属页眉页脚，混进正文会污染观点引用"""
    parsed = _collector().parse_report_text(Q3_TEXT_NO_DE)
    assert '第 4 页' not in parsed['analysis']
    assert '华夏国企改革灵活配置' not in parsed['analysis']


def test_outlook_extracted_separately():
    parsed = _collector().parse_report_text(Q3_TEXT_OUTLOOK)
    assert '国产替代与高股息' in parsed['outlook']
    assert '未出现连续二十个工作日' not in parsed['outlook']


def test_extract_section_is_callable_on_the_class():
    """_extract_section 曾在 staticmethod 里引用 self，静默失败无人发现"""
    got = vc.ViewCollector._extract_section(
        Q3_TEXT_NO_DE, [r'报告期内基金(?:的)?投资策略和运作分析[的说明]*[：:]*'],
        [r'\n?\s*4\.[5-9]\s'], max_len=500)
    assert got and '震荡下行' in got


def test_missing_section_returns_empty_not_error():
    """没有该章节的报告（如纯指数基金）应返回空串，交由上层判定跳过"""
    parsed = _collector().parse_report_text("§1 重要提示\n本基金为指数基金。\n")
    assert parsed['analysis'] == '' and parsed['outlook'] == ''


# 目录页把章节标题原样重抄一遍，后面跟点线页码。第一版解析只看第一处命中，
# 于是落库的 outlook 是一串「……………… 13」——长度够 50 字，内容零汉字。
Q3_TEXT_WITH_TOC = """
目 录
§4.1 重要提示 ............................................ 1
4.4 管理人对宏观经济、证券市场及行业走势的简要展望 .......... 13
4.5 报告期内基金的投资策略和运作分析 ....................... 14

4.4 报告期内基金投资策略和运作分析
本季度我们减持了部分涨幅较大的科技股，增配了银行与公用事业，组合波动率明显下降。
管理人对宏观经济、证券市场及行业走势的简要展望
展望四季度，我们倾向于维持中性仓位，重点跟踪财政政策的落地节奏与地产销售数据的边际变化。
"""


def test_toc_page_does_not_become_the_view():
    """目录命中点线段落后，必须继续往后找到真正写了汉字的正文段"""
    parsed = _collector().parse_report_text(Q3_TEXT_WITH_TOC)
    assert '维持中性仓位' in parsed['outlook']
    assert '.' not in parsed['outlook']
    assert '简要展望' not in parsed['outlook']  # 标题本身不入正文


def test_toc_dots_never_pass_the_substance_gate():
    """点线段过不了汉字闸门：够长不等于有内容"""
    dots = '................................ ............................ 13'
    assert len(dots) >= 50
    assert vc.ViewCollector._has_substance(dots) is False
    assert vc.ViewCollector._has_substance(
        '本季度我们减持了部分涨幅较大的科技股，增配了银行与公用事业。') is True


def test_analysis_survives_toc_prefix():
    """分析段同样跳过目录，且不带出下一节的标题"""
    parsed = _collector().parse_report_text(Q3_TEXT_WITH_TOC)
    assert '增配了银行与公用事业' in parsed['analysis']
    assert '13' not in parsed['analysis'] and '14' not in parsed['analysis']


# 上面那组只覆盖了"目录命中后紧跟 4.5"的理想情况。真实 PDF 抽取经常丢掉
# 章节号后面的空格（「4.5报告期内…」），终止锚 `\n\s*4\.[5-9]\s` 认不出来，
# 于是这一处命中一路吞掉整页目录——剪掉点线后仍剩六七十个汉字，照样过闸门。
# 库里 91 条 2026Q2 观点就是这么存成目录的。
Q3_TEXT_TOC_NO_SPACE = """
目 录
§4.1 重要提示 ...... 1
4.4管理人对宏观经济、证券市场及行业走势的简要展望 .................... 13
4.5报告期内基金的业绩表现 .................... 14
4.6报告期内基金持有人数或基金资产净值预警说明 .................... 14
4.7基金的投资组合首页 .................... 15

4.4 管理人对宏观经济、证券市场及行业走势的简要展望
展望四季度，我们维持中性仓位，重点跟踪财政政策的落地节奏与地产销售的边际变化。
"""


def test_toc_lines_without_space_still_rejected():
    """目录行丢了章节号后的空格、终止锚抓不住，也绝不能把整页目录当正文"""
    parsed = _collector().parse_report_text(Q3_TEXT_TOC_NO_SPACE)
    assert '维持中性仓位' in parsed['outlook']
    assert '投资组合首页' not in parsed['outlook']
    assert '持有人数' not in parsed['outlook']
    assert '.' not in parsed['outlook'] and '13' not in parsed['outlook']


def test_toc_candidate_is_voided_not_cleaned():
    """剪点线 ≠ 拒目录：点线一出现，整段候选作废换下一个命中"""
    junk = ('4.5报告期内基金的业绩表现 ............ 14 '
            '4.6报告期内基金持有人数或基金资产净值预警说明 ............ 14 '
            '本基金未出现连续二十个工作日份额持有人数量不满二百人的情形。')
    assert len(vc.ViewCollector._CJK.findall(junk)) > 20  # 汉字闸门本身拦不住
    assert vc.ViewCollector._extract_section(junk, [r'业绩表现'], [],
                                             max_len=500) == ''
    both = junk + '\n业绩表现：本基金份额净值增长率为-3.21%，同期基准-5.79%，跑输源于成长板块集中回撤。'
    got = vc.ViewCollector._extract_section(both, [r'业绩表现'], [], max_len=500)
    assert '跑输源于成长板块集中回撤' in got
    assert '持有人数' not in got and '....' not in got
