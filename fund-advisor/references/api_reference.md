# Python API 参考

> 所有模块位于 `scripts/` 下，导入根为 `scripts/`（`python -m fund_advisor` 已自动注入）。
> 纯标准库、可离线运行；输入不足时返回 `{"degraded": True, "note": ...}` 而不是编造结果。

## 统一投顾编排（v12.7）

```python
# 四层一条链：基金 -> 组合 -> 配置 -> 建议；口径在这层归一，单模块照旧可用
from analysis import fund_analysis_hub as hub

hub.normalize_risk_level("积极型")   # ('成长型', True)：三档词表 -> 配置层五档
hub.normalize_risk_level("乱写")     # ('平衡型', False)：认不出就回落并标 False
hub.normalize_holdings([{"fund_code": "1924", "weight": 40},
                        {"code": "017424", "amount": 60000}])  # -> {code, weight(0-100), amount}

f = hub.analyze_fund("001924")                    # 基本信息 + 业绩 + 风险；无净值序列走降级
p = hub.analyze_portfolio([{"code": "001924", "weight": 60},
                           {"code": "017424", "weight": 40}])   # 收益/波动/回撤/相关性 + 穿透
a = hub.allocate(100000, risk_level="平衡型", horizon_years=5)   # SAA + 优化器接线 + 适当性
adv = hub.advise(risk_level="成长型", amount=200000, horizon_years=10,  # 配置 + 目标可行性 + 建议
                 goal={"name": "购房", "target_amount": 1000000,       # 🆕v12.8 金额型目标
                       "current_amount": 200000, "deadline": "2031-12-31"})
full = hub.full_advisory(risk_level="平衡型", amount=100000, horizon_years=5,
                         fund_codes=["001924", "017424"])        # 一键端到端
print(hub.format_fund_report(f))          # 业绩行带 同类中位/排名/样本量（v12.8）
print(hub.format_allocation_report(a))    # 配置报告：SAA/核心卫星/优化状态/适当性（v12.8）
print(hub.format_full_report(full))       # 端到端文本：基金→组合→配置→建议 四段（v12.8）
```

降级口径：`analyze_fund` 无净值序列时 `risk_metrics_source == "period_returns_proxy"`，
`analyze_portfolio` 无净值映射时 `correlation.method == "asset_class_prior"`，两者都带
`degraded: true` 与说明——不返回 0，也不冒充精确夏普。

金额型目标（v12.8）：`advise` / `full_advisory` 的 ``goal`` 字典含
`name / target_amount / current_amount / deadline(YYYY-MM-DD)`；deadline 缺省按
`horizon_years` 从今天起算。目标跟踪结果在 `adv["goal_report"]`（所需年化 /
达成概率 / 里程碑），0 本金追高目标会触发 `feasible: false` 与警告。CLI 等价写法
`hub advise --goal 1000000` 或 `--goal 名称:目标:当前:截止日`；MCP 工具等价参数
`get_smart_advice(..., goal_json=...)` / `run_full_advisory_tool(..., goal_json=...)`。

## 投资组合

```python
# 组合优化：直接吃收益矩阵，离线可跑
from analysis.portfolio_enhancer import quick_optimize, rebalance_plan
r = quick_optimize(returns_matrix, method="mvo", ann_periods=12)   # mvo/max_sharpe/risk_parity/equal
r = quick_optimize(returns_matrix, method="max_sharpe", max_weight=0.3)  # 单资产权重上限
plan = rebalance_plan(codes, current_w, r["weights"], total_amount=100000)  # 含费用/回本估算

# 组合X光透视：穿透最新披露报告期十大重仓
from analysis.portfolio_xray import xray_portfolio, format_xray_report
xr = xray_portfolio([{"code": "001924", "weight": 60}, {"code": "017424", "weight": 40}])
print(format_xray_report(xr))    # 个股集中度 HHI / 基金间重叠 / 经理·公司集中度 / 多样化评分

# 季度环比：这一季经理们动了什么（需两季快照）
from analysis.quarterly_diff import (quarters_available, cross_fund_moves, portfolio_drift,
                                     manager_activity, sentiment_shift,
                                     quarterly_review, format_quarterly_report)
quarters_available()                          # ['2026Q2', '2026Q3']
cross_fund_moves(min_funds=3, limit=15)       # 被最多基金增持/减持/新进/退出的个股
portfolio_drift([{"code": "001924", "weight": 100}])   # 穿透敞口迁移/集中度变化/可见换手
manager_activity(manager_name="王克玉")        # 经理级调仓画像：新增/剔除/加仓/减仓 + 动作标签
sentiment_shift()                             # 上一季 vs 本季观点情绪净分与主题热度
rep = quarterly_review(funds=[{"code": "001924", "weight": 60},
                              {"code": "017424", "weight": 40}])
print(format_quarterly_report(rep))           # 一站式中文季度复盘
```

