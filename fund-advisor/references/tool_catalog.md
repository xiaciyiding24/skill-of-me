# MCP 工具目录

> 共 **86** 个工具，由 `mcp_server.py` 的 `server.add_tool(...)` 注册。
> 启动：`python -m fund_advisor mcp`（需 `pip install mcp`）。
> 本文列出名称与用途首行；参数与返回结构以 `tools/list` 的 JSON Schema 为准。
> 表内容由 `scripts/gen_tool_catalog.py` 从注册代码生成，勿手工增删行。

## 持仓导入与导出（7）

| 工具 | 用途 |
|---|---|
| `import_holdings_screenshot` | 从截图OCR识别基金持仓信息。 |
| `import_holdings_docx` | 从Word文档(.docx)导入基金持仓信息。 |
| `import_holdings_pdf` | 从PDF文档导入基金持仓信息。 |
| `import_holdings_url` | 从浏览器链接抓取基金持仓信息。支持天天基金等平台的公开页面， |
| `auto_import_file` | 智能导入：根据文件扩展名自动选择导入方式。 |
| `export_holdings_excel` | 将客户持仓导出为Excel表格（.xlsx），包含格式化的持仓明细和汇总sheet。 |
| `export_holdings_csv` | 将客户持仓导出为CSV文件，方便导入其他系统或Excel打开。 |

## 客户管理与对话（7）

| 工具 | 用途 |
|---|---|
| `list_clients` | 列出所有已导入持仓的客户及其概览信息。 |
| `get_client_holdings` | 查看指定客户的当前持仓详情，包括每只基金的代码、名称、份额、成本、市值和盈亏。 |
| `get_import_history` | 查看指定客户的历史导入记录。包括每次导入的时间、来源和持仓数量。 |
| `chat_with_client` | 与客户对话（客户经理助手入口）。💬 (v10.0) |
| `assess_client_profile` | 评估客户行为偏差画像（心理+投资风格）。🧠 (v10.0) |
| `get_client_communication_guide` | 获取客户的沟通策略建议。💬 (v10.0) |
| `parse_voice_intent` | 口语指令解析（语音交互入口）。🎙️ (v10.2) |

## 基金/经理查询与评级（7）

| 工具 | 用途 |
|---|---|
| `query_fund` | 查询基金详细信息。根据基金代码返回基金名称、类型、基金经理、公司、最新季报重仓股。 |
| `query_manager` | 查询基金经理档案。返回经理简介、管理规模、代表产品、投资风格和近期观点。 |
| `get_advisor_report` | 生成单只基金的综合投顾报告。🧭 (v7.2) |
| `compare_managers` | 对比多位基金经理。⚖️ (v7.2) |
| `get_fund_multi_source` | 多源基金数据聚合。📊 (v6.0) |
| `get_fund_ratings` | 多源基金评级聚合。⭐ (v6.0) |
| `get_macro_real` | 真实宏观经济数据。🌐 (v6.0 替换原模拟数据) |

## 趋势预测（2）

| 工具 | 用途 |
|---|---|
| `predict_fund_trend` | 预测单个基金未来涨跌趋势。📈 (v7.3) |
| `predict_portfolio_trend` | 预测投资组合整体涨跌趋势。📊 (v7.3) |

## 配置与投后追踪（10）

| 工具 | 用途 |
|---|---|
| `build_allocation_plan` | 一站式资产配置方案。🧭 (v7.0) |
| `build_style_portfolio` | 根据自身风格定制投资组合。🎨 (v6.0) |
| `score_risk_profile` | 风险承受能力问卷评分。📝 (v7.0) |
| `run_portfolio_healthcheck` | 组合健康度检查。🩺 (v7.0) |
| `get_attribution_analysis` | 绩效归因分析。🧮 (v7.0) |
| `get_portfolio_metrics` | 组合业绩指标。📊 (v7.0) |
| `track_portfolio_returns` | 持仓确认后持续跟踪投资收益率。📈 (v6.0) |
| `get_rebalance_advice` | 漂移+信号调仓建议。📐 (v6.0) |
| `plan_dca_investment` | 定投规划器。📆 (v7.1) |
| `estimate_rebalance_cost` | 调仓成本测算器。💰 (v7.1) |

