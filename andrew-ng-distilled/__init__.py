#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Andrew Ng AI 全套蒸馏 Skill
===========================
吴恩达全部 AI 教学内容的完整知识库。
风格：风趣幽默 + 保留吴恩达本人话术特点。
覆盖：ML / DL / Agent / Data-Centric AI / MLOps 等全部课程。

版本: 2.9.0
更新: 2026-11-07 — v2.9.0: 数据更新（知识截止 2026-11-07）--新增 The Batch 2026-09~11 九大新主题：AI 工程师技能地图五部曲、项目阶段论、AI 责任三分类、ExploitBench/GLM-5.3 网络安全、More Agents Demand More Compute、形式化验证 vs 不可验证判断、四 P 领导力框架、万圣节 AI 恐惧特辑、LinkedIn 就业研究(200万岗位/派驻工程师)；时间线新增 2026 Q4；匹配逻辑新增 9 个主题分支；OpenWorker 补充 Nvidia 安全框架沙箱后续

触发词:
    中文 — 吴恩达、梯度下降、Agent、设计模式、反思模式、智能体
    英文 — Andrew Ng、reflection、tool use、planning、multi-agent

═══════════════════════════════════════════════════════════
🚀 快速上手
═══════════════════════════════════════════════════════════

Skill 安装后直接在对话中使用，无需 import：

    "吴恩达怎么解释梯度下降？"
    "Agent 四种设计模式是什么？"
    "给我一个 Reflection 模式的 Python 代码例子"
    "Andrew 2026 年有什么新观点？"
    "能力边界" — 查看 Skill 能做什么和不能做什么

═══════════════════════════════════════════════════════════
📦 模块结构
═══════════════════════════════════════════════════════════

knowledge.py           — 核心知识库（ML/DL/Agent/Data-Centric/最新动态）
andrew_style.py         — 风格引擎（开场白/类比/鼓励/幽默/结尾）
agent_patterns_detail.py — Agent 模式详解（含国内 API 适配指南）
SKILL.md               — 技能描述文档（含能力边界/FAQ/反模式）
__init__.py            — 本文件

═══════════════════════════════════════════════════════════
🔧 程序化调用（高级用法）
═══════════════════════════════════════════════════════════

```python
from knowledge import get_andrew_response, get_topic, get_all_topics
from andrew_style import andrew_say

# 查询知识库
response = get_andrew_response("梯度下降怎么理解？")

# 获取特定主题
topic = get_topic("agent_patterns")

# 生成 Andrew 风格话术
intro = andrew_say('intro', topic='神经网络')
explain = andrew_say('explain', complex='CNN', simple='滑动窗口检测特征')
closing = andrew_say('closing', topic='机器学习', summary='实践是最好的老师')
```
"""

# 模块版本
__version__ = "2.9.0"
__author__ = "Andrew Ng AI Distilled Skill"
__date__ = "2026-11-07"

# 便捷导出
from .knowledge import (
    get_andrew_response,
    get_topic,
    get_all_topics,
    get_capability_info,
    get_faq_info,
    get_trigger_guide,
)

from .andrew_style import (
    andrew_say,
    generate_andrew_intro,
    generate_andrew_explanation,
    generate_andrew_encouragement,
    generate_andrew_humor,
    generate_andrew_closing,
    generate_andrew_catchphrase,
    generate_pragmatic_advice,
    generate_andrew_aside,
    quick_intro,
    quick_explain,
    quick_encourage,
    quick_closing,
)