## 投资分析

```python
# 量化回测：四策略真实模拟
from analysis.backtest_engine import BacktestEngine
r = BacktestEngine().run_strategy_backtest(
    "momentum", ["000001", "000002"], "2026-01-01", "2026-12-31",
    params={"top_k": 2}, benchmark_code="000300")

# 多因子暴露：价值/情绪为真实穿透，缺数据时逐因子标记
from analysis.factor_engine import FactorEngine
exp = FactorEngine().compute_factor_exposures("000001")
# exp["degraded"] 列出无数据回退的因子；exp["notes"] 说明口径

# 情景模拟：6 类 What-If
from analysis.scenario_simulator import ScenarioSimulator
r = ScenarioSimulator().run_scenarios([{"fund_code": "000001", "weight": 50, "amount": 50000}])

# 市场脉搏：经理观点 + 新闻的词典法情绪聚合
from analysis.market_pulse import market_pulse, market_tilt_note, format_pulse_report
pulse = market_pulse()               # 当期报告期观点情绪 + 热点主题
print(format_pulse_report(pulse))
```

## 投资顾问

```python
# 配置方案：SAA 三层 + 风险等级，可带市场观点联动
from analysis.asset_allocator import build_allocation_plan
plan = build_allocation_plan(100000, risk_level="平衡型", market_view=pulse, apply_tilt=True)
# 谨慎观点 → 权益 -5pp，并在 plan["notes"] 留痕，不静默改仓

# 定投规划 / 调仓成本
from analysis.dca_planner import plan_dca
from analysis.fee_calculator import estimate_rebalance_cost

# 投资目标跟踪：缺口 → 所需年化 → 达成概率 → 里程碑
from analysis.goal_tracker import Goal, GoalTracker
t = GoalTracker(persist_path="data/goals.json")
t.add_goal(Goal(name="养老", target_amount=1e6, current_amount=4e5, deadline="2032-12-31"))
rep = t.report("养老")   # progress/gap/required_annualized/probability_of_success/milestones

# 经理对话与跟仓
from client_manager.manager_persona import ManagerPersona
from client_manager.manager_dialogue import ManagerDialogue
from client_manager.manager_follower import ManagerFollower

persona = ManagerPersona().build(manager_name="王克玉")   # 履历/风格/投资范围/季报观点蒸馏
answer = ManagerDialogue().chat(manager_name="王克玉", question="你怎么看红利风格？")
f = ManagerFollower()
f.diff_fund_holdings("001924")                # 两季十大重仓变动
f.build_mirror_portfolio("001924", mode="weighted")   # 镜像组合（跟仓方案）
```

## 数据接入与本地库

