"""Generate references/tool_catalog.md from the live mcp_server.py registry.

Keeps the shipped tool docs byte-for-byte consistent with what the server
registers, so the docs gate can compare name sets instead of trusting prose.

用法：python scripts/gen_tool_catalog.py
"""
import ast
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent
src = (ROOT / "mcp_server.py").read_text(encoding="utf-8")
tree = ast.parse(src)

docs = {}
for node in ast.walk(tree):
    if isinstance(node, ast.FunctionDef):
        d = ast.get_docstring(node) or ""
        docs[node.name] = next((ln.strip() for ln in d.splitlines() if ln.strip()), "")

rows = []
for node in ast.walk(tree):
    if not isinstance(node, ast.Call):
        continue
    f = node.func
    if not (isinstance(f, ast.Attribute) and f.attr == "add_tool"):
        continue
    target = node.args[0].id if node.args and isinstance(node.args[0], ast.Name) else ""
    name = ""
    for kw in node.keywords:
        if kw.arg == "name" and isinstance(kw.value, ast.Constant):
            name = kw.value.value
    rows.append((node.lineno, name, target))
rows.sort()
registry = {name: target for _, name, target in rows}

GROUPS = [
    ("持仓导入与导出", [
        "import_holdings_screenshot", "import_holdings_docx", "import_holdings_pdf",
        "import_holdings_url", "auto_import_file", "export_holdings_excel",
        "export_holdings_csv"]),
    ("客户管理与对话", [
        "list_clients", "get_client_holdings", "get_import_history",
        "chat_with_client", "assess_client_profile",
        "get_client_communication_guide", "parse_voice_intent"]),
    ("基金/经理查询与评级", [
        "query_fund", "query_manager", "get_advisor_report", "compare_managers",
        "get_fund_multi_source", "get_fund_ratings", "get_macro_real"]),
    ("趋势预测", ["predict_fund_trend", "predict_portfolio_trend"]),
    ("配置与投后追踪", [
        "build_allocation_plan", "build_style_portfolio", "score_risk_profile",
        "run_portfolio_healthcheck", "get_attribution_analysis",
        "get_portfolio_metrics", "track_portfolio_returns", "get_rebalance_advice",
        "plan_dca_investment", "estimate_rebalance_cost"]),
    ("组合优化与透视", [
        "optimize_portfolio_weights", "build_rebalance_plan", "portfolio_xray",
        "analyze_saved_portfolio", "get_market_pulse"]),
    ("量化回测/因子/情景", [
        "run_backtest", "stress_test_portfolio", "analyze_factor_exposures",
        "simulate_scenario"]),
    ("季度持仓环比（v12.2）", [
        "get_quarterly_review", "get_cross_fund_moves", "get_portfolio_drift",
        "get_manager_change_activity"]),
    ("产品业绩筛选/排行（v12.3）", [
        "screen_funds", "rank_funds", "compare_funds", "get_fund_performance"]),
    ("经理对话与跟仓", [
        "chat_with_manager", "get_manager_persona", "get_manager_news",
        "compare_holdings_change", "build_mirror_portfolio",
        "track_mirror_portfolio", "get_follow_signals"]),
    ("投资目标跟踪", ["get_goal_progress_report"]),
    ("报告生成", [
        "generate_custom_report", "generate_batch_reports", "generate_review_report"]),
    ("知识库互联（v11.0）", [
        "kb_add_target", "kb_list_targets", "kb_remove_target", "kb_sync",
        "kb_read_fund", "kb_read_portfolio", "kb_search",
        "import_portfolio_from_kb"]),
    ("目标产品池与组合录入（v11.0）", [
        "manage_watchlist", "get_watchlist", "manage_portfolio"]),
    ("外部 MCP 数据接入（v12.0）", [
        "mcp_source_add", "mcp_source_list", "mcp_source_remove",
        "mcp_source_connect", "mcp_query", "mcp_fetch_fund_nav",
        "get_mcp_data_health"]),
    ("统一投顾分析编排（v12.7）", [
        "analyze_fund_profile", "analyze_portfolio_metrics", "build_smart_allocation",
        "get_smart_advice", "run_full_advisory_tool"]),
    ("自进化学习", ["log_advice", "get_learning_report"]),
]

listed = [n for _, names in GROUPS for n in names]
missing = sorted(set(registry) - set(listed))
extra = sorted(set(listed) - set(registry))
dup = sorted({n for n in listed if listed.count(n) > 1})
if missing or extra or dup:
    print(f"[FAIL] missing={missing} extra={extra} dup={dup}")
    sys.exit(1)

TOOL_COUNT = None
for node in ast.walk(tree):
    if isinstance(node, ast.Assign):
        for t in node.targets:
            if isinstance(t, ast.Name) and t.id == "TOOL_COUNT":
                TOOL_COUNT = node.value.value
assert TOOL_COUNT == len(registry), f"TOOL_COUNT={TOOL_COUNT} 注册数={len(registry)}"

out = [
    "# MCP 工具目录",
    "",
    f"> 共 **{TOOL_COUNT}** 个工具，由 `mcp_server.py` 的 `server.add_tool(...)` 注册。",
    "> 启动：`python -m fund_advisor mcp`（需 `pip install mcp`）。",
    "> 本文列出名称与用途首行；参数与返回结构以 `tools/list` 的 JSON Schema 为准。",
    "> 表内容由 `scripts/gen_tool_catalog.py` 从注册代码生成，勿手工增删行。",
    "",
]
for title, names in GROUPS:
    out.append(f"## {title}（{len(names)}）")
    out.append("")
    out.append("| 工具 | 用途 |")
    out.append("|---|---|")
    for n in names:
        doc = (docs.get(registry[n]) or "").replace("|", "／")
        out.append(f"| `{n}` | {doc} |")
    out.append("")
out.append(f"合计 {TOOL_COUNT} 个工具，与 `mcp_server.TOOL_COUNT` 一致。")
out.append("")

target = ROOT / "references" / "tool_catalog.md"
target.write_text("\n".join(out), encoding="utf-8")
print(f"[OK] references/tool_catalog.md 写出 {TOOL_COUNT} 工具 / {len(target.read_text(encoding='utf-8'))} 字符")


# LOGGING_AND_COMMENTS_DECISIONS
# - 只 print 结果行与 [FAIL] 原因，不留 logger：构建期一次性脚本，输出即报告。
# - 注释仅保留"为什么"：三处断言（分组漏项 / TOOL_COUNT 对账 / 文档由代码生成）
#   是本脚本存在的理由，删掉会让后来人以为可以手改 tool_catalog.md。
