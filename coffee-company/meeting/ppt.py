#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PPT 生成:按会议类型生成演示文稿,python-pptx 优先 + Markdown 回退。

平台限制:不强制 .pptx(二进制),无 python-pptx 时生成 .slides.md。
"""
from __future__ import annotations
import sys
from datetime import datetime
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _THIS_DIR.parent / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import config
import state
from . import _common

# 可选依赖:python-pptx
HAS_PPTX = False
try:
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.enum.text import PP_ALIGN
    from pptx.dml.color import RGBColor
    from pptx.oxml.ns import qn
    HAS_PPTX = True
except Exception:
    pass

# ── 字体常量 ──
CN_TITLE_FONT = "Microsoft YaHei"
CN_BODY_FONT = "宋体"
EN_FONT = "Arial"


def _company(ctx: dict) -> str:
    """公司抬头:优先 ctx,其次 company_state,最后配置默认名。"""
    if ctx.get("company"):
        return str(ctx["company"])
    try:
        cs = state.read("company_state")
        name = (cs.get("company") or {}).get("name") if isinstance(cs, dict) else ""
        if name:
            return str(name)
    except Exception:
        pass
    return config.DEFAULT_COMPANY_NAME


# ---------------------------------------------------------------------------
# python-pptx 基础幻灯片
# ---------------------------------------------------------------------------
def _set_ppt_font(run, cn_font: str = CN_BODY_FONT, size_pt: int = 18,
                  bold: bool = False, color_rgb=None) -> None:
    """设置 PPT run 的字体,包括中文字体。"""
    if not HAS_PPTX:
        return
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    if color_rgb is not None:
        run.font.color.rgb = color_rgb
    run.font.name = EN_FONT
    try:
        rPr = run._r.get_or_add_rPr()
        for ea in rPr.findall(qn("a:ea")):
            rPr.remove(ea)
        ea = rPr.makeelement(qn("a:ea"), {"typeface": cn_font})
        rPr.append(ea)
        for hint in rPr.findall(qn("a:hint")):
            rPr.remove(hint)
        hint = rPr.makeelement(qn("a:hint"), {"val": "eastAsia"})
        rPr.append(hint)
    except Exception:
        pass


def _add_title_slide(prs, title: str, subtitle: str = "") -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    # 设置标题字体
    title_shape = slide.shapes.title
    if title_shape and title_shape.has_text_frame:
        title_shape.text = title  # 先写文本再设样式,否则 text= 会重建 run 丢失字体
        for paragraph in title_shape.text_frame.paragraphs:
            for run in paragraph.runs:
                _set_ppt_font(run, cn_font=CN_TITLE_FONT, size_pt=32, bold=True)
    # 设置副标题字体
    if len(slide.placeholders) > 1:
        subtitle_shape = slide.placeholders[1]
        if subtitle_shape.has_text_frame:
            subtitle_shape.text = subtitle
            for paragraph in subtitle_shape.text_frame.paragraphs:
                for run in paragraph.runs:
                    _set_ppt_font(run, cn_font=CN_BODY_FONT, size_pt=18)


def _add_bullet_slide(prs, title: str, bullets: list[str]) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    # 设置标题字体
    title_shape = slide.shapes.title
    if title_shape and title_shape.has_text_frame:
        title_shape.text = title  # 先写文本再设样式,否则 text= 会重建 run 丢失字体
        for paragraph in title_shape.text_frame.paragraphs:
            for run in paragraph.runs:
                _set_ppt_font(run, cn_font=CN_TITLE_FONT, size_pt=28, bold=True)
    # 设置正文内容
    body = slide.placeholders[1].text_frame
    body.clear()
    for i, b in enumerate(bullets):
        p = body.add_paragraph() if i > 0 else body.paragraphs[0]
        p.text = f"• {b}"
        # 设置段落字体
        for run in p.runs:
            _set_ppt_font(run, cn_font=CN_BODY_FONT, size_pt=18)


# ---------------------------------------------------------------------------
# 9 个 PPT builder
# ---------------------------------------------------------------------------
def _build_interview_ppt(prs, ctx: dict) -> None:
    company = _company(ctx)
    ctx.setdefault("date", datetime.now().strftime("%Y-%m-%d"))
    _add_bullet_slide(prs, f"{company} · {ctx.get('role','岗位')} 面试", [
        f"候选人:{ctx.get('candidate','候选人')}",
        f"日期:{ctx['date']}",
    ])
    _add_bullet_slide(prs, "面试议程", [
        "5 分钟  公司与岗位介绍", "15 分钟 基础问答",
        "15 分钟 实操题", "5 分钟  双向问答",
    ])
    _add_bullet_slide(prs, "公司简介", ctx.get("company_intro", [
        "种植 + 养殖 + 加工 + 销售一体化",
        "自有基地与可追溯生产批次",
        "主营:生鲜农产品、初加工品、订单直供",
    ]))
    _add_bullet_slide(prs, f"岗位职责:{ctx.get('role','岗位')}", ctx.get("responsibilities", ["详见 JD"]))
    _add_bullet_slide(prs, "面试题(基础)", ctx.get("basic_questions", ["待 HR 提供"]))
    _add_bullet_slide(prs, "实操题", ctx.get("practical_questions", ["待 HR 提供"]))
    _add_bullet_slide(prs, "结束页", ["谢谢参加!", "下一步将在 3 个工作日内通知。"])


def _build_negotiation_ppt(prs, ctx: dict) -> None:
    partner = ctx.get("partner", "客户")
    company = _company(ctx)
    unit = ctx.get("unit", "kg")
    _add_bullet_slide(prs, f"{company} · 与 {partner} 合作洽谈", [
        f"日期:{ctx.get('date', datetime.now().strftime('%Y-%m-%d'))}"])
    _add_bullet_slide(prs, "议程", [
        "双方介绍(5 分钟)", "我方产品与批次优势(10 分钟)",
        "报价与合作模式(15 分钟)", "交货、质量与付款条款(10 分钟)",
        "下一步与签约流程(5 分钟)",
    ])
    _add_bullet_slide(prs, "公司与基地优势", ctx.get("advantages", [
        "自有种植/养殖基地,产地直供", "批次可追溯,检测报告随货", "分级/包装/冷链按需配置",
    ]))
    _add_bullet_slide(prs, f"产品:{ctx.get('sku','当前批次')}", [
        f"建议价:¥ {ctx.get('price_cny','???')}/{unit}",
        f"参考价:USD {ctx.get('price_usd','???')}/{unit}",
        "样品政策:可提供试用样品", f"起订量:{ctx.get('moq', '按批次协商')}",
    ])
    _add_bullet_slide(prs, "合作模式", [
        "产地交货 / 物流到门可选", "账期:预付 30% + 发货前 70%", "质量异议:到货 7 日内可复检",
    ])
    _add_bullet_slide(prs, "内部提醒(不共享)", [
        f"底价:¥ {ctx.get('floor_cny','???')}/{unit}",
        f"可让步项:{ctx.get('concessions','待确认')}",
        f"必须守住:{ctx.get('must_keep','待确认')}",
    ])
    _add_bullet_slide(prs, "下一步", [
        "确认样品需求与寄送地址", "确认合同条款与签署时间", "排定发货与物流计划",
    ])


def _build_biz_talk_ppt(prs, ctx: dict) -> None:
    partner = ctx.get("partner", "合作方")
    topic = ctx.get("topic", "商务洽谈")
    company = _company(ctx)
    _add_bullet_slide(prs, f"{company} · 与 {partner} 商务洽谈", [
        f"主题:{topic}",
        f"日期:{ctx.get('date', datetime.now().strftime('%Y-%m-%d'))}"])
    _add_bullet_slide(prs, "议程", [
        "双方介绍(10 分钟)", "资源盘点与合作意向(15 分钟)",
        "合作模式探讨(20 分钟)", "框架条款与利益点交换(10 分钟)",
        "行动项与下一步(5 分钟)",
    ])
    _add_bullet_slide(prs, "我方介绍", ctx.get("our_intro", [
        "种植 + 养殖 + 加工 + 销售一体化",
        "自有基地与可追溯批次",
        "主营:生鲜农产品、初加工品、定制供货",
    ]))
    _add_bullet_slide(prs, f"对方介绍:{partner}", ctx.get(
        "their_intro", ["渠道/客群:(会前补充)", "合作诉求:(会中确认)"]))
    models = ctx.get("models", ["经销", "联名", "寄售", "定制"])
    _add_bullet_slide(prs, "合作模式对比", [
        "经销:走量快、现金流好,需渠道管控",
        "联名:品牌溢价互导,周期长",
        "寄售:低门槛试新渠道,我方占资金",
        "定制:毛利高粘性强,沟通成本高",
        f"本场候选:{' / '.join(models)}",
    ])
    _add_bullet_slide(prs, "利益点交换", ctx.get("exchange", [
        "我方出:稳定货源、产地背书、检测与分级支持",
        "对方出:渠道资源、动销数据、品牌曝光",
    ]))
    _add_bullet_slide(prs, "框架条款要点", [
        f"合作模式:{ctx.get('model', '待谈')}",
        f"价格/分成框架:{ctx.get('price_framework', '待谈')}",
        f"排他与期限:{ctx.get('exclusivity', '待谈')}",
    ])
    _add_bullet_slide(prs, "行动项", ctx.get("todos", [
        "MOU 起草方与时间:____", "下次会议时间:____"]))
    _add_bullet_slide(prs, "结束页", ["感谢洽谈,期待共赢!", "行动项当场确认责任人与截止。"])


def _build_board_ppt(prs, ctx: dict) -> None:
    period = ctx.get("period", "经营")
    _add_bullet_slide(prs, f"{period}会 · {ctx.get('date', datetime.now().strftime('%Y-%m-%d'))}", [_company(ctx)])
    _add_bullet_slide(prs, "核心 KPI", [
        f"本月收入:¥ {ctx.get('revenue_cny', '???')}",
        f"毛利率:{ctx.get('gross_margin', '???')}%",
        f"农产品合格率:{ctx.get('quality_pass_rate', '???')}%",
        f"库存可售月数:{ctx.get('inventory_months', '???')}",
        f"现金余额:¥ {ctx.get('cash_cny', '???')}",
    ])
    _add_bullet_slide(prs, "销售进展", ctx.get("sales", ["暂无数据"]))
    _add_bullet_slide(prs, "产品与库存", ctx.get("inventory", ["暂无数据"]))
    _add_bullet_slide(prs, "天气与农事风险", ctx.get("weather", ["暂无数据"]))
    _add_bullet_slide(prs, "待决策事项", ctx.get("decisions", ["暂无"]))
    _add_bullet_slide(prs, "下周/下月重点", ctx.get("next_steps", ["暂无"]))


def _build_inspection_ppt(prs, ctx: dict) -> None:
    batch = ctx.get("batch", "未指定批次")
    _add_bullet_slide(prs, f"远程巡检 · 批次 {batch}", [
        f"日期:{ctx.get('date', datetime.now().strftime('%Y-%m-%d'))}",
        f"地块:{ctx.get('block', '???')}",
    ])
    for item in ctx.get("checklist", [
        "整体长势与叶片颜色", "果实成熟度分布", "病虫害与叶片病斑",
        "灌溉/排水设施", "杂草与覆盖物",
    ]):
        _add_bullet_slide(prs, f"检查项:{item}", [
            "合格标准:请现场技术员说明", "现场画面:请共享摄像头", "记录:____"])
    _add_bullet_slide(prs, "巡检结论", ["待会后整理"])


def _build_creative_review_ppt(prs, ctx: dict) -> None:
    items = ctx.get("items", ["素材 1"])
    _add_bullet_slide(prs, "营销审片会", [f"日期:{ctx.get('date', datetime.now().strftime('%Y-%m-%d'))}"])
    for item in items:
        _add_bullet_slide(prs, f"素材:{item}", [
            "展示画面(屏幕共享)", "结论:go / kill / modify",
            "修改点:____", "负责人:____", "截止:____"])
    _add_bullet_slide(prs, "审片结论汇总", ["待会后整理"])


def _build_rnd_review_ppt(prs, ctx: dict) -> None:
    skus = ctx.get("skus", [{"name": "SKU A"}])
    _add_bullet_slide(prs, "新品研发评审会", [f"日期:{ctx.get('date', datetime.now().strftime('%Y-%m-%d'))}"])
    for sku in skus:
        name = sku.get("name", "未命名")
        _add_bullet_slide(prs, f"候选 SKU:{name}", [
            f"形态:{sku.get('form','?')}", f"规格/品质:{sku.get('spec', sku.get('flavor','?'))}",
            f"成本 ¥:{sku.get('cost','?')}", f"零售 ¥:{sku.get('price','?')}",
            f"上市时间:{sku.get('timeline','?')}", "结论:通过 / 修改 / 放弃"])
    _add_bullet_slide(prs, "评审结论与上市任务", ["待会后整理"])


def _build_emergency_ppt(prs, ctx: dict) -> None:
    alert = ctx.get("alert", "灾害预警")
    _add_bullet_slide(prs, f"灾害应急指挥 · {alert}", [
        f"时间:{ctx.get('date', datetime.now().strftime('%Y-%m-%d %H:%M'))}"])
    _add_bullet_slide(prs, "预警信息", [
        f"类型:{ctx.get('type','暴雨')}", f"影响时段:{ctx.get('period','?')}",
        f"影响地块:{ctx.get('blocks','?')}", f"风险等级:{ctx.get('level','高')}"])
    _add_bullet_slide(prs, "成熟批次(需抢收)", ctx.get("ripe_batches", ["暂无"]))
    _add_bullet_slide(prs, "人员与物资", ["可调人员:____", "所需物资:____", "交通工具:____"])
    _add_bullet_slide(prs, "应急任务清单", ["待会后整理"])


def _build_roadshow_ppt(prs, ctx: dict) -> None:
    _add_bullet_slide(prs, f"投资人路演 · {ctx.get('purpose','融资')}", [
        f"日期:{ctx.get('date', datetime.now().strftime('%Y-%m-%d'))}"])
    _add_bullet_slide(prs, "公司亮点", ctx.get("highlights", [
        "种植 + 养殖 + 加工 + 销售一体化", "自有基地 + 可追溯批次", "品质稳定,客户复购率高"]))
    _add_bullet_slide(prs, "经营数据", [
        f"年收入:¥ {ctx.get('revenue','?')}", f"毛利率:{ctx.get('margin','?')}%",
        f"客户数:{ctx.get('customers','?')}"])
    _add_bullet_slide(prs, "资金用途", ctx.get("use_of_funds", ["待填写"]))
    _add_bullet_slide(prs, "投资条款", ctx.get("terms", ["待填写"]))
    _add_bullet_slide(prs, "Q&A", ["欢迎提问"])


# builder 分发字典
_BUILDERS = {
    "interview": _build_interview_ppt,
    "negotiation": _build_negotiation_ppt,
    "biz_talk": _build_biz_talk_ppt,
    "procurement": _build_negotiation_ppt,
    "board": _build_board_ppt,
    "weekly": _build_board_ppt,
    "monthly": _build_board_ppt,
    "morning": _build_board_ppt,
    "inspection": _build_inspection_ppt,
    "creative_review": _build_creative_review_ppt,
    "rnd_review": _build_rnd_review_ppt,
    "emergency": _build_emergency_ppt,
    "roadshow": _build_roadshow_ppt,
}


def generate_ppt(meeting_type: str, ctx: dict, output_path: Path | None = None) -> Path:
    """生成 PPT。有 python-pptx 出 .pptx,否则出 .slides.md。"""
    if not HAS_PPTX:
        return _generate_ppt_markdown(meeting_type, ctx, output_path)

    prs = Presentation()
    _add_title_slide(prs, ctx.get("title", "会议"), ctx.get("subtitle", ""))
    builder = _BUILDERS.get(meeting_type)
    if builder:
        builder(prs, ctx)
    else:
        _add_bullet_slide(prs, "会议内容", ["请按议程补充内容"])

    if output_path is None:
        # v3.0:.pptx 是二进制,写 skill 外部 OUTPUTS_DIR(平台禁止包内二进制)
        output_path = config.OUTPUTS_DIR / f"{_common.safe_filename(ctx.get('title', meeting_type))}.pptx"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))
    return output_path


def _generate_ppt_markdown(meeting_type: str, ctx: dict, output_path: Path | None = None) -> Path:
    """无 python-pptx 时生成 Markdown 结构。"""
    if output_path is None:
        output_path = config.OUTPUTS_DIR / f"{_common.safe_filename(ctx.get('title', meeting_type))}.slides.md"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    md = [f"# {ctx.get('title', meeting_type)} PPT 结构\n"]

    def section(title, bullets):
        md.append(f"## {title}")
        for b in bullets:
            md.append(f"- {b}")
        md.append("")

    if meeting_type == "interview":
        section("封面", [_company(ctx), f"{ctx.get('role','岗位')} 面试", f"候选人:{ctx.get('candidate','???')}"])
        section("议程", ["公司介绍 5min", "基础问答 15min", "实操题 15min", "双向问答 5min"])
        section("公司简介", ctx.get("company_intro", ["种植 + 养殖 + 加工 + 销售", "自有基地与可追溯批次"]))
        section("岗位职责", ctx.get("responsibilities", ["详见 JD"]))
        section("面试题", ctx.get("basic_questions", ["待 HR 提供"]))
        section("实操题", ctx.get("practical_questions", ["待 HR 提供"]))
    elif meeting_type in ("negotiation", "procurement"):
        unit = ctx.get("unit", "kg")
        section("封面", [_company(ctx), f"与 {ctx.get('partner','客户')} 洽谈"])
        section("议程", ["双方介绍", "产品/需求", "报价/议价", "条款", "下一步"])
        section("产品/需求", [f"SKU:{ctx.get('sku','???')}", f"报价 ¥{ctx.get('price_cny','???')}/{unit}"])
        section("合作模式", ["产地交货/物流到门", "付款方式", "质量异议"])
        section("内部底线", [f"底价:{ctx.get('floor_cny','???')}", f"可让步:{ctx.get('concessions','???')}"])
    elif meeting_type == "biz_talk":
        section("封面", [_company(ctx),
                         f"与 {ctx.get('partner','合作方')} 商务洽谈:{ctx.get('topic','')}"])
        section("议程", ["双方介绍", "资源盘点与合作意向", "合作模式探讨", "框架条款", "行动项"])
        section("我方介绍", ctx.get("our_intro", ["种植+养殖+加工+销售", "可追溯批次"]))
        section("对方介绍", ctx.get("their_intro", ["(会前补充)"]))
        section("合作模式对比", ["经销", "联名", "寄售", "定制"])
        section("利益点交换", ctx.get("exchange", ["(待谈)"]))
        section("框架条款要点", [f"模式:{ctx.get('model','待谈')}",
                                 f"价格/分成:{ctx.get('price_framework','待谈')}",
                                 f"排他与期限:{ctx.get('exclusivity','待谈')}"])
        section("行动项", ctx.get("todos", ["MOU 起草:____"]))
    elif meeting_type in ("board", "weekly", "monthly", "morning"):
        section("封面", [f"{ctx.get('period','经营')}会"])
        section("核心 KPI", [f"收入:{ctx.get('revenue_cny','???')}", f"毛利率:{ctx.get('gross_margin','???')}%",
                             f"合格率:{ctx.get('quality_pass_rate','???')}%", f"现金:{ctx.get('cash_cny','???')}"])
        section("销售进展", ctx.get("sales", ["暂无"]))
        section("待决策", ctx.get("decisions", ["暂无"]))
        section("下一步", ctx.get("next_steps", ["暂无"]))
    elif meeting_type == "inspection":
        section("封面", [f"远程巡检 · {ctx.get('batch','???')}"])
        for item in ctx.get("checklist", ["长势", "成熟度", "病虫害", "灌溉"]):
            section(f"检查项:{item}", ["合格标准", "现场画面", "记录"])
    elif meeting_type == "creative_review":
        section("封面", ["营销审片会"])
        for item in ctx.get("items", ["素材 1"]):
            section(f"素材:{item}", ["展示画面", "结论 go/kill/modify", "修改点", "负责人", "截止"])
    elif meeting_type == "rnd_review":
        section("封面", ["新品研发评审会"])
        for sku in ctx.get("skus", [{"name": "SKU A"}]):
            section(f"SKU:{sku.get('name')}", [f"形态:{sku.get('form')}",
                                               f"规格/品质:{sku.get('spec', sku.get('flavor'))}",
                                               f"成本:{sku.get('cost')}"])
    elif meeting_type == "emergency":
        section("封面", [f"灾害应急 · {ctx.get('alert','预警')}"])
        section("预警", [ctx.get("type", "?"), ctx.get("period", "?"), ctx.get("blocks", "?")])
        section("成熟批次", ctx.get("ripe_batches", ["暂无"]))
        section("任务清单", ["待会后整理"])
    elif meeting_type == "roadshow":
        section("封面", [f"投资人路演 · {ctx.get('purpose','融资')}"])
        section("亮点", ["种养加销一体化", "可追溯", "复购高"])
        section("数据", [f"收入:{ctx.get('revenue','?')}", f"毛利:{ctx.get('margin','?')}%"])
        section("资金用途", ctx.get("use_of_funds", ["待填写"]))
    else:
        section("会议内容", ["请按议程补充"])

    output_path.write_text("\n".join(md), encoding="utf-8")
    return output_path
