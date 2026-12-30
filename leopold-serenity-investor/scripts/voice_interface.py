#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LS 融合框架零依赖语音交互（v1.18.0，数据快照 2026-11-03）。

设计约束（与 SKILL.md 合规约束对齐）：
- 零依赖：仅使用 Python 标准库；TTS 调用 Windows 系统自带 SAPI（PowerShell 5.1），
  失败自动降级为终端打印；语音识别无系统原生方案，降级为键盘输入。
- 不联网、不采集任何数据、不写入用户文件：所有回答来自内置公开数据快照。
- 合规：每个回答末尾带水印 [LS框架推演·基于公开言论·非本人·非投资建议]；
  语音输出自动口播水印；不输出买卖指令与精确目标价；数据均标注来源与日期。
- v1.17.0 增量：
  * 全量刷新至 2026-10-21（美股 10-20 收盘 / A 股 10-21 收盘）。
  * **日期不再硬写在句子里**：所有播报前缀由 SNAPSHOT_DATE / PRICE_DATE 派生，
    避免上一版「快照日期已改、正文仍写 9 月 26 日」的脱节缺陷（SKILL.md 核心约束 13）。
  * 每条预警/事件自带日期与证据等级，播报时一并读出。
  * 纠正上一版错误：美联储 9 月为**加息**而非维持；AXTI/AAOI/SIVE 的 Q3 **均未披露**。
- v1.18.0 增量：
  * 全量刷新至 2026-11-03（美股 11-02 收盘 / A 股 11-02 收盘）。
  * 三季报 8/8 全部正式披露：AXTI 超预期仍两日 -20.8%；A 股「利好出尽」（10-29 CPO 概念 -9.27%）。
  * 美联储 10-28 按兵不动（10-2 鹰派异议、主席 Warsh、12 月加息定价 >90%）。
  * 纠正口径：CRDO 下次披露 11-30 → **12-02**（TipRanks/TradingView）；NVDA FQ3 公司口径 **11-17**。

用法：
    py -3 scripts/voice_interface.py                                # 交互模式
    py -3 scripts/voice_interface.py --text "当前预警有哪些" --no-tts   # 单次文本问答
    py -3 scripts/voice_interface.py --demo --no-tts                  # 演示模式
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys

# ---------------------------------------------------------------------------
# 常量与内置数据快照（v1.19.0，快照日期 2026-11-08）
# ---------------------------------------------------------------------------

VERSION = "1.20.0"
SNAPSHOT_DATE = "2026-11-29"
PRICE_DATE = "2026-11-27"       # 美股收盘（感恩节 11-26 休市、11-27 黑五半日）
PRICE_DATE_CN = "2026-11-27"    # A 股收盘

WATERMARK = "[LS框架推演·基于公开言论·非本人·非投资建议]"
TTS_WATERMARK = "以上为LS框架推演，基于公开言论，非本人观点，非投资建议。"


def _cn_date(iso: str) -> str:
    """2026-10-21 -> 2026年10月21日（供播报正文使用，避免在字符串里硬写日期）。"""
    y, m, d = iso.split("-")
    return f"{int(y)}年{int(m)}月{int(d)}日"


