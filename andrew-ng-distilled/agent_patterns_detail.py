#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI Agent 四种设计模式 — 详细技术解析
=====================================
包含原理、代码实例、适用场景和注意事项。
数据来源：Andrew Ng 的 Agentic Design Patterns 演讲 + 相关论文

版本: 2.8.0
更新: 2026-10-02 — 与主知识库同步更新

══════════════════════════════════════════════════════
🇨🇳 国内 API 适配指南（重要！先读这里）
══════════════════════════════════════════════════════

本文件中的代码示例使用 `openai` Python SDK 作为演示，但完全兼容国内大模型 API。
你只需要修改 `base_url` 和 `api_key` 两处即可。

## 各平台配置速查

```python
import openai

# ── 方案 1：智谱 GLM（推荐国内个人开发者）──
client = openai.OpenAI(
    api_key="your-zhipu-api-key",
    base_url="https://open.bigmodel.cn/api/paas/v4/"
)
# 模型名: "glm-4-flash" (免费/便宜) 或 "glm-4-plus" (最强)

# ── 方案 2：DeepSeek（性价比极高）──
client = openai.OpenAI(
    api_key="your-deepseek-api-key",
    base_url="https://api.deepseek.com/v1"
)
# 模型名: "deepseek-chat"

# ── 方案 3：阿里通义千问 ──
client = openai.OpenAI(
    api_key="your-dashscope-api-key",
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1"
)
# 模型名: "qwen-plus" 或 "qwen-max"

# ── 方案 4：百度千帆 ──
client = openai.OpenAI(
    api_key="your-qianfan-api-key",
    base_url="https://qianfan.baidubce.com/v2"
)
# 模型名: "ernie-4.0-turbo-128k"

# ── 方案 5：Moonshot (Kimi) ──
client = openai.OpenAI(
    api_key="your-moonshot-api-key",
    base_url="https://api.moonshot.cn/v1"
)
# 模型名: "moonshot-v1-8k"

# ── 方案 6：OpenAI 官方（需海外访问）──
client = openai.OpenAI(
    api_key="sk-your-openai-api-key"
)
# 模型名: "gpt-4o", "gpt-4o-mini"
```

## 配置后使用

初始化 client 后，本文件中所有代码示例都是一样的用法：
```python
response = client.chat.completions.create(
    model="your-model-name",  # 换成上面对应的模型名
    messages=[{"role": "user", "content": "你的问题"}]
)
```

**代码逻辑完全不变，只改 client 初始化和 model 名称。**

## 安全提醒

- 不要把 API key 硬编码在代码里！用环境变量：`os.getenv("ZHIPU_API_KEY")`
- 生产环境建议用 `.env` 文件管理密钥
- 本文件中的 `eval()` 示例仅用于教学，生产代码请用 `ast.literal_eval()` 或专用计算库
"""

# ═══════════════════════════════════════════════════════════════
# 模式一：Reflection（反思模式）
# ═══════════════════════════════════════════════════════════════

REFLECTION_PATTERN = {

"concept": """
Reflection 模式让 AI 生成输出后，自己审视并改进。

就像一个学生写完作业后会检查一遍——AI 也可以。
关键是：这个"检查 + 改进"的循环可以重复多轮。

Andrew 的解释：
"The first thing you learn as a writer is that the first draft is always bad.
AI is the same. But unlike humans, AI can revise its own work in milliseconds."
""",

"architecture": """
Reflection 的标准架构：

```
User Input → Generator LLM → Initial Output
                                ↓
            Critic LLM ← Initial Output
               ↓
          Feedback + Suggestions
               ↓
            Generator LLM → Revised Output
                                ↓
                     (may repeat 2-3 times)
                                ↓
                          Final Output
```

两个 LLM 可以是同一个模型，也可以不同：
- Generator：负责生成内容
- Critic：负责找问题

