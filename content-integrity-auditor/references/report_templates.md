# 报告模板说明

> 四种报告格式共用同一字段集，本文档定义结构与字段含义。

## 报告统一字段

### 元数据
- `report_id`：时间戳 + 内容哈希
- `created_at`：UTC + 本地时区
- `content_type`：text/image/video/patent/comprehensive
- `content_hash`：SHA256 前 16 位
- `input_summary`：内容摘要
- `input_size`：大小

### 评级
- `overall_risk`：green/yellow/orange/red/black（五档）
- `summary`：一句话总结

### 检查项（按内容类型动态展开）

文本类：
- originality（原创性）
- ai_probability（AI 概率）
- quote_compliance（引用规范）
- trademark_words（商标词）
- academic_structure（学术结构）

图像类：
- ai_probability（AI 概率）
- perceptual_hash（感知哈希比对）
- font_license（字体版权）
- element_recognition（元素识别）
- image_source（图源）

视频类：
- frame_ai（帧 AI 概率）
- subtitle_font（字幕字体）
- bgm_copyright（BGM 版权）
- visual_elements（视觉元素）

专利类：
- novelty（新颖性）
- inventiveness（创新性）
- prior_art（最接近现有技术）
- family_patents（同族专利）
- patentability（可专利性）

### 证据
- `evidence`：原始片段、URL、可视化对比

### 建议
- `recommendations`：按优先级

### 附录
- 方法论
- 局限性
- 数据来源
- 哈希/版本号

## Markdown 模板（默认）

```markdown
# 内容合规审计报告

| 字段 | 值 |
|------|----|
| 报告 ID | {report_id} |
| 时间 | {created_at} |
| 类型 | {content_type} |
| 风险等级 | {overall_risk} |
| 内容哈希 | {content_hash} |

## 一句话总结

{summary}

## 检查清单

### 1. {check_name}
- **结果**：{result}
- **风险等级**：{risk}
- **证据**：
  - {evidence_1}
  - {evidence_2}
- **建议**：{recommendation}

### 2. ...

## 详细证据

{evidence_section}

## 风险与建议

{prioritized_recommendations}

## 附录

### 方法论
{methodology}

### 局限性
{limitations}

### 数据来源
{data_sources}

---
*本报告由 content-integrity-auditor 生成（v2.0.4）*
*仅供内部参考，不构成法律意见*
```

## DOCX 模板

- 标题：内容合规审计报告
- 副标题：报告 ID
- 风险等级醒目横幅（绿/黄/红）
- 检查项用表格
- 证据用项目符号
- 末页：附录与方法论
- 页脚：版本号 + "非法律意见"声明

## PDF 模板

- A4 纵向
- 同 DOCX 但添加页眉页脚
- 关键证据用红色高亮（红）
- 风险等级图标 + 文字

## HTML 交互式模板

- 顶部：风险等级大横幅
- 折叠展开各检查项
- 证据可点击展开（图片/链接）
- 附时间线视图（如专利）
- 附可视化对比图（图像）
- 可筛选/可排序

## 报告命名

```
{reports_dir}/{YYYYMMDD}-{HHMMSS}-{content_hash[:8]}-{type}.{ext}
示例：reports/20260727-143015-a3f5c8e1-text.md
```

## 报告落盘策略

- 默认：保存到 `reports/`
- 可配置：自定义目录
- 历史管理：列出最近 30 份报告（自动清理未实现）
- 历史报告支持重新加载与对比

## 关键实践

1. **每份报告含局限性声明**（附录必含）
2. **每条结论附证据**（无证据不下结论）
3. **风险等级醒目**（首屏可见）
4. **可追溯性**（哈希 + 时间戳）
5. **用户可控**（可追加/编辑检查项）