DATA_SNAPSHOT = {
    "snapshot_date": SNAPSHOT_DATE,
    "price_date": PRICE_DATE,
    "price_date_cn": PRICE_DATE_CN,
    # 证据等级：A=监管文件/公司财报 B=可核验收盘价 C=主流媒体交叉报道 D=单一媒体转述 E=传闻
    "prices_us": {
        "AXTI": "11月27日收盘36.37美元，当日上涨13.73%；较52周高点143.16美元回撤约74.6%；三季报10月29日盘后披露超预期（营收7340万美元增长162%、Q4指引约9000万美元、订单储备超5亿美元）、Tongmei私募融资约5.45亿美元；财报后与11月中下旬板块震荡中创出52周低点10.12美元（证据A/B，2026-11-27）",
        "AAOI": "11月27日收盘40.90美元，当日上涨10.48%；较52周高点233.67美元回撤约82.5%；三季报11月5日披露超预期但Q4指引低于一致预期（3.85亿至4.2亿对427.26M）；11月23日与现有超大规模Tier 1客户签多年期800G协议（追踪器口径预计10亿至15亿美元、客户未承诺出资、第二笔5倍大协议据称在最终阶段）；约11月16日设立第四轮最高5.5亿美元ATM——反复ATM结构第四实证（证据A/B/C，2026-11-27）",
        "SIVE": "瑞典上市，美国场外代码SIVEF，11月27日收1.225美元、当日上涨5.79%、较52周高点11.25美元回撤约89.1%；三季报已从11月26日顺延至11月30日（约欧洲中部时间18点）尚未披露；11月11日与WT Microelectronics签战略分销协议；持续经营事项属2025年报旧事项（证据B，2026-11-27）",
    },
    "prices_cn": {
        "中际旭创": "11月27日收盘516.15元，涨停（涨19.98%）；11月17日收盘低点393.00元、低点以来反弹31.3%；较6月22日前复权高点1415.69元回撤约63.5%；三季报已披露（前三季归母222.38亿元增长211.81%）；11月27日国常会定调资本市场+订单能见度至2027-2028年推动光模块涨停潮（证据A/B，2026-11-27）",
        "新易盛": "11月27日收盘226.84元，涨停（涨20.00%）；11月18日收盘低点158.21元、低点以来反弹43.4%；较7月盘中高点618.87元回撤约63.3%；三季报已披露（Q3归母环比降19.07%）；11月27日涨停潮同因：政策定调+订单能见度+无砍单（证据A/B，2026-11-27）",
        "天孚通信": "11月27日收盘160.52元，涨19.80%；较6月3日前复权高点374.00元回撤约57.1%；三季报已披露（Q3归母8.79亿元约增55%，CPO分产品收入法定未披露、兑现无法验证）；11月27日随板块大涨（证据A/B，2026-11-27）",
        "源杰科技": "11月27日收盘704.40元，涨停（涨20.00%）；较6月23日高点1967.14元回撤约64.2%；三季报已披露、落10月13日预告区间（预告可信）；11月27日涨停潮同因（证据A/B，2026-11-27）",
        "长电科技": "11月27日收盘52.58元，涨停（涨10.00%）；较7月10日高点113.82元回撤约53.8%；三季报已披露（Q3归母7.73亿元增59.99%）；11月27日涨停（证据A/B，2026-11-27）",
        "海光信息": "11月27日收盘186.37元，涨18.05%；较7月10日高点395.17元回撤约52.8%；三季报已披露（Q3归母10.48亿元环比降5.70%、现金流承压）；11月27日大涨（证据A/B，2026-11-27）",
        "英维克": "11月27日收盘33.64元，涨停（涨10.01%）；较4月20日高点93.52元回撤约64.0%；三季报已披露（Q3归母仅增0.25%、前三季降7.62%）；11月27日涨停（证据A/B，2026-11-27）",
        "江波龙": "11月27日收盘203.15元，涨13.57%；较7月1日高点749.88元回撤约72.9%；三季报已披露（Q3归母环比降44.23%、公司直言涨幅收窄）；11月27日随存储与算力链大涨（证据A/B，2026-11-27）",
    },
    # A股六位代码 -> 名称（注意：不使用 \b 边界，Unicode 下 CJK 属单词字符会导致边界失效）
    "cn_codes": {
        "300308": "中际旭创",
        "300502": "新易盛",
        "300394": "天孚通信",
        "688498": "源杰科技",
        "600584": "长电科技",
        "688041": "海光信息",
        "002837": "英维克",
        "301308": "江波龙",
    },
    "alerts": [
        "红色（截至2026-11-29，证据A）：Q3 13F已提交（2026年11月16日，报告期9月30日）——23条记录、申报总市值约15.77亿美元、较二季度202.4亿缩水约92%；结构巨变：SharonAI单一持仓4.41亿美元占27.9%成第一大仓，Bloom、Nebius、SanDisk三链全部改为看涨期权（合计18条Call、占申报市值约66%），Micron多头清零；期权价值为申报口径（名义行权价乘数量），权利金与行权结构仍不可见",
        "红色（截至2026-11-27，证据A/B）：「业绩兑现不等于价格兑现」升级为链式样本——NVDA FQ3营收1158亿美元增长103%超预期、数据中心1076亿增长110%、Q4指引1300亿美元，但股价较52周高点回撤扩大至约38.2%；CRWV三季报超预期并上调全年指引，债券收益率却升至约18%至19%；业绩最硬的标的回撤反而加深",
        "红色（截至2026-11-27，证据B）：A股算力深V反弹——旭创11月17日收盘低点393.00元、新易盛11月18日158.21元，11月27日国常会定调资本市场后全线涨停：旭创涨19.98%收516.15元、新易盛涨20.00%、天孚涨19.80%、源杰涨20.00%、长电/英维克/江波龙均涨停或大涨；低点以来旭创反弹31.3%、新易盛反弹43.4%",
        "红色（截至2026-11-27，证据B/C）：CRWV信用风险深化——2031年债收益率约18%、11月末逼近19%；三季度净利息支出8.46亿美元对营业利润约2.07亿美元；银行筹备45亿美元GPU抵押贷款出售（Meta合同池、收益率7%至7.5%）；CDS隐含五年违约概率约68%；预测市场破产概率口径约21%（D级）",
        "橙色（截至2026-11-26，证据B）：两融余额11月26日21346.42亿元，较10月30日的23431.32亿再降约2085亿；11月19日至26日五个交易日融资净偿还（11月20日单日净偿还418.81亿）；11月27日数据未发布——涨停潮发生在两融新低区，政策底与杠杆底不同步",
        "橙色（截至2026-11-19/20口径，证据C）：存储叙事反转——TrendForce预期2027年闪存价格转跌（约11月19至20日口径），SNDK当日约跌15%；11月27日黑五反弹15.96%（Kioxia演示SSD配合NVDA系统）；「内存股低估值等于历史见顶」论述出现；MU已从Leopold三季度13F持仓中消失",
        "橙色（截至2026-11-02，证据C）：Marvell同意收购Lumentum（隐含1150亿美元、预计2028年H1关闭）——光通信巨头整合新变量；11月18日行业协会口径PCB短缺预计贯穿2027年上半年、缓解不早于2028年中——新瓶颈节点入链",
        "橙色（截至2026-11-27，证据B/C）：AAOI反复ATM第四实证——约11月16日设立第四轮最高5.5亿美元ATM（Raymond James与Needham）；11月23日与Tier 1超大规模客户签多年期800G协议（预计10亿至15亿美元、客户未承诺出资）；第二笔5倍大协议据称在最终阶段；Q4指引被激光器DSP短缺封顶",
        "橙色（截至2026-11-19/20，证据A/C）：Anthropic已挂牌——11月18日定价83美元、11月19日纳斯达克上市（ANT），首日开111.50美元、收97.17美元涨17.1%；11月20日早盘约跌9%；Leopold人脉合规风险升级：其妻为Anthropic CEO幕僚长，锁定期与内幕交易审查风险从预期变现实约束；挂牌后最新收盘未检索到",
        "黄色（截至2026-11-29，证据C）：Serenity窗口内（11月8日至29日）本人新表态未检索到——10月24日公开批评SIVE管理层与10月27日更高贝塔组合口径延续；粉丝数新口径未检索到（三口径并列沿用）；SIVE三季报顺延至11月30日、为其立场最近验证点",
        "黄色（截至2026-11-29，证据C）：10月CPI数值未检索到（wind库止于9月同比3.7%）；12月8至9日FOMC含点阵图为最大单一宏观事件风险；CRDO披露日两口径并列（聚合站12月1日 vs 此前12月2日）；SIVE 11月30日、CRDO 12月1至2日、FOMC 12月8至9日为下一批硬节点",
    ],

    "leopold_events": [
        "三季度13F已提交（2026年11月16日，证据A）：主主体CIK 0002045724提交（accession 0000935836-26-000610，报告期9月30日）——23条记录、申报总市值约15.77亿美元、较二季度202.4亿缩水约92%；SharonAI 8,070,950股4.41亿美元成第一大仓（占27.9%）；Bloom Call×6 3.89亿、Nebius Call×6 3.33亿、SanDisk Call×2 1.83亿（二季度第一大仓5.67亿美元股票清空改持Call）；Roundhill Memory ETF Call×4 1.40亿（存储敞口新形态）；CleanSpark 3889万、IREN 2158万、Bitdeer 2029万、Fermi 1125万四家小仓回归；Micron多头清零；18条Call占申报市值约66.2%、零Put",
        "三季度13F口径警示（证据A，2026年11月29日实测口径）：期权条目价值为申报口径（名义行权价乘数量），非市价与权利金；权利金规模、行权价与到期结构仍不可见——13F看到了重建但看不全重建；第二主体CIK 0002038540无Q3 13F（仅2026年5月18日一份）",
        "三季度13F验证结论（2026-11-29实测口径，证据A）：v1.17至v1.19的「期权常不在13F申报范围、Q3 13F也可能看不到重建」预警被部分推翻——期权重建确实部分反映于13F；但「13F无变化≠未重建」的反向推论同样不成立，两半都要说",
        "CoreWeave期权到期归零落定（2026年11月6日，证据B加自算）：正股收46.40美元远低于95美元行权价——「被强平、全额付清期权、权利金归零」案例闭环；随后11月10日CRWV三季报超预期（营收约36.6亿美元增长168%）但债券收益率18%至19%——业绩兑现不等于信用兑现",
        "Fluidstack募资推介（2026年10月29日，证据C）：彭博报道基金向自家出资人募资投向neocloud初创Fluidstack、估值400亿美元——期权重建之外新增一级市场敞口，条款与是否落地未确认",
        "二季度13F（2026年8月14日提交，报告期6月30日，证据A）：26条、申报总市值202.4亿美元；SanDisk 56.7亿加Micron 55.7亿约占55.5%；Bloom 19.0亿、台积电12.9亿、Nebius 12.3亿、CoreWeave 7.4亿、Core Scientific 6.7亿、SharonAI 4.57亿——历史截面，不代表当前",
        "2026年7月爆仓（媒体口径，证据C）：单月约负67%、约4倍杠杆、蒸发近300亿美元；7月29日约160亿美元公开仓位折价售予Citadel；规模由峰值缩至约100亿美元，未经基金官方确认",
        "去杠杆重建（2026年9月11日，证据C）：改用全额付清期权重建AI股敞口，最大损失等于权利金、规模约3.15亿美元，标的含AMD、英特尔、SK海力士、SanDisk、CoreWeave——Q3 13F实测证实Bloom、Nebius、SanDisk三链均为Call",
        "主经纪商与费用（2026年9月口径，证据C）：摩根大通巨亏后切断借贷；保留高盛并新增Clear Street；2026年已支付高盛逾2亿美元费用；窗口内无新进展",
        "SEC侧硬证据（2026年9月申报，证据A）：SharonAI于9月15日行权2674823份预付认股权证、9月17日提交13D/A；Form D/A发行累计43.46亿美元/135人——发行数据不等于基金AUM，不可混用",
        "公开发言（实测截至2026-11-29，证据D）：官网无10月至11月新文章；一手表态仍为7月24日与7月31日两封信；其妻Avital Balwit（Anthropic CEO幕僚长）——Anthropic已于11月19日挂牌（首日收97.17美元涨17.1%），锁定期与内幕交易审查风险从预期变为现实约束",
        "重要提醒（证据A，2026年报告期口径）：Q3 13F申报市值15.77亿美元为报告期9月30日截面；期权名义口径+SharonAI集中度27.9%是组合集中度新极值——引用时必须声明「报告期截面、不代表当前」",
    ],

    "serenity_events": [
        "粉丝规模（证据D，三口径并列沿用）：X页面快照约106.5万（约11月3日）；追踪器称已超百万（08-11破百万）；中文媒体75万以上（09-25）——11月窗口新口径未检索到，三口径并列引用、不自行取舍",
        "收益自报口径（证据D，冲突并存沿用）：+2411.84%（8月15日自报）与+4502.45%（Lookonchain 5-29）与「46倍/4500%」（YouTube）与下修版+122%/+3612%/-49.4%——多口径无法调和；窗口内无新口径",
        "立场反转之三（2026年10月24日，证据C）：公开批评SIVE管理层——业绩沟通未突出激光产能商业价值、纳斯达克上市时间表缺明确承诺；由10月17日加倍下注转为公开施压，仍未离场",
        "新组合（2026年10月27日，证据C）：新开更高贝塔的「It's All Over」组合；标的清单未核验，不得引用具体构成",
        "LITE口径认证（2026年10月24日发帖、10月27日更正，证据C）：引Lumentum官方口径——Greensboro 24万平方英尺改造6英寸InP、芯片级毛利下年产能上限50亿美元、首收入2028年初；追踪器更正确认系公司口径",
        "买点主张（2026年10月21日，证据D）：恐贪指数显示AI基建需求与股价估值极端背离、视2026年10月为潜在买点——11月27日涨停潮后该主张的验证度待板块企稳复核",
        "预测兑现度判定（2026年8月预测、11月核验，证据A/C）：8月20日预测DDR4三季度或再涨50%→实际10月合约环比+4%、三月累计+24%（方向兑现、幅度未达）；TrendForce 11月口径已转向「2027年闪存价格转跌预期」——预测兑现度进入反转段",
        "窗口内沉默项（截至2026-11-29，证据—）：11月8日至29日窗口内本人新表态未检索到（追踪器last checked 11-23无本人新帖）；SIVE三季报顺延至11月30日、为其立场最近验证点",
        "反身性第二实证（2026年10月7日，证据C/D）：主流媒体叙事转为粉丝后悔、跨境吹票批评——从跟单优势消失升级为组织性反噬",
        "沿用记录（2026年7月27日，证据D）：紫苏叶理论出圈；7月账户单月回撤约49.4%属历史压力测试记录",
    ],
    "invest_clock": (
        f"AI投资钟当前定位（{_cn_date(SNAPSHOT_DATE)}）：美股光通信整合期深水反弹后再度分化——NVDA FQ3营收1158亿美元增长103%超预期、Q4指引1300亿美元，但股价较52周高点回撤扩大至约38.2%；CRWV业绩超预期但债券收益率18%至19%；「业绩兑现不等于价格兑现」从个股样本升级为链式样本；"
        "Leopold Q3 13F已提交（11月16日）：申报市值约15.77亿美元、较二季度缩水约92%，期权名义口径占约66%、SharonAI单一个股27.9%成第一大仓——去杠杆第二阶段实锤（从股票全面转向期权名义+单一个股集中）；"
        "Anthropic已挂牌（11月19日，ANT，首日收97.17美元涨17.1%）——AI一级市场定价锚落地，Lockup约束与人脉合规风险同步落地；"
        "A股算力硬件深V：11月17日至18日见底（旭创393.00元、新易盛158.21元）→11月27日国常会定调资本市场后全线涨停（旭创516.15元涨停、新易盛226.84元涨停），催化含订单能见度拉长至2027至2028年与1.6T放量3.2T接棒；两融11月26日21346.42亿元、较10月30日再降约2085亿——涨停潮发生在两融新低区，政策底与杠杆底不同步；"
        "存储叙事反转：TrendForce 11月口径转向「2027年闪存价格转跌预期」（此前为续涨但放缓），SNDK较52周高点回撤约71%、MU已从Q3 13F持仓消失；"
        "光通信巨头整合：Marvell同意收购Lumentum（隐含1150亿美元、预计2028年上半年关闭）；PCB短缺预计贯穿2027年上半年（11月18日行业协会口径）——新瓶颈节点入链；"
        "宏观约束未解除：10月CPI数值未检索到（wind库止于9月3.7%）；12月8至9日FOMC含点阵图为最大单一宏观事件风险；Leopold基金进入Q3 13F披露后的重建验证期。"
        f"（来源：SKILL.md 投资钟，数据截至{SNAPSHOT_DATE}，美股价格{PRICE_DATE}收盘、A股{PRICE_DATE_CN}收盘）"
    ),
    "bet_sequence": (
        f"下注时序框架：t0 尚未被认知、t1 正在被认知、t2 瓶颈暴露、t3 机构涌入、t4 估值过热。"
        "当前定位示例：光模块制造约t3至t4、高速光芯片约t1到t2、先进封装约t2、衬底材料约t2到t3、"
        "半导体IP与EDA约t0到t1、国产AI芯片约t2。"
        f"跃迁触发条件（{_cn_date(SNAPSHOT_DATE)}）：A股光模块三季报已全部落地，11月17日至18日出现深V低点（旭创393.00元、新易盛158.21元），11月27日国常会定调后涨停潮+订单能见度拉长至2027至2028年——「政策底先行、杠杆底未到」的组合下，t2至t3判断进入「基本面信号与筹码信号背离」状态，禁止因单日涨停潮上调评分；"
        "美股下一批验证点：11月30日SIVE、12月1至2日CRDO（两口径并列）、12月8至9日FOMC；Q3 13F已落地、Anthropic已挂牌——两个一级变量均已从「预期」变为「已发生」，后续验证转入数据验证期。"
        "两条核心教训：一是方向对不等于仓位能活过波动，约4倍杠杆是反面教材；二是去杠杆只换了风险形态，全额付清期权的权利金同样可以归零（2026年10月已验证）。"
        f"（来源：SKILL.md 下注时序矩阵，{SNAPSHOT_DATE}）"
    ),
    "risk_scoring": (
        "定量风险评分为五维乘四档共20档：流动性、技术路线、客户集中、扩产执行、地缘政策。"
        f"当前要点（{_cn_date(SNAPSHOT_DATE)}）："
        "集中度新极值——Leopold Q3 13F中SharonAI单一个股占申报市值27.9%，基金组合自身的集中度同样要打分（D3镜像案例）；"
        "稀释风险再添第四实证——AAOI约11月16日设立第四轮最高5.5亿美元ATM、11月23日签Tier 1多年期800G协议（预计10亿至15亿美元、客户未承诺出资）；"
        "期权风险取代强平风险——CRWV $95 call已归零落定，但CRWV债券收益率18%至19%、CDS隐含五年违约概率约68%，信用风险接管债务叙事；"
        "业绩兑现不等于价格兑现——NVDA FQ3超预期但较52周高点回撤约38.2%、CRWV超预期但债券崩至新低；"
        "自反身性风险持续——Serenity窗口内沉默、10月24日施压SIVE管理层口径延续，SIVE 11月30日三季报为最近验证点；"
        "政策与利率风险——美联储10月CPI数值未检索到、12月8至9日FOMC含点阵图为最大单一宏观事件风险；"
        "A股拥挤度两端背离——两融11月26日21346.42亿较10月30日再降约2085亿（杠杆端续出清）vs 11月27日涨停潮（情绪端骤热），禁止单端下结论。"
        f"（来源：SKILL.md 风险评分体系，{SNAPSHOT_DATE}）"
    ),
    "a_share_note": (
        f"A股映射当前状态（{_cn_date(SNAPSHOT_DATE)}）：跟踪清单8只代码，覆盖光模块、光芯片、先进封装、国产AI芯片、液冷、存储模组六个环节。"
        "三季报8家全部正式披露完毕（口径沿用）：旭创前三季归母222.38亿元增211.81%兑现、源杰落预告区间；新易盛、江波龙、海光Q3归母环比转降、英维克增收不增利延续。"
        "11月深V：旭创11月17日收盘低点393.00元（较11月6日的448.00元再跌12.3%）→11月27日国常会定调资本市场后涨停收516.15元（较低点反弹31.3%、较6月高点回撤收窄至约63.5%）；新易盛11月18日低点158.21元→11月27日涨停收226.84元（较低点反弹43.4%）；"
        "催化三重：午间国常会「资本市场事关经济发展大局」定调+光模块订单能见度拉长至2027至2028年+超跌估值修复；高盛测算1.6T出货2026年约3283万只、2027年约7136万只，3.2T 2027年约2304万只（C级转述）。"
        "拥挤度：两融11月26日余额21346.42亿元、较10月30日再降约2085亿（东财API逐日实测）；涨停潮发生在两融新低区——政策底与杠杆底不同步；公募Q4电子通信仓位新值未检索到。"
        "提醒：映射仅为方法论演示，不构成个股推荐。"
    ),
}