## 组合优化与透视（5）

| 工具 | 用途 |
|---|---|
| `optimize_portfolio_weights` | 组合权重优化（纯离线）。📊 (v10.2, v10.5 增加单资产上限) |
| `build_rebalance_plan` | 生成调仓方案（当前→目标权重）。🔄 (v10.2) |
| `portfolio_xray` | 组合X光透视：穿透十大重仓做集中度诊断。🩻 (v10.5) |
| `analyze_saved_portfolio` | 对本地已录入的组合跑 X 光穿透分析（v11.0，复用 v10.5 引擎，读最新披露报告期重仓）。 |
| `get_market_pulse` | 市场脉搏：经理观点/新闻聚合的市场情绪与热点。📡 (v10.5) |

## 量化回测/因子/情景（4）

| 工具 | 用途 |
|---|---|
| `run_backtest` | Run portfolio backtest. (v8.0) |
| `stress_test_portfolio` | Run portfolio stress test. (v8.0) |
| `analyze_factor_exposures` | Analyze fund factor exposures. (v8.0) |
| `simulate_scenario` | What-If scenario simulation. (v8.0) |

## 季度持仓环比（v12.2）（4）

| 工具 | 用途 |
|---|---|
| `get_quarterly_review` | 季度复盘报告：经理群体加减仓方向 + 组合穿透迁移 + 经理调仓画像 + 观点情绪迁移。📊 (v12.2) |
| `get_cross_fund_moves` | 经理群体环比：跨基金汇总被最多多家增持/减持/新进/退出的个股。🌊 (v12.2) |
| `get_portfolio_drift` | 组合季度迁移：穿透后的个股敞口增减、集中度(HHI)变化、可见换手、基金间重叠变化。🧭 (v12.2) |
| `get_manager_change_activity` | 经理调仓画像：按经理（或指定基金）汇总两季重仓的新增/剔除/加仓/减仓与动作标签。🔍 (v12.2) |

## 产品业绩筛选/排行（v12.3）（4）

| 工具 | 用途 |
|---|---|
| `screen_funds` | 按业绩/费率/风险筛选基金，并给出同类分位对照。(v12.3) |
| `rank_funds` | 分类型业绩排行：每个品类的前 N 名与同类中位数。(v12.3) |
| `compare_funds` | 多只基金逐周期业绩对比，并标出每个周期的领先者。(v12.3) |
| `get_fund_performance` | 单只基金业绩详情：净值、多周期收益、同类排名与分位、费率与风险等级。(v12.3) |

## 经理对话与跟仓（7）

| 工具 | 用途 |
|---|---|
| `chat_with_manager` | 与基金经理「对话」。🗣️ (v10.0) |
| `get_manager_persona` | 生成基金经理「人设卡」。🪪 (v10.0) |
| `get_manager_news` | 查询基金经理近期新闻/采访/公告。📰 (v10.0) |
| `compare_holdings_change` | 对比基金两个季度的十大重仓变动。📉 (v10.0) |
| `build_mirror_portfolio` | 构建基金「镜像组合」（跟仓方案）。🪞 (v10.0) |
| `track_mirror_portfolio` | 跟踪镜像组合表现。📈 (v10.0) |
| `get_follow_signals` | 获取跟仓信号。🚨 (v10.0) |

## 投资目标跟踪（1）

| 工具 | 用途 |
|---|---|
| `get_goal_progress_report` | 投资目标进度体检。🎯 (v10.2) |

## 报告生成（3）

