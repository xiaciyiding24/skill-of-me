---
name: fund-advisor
display_name_en: "Fund Advisor"
description_zh: "面向公募基金研究与组合管理的本地优先 Agent Skill：支持持仓导入与跟踪、基金与经理研究、产品筛选、季度持仓复盘、组合配置与穿透、量化回测、目标跟踪及报告导出。核心基于 Python 标准库，无需 pip 即可运行；MCP Server、LLM、实时数据与知识库同步为可选能力。导入持仓与本地记录默认留在设备上；仅供学习与研究，不构成投资建议。"
description_en: "A local-first Agent Skill for mutual-fund research and portfolio workflows: import and track holdings, screen funds, research managers, review quarterly holdings, analyze and allocate portfolios, run backtests, track goals and export reports. The core uses only the Python standard library; the MCP server, LLM features, live data and knowledge-base sync are optional. Imported holdings and local records stay on-device unless the user explicitly requests an external sync. For education and research only; not investment advice."
version: 12.9.1
agent_created: true
display_name: 基金投资智能顾问
description: 基金投资全流程本地顾问：纯 Python 标准库离线运行、零配置、客户数据只落本机。能力覆盖持仓导入（截图OCR/Excel/CSV/Word/PDF/URL）与六维跟踪、盈亏归因、止盈止损提醒，产品筛选/业绩排行/多基金对比/单基详情（净值与10周期收益、申购费率、R1-R5风险、同类分位），基金经理档案、以经理口吻对话、跟仓与镜像组合、季度持仓环比复盘，组合配置/权重优化/X光穿透，量化回测（动量·均值回归·风险平价·股债轮动）、多因子暴露与情景模拟、投资目标达成概率、市场脉搏（经理观点情绪），一条链路跑通基金→组合→配置→建议（hub 统一编排），客户心理画像与定制/批量报告、语音交互，知识库双向同步（Obsidian/ima/语雀/思源/flomo/Notion/SQLite/JSON/CSV/Markdown），可选外部 MCP 数据源与实时净值，自带数据质量审计。数据锚定最新披露报告期（当前 2026 三季报，2026-09-30）。当用户问基金持仓、净值、业绩排行、基金推荐、亏损、止盈止损、调仓、组合配置、季度加减仓、经理观点或要投顾报告时使用。
author: 社区开发者
license: MIT
triggers:
  keywords: [客户经理, 持仓怎么样, 亏了, 推荐基金, 晚报, 周报, PPT报告,
    量化分析, 导入持仓, 导出Excel, 上传持仓, 上传截图, 上传文件,
    基金查询, 市场行情, 净值走势, 基金经理, 风险评测, 风格问卷, 风格定制,
    调仓, 再平衡, 多源评级, 宏观经济, 持仓跟踪, 配置方案, 适当性, 检视, 学习, 校准,
    回测, 历史模拟, 压力测试, 因子分析, 情景分析, What-If, 集中度, 相关性,
    动量策略, 风险平价, 轮动, 重建数据,
    基金经理对话, 经理访谈, 经理人设, 经理观点, 经理新闻, 跟仓, 跟投, 镜像组合,
    持仓变动, 经理变动, 心理画像, 行为偏差, 投资风格, 损失厌恶, 沟通策略,
    定制报告, 批量报告, 季报观点, 组合优化, 权重优化, 有效前沿, 端到端投顾, 统一编排,
    投资目标, 目标进度, 里程碑, 达成概率, 止盈, 止损,
    组合透视, X光, 持仓穿透, 重叠, 多样化, 市场脉搏, 市场情绪, 权重上限,
    季度环比, 加减仓, 新进, 退出, 调仓画像, 季度复盘,
    基金筛选, 业绩排行, 同类排名, 分位数, 基金对比, 近一年收益, 申购费率, 风险等级,
    语音, 语音交互, 知识库, 同步知识库, Obsidian, ima, 语雀, 思源, flomo, Notion,
    目标产品, 关注池, 组合录入, 从知识库读取, 导入组合,
    MCP数据, 外部MCP, 数据源注册, 金融六日, 净值摄取, 数据质量, 实时净值]
  patterns:
    - "导(入|出) (持仓|Excel|CSV|截图)"
    - "(上传|识别) (截图|文件|持仓)"
    - "(推荐|分析) (基金|经理|公司)"
    - "(量化|持仓|基金) (分析|评测|对比)"
    - "经理 (档案|介绍|分析|怎么样|对话|访谈|观点|人设)"
    - "(跟仓|跟投|镜像).*(经理|基金|持仓)"
    - "(持仓|经理).*(变动|变更|换仓|加减仓)"
    - "(生成|导出) (报告|PPT|周报|晚报|月报|定制报告)"
    - "(风格|问卷|心理|行为) (定制|组合|画像|偏差)"
    - "(调仓|再平衡|跟踪|检视|复盘) (持仓|收益|组合|季度)"
    - "(多源|晨星|好买) 评级"
    - "(风险|问卷|心理|行为) (评测|打分|画像)"
    - "(配置|组合) (方案|规划|优化|透视)"
    - "(回测|模拟).*(动量|均值回归|风险平价|轮动|策略)"
    - "(重建|更新).*(数据|持仓|净值)"