# ---------------------------------------------------------------------------
# 意图定义与匹配
# ---------------------------------------------------------------------------

# 每个意图：若干正则模式（大小写不敏感）。注意：全部避免使用 \b —— Unicode 模式下
# CJK 被视为单词字符，\b 在中英文混排时行为不可靠；改用关键词子串与字母环视守卫。
INTENT_PATTERNS = {
    "exit": [r"退出", r"再见", r"结束对话", r"拜拜", r"(?<![a-z])quit(?![a-z])", r"(?<![a-z])exit(?![a-z])"],
    "help": [r"帮助", r"怎么用", r"使用说明", r"(?<![a-z])help(?![a-z])"],
    "alerts": [r"预警", r"警报", r"风险信号", r"拥挤度", r"两融", r"加息", r"(?<![a-z])alert(?![a-z])"],
    "leopold": [r"leopold", r"13f", r"爆仓", r"margin", r"citadel", r"situational", r"持仓事件",
                r"基金事件", r"全额付清期权", r"期权重建", r"重建仓"],
    "serenity": [r"serenity", r"安静哥", r"aleabitoreddit", r"白毛股神", r"反身性", r"跟单"],
    "prices": [r"价格", r"股价", r"行情", r"报价", r"axti", r"aaoi", r"sive", r"crdo", r"xfab", r"快照"],
    "a_share": [r"a股", r"中际旭创", r"新易盛", r"天孚通信", r"源杰科技", r"长电科技",
                r"海光信息", r"英维克", r"江波龙", r"光模块", r"国内股票", r"映射"],
    "invest_clock": [r"投资钟", r"周期定位", r"象限"],
    "bet_sequence": [r"下注时序", r"时序", r"(?<![a-z0-9])t0(?![a-z0-9])", r"(?<![a-z0-9])t4(?![a-z0-9])", r"下注次序"],
    "risk_scoring": [r"风险评分", r"评分", r"五维", r"定量风险"],
}