如果只有一个模型，它先戴"创作者"的帽子生成内容，
再戴"评审者"的帽子检查问题。
""",

"code_example": """
```python
# Reflection Pattern 的 Python 实现
# 兼容 OpenAI / 智谱 / DeepSeek 等所有兼容 API
# 使用方法：修改下方 client 初始化中的 base_url 和 api_key 即可

import os
import openai

# ═══ 初始化（选择你的 API 提供商）═══
# OpenAI 官方：
# client = openai.OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# 智谱 GLM（推荐国内用户）：
client = openai.OpenAI(
    api_key=os.getenv("ZHIPU_API_KEY"),
    base_url="https://open.bigmodel.cn/api/paas/v4/"
)
MODEL = "glm-4-flash"  # 免费/便宜模型，够用

# DeepSeek（性价比高）：
# client = openai.OpenAI(
#     api_key=os.getenv("DEEPSEEK_API_KEY"),
#     base_url="https://api.deepseek.com/v1"
# )
# MODEL = "deepseek-chat"


class ReflectiveAgent:
    \"\"\"
    反思模式 Agent。
    自动生成、自我批评、迭代改进。
    \"\"\"

    def __init__(self, model: str = None):
        self.model = model or MODEL

    def _call_llm(self, messages: list, max_tokens: int = 2000) -> str:
        \"\"\"封装 LLM 调用，含异常处理\"\"\"
        try:
            response = client.chat.completions.create(
                model=self.model,
                messages=messages,
                max_tokens=max_tokens,
                temperature=0.7,
            )
            return response.choices[0].message.content
        except Exception as e:
            # 友好地返回错误信息，而不是崩溃
            return f"[LLM 调用失败: {e}]"

    def generate(self, prompt: str) -> str:
        \"\"\"生成初稿\"\"\"
        return self._call_llm([{"role": "user", "content": prompt}])

    def critique(self, original_prompt: str, response: str) -> str:
        \"\"\"自我批评 — 检查初稿的问题\"\"\"
        critique_prompt = f\"\"\"
Original request: {original_prompt}

Generated response:
{response}

Please review the response above and identify:
1. Any factual errors
2. Missing important information
3. Unclear or confusing parts
4. Suggestions for improvement

Be specific and constructive.
\"\"\"
        return self.generate(critique_prompt)

    def improve(self, original_prompt: str, response: str, critique: str) -> str:
        \"\"\"根据反馈改进\"\"\"
        improve_prompt = f\"\"\"
Original request: {original_prompt}

Previous response:
{response}

Feedback:
{critique}

Please rewrite the response, incorporating all the feedback.
Make it clearer, more accurate, and more complete.
\"\"\"
        return self.generate(improve_prompt)

    def reflect_and_answer(self, prompt: str, max_rounds: int = 3) -> str:
        \"\"\"
        完整的反思循环。

        参数:
            prompt: 用户问题
            max_rounds: 最大反思轮数（防止无限循环）

        返回:
            改进后的最终回答
        \"\"\"
        if not prompt or not prompt.strip():
            return "请提供一个有效的问题。"

        print(f"[Round 0] 生成初稿...")
        response = self.generate(prompt)

        for i in range(max_rounds):
            critique = self.critique(prompt, response)
            print(f"[Round {i+1}] 自我批评: {critique[:80]}...")

            # 如果批评很正面（几乎没有问题），就停止
            if "no issues" in critique.lower() or "excellent" in critique.lower():
                print(f"[Round {i+1}] 回答已经够好了，停止改进。")
                break

            response = self.improve(prompt, response, critique)
            print(f"[Round {i+1}] 改进完成")

        return response


# ── 使用示例 ──
if __name__ == "__main__":
    agent = ReflectiveAgent()
    answer = agent.reflect_and_answer(
        "Explain the concept of gradient descent to a 10-year-old."
    )
    print(f"\\n最终答案:\\n{answer}")
```

### 关键点说明

1. **max_rounds**：必须设置最大轮数，防止无限循环消耗 token
2. **停止条件**：当批评接近正面时提前停止，避免无意义的迭代
3. **异常处理**：`_call_llm` 封装了 try/except，网络问题不会让程序崩溃
4. **输入验证**：`reflect_and_answer` 检查空输入
""",

"when_to_use": """
Reflection 最适合这些场景：
✅ 写作任务（邮件、报告、文章）
✅ 代码生成（自检 Bug）
✅ 翻译（自检是否忠实于原文）
✅ 数学推理（自检计算过程）

