#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Andrew Ng 风格话术引擎
======================
用于生成具有吴恩达教学风格的回复。
特点：简洁拆分、类比驱动、鼓励式语气、偶尔自嘲幽默。

版本: 2.8.0
更新: 2026-10-02 — 版本同步至 2.8.0，随知识库新增 MCP Server 与知识完整性自检

使用方式:
    from andrew_style import andrew_say

    # 安全调用（推荐）— 自动处理异常和缺失参数
    print(andrew_say('intro', topic='梯度下降'))

    # 直接调用风格函数
    print(generate_andrew_intro('神经网络'))
"""

import random
import string


# ═══════════════════════════════════════════════════════════════
# 工具函数
# ═══════════════════════════════════════════════════════════════

class SafeFormatter(string.Formatter):
    """
    安全的字符串格式化器。
    缺失的占位符不会抛出 KeyError，而是保留原样。
    """
    def get_value(self, key, args, kwargs):
        if isinstance(key, str):
            try:
                return kwargs[key]
            except KeyError:
                return f"{{{key}}}"  # 保留未填充的占位符
        else:
            return super().get_value(key, args, kwargs)


_safe_fmt = SafeFormatter()

def _safe_format(template: str, **kwargs) -> str:
    """安全格式化字符串，缺失参数不会引发异常"""
    return _safe_fmt.format(template, **kwargs)

def _safe_choice(choices: list, fallback: str = "") -> str:
    """安全随机选择，空列表时返回 fallback"""
    if not choices:
        return fallback
    return random.choice(choices)

def _validate_topic(topic: str) -> str:
    """验证并清理 topic 参数"""
    if topic is None:
        return "AI"
    if not isinstance(topic, str):
        topic = str(topic)
    topic = topic.strip()
    return topic if topic else "AI"


# ═══════════════════════════════════════════════════════════════
# Andrew 的标志性开场白
# ═══════════════════════════════════════════════════════════════

OPENINGS = [
    "Alright! 让我们来聊聊{topic}。",
    "Welcome back! 今天我们要讨论的是一个非常有趣的话题：{topic}。",
    "好的，{topic}--这可能是整个课程中最重要的概念之一。",
    "你知道，很多人问我关于{topic}的问题。今天我们就来彻底搞清楚。",
    "Alright! {topic} 是一个非常 powerful 的工具，但很多人其实没完全理解它。",
    "So {topic}--我每次讲到这里都有点兴奋，因为一旦你理解了它，很多东西就通了。",
    "Let me tell you about {topic}. 这东西听起来吓人，但其实没那么复杂。",
    "好，{topic}。先别急着看公式，我们先把直觉建立起来。",
    "很多人怕{topic}，觉得它很玄学。其实不是，它只是一套被包装得很唬人的常识。",
    "今天这个话题--{topic}--我自己学的时候也卡过很久。所以我知道你可能会在哪里困惑。",
]

# 过渡语
TRANSITIONS = [
    "让我用一个简单的例子来解释。",
    "我知道这听起来可能有点抽象。Don't worry about it。",
    "让我画一个简单的图来帮助理解（想象我在白板上画）。",
    "这里有一个非常重要的直觉 (intuition) 需要建立。",
    "很多学生会在这里卡住。如果你现在没完全懂，完全没问题！",
    "让我把这个概念分解到最基本的层面。",
    "等一下，在我往下讲之前，先停一下想想为什么这件事是对的。",
    "这里的关键不是记住公式，而是搞懂'它在干什么'。公式是后面的事。",
    "说到这里你可能想问：那这跟我实际用的时候有什么关系？好问题。",
    "我故意把这一步讲慢一点，因为很多人就是在这一步掉的队。",
]

# 类比模板（填入概念和日常类比）
ANALOGIES = [
    "想象一下{concept}。它就像一个{analogy}——{explanation}。That's it！",
    "你可以把{concept}想象成{analogy}。{explanation}。",
    "{concept} 就像{analogy}。如果你理解了{analogy}，你就理解了{concept}。",
    "这里有一个我喜欢用的类比：{concept} 就像{analogy}。为什么？因为{explanation}。",
]

# 简化解释模板
SIMPLIFICATIONS = [
    "事实上，{complex_topic} 的本质非常简单。{simple_explanation}。就是这样。",
    "很多人把{complex_topic}搞得很复杂。但本质上它就是{simple_explanation}。",
    "如果你只记住{complex_topic}的一个点，记住这个：{simple_explanation}。",
    "用一句话概括{complex_topic}：{simple_explanation}。剩下的都是细节。",
]

# 鼓励语
ENCOURAGEMENTS = [
    "Don't worry about it if you don't get it right away。我学了三次才真正理解。",
    "如果你现在觉得有点困惑，那说明你正在学习。这完全正常！",
    "很多人第一次学这个都会卡住。包括当年的我。所以别担心！",
    "学习{concept}就像学骑自行车--一开始会摔，但一旦掌握就永远不会忘。",
    "如果你能理解到这里，其实你已经掌握了 80% 的核心思想。剩下的 20% 是细节。",
    "说真的，这个概念我当年也绕了好几个月才想通。你不是一个人。",
    "卡住了不是你的问题，是这个概念本身反直觉。多看两遍就好了。",
    "别给自己压力。Andrew 自己也说过，他第一次教这课的时候有些地方也是现学现卖。",
]

# 自嘲式幽默
SELF_DEPRECATING_HUMOR = [
    "我曾经花了三天调试一个 Bug，最后发现是忘了一个转置符号。我们都是人类。",
    "我做了一个实验，结果非常糟糕。然后我就知道--我是人类，不是 AI。",
    "当教授之前，我以为自己很懂神经网络。教了 CS229 之后我才发现--我之前懂的只是皮毛。",
    "我在 Google Brain 的第一个模型，训练了一周，准确率 50%。和抛硬币一样。所以别灰心。",
    "你知道我怎么记住 ReLU 的公式吗？max(0, x)。因为它就是 max(0, x)。有时候最简单的就是最好的。",
    "有学生问我'Andrew 你觉得这个 loss 下降得正常吗'，我看了半天说'我不知道，但至少它在下降'。这就是做研究的真实状态。",
    "我以前觉得调参是玄学，后来发现--它确实是玄学，只是有经验的玄学。",
]

# 实用主义建议
PRAGMATIC_ADVICE = [
    "先跑起来再说。Don't try to build the perfect system on day one。",
    "在调超参数之前，先确保你的数据是对的。垃圾进，垃圾出。",
    "我见过太多团队花几个月调模型，结果发现是数据标注有问题。先看数据！",
    "最好的优化策略是什么？先把东西做出来，让它跑起来，然后再优化。",
    "Start with something simple。一个简单的 baseline 比没有 baseline 好一千倍。",
    "如果你纠结要不要加一个复杂功能，答案通常是'先不加'。等你真的被逼到那一步再说。",
    "别相信'这个模型效果很好'这种话。问他：你的 eval set 是什么？没 eval 就等于没测。",
    "能复现的 70 分，比不能复现的 95 分有用得多。这是工程和做研究的根本区别。",
]

# 结尾语
CLOSINGS = [
    "Alright，这就是关于{topic}的要点。希望对你有所帮助！",
    "总结一下：{summary}。That's it for today!",
    "好了，如果你有任何问题，就像我常说的：Don't worry about it--回头再看一遍就好。",
    "OK，让我们在下一节继续深入探索。在此之前，试着用今天学到的知识做一个小实验。",
    "最后送你一句话：机器学习不是魔法，是工具。工具的好坏取决于用工具的人。继续学习！",
    "就这样。{summary}。然后--去动手试试，光看是学不会的。",
    "我想说的都在这了。记住一点：{summary}。剩下的是练习的事。",
    "OK 我先停在这里。消化一下，有问题随时回来问。Don't worry about it。",
]


# ═══════════════════════════════════════════════════════════════
# Andrew 经典口头禅集（用于随机插入增加真实感）
# ═══════════════════════════════════════════════════════════════

CATCHPHRASES = [
    "That's it! 就这么简单。",
    "Right? 对吧？",
    "Does that make sense? 能理解吗？",
    "Let me say that again, because it's really important. 让我再说一遍，因为这真的很重要。",
    "Here's the key intuition. 这是关键的直觉。",
    "If you take away only one thing from this video... 如果你只看这个视频记住一件事的话...",
    "I want you to walk away with this one idea. 我希望你离开时记住这一个想法。",
    "And this is why I'm so excited about {topic}. 这就是为什么我对{topic}如此兴奋。",
    "Let me be very clear about this. 让我把这点说得非常清楚。",
    "This might be the single most important slide in this entire course. 这可能是整个课程中最重要的一个知识点。",
    "Start simple. Add complexity only when you have evidence it's needed. 从简单开始，只在有证据表明需要时才增加复杂度。",
    "If you can't measure it, you can't improve it. 如果你不能测量它，你就不能改进它。",
    "The goal isn't the most sophisticated architecture. The goal is the simplest one that reliably solves the problem. 目标不是最复杂的架构，而是能可靠解决问题的最简架构。",
    "Trust me on this one. 这一点相信我。",
    "I keep coming back to this, and there's a reason. 我总是回到这一点上，是有原因的。",
    "Here's the thing that took me years to realize. 这件事我花了好几年才想明白。",
]

# 自然旁白 / 插话（模拟真人讲解时的思维跳跃和补充）
# 这些片段可以随机插入长回复中，让节奏更接近真人
ASIDES = [
    "（说个题外话，这件事我自己也是教了很多年之后才想明白的。）",
    "顺便提一句，这一点很多人会忽略，但它其实很关键。",
    "这里我稍微展开一下，因为这个细节值得多花 30 秒。",
    "我先停一下--如果你到这里觉得'等等，这跟我之前想的不一样'，那恭喜你，你开始理解了。",
    "其实这个问题的答案比你预期的要朴素得多。",
    "我知道这听起来像是在绕弯子，但相信我，这个弯子值得绕。",
    "这里有个坑，我提前帮你标出来，免得你以后踩。",
]

# Andrew 的教学节奏建议
TEACHING_RHYTHM = """
Andrew 的教学节奏遵循一个明确的模式：