---

# 基金投资智能顾问

口语化对话 · 专业投顾分析 · 组合穿透与环比 · 量化回测 · 自进化学习。
纯 Python 标准库实现，零 pip 依赖即可离线运行；只有启动 MCP Server 时才需要 `mcp` 包。

## 何时使用

- 持仓：导入（截图/Excel/CSV/Word/PDF/URL）、跟踪、盈亏归因、止盈止损提醒
- 组合：配置方案、权重优化、X 光穿透、**季度环比复盘**（这一季经理们加了什么减了什么）
- 经理：档案查询、多人对比、以经理口吻对话、跟仓与镜像组合、变动监控
- 量化：回测四策略、因子暴露、情景 What-If、趋势预测
- 编排：一条链路走完基金 → 组合 → 配置 → 建议（`hub full`），风险词表与持仓口径在编排层归一
- 投顾运营：客户心理画像与沟通策略、定制/批量报告、知识库双向同步、目标产品池
- 数据运维：新鲜度、质量审计、实时净值/估值、外部 MCP 数据源接入

**不适用**：股票短线交易、非基金理财、需持牌资质的投顾业务、未经授权的真实资金跟单。

## 快速上手

第一次用这个 skill、或用户要"看看跑起来什么样"：先读 `references/first-run-walkthrough.md`（七步，每步附真实输出）。
下面只是命令索引。

```bash
python -m fund_advisor check                     # 自检（依赖 + 数据 + 配置）
python -m fund_advisor consistency --strict      # 发布前一致性校验（v12.6）
python -m fund_advisor data status               # 数据覆盖与报告期锚点
python -m fund_advisor data audit --json         # 质量审计 → data/data_quality.json
python -m fund_advisor quarterly review          # 季度环比复盘（moves/drift/sentiment/activity）
python -m fund_advisor products rank             # 产品业绩排行（screen/rank/compare/detail）
python -m fund_advisor products update           # 刷新产品业绩数据（联网，约 30 秒）
python -m fund_advisor hub fund 001924           # 统一编排：基金三维度（基本信息/业绩/风险）
python -m fund_advisor hub full --risk 平衡型 --amount 100000 --years 5   # 端到端投顾
python -m fund_advisor hub advise --risk 平衡型 --years 10 --goal 1000000   # 金额型目标：能不能达成、概率多少
python -m fund_advisor mcp                       # MCP Server（86 工具，需 pip install mcp）
python -m fund_advisor test                      # 全量测试
python -m fund_advisor voice                     # 语音/文本对话（--text 打字，--no-tts 静音）
python -m fund_advisor kb list-targets           # 知识库目标管理（add-target / sync 见参考）
python -m fund_advisor mcp-bridge check          # 外部 MCP 数据桥自检
python scripts/update_data.py full               # 全量重建数据（约 4-10 分钟，零依赖）
```

可选能力，不配置也能用：`.env` 填 `DEEPSEEK_API_KEY` 启用 LLM 观点蒸馏与经理对话；
`FUND_ADVISOR_EXTERNAL_MCP_COMMAND` + `FUND_ADVISOR_EXTERNAL_MCP_ENV_*` 接入外部 MCP 数据源。

## 能力地图

