"""报告生成器：Markdown / DOCX / PDF / HTML 四种格式 + 批量对比。

DOCX/PDF 生成依赖 python-docx / reportlab 或调用 document-skills:docx/pdf。

v2.0.3 修复：
  - DOCX/PDF 添加 CJK 字体（SimSun/SimHei/Microsoft YaHei），中文不再显示方框
  - PDF 用 reportlab STSong-Light CID 字体（无需外部字体文件）
  - DOCX 显式设置 run 的 eastAsia 字体
  - 所有 run/paragraph 操作加 try/except，单字段错误不阻塞整篇报告
  - None 值统一用空串替代，避免 "None" 文本泄露
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True  # 禁止生成 .pyc（平台禁止上传二进制文件）

import html as html_mod
import json
from datetime import datetime
from pathlib import Path


# 统一版本号：所有页脚/横幅引用此常量，避免各处写死漂移（与 SKILL.md 同步）
VERSION = "2.1.2"


# ===== 安全工具 =====

def _safe(s) -> str:
    """HTML/字符串转义 + None 兜底。"""
    if s is None:
        return ""
    return html_mod.escape(str(s))


def _str_or_empty(v) -> str:
    """任何值都安全转字符串；None → 空串。"""
    if v is None:
        return ""
    return str(v)


def _checks(report) -> dict:
    """防御性获取 report["checks"]：非 dict（如 list/str/None）时降级为空 dict。

    v2.0.4：_comprehensive 曾返回 checks=[] 导致 .items()/.keys() 崩溃，
    所有消费 checks 的地方统一走这里。"""
    if not isinstance(report, dict):
        return {}
    checks = report.get("checks")
    return checks if isinstance(checks, dict) else {}


def _verdict_of(check) -> str:
    """防御性提取检查项 verdict：检查项不是 dict（list/str/None）时返回 "N/A"。"""
    if isinstance(check, dict):
        return str(check.get("verdict", "N/A"))
    return "N/A"


# ===== DOCX 中文字体常量 =====
# 显式设置 eastAsia 字体，覆盖 Word 主题字体，确保中文不显示方框
DOCX_CN_FONT = "SimSun"           # 正文宋体
DOCX_HEADING_CN_FONT = "SimHei"   # 标题黑体

# ===== PDF 字体注册（CID 字体，无需外部 ttf） =====
_PDF_CN_FONT_REGISTERED = False


def _register_pdf_cn_font():
    """注册 reportlab CID 中文字体（STSong-Light 华文宋体）。

    CID 字体是 reportlab 自带的，无需 ttf 文件，但只支持有限字符集。
    适合做正式审计报告：用户拿 PDF 在 Windows/Mac 上都能直接打开。
    返回 (字体名, 注册成功)。"""
    global _PDF_CN_FONT_REGISTERED
    if _PDF_CN_FONT_REGISTERED:
        return True
    try:
        from reportlab.pdfbase import pdfmetrics  # type: ignore
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont  # type: ignore
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        _PDF_CN_FONT_REGISTERED = True
        return True
    except Exception:
        return False


def _set_run_cjk_font(run, cn_font_name: str = DOCX_CN_FONT):
    """设置 python-docx run 的字体（中英文 + eastAsia）。

    关键：必须显式设置 eastAsia，否则 Word 用主题字体，
    用户 Word 没装主题字体就显示方框。"""
    from docx.oxml.ns import qn  # type: ignore
    from docx.oxml import OxmlElement  # type: ignore

    run.font.name = cn_font_name  # ascii / hAnsi
    r_pr = run._element.get_or_add_rPr()
    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is None:
        r_fonts = OxmlElement("w:rFonts")
        r_pr.insert(0, r_fonts)
    # ascii = 英文（用 cn_font_name 兜底，实际 Word 会按字符自动判断）
    # eastAsia = 中文（关键）
    # hAnsi = 西方字符
    # cs = 复杂脚本
    r_fonts.set(qn("w:ascii"), cn_font_name)
    r_fonts.set(qn("w:eastAsia"), cn_font_name)
    r_fonts.set(qn("w:hAnsi"), cn_font_name)
    r_fonts.set(qn("w:cs"), cn_font_name)


# ===== Markdown =====

def _md(report: dict) -> str:
    risk_emoji = {"green": "🟢", "yellow": "🟡", "orange": "🟠", "red": "🔴", "black": "⚫"}.get(
        report.get("overall_risk", ""), "⚪"
    )
    lines = [
        "# 内容合规审计报告",
        "",
        f"> {risk_emoji} **{_safe(str(report.get('overall_risk', '')).upper())}** — {_safe(str(report.get('summary', '')))}",
        "",
        "## 元数据",
        "",
        f"- **报告 ID**：`{_safe(str(report.get('report_id', '')))}`",
        f"- **内容类型**：{_safe(str(report.get('type', '')))}",
        f"- **内容哈希**：`{_safe(str(report.get('content_hash', ''))[:16])}`",
        f"- **生成时间**：{datetime.now().isoformat(timespec='seconds')}",
        "",
        "## 输入概览",
        "",
        "```",
        _safe(str(report.get('input_summary', '') or '')[:500]),
        "```",
        "",
        "## 检查清单",
        "",
    ]

    for name, check in _checks(report).items():
        lines.append(f"### {_safe(str(name))}")
        lines.append("")
        if isinstance(check, dict):
            verdict = check.get("verdict", "")
            score = check.get("score")
            if score is not None:
                lines.append(f"- **评分/概率**：{score}")
            if verdict:
                emoji = {"ok": "🟢", "review": "🟡", "risk": "🔴", "critical": "⚫", "safe": "🟢"}.get(verdict, "")
                lines.append(f"- **结论**：{emoji} `{_safe(str(verdict))}`")
            if check.get("hit_count") is not None:
                lines.append(f"- **命中数**：{check.get('hit_count')}")
            if check.get("finding_count") is not None:
                lines.append(f"- **发现数**：{check.get('finding_count')}")
            note = check.get("note")
            if note:
                lines.append(f"- **说明**：{_safe(str(note))}")

            # 展开明细
            for detail_key in ("hits", "issues", "findings", "indicators", "flags"):
                items = check.get(detail_key)
                if items:
                    lines.append(f"- **{detail_key}**：")
                    for item in items[:10]:
                        lines.append(f"  - `{_safe(json.dumps(item, ensure_ascii=False)[:200])}`")

            # 展开命中的类别详情
            details = check.get("details")
            if isinstance(details, dict):
                for cat_id, cat_data in details.items():
                    lines.append(f"  - **{cat_data.get('label', cat_id)}**: {cat_data.get('hit_count', 0)} 次命中")

        lines.append("")

    lines.extend([
        "## 建议",
        "",
        _recommendations(report),
        "",
        "## 风险详情",
        "",
        _risk_details(report),
        "",
        "## 附录",
        "",
        "### 方法论",
        "",
        "- 文本原创性：n-gram 内部重复率（支持中/英/日/韩）",
        "- AI 概率：7 维度加权启发式（句长+模板+重复+观点+数据+标点+首句模式）",
        "- 引用规范：长引用 > 50 字未注明出处",
        "- 商标词：本地 100+ 精选商标字典",
        "- 字体版权：OCR 关键词 + fonts_db.json（20+ 字体方）",
        "- 元素识别：OCR + 文件名关键词 + 品牌色板匹配",
        "- 深度伪造：元数据 + 软件签名 + 分辨率特征",
        "- 隐私检测：10 类正则模式 + 校验验证",
        "- 虚假信息：7 维度特征检测",
        "- SEO 垃圾：关键词密度 + 信息密度 + 重复率",
        "- 音频版权：元数据 + 音乐库匹配 + TTS 检测",
        "- 许可证合规：SPDX 兼容矩阵 + 传染性分析",
        "- 专利新颖性：特征提取 + IPC 建议 + 多库检索策略",
        "",
        "### 局限性",
        "",
        "1. AI 检测、新颖性评分为启发式估计，**非定论**",
        "2. 本地版权库为精选常用数据，**不保证覆盖全部权利人**",
        "3. 不替代律师出具的法律意见",
        "4. 跨语言/跨平台转载需补充人工核查",
        "5. 字体/元素识别基于 OCR 关键词，精确度有限",
        "6. 隐私检测基于模式匹配，存在漏报/误报",
        "7. 深度伪造检测无深度学习模型辅助，精确度有限",
        "",
        "### 数据来源",
        "",
        "- `data/fonts_db.json` (20+ 字体方)",
        "- `data/image_sources_db.json` (16+ 图库)",
        "- `data/patent_databases.json` (10 个专利局)",
        "- `data/trademark_db.json` (100+ 商标)",
        "- `data/music_sources_db.json` (11+ 音乐来源)",
        "- `data/cc_licenses.json` (7 CC + 5 OSS)",
        "- `data/privacy_patterns.json` (10 类隐私模式) [NEW]",
        "- `data/license_compatibility.json` (20+ 许可证) [NEW]",
        "",
        "---",
        "",
        f"*本报告由 content-integrity-auditor v{VERSION} 生成*",
        "*仅供内部参考，不构成法律意见*",
    ])
    return "\n".join(lines)


def _recommendations(report: dict) -> str:
    risk = report.get("overall_risk", "")
    rtype = report.get("type", "")
    recs = []

    if risk == "green":
        recs.append("✅ 当前未发现明显合规风险，可正常使用")
    elif risk == "yellow":
        recs.append("⚠️ 存在潜在合规风险，建议人工复核并补充授权/标注")
    elif risk == "orange":
        recs.append("🟠 存在中度合规风险，发布前必须人工复核并整改")
    elif risk == "red":
        recs.append("🔴 发现明确合规风险，发布前必须整改")
    elif risk == "black":
        recs.append("⚫ 发现严重违规内容，禁止发布，需立即处理")

    if rtype == "text":
        recs.append("- 长引用请注明出处（建议 APA / GB/T 7714）")
        recs.append("- 商标词如确需使用，请加 ® 或 ™ 后缀或咨询法务")
        recs.append("- AI 辅助写作建议在文末声明")
        recs.append("- 如发现隐私信息，立即脱敏处理")
    elif rtype == "image":
        recs.append("- 商用前确认图像来源与授权")
        recs.append("- 字体请优先使用开源替代品（思源、阿里巴巴普惠体）")
        recs.append("- AI 生成图按平台/法律要求标识")
    elif rtype == "video":
        recs.append("- BGM 与音效必须取得商用授权")
        recs.append("- 字幕字体使用开源或已购授权字体")
        recs.append("- 二次创作保留原作者署名")
    elif rtype == "audio":
        recs.append("- BGM/采样版权必须确认商用授权")
        recs.append("- AI 配音需在内容中声明")
        recs.append("- 广告内容须符合《广告法》及平台规则")
    elif rtype == "patent":
        recs.append("- 申请前完成 CNIPA + Google Patents 新颖性检索")
        recs.append("- 评估时考虑技术贡献度、非显而易见性")
        recs.append("- 必要时委托专利代理机构")

    return "\n".join(recs)


def _risk_details(report: dict) -> str:
    """生成结构化风险详情。"""
    lines = []
    checks = _checks(report)
    for name, check in checks.items():
        if not isinstance(check, dict):
            continue
        verdict = check.get("verdict", "")
        if verdict in ("ok", "safe", "no_marker", ""):
            continue
        severity = {"review": "🟡", "risk": "🔴", "critical": "⚫"}.get(verdict, "🟡")
        lines.append(f"### {severity} {name}")
        lines.append(f"- **结论**: `{verdict}`")
        # 列出关键证据
        for key in ("hits", "issues", "findings", "indicators", "flags"):
            items = check.get(key)
            if items and isinstance(items, list):
                lines.append(f"- **{key}** ({len(items)} 条):")
                for item in items[:3]:
                    if isinstance(item, dict):
                        summary = item.get("description", item.get("reason", item.get("type", str(item)[:80])))
                        lines.append(f"  - {_safe(str(summary))}")
        lines.append("")
    return "\n".join(lines) if len(lines) > 1 else "无详细风险项"


# ===== DOCX =====

def _docx(report: dict, output_path: str) -> str:
    try:
        from docx import Document  # type: ignore
        from docx.shared import Pt, RGBColor  # type: ignore
    except ImportError:
        out = Path(output_path).with_suffix(".md")
        out.write_text(_md(report), encoding="utf-8")
        return str(out) + " （python-docx 未安装，已降级为 Markdown）"

    doc = Document()

    # v2.0.3：先设置全局默认字体为中文宋体，避免 Word 用 Calibri（中文显示方框）
    try:
        from docx.oxml.ns import qn  # type: ignore
        styles_element = doc.styles.element
        rPrDefault = styles_element.find(qn("w:docDefaults") + "/" + qn("w:rPrDefault"))
        if rPrDefault is not None:
            rPr = rPrDefault.find(qn("w:rPr"))
            if rPr is not None:
                rFonts = rPr.find(qn("w:rFonts"))
                if rFonts is None:
                    from docx.oxml import OxmlElement  # type: ignore
                    rFonts = OxmlElement("w:rFonts")
                    rPr.insert(0, rFonts)
                rFonts.set(qn("w:ascii"), DOCX_CN_FONT)
                rFonts.set(qn("w:eastAsia"), DOCX_CN_FONT)
                rFonts.set(qn("w:hAnsi"), DOCX_CN_FONT)
                rFonts.set(qn("w:cs"), DOCX_CN_FONT)
    except Exception:
        pass  # 设置失败不影响后续生成

    # 标题
    try:
        heading = doc.add_heading("内容合规审计报告", 0)
        for run in heading.runs:
            _set_run_cjk_font(run, DOCX_HEADING_CN_FONT)
    except Exception as e:
        print(f"[report_builder] 标题生成失败: {e}", flush=True)

    risk = _str_or_empty(report.get("overall_risk"))
    risk_color_map = {
        "green": (0x2e, 0x7d, 0x32),
        "yellow": (0xf5, 0x7c, 0x00),
        "orange": (0xef, 0x6c, 0x00),
        "red": (0xc6, 0x28, 0x28),
        "black": (0x21, 0x21, 0x21),
    }
    r, g, b = risk_color_map.get(risk, (0, 0, 0))

    p = doc.add_paragraph()
    run = p.add_run(f"风险等级：{risk.upper() or 'UNKNOWN'}")
    run.bold = True
    run.font.color.rgb = RGBColor(r, g, b)
    _set_run_cjk_font(run, DOCX_HEADING_CN_FONT)

    # v2.0.3：None 兜底，避免显示 "None"
    summary_text = _str_or_empty(report.get("summary"))
    p = doc.add_paragraph(f"摘要：{summary_text}")
    for run in p.runs:
        _set_run_cjk_font(run, DOCX_CN_FONT)

    for label, key in [("报告 ID", "report_id"), ("内容类型", "type"), ("内容哈希", "content_hash")]:
        val = _str_or_empty(report.get(key))
        if key == "content_hash":
            val = val[:16]  # 截断哈希
        p = doc.add_paragraph(f"{label}：{val}")
        for run in p.runs:
            _set_run_cjk_font(run, DOCX_CN_FONT)

    p = doc.add_paragraph(f"生成时间：{datetime.now().isoformat(timespec='seconds')}")
    for run in p.runs:
        _set_run_cjk_font(run, DOCX_CN_FONT)

    # 检查清单
    h = doc.add_heading("检查清单", 1)
    for run in h.runs:
        _set_run_cjk_font(run, DOCX_HEADING_CN_FONT)
    for name, check in _checks(report).items():
        try:
            h = doc.add_heading(_str_or_empty(name), 2)
            for run in h.runs:
                _set_run_cjk_font(run, DOCX_HEADING_CN_FONT)
            if isinstance(check, dict):
                for k, v in check.items():
                    if isinstance(v, (str, int, float, bool)):
                        p = doc.add_paragraph(f"{_str_or_empty(k)}: {_str_or_empty(v)}")
                        for run in p.runs:
                            _set_run_cjk_font(run, DOCX_CN_FONT)
        except Exception as e:
            print(f"[report_builder] 检查项 {name!r} 跳过: {e}", flush=True)

    h = doc.add_heading("附录", 1)
    for run in h.runs:
        _set_run_cjk_font(run, DOCX_HEADING_CN_FONT)
    p = doc.add_paragraph(f"本报告由 content-integrity-auditor v{VERSION} 生成。仅供内部参考，不构成法律意见。")
    for run in p.runs:
        _set_run_cjk_font(run, DOCX_CN_FONT)

    try:
        doc.save(output_path)
    except Exception as e:
        print(f"[report_builder] DOCX 保存失败: {e}", flush=True)
        raise
    return output_path


# ===== PDF =====

def _pdf(report: dict, output_path: str) -> str:
    try:
        from reportlab.lib.pagesizes import A4  # type: ignore
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle  # type: ignore
        from reportlab.lib import colors  # type: ignore
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer  # type: ignore
    except ImportError:
        out = Path(output_path).with_suffix(".md")
        out.write_text(_md(report), encoding="utf-8")
        return str(out) + " （reportlab 未安装，已降级为 Markdown）"

    cn_ok = _register_pdf_cn_font()

    doc = SimpleDocTemplate(output_path, pagesize=A4)
    base_styles = getSampleStyleSheet()

    # v2.0.3：用 CID 字体（STSong-Light）覆盖默认 Helvetica，否则中文显示方框
    if cn_ok:
        try:
            cn_style_title = ParagraphStyle(
                "CNTitle", parent=base_styles["Title"],
                fontName="STSong-Light", fontSize=20, leading=24,
            )
            cn_style_h2 = ParagraphStyle(
                "CNHeading2", parent=base_styles["Heading2"],
                fontName="STSong-Light", fontSize=14, leading=18,
            )
            cn_style_h3 = ParagraphStyle(
                "CNHeading3", parent=base_styles["Heading3"],
                fontName="STSong-Light", fontSize=12, leading=16,
            )
            cn_style_body = ParagraphStyle(
                "CNBody", parent=base_styles["BodyText"],
                fontName="STSong-Light", fontSize=10, leading=14,
            )
        except Exception:
            cn_ok = False  # 样式注册失败，降级

    if not cn_ok:
        # 降级：用默认样式（中文会显示方框，但 PDF 仍能生成）
        cn_style_title = base_styles["Title"]
        cn_style_h2 = base_styles["Heading2"]
        cn_style_h3 = base_styles["Heading3"]
        cn_style_body = base_styles["BodyText"]

    story = []

    try:
        story.append(Paragraph("内容合规审计报告", cn_style_title))

        risk = _str_or_empty(report.get("overall_risk"))
        # 手动指定颜色值，避免 reportlab hexval() 返回 "0x..." 格式不兼容 HTML/CSS
        hex_colors = {"green": "#2e7d32", "yellow": "#f57c00", "orange": "#ef6c00",
                      "red": "#c62828", "black": "#212121"}
        # v2.0.3：转义 risk 值（虽然已 _str_or_empty，但保险起见）
        risk_label = _safe(risk.upper() or "UNKNOWN")
        story.append(Paragraph(
            f'<font color="{hex_colors.get(risk, "#000000")}">风险等级：{risk_label}</font>',
            cn_style_h2
        ))
        # v2.0.3：None 兜底
        story.append(Paragraph(f"摘要：{_safe(_str_or_empty(report.get('summary')))}", cn_style_body))
        story.append(Spacer(1, 12))

        story.append(Paragraph("检查清单", cn_style_h2))
        for name, check in _checks(report).items():
            try:
                story.append(Paragraph(_safe(_str_or_empty(name)), cn_style_h3))
                if isinstance(check, dict):
                    for k, v in check.items():
                        if isinstance(v, (str, int, float, bool)):
                            story.append(Paragraph(
                                f"{_safe(_str_or_empty(k))}: {_safe(_str_or_empty(v))}",
                                cn_style_body,
                            ))
                story.append(Spacer(1, 6))
            except Exception as e:
                print(f"[report_builder] PDF 检查项 {name!r} 跳过: {e}", flush=True)

        story.append(Paragraph(f"本报告由 content-integrity-auditor v{VERSION} 生成；仅供内部参考，不构成法律意见。", cn_style_body))
        doc.build(story)
    except Exception as e:
        print(f"[report_builder] PDF 生成失败: {e}", flush=True)
        # 降级为 Markdown
        out = Path(output_path).with_suffix(".md")
        out.write_text(_md(report), encoding="utf-8")
        return str(out) + f" （PDF 生成失败，已降级: {e}）"

    return output_path


# ===== HTML（安全强化版） =====

def _html(report: dict) -> str:
    risk = report.get("overall_risk", "")
    color_map = {"green": "#2e7d32", "yellow": "#f57c00", "orange": "#ef6c00", "red": "#c62828", "black": "#212121"}
    bg = color_map.get(risk, "#666")
    ec = {"green": "#4caf50", "yellow": "#ff9800", "orange": "#ff9800", "red": "#f44336", "black": "#424242"}

    checks_html = ""
    for name, check in _checks(report).items():
        details = "<ul>"
        if isinstance(check, dict):
            for k, v in check.items():
                if isinstance(v, (str, int, float, bool)):
                    details += f"<li><b>{_safe(str(k))}</b>: {_safe(str(v))}</li>"
                elif isinstance(v, list) and len(v) > 0:
                    details += f"<li><b>{_safe(str(k))}</b>: {len(v)} 条记录</li>"
        details += "</ul>"
        checks_html += f"<details><summary><b>{_safe(str(name))}</b></summary>{details}</details>"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>合规审计报告 - {_safe(str(report.get('report_id', '')))}</title>
<style>
body {{ font-family: -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif; max-width: 900px; margin: 32px auto; padding: 0 16px; color: #222; background: #fafafa; }}
.banner {{ background: {bg}; color: white; padding: 24px 32px; border-radius: 12px; margin-bottom: 24px; }}
.banner h1 {{ margin: 0 0 8px 0; font-size: 24px; }}
.banner .risk {{ font-size: 32px; font-weight: bold; }}
.banner .summary {{ opacity: 0.9; margin-top: 8px; }}
.meta {{ background: white; padding: 16px 24px; border-radius: 8px; margin-bottom: 24px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
.meta table {{ width: 100%; border-collapse: collapse; }}
.meta th {{ text-align: left; width: 120px; color: #666; padding: 4px 0; }}
.meta td {{ padding: 4px 0; }}
details {{ background: white; padding: 12px 16px; border-left: 4px solid {bg}; margin: 8px 0; border-radius: 4px; box-shadow: 0 1px 2px rgba(0,0,0,0.05); cursor: pointer; }}
details[open] {{ border-left-color: {ec.get(risk, bg)}; }}
summary {{ font-size: 16px; font-weight: 500; padding: 4px 0; outline: none; }}
ul {{ margin: 8px 0; padding-left: 20px; }}
.appendix {{ background: white; padding: 24px; border-radius: 8px; margin-top: 24px; border: 1px solid #e0e0e0; }}
.appendix h3 {{ margin-top: 0; }}
.appendix ul {{ color: #666; font-size: 14px; }}
.footer {{ color: #999; text-align: center; margin-top: 32px; padding-bottom: 32px; font-size: 12px; }}
</style>
</head>
<body>
<div class="banner">
  <h1>📋 内容合规审计报告</h1>
  <div class="risk">{risk.upper()}</div>
  <div class="summary">{_safe(str(report.get('summary', '')))}</div>
</div>

<div class="meta">
<table>
<tr><th>报告 ID</th><td><code>{_safe(str(report.get('report_id', '')))}</code></td></tr>
<tr><th>类型</th><td>{_safe(str(report.get('type', '')))}</td></tr>
<tr><th>哈希</th><td><code>{_safe(str(report.get('content_hash', ''))[:16])}</code></td></tr>
<tr><th>时间</th><td>{datetime.now().isoformat(timespec='seconds')}</td></tr>
</table>
</div>

<h2>检查清单</h2>
{checks_html}

<div class="appendix">
  <h3>附录：局限性</h3>
  <ul>
    <li>AI 检测、新颖性评分为启发式估计，<b>非定论</b></li>
    <li>本地版权库为精选常用数据，<b>不保证覆盖全部权利人</b></li>
    <li>不替代律师出具的法律意见</li>
    <li>跨语言/跨平台转载需补充人工核查</li>
    <li>隐私检测基于模式匹配，存在漏报/误报可能</li>
  </ul>
</div>

<div class="footer">
  本报告由 content-integrity-auditor v{VERSION} 生成 · 仅供内部参考，不构成法律意见
</div>
</body>
</html>
"""