| 工具 | 用途 |
|---|---|
| `generate_custom_report` | 生成定制报告（模块自由组合+模板）。📄 (v10.0) |
| `generate_batch_reports` | 批量生成多个客户的定期报告（客户经理一键出报告）。📚 (v10.0) |
| `generate_review_report` | 生成投后检视报告。📋 (v7.0) |

## 知识库互联（v11.0）（8）

| 工具 | 用途 |
|---|---|
| `kb_add_target` | 添加知识库同步目标（v11.0）。 |
| `kb_list_targets` | 列出全部知识库同步目标（v11.0）。 |
| `kb_remove_target` | 删除知识库同步目标（连同幂等映射）（v11.0）。 |
| `kb_sync` | 把目标产品/投资组合/基金卡片同步到知识库（幂等+失败隔离）（v11.0）。 |
| `kb_read_fund` | 从知识库读回基金卡片（v11.0）。支持 markdown/obsidian/json/csv/sqlite/ima/yuque/siyuan。 |
| `kb_read_portfolio` | 从知识库读回投资组合（v11.0）。 |
| `kb_search` | 在知识库中搜索基金/组合相关内容（v11.0）。 |
| `import_portfolio_from_kb` | 从知识库读取组合并导入本地组合库（v11.0，读→录闭环）。 |

## 目标产品池与组合录入（v11.0）（3）

| 工具 | 用途 |
|---|---|
| `manage_watchlist` | 目标产品池管理（v11.0）：关注但未必持有的基金。 |
| `get_watchlist` | 目标产品池全景（v11.0）：按优先级分组 + 最新季报观点动态。 |
| `manage_portfolio` | 投资组合录入与管理（v11.0）：命名组合（如"养老组合"），供知识库同步与X光透视。 |

## 外部 MCP 数据接入（v12.0）（7）

| 工具 | 用途 |
|---|---|
| `mcp_source_add` | 注册外部 MCP 数据源（v12.0）。持久化到 data/mcp_sources.json，同名覆盖。 |
| `mcp_source_list` | 列出全部外部 MCP 数据源（持久化配置 + 环境变量默认源）及连接状态（v12.0）。 |
| `mcp_source_remove` | 移除外部 MCP 数据源（v12.0）。 |
| `mcp_source_connect` | 连接外部 MCP 数据源并发现工具（v12.0）。name 为空时连接环境变量默认源。 |
| `mcp_query` | 按数据类别路由查询外部 MCP 数据源（v12.0，带缓存）。 |
| `mcp_fetch_fund_nav` | 从外部 MCP 拉取基金净值并摄取到本地净值缓存（v12.0，回测/预测即时受益）。 |
| `get_mcp_data_health` | 外部 MCP 数据接入健康度总览（v12.0）：源状态/工具数/缓存命中/环境变量指引。 |

## 统一投顾分析编排（v12.7）（5）

| 工具 | 用途 |
|---|---|
| `analyze_fund_profile` | 基金三维度分析：把基本信息、业绩表现、风险指标一次串起来。(v12.7) |
| `analyze_portfolio_metrics` | 组合多维评估：收益/波动/回撤/相关性矩阵 + 持仓穿透，一次算全。(v12.7) |
| `build_smart_allocation` | 资产配置方案：风险偏好归一 + SAA/下滑曲线 + 优化器接线 + 适当性。(v12.7) |
| `get_smart_advice` | 智能投顾建议：消费风险偏好与目标，串联配置/组合/目标跟踪给出纪律性建议。(v12.7) |
| `run_full_advisory_tool` | 端到端投顾：基金分析→组合分析→配置→建议，四大模块数据贯通一次跑完。(v12.7) |

## 自进化学习（2）

| 工具 | 用途 |
|---|---|
| `log_advice` | 记录一条投顾建议（学习闭环第一步）。🧠 (v7.0) |
| `get_learning_report` | 自学习报告。📈 (v7.0) |

合计 86 个工具，与 `mcp_server.TOOL_COUNT` 一致。