| 主线 | 能力 | 入口 |
|---|---|---|
| **投资顾问** | 风险问卷打分 + 适当性校验 + 三层配置（SAA/TAA/核心卫星）+ 下滑曲线 + 定投规划 + 调仓成本 + 市场脉搏联动（观点谨慎→权益降配并留痕） | `analysis/asset_allocator.py` `dca_planner.py` `fee_calculator.py` `market_pulse.py` |
| | 投后六维 Dashboard + 周/月检视 + 绩效/回撤归因 + 告警 + 建议留痕与自进化校准 | `client_manager/performance_tracker.py` `review_engine.py` `scripts/learning/` |
| | 客户行为心理画像（10 题问卷 + 情绪/持仓行为 → 6 维偏差 + 沟通策略） | `client_manager/behavioral_profile.py` |
| | 经理对话与人设卡（蒸馏履历/风格/投资范围/定报观点/新闻采访） | `client_manager/manager_persona.py` `manager_dialogue.py` |
| | 定制/批量报告（8 模块 × 3 模板，周报/月报/PPT/Excel/Word/PDF） | `client_manager/report_generator.py` `ppt_report_generator.py` |
| **投资分析** | 量化回测（动量/均值回归/风险平价/股债轮动，真实逐期模拟 + 基准对比） | `analysis/backtest_engine.py` |
| | 多因子暴露（动量/波动/质量/价值/情绪/宏观，缺数据的因子逐条标记 `degraded`） | `analysis/factor_engine.py` |
| | 情景模拟（市场冲击/换仓/利率/通胀/板块领涨/汇率贬值）+ 蒙特卡洛预测（VaR/CVaR） | `analysis/scenario_simulator.py` `fund_predictor.py` |
| | **统一投顾分析编排（v12.7，v12.8 补齐交付层）**：基金三维度（基本信息/业绩/风险）→ 组合四维（收益/波动/回撤/相关性）→ 资产配置（优化接线+适当性）→ 智能投顾（风险偏好+目标），数据贯通、统一风险词表与持仓口径、无净值序列时诚实降级；业绩行带同类中位/排名/样本量，金额型目标从 CLI `--goal` 或 MCP `goal_json` 直达建议 | `analysis/fund_analysis_hub.py` |
| | **季度环比引擎**：经理群体加减仓方向、组合穿透敞口迁移、经理调仓画像、观点情绪迁移 | `analysis/quarterly_diff.py` |
| | 跟仓：两季重仓 diff、镜像组合、跟仓信号、经理变动监控 | `client_manager/manager_follower.py` `maintenance/manager_change_monitor.py` |
| **投资组合** | X 光透视：穿透十大重仓 → 个股 HHI、基金间重叠、经理/公司集中度、风格行业暴露、多样化评分 | `analysis/portfolio_xray.py` |
| | 权重优化：均值方差（Frank-Wolfe）/最大夏普/风险平价/等权 + 有效前沿 + 单资产上限 + 调仓方案（费用/回本） | `analysis/portfolio_enhancer.py` |
| | 目标跟踪：缺口 → 所需年化 → 对数正态达成概率 → 里程碑 → 止盈止损纪律信号 | `analysis/goal_tracker.py` |
| | 本地组合库 + 目标产品池（权重校验/现金余量/提醒线/观点富化），可从知识库读回并一键导入 | `knowledge_base/portfolio_store.py` `watchlist.py` `kb_reader.py` |
| **产品筛选** | 业绩筛选/同类排行/多基金对比/单基详情：净值与 10 个周期收益、申购费率、R1-R5 风险等级，同类分位与样本量一并给出 | `analysis/product_screener.py` `data_collection/product_metrics.py` |
| **数据与运维** | 全量重建/增量更新/新鲜度检测；持仓按报告期归档（`data/holdings_history/`） | `scripts/update_data.py` `data_collection/` |
| | 数据质量审计（计数/重复主键/缺失/交叉覆盖/新鲜度 → 健康分） | `data_collection/data_quality.py` |
| | 实时估值与官方净值（盘中估值失败→回退官方净值页，分 `quality` 标记） | `data_collection/live_fund_data.py` |
| | 外部 MCP 数据桥（源注册/工具发现/类别路由/净值摄取/健康度冷却，未配置静默降级） | `data_collection/mcp_data_bridge.py` |
| | 知识库双向同步（10 类目标，幂等写入 + 失败隔离 + 读回解析） | `knowledge_base/kb_sync.py` `kb_adapters.py` |
| | **发布前一致性闸**：七路对账——版本链 9 处 / MCP 工具注册与文档 / 分发描述版本与工具数 / 模块文档覆盖与入口名真实性 `references/module_map.md` / 元数据路径 / 数据计数，`--strict` 失败即退出 1 | `scripts/consistency_check.py` |

