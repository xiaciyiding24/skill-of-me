# -*- coding: utf-8 -*-
"""知识库匹配器与响应健壮性测试。核心断言：任何输入都返回非空、可解析的回复，
且缺失知识键时优雅降级到总览而非暴露错误分支（v2.8.0 加固点）。"""
import knowledge


# 覆盖主要匹配分支的查询
BRANCH_QUERIES = [
    "吴恩达怎么解释梯度下降？",
    "机器学习基础",
    "深度学习 CNN Transformer",
    "Agent 四种设计模式",
    "Reflection 反思模式",
    "Data-Centric AI 数据质量",
    "转行做 AI 职业建议",
    "技能地图 skills map",
    "项目阶段论 0到1",
    "谁该为不负责任的 AI 负责",
    "AI 网络安全 ExploitBench",
    "更多 Agent 需要更多算力",
    "形式化验证 vs 不可验证判断",
    "四 P 领导力框架 People Projects",
    "万圣节 AI 恐惧特辑",
    "LinkedIn 就业研究 派驻工程师",
    "循环工程 loop engineering",
    "AI tokens are cheap",
    "课程决策哲学 learners first",
    "AI 会抢程序员饭碗吗 jobpocalypse",
    "AI 原生 forward deployed engineer",
    "AI Andrew 语音对话",
    "全栈通才 full-cycle generalist",
    "OpenWorker 桌面 agent",
    "中美 AI 竞争 Berggruen",
    "开放平台 vs 闭源 Claude Fable",
    "DeepLearning.AI Pro 订阅",
    "吴恩达 最近有什么演讲",
    "Agentic AI 课程",
    "提示词工程 prompt engineering",
    "Landing.AI 文档提取",
    "阶段 0 到 4 方法论",
    "Agent 生产化 可靠性 checklist",
    "A2A vLLM SGLang 记忆系统",
    "数据主权 数据孤岛",
    "AI Fund 投资",
    "时间线 经历",
    "吴恩达风格 语录",
    "能力边界",
    "常见问题 FAQ",
    "触发词",
]


def test_branch_queries_all_non_empty():
    for q in BRANCH_QUERIES:
        r = knowledge.get_andrew_response(q)
        assert isinstance(r, str) and r.strip(), f"空回复：{q!r}"


def test_edge_inputs_return_guide_not_crash():
    # 空 / None / 非字符串 / 超长 都要返回非空引导，绝不抛异常
    for bad in ["", "   ", None, 12345, "梯度下降" * 5000]:
        r = knowledge.get_andrew_response(bad)
        assert isinstance(r, str) and r.strip(), f"异常输入未兜底：{bad!r}"


def test_unknown_query_returns_overview():
    r = knowledge.get_andrew_response("今天天气怎么样 abcxyz")
    # 未命中任何分支 → 总览回复（含主题列表）
    assert "吴恩达" in r or "Andrew" in r


def test_missing_knowledge_key_degrades_to_overview():
    """v2.8.0 加固点：数据键被重命名/删除时，匹配命中该分支应降级到总览，
    而非落入 _fallback_error 的'小问题'分支。"""
    saved = knowledge.ANDREW_NG_2025_2026.pop("loop_engineering_2026")
    try:
        r = knowledge.get_andrew_response("循环工程 loop engineering")
        assert isinstance(r, str) and r.strip()
        assert "小问题" not in r  # 不应暴露错误兜底
    finally:
        knowledge.ANDREW_NG_2025_2026["loop_engineering_2026"] = saved


def test_verify_knowledge_integrity_ok():
    result = knowledge.verify_knowledge_integrity()
    assert result["ok"] is True, f"知识完整性失败：{result}"
    assert not result["missing_keys"]
    assert not result["empty_keys"]
    assert not result["topic_gaps"]


def test_get_all_topics_ids_reachable():
    for t in knowledge.get_all_topics():
        assert knowledge.get_topic(t["id"]), f"topic 取不到内容：{t['id']}"


def test_get_topic_unknown_returns_empty_dict():
    assert knowledge.get_topic("__does_not_exist__") == {}
