# 示例：新闻类文章合规检查

> 本文件演示如何使用 content-integrity-auditor 检查新闻类文章。

## 演示输入

```text
随着人工智能的快速发展，AI 技术在各个领域都发挥着重要作用。
首先，AI 在医疗领域具有重要意义。其次，在教育领域也产生了深远影响。
综上所述，AI 的发展将改变我们的生活方式。值得注意的是，苹果公司
也在积极布局 AI 战略。富士康作为重要供应链企业也参与其中。
"AI 将在未来十年内取代 30% 的工作岗位" —— 这是某位专家在某次会议上的发言。
```

## 调用方式

```
/content-integrity-auditor

# 或
python scripts/menu_router.py --type t --input "..." --format markdown
```

## 预期输出

```json
{
  "type": "text",
  "overall_risk": "yellow",
  "checks": {
    "ai_probability": {
      "score": 0.85,
      "verdict": "likely_ai",
      "template_phrase_hits": 5,
      "burstiness_variance": 12.5
    },
    "trademark_words": {
      "hit_count": 2,
      "hits": [
        {"word": "苹果", "owner": "Apple Inc.", "risk": "high"},
        {"word": "富士康", ...}
      ]
    },
    "quote_compliance": {
      "long_quote_count": 1,
      "issues": [
        {"quote_preview": "AI 将在未来十年内...", "quote_length": 38, "reason": "..."}
      ]
    }
  }
}
```

## 报告解读

- **风险等级**：🟡 黄
- **主要原因**：
  1. AI 生成概率 85%（模板短语集中、句长变化小）
  2. 命中商标词"苹果"+"富士康"
  3. 1 处长引用未注明出处
- **建议**：
  - 文末加 AI 辅助声明
  - 商标词加 ® 或 ™
  - 引用补充出处
  - 人工改写降低模板化程度

## 完整示例

参见生成的 `reports/20260727-XXXXXX-text.md` 文件。