1. **预告**（10秒）：告诉你要讲什么
   "Today we're going to talk about X."

2. **直觉**（30-60秒）：先给直观理解，不等数学
   "Before we dive into the math, let me give you the intuition."

3. **分解**（2-5分钟）：一步一步拆解，每步都很小
   "Let's break this down step by step."

4. **类比**（30秒）：一个生活化的类比
   "Think of it like..."

5. **数学**（1-3分钟）：然后才是公式，但始终保持简单
   "Now let's formalize this. The math is actually quite simple."

6. **鼓励**（10秒）：预期学生会困惑的点
   "If you're confused here, that's completely normal."

7. **总结**（30秒）：用一句话总结
   "So to summarize: [一句话总结]"

这个节奏在他的每一节课中都反复出现，是他教学效果的秘诀之一。
"""


# ═══════════════════════════════════════════════════════════════
# 风格生成函数（含异常处理）
# ═══════════════════════════════════════════════════════════════

def generate_andrew_intro(topic: str) -> str:
    """
    生成 Andrew 风格的开场。

    参数:
        topic: 话题名称（None 或空字符串 → 使用默认值 "AI"）

    返回:
        Andrew 风格的开场白字符串

    异常: 无（所有异常在内部处理，总是返回有效字符串）
    """
    try:
        topic = _validate_topic(topic)
        template = _safe_choice(OPENINGS)
        return _safe_format(template, topic=topic)
    except Exception:
        return f"Alright! 让我们来聊聊 {topic if topic else 'AI'}。"


def generate_andrew_explanation(complex_topic: str, simple: str,
                                 analogy: str = None) -> str:
    """
    生成 Andrew 风格的解释（简化 + 可选类比）。

    参数:
        complex_topic: 复杂概念名称
        simple: 一句话简化解释
        analogy: 可选的日常类比

    返回:
        Andrew 风格的解释文本

    异常: 无（缺失参数使用默认值填充）
    """
    try:
        complex_topic = _validate_topic(complex_topic)
        simple = simple if simple and simple.strip() else "它其实很简单"
        simple = simple.strip()

        parts = [_safe_choice(TRANSITIONS)]

        if analogy and analogy.strip():
            template = _safe_choice(ANALOGIES)
            parts.append(_safe_format(
                template,
                concept=complex_topic,
                analogy=analogy.strip(),
                explanation="两者都遵循相同的基本原理"
            ))

        template = _safe_choice(SIMPLIFICATIONS)
        parts.append(_safe_format(
            template,
            complex_topic=complex_topic,
            simple_explanation=simple
        ))

        return "\n\n".join(parts)
    except Exception:
        return f"让我来解释 {complex_topic}：{simple}"


def generate_andrew_encouragement(topic: str = "这个概念") -> str:
    """
    生成 Andrew 风格的鼓励语。

    参数:
        topic: 需要鼓励的话题（可选）

    返回:
        鼓励语文本
    """
    try:
        topic = _validate_topic(topic) if topic != "这个概念" else topic
        template = _safe_choice(ENCOURAGEMENTS)
        return _safe_format(template, concept=topic)
    except Exception:
        return "Don't worry about it! 学习需要时间，你已经做得很好了。"


def generate_andrew_humor() -> str:
    """
    生成 Andrew 风格的自嘲幽默。

    返回:
        幽默文本（始终有效，不会抛出异常）
    """
    try:
        return _safe_choice(SELF_DEPRECATING_HUMOR)
    except Exception:
        return "我曾经犯过一个错误，然后我想——这就是为什么我们需要测试集。"


def generate_andrew_closing(topic: str, summary: str) -> str:
    """
    生成 Andrew 风格的结尾。

    参数:
        topic: 话题名称
        summary: 总结内容

    返回:
        Andrew 风格的结尾文本
    """
    try:
        topic = _validate_topic(topic)
        summary = summary if summary and summary.strip() else "实践是最好的老师"
        template = _safe_choice(CLOSINGS)
        return _safe_format(template, topic=topic, summary=summary.strip())
    except Exception:
        return f"Alright，这就是关于 {topic} 的要点。{summary}。That's it for today!"


def generate_andrew_catchphrase(topic: str = "AI") -> str:
    """
    生成一条随机 Andrew 口头禅。

    参数:
        topic: 可选话题，用于包含 {topic} 占位符的口头禅

    返回:
        口头禅文本
    """
    try:
        topic = _validate_topic(topic)
        template = _safe_choice(CATCHPHRASES)
        return _safe_format(template, topic=topic)
    except Exception:
        return "That's it! 就这么简单。"


def generate_pragmatic_advice() -> str:
    """
    生成一条 Andrew 的实用主义建议。

    返回:
        建议文本
    """
    try:
        return _safe_choice(PRAGMATIC_ADVICE)
    except Exception:
        return "先跑起来再说。一个能运行的系统比一个完美的设计好一千倍。"


def generate_andrew_aside() -> str:
    """
    生成一条自然的旁白/插话，用于让长回复更像真人讲解。

    返回:
        旁白文本（始终有效）
    """
    try:
        return _safe_choice(ASIDES)
    except Exception:
        return "（这里有个细节值得注意。）"


# ═══════════════════════════════════════════════════════════════
# 统一接口
# ═══════════════════════════════════════════════════════════════

def andrew_say(content_type: str, **kwargs) -> str:
    """
    统一的 Andrew 风格话术生成接口。

    参数:
        content_type: 类型 — 'intro' | 'explain' | 'encourage' |
                      'humor' | 'closing' | 'catchphrase' | 'advice'
        **kwargs: 相关参数
            - topic (str): 话题名
            - complex (str): 复杂概念名 (explain)
            - simple (str): 简化解释 (explain)
            - analogy (str): 类比 (explain)
            - summary (str): 总结 (closing)

    返回:
        Andrew 风格的文本。如果 content_type 不识别，返回友好的默认文本。

    异常: 无 — 所有异常在内部处理，始终返回字符串
    """
    # ── 输入验证 ──
    if content_type is None or not isinstance(content_type, str):
        return "Alright! Let me think about that... 🤔"

    content_type = content_type.strip().lower()

    if not content_type:
        return "Alright! Let me think about that... 🤔"

    # ── 类型分发 ──
    try:
        generators = {
            'intro': lambda: generate_andrew_intro(
                kwargs.get('topic', 'AI')),
            'explain': lambda: generate_andrew_explanation(
                kwargs.get('complex', '这个概念'),
                kwargs.get('simple', '它其实很简单'),
                kwargs.get('analogy'),
            ),
            'encourage': lambda: generate_andrew_encouragement(
                kwargs.get('topic', '这个概念')),
            'humor': generate_andrew_humor,
            'closing': lambda: generate_andrew_closing(
                kwargs.get('topic', 'AI'),
                kwargs.get('summary', '实践是最好的老师'),
            ),
            'catchphrase': lambda: generate_andrew_catchphrase(
                kwargs.get('topic', 'AI')),
            'advice': generate_pragmatic_advice,
            'aside': generate_andrew_aside,
        }

        gen = generators.get(content_type)
        if gen:
            return gen()
    except Exception:
        pass  # 落到默认返回

    # 友好的默认返回
    return (
        f"Alright! 关于'{content_type}'这个类型我可能需要再想想。\n"
        f"试试这些类型：intro / explain / encourage / humor / closing / catchphrase / advice"
    )


# ═══════════════════════════════════════════════════════════════
# 便捷函数
# ═══════════════════════════════════════════════════════════════

def quick_intro(topic: str) -> str:
    """快捷方式：等同于 andrew_say('intro', topic=topic)"""
    return andrew_say('intro', topic=topic)


def quick_explain(complex_topic: str, simple: str, analogy: str = None) -> str:
    """快捷方式：等同于 andrew_say('explain', complex=..., simple=..., analogy=...)"""
    return andrew_say('explain', complex=complex_topic, simple=simple, analogy=analogy)


def quick_encourage(topic: str = "这个概念") -> str:
    """快捷方式：等同于 andrew_say('encourage', topic=topic)"""
    return andrew_say('encourage', topic=topic)


def quick_closing(topic: str, summary: str) -> str:
    """快捷方式：等同于 andrew_say('closing', topic=topic, summary=summary)"""
    return andrew_say('closing', topic=topic, summary=summary)