## 统一投顾分析编排（v12.7 编排，v12.8 交付）

四层一条链，口径只在这一层归一（v12.8 起词表的唯一事实源在 `asset_allocator.normalize_risk_level`，hub 层 re-export，dca/量化/推荐等下游同走此表）；单模块照旧可用，别为了"走流程"绕远路。文本模式全链可见：`hub full` 依次给 基金→组合→配置→建议 四段，`hub allocate` 给格式化配置报告而非裸 JSON。

| 层 | 函数 / 命令 | 吃什么 | 给什么 |
|---|---|---|---|
| 基金 | `analyze_fund` · `hub fund <code>` | 基金代码，可选净值序列 | 基本信息 + 10 周期收益与同类分位 + 风险指标 |
| 组合 | `analyze_portfolio` · `hub portfolio '<json>'` | 持仓（`code`/`fund_code`，权重或金额） | 收益 / 波动 / 回撤 / 相关性矩阵 + 穿透 |
| 配置 | `allocate` · `hub allocate` | 金额 + 风险偏好 + 期限 | SAA / 下滑曲线 / 核心卫星 + 优化器权重 + 适当性 |
| 投顾 | `advise` / `full_advisory` · `hub advise` / `hub full` | 风险偏好 + 目标金额与期限 | 配置 + 组合现状 + 目标可行性 + 纪律性建议 |

**路由：先看用户问的是不是一整条链**

| 用户问的 | 走哪条 |
|---|---|
| 这只基金怎么样 | `hub fund`（= products detail + perf_metrics） |
| 我这组合风险大不大 | `hub portfolio`（要个股敞口再追加 `portfolio_xray`） |
| 10 万怎么配 | `hub allocate`（要落地调仓再加 `portfolio_enhancer.rebalance_plan`） |
| 我能不能达成 100 万 | `hub advise`（达成概率来自 `goal_tracker`） |
| 从头到尾给个方案 | `hub full` |
| 只问净值/费率/排名 | 直接 `products detail`，不必过编排层 |

**口径归一只在这层做**：风险偏好走 `normalize_risk_level`（五档 + 中英别名 + C1-C5 + R1-R5；识别不了回落平衡型并标 `normalized: false`），持仓走 `normalize_holdings`（`code`/`fund_code`、百分数/小数、金额三种写法归一到 `{code, weight(0-100), amount}`，只给金额时按金额占比分摊）。下游模块不再各自猜测，也不再出现"积极型"传到配置层匹配不上的事。

**降级要读出来**：没有净值序列时，风险指标与相关性不返回 0，而是 `degraded: true` + 近似口径（区间收益与 R1-R5 等级 / 资产类别先验）；`full_advisory` 任一层降级，结论段照实标注，不能当成精确夏普汇报。

## 能力边界（先判断能不能答，再动手）

| 用户要的是 | 能给吗 | 怎么给 |
|---|---|---|
| 某基金的净值/收益/费率/风险等级 | ✅ | `products detail`，收益一律与同类中位、样本量一起给 |
| "买哪只"式点名推荐 | ⚠️ 有条件 | 只说同类样本内的相对位置 + 复述筛选条件，附风险等级与"非投资建议"；不说"一定涨""该买" |
| 我的持仓怎么样、为什么亏 | ✅ | 先导入（截图/Excel/CSV/Word/PDF/URL）再 `get_advisor_report`；没导入时不能用市场均值冒充客户账 |
| 基金经理怎么看后市 | ⚠️ | 只引用 `manager_views` 原文与其报告期；`chat_with_manager` 是风格化模拟，必须标"人设对话，非本人发言" |
| 全市场持仓、真实换手、资金流向 | ❌ | 库内只有十大重仓披露口径；说清"可见样本内"，不用十大推算全仓 |
| 保证收益、未来涨跌、择时点位 | ❌ | 预测只给概率/区间并连同假设公开；不做短线择时 |
| 持牌投顾意见、代客决策 | ❌ | 明确不替代，未经授权不跟单 |
| 盘中实时价格 | ⚠️ 需用户触发 | 仅 `data live-nav` 时出网；估值失败回退官方净值并标 `quality` |