def _comparison_html(report_a: dict, report_b: dict, diff_items: list[str]) -> str:
    """生成对比报告的 HTML 版本。"""
    ra_id = _safe(str(report_a.get("report_id", "")))
    rb_id = _safe(str(report_b.get("report_id", "")))
    ra_risk = _safe(str(report_a.get("overall_risk", "")))
    rb_risk = _safe(str(report_b.get("overall_risk", "")))

    diff_html = "<ul>" + "".join(f"<li>{item}</li>" for item in diff_items) + "</ul>" if diff_items else "<p>无变更项</p>"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>合规审计报告对比</title>
<style>
body {{ font-family: -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif; max-width: 900px; margin: 32px auto; padding: 0 16px; color: #222; background: #fafafa; }}
.banner {{ background: #1565c0; color: white; padding: 24px 32px; border-radius: 12px; margin-bottom: 24px; }}
.banner h1 {{ margin: 0 0 8px 0; font-size: 24px; }}
.cards {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 24px; }}
.card {{ background: white; padding: 16px 24px; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
.card h3 {{ margin-top: 0; }}
.diff {{ background: white; padding: 16px 24px; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
.footer {{ color: #999; text-align: center; margin-top: 32px; font-size: 12px; }}
</style>
</head>
<body>
<div class="banner"><h1>📋 合规审计报告对比</h1></div>
<div class="cards">
<div class="card"><h3>报告 A</h3><p>ID: {ra_id}</p><p>风险: {ra_risk}</p></div>
<div class="card"><h3>报告 B</h3><p>ID: {rb_id}</p><p>风险: {rb_risk}</p></div>
</div>
<div class="diff"><h3>变更项</h3>{diff_html}</div>
<div class="footer">由 content-integrity-auditor v{VERSION} 生成 · 仅供内部参考</div>
</body>
</html>"""


# ===== 批量对比 =====

def compare_reports(report_paths: list[str], cfg: dict) -> dict:
    """对比多份报告的变化。"""
    reports = []
    for rp in report_paths:
        p = Path(rp)
        if p.exists() and p.suffix == ".json":
            try:
                reports.append(json.loads(p.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                reports.append({"error": f"无法解析: {rp}", "path": rp})
        elif p.exists() and p.suffix == ".md":
            md_text = p.read_text(encoding="utf-8")
            reports.append({"type": "markdown_report", "path": rp, "size": len(md_text)})
        else:
            reports.append({"error": f"文件不可用: {rp}", "path": rp})

    if len(reports) < 2:
        return {"available": False, "reason": "至少需要 2 份可读报告进行对比"}

    comparison = {
        "available": True,
        "report_count": len(reports),
        "reports": [],
    }

    for r in reports:
        comp_entry = {
            "report_id": r.get("report_id", r.get("path", "")),
            "type": r.get("type", ""),
            "overall_risk": r.get("overall_risk", ""),
            "summary": r.get("summary", "")[:100],
        }
        # 提取检查结果摘要
        checks_summary = {}
        for name, check in _checks(r).items():
            if isinstance(check, dict):
                verdict = check.get("verdict", "")
                if verdict and verdict not in ("ok", "safe", "no_marker", ""):
                    checks_summary[name] = verdict
        comp_entry["checks_with_issues"] = checks_summary
        comparison["reports"].append(comp_entry)

    # 找差异
    risks = [r.get("overall_risk", "") for r in reports]
    risk_changes = []
    for i in range(1, len(risks)):
        if risks[i] != risks[i - 1]:
            risk_changes.append(f"风险从 {risks[i-1]} → {risks[i]}")

    comparison["risk_trend"] = risk_changes if risk_changes else ["无变化"]
    comparison["note"] = "对比仅基于报告摘要。完整差异需人工逐项比对。"

    return comparison


# ===== 报告摘要 =====

def summarize_report(report: dict, max_chars: int = 500) -> str:
    """生成报告简短摘要。"""
    risk = report.get("overall_risk", "unknown")
    rtype = report.get("type", "unknown")
    checks = _checks(report)

    key_findings = []
    for name, check in checks.items():
        if not isinstance(check, dict):
            continue
        verdict = check.get("verdict", "")
        if verdict in ("risk", "critical", "review"):
            # 提取第一条关键信息
            key = check.get("hits") or check.get("issues") or check.get("findings") or check.get("indicators")
            if key and isinstance(key, list) and len(key) > 0:
                first = key[0]
                if isinstance(first, dict):
                    detail = first.get("word", first.get("type", first.get("reason", "详情见报告")))
                    key_findings.append(f"{name}: {detail}")
                else:
                    key_findings.append(f"{name}: {len(key)} 条")

    summary = f"[{risk.upper()}] {rtype} 审计: "
    if key_findings:
        summary += "；".join(key_findings[:3])
    else:
        summary += "未发现明显风险"

    return summary[:max_chars]


# ===== 主入口 =====

def _write_md_twin(report: dict, base: Path, result: str, suffix: str) -> str | None:
    """DOCX/PDF 生成成功时强制同时写同名 Markdown 副本（v2.0.4 补充）。

    部分对话平台禁止上传二进制文件，对话内只能交付 Markdown。
    副本与二进制同目录同名（仅扩展名不同），agent 可直接引用交付。
    库缺失已降级为 Markdown 时（result 指向 .md）不重复写，返回 None。
    """
    if not result.endswith(suffix):
        return None
    twin = base.with_suffix(".md")
    twin.write_text(_md(report), encoding="utf-8")
    return str(twin)


def build(report: dict, cfg: dict, fmt: str = "markdown") -> str:
    """生成报告。DOCX/PDF 格式会强制同时生成同名 Markdown 副本。"""
    reports_dir = Path(cfg.get("reports_dir", "reports"))
    reports_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    content_hash = (report.get("content_hash") or "")[:8]
    rtype = report.get("type", "report")

    base = reports_dir / f"{ts}-{content_hash}-{rtype}"

    if fmt == "markdown":
        path = base.with_suffix(".md")
        path.write_text(_md(report), encoding="utf-8")
        return str(path)

    if fmt == "docx":
        path = str(base.with_suffix(".docx"))
        result = _docx(report, path)
        _write_md_twin(report, base, result, ".docx")
        return result

    if fmt == "pdf":
        path = str(base.with_suffix(".pdf"))
        result = _pdf(report, path)
        _write_md_twin(report, base, result, ".pdf")
        return result

    if fmt == "html":
        path = base.with_suffix(".html")
        path.write_text(_html(report), encoding="utf-8")
        return str(path)

    # fallback
    path = base.with_suffix(".md")
    path.write_text(_md(report), encoding="utf-8")
    return str(path)


def build_comparison(report_a: dict, report_b: dict, cfg: dict, fmt: str = "markdown") -> str:
    """生成两份报告的对比文件。"""
    reports_dir = Path(cfg.get("reports_dir", "reports"))
    reports_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d-%H%M%S")

    # 对比变更点
    diff_items = []
    checks_a = _checks(report_a)
    checks_b = _checks(report_b)
    for name in set(list(checks_a.keys()) + list(checks_b.keys())):
        va = _verdict_of(checks_a.get(name))
        vb = _verdict_of(checks_b.get(name))
        if va != vb:
            diff_items.append(f"- **{name}**: `{va}` → `{vb}`")

    ra_risk = _safe(str(report_a.get("overall_risk", "")))
    rb_risk = _safe(str(report_b.get("overall_risk", "")))
    ra_id = _safe(str(report_a.get("report_id", "")))
    rb_id = _safe(str(report_b.get("report_id", "")))
    ra_type = _safe(str(report_a.get("type", "")))
    rb_type = _safe(str(report_b.get("type", "")))

    lines = [
        "# 合规审计报告对比",
        "",
        f"**报告 A**: {ra_id} ({ra_type}) — {ra_risk}",
        f"**报告 B**: {rb_id} ({rb_type}) — {rb_risk}",
        "",
        "## 变更项",
        "",
    ] + (diff_items if diff_items else ["无变更项"]) + [
        "",
        "---",
        f"*对比报告由 content-integrity-auditor v{VERSION} 生成于 {datetime.now().isoformat(timespec='seconds')}*",
    ]

    if fmt == "html":
        path = reports_dir / f"{ts}-compare-{report_a.get('report_id', 'a')}-vs-{report_b.get('report_id', 'b')}.html"
        path.write_text(_comparison_html(report_a, report_b, diff_items), encoding="utf-8")
    else:
        path = reports_dir / f"{ts}-compare-{report_a.get('report_id', 'a')}-vs-{report_b.get('report_id', 'b')}.md"
        path.write_text("\n".join(lines), encoding="utf-8")
    return str(path)


def list_history(cfg: dict) -> int:
    """列出历史报告。"""
    reports_dir = Path(cfg.get("reports_dir", "reports"))
    if not reports_dir.exists():
        print("暂无历史报告。")
        return 0
    files = sorted(reports_dir.glob("*.*"), key=lambda f: f.stat().st_mtime, reverse=True)
    # 排除非报告文件（如 .gitkeep）
    report_files = [f for f in files if f.suffix.lower() in {".md", ".html", ".docx", ".pdf", ".json"}]
    print(f"\n=== 历史报告（{len(report_files)} 份）===")
    for f in report_files[:30]:
        size_kb = f.stat().st_size / 1024
        print(f"  {f.name}  ({size_kb:.1f} KB)")
    return 0


# ===== CLI =====

def _self_test() -> dict:
    sample = {
        "type": "text",
        "report_id": "abcd1234",
        "content_hash": "abcd1234567890ef",
        "input_summary": "测试输入: 随着人工智能的快速发展...",
        "overall_risk": "orange",
        "summary": "示例报告 — AI 概率高 + 隐私信息泄露",
        "checks": {
            "ai_probability": {"score": 0.75, "verdict": "likely_ai", "note": "启发式"},
            "trademark_words": {"hit_count": 2, "verdict": "risk",
                                 "hits": [{"word": "Apple", "risk": "high"}]},
            "privacy_leak": {"finding_count": 1, "verdict": "risk",
                              "findings": [{"type": "手机号", "masked_value": "138****1234"}]},
        },
    }
    # 自测产物写入临时目录，避免污染真实 reports/（v2.0.4 补充：
    # 此前自测会在真实 reports/ 留下 abcd1234 系列文件，易被误当正式报告上传）
    import tempfile
    cfg = {"reports_dir": tempfile.mkdtemp(prefix="cia_selftest_")}
    return {
        "markdown": build(sample, cfg, "markdown"),
        "html": build(sample, cfg, "html"),
        "docx_attempt": build(sample, cfg, "docx"),
        "pdf_attempt": build(sample, cfg, "pdf"),
        "summary": summarize_report(sample),
    }


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--build", help="从 JSON 报告文件构建格式化报告")
    ap.add_argument("--format", default="markdown", choices=["markdown", "docx", "pdf", "html"])
    ap.add_argument("--compare", nargs=2, help="对比两份 JSON 报告")
    args = ap.parse_args()

    if args.self_test:
        print(json.dumps(_self_test(), ensure_ascii=False, indent=2))
    elif args.build:
        with open(args.build, encoding="utf-8") as f:
            report = json.load(f)
        cfg = {"reports_dir": str(Path(__file__).resolve().parent.parent / "reports")}
        out = build(report, cfg, args.format)
        print(f"报告已生成: {out}")
        if args.format in ("docx", "pdf") and out.endswith(f".{args.format}"):
            print(f"Markdown 副本: {Path(out).with_suffix('.md')}")
            print("提示: 平台禁止二进制附件时，对话内交付 Markdown 副本；DOCX/PDF 仅存本地，勿以附件发送。")
    elif args.compare:
        a_path, b_path = args.compare
        cfg = {"reports_dir": str(Path(__file__).resolve().parent.parent / "reports")}
        with open(a_path, encoding="utf-8") as f:
            ra = json.load(f)
        with open(b_path, encoding="utf-8") as f:
            rb = json.load(f)
        out = build_comparison(ra, rb, cfg)
        print(f"对比报告已生成: {out}")
    else:
        ap.print_help()