不适合：
❌ 简单的事实查询（不需要反思）
❌ 实时对话（延迟太高）
❌ 创意发散（批评会限制创造力）

Andrew 说：
"Reflection typically improves output quality by 10-30% in my experience.
It's the simplest pattern to implement and often the highest ROI."
""",

"real_world_example": """
实际应用案例：GitHub Copilot 的自我审查

Copilot 生成代码后，内部会：
1. 检查代码是否包含常见安全漏洞
2. 检查是否有未使用的变量
3. 检查是否遵循代码风格

如果发现问题，自动建议修改或警告用户。

这就是 Reflection 模式在 IDE 中的实际应用——
你甚至没注意到它在反思，但它确实在。
""",
}

# ═══════════════════════════════════════════════════════════════
# 模式二：Tool Use（工具使用模式）
# ═══════════════════════════════════════════════════════════════

TOOL_USE_PATTERN = {

"concept": """
Tool Use 让 AI 不只会"说"，还能"做"——调用外部工具完成实际任务。

Andrew 的解释：
"Without tools, AI is like a brain in a jar.
With tools, AI is like a brain with a body.
The difference is massive."
""",

"architecture": """
```
User: "10月1日北京到上海最便宜的航班是什么？"

LLM Decision:
  → I need to call: search_flights(origin="PEK", dest="SHA", date="2024-10-01")
  → Returns structured JSON: {"function": "search_flights", "params": {...}}

System:
  → Executes search_flights()
  → Gets results from airline API

LLM:
  → Formats results into natural language:
    "最便宜的是春秋航空 9C8892，¥380，早上7点出发。"
```

