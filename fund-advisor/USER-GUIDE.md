# 用户指南 v12.9.1

fund-advisor 基金投资智能顾问 — 快速上手。**纯本地运行，零配置，下载即用。**

## 1. 安装

只需 Python 3.8+，无需 pip install：

```bash
# Windows：双击 install.bat 一键完成
# 或手动执行：
python -m fund_advisor check    # 自检 -> 确认环境正常
python -m fund_advisor consistency --strict  # 🆕v12.6 发布前一致性校验
python -m fund_advisor mcp      # 启动 MCP Server（86 工具）
python -m fund_advisor test     # 运行测试
python -m fund_advisor voice    # 语音交互（--text 打字模式 / --no-tts 静音）
python -m fund_advisor mcp-bridge check  # 外部 MCP 数据桥自检
python -m fund_advisor data audit --json # 数据质量审计
python -m fund_advisor data live-nav 001924 --days 60  # 估值/官方净值
python -m fund_advisor products rank     # 🆕v12.3 同类业绩排行
python -m fund_advisor quarterly review  # 🆕v12.2 季度持仓环比复盘
```

## 2. 启动

### MCP Server（推荐）

```json
{
  "mcpServers": {
    "fund-advisor": {
      "command": "python",
      "args": ["mcp_server.py"],
      "cwd": "/path/to/fund-advisor"
    }
  }
}
```

### MCP 工具（86 个）

| 类别 | 工具 |
|------|------|
| 持仓导入 | `import_holdings_screenshot`, `import_holdings_docx`, `import_holdings_pdf`, `import_holdings_url`, `auto_import_file` |
| 持仓导出 | `export_holdings_excel`, `export_holdings_csv` |
| 客户管理 | `list_clients`, `get_client_holdings`, `get_import_history`, 🆕`chat_with_client` |
| 基金查询 | `query_fund`, `query_manager` |
| 多源数据 | `get_fund_multi_source`, `get_macro_real`, `get_fund_ratings` |
| 风格定制 | `build_style_portfolio` |
| 跟仓调仓 | `track_portfolio_returns`, `get_rebalance_advice` |
| 投顾分析 | `run_portfolio_healthcheck`, `get_attribution_analysis`, `score_risk_profile`, `get_advisor_report`, `compare_managers` |
| 组合配置 | `build_allocation_plan`, `plan_dca_investment`, `estimate_rebalance_cost` |
| 投后检视 | `get_portfolio_metrics`, `generate_review_report` |
| 预测引擎 | `predict_fund_trend`, `predict_portfolio_trend` |
| 自学习 | `log_advice`, `get_learning_report` |
| 🆕v10 经理对话 | `chat_with_manager`, `get_manager_persona`, `get_manager_news` |
| 🆕v10 基金跟仓 | `compare_holdings_change`, `build_mirror_portfolio`, `track_mirror_portfolio`, `get_follow_signals` |
| 🆕v10 行为心理 | `assess_client_profile`, `get_client_communication_guide` |
| 🆕v10 定制报告 | `generate_custom_report`, `generate_batch_reports` |
| 🆕v10.2 组合/目标/语音 | `optimize_portfolio_weights`, `build_rebalance_plan`, `get_goal_progress_report`, `parse_voice_intent` |
| 🆕v10.5 透视/脉搏 | `portfolio_xray`, `get_market_pulse` |
| 🆕v11.0 知识库互联 | `kb_add_target`, `kb_list_targets`, `kb_remove_target`, `kb_sync`, `kb_read_fund`, `kb_read_portfolio`, `kb_search`, `import_portfolio_from_kb` |
| 🆕v11.0 目标产品/组合 | `manage_watchlist`, `get_watchlist`, `manage_portfolio`, `analyze_saved_portfolio` |
| 🆕v12.0 外部MCP数据接入 | `mcp_source_add`, `mcp_source_list`, `mcp_source_remove`, `mcp_source_connect`, `mcp_query`, `mcp_fetch_fund_nav`, `get_mcp_data_health` |
| 🆕v12.2 季度持仓环比 | `get_quarterly_review`, `get_cross_fund_moves`, `get_portfolio_drift`, `get_manager_change_activity` |
| 🆕v12.3 产品业绩筛选 | `screen_funds`, `rank_funds`, `compare_funds`, `get_fund_performance` |
| 🆕v12.7 统一投顾分析 | `analyze_fund_profile`, `analyze_portfolio_metrics`, `build_smart_allocation`, `get_smart_advice`, `run_full_advisory_tool` |
| v8.0 回测/因子/情景 | `run_backtest`, `stress_test_portfolio`, `analyze_factor_exposures`, `simulate_scenario` |

### 统一投顾分析（CLI，v12.7 编排 / v12.8 交付）

四层一条链，每层都能单独跑；`--json` 给程序用：