_VALID_CODE_PREFIXES = {"60", "00", "30", "68", "83", "87", "43", "92"}

# 意图回答优先级（先匹配到的生效）：退出 > 帮助 > 具体主题
INTENT_ORDER = [
    "exit", "help", "alerts", "leopold", "serenity", "prices",
    "a_share", "invest_clock", "bet_sequence", "risk_scoring",
]

_INTENT_LABELS = {
    "alerts": "预警中心",
    "leopold": "Leopold 持仓事件",
    "serenity": "Serenity 动态",
    "prices": "价格快照",
    "a_share": "A股映射",
    "invest_clock": "AI投资钟",
    "bet_sequence": "下注时序",
    "risk_scoring": "风险评分",
}


def normalize_text(text: str) -> str:
    """去首尾空白并转小写，供意图匹配使用。"""
    return (text or "").strip().lower()


def extract_a_share_code(text: str) -> str | None:
    """提取A股六位代码。

    不使用 \\b（Unicode 下 CJK 为单词字符，边界在中英文混排时失效），
    改用前后非数字环视；并做上下文 guard：只接受合法交易所前缀；
    含中文语境时扫描提取，纯数字输入则要求整串精确匹配，
    避免误吞电话号/订单号等普通数字串。
    """
    if not text:
        return None
    stripped = text.strip()
    # guard 1：整串就是六位代码（语音/键盘直接输入场景）
    if re.fullmatch(r"\d{6}", stripped) and stripped[:2] in _VALID_CODE_PREFIXES:
        return stripped
    # guard 2：含中文语境时扫描提取（排除七位以上数字串）
    has_cn_context = bool(re.search(r"[\u4e00-\u9fff]", stripped))
    if not has_cn_context:
        return None
    for m in re.finditer(r"(?<!\d)(\d{6})(?!\d)", stripped):
        code = m.group(1)
        if code[:2] in _VALID_CODE_PREFIXES:
            return code
    return None