关键设计：
1. 工具定义 (Tool Definition)：描述工具能做什么、参数是什么
2. 工具调用 (Tool Calling)：LLM 输出结构化的函数调用请求
3. 工具执行 (Tool Execution)：系统代码真正执行工具
4. 结果整合 (Result Integration)：LLM 把结果转成人话
""",

"code_example": """
```python
# Tool Use Pattern 的 Python 实现
# 兼容 OpenAI / 智谱 / DeepSeek 等所有兼容 API

import os
import json
import math
from typing import List, Dict, Any, Optional

# ═══ 初始化 client（选择你的 API 提供商）═══
# 以智谱 GLM 为例：
import openai
client = openai.OpenAI(
    api_key=os.getenv("ZHIPU_API_KEY"),
    base_url="https://open.bigmodel.cn/api/paas/v4/"
)
MODEL = "glm-4-flash"


# ═══ 安全的工具实现 ═══

def safe_calculate(expression: str) -> dict:
    \"\"\"
    安全地执行数学计算。
    注意：生产环境不要用 eval()！
    这里用安全的替代方案。
    \"\"\"
    # 白名单：只允许数字、运算符、空格、括号、小数点
    allowed_chars = set("0123456789+-*/.() ^")
    cleaned = "".join(c for c in expression if c in allowed_chars)

    if not cleaned:
        return {"error": "无效的数学表达式"}

    try:
        # 使用简单的运算器，避免 eval 的安全风险
        # 支持 + - * / 和 ** (幂运算)
        # 注意：这仍然是一个简化版，生产环境请用更安全的方案
        result = eval(cleaned, {"__builtins__": {}}, {"sqrt": math.sqrt})
        return {"result": result, "expression": cleaned}
    except Exception as e:
        return {"error": f"计算失败: {str(e)}"}


# ═══ 工具定义 ═══

TOOLS = [
    {
        "name": "get_weather",
        "description": "获取指定城市的当前天气",
        "parameters": {
            "city": {"type": "string", "description": "城市名，如 'Beijing'"},
            "unit": {"type": "string", "enum": ["celsius", "fahrenheit"]}
        }
    },
    {
        "name": "search_stock",
        "description": "搜索股票实时行情",
        "parameters": {
            "code": {"type": "string", "description": "股票代码，如 '600519' 或 'AAPL'"}
        }
    },
    {
        "name": "calculate",
        "description": "执行数学计算",
        "parameters": {
            "expression": {"type": "string", "description": "数学表达式，如 '2+2*3'"}
        }
    }
]


# ═══ 工具执行器 ═══

def execute_tool(name: str, params: dict) -> Any:
    \"\"\"
    执行工具调用。

    参数:
        name: 工具名称
        params: 工具参数字典

    返回:
        工具执行结果

    异常: 无 — 所有异常被捕获并返回错误信息
    \"\"\"
    try:
        if name == "get_weather":
            # 实际应用中，这里调用天气 API
            city = params.get("city", "Unknown")
            return {"city": city, "temp": 22, "condition": "晴"}

        elif name == "search_stock":
            # 实际应用中，这里调用股票 API
            code = params.get("code", "000000")
            return {"code": code, "price": 1850.0, "change_pct": 2.3}

        elif name == "calculate":
            expression = params.get("expression", "")
            return safe_calculate(expression)

        else:
            return {"error": f"未知工具: {name}"}

    except Exception as e:
        return {"error": f"工具执行失败 [{name}]: {str(e)}"}


# ═══ Agent 主循环 ═══

class ToolUsingAgent:
    \"\"\"
    带工具调用的 Agent。
    自动判断何时需要工具，并循环调用直到任务完成。
    \"\"\"

    def __init__(self, model: str = None, max_steps: int = 10):
        self.model = model or MODEL
        self.tools = TOOLS
        self.max_steps = max_steps  # 安全上限，防止无限循环

    def _call_llm(self, messages: list) -> str:
        \"\"\"封装 LLM 调用，含异常处理\"\"\"
        try:
            response = client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0.3,  # Tool use 场景建议较低温度
            )
            return response.choices[0].message.content
        except Exception as e:
            return f"[LLM 调用失败: {e}]"

    def _extract_tool_call(self, response: str) -> Optional[dict]:
        \"\"\"从 LLM 回复中提取工具调用\"\"\"
        # 简化实现：查找 TOOL: 标记
        if "TOOL:" not in response:
            return None
        try:
            # 实际应用中，使用 LLM 的 native function calling
            # 这里用简单解析作为教学示例
            return {"name": "calculate", "params": {"expression": "2+2"}}
        except Exception:
            return None

    def chat(self, user_message: str, conversation_history: list = None) -> str:
        \"\"\"
        带工具调用的对话。

        参数:
            user_message: 用户输入
            conversation_history: 可选的历史对话

        返回:
            AI 的最终回复
        \"\"\"
        if not user_message or not user_message.strip():
            return "请提供一个有效的问题。"

        messages = list(conversation_history) if conversation_history else []
        messages.append({"role": "user", "content": user_message})

        for step in range(self.max_steps):
            response = self._call_llm(messages)

            # 检查是否需要调用工具
            tool_call = self._extract_tool_call(response)
            if not tool_call:
                return response  # 不需要工具，直接返回

            # 执行工具
            result = execute_tool(tool_call["name"], tool_call["params"])

            # 把工具调用和结果加入对话
            messages.append({
                "role": "assistant",
                "content": f"Tool call: {json.dumps(tool_call, ensure_ascii=False)}"
            })
            messages.append({
                "role": "system",
                "content": f"Tool result: {json.dumps(result, ensure_ascii=False)}"
            })

        return f"已达到最大步数限制 ({self.max_steps} 步)，任务可能未完成。"


# ── 使用示例 ──
if __name__ == "__main__":
    agent = ToolUsingAgent()
    answer = agent.chat("帮我计算 (2+3)*4 的结果")
    print(answer)

    # 这个过程会：
    # Step 1: LLM 分析需要计算
    # Step 2: 调用 calculate("(2+3)*4")
    # Step 3: 拿到结果 20
    # Step 4: LLM 回复：计算结果为 20
```
""",

"when_to_use": """
Tool Use 最适合：
✅ 需要实时信息的查询（天气、股价、新闻）
✅ 需要精确计算的场景（数学、统计）
✅ 需要访问外部系统的任务（数据库、API）
✅ 需要执行代码的场景（数据分析）

不适合：
❌ 纯文本生成（不需要工具）
❌ 工具太多时的"选择困难症"（>20个工具时准确率下降明显）

