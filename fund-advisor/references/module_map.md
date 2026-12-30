# 模块索引

> `scripts/` 下 97 个交付模块的职责与对外入口。改动任一模块时在这里同步一行，
> 新增模块必须先登记再提交——`python -m fund_advisor consistency --strict`
> 的「模块文档覆盖」会逐个核对，漏登记直接失败。
> 只看能力分层读 `SKILL.md`；看 MCP 工具读 `references/tool_catalog.md`。

## 入口与共享（`scripts/` 根，20）

| 文件 | 职责 | 对外入口 |
|---|---|---|
| `fund_advisor_paths.py` | 全局路径、列式 JSON 解码、报告期反查、`skill_version()` | 全模块导入 |
| `llm_providers.py` | 统一大模型适配层（OpenAI 兼容协议，9 家国产模型可选） | 对话/观点蒸馏的内部依赖 |
| `db_format.py` | 统一数据写入器：列式压缩 + 文本信封 | 采集器写盘 |
| `base.py` | 多源采集基类与聚合器 | 各 `*_provider.py` 的基类 |
| `data_ops.py` | 数据运维（status / audit / refresh / update / live-nav） | `python -m fund_advisor data` |
| `update_data.py` | 数据更新快捷脚本（full / update / check） | `python scripts/update_data.py` |
| `full_update.py` | 全量更新：经理 + 公司 + 产品 + `style_code` 注入 | 被 `update_data.py` 调用 |
| `consistency_check.py` | 发布前一致性闸：版本链 / 工具清单与描述 / 模块覆盖 / 元数据路径 / 数据计数 | `python -m fund_advisor consistency --strict` |
| `gen_tool_catalog.py` | 从 `mcp_server.py` 注册代码生成工具目录 | 发布前生成 `references/tool_catalog.md` |
| `secret_scan.py` | 密钥形态扫描（`sk-` / `Bearer` / `AKIA` / JWT / 32 位 hex） | `check` 与 `clean.py --check` 调用 |
| `akshare_provider.py` | AKShare 数据源适配器 | 多源聚合 |
| `cls_provider.py` | 财联社电报数据源 | 多源聚合（资讯） |
| `csindex_provider.py` | 中证指数官网数据源 | 多源聚合（指数） |
| `danjuan_provider.py` | 蛋卷基金数据源 | 多源聚合 |
| `eastmoney_v2_provider.py` | 东方财富 v2 数据源 | 多源聚合 |
| `howbuy_provider.py` | 好买基金数据源 | 多源聚合（评级） |
| `jiucaiban_provider.py` | 韭圈儿（funddb.cn）数据源 | 多源聚合 |
| `morningstar_provider.py` | 晨星中国数据源 | 多源聚合（评级） |
| `tushare_provider.py` | Tushare 数据源适配器 | 多源聚合（需 token） |
| `wallstreetcn_provider.py` | 华尔街见闻数据源 | 多源聚合（资讯） |

## 投资分析（`scripts/analysis/`，27）