三条硬规则：**数字来自本次取数**（`data status`/`audit`），不引用文档里的静态规模；
**降级要说出口**（`degraded`/`unmatched`/`—` 分别意味着什么）；**拿不准就说不确定并给核实路径**。

## 数据基线（随 `data status` 变化，勿凭记忆报数）

- 锚定报告期：**2026Q3**（2026 三季报，截止 2026-09-30）；持仓与定报观点是 2026-10-28/29 在披露窗口内采的快照，库内按记录逐条标 `q`，未披露的基金沿用其最近已披露报告期，不整批盖章；本轮全量刷新未重采这两库，也不把旧快照说成新披露
- 规模（2026-12-17 刷新）：基金经理档案 4,423 位 · 产品目录 30,927 只 · 基金公司 162 家
- 持仓：632 只基金的十大重仓（5,929 行；行口径 97% 为 2026Q3，基金口径 594/632＝94% 整只都是本季新披露，剩下的是尚未出三季报的基金沿用其上一季）；两季快照可环比
- 文本：经理定报观点 1,400 条（2026Q3 1,222 + 2026Q2 178，按 基金×报告期 去重，正文按汉字数≥20 过滤）· 经理新闻 1,185 条（新闻 991 / 访谈 193 / 公告 1，2026-12-17 重采前 200 位经理）
- 业绩：21,093 只开放式基金带单位净值（覆盖目录 68.2%，其中 18,911 只有近1年收益、14,021 只有近3年；本轮业绩刷新 20,907 只＝67.6%，余下 187 只沿用 2026-10-29 溯源列），
  申购费率 21,083 只、风险等级 R1-R5 已标准化（R1 981 / R2 5,018 / R3 6,818 / R4 10,064 / R5 7,993，53 行无类型不猜）；
  未进入全市场排行的基金保留空值，筛选与排行只在其有数据的同类样本内进行
- 派生报告按当前日期重跑：质量分与 stale 警告以 `data/data_quality.json` 为准（持仓 50 天、观点 49 天未刷新会标 `stale`，不把旧数据说成新鲜）；一致性闸见 `python -m fund_advisor consistency --strict`
- 分发体积：整包约 8.9 MB / 200 个文件（SkillHub 上限 10 MB / 200 个文件）。产品目录、经理新闻、定报观点三张大表以**文本信封**分发——文件仍是合法 JSON 纯文本（`.json`），正文是 `{"_enc":"zlib+base64","d":"…"}`，`load_json_data()` 透明还原，裸 `open()` 只会拿到 base64 壳；发布前跑 `python clean.py --pack`（`--unpack` 还原缩进明文）

## 参考（按需加载，别一次性读完）

- `references/first-run-walkthrough.md` — **第一次跑必读**：七步 + 每步真实输出 + 这行数字怎么读
- `references/faq-and-antipatterns.md` — **出错或结论反常识时必读**：症状索引 + 14 条反模式 + 已知局限
- `references/api_reference.md` — Python API：编排/组合/分析/投顾/数据五组可直接运行的调用示例
- `references/tool_catalog.md` — 86 个 MCP 工具的完整清单与用途（由 `scripts/gen_tool_catalog.py` 从注册代码生成）
- `references/module_map.md` — 97 个模块的职责与对外入口索引（新增模块必须在此登记，否则一致性闸的「模块文档覆盖」失败）
- `references/eastmoney_api.md` · `references/amac_api.md` — 数据源接口、字段语义与反爬约束
- `references/database_schema.md` — 列式压缩 JSON 结构与各文件主键
- `references/investment_knowledge.md` · `references/style_classification.md` — 配置方法论与风格分类口径
- `references/manager_dialogue_follow.md` — 经理对话与跟仓的蒸馏规则与合规提示
- `references/learning_loop.md` — 建议留痕 → 回填 → 命中统计 → 参数校准
- `CHANGELOG.md` — 版本历史；`USER-GUIDE.md` — 面向使用者的操作手册

## 网络与数据权限

发布前请如实核对这一段（也是安全审计的关注点）：