def match_intent(text: str) -> str:
    """返回意图 key；无法识别时返回 'help'。"""
    norm = normalize_text(text)
    if not norm:
        return "help"
    # A股代码 guard：裸代码直接映射到 A 股意图
    if extract_a_share_code(text):
        return "a_share"
    for intent in INTENT_ORDER:
        for pattern in INTENT_PATTERNS[intent]:
            if re.search(pattern, norm):
                return intent
    return "help"


# ---------------------------------------------------------------------------
# 回答构建
# ---------------------------------------------------------------------------

def _join_spoken(lines: list[str]) -> str:
    """用句号串接朗读行，剥掉行尾标点以免出现"。。"。"""
    return "。".join(line.rstrip("。；;，,") for line in lines if line)


def _alerts_text() -> str:
    lines = [f"当前预警快照，共{len(DATA_SNAPSHOT['alerts'])}条，数据日期{_cn_date(SNAPSHOT_DATE)}"]
    lines.extend(f"第{idx}，{item}" for idx, item in enumerate(DATA_SNAPSHOT["alerts"], 1))
    lines.append("提醒：预警只表示数据是否还可信，不等于买卖信号")
    return _join_spoken(lines) + "。"


def _leopold_text() -> str:
    lines = [f"Leopold 基金最新事件，截至{_cn_date(SNAPSHOT_DATE)}"]
    lines.extend(f"第{idx}，{item}" for idx, item in enumerate(DATA_SNAPSHOT["leopold_events"], 1))
    return _join_spoken(lines) + "。"