```bash
python -m fund_advisor hub fund 001924                 # 基金：基本信息 + 10 周期业绩与分位 + 风险指标
python -m fund_advisor hub portfolio '[{"code":"001924","weight":60},{"code":"017424","weight":40}]'
python -m fund_advisor hub allocate --amount 100000 --risk 平衡型 --years 5
python -m fund_advisor hub advise --risk 平衡型 --amount 100000 --years 5
python -m fund_advisor hub advise --risk 平衡型 --years 10 --goal 1000000   # 🆕v12.8 金额型目标
python -m fund_advisor hub full --risk 成长型 --amount 200000 --funds 001924,017424
```

- 风险偏好可写「平衡型 / 稳健 / C3 / R4 / moderate」，入口统一归一成五档；认不出来回落平衡型并标 `normalized: false`。
- 持仓可写 `code` 或 `fund_code`，权重可写百分数或小数，只给金额也认（按金额占比分摊）。
- 没给净值序列时，风险指标与相关性会标 `degraded: true` 并说明近似口径——不是精确夏普，别当精确值用。
- 要落地方案：`hub allocate` 出配置后，接 `portfolio_enhancer.rebalance_plan` 算调仓费用与回本。
- 🆕v12.8：`--goal` 三种写法——纯数字 `1000000`＝目标金额（截止日按 `--years` 从今天起算）；`名称:目标:当前:截止日`＝完整目标（如 `购房:1000000:200000:2031-12-31`）；`养老` 等场景词行为不变。给出金额目标后建议里会带 所需年化 / 达成概率 / 缺口，MCP 工具用 `goal_json` 参数等价传参。
- 🆕v12.8：文本模式全链可见——`hub full` 依次输出 基金→组合→配置→建议 四段；`hub allocate` 给格式化配置报告（SAA/核心卫星/优化状态/适当性汇总）而非裸 SAA JSON；`hub fund` 业绩行带同类中位、排名与样本量。

### v10 新功能快速示例

```bash
# 经理对话（需先 update_data.py full；可选 .env 配 DeepSeek key 启用 LLM 蒸馏）
# MCP: chat_with_manager(manager_name="张坤", question="你对后市怎么看？")

# 基金跟仓（首次刷新建立基线，下一季起可对比）
# MCP: compare_holdings_change(fund_code="110011")
# MCP: build_mirror_portfolio(fund_code="110011", mode="weighted", total_amount=100000)

# 客户行为画像（10 题问卷可选）
# MCP: assess_client_profile(client_id="张先生", answers='{"q1":0,"q2":2}')
# MCP: get_client_communication_guide(client_id="张先生")

# 定制报告（8 模块自由组合 + 批量）
# MCP: generate_custom_report(client_id="张先生", report_type="weekly",
#       modules="news,holdings,manager_views,psychology,follow,risk", template="professional")
# MCP: generate_batch_reports()   # 批量生成名下所有客户周报
```

### v10.2 新功能快速示例（组合优化/目标跟踪/语音）

```bash
# 语音对话（零依赖，Windows 自动走 SAPI；--text 纯打字模式）
python -m fund_advisor voice
# 可以说："查一下我的持仓" / "要不要调仓" / "帮我优化组合" / "目标进度怎么样" / "帮助" / "退出"

# 组合优化（直接喂收益矩阵，纯离线）
# MCP: optimize_portfolio_weights(returns_json='[[0.01,-0.02,...],[...]]', method="mvo")
#   method 可选 mvo / max_sharpe / risk_parity / equal

# 调仓方案（当前权重 → 目标权重，含费用与回本估算）
# MCP: build_rebalance_plan(codes_json='["000001","000002"]',
#       current_weights_json='[0.6,0.4]', target_weights_json='[0.4,0.6]', total_amount=100000)

# 投资目标进度（达成概率/里程碑，假设如实标注）
# MCP: get_goal_progress_report(goal_json='{"name":"养老","target_amount":1000000,
#       "current_amount":400000,"start_date":"2024-01-01","deadline":"2032-12-31"}')

# 目标持久化：data/goals.json（GoalTracker 自动读写，语音入口直接查询）
```

### v11.0 新功能快速示例（知识库互联/目标产品/组合录入）