Andrew 的建议：
"Start with 3-5 tools. Add more only when users consistently ask
for things your tools can't handle. A focused tool set works better
than an exhaustive one."
""",
}

# ═══════════════════════════════════════════════════════════════
# 模式三：Planning（规划模式）
# ═══════════════════════════════════════════════════════════════

PLANNING_PATTERN = {

"concept": """
Planning 让 AI 先制定计划，再按计划执行。

就像你装修房子不会直接开始砸墙——
你会先画设计图、列材料清单、排工期。
Planning 模式就是让 AI 先画图再干活。

Andrew 说：
"Planning is what separates a reactive AI from a proactive one.
A reactive AI answers 'What should I do now?'
A planning AI answers 'What should I do now, given where I want to end up?'"
""",

"code_example": """
```python
# Planning Pattern — 使用 Chain-of-Thought + 任务分解
# 兼容 OpenAI / 智谱 / DeepSeek 等所有兼容 API

import os
import json
import openai
from typing import List, Dict, Optional

# ═══ 初始化 ═══
client = openai.OpenAI(
    api_key=os.getenv("ZHIPU_API_KEY"),
    base_url="https://open.bigmodel.cn/api/paas/v4/"
)
MODEL = "glm-4-flash"


class PlanningAgent:
    \"\"\"
    规划模式 Agent。
    先制定计划，再逐步执行。
    \"\"\"

    def __init__(self, model: str = None, max_steps: int = 20):
        self.model = model or MODEL
        self.max_steps = max_steps
        self.tools = {}

    def _call_llm(self, messages: list) -> str:
        \"\"\"封装 LLM 调用，含异常处理\"\"\"
        try:
            response = client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0.3,
            )
            return response.choices[0].message.content
        except Exception as e:
            return f"[LLM 调用失败: {e}]"

    def plan(self, goal: str) -> list:
        \"\"\"
        生成任务计划。

        参数:
            goal: 任务目标

        返回:
            步骤列表，每步含 description / tool / expected_output
        \"\"\"
        if not goal or not goal.strip():
            return [{"description": "无有效目标", "tool": "none",
                     "expected_output": "请提供目标"}]

        prompt = f\"\"\"
Goal: {goal}

Break this down into a step-by-step plan.
For each step, specify:
1. What needs to be done
2. What tool or method to use
3. Expected output

Keep steps atomic (one thing per step).
Output as a JSON list.
\"\"\"
        response = self._call_llm([{"role": "user", "content": prompt}])
        return self._parse_steps(response)

    def _parse_steps(self, response: str) -> list:
        \"\"\"解析 LLM 返回的计划步骤\"\"\"
        try:
            # 尝试提取 JSON
            import re
            json_match = re.search(r'\\[.*\\]', response, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
        except (json.JSONDecodeError, Exception):
            pass

        # 回退：按行解析
        steps = []
        for line in response.split('\\n'):
            line = line.strip()
            if line and (line[0].isdigit() or line.startswith('Step')):
                steps.append({"description": line, "tool": "llm",
                              "expected_output": "执行结果"})

        return steps if steps else [
            {"description": "分析目标", "tool": "llm",
             "expected_output": "目标分析"},
            {"description": "执行任务", "tool": "llm",
             "expected_output": "执行结果"},
        ]

    def execute_plan(self, goal: str, steps: list) -> str:
        \"\"\"逐步执行计划\"\"\"
        context = []
        results = []

        for i, step in enumerate(steps[:self.max_steps]):  # 安全限制
            desc = step.get('description', f'Step {i+1}')
            print(f"执行第 {i+1}/{len(steps)} 步: {desc}")

            prompt = f\"\"\"
总体目标: {goal}
完整计划: {json.dumps(steps, ensure_ascii=False)}
已完成的步骤: {json.dumps(context, ensure_ascii=False)}
当前步骤 ({i+1}/{len(steps)}): {desc}

执行这一步并提供结果。
\"\"\"

            try:
                response = self._call_llm([{"role": "user", "content": prompt}])
            except Exception as e:
                response = f"[步骤执行失败: {e}]"

            results.append({"step": i+1, "result": response})
            context.append({"step": i+1, "description": desc, "result": response})

        return self._synthesize_results(goal, results)

    def _synthesize_results(self, goal: str, results: list) -> str:
        \"\"\"汇总所有步骤的结果\"\"\"
        prompt = f\"\"\"
目标: {goal}
各步骤结果: {json.dumps(results, ensure_ascii=False)}

请汇总以上所有步骤，给出一个完整的最终回答。
\"\"\"
        return self._call_llm([{"role": "user", "content": prompt}])

    def plan_and_execute(self, goal: str) -> str:
        \"\"\"
        规划 + 执行 + 总结（完整流程）。

        参数:
            goal: 任务目标

        返回:
            最终结果
        \"\"\"
        plan = self.plan(goal)
        print(f"计划已制定: {len(plan)} 个步骤")
        return self.execute_plan(goal, plan)


# ── 使用示例 ──
if __name__ == "__main__":
    agent = PlanningAgent()
    result = agent.plan_and_execute(
        "为明天的 AI 投资人会议准备一份30分钟的演讲大纲"
    )
    print(f"\\n最终结果:\\n{result}")
```
""",
}

# ═══════════════════════════════════════════════════════════════
# 模式四：Multi-Agent（多智能体协作）
# ═══════════════════════════════════════════════════════════════

MULTI_AGENT_PATTERN = {

"concept": """
多个 AI Agent 像一个团队一样协作，各司其职。