def _serenity_text() -> str:
    lines = [f"Serenity 最新动态，截至{_cn_date(SNAPSHOT_DATE)}"]
    lines.extend(f"第{idx}，{item}" for idx, item in enumerate(DATA_SNAPSHOT["serenity_events"], 1))
    lines.append("提醒：其帖子本身已成为市场变量，跟单优势可能已消失，下跌期还会出现组织性反噬")
    return _join_spoken(lines) + "。"


def _prices_text() -> str:
    us = DATA_SNAPSHOT["prices_us"]
    parts = [
        f"美股价格快照，{_cn_date(PRICE_DATE)}收盘："
        + "；".join(f"{sym}：{desc}" for sym, desc in us.items())
        + "。"
    ]
    parts.append(
        f"A股价格快照，{_cn_date(PRICE_DATE_CN)}收盘："
        + "；".join(f"{name}{desc}" for name, desc in DATA_SNAPSHOT["prices_cn"].items())
        + "。"
    )
    parts.append("提醒：以上为内置快照，不联网更新，操作前请独立复核最新行情。")
    return "".join(parts)


def _a_share_text(code: str | None = None) -> str:
    if code:
        name = DATA_SNAPSHOT["cn_codes"].get(code)
        if name:
            detail = DATA_SNAPSHOT["prices_cn"].get(name, "暂无最新记录")
            return f"代码{code}对应{name}（A股快照{_cn_date(PRICE_DATE_CN)}）：{detail}。提醒：仅为方法论演示，不构成推荐。"
        return f"代码{code}不在本框架跟踪清单中，请自行研究。提醒：不构成推荐。"
    return DATA_SNAPSHOT["a_share_note"]