```bash
# 1) 添加知识库目标（十类：obsidian/markdown/ima/yuque/siyuan/flomo/notion/sqlite/json/csv）
python -m fund_advisor kb add-target --name 我的库 --type obsidian --path "D:/ObsidianVault/基金"
python -m fund_advisor kb add-target --name ima笔记 --type ima        # 凭证放环境变量 IMA_OPENAPI_CLIENTID/API_KEY
python -m fund_advisor kb add-target --name 语雀库 --type yuque --option repo=用户名/知识库
python -m fund_advisor kb list-targets

# 2) 录入目标产品 + 投资组合（本地 data/ 下）
#    MCP: manage_watchlist(action="add", fund_code="001924", priority="高", note="国企改革")
#    MCP: manage_portfolio(action="create", name="养老组合",
#          positions='[{"fund_code":"001924","weight":40},{"fund_code":"017424","weight":30}]')

# 3) 一键同步到全部知识库（幂等：重复同步不产生重复内容；单目标失败不拖垮其它）
python -m fund_advisor kb sync
python -m fund_advisor kb sync --what funds --fund 110022   # 只同步基金卡片+指定基金

# 4) 从知识库读回 / 导入本地
#    MCP: kb_read_fund("001924")            # 读基金卡片（重仓/观点）
#    MCP: kb_read_portfolio("养老组合")      # 读组合持仓
#    MCP: import_portfolio_from_kb("养老组合", save_as="养老组合-回读")  # 导入本地组合库
#    MCP: kb_search("国企改革")              # 知识库搜索
#    MCP: analyze_saved_portfolio("养老组合")  # 对录入组合跑 X 光穿透（本地最新季报重仓库）
```

### v12.1 新功能快速示例（数据质量 + 实时净值）

```bash
# 1) 数据质量：计数/重复主键/缺失/交叉覆盖/新鲜度，写 data/data_quality.json
python -m fund_advisor data audit --json

# 2) 在线刷新派生数据（持仓归档/新鲜度/质量报告）
python -m fund_advisor data refresh

# 3) 实时估值 + 官方净值（估值不可用时回退官方净值页并标注 quality）
python -m fund_advisor data live-nav 001924 110022 --days 60 --json

# 4) 官方净值写入 nav_cache，并留溯源 data/live_nav_ingested.json
python -m fund_advisor data live-nav 001924 --days 120

# 5) 在线更新（默认增量；--full 全量）
python -m fund_advisor data update
python -m fund_advisor data update --full
```

> 当前数据（v12.9）：2026-12-17 刷新，4,423 经理 / 30,927 产品 / 162 公司 / 1,185 条经理新闻（新闻 991 / 访谈 193 / 公告 1）；产品 31 列中 21,093 只带净值、18,911 只有近1年收益、21,083 只带申购费率。632 只基金十大重仓（5,929 行）与 1,400 条定报观点（2026Q3 1,222 + 2026Q2 178）沿用 2026 三季报（2026-09-30）在 10-28/29 采的快照，本轮未重采。
> 现场核对用 `python -m fund_advisor data status` 与 `data audit --json`，别只信文档里的静态数字；`holdings`/`views` 在 `data_freshness.json` 里会如实标 `stale`。

### v12.2 新功能快速示例（季度持仓环比）

两季快照齐了才有环比——`data/holdings_history/` 里现有 2026Q2（211 只）与 2026Q3（632 只）。

```bash
# 1) 一站式复盘：经理群体加减方向 + 观点情绪迁移（可带自己的组合）
python -m fund_advisor quarterly review
python -m fund_advisor quarterly review --funds 001924:60,017424:40 --json

# 2) 群体动作：两季之间被最多基金增持/减持/新进/剔除的个股
python -m fund_advisor quarterly moves --limit 10

# 3) 组合穿透环比：敞口迁移、可见换手、集中度 HHI、基金间重叠
python -m fund_advisor quarterly drift --funds 001924:60,017424:40

# 4) 经理调仓画像（按姓名模糊匹配，或指定基金代码）
python -m fund_advisor quarterly activity --manager 王克玉
python -m fund_advisor quarterly activity --codes 001924,017424 --json

# 5) 观点迁移：上一季 vs 本季的情绪净分与主题热度
python -m fund_advisor quarterly sentiment
```

```text
# MCP：get_quarterly_review(funds_json='[{"code":"001924","weight":60}]')
#     get_cross_fund_moves(min_funds=5)
#     get_portfolio_drift(funds_json='[{"code":"001924","weight":60},{"code":"017424","weight":40}]')
#     get_manager_change_activity(manager_name="王克玉")
```

口径提醒：十大重仓是**披露口径**，不是全部持仓；换手与集中度是"可见下限"；快照只覆盖被采集的
基金，群体动作是样本内统计。少一季快照时接口诚实返回 `degraded`，不会编造对比。

### v12.0 新功能快速示例（外部 MCP 数据接入）

