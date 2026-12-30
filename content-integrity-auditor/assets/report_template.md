<!-- Markdown 报告模板（assets/report_template.md）
     由 scripts/report_builder.py 动态生成；本文件为参考模板
-->
# 内容合规审计报告

> 🟡 **YELLOW** — 风险等级总评

## 元数据

| 字段 | 值 |
|------|----|
| 报告 ID | `{report_id}` |
| 内容类型 | `{type}` |
| 内容哈希 | `{content_hash[:16]}` |
| 生成时间 | `{timestamp}` |

## 一句话总结

`{summary}`

## 检查清单

### 1. 原创性（仅自检）

- **自身重复率**：{self_repeat_rate}
- **唯一性比**：{unique_ratio}
- **判定**：{verdict}

### 2. AI 概率

- **综合评分**：{ai_score}
- **句长方差**：{burstiness_variance}
- **5-gram 重复率**：{ngram_repeat_rate}
- **模板短语命中**：{template_phrase_hits}
- **判定**：{ai_verdict}

### 3. 引用规范

- **长引用数**：{long_quote_count}
- **未注明出处数**：{issue_count}
- **判定**：{quote_verdict}

### 4. 商标词

- **命中数**：{trademark_hit_count}
- **风险等级**：{trademark_verdict}

### 5. 字体版权（仅图像/视频）

- **命中字体**：{font_hits}
- **风险等级**：{font_verdict}

### 6. 元素识别

- **元素命中**：{element_hits}

## 详细证据

> （每条结论附原文片段 / URL / 可视化对比）

## 风险与建议

（按优先级）

## 附录

### 方法论
...

### 局限性
...

### 数据来源
...

---

*本报告由 content-integrity-auditor 生成（v2.0.4）*
*仅供内部参考，不构成法律意见*