def _help_text() -> str:
    topics = "、".join(_INTENT_LABELS.values())
    return (
        f"LS融合框架语音问答，版本{VERSION}，数据快照{SNAPSHOT_DATE}。"
        f"可以问：{topics}。说退出结束对话。"
        "所有回答仅为框架推演，不构成投资建议。"
    )


def build_response(text: str) -> str:
    """根据输入文本生成带水印的完整回答。"""
    intent = match_intent(text)
    if intent == "exit":
        return "再见。"
    if intent == "help":
        body = _help_text()
    elif intent == "alerts":
        body = _alerts_text()
    elif intent == "leopold":
        body = _leopold_text()
    elif intent == "serenity":
        body = _serenity_text()
    elif intent == "prices":
        body = _prices_text()
    elif intent == "a_share":
        body = _a_share_text(extract_a_share_code(text))
    elif intent == "invest_clock":
        body = DATA_SNAPSHOT["invest_clock"]
    elif intent == "bet_sequence":
        body = DATA_SNAPSHOT["bet_sequence"]
    elif intent == "risk_scoring":
        body = DATA_SNAPSHOT["risk_scoring"]
    else:  # pragma: no cover - match_intent 已兜底
        body = _help_text()
    if intent == "exit":
        return body
    return f"{body}\n{WATERMARK}"