| 文件 | 职责 | 对外入口 |
|---|---|---|
| `fund_analysis_hub.py` | **统一编排层（v12.7 编排 / v12.8 交付）**：基金三维度 / 组合四维 / 配置接线 / 智能投顾 + 风险词表（re-export）与持仓口径归一 + 金额型目标解析 | `python -m fund_advisor hub`、5 个 MCP 工具、`format_fund_report` / `format_portfolio_report` / `format_allocation_report` / `format_full_report` / `format_advice` |
| `advisor_engine.py` | 投顾建议引擎：组合健康度与建议生成 | `get_advisor_report` |
| `asset_allocator.py` | 三层配置（SAA/TAA/核心卫星 + 下滑曲线），五档风险词表唯一事实源（v12.8 起含 `normalize_risk_level`） | `build_allocation_plan` / `normalize_risk_level` |
| `backtest_engine.py` | 四策略回测（动量 / 均值回归 / 风险平价 / 股债轮动） | `run_backtest` |
| `comparison_engine.py` | 基金经理横向对比（ComparisonEngine） | `compare_managers` |
| `config.py` | 全局配置：路径、阈值、默认参数 | 全模块导入 |
| `dca_planner.py` | 定投规划（周期、金额、止盈线） | `plan_dca` |
| `factor_engine.py` | 六因子暴露，缺数据的因子逐条标 `degraded` | `compute_factor_exposures` |
| `fee_calculator.py` | 调仓成本与回本周期测算 | `estimate_rebalance_cost` |
| `fund_predictor.py` | 多因子融合 + 蒙特卡洛涨跌预测（VaR / CVaR） | `predict_fund` |
| `fund_quant_analyzer.py` | 基金量化打分（9 维信号） | `analyze_fund` / `analyze_portfolio`（performance_tracker 与 report_generator 内部） |
| `goal_tracker.py` | 投资目标：缺口 → 所需年化 → 达成概率 → 里程碑 → 止盈止损 | `get_goal_progress_report` |
| `macro_analyzer.py` | 宏观经济指标分析（情景假设口径） | 配置与情景的宏观输入 |
| `market_pulse.py` | 市场脉搏：经理观点 + 新闻的情绪聚合 | `get_market_pulse` |
| `news_advisor.py` | 财经新闻汇总与组合调整提示 | 新闻类工具 |
| `perf_metrics.py` | 业绩指标库：区间收益 / 波动 / 夏普 / 索提诺 / 回撤 / 卡玛 | hub 与回测共用 |
| `portfolio_enhancer.py` | 组合优化（MVO / 最大夏普 / 风险平价 / 等权）+ 有效前沿 + 调仓方案 | `optimize_portfolio_weights` |
| `portfolio_rebalancer.py` | 持仓再平衡 | `build_rebalance_plan` |
| `portfolio_recommender_v2.py` | 组合推荐（三档英文词表，经统一词表归一为五档） | `recommend_portfolio_v2` |
| `portfolio_xray.py` | X 光透视：个股 HHI / 基金间重叠 / 经理与公司集中度 / 多样化评分 | `xray_portfolio` |
| `product_screener.py` | 产品筛选 / 同类排行 / 多基金对比 / 单基详情 | `products` 子命令 |
| `quarterly_diff.py` | 季度环比：群体加减仓、敞口迁移、经理调仓画像、情绪迁移 | `quarterly` 子命令 |
| `review_engine.py` | 投后检视（周报 / 月报口径）与组合归因 | 检视类工具内部 |
| `scenario_simulator.py` | 六类情景模拟（市场冲击 / 换仓 / 利率 / 通胀 / 板块 / 汇率） | `run_scenarios` |
| `sector_predictor.py` | 板块涨跌预测（独立研究入口） | `python scripts/analysis/sector_predictor.py`（暂未被编排层/情景层接线） |
| `stock_quant_analyzer.py` | 个股量化分析（穿透到重仓股层） | 语音对话路径（conversation_engine） |
| `style_portfolio_builder.py` | 风格定制组合构建 | `build_style_portfolio` |

## 客户与投顾运营（`scripts/client_manager/`，18）

| 文件 | 职责 | 对外入口 |
|---|---|---|
| `holdings_importer.py` | 持仓导入：截图 OCR / Excel / CSV / Word / PDF / URL | `import_holdings_*`、`auto_import_file` |
| `performance_tracker.py` | 六维业绩跟踪与盈亏归因 | `get_advisor_report` |
| `position_tracker.py` | 持仓跟踪与资产类别相关性先验（v12.7 起由 hub 统一口径） | `performance_tracker` 内部 |
| `alert_system.py` | 止盈止损 / 回撤 / 净值告警 | 检视与提醒 |
| `behavioral_profile.py` | 10 题问卷 + 行为数据 → 6 维偏差 → 沟通策略 | `assess_client_profile` / `get_client_communication_guide` |
| `conversation_engine.py` | 客户对话引擎（LLM 可选，规则兜底） | `chat_with_client` |
| `emotional_tracker.py` | 投资心态跟踪 | 对话与告警的情绪输入 |
| `user_profile_manager.py` | 用户画像（三档英文词表，经 hub 归一） | 对话与报告 |
| `manager_persona.py` | 经理人设卡：履历 / 风格 / 投资范围 / 定报观点蒸馏 | `get_manager_persona` |
| `manager_dialogue.py` | 以经理口吻对话（风格化模拟，须标"非本人发言"） | `chat_with_manager` |
| `manager_follower.py` | 跟仓：两季重仓 diff / 镜像组合 / 跟仓信号 | `compare_holdings_change` / `build_mirror_portfolio` |
| `invitation_engine.py` | 经理邀请互动 | 互动类工具 |
| `fund_advisor_speech.py` | 经理话术引擎（情绪模板） | 对话与互动 |
| `realtime_manager_talk.py` | 经理实时互动话术 | 互动类工具 |
| `report_generator.py` | 定制报告：8 模块 × 3 模板（周报 / 月报 / Word / PDF / Excel） | `generate_custom_report` / `generate_batch_reports` |
| `report_scheduler.py` | 报告订阅与批量生成 | 批量报告入口 |
| `ppt_report_generator.py` | PPT 资产分析报告 | `generate_ppt_report` |
| `voice_interface.py` | 语音 / 文本交互循环（`--text` / `--no-tts`） | `python -m fund_advisor voice` |