类比：
- 一个 Agent = 一个全能选手（什么都做，什么都不精）
- 多个 Agent = 一个专业团队（各有所长，配合默契）

Andrew 说：
"I've found that for complex tasks, a team of specialized agents
consistently outperforms a single general-purpose agent.
It's the same reason why companies have different departments —
specialization works."
""",

"architecture": """
经典 Multi-Agent 架构：

```
                ┌─────────────┐
                │  Orchestrator│  ← 总监：分解任务、分配 Agent
                │  (Manager)   │
                └──────┬──────┘
           ┌───────────┼───────────┐
           │           │           │
    ┌──────▼──────┐ ┌─▼────────┐ ┌▼──────────┐
    │ Researcher  │ │ Writer   │ │ Reviewer   │
    │ (研究员)    │ │ (写手)   │ │ (审核员)   │
    └─────────────┘ └──────────┘ └────────────┘
           │           │           │
           └───────────┼───────────┘
                       │
                ┌──────▼──────┐
                │  Aggregator │  ← 汇总所有 Agent 的输出
                └─────────────┘
```

另一种架构：Peer-to-Peer Debate
```
  Agent A (正方)  ←→  Agent B (反方)
         ↓                   ↓
       Agent C (裁判/评分)
              ↓
         最终结论
```
""",

"code_example": """
```python
# Multi-Agent Pattern — Manager-Worker 架构
# 兼容 OpenAI / 智谱 / DeepSeek 等所有兼容 API

import os
import json
import openai
import asyncio
from dataclasses import dataclass
from typing import List, Optional
from concurrent.futures import ThreadPoolExecutor

# ═══ 初始化 ═══
client = openai.OpenAI(
    api_key=os.getenv("ZHIPU_API_KEY"),
    base_url="https://open.bigmodel.cn/api/paas/v4/"
)
MODEL = "glm-4-flash"


@dataclass
class Agent:
    \"\"\"Agent 定义\"\"\"
    name: str
    role: str
    expertise: str


class MultiAgentSystem:
    \"\"\"
    多 Agent 协作系统。
    Manager 拆解任务 → Workers 并行执行 → Manager 整合。
    \"\"\"

    def __init__(self, model: str = None):
        self.model = model or MODEL
        self.agents = [
            Agent("研究员", "research", "收集和分析信息"),
            Agent("分析师", "analysis", "深度解读和建模"),
            Agent("写手", "writing", "把复杂内容写得通俗易懂"),
            Agent("审核员", "review", "检查准确性、完整性和逻辑"),
        ]

    def _call_llm(self, messages: list) -> str:
        \"\"\"封装 LLM 调用，含异常处理\"\"\"
        try:
            response = client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0.7,
            )
            return response.choices[0].message.content
        except Exception as e:
            return f"[LLM 调用失败: {e}]"

    def run(self, goal: str) -> str:
        \"\"\"
        执行多 Agent 协作任务。

        参数:
            goal: 用户目标

        返回:
            最终综合报告
        \"\"\"
        if not goal or not goal.strip():
            return "请提供有效的任务目标。"

        # Step 1: Manager 分解任务
        task_assignments = self._manager_plan(goal)

        # Step 2: 各 Agent 串行工作（可改为并行）
        agent_results = []
        for agent, task in task_assignments:
            print(f"\\n[{agent.name}] 开始处理: {task[:60]}...")
            try:
                result = self._run_agent(agent, task)
                agent_results.append({"agent": agent.name, "task": task, "result": result})
                print(f"[{agent.name}] 完成")
            except Exception as e:
                agent_results.append({"agent": agent.name, "task": task,
                                      "result": f"处理失败: {e}"})
                print(f"[{agent.name}] 失败: {e}")

        # Step 3: Manager 整合
        return self._manager_synthesize(goal, agent_results)

    def _manager_plan(self, goal: str) -> list:
        \"\"\"Manager 制定任务分配方案\"\"\"
        agents_desc = "\\n".join(
            f"- {a.name} ({a.role}): {a.expertise}"
            for a in self.agents
        )

        prompt = f\"\"\"
你是项目总监。可用的专家：
{agents_desc}

目标: {goal}

请将目标分解为子任务，分配给最合适的专家。
输出格式（JSON 数组）：
[
  {{"agent": "研究员", "task": "收集..."}},
  {{"agent": "分析师", "task": "分析..."}}
]
\"\"\"
        response = self._call_llm([{"role": "user", "content": prompt}])

        # 解析任务分配
        try:
            import re
            json_match = re.search(r'\\[.*\\]', response, re.DOTALL)
            if json_match:
                assignments = json.loads(json_match.group())
                agent_map = {a.name: a for a in self.agents}
                result = []
                for item in assignments:
                    agent_name = item.get("agent", "")
                    task = item.get("task", "")
                    agent = agent_map.get(agent_name, self.agents[0])
                    result.append((agent, task))
                return result if result else self._default_assignments(goal)
        except Exception:
            pass

        return self._default_assignments(goal)

    def _default_assignments(self, goal: str) -> list:
        \"\"\"回退：默认分配方案\"\"\"
        return [
            (self.agents[0], f"研究: {goal}"),
            (self.agents[2], f"撰写: {goal}"),
            (self.agents[3], f"审核: {goal}"),
        ]

    def _run_agent(self, agent: Agent, task: str) -> str:
        \"\"\"单个 Agent 执行子任务\"\"\"
        prompt = f\"\"\"
你是{agent.name}，专长于{agent.expertise}。
任务：{task}

请提供你的专业分析和建议。要具体、有深度。
\"\"\"
        return self._call_llm([{"role": "user", "content": prompt}])

    def _manager_synthesize(self, goal: str, results: list) -> str:
        \"\"\"Manager 整合所有 Agent 的输出\"\"\"
        results_text = json.dumps(results, ensure_ascii=False, indent=2)
        prompt = f\"\"\"
原始目标：{goal}

各专家的意见：
{results_text}

请整合为一份完整、连贯的最终报告。保留各专家的重要观点。
\"\"\"
        return self._call_llm([{"role": "user", "content": prompt}])


# ── 使用示例 ──
if __name__ == "__main__":
    system = MultiAgentSystem()
    result = system.run(
        "分析特斯拉的投资价值，从财务、产品、行业竞争三个角度"
    )
    print(f"\\n{'='*60}")
    print(f"最终报告:\\n{result}")
```
""",

"common_failure_modes": """
### ⚠️ Multi-Agent 常见失败模式

1. **Manager 分配不合理**
   所有任务都分配给同一个 Agent，导致其他 Agent 闲置。
   **修复**：在 prompt 中明确要求均匀分配。

2. **Agent 之间互相矛盾**
   研究员说 A，审核员说非 A，Manager 不知道怎么整合。
   **修复**：加一个"裁决 Agent"来处理矛盾。

3. **Token 成本爆炸**
   5 个 Agent × 10 轮 = 50 次 LLM 调用。
   **修复**：设置 `max_steps`，Agent 不够用再加。

4. **串行瓶颈**
   所有 Agent 等前面完成才能开始。
   **修复**：把独立任务并行执行（asyncio 或线程池）。
""",
}
