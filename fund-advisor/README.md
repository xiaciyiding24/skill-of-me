# fund-advisor v12.9.1

> 基金投资智能顾问 — 口语化对话 / 专业投顾建议 / 组合配置与优化 / 季度持仓环比 / 投资目标跟踪 / 量化分析 / 外部 MCP 数据接入 / 自进化学习



## 零依赖:core skill 只需 Python 3.8+

本 skill 是公开分发的，每个人用自己的 DeepSeek key（或换其他 OpenAI 兼容端点）。

```bash
# 1. 复制模板
cp .env.example .env       # macOS / Linux
copy .env.example .env     # Windows PowerShell

# 2. 编辑 .env，填入你自己的 key
DEEPSEEK_API_KEY=sk-你的key
```

- key 从 [DeepSeek 控制台](https://platform.deepseek.com/api_keys) 申请
- `.env` 不随交付包分发（包内只有 `.env.example`）；本地自配后请自行纳入你的版本控制忽略规则
- **不填也能跑**：量化分析等需要 LLM 的功能会走 OFFLINE 占位模式，其它功能（数据查询、风格匹配、持仓导入）完全可用
- 切换其他模型：编辑 `scripts/llm_providers.py`，支持 9 大国产模型（DeepSeek / 通义 / 智谱 / Kimi / 豆包 / 混元 / 星火 / 小米 / MiniMax）+ 自定义 OpenAI 兼容端点


## 一句话介绍

一个**完全独立运行**的基金投资智能顾问 skill：内置 4,423 位基金经理档案、162 家公司、30,927 只基金产品、632 只基金的十大重仓（2026 三季报口径）、1,400 条经理定报观点、1,185 条经理新闻，9 维量化信号模型、对话引擎、MCP Server（86 个工具）、9 大国产大模型适配层；产品库带全市场净值与 10 个周期收益，可直接筛选与排行。

v12.9 是一轮**全量数据刷新 + 采集链加固 + 全包结构对账**：经理 4,423 / 产品 30,927 / 公司 162 / 新闻 1,185 于 2026-12-17 重建，产品 31 列在重建时按 `code` 回填业绩与档案（21,093 只带净值、18,911 只近1年、14,021 只近3年、21,083 只申购费率；本轮业绩刷新 20,907 只＝67.6%）；持仓 632 只基金 / 5,929 行与 1,400 条定报观点沿用 2026 三季报采集快照，不重采也不伪造新报告期。新闻链修掉响应形状假设与整批炸掉的隐患（逐经理隔离），月度更新与全量链统一走 `ManagerNewsCollector`（扁平 schema + 信封态 `write_json_data`），月度观点去重连同存量；`update_meta` 的 holdings 改记基金数、行数另记 `holdings_rows`。性能侧是等价快路径：列式等长列 `dict(zip)` 解码、LRU 容量 5→8、产品筛选/详情分位与排名改二分、`write_json_data` 无缩进真正 minify——返回值与语义不变，86 个 MCP 工具与 97 个模块不变。收尾把版本链 9 处、4 处分发描述、元数据统计与 features/changelog、SKILL / USER-GUIDE / CHANGELOG / database_schema / FAQ / 手把手的当期数字与实测输出、质量/新鲜度/更新历史派生报告一次对齐，发布前七路一致性闸全绿。

v12.8 是一轮**编排层交付质量与口径收尾**：统一投顾分析编排层（v12.7 落地）的文本输出对齐它已经算出的数据——`hub fund` 业绩行带同类中位/排名/样本量（对齐"收益一律与同类中位、样本量一起给"的承诺），`hub portfolio` 的穿透行不再裸打 Python 列表并补上未匹配基金与多样化评分，`hub allocate` 文本模式给格式化配置报告（SAA/核心卫星/优化状态/适当性）而非裸 JSON，`hub full` 文本模式依次露出 基金→组合→配置→建议 四段。金额型目标真正接进所有入口：CLI `--goal 1000000`（或 `名称:目标:当前:截止日`）与 MCP `get_smart_advice`/`run_full_advisory_tool` 的 `goal_json` 参数，deadline 缺省按 `--years` 起算。风险词表统一收尾：`normalize_risk_level` 下沉到 `asset_allocator` 作唯一事实源（hub 层 re-export），dca_planner 不再对"激进型"直接报错、fund_quant_analyzer 与 portfolio_recommender_v2 不再把"成长型/进取型"静默按默认档处理、user_profile 的 aggressive 对齐进取型、build_allocation_plan 的回落会写明识别失败。另有：`view_collector` 的 requests/PyPDF2 改延迟导入（离线路径零 pip 依赖）、一致性闸从六路扩到七路（新增"模块文档入口名真实性"，修掉 module_map 15 处入口名漂移）、删除 macro_analyzer 两个无引用的死函数、README 量化信号维度口径 7→9 修正。

历史版本 v12.4 曾是一轮**按评测与安全报告做的收敛**，重心在"结论会不会错"而不是加功能：
数据侧把产品目录与定报观点的采集链修好——全量重建不再把两万余只基金的业绩列抹回 5 列
（`fetch_all_products` 现在按 code 回填非核心列），定报观点解析修掉五个连环问题
（`_extract_section` 在 staticmethod 里引用 `self` 抛 NameError、被 `except Exception: pass` 静默吞掉，
标题变体「报告期内基金投资策略和运作分析」漏配，章节终止符把"增长率为-8.45%"当成第 5 章拦腰截断，
目录页的「简要展望 ……… 13」点线被当成正文入库），
`--limit` 也不再被存量记录数二次截断成"待采 21 只、实际采集 0 只"。
正文合格与否改判汉字数（≥20）而不是字符数——60 个点也是"够长"，一句 45 字的真段落反而被丢。
第一版只是**剪掉点线再看字数**，而目录页把后面几节的标题一起列着，剪完仍剩六七十个汉字，照样过闸门；
改成"命中处有点线＋页码就整段作废、换下一个候选"。存量的 91 条 2026Q2 目录残影按同一规则清掉（56 条清完没有任何正文，删除）。
修完再采，定报观点从 418 条涨到 1,400 条（2026Q3 1,222 + 2026Q2 178，本轮 818 只基金取到 663 只、81%），
库里再无整段点线。
写盘留下的 `fund_products.json.bak`（8.5 MB 明文旧副本）不再随包分发：压缩分发路径写完即删，
`clean.py` 也补了 `*.bak` 规则。
分析侧修了一个会误导人的口径：十大重仓里没有上一季披露记录的基金，`added` 恒等于全部重仓、
换手恒为 100%，现在它们不进换手排名，输出里明写"另有 N 只缺上一季记录"。
安全侧新增 `scripts/secret_scan.py` 密钥形态扫描并接进 `check` 与 `clean.py --check`（命中即失败，
只回显掩码），并清掉了 CHANGELOG 里残留的一枚真实 DeepSeek key。
文档侧补了 `references/first-run-walkthrough.md`（七步 + 每步真实输出与读法）、
`references/faq-and-antipatterns.md`（症状索引 + 14 条反模式 + 已知局限）和 SKILL.md 的「能力边界」表。

v12.6 是一轮**结构对账与缺口补全**：新增 `scripts/consistency_check.py` 与 `python -m fund_advisor consistency`（`--json` / `--strict`），一次校验版本链、MCP 工具注册与文档清单、`_meta.json` 引用的模块与数据路径、质量报告/新鲜度报告/更新历史的数据计数；任一漂移即报出具体条目并以退出码 1 失败。同时修掉质量报告中持仓文件行数写成 0、更新历史末条产品数与交付量不符、USER-GUIDE 工具表缺四个量化回测类工具、知识库页脚写死 v11.0、`clean.py --check` 自身产生 pyc 残留等一致性问题，并清理 README / 元数据里已退役文件与过期版本口径。底层行情数据仍锚定 2026 三季报（2026-10-29 刷新），未伪造新净值；派生审计报告按当前日期重跑，过期警告如实呈现。

v12.5 把三张大表从 `.json.gz` 改成**文本信封**：实测上传通道按扩展名把 `.gz` 判成二进制整批拒收
（"不支持的文件类型: fund_products.json.gz"），而明文 minify 后 12 MB、整包 17.3 MB 又越过 10 MB 上限。
信封是 `{"_enc":"zlib+base64","d":"…"}`——文件仍是合法 JSON 纯文本、纯 ASCII，数据一条不砍，
当时整包 8.29 MB / 不到 200 个文件（v12.9 刷新后为 8.92 MB / 200 个文件）。读取侧 `load_json_data()` / `data_loader.load_json` 透明还原；
`clean.py` 的 `--gz/--ungz` 换成 `--pack/--unpack`，`--check` 现在把任何 `.gz` 残留当不合格。
写入侧 `write_json_data(pack=…)` 按盘上形态回写，顺手清掉历史 `.gz` 副本；
`resolve_data_file()` 的"明文优先、压缩回退"双形态解析随之退役——磁盘上只剩一种形态。

v12.3 给产品库补齐了**业绩数据**：用东方财富公开排行接口一次采到 20,678 只开放式基金的单位净值、近 1 周到近 3 年共 10 个周期收益、申购费率与成立日期，合并进 `data/fund_products.json`（当时口径：覆盖目录 73.4%；其中约 1.84 万只有近1年收益，新基金上市未满 3 年的周期留空；当期数字见下表），并把 `risk_level` 从一整段"风险收益特征"长文改成 R1-R5 标准等级（长文移到 `risk_return_profile`）。
在此之上新增**产品筛选引擎**：`screen`（收益/费率/风险/关键词过滤 + 同类分位）、`rank`（分类型排行榜与同类中位数）、`compare`（多基金逐周期对比）、`detail`（单基详情 + 同类排名），对应 4 个新 MCP 工具（注册数 77→81）与 `python -m fund_advisor products` CLI；没有业绩数据的基金不参与排名，不拿 0 冒充缺失。

v12.2 把数据锚到 2026 三季报（报告期 2026-09-30），并新增**季度持仓环比**：两季快照之间，经理群体在加/减哪些个股（`get_cross_fund_moves`）、我的组合穿透后迁徙了什么（`get_portfolio_drift`）、某位经理本季动了什么（`get_manager_change_activity`）、观点情绪怎么漂移（`get_quarterly_review`）。同时按 SkillHub / Agent Skills 规范收紧了技能元数据，并把联网与子进程行为写成明确清单（见下文「网络与数据权限」）。

**任意 agent 拿到这个目录，几条命令就能跑起来**：

```bash
python clean.py            # 上传/打包前清理（__pycache__/pyc、nav_cache、reports）
python -m fund_advisor check    # 自检
python -m fund_advisor consistency --strict  # 发布前一致性校验
python scripts/update_data.py full   # 首次联网重建数据（零依赖约 4 分钟）
```

没有安装脚本：core skill 零依赖，进入目录直接 `python -m fund_advisor <子命令>` 即可。

## 30 秒上手

第一次跑、想知道每条命令**会打印什么**：跟着 `references/first-run-walkthrough.md` 走七步，每步都附真实输出与读法。
卡住了（报错、结果反常识）：`references/faq-and-antipatterns.md`——症状索引、14 条反模式、已知局限。

```bash
# 1. 一键自检 — 看环境是否就绪
python -m fund_advisor check

# 2. 发布前一致性校验（版本/工具/描述/模块覆盖与入口名/元数据/数据计数 七路对账）
python -m fund_advisor consistency --strict

# 3. 作为 MCP Server（stdio 协议）
python -m fund_advisor mcp

# 4. 跑全部测试
python -m fund_advisor test

# 5. 数据质量审计 + 实时净值
python -m fund_advisor data audit --json
python -m fund_advisor data live-nav 001924 --days 60

# 6. 🆕v12.3 产品筛选/排行/对比（离线，读本地业绩列）
python -m fund_advisor products screen --type 股票 --min-1y 20 --limit 10
python -m fund_advisor products detail 110022
#    数据刷新（联网约 30 秒，仅刷新产品业绩列）
python -m fund_advisor products update

# 7. 🆕v12.2 季度持仓环比（需 data/holdings_history/ 有两季快照）
python -m fund_advisor quarterly review
python -m fund_advisor quarterly drift --funds 001924:60,017424:40 --json

# 8. 🆕v12.7 统一投顾分析（四模块数据贯通）
python -m fund_advisor hub fund 001924
python -m fund_advisor hub portfolio '[{"code":"001924","weight":60},{"code":"017424","weight":40}]'
python -m fund_advisor hub advise --risk 平衡型 --amount 100000 --years 5
python -m fund_advisor hub advise --risk 平衡型 --years 10 --goal 1000000   # 🆕v12.8 金额型目标
python -m fund_advisor hub full --risk 成长型 --amount 200000 --funds 001924,017424
```

可执行命令清单：

| 命令 | 作用 |
|------|------|
| `python -m fund_advisor mcp` | 启动 MCP Server（stdio 协议） |
| `python -m fund_advisor check` | 自检：依赖/数据/配置 |
| `python -m fund_advisor consistency` | 🆕v12.7 发布前一致性校验（七路对账，--json / --strict） |
| `python -m fund_advisor test` | 跑全部测试 |
| `python -m fund_advisor voice` | 语音/文本交互（`--text` 打字 / `--no-tts` 静音） |
| `python -m fund_advisor kb` | 知识库同步 CLI（add-target/list-targets/sync） |
| `python -m fund_advisor mcp-bridge` | 外部 MCP 数据桥 CLI（check/list/add/remove/connect/query/nav） |
| `python -m fund_advisor data` | 数据运维（status/audit/refresh/update/live-nav） |
| `python -m fund_advisor products` | 🆕v12.3 产品筛选/排行/对比（screen/rank/compare/detail/update） |
| `python -m fund_advisor hub` | 🆕v12.7 统一投顾分析（fund/portfolio/allocate/advise/full） |
| `python -m fund_advisor quarterly` | 🆕v12.2 季度环比（review/moves/drift/activity/sentiment） |
| `python -m fund_advisor version` | 显示版本 |

## 三种部署模式

### 零依赖:core skill 什么都不装

```bash
git clone <repo>            # 或下载 zip
cd fund-advisor
python -m fund_advisor check    # 自检
python -m fund_advisor mcp      # MCP Server
```

如需 pip 安装后使用 console 脚本:

```bash
pip install -e .                # 可选，core 不装也能跑
fund-advisor mcp
```

## 零依赖 / 零配置

**core skill 什么包都不装**。可选增强包共四类，不装都能跑（对应功能自动降级）：`mcp`（MCP Server 的 86 工具装配）、`requests` + `PyPDF2`（联网采集定报观点/刷新数据，采集器内延迟导入）、`python-dateutil`（投后跟踪的周期日期计算，缺失回退简化口径）。数据刷新至 2026-12-17（重仓与观点沿用 2026 三季报采集快照，报告期 2026-09-30）；包内已含 4,423 位经理、162 家公司、30,927 只产品、1,400 条经理观点、1,185 条经理新闻，所有量化分析、对话、查询、统计功能都不需要联网。想核对现场数字用 `python -m fund_advisor data status`，别信任何文档里的静态数字（包括本文件）。

只有"接入 LLM 做智能对话"才需要 API Key（可选）：

```bash
# 设置环境变量
export DEEPSEEK_API_KEY=sk-your-key-here
# 或编辑本地 .env 文件（模板为 .env.example，不随包分发真实凭证）

# 验证
python -c "from analysis.config import is_offline_mode; print('offline' if is_offline_mode() else 'online')"
```

## 主要能力

| 能力 | 入口 | 说明 |
|------|------|------|
| 智能对话 | `ClientManager().chat(user_id, message)` | 17 类意图识别 + 情感回复 + 口语化 |
| 持仓导入 | `HoldingsImporter().import_from_*` | 截图OCR / Word / PDF / Excel / CSV / URL |
| 量化分析 | `FundQuantAnalyzer().analyze_fund(code)` | 9 维信号：均线偏离/RSI/布林带/动量/波动率/趋势/最大回撤/夏普比率/持仓集中度 |
| 基金对比 | `ComparisonEngine().compare_managers([...])` | 横向对比 + 归一化走势图 |
| 组合推荐 | `PortfolioRecommenderV2().recommend_portfolio_v2(...)` | 5 套餐 × 多维度推荐 |
| 基金经理话术 | `FundAdvisorSpeech().ask(question, manager_name=...)` | 基于经理档案数据 + 模板生成第一人称口吻回复 |
| 用户画像 | `UserQuantitativeAssessment().assess_investment_profile(...)` | 8 维量化评估 |
| 心态跟踪 | `EmotionalTracker().record_emotion(...)` | 投资情绪记录 + 趋势分析 |
| 止盈止损 | `AlertSystem().daily_check(...)` | 阈值告警 + 历史回看 |
| 资产配置 | `build_allocation_plan(...)`（asset_allocator） | 问卷打分/SAA/下滑曲线/核心卫星/优化器/适当性 |
| 投后检视 | `ReviewEngine().weekly/monthly_review(...)` | 六维Dashboard + 归因 + 告警 + 检视日 |
| 指标分析 | `perf_metrics.compute_all_metrics(...)` | 夏普/索提诺/卡玛/IR/Beta/滚动指标 |
| 🆕 统一基金分析 | `fund_analysis_hub.analyze_fund(code)` | 基本信息 + 业绩表现 + 风险指标三维度（无净值序列时按区间收益与风险等级诚实降级） |
| 🆕 统一组合分析 | `fund_analysis_hub.analyze_portfolio(holdings)` | 收益/波动/回撤/相关性矩阵 + 持仓穿透，一次评估 |
| 🆕 统一配置与投顾 | `fund_analysis_hub.allocate()` / `advise()` / `full_advisory()` | 风险词表归一 + 优化器接线 + 适当性；消费风险偏好与目标的端到端投顾 |
| 自学习 | `LearningEngine().log_advice/calibrate(...)` | 建议留痕→回填→校准→策略进化 |
| 数据质量 | `python -m fund_advisor data audit --json` | 计数/重复主键/缺失文件/交叉覆盖/新鲜度/健康分 → `data/data_quality.json` |
| 实时净值/估值 | `python -m fund_advisor data live-nav 001924` | 盘中估值 + 官方净值；估值不可用回退详情页；可写 nav_cache + 溯源 |
| 数据运维 | `python -m fund_advisor data status/refresh/update` | 状态、持仓归档、新鲜度、在线增量/全量更新 |
| 🆕 群体动作 | `quarterly_diff.cross_fund_moves()` | 两季之间被最多基金增持/减持/新进/剔除的个股 |
| 🆕 组合环比 | `quarterly_diff.portfolio_drift(funds)` | 穿透敞口迁移、可见换手、集中度 HHI 与重叠度变化 |
| 🆕 经理调仓画像 | `quarterly_diff.manager_activity(manager_name=...)` | 按经理聚合的换手率与动作标签（只描述，不指令） |
| 🆕 观点迁移 | `quarterly_diff.sentiment_shift()` | 定报观点按报告期的情绪净分与主题热度迁移 |

MCP 工具共 **86 个**，完整清单（含每个工具的一行说明）见
[references/tool_catalog.md](./references/tool_catalog.md)；该清单由
`python scripts/gen_tool_catalog.py` 从 `mcp_server.py` 反查生成，不与代码同步就会报错，
所以这里不再手抄一份容易过期的列表。

Python API 用法见 [references/api_reference.md](./references/api_reference.md)，
触发场景与能力地图见 [SKILL.md](./SKILL.md)。

## 数据文件

> **v12.9 全量刷新后的真实数据态**：经理/公司/产品/业绩/新闻于 2026-12-17 重建（产品净值日以 2026-12-16 为主）；重仓与定报观点沿用 2026 三季报（2026-09-30）在 2026-10-28/29 采的快照，本轮未重采。派生审计/新鲜度/更新历史报告已按当前日期重跑，持仓 50 天、观点 49 天未刷新会如实标 `stale`。
> **体积**：整包约 8.9 MB / 200 个文件（上限 10 MB / 200 个文件）。产品目录、经理新闻、定报观点三张大表以**文本信封**分发——文件仍是 `.json` 纯文本（合法 JSON、纯 ASCII），正文是 `{"_enc":"zlib+base64","d":"…"}`，`load_json_data()` 自动还原，调用方无感；
> 数据刷新后若要重新发布，跑 `python clean.py --pack` 打包（`--unpack` 还原缩进明文），`python clean.py --check` 查残留。
> 若获取的是轻量化分发版（占位骨架），首次使用前运行 `python scripts/update_data.py full` 联网重建（零依赖约 5 分钟）。
> 上传超 10 MB 限制时：备份真实数据到包外 → 换占位骨架 → 元数据回退分发态 → `python clean.py`。
> 三季报披露截止日是 10-31（现已过窗口），采集快照里未披露的基金仍保留其最新可得报告期（逐行标 `quarter`），不做统一贴标、不冒充收官全量。
> v12.5 弃用 `.json.gz`：上传通道按扩展名把 `.gz` 判成二进制整批拒收（"不支持的文件类型"），信封是唯一兼顾零二进制与 10 MB 上限的形态。

| 文件 | 内容 | 数量 | 大小 |
|------|------|------|------|
| `data/fund_managers_distilled.json` | 基金经理档案（旧版列式 `_f:"c"` + `c` 列名 + `d` 行，25 列；2026-12-17） | 4,423 | 2.3 MB |
| `data/fund_companies_distilled.json` | 基金公司档案（同列式，6 列；2026-12-17） | 162 | 56 KB |
| `data/fund_products.json` | 基金产品目录（新版列式 31 列；R1-R5 全量，21,093 只带净值、18,911 只有近 1 年、14,021 只有近 3 年、21,083 只带申购费率；规模/投资目标等深度档案仅约 500 只重点基金有；信封态，解包后 8.7 MB） | 30,927 | 1.6 MB |
| `data/holdings_database.json` | 全市场经理现任基金十大重仓（632 只基金、5,929 行股票级明细，v7.2 紧凑 h/m 格式；每行带自己的 `q`，97% 为 2026Q3；采集快照 2026-10-28） | 632 | 256 KB |
| `data/manager_news.json` | 经理新闻/访谈/公告（新闻 991 / 访谈 193 / 公告 1；2026-12-17 重采前 200 位经理；信封态，解包后 0.6 MB） | 1,185 | 24 KB |
| `data/manager_views.json` | 经理定报观点摘录（view_collector.py 按报告期增量采集并去重，2026Q3 1,222 条 + 2026Q2 178 条；正文按汉字数 ≥20 过滤，信封态，解包后 3.5 MB；采集快照 2026-10-29） | 1,400 | 1.4 MB |
| `data/external_data.json` | 基金评级 + 分析 + 盈利概率（需单独采集） | 0（占位） | 0 KB |
| `data/data_quality.json` | 数据质量审计（计数/重复/缺失/覆盖/新鲜度/健康分） | — | 2 KB |
| `data/holdings_history/2026Q2.json` | 持仓季度快照（环比基线） | 211 只基金 | 88 KB |
| `data/holdings_history/2026Q3.json` | 持仓季度快照（当期） | 632 只基金 | 281 KB |
| `data/style_profiles.json` | 风格画像 | 6 类 | 1 KB |

### 数据质量与实时净值

```bash
python -m fund_advisor data status            # 数据新鲜度/更新次数
python -m fund_advisor data audit --json      # 质量报告 data/data_quality.json
python -m fund_advisor data refresh           # 持仓归档 + 新鲜度 + 质量重跑
python -m fund_advisor data update            # 在线增量更新（--full 全量）
python -m fund_advisor data live-nav 001924 --days 60   # 估值/官方净值 + nav_cache
python scripts/data_collection/view_collector.py --quarter 2026Q3  # 按报告期补观点库
```

质量报告字段：`status/score/counts/duplicates/coverage/freshness/issues`。
盘中估值与官方净值分字段、分质量标记；估值接口不可用时只回退官方净值页，不伪造实时净值。

**报告期口径**（`scripts/data_collection/report_period.py`）：一季报 4-30、半年报 8-31、
三季报 10-31、年报次年 3-31 披露完毕。`latest_completed_quarter()` 只返回披露窗口已闭合的季度，
窗口内的季度标 `in_progress`，因此"数据到 Q3"指的是 Q3 已披露部分，不等所有基金交完卷。

## 目录结构

```
fund-advisor/
├── fund_advisor/                 # 统一入口包（__main__ / bootstrap）
├── SKILL.md                      # skill 描述与触发词（frontmatter + 能力地图）
├── README.md                     # 本文件
├── CHANGELOG.md                  # 变更日志
├── pyproject.toml                # Python 打包 + console_scripts（core 零依赖）
├── pytest.ini                    # 测试配置
├── _meta.json                    # skill 元数据（含 MIT license 声明）
├── .skillhub.json                # SkillHub 发布清单
├── .claude-plugin/plugin.json    # Claude Code 插件清单
├── mcp_server.py                 # MCP Server 入口（86 个工具）
├── scripts/
│   ├── analysis/                 # 量化/配置/透视/脉搏/季度环比/投顾
│   ├── client_manager/           # 对话/持仓导入/报告/语音/行为画像
│   ├── data_collection/          # 采集/重建/缓存/质量/实时数据/MCP 桥
│   ├── knowledge_base/           # 知识库互联/目标产品池/组合录入
│   ├── learning/                 # 自进化学习闭环
│   ├── maintenance/              # 增量/全量更新、经理变动监控
│   ├── multi_source/             # 多源注册基类（各 *_provider.py 的公共骨架）
│   ├── data_ops.py               # 数据运维 CLI
│   ├── consistency_check.py      # 发布前一致性闸（v12.6 起，v12.8 扩为七路对账）
│   ├── gen_tool_catalog.py       # 工具清单生成器（发布闸依赖）
│   ├── secret_scan.py            # 密钥形态扫描（check / clean.py --check 调用）
│   └── fund_advisor_paths.py     # 统一路径 + 列式解码 + 持仓归一化
├── references/                   # first-run-walkthrough / faq-and-antipatterns / tool_catalog（生成）/ module_map / api_reference 等
├── data/                         # 本地 JSON 数据库 + 快照 + 审计与溯源文件
├── assets/                       # 静态资源占位（交付包禁二进制）
└── tests/                        # 单元测试（含发布闸）
```

## 网络与数据权限

技能包会联网，也会起子进程，但范围有限且都能核对：

- **出网范围**：日常分析全部离线读本地 `data/`。只有执行数据重建/刷新/实时净值/知识库同步时出网，
  端点是公开基金数据源（`eastmoney.com`、`1234567.com.cn`、`funddb.cn`、`danjuanfunds.com`、
  `morningstar.cn`、`howbuy.com`、`csindex.com.cn`、`amac.org.cn`、`tushare.pro`）、公开资讯行情
  （`cls.cn`、`wallstreetcn.com`、`awtmt.com`、`sina.com.cn`、`sinajs.cn`、`qq.com`、`gtimg.cn`、
  `ifeng.com`）、LLM 端点（`deepseek.com` 或你自配的兼容端点）和你注册的知识库
  （`notion.com`、`yuque.com`、`flomoapp.com`、`ima.qq.com`；思源走本地 `127.0.0.1`）。
- **不上传任何数据**：没有遥测、没有埋点、不会把本地持仓或导入文件发往任何地方。
- **子进程**：三处，且都要用户先动手——语音交互调 Windows 系统 TTS/听写（`powershell` + System.Speech，
  `--no-tts` 即不起）、外部 MCP 数据桥（只启动你显式注册的命令）、月度调度器（用自己的解释器拉起包内
  `monthly_updater.py`）。默认路径不执行任何子进程。
- **凭证**：只从环境变量 / `.env` 读取（`DEEPSEEK_API_KEY`、`FUND_ADVISOR_EXTERNAL_MCP_ENV_*`、
  `IMA_OPENAPI_*`、`YUQUE_TOKEN` 等），不写入包内文件、不进日志、不外传；外部 MCP 源注册表
  `data/mcp_sources.json` 只存命令与 env 变量名。
- **写入位置**：`data/`（数据库、快照、缓存、留痕）、`reports/`（生成物）、`nav_cache.db`。
  测试与运行产物应通过 `--data-dir` / 环境变量指到包外，不污染分发目录。
- **URL 导入沙箱**：只允许 http/https + 基金平台白名单域，拒绝内网地址与文件协议。

## 运行测试

```bash
pip install pytest
python -m pytest tests/ -v
```

**全部通过**（跨平台 CI：Windows × Python 3.11）。文档里的数据基线、工具数、版本链由
`tests/test_v122_docs.py` 反查真实数据与代码，写错数字会直接红。

## 故障排查

| 症状 | 原因 | 解决 |
|------|------|------|
| `python: command not found` | 未装 Python | 安装 Python 3.8+，macOS：`brew install python@3.11`，Win：从 python.org 下载 |
| `mcp` 包缺失 | 未装依赖 | `pip install mcp`（1.x 的 FastMCP 与 2.x 的 MCPServer 都能装配） |
| MCP 工具列表为空 | mcp 包未装，或装的是不兼容的预发布版 | `pip install -U mcp`，再 `python mcp_server.py` 看是否报缺包 |
| 截图 OCR 失败 | 未装 Tesseract | 见 [OCR 配置](https://github.com/UB-Mannheim/tesseract/wiki) |
| `quarterly` 报"缺少上一季快照" | 只归档了一季持仓 | 跑两次 `data refresh`（或保留 `holdings_history/` 两季文件）后再看 |
| 观点环比只有一季 | 观点库当季记录少 | `python scripts/data_collection/view_collector.py --quarter <报告期>` 增量补采（断点续采，每 50 条落盘） |
| `[FAIL] 密钥形态` | 包内文本出现密钥形态字符串 | 按掩码定位文件，把真实 key 移回 `.env`/环境变量；`scripts/secret_scan.py` 只回显前 3 后 3，不会外泄原值 |

## 安全说明

- **数据 100% 本地**：所有基金经理/公司/持仓数据存 `data/`，不上传云端
- **API Key 只走环境变量 / `.env`**：包内不写入、不缓存、不提交（见「网络与数据权限」）
- **密钥形态有机器闸**：`scripts/secret_scan.py` 扫全部交付文本（`sk-`/`Bearer`/`AKIA`/JWT/32 位 hex 赋值），
  命中就让 `python -m fund_advisor check` 报 `[FAIL]`、`clean.py --check` 退出 1；命中项只回显掩码，
  模板值（`sk-your-key-here`、连续重复字符）不误报。回归由 `tests/test_no_secrets.py` 守住。
- **截图/Word/PDF 上传后立即处理**：处理完不入库，除非用户指定 `client_id`
- **不构成投资建议**：本工具仅供辅助研究，投资决策由用户自行承担

## 许可证

MIT — 许可证标识见 `SKILL.md` frontmatter 与 `_meta.json` / 插件清单的 `license` 字段（交付包禁无扩展名文件，不随包附 `LICENSE` 实体）

## 贡献

欢迎提交 Issue / PR。修改前请：

1. 跑 `python -m fund_advisor test` 确认全绿
2. 新功能补测试
3. 改了 MCP 工具后跑 `python scripts/gen_tool_catalog.py` 重新生成工具清单
4. 公开 API 变更请更新 `SKILL.md` 与 `references/api_reference.md`