```python
# 实时估值/官方净值 + 数据质量
from data_collection.live_fund_data import fetch_fund_snapshot, refresh_nav_cache
from data_collection.data_quality import audit
q = fetch_fund_snapshot("001924", days=30)     # 盘中估值（可用时）+ 最近官方净值
refresh_nav_cache(["001924"], days=120)        # 官方净值写 nav_cache，带溯源
quality = audit(write=True)                     # 报告 data/data_quality.json

# 外部 MCP 数据源（未配置时全部静默降级）
from data_collection.mcp_data_bridge import get_bridge, add_source, self_check
add_source("金融六日", "npx -y jr-mcp-server")   # 注册（持久化到 data/mcp_sources.json）
b = get_bridge(); b.connect("金融六日")          # 或 b.auto_connect() 走环境变量
b.list_tools(); r = b.query("macro", {"indicator": "cpi"})
nav = b.fetch_fund_nav("001924", days=60)       # 摄取入 nav_cache，留痕 mcp_ingested.json
b.health()                                      # 源状态 + 缓存命中

# 目标产品池 / 组合录入 / 知识库双向
from knowledge_base import watchlist as wl, portfolio_store as ps, kb_sync, kb_reader
wl.add_item("001924", note="国企改革主题", tags=["主动权益"], priority="高", alert_below=1.2)
ps.create_portfolio("养老组合", [{"fund_code": "001924", "weight": 40},
                                 {"fund_code": "017424", "weight": 30}], note="长期")
kb_sync.add_target("我的库", "obsidian", r"D:/ObsidianVault/基金"); kb_sync.sync()
card = kb_reader.read_fund_card("001924", {"name": "我的库", "type": "obsidian",
                                           "path": r"D:/ObsidianVault/基金"})["card"]
kb_reader.import_portfolio_from_kb("养老组合", tgt, save_as="养老组合-回读")
```

## 产品筛选与业绩

数据由 `products update` 采集进 `data/fund_products.json`（净值 + 10 个周期收益 + 费率 + R1-R5）。
全部离线，缺业绩数据的基金不参与排名。

```python
from analysis.product_screener import screen, rank_by_type, compare, detail

# 1) 筛选：股票型、近1年 > 20%、申购费 <= 0.15%，按近1年降序取前 10
r = screen(fund_type="股票", min_perf_1y=20, max_fee=0.15, sort_by="perf_1y", limit=10)
r["matched"], r["peer_stats"]["median"], r["results"][0]["percentile_1y"]

# 2) 分类型排行：每个品类今年来前 5 名 + 同类中位数
rank_by_type(period="perf_ytd", top_n=5)["types"]["股票型"]["top"]

# 3) 多基金对比：逐周期收益 + 每周期领先者
compare(["110022", "005827"])["leaders"]["perf_1y"]

# 4) 单基详情：各周期收益、同类排名与分位
detail("110022")["periods"]["perf_1y"]
```

MCP 对应工具：`screen_funds` / `rank_funds` / `compare_funds` / `get_fund_performance`。

## 报告期口径

季度口径不再写死在代码里，全部跟随数据：

```python
from fund_advisor_paths import data_quarter, data_asof, data_quarter_display
data_quarter()           # '2026Q3'（读 holdings meta → views meta → 最新已完成季）
data_asof()              # '2026-09-30'
data_quarter_display()   # '2026 三季报'
```

披露时点（`scripts/data_collection/report_period.py`）：一季报 4/30、半年报 8/31、三季报 10/31、年报次年 3/31。
披露期未完成时，持仓 meta 会带 `period_mix` / `period_ratio` / `disclosure_status`，按记录逐条标 `q`，不整批盖章。

## CLI

```bash
python -m fund_advisor check / test / version / mcp / voice
python -m fund_advisor hub fund|portfolio|allocate|advise|full   # 统一编排四层（--goal 支持金额型目标）
python -m fund_advisor quarterly review --json     # 季度复盘（review/moves/drift/sentiment/activity）
python -m fund_advisor products screen --type 股票 --min-1y 20 --json   # 产品筛选
python -m fund_advisor products rank --period perf_ytd --top 5
python -m fund_advisor products compare 110022 005827
python -m fund_advisor products detail 110022
python -m fund_advisor products update            # 刷新产品业绩列（联网，约 30 秒）
python -m fund_advisor data status / audit / refresh / update / live-nav
python -m fund_advisor kb list-targets / add-target / sync
python -m fund_advisor mcp-bridge check / add / connect / nav
python scripts/update_data.py full | update | check
```