```bash
# 1) 注册外部 MCP 数据源（持久化 data/mcp_sources.json；凭证走环境变量零明文）
python -m fund_advisor mcp-bridge add 金融六日 "npx -y jr-mcp-server"
python -m fund_advisor mcp-bridge list
#    MCP: mcp_source_add(name="金融六日", command="npx -y jr-mcp-server")

# 2) 或只用环境变量（免注册默认源）
#    set FUND_ADVISOR_EXTERNAL_MCP_COMMAND=npx -y jr-mcp-server
#    set FUND_ADVISOR_EXTERNAL_MCP_NAME=金融六日
#    set FUND_ADVISOR_EXTERNAL_MCP_ENV_API_TOKEN=xxx   # 凭证透传给外部 Server

# 3) 连接并发现外部工具
python -m fund_advisor mcp-bridge connect
#    MCP: mcp_source_connect()          # 未指定名时连环境变量默认源

# 4) 类别路由查询（nav/fund/macro/index/news/rating，自动匹配外部工具，带缓存）
#    MCP: mcp_query(category="macro", arguments_json='{"indicator":"cpi"}')
python -m fund_advisor mcp-bridge query macro --args "{\"indicator\":\"cpi\"}"

# 5) 拉外部净值并摄取入本地缓存（回测/预测即时受益，留痕 data/mcp_ingested.json）
#    MCP: mcp_fetch_fund_nav(fund_code="001924", days=60)
python -m fund_advisor mcp-bridge nav 001924 --days 60

# 6) 健康度总览（连接状态/工具数/连续失败冷却/缓存命中率）
#    MCP: get_mcp_data_health()
python -m fund_advisor mcp-bridge check
```

> 未注册数据源且未配置环境变量时，桥接器空闲，这几个数据桥工具诚实报错，其余工具与主功能不受影响。

## 3. 常见问题速查

想知道每条命令**跑出来长什么样**、结果该怎么读：`references/first-run-walkthrough.md`（七步，附真实输出）。
报错、空结果、结论反常识：`references/faq-and-antipatterns.md` 是**唯一权威索引**（症状表 + 14 条反模式 + 已知局限），
下面只留最高频的几行。

### 运行报错

| 症状 | 原因 | 解决 |
|------|------|------|
| `ModuleNotFoundError: mcp` | 未装 MCP 包 | `pip install mcp`（1.x/2.x 均支持） |
| 数据文件 TOO SMALL | 数据文件损坏 | 运行 `python scripts/data_collection/full_data_refresh.py` |
| 查询返回空 | 列式压缩格式未解码 | 使用 `load_json_data()` 而非 `json.load()` |
| 截图 OCR 失败 | 未装 Tesseract | 参考 [OCR 配置](https://github.com/UB-Mannheim/tesseract/wiki) |
| MCP 工具列表为空 | mcp 包未装或版本不兼容 | `pip install -U mcp`，然后 `python mcp_server.py` 直接跑一次看报错 |

### 使用问题

| 问题 | 回答 |
|------|------|
| **需要联网吗？** | 查询/分析/对话/季度环比全部纯本地读 `data/`。只有数据重建刷新、实时估值、LLM 增强对话、知识库同步会出网。 |
| **需要配置吗？** | 不需要。下载即用。 |
| **数据多久更新？** | 披露窗口驱动：季报后 30 天、半年报后 60 天、年报后 90 天交完卷，之后跑 `scripts/update_data.py full` 或 `data update`。 |
| **数据来源？** | 天天基金网（东方财富）为主的公开基金数据源，另有晨星/好买/财联社/中证指数等公开页面。 |
| **安全吗？** | 本地存储、不上传持仓；出网只到 README「网络与数据权限」列出的公开数据源和你自配的 LLM/知识库端点；子进程只在语音/外部 MCP/月度调度三处，且都需你先启用。 |
| **支持哪些 LLM？** | DeepSeek / 通义千问 / 智谱 GLM / Kimi / 豆包 / 混元 / 星火 / MiniMax，编辑 `.env` 配置。 |

## 4. 可选：启用 LLM 智能对话

```bash
# 1. 复制配置模板
copy .env.example .env    # Windows
cp .env.example .env      # macOS/Linux

# 2. 编辑 .env，填入 API Key
DEEPSEEK_API_KEY=sk-你的key

# 3. 验证
python -c "from scripts.analysis.config import is_offline_mode; print('offline' if is_offline_mode() else 'online')"
```

不填也能用：量化分析等功能会走 OFFLINE 占位模式。

## 5. 安全

- 所有数据 100% 本地存储，不上传云端；无遥测、无埋点、无第三方追踪
- 出网只发生在：数据重建/刷新/实时净值（公开基金数据源）、LLM 增强对话（你自配的端点）、
  知识库同步（你注册的目标）。域名清单见 README「网络与数据权限」
- 子进程只有三处：语音 TTS/听写（`--no-tts` 即不起）、外部 MCP 数据桥（需你显式注册命令）、
  月度调度器（拉起包内 `monthly_updater.py`）
- 凭证只从环境变量 / `.env` 读取，包内不写死、不明文落盘、日志不落 key

## 6. 反馈

- 先运行 `python -m fund_advisor check` 确认环境正常
- 提 Issue 时附带自检输出和错误信息
