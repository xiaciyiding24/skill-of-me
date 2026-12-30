#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""合同草稿生成:ima 知识库优先 + 本地模板降级 + 内置 fallback。

模板优先级:
  1. ima API(IMA_TOKEN + IMA_KB_ID 配置时,读知识库内合同模板)
  2. contract_templates/sales_template.md 或 procurement_template.md
  3. 内置 fallback 模板
"""
from __future__ import annotations
import json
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


# ---------------------------------------------------------------------------
# 内置 fallback 合同模板
# ---------------------------------------------------------------------------
_BUILTIN_PROCUREMENT = """# 采购合同(草稿)

甲方(买方):{buyer}
乙方(卖方):{seller}

## 一、采购物资
物资名称:{sku}
规格/批次:{batch}
数量:{quantity}
单价:¥ {price_cny}
总价:¥ {total_cny}

## 二、质量标准
{quality_standard}

## 三、交货
交货时间:{delivery_date}
交货地点:{delivery_place}
运输方式:{shipping}

## 四、付款
{payment}

## 五、验收与索赔
甲方应在货到后 7 个工作日内验收,逾期视为合格。

## 六、其他
本合同一式两份,双方各执一份,自双方签字盖章之日起生效。

甲方:{buyer}          乙方:{seller}
日期:{sign_date}          日期:{sign_date}
"""

_BUILTIN_SALES = """# 农产品购销合同(草稿)

甲方(卖方):{seller}
乙方(买方):{buyer}

## 一、产品信息
产品名称:{sku}
批次号:{batch}
数量:{quantity} {unit}
单价:¥ {price_cny}/{unit}(参考 USD {price_usd}/{unit})
总价:¥ {total_cny}

## 二、质量标准
按双方确认的样品及《农产品质量验收标准》执行,农残/兽药残留检测结果须符合国家标准。

## 三、交货
交货时间:{delivery_date}
交货地点:{delivery_place}
运输方式:{shipping}

## 四、付款
{payment}

## 五、异议与索赔
乙方应在货到后 7 个工作日内提出质量异议,逾期视为验收合格。

## 六、其他
本合同一式两份,双方各执一份,自双方签字盖章之日起生效。

甲方:{seller}          乙方:{buyer}
日期:{sign_date}          日期:{sign_date}
"""


def _company_name() -> str:
    """读取 company_state 的公司名,未初始化时用配置默认名。"""
    try:
        cs = state.read("company_state")
        name = (cs.get("company") or {}).get("name") if isinstance(cs, dict) else ""
        if name:
            return str(name)
    except Exception:
        pass
    return config.DEFAULT_COMPANY_NAME


def _try_ima_template(procurement: bool) -> str | None:
    """尝试从腾讯 ima 知识库读取合同模板。无凭证/失败返回 None。"""
    if not config.IMA_TOKEN or not config.IMA_KB_ID:
        return None
    try:
        import requests
        # ima 知识库文档查询接口(示意,实际接口需对照 ima 开放 API 文档)
        url = f"{config.IMA_API_BASE}/v1/kb/{config.IMA_KB_ID}/docs"
        headers = {"Authorization": f"Bearer {config.IMA_TOKEN}"}
        params = {"keyword": "采购合同模板" if procurement else "销售合同模板"}
        resp = requests.get(url, headers=headers, params=params, timeout=15)
        data = resp.json()
        docs = data.get("docs", [])
        if docs:
            # 取第一个匹配文档的内容
            content = docs[0].get("content", "")
            if content:
                return content
    except Exception:
        pass
    return None


def _try_local_template(procurement: bool) -> str | None:
    """从 contract_templates/ 读取本地模板。"""
    fname = "procurement_template.md" if procurement else "sales_template.md"
    path = config.CONTRACT_TEMPLATES_DIR / fname
    if path.exists():
        return path.read_text(encoding="utf-8")
    return None


def load_contract_template(procurement: bool = False) -> tuple[str, str]:
    """加载合同模板,返回 (template_text, source)。

    source: "ima" | "local" | "builtin",用于标识模板来源。
    """
    # 1. ima 知识库
    tmpl = _try_ima_template(procurement)
    if tmpl:
        return tmpl, "ima"
    # 2. 本地 contract_templates/
    tmpl = _try_local_template(procurement)
    if tmpl:
        return tmpl, "local"
    # 3. 内置 fallback
    return (_BUILTIN_PROCUREMENT if procurement else _BUILTIN_SALES), "builtin"


def generate_contract(
    partner: str,
    terms: dict,
    output_path: Path | None = None,
    procurement: bool = False,
    fmt: str = "md",
) -> dict[str, str]:
    """生成合同草稿并写 contracts 表。"""
    prefix = "procurement_contract" if procurement else "contract_draft"
    docx_path, md_path = _common.resolve_output_paths(
        output_path, f"{prefix}_{_common.safe_filename(partner)}_{datetime.now().strftime('%Y%m%d')}", fmt)

    template, source = load_contract_template(procurement)
    company = _company_name()
    ctx = {
        "seller": terms.get("seller", company),
        "buyer": partner,
        "sku": terms.get("sku", "当季农产品"),
        "batch": terms.get("batch", "待定"),
        "quantity": terms.get("quantity", "1000"),
        "unit": terms.get("unit", "kg"),
        "price_cny": terms.get("price_cny", "6"),
        "price_usd": terms.get("price_usd", "0.85"),
        "total_cny": terms.get("total_cny", "6000"),
        "delivery_date": terms.get("delivery_date", "待定"),
        "delivery_place": terms.get("delivery_place", "待定"),
        "shipping": terms.get("shipping", "产地交货"),
        "payment": terms.get("payment", "预付 30%,发货前 70%"),
        "quality_standard": terms.get("quality_standard", "按双方确认的样品执行,附农残检测报告"),
        "sign_date": datetime.now().strftime("%Y-%m-%d"),
    }
    if procurement:
        ctx["buyer"] = terms.get("buyer", company)
        ctx["seller"] = partner
    try:
        text = template.format(**ctx)
    except KeyError as exc:
        # ima/本地模板可能含未知占位符,用容错方式填充
        text = template
        for k, v in ctx.items():
            text = text.replace("{" + k + "}", str(v))

    if docx_path and _common.HAS_DOCX:
        doc = _common.Document()
        for line in text.splitlines():
            if line.startswith("# "):
                _common.add_docx_heading(doc, line[2:], 1)
            elif line.startswith("## "):
                _common.add_docx_heading(doc, line[3:], 2)
            else:
                doc.add_paragraph(line)
        doc.save(str(docx_path))
    if md_path:
        md_path.write_text(text + "\n", encoding="utf-8")

    # 写 contracts 表
    state.append("contracts", {
        "partner": partner,
        "status": "draft",
        "path": {"docx": str(docx_path) if docx_path else None, "md": str(md_path) if md_path else None},
        "terms": terms,
        "type": "procurement" if procurement else "sales",
        "template_source": source,
    })

    return {"docx": str(docx_path) if docx_path else None,
            "md": str(md_path) if md_path else None,
            "template_source": source}