## 数据采集（`scripts/data_collection/`，17）

| 文件 | 职责 | 对外入口 |
|---|---|---|
| `holdings_history.py` | 十大重仓按报告期归档（`data/holdings_history/`） | 季度环比的前置数据 |
| `report_period.py` | 报告期工具：季标签 ↔ 截止日 ↔ 披露状态 ↔ 标题解析 | 采集与展示共用 |
| `view_collector.py` | 经理定报观点采集（报告期自适应；requests/PyPDF2 延迟导入，读取/保存路径零依赖） | `update_data.py full` |
| `manager_news_collector.py` | 经理新闻 / 采访采集 | `update_data.py full` |
| `news_collector.py` | 财经新闻抓取 | 市场脉搏输入 |
| `fund_profile_collector.py` | 基金档案采集 | `update_data.py full` |
| `company_product_collector.py` | 基金公司与产品采集 | `update_data.py full` |
| `manager_full_collector.py` | 基金经理全量采集 | `update_data.py full` |
| `fee_collector.py` | 申购费率采集 | `update_data.py full` |
| `product_metrics.py` | 产品业绩列采集与合并（净值 + 10 周期收益） | `products update` |
| `report_parser.py` | 定期报告解析 | 观点采集 |
| `full_data_refresh.py` | 天天基金全量刷新 | `update_data.py full` |
| `database_builder.py` | 数据库构建 | 全量重建 |
| `nav_cache.py` | 净值历史缓存（SQLite，`data/nav_cache.db`） | 回测与相关性 |
| `live_fund_data.py` | 盘中估值 + 官方净值（失败回退并标 `quality`） | `data live-nav` |
| `data_quality.py` | 质量审计：计数 / 重复主键 / 缺失 / 交叉覆盖 / 新鲜度 → 健康分 | `data audit` |
| `mcp_data_bridge.py` | 外部 MCP 数据桥：源注册 / 工具发现 / 类别路由 / 净值摄取 / 健康度冷却 | `mcp-bridge` 子命令 |

## 知识库（`scripts/knowledge_base/`，8）

| 文件 | 职责 | 对外入口 |
|---|---|---|
| `kb_sync.py` | 同步引擎：目标管理 + bundle 构建 + 幂等写入 + 失败隔离 | `kb` 子命令 |
| `kb_adapters.py` | 十类知识库写入适配器（Obsidian / ima / 语雀 / 思源 / flomo / Notion / SQLite / JSON / CSV / Markdown） | `kb_sync` 内部 |
| `kb_render.py` | 把本地数据渲染成知识库 Markdown（frontmatter + 正文） | `kb_sync` 内部 |
| `kb_http.py` | 零依赖 HTTP JSON 工具（ima / 语雀 / 思源 / flomo / notion 共用） | 适配器内部 |
| `ima_client.py` | 腾讯 ima OpenAPI 客户端 | ima 适配器 |
| `kb_reader.py` | 从知识库读回基金 / 组合 / 目标产品 | `kb_read_portfolio`（工具）· `import_portfolio_from_kb` |
| `portfolio_store.py` | 组合录入与管理（`data/portfolios.json`） | `manage_portfolio` |
| `watchlist.py` | 目标产品池 / 关注池（`data/watchlist.json`） | `manage_watchlist` |

## 学习与运维（`learning/` 1 + `maintenance/` 5 + `multi_source/` 1）

| 文件 | 职责 | 对外入口 |
|---|---|---|
| `learning_engine.py` | 自进化闭环：建议留痕 → 回填 → 命中统计 → 参数校准 | `get_learning_report`（`calibrate` 属闭环内部步骤） |
| `auto_updater.py` | 自动化数据更新 | `AutoUpdater`（`data_ops` / `update_data` 调用） |
| `fund_product_updater.py` | 产品数据增量更新 | `products update` 内部 |
| `manager_change_monitor.py` | 基金经理变动监控（独立脚本） | `python scripts/maintenance/manager_change_monitor.py` · `detect_announcements` |
| `monthly_updater.py` | 每月首个工作日全量刷新 | 调度器拉起 |
| `update_scheduler.py` | 更新调度（用户显式开启后才起子进程） | `UpdateScheduler`（用户显式运行） |
| `multi_source/base.py` | 多源注册与路由基类 | 各 `*_provider.py` |
