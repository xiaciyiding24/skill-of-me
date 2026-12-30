#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""三阶段会议辅助引擎(纯标准库):prepare / hint / followup。

- prepare:  会前准备包(谈判预案 / 商务洽谈预案 / 面试准备包),落 outputs/ 并提醒老板审阅
- hint:     会中实时提示卡(DISC 人格推断 / 异议检测 / 成交流失信号 / 红线告警),输出到 stdout
- followup: 会后跟进节奏(alerts.json 逐条写入) + 谈判复盘 / 候选人对比与 offer/拒信草稿

词库全部集中在模块顶部常量,便于维护。
"""
from __future__ import annotations
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _THIS_DIR.parent / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import config
import state
from . import _common

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# ---------------------------------------------------------------------------
# 词库 / 规则常量
# ---------------------------------------------------------------------------

# DISC 人格推断关键词(对方发言)
DISC_KEYWORDS = {
    "D": ("直接", "结果", "多少钱", "重点", "拍板", "废话", "效率", "底价", "一句话"),
    "I": ("感觉", "朋友", "有意思", "聊聊", "不错", "喜欢", "缘分", "交个朋友", "好说"),
    "S": ("稳定", "保障", "商量", "风险", "售后", "长期", "放心", "踏实", "安心"),
    "C": ("数据", "对比", "条款", "细节", "为什么", "报告", "检测", "证据", "具体"),
}
DISC_NAMES = {"D": "支配型", "I": "影响型", "S": "稳健型", "C": "谨慎型"}
DISC_STRATEGY = {
    "D": "对方重结果与效率:直奔主题给结论与选项,少铺垫过程。",
    "I": "对方重关系与感觉:多寒暄认同,用故事与氛围带动,别堆数据。",
    "S": "对方重稳定与保障:多给确定性与安全感,不催促,给足考虑时间。",
    "C": "对方重数据与细节:给依据、对比与细节,经得起追问。",
}

# 异议识别词 + 农业场景话术(每类 2 条)。prepare 的"异议 Top5"取前 5 类。
OBJECTION_RULES = {
    "价格": {
        "detect": ("太贵", "便宜点", "优惠", "降价", "打折", "价格高", "超预算"),
        "scripts": [
            "把单价拆到终端:按出成率和损耗折算,每份成本仍在合理区间,售价完全撑得住。",
            "价格可以谈,但建议绑定量来谈:量上一个台阶,我们给出阶梯价,双方都有空间。",
        ],
    },
    "账期": {
        "detect": ("账期", "月结", "压款", "赊", "货到付款", "回款"),
        "scripts": [
            "农产品周转快、保鲜期短,惯例是预付 30% + 发货前结清;首批合作可放宽到货到付款。",
            "如果账期是硬需求,可以谈:月结 30 天需以长期框架协议 + 稳定月采购量为前提。",
        ],
    },
    "起订量": {
        "detect": ("起订", "量少试试", "订不了那么多", "先要一点", "试单"),
        "scripts": [
            "可以先走样品单:寄 1-2 箱样品,确认品质后按协商量起订,卖完再补不压库存。",
            "起订量是为了保证批次一致性;真要小量试,可以拼当季同地块/同批次货源,品质不打折。",
        ],
    },
    "质量": {
        "detect": ("稳定吗", "批次差异", "瑕疵", "品质", "不均匀", "霉", "虫", "农残"),
        "scripts": [
            "每批次附农残检测报告与分级记录,按约定等级供货,批次可追溯。",
            "批次差异我们用同地块 + 同品种 + 同管理方式锁定;到货 7 日内可复检,不合格包退换。",
        ],
    },
    "物流": {
        "detect": ("运费", "损耗", "到货", "物流", "快递", "几天到", "破损", "冷链"),
        "scripts": [
            "默认专线/冷链,按品类做防震保湿包装,运输损耗按约定承担,到货称重验收。",
            "量大可走整车物流摊薄运费;主产区发出 1-3 天可达周边主要城市。",
        ],
    },
    "竞争": {
        "detect": ("别家", "别家便宜", "在用别家", "别家给", "其他供应商", "别人家"),
        "scripts": [
            "别家低价可能混级或压规格;我们同价位敢比检测报告和分级标准,欢迎拿样品盲评对比。",
            "不比单价比到手成本:低损耗、高合格率意味着更少挑拣和退换,综合成本反而更低。",
        ],
    },
}

# 成交 / 流失信号
DEAL_SIGNALS = ("怎么付款", "合同", "发票", "什么时候发货", "样品", "啥时候发货", "怎么合作", "签")
LOSS_SIGNALS = ("再想想", "太贵了", "不需要", "以后再说", "再看看", "考虑考虑", "回头联系")

# 红线词(我方发言,命中即告警)
REDLINE_WORDS = ("保证质量100%", "绝对没问题", "账期随便", "价格随便谈", "保底", "稳赚")

# 我方发言前缀;其余带前缀的一律视为对方
# 注意:不含"我"——候选人自述常以"我:..."开头,会被误判为我方发言
OUR_PREFIXES = ("销售", "HR", "老板", "我方", "面试官", "客服")

# 面试回答扎实的线索:具体数字 / STAR 要素
STAR_KEYWORDS = ("情境", "当时", "行动", "结果", "首先", "然后", "最后", "负责", "完成")

# 商务合作模式对比知识库(投入/风险/收益/适用条件)
BIZ_MODELS = {
    "经销": ("我方供货 + 品牌授权,对方压货",
             "对方库存风险转移给我方账期压力小;但渠道管控弱",
             "走量快、现金流好",
             "对方有成熟渠道与仓储,能承得起起订量"),
    "联名": ("双方品牌与研发共投",
             "品牌调性不合会互相拖累,周期长",
             "品牌溢价与互相导流",
             "双方客群重叠、品牌量级相当"),
    "寄售": ("我方铺货,售出结算",
             "库存与损耗全在我方,资金占用大",
             "低门槛进新渠道,动销数据真实",
             "新渠道试水期,对方不愿压货"),
    "定制": ("按需分级/包装/贴牌,对方预付",
             "起订量与规格沟通成本高",
             "毛利高、粘性强",
             "对方有稳定自有品牌与明确规格需求"),
}

# 面试结构化题库模板(12 题:基础 4 / 实操 4 / 情景 2 / 稳定性 2)
INTERVIEW_QUESTIONS_COMMON = {
    "基础": [
        "请简单介绍你自己,以及和{role}相关的经历。",
        "你为什么想来做{role}?对我们公司了解多少?",
        "你过往工作中最有成就感的一件事是什么?",
        "你对农业经营(种/养/加工/销售)的整体理解是什么?",
    ],
    "情景": [
        "如果连续暴雨导致田间积水或圈舍受淹,你会怎么处理?",
        "如果到货品质不合格而供应商坚持说没问题,你怎么办?",
    ],
    "稳定性": [
        "这份工作需要驻基地/早起/季节性加班,你的家庭和生活安排能支持吗?",
        "未来 3 年你的职业规划是什么?打算长期在农业行业发展吗?",
    ],
}
INTERVIEW_PRACTICAL = {
    "planting": [
        "作物成熟度的判断标准是什么?采收时怎么把关?",
        "基肥、追肥、叶面肥分别在什么时期使用?各起什么作用?",
        "发现病虫害迹象时,你的排查与绿色防控流程是什么?",
        "如何根据土壤墒情和作物长势决定灌溉与施肥量?",
    ],
    "livestock": [
        "如何判断畜禽达到出栏/淘汰标准?出栏前要做哪些准备?",
        "不同生长阶段的饲喂标准有什么差异?怎么控制料肉比?",
        "养殖场生物安全与日常消毒流程,请具体说明。",
        "发现异常死亡或疫病征兆时,你的上报与处置流程是什么?",
    ],
}
_LIVESTOCK_ROLE_HINTS = ("养殖", "畜牧", "兽医", "饲养", "水产", "猪", "鸡", "牛", "羊")


def interview_questions(role: str) -> dict[str, list[str]]:
    """按岗位组装 12 题;岗位含养殖线索时用养殖实操题,否则用种植实操题。"""
    is_livestock = any(k in (role or "") for k in _LIVESTOCK_ROLE_HINTS)
    return {
        "基础": list(INTERVIEW_QUESTIONS_COMMON["基础"]),
        "实操": list(INTERVIEW_PRACTICAL["livestock" if is_livestock else "planting"]),
        "情景": list(INTERVIEW_QUESTIONS_COMMON["情景"]),
        "稳定性": list(INTERVIEW_QUESTIONS_COMMON["稳定性"]),
    }

# 面试 5 维胜任力与观察要点
INTERVIEW_DIMENSIONS = {
    "基础背景": "从业年限、相关岗位经历、可验证的过往职责",
    "实操表现": "工艺细节是否说得清、有无一线操作手感、术语是否准确",
    "文化契合": "是否认同农业节奏(早起/驻基地/季节性)、团队与学习态度",
    "稳定性": "家庭支持度、职业规划是否落地、离职原因是否合理",
    "表达逻辑": "回答是否有结构(情境-行动-结果)、数字是否经得起追问",
}

# 追问树(固定规则)
FOLLOWUP_TREE = [
    ("回答笼统、无细节", "能举个具体例子吗?当时是什么情况?"),
    ("回答含数字", "这个数字是哪里来的?你自己核过吗?占比/口径是什么?"),
    ("提及离职/换工作", "当时离开的真实原因是什么?如果同样情况在我们这发生,你会怎么处理?"),
]

# 跟进节奏表(grade -> [(T+天数, 触点动作)])
FOLLOWUP_CADENCE = {
    "A": [
        (0, "发送会议纪要与合同草稿,约定签署时间"),
        (1, "寄出样品并电话确认合同条款"),
        (2, "电话推进:确认签约与预付款安排"),
        (4, "促单:提醒真实截止(批次库存/产季窗口)"),
        (7, "收口:完成签约,否则降级按 B 级节奏跟进"),
    ],
    "B": [
        (0, "发送会议纪要与产品资料"),
        (2, "发送案例与检测/分级报告,解答初步疑问"),
        (5, "回访答疑:针对遗留异议逐一回应"),
        (10, "邀约基地/加工厂参观或寄样试用"),
        (15, "评估意向:升级 A 或降级 C,更新跟进节奏"),
    ],
    "C": [
        (1, "发送资料保持触达"),
        (7, "价值触达:分享产季动态/新批次信息"),
        (21, "再次邀约沟通,评估是否激活"),
    ],
    "D": [
        (3, "礼貌收尾:感谢时间,留联系方式"),
        (30, "激活一次:新产季/新批次时重新触达"),
    ],
}

# ---------------------------------------------------------------------------
# 会前准备包 prepare
# ---------------------------------------------------------------------------
def _concession_ladder(concessions: list) -> list:
    """让步项按'先小后大'排序成阶梯:从文案中提取数字,数字小的先让;无数字保持原顺序排后。"""

    def key(item):
        m = re.search(r"(\d+(?:\.\d+)?)", str(item))
        return (0, float(m.group(1))) if m else (1, 0.0)

    return sorted((str(c) for c in concessions), key=key)


def _customer_background(customer_id: str) -> list[str]:
    """按 customer_id(或名称)查 customers 表,返回客户背景行;查不到标注新客户。"""
    if not customer_id:
        return ["- 未提供 customer_id,按新客户处理"]
    for c in state.read("customers"):
        if not isinstance(c, dict):
            continue
        if c.get("customer_id") == customer_id or c.get("name") == customer_id:
            return [
                f"- 客户:{c.get('name', '?')}({c.get('customer_id', '?')})",
                f"- 公司/平台:{c.get('company', '?')} / {c.get('platform', '?')}",
                f"- 状态:{c.get('status', '?')}",
                f"- 首次接触:{c.get('first_contact', '?')},最近接触:{c.get('last_contact', '?')}",
                f"- 合作历史/备注:{c.get('notes') or '暂无记录'}",
            ]
    return [f"- **新客户**(customers 表未查到 {customer_id}),会前先补建档"]


def _prepare_negotiation(ctx: dict) -> list[str]:
    partner = ctx.get("partner", "客户")
    sku = ctx.get("sku", "当前批次")
    quantity = ctx.get("quantity", "1000")
    unit = ctx.get("unit", "kg")
    target = ctx.get("target_cny", "???")
    floor = ctx.get("floor_cny", "???")
    concessions = ctx.get("concessions", [])
    must_keep = ctx.get("must_keep", [])
    ladder = _concession_ladder(concessions)

    lines = [
        f"# 谈判预案 - 与{partner}({sku})",
        f"**生成时间:** {_common.now_str()}  ",
        f"**标的:** {sku} × {quantity}{unit}",
        "## 一、客户背景",
        *_customer_background(ctx.get("customer_id", "")),
        "## 二、价格策略",
        "",
        "| 项目 | 内容 |",
        "|------|------|",
        f"| 目标价 | ¥{target}/kg |",
        f"| 底价(红线) | ¥{floor}/kg |",
    ]
    if ladder:
        lines.append("\n**让步阶梯(先小后大,逐级释放,每级都要换到对方承诺):**")
        for i, c in enumerate(ladder, 1):
            lines.append(f"{i}. 第{i}级让步:{c}")
    else:
        lines.append("\n**让步阶梯:** 未提供 concessions,会前必须找老板确认")
    if must_keep:
        lines.append("\n**必须守住(不可松口):**")
        for k in must_keep:
            lines.append(f"- {k}")
    lines += [
        "## 三、BATNA 建议",
        "",
        "- 最佳替代方案:该批次转投现有复购客户或电商平台零售(优质农产品不愁卖,只是回款慢)。",
        f"- 谈判底线:低于 ¥{floor}/{unit} 即启动 BATNA,礼貌收尾不硬谈。",
        "- 底气来源:当季可售批次有限,产季窗口本身就是我方筹码。",
        "## 四、预案异议 Top5 及应答",
    ]
    for name, rule in list(OBJECTION_RULES.items())[:5]:
        lines.append(f"\n### {name}类")
        for s in rule["scripts"]:
            lines.append(f"- {s}")
    lines += [
        "## 五、议程与开场策略",
        "",
        "1. 开场 5 分钟:先聊对方生意与采购/使用场景(摸清需求再报价)。",
        "2. 我方 10 分钟:产地/基地优势 + 批次可追溯 + 检测分级数据,建立品质锚点。",
        "3. 报价 15 分钟:先抛目标价,沉默等对方先出价;让步必须逐级换条件。",
        "4. 条款 10 分钟:付款/物流/质量异议条款一次谈清,避免二次谈判。",
        "5. 收尾 5 分钟:当场定下一步(样品/合同/发货),加微信留钩子。",
    ]
    return lines


def _prepare_biz_talk(ctx: dict) -> list[str]:
    partner = ctx.get("partner", "合作方")
    topic = ctx.get("topic", "合作洽谈")
    our_assets = ctx.get("our_assets", ["自有种养基地与可追溯批次", "分级/包装/冷链加工能力"])
    their_assets = ctx.get("their_assets", ["渠道与客群"])
    models = ctx.get("models", ["经销", "联名", "寄售", "定制"])

    lines = [
        f"# 商务洽谈预案 - 与{partner}({topic})",
        f"**生成时间:** {_common.now_str()}",
        "## 一、双方资源盘点",
        "",
        "| 方 | 资源 |",
        "|----|------|",
    ]
    lines.append(f"| 我方 | {'、'.join(our_assets)} |")
    lines.append(f"| 对方({partner}) | {'、'.join(their_assets)} |")
    lines += [
        "## 二、合作模式对比",
        "",
        "| 模式 | 投入 | 风险 | 收益 | 适用条件 |",
        "|------|------|------|------|----------|",
    ]
    for m in models:
        inv, risk, gain, cond = BIZ_MODELS.get(
            m, ("双方投入待谈", "风险待评估", "收益待测算", "适用条件待确认"))
        lines.append(f"| {m} | {inv} | {risk} | {gain} | {cond} |")
    lines += [
        "## 三、底线与禁区",
        "",
        "- 价格禁区:任何模式不得击穿出厂底价(具体数字找老板确认)。",
        "- 品牌禁区:联名/贴牌不得稀释自有品牌产地标识。",
        "- 资金禁区:寄售铺货量不超过月产能 30%,账期最长月结 30 天。",
        "- 品质禁区:定制规格不得降低分级与检测标准。",
        "## 四、议程策略",
        "",
        "1. 开场:先听对方讲渠道与客群,确认其真实诉求(要货?要品牌?要定制?)。",
        "2. 展示:资源盘点对表,找互补点,不急于定模式。",
        "3. 模式探讨:按对比表逐一过,先排除双方都不合适的,再深谈 1-2 个。",
        "4. 框架:只谈框架条款(模式/投入/分成/期限),细节留到 MOU 阶段。",
        "5. 收尾:约定 MOU 起草方与下次时间,行动项当场确认责任人与截止。",
    ]
    return lines


def _prepare_interview(ctx: dict) -> list[str]:
    candidate = ctx.get("candidate", "候选人")
    role = ctx.get("role", "岗位")
    focus = ctx.get("focus", [])

    # 组装 12 题
    questions: list[tuple[str, str]] = []
    for cat, qs in interview_questions(role).items():
        for q in qs:
            questions.append((cat, q.replace("{role}", role)))
    # focus 关键词必须出现在至少 2 题:不足时改写题目显式嵌入(优先改未被改过的题)
    rewritten: set[int] = set()
    for kw in focus:
        hits = [i for i, (_, q) in enumerate(questions) if kw in q]
        need = 2 - len(hits)
        if need > 0:
            order = [i for i, (c, _) in enumerate(questions)
                     if c == "实操" and i not in hits and i not in rewritten]
            order += [i for i, (c, _) in enumerate(questions)
                      if c == "基础" and i not in hits and i not in rewritten]
            order += [i for i, (c, _) in enumerate(questions)
                      if c == "情景" and i not in hits and i not in rewritten]
            # 未改写题不够时才复用已改写题
            order += [i for i, (c, _) in enumerate(questions) if i not in hits and i in rewritten]
            for i in order[:need]:
                cat, q = questions[i]
                questions[i] = (cat, q.rstrip("?？。") + f",请重点结合{kw}展开?")
                rewritten.add(i)

    lines = [
        f"# 面试准备包 - {candidate}({role})",
        f"**生成时间:** {_common.now_str()}",
        "## 一、岗位胜任力维度(5 维)",
        "",
        "| 维度 | 考察要点 |",
        "|------|----------|",
    ]
    for dim, point in INTERVIEW_DIMENSIONS.items():
        lines.append(f"| {dim} | {point} |")
    if focus:
        lines.append(f"\n**本场重点关注:** {'、'.join(focus)}")
    lines.append("## 二、结构化题库(12 题)")
    cur_cat = None
    idx = 0
    for cat, q in questions:
        if cat != cur_cat:
            cur_cat = cat
            lines.append(f"\n### {cat}题")
        idx += 1
        lines.append(f"{idx}. {q}")
    lines += [
        "## 三、可打印评分卡(每维 1-5 分)",
        "",
        "| 维度 | 观察要点 | 评分(1-5) |",
        "|------|----------|-----------|",
    ]
    for dim, point in INTERVIEW_DIMENSIONS.items():
        lines.append(f"| {dim} | {point} |  |")
    lines += [
        "## 四、追问树",
        "",
        "| 触发情形 | 追问话术 |",
        "|----------|----------|",
    ]
    for trigger, probe in FOLLOWUP_TREE:
        lines.append(f"| {trigger} | {probe} |")
    return lines


def prepare(meeting_type: str, ctx: dict, output_path: Path | None = None) -> dict:
    """生成会前准备包,落 outputs/,并 append_alert 提醒老板审阅。"""
    builders = {
        "negotiation": ("谈判预案", _prepare_negotiation),
        "biz_talk": ("商务洽谈预案", _prepare_biz_talk),
        "interview": ("面试准备包", _prepare_interview),
    }
    if meeting_type not in builders:
        raise ValueError(f"prepare 不支持的类型:{meeting_type}(支持:{sorted(builders)})")
    name, builder = builders[meeting_type]
    lines = builder(ctx)

    who = ctx.get("partner") or ctx.get("candidate") or meeting_type
    if output_path is None:
        output_path = config.OUTPUTS_DIR / (
            f"prepare_{meeting_type}_{_common.safe_filename(who)}_{_common.today_str()}.md")
    _common.write_md(output_path, lines)
    _common.append_alert(
        "info", _common.owner_of(meeting_type),
        f"{name}已生成:{who},请老板审阅后使用({output_path.name})",
        title=f"{name}:{who}")
    return {"path": str(output_path), "type": meeting_type, "name": name}

# ---------------------------------------------------------------------------
# 会中实时提示卡 hint
# ---------------------------------------------------------------------------
def _parse_speakers(transcript: str) -> tuple[list[str], list[str]]:
    """按说话人前缀拆分发言。返回 (对方句子列表, 我方句子列表)。"""
    theirs, ours = [], []
    for raw in transcript.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^([^：:]{1,10})[：:](.*)$", line)
        if m:
            speaker, content = m.group(1).strip(), m.group(2).strip()
        else:
            speaker, content = "", line
        if not content:
            continue
        if speaker and any(speaker.startswith(p) for p in OUR_PREFIXES):
            ours.append(content)
        else:
            theirs.append(content)
    return theirs, ours


def _disc_profile(their_sentences: list[str]) -> dict:
    """DISC 人格推断:关键词计数,输出主型+次型(前二相对差<20% 标混合型)+策略。"""
    text = "\n".join(their_sentences)
    scores = {t: sum(1 for kw in kws if kw in text) for t, kws in DISC_KEYWORDS.items()}
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    (t1, s1), (t2, s2) = ranked[0], ranked[1]
    if s1 == 0:
        return {"primary": "", "secondary": "", "label": "信息不足",
                "scores": scores, "strategy": "对方发言太少,先多提问收集信息再判断。"}
    mixed = s2 > 0 and (s1 - s2) / s1 < 0.2
    label = (f"{t1}/{t2} 混合型({DISC_NAMES[t1]}+{DISC_NAMES[t2]})" if mixed
             else f"{t1} {DISC_NAMES[t1]}")
    return {"primary": t1, "secondary": t2, "mixed": mixed, "label": label,
            "scores": scores, "strategy": DISC_STRATEGY[t1]}


def _detect_objections(their_sentences: list[str], ctx: dict) -> list[dict]:
    """六类异议检测:命中句 + 话术 + 可让步建议。"""
    hits = []
    for name, rule in OBJECTION_RULES.items():
        matched = [s for s in their_sentences if any(w in s for w in rule["detect"])]
        if matched:
            hits.append({"type": name, "sentences": matched[:3], "scripts": rule["scripts"]})
    concessions = ctx.get("concessions") or []
    must_keep = ctx.get("must_keep") or []
    if hits and (concessions or must_keep):
        advice = []
        if concessions:
            advice.append(f"当前异议可用「{concessions[0]}」回应")
        if must_keep:
            advice.append(f"must_keep 项({'、'.join(str(k) for k in must_keep)})不可松口")
        for h in hits:
            h["concession_advice"] = ";".join(advice)
    return hits


def _detect_signals(their_sentences: list[str]) -> dict:
    deal = [s for s in their_sentences if any(w in s for w in DEAL_SIGNALS)]
    loss = [s for s in their_sentences if any(w in s for w in LOSS_SIGNALS)]
    return {"deal": deal, "loss": loss}


def _detect_redlines(our_sentences: list[str]) -> list[str]:
    return [s for s in our_sentences if any(w in s for w in REDLINE_WORDS)]


def _interview_cues(their_sentences: list[str], ctx: dict) -> dict:
    """面试模式:回答质量线索 + checklist 覆盖提醒。"""
    solid, followups = [], []
    for s in their_sentences:
        has_number = bool(re.search(r"\d", s))
        has_star = any(w in s for w in STAR_KEYWORDS)
        if has_number or has_star:
            solid.append(s)
        elif len(s) < 15:
            followups.append({"sentence": s, "probe": "能展开一个具体例子吗?"})
    checklist = ctx.get("checklist") or []
    full_text = "\n".join(their_sentences)
    coverage = []
    for item in checklist:
        # 支持两种写法:字符串(字面命中)或 {"item":..,"keywords":[..]}(任一关键词命中)
        if isinstance(item, dict):
            name = item.get("item", "")
            kws = item.get("keywords", [name])
            covered = any(str(k) in full_text for k in kws)
        else:
            name = str(item)
            covered = name in full_text
        coverage.append({"item": name, "covered": covered})
    return {"solid": solid[:5], "followups": followups[:5], "checklist": coverage}


def hint(meeting_type: str, transcript: str, ctx: dict | None = None) -> dict:
    """会中实时提示卡。返回结构化 dict;card 字段为紧凑人读文本。"""
    ctx = ctx or {}
    theirs, ours = _parse_speakers(transcript)
    result: dict = {"type": meeting_type, "sections": {}}
    card: list[str] = [f"=== 会中提示卡({config.MEETING_TYPES.get(meeting_type, meeting_type)}) ==="]

    # 【人格】
    disc = _disc_profile(theirs)
    result["sections"]["人格"] = disc
    card.append(f"\n【人格】{disc['label']}\n  策略:{disc['strategy']}")

    if meeting_type in ("negotiation", "biz_talk"):
        # 【异议】
        objections = _detect_objections(theirs, ctx)
        if objections:
            result["sections"]["异议"] = objections
            card.append("\n【异议】")
            for o in objections:
                card.append(f"  ▪ {o['type']}类:「{o['sentences'][0]}」")
                for s in o["scripts"]:
                    card.append(f"    → {s}")
                if o.get("concession_advice"):
                    card.append(f"    → 可让步建议:{o['concession_advice']}")
        # 【信号】
        signals = _detect_signals(theirs)
        if signals["deal"] or signals["loss"]:
            result["sections"]["信号"] = signals
            card.append("\n【信号】")
            for s in signals["deal"]:
                card.append(f"  ✅ 成交:「{s}」")
            for s in signals["loss"]:
                card.append(f"  ⚠️ 流失:「{s}」")
    elif meeting_type == "interview":
        cues = _interview_cues(theirs, ctx)
        result["sections"]["追问"] = cues
        if cues["solid"] or cues["followups"] or cues["checklist"]:
            card.append("\n【追问/覆盖】")
            for s in cues["solid"]:
                card.append(f"  👍 回答扎实:「{s[:40]}」")
            for f in cues["followups"]:
                card.append(f"  ❓ 「{f['sentence'][:30]}」→ {f['probe']}")
            for c in cues["checklist"]:
                card.append(f"  {'☑' if c['covered'] else '☐'} {c['item']}")

    # 【红线】(我方发言)
    redlines = _detect_redlines(ours)
    if redlines:
        result["sections"]["红线"] = redlines
        card.append("\n【红线】")
        for s in redlines:
            card.append(f"  🚫 我方发言越线:「{s}」→ 别乱承诺,立即收口!")

    result["card"] = "\n".join(card)
    return result

# ---------------------------------------------------------------------------
# 会后跟进 followup
# ---------------------------------------------------------------------------
def _followup_deal(meeting_type: str, ctx: dict) -> dict:
    """negotiation / biz_talk 跟进节奏 + 谈判复盘。"""
    partner = ctx.get("partner", "客户")
    grade = str(ctx.get("grade", "")).upper()
    defaulted = grade not in FOLLOWUP_CADENCE
    if defaulted:
        grade = "B"
    result_txt = ctx.get("result", "未填写")
    unresolved = ctx.get("unresolved", [])
    concessions_used = ctx.get("concessions_used", [])

    today = datetime.now().date()
    cadence = FOLLOWUP_CADENCE[grade]
    alerts = []
    for i, (offset, task) in enumerate(cadence, 1):
        due = (today + timedelta(days=offset)).strftime("%Y-%m-%d")
        _common.append_alert(
            "info", "销售",
            f"[跟进{i}/{len(cadence)}] {partner} | {task}",
            due=due, title=f"{partner} 跟进#{i}")
        alerts.append({"no": i, "due": due, "task": task})

    next_step = {
        "A": "主攻签约回款:按 T+7 收口,未签则降级并按 B 级节奏继续。",
        "B": "培育意向:寄样/参观建立品质信任,T+15 评估升降级。",
        "C": "低频保温:不催单,用产季内容保持存在感,T+21 再评估。",
        "D": "体面收尾:留好印象,T+30 借新批次激活一次,仍无回应移出活跃名单。",
    }[grade]

    lines = [
        f"# 谈判复盘 - 与{partner}",
        f"**生成时间:** {_common.now_str()}  ",
        f"**评级:** {grade} 级" + ("(默认按 B 级,可用 --context 指定 grade)" if defaulted else ""),
        "## 一、目标达成度",
        result_txt,
        "## 二、让步使用(对比预案)",
    ]
    if concessions_used:
        lines += [f"- {c}" for c in concessions_used]
    else:
        lines.append("- 本次未使用让步项")
    lines.append("## 三、遗留异议")
    if unresolved:
        lines += [f"- {u}" for u in unresolved]
    else:
        lines.append("- 无遗留异议")
    lines += [
        "## 四、下一步建议",
        next_step,
        "## 五、跟进节奏表",
        "",
        "| 触点 | 日期 | 动作 |",
        "|------|------|------|",
    ]
    for a in alerts:
        lines.append(f"| #{a['no']} | {a['due']} | {a['task']} |")

    out_path = config.OUTPUTS_DIR / (
        f"negotiation_review_{_common.safe_filename(partner)}_{_common.today_str()}.md")
    _common.write_md(out_path, lines)
    return {"grade": grade, "defaulted": defaulted, "alerts": alerts,
            "review": str(out_path)}


def _offer_draft(c: dict) -> list[str]:
    return [
        f"# Offer 草稿 - {c.get('name', '候选人')}",
        "",
        f"**岗位:** {c.get('role', '待定')}",
        "**试用期:** 2 个月(试用期薪资 80%)",
        "**薪资:** ¥____/月(待老板确认)",
        "**入职材料清单:** 身份证、银行卡、体检报告、原单位离职证明、1 寸照片 2 张",
        "",
        f"**面试评语:** {c.get('notes', '无')}",
        "",
        "> 【等老板确认后】用 python scripts/notify.py send 外发",
    ]


def _reject_draft(c: dict) -> list[str]:
    return [
        f"# 拒信草稿 - {c.get('name', '候选人')}",
        "",
        f"{c.get('name', '您好')}:",
        "",
        f"感谢你来参加{c.get('role', '岗位')}的面试,也感谢你对我们的信任与时间投入。",
        "经过慎重评估,本次岗位暂时无法与你达成录用,这与能力无关,更多是现阶段匹配度的问题。",
        "我们会把你的资料保留在人才库中,后续有更合适的岗位(产季用工/新产线扩编)会第一时间联系你。",
        "祝求职顺利,前程似锦。",
        "",
        "> 【等老板确认后】用 python scripts/notify.py send 外发",
    ]


def _followup_interview(ctx: dict) -> dict:
    """interview 跟进:候选人对比表 + offer/拒信草稿 + 提醒老板确认。"""
    candidates = ctx.get("candidates", [])
    if not candidates:
        raise ValueError("interview followup 需要 context.candidates(候选人列表)")
    dims = list(INTERVIEW_DIMENSIONS.keys())

    def _f(v):
        """安全转 float,容忍 '4/5'、'高'、'-' 等非数字评分。"""
        try:
            return float(v)
        except (TypeError, ValueError):
            return 0.0

    def total(c):
        scores = c.get("scores", {})
        return round(sum(_f(scores.get(d)) for d in dims), 1)

    recommend_txt = {"hire": "🟢 录用", "reconsider": "🟡 再议", "reject": "🔴 不录用"}
    lines = [
        "# 候选人对比表",
        f"**生成时间:** {_common.now_str()}",
        "",
        "| 维度 | " + " | ".join(c.get("name", "?") for c in candidates) + " |",
        "|" + "------|" * (len(candidates) + 1),
    ]
    for d in dims:
        row = [str(c.get("scores", {}).get(d, "-")) for c in candidates]
        lines.append(f"| {d} | " + " | ".join(row) + " |")
    lines.append("| **总分** | " + " | ".join(str(total(c)) for c in candidates) + " |")
    lines.append("| **建议** | " + " | ".join(
        recommend_txt.get(c.get("recommend", "reconsider"), "🟡 再议") for c in candidates) + " |")
    lines.append("\n## 面试备注")
    for c in candidates:
        lines.append(f"- **{c.get('name', '?')}**({c.get('role', '?')}):{c.get('notes', '无')}")

    cmp_path = config.OUTPUTS_DIR / f"candidate_compare_{_common.today_str()}.md"
    _common.write_md(cmp_path, lines)

    drafts = []
    for c in candidates:
        name = _common.safe_filename(c.get("name", "候选人"))
        if c.get("recommend") == "hire":
            p = config.OUTPUTS_DIR / f"offer_draft_{name}_{_common.today_str()}.md"
            _common.write_md(p, _offer_draft(c))
            drafts.append({"candidate": c.get("name"), "kind": "offer", "path": str(p)})
        elif c.get("recommend") == "reject":
            p = config.OUTPUTS_DIR / f"reject_draft_{name}_{_common.today_str()}.md"
            _common.write_md(p, _reject_draft(c))
            drafts.append({"candidate": c.get("name"), "kind": "reject", "path": str(p)})
        else:  # reconsider:不出草稿,仅提醒复试
            drafts.append({"candidate": c.get("name"), "kind": "reconsider",
                           "path": None, "note": "建议再议,安排复试或加试后再出草稿"})

    names = "、".join(c.get("name", "?") for c in candidates)
    _common.append_alert(
        "info", "HR",
        f"候选人对比已生成({names}),offer/拒信草稿待老板确认后外发",
        title="候选人对比待确认")
    return {"compare": str(cmp_path), "drafts": drafts}


def followup(meeting_type: str, ctx: dict, meeting_id: str = "") -> dict:
    """会后跟进入口。negotiation/biz_talk 走跟进节奏+复盘;interview 走对比表+草稿。"""
    if meeting_type in ("negotiation", "biz_talk"):
        r = _followup_deal(meeting_type, ctx)
        r["type"] = meeting_type
        r["meeting_id"] = meeting_id
        return r
    if meeting_type == "interview":
        r = _followup_interview(ctx)
        r["type"] = meeting_type
        r["meeting_id"] = meeting_id
        return r
    raise ValueError(f"followup 不支持的类型:{meeting_type}(支持:negotiation/biz_talk/interview)")