# ---------------------------------------------------------------------------
# TTS（Windows SAPI，失败降级打印）
# ---------------------------------------------------------------------------

def _strip_for_speech(text: str) -> str:
    """朗读前去掉 markdown/符号噪音与水印文本（水印用口播版替代）。"""
    cleaned = text.replace(WATERMARK, "").replace("[", "").replace("]", "")
    cleaned = re.sub(r"[#*`>|]", "", cleaned)
    return cleaned.strip()


def speak(text: str, use_tts: bool = True) -> None:
    """输出回答：优先 SAPI 朗读，任何失败都降级为终端打印。"""
    print(text)
    if not use_tts:
        return
    speech = _strip_for_speech(text) + "。" + TTS_WATERMARK
    try:
        # 通过单引号参数字符串传递，转义内部单引号；仅用系统自带 SAPI，不联网。
        escaped = speech.replace("'", "''")
        cmd = [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
            f"$v = New-Object -ComObject SAPI.SpVoice; $v.Speak('{escaped}') | Out-Null",
        ]
        subprocess.run(cmd, capture_output=True, timeout=120, check=True)
    except Exception:
        print("[TTS 不可用，已降级为纯文本输出]")


# ---------------------------------------------------------------------------
# 运行模式
# ---------------------------------------------------------------------------

def run_once(text: str, use_tts: bool = True) -> str:
    response = build_response(text)
    speak(response, use_tts=use_tts)
    return response


def run_demo(use_tts: bool = True) -> None:
    samples = [
        "当前预警有哪些",
        "Leopold 基金最近发生了什么",
        "Serenity 最近怎么说",
        "价格快照",
        "A股光模块现在什么状态",
        "投资钟怎么定位",
        "下注时序",
        "风险评分",
    ]
    for sample in samples:
        print(f"\n>>> {sample}")
        run_once(sample, use_tts=use_tts)


def run_interactive(use_tts: bool = True) -> None:
    # STT 无零依赖系统方案，按设计约定降级为键盘输入
    print(_help_text())
    print("（直接输入问题，输入 退出 结束。语音识别不可用时以键盘输入代替。）")
    while True:
        try:
            user_input = input("\n你> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见。")
            break
        if not user_input:
            continue
        if match_intent(user_input) == "exit":
            speak("再见。", use_tts=use_tts)
            break
        run_once(user_input, use_tts=use_tts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=f"LS 融合框架零依赖语音交互 v{VERSION}（数据快照 {SNAPSHOT_DATE}）"
    )
    parser.add_argument("--text", help="单次问答：直接传入问题文本")
    parser.add_argument("--demo", action="store_true", help="演示模式：逐个意图各答一遍")
    parser.add_argument("--no-tts", action="store_true", help="禁用语音朗读，仅打印文本")
    args = parser.parse_args(argv)

    use_tts = not args.no_tts
    if args.text:
        run_once(args.text, use_tts=use_tts)
    elif args.demo:
        run_demo(use_tts=use_tts)
    else:
        run_interactive(use_tts=use_tts)
    return 0


if __name__ == "__main__":
    sys.exit(main())