- **出网范围**：日常分析全部离线读本地 `data/`，只有执行数据重建/刷新/实时净值/知识库同步时才会出网，端点限于公开基金数据源与你自己配置的少数服务：`eastmoney.com`、`1234567.com.cn`（天天基金盘中估值）、`funddb.cn`、`danjuanfunds.com`、`morningstar.cn`、`howbuy.com`、`csindex.com.cn`、`amac.org.cn`、`tushare.pro`；资讯行情 `cls.cn`、`wallstreetcn.com`、`awtmt.com`、`sina.com.cn`、`sinajs.cn`、`qq.com`、`gtimg.cn`、`ifeng.com`；LLM 增强 `deepseek.com`（或你在 `.env` 自配的兼容端点）；知识库 `notion.com`、`yuque.com`、`flomoapp.com`、`ima.qq.com`，思源走本地回环 `127.0.0.1`。
- **不上传任何数据**：客户持仓、导入文件与本地库数据只写 skill 目录内 `data/`，不存在遥测、埋点或第三方回传。
- **子进程**：三处，且都要用户先动手——语音交互调用 Windows 系统 TTS/听写（`powershell` + System.Speech，`--no-tts` 即不起；文本已做单引号转义）；外部 MCP 数据桥只启动你显式注册的命令；月度调度器 `update_scheduler` 用自己的解释器拉起包内 `monthly_updater.py`。默认路径不执行任何子进程。
- **凭证**：`.env` 只支持 `DEEPSEEK_API_KEY`（LLM 增强，可选），外部 MCP 与知识库凭证一律通过环境变量名透传（`FUND_ADVISOR_EXTERNAL_MCP_ENV_*`、`IMA_OPENAPI_*`、`YUQUE_TOKEN` 等），包内不写死、不明文落盘，日志不落 key。
  这条由机器守着：`scripts/secret_scan.py` 扫全部交付文本的密钥形态（`sk-`/`Bearer`/`AKIA`/JWT/32 位 hex 赋值），
  命中即 `check` 报 `[FAIL] 密钥形态`、`clean.py --check` 退出 1；报告只回显掩码（前 3 + 后 3），不会把密钥本身打进日志。
- **写入位置**：运行期产物（`nav_cache.db`、`data_quality.json`、摄取留痕、报告）写在 `data/` 或用户指定输出目录；二进制交付物（docx/pdf/pptx/png）禁止落进 skill 包内。
- **URL 沙箱**：`import_holdings_url` 仅允许 http/https + 基金平台白名单域名，拒绝内网地址与文件协议。

## 目录速查

```
scripts/
├── analysis/          # 投顾/配置/回测/因子/情景/预测/透视/脉搏/优化/目标/quarterly_diff/product_screener
├── client_manager/    # 持仓导入/对话/报告/告警/行为画像/经理对话与跟仓/语音
├── data_collection/   # 采集与重建/净值缓存/报告期/持仓历史/质量审计/实时数据/MCP 桥/产品业绩
├── knowledge_base/    # 知识库双向同步、目标产品池、组合录入
├── learning/          # 自进化学习闭环
├── maintenance/       # 增量/全量更新、调度、经理变动监控
├── multi_source/      # 多源注册基类（各 *_provider.py 的公共骨架）
├── fund_advisor_paths.py   # 路径 + 列式解码 + 报告期反查 + skill_version()
├── consistency_check.py    # 发布前一致性闸（v12.6 起，v12.8 扩为七路对账）
└── data_ops.py        # 数据运维 CLI
mcp_server.py          # MCP Server（86 工具）      __main__.py  # python -m fund_advisor
data/                  # 本地库 + 季度快照 + 审计与新鲜度报告
tests/                 # pytest（python -m fund_advisor test）
```

## 常见问题

只列影响能不能开工的四条，完整症状索引见 `references/faq-and-antipatterns.md`：

- **查询返回"未找到"**：数据是占位骨架 → `python scripts/update_data.py full`（零依赖重建，4–10 分钟）
- **MCP 启动失败**：`pip install mcp`；86 工具注册依赖该包，CLI 与 Python API 不依赖
- **环比报"缺少上一季快照"**：`data/holdings_history/` 只有一季时属正常——本季刚建基线，下季刷新后即可对比
- **`hub` 结论标了 `degraded`**：没给净值序列，风险指标与相关性是按区间收益和资产类别先验估的——要精确值先 `data live-nav` 或导入净值序列，别把近似口径当精确夏普讲

## 免责声明

> 本工具仅供学习与研究参考，不构成任何形式的投资建议。预测为概率而非承诺，历史业绩不代表未来收益。
> 十大重仓为定期报告披露口径，穿透与环比结论是可见样本内的统计。投资有风险，决策需谨慎。
