# 基金经理风格复刻师（技能包）

面向投资研究、财富管理与基金从业者的基金经理研究专家：把知名经理的投资风格、投资目标、代表性重仓与话术沉淀成可复用的画像，并用第一人称口吻答疑、分析与构建风格参考组合。

- **版本**：6.4.1
- **内置画像**：99 位知名经理（公募明星 32 / 私募百亿 20 / QDII海外 15 / 当红经理 32）
- **市场索引**：4,418 位公募基金经理（东方财富公开数据，缓存于 2026-12-08）
- **语言一致性（P0）**：自动检测用户输入语言并严格同语言响应（中文、英文及其他 13 种语言与混合场景），完整规范见 `references/language-policy.md`
- **能力链**：名单管理 → 重仓/业绩/季报抓取 → 风格蒸馏 → 第一人称答疑 → 能力/风险/风格量化 → 表格导出
- **MCP**：12 个只读工具，覆盖种子检索、名单/档案、经理对比、量化指标与运行状态
- **运行方式**：Python 3.9+；`requests`/`openpyxl` 可选，缺失时直接回退 urllib/CSV，不自动安装

> 所有内容仅供学习与辅助参考，不构成投资建议。知识库画像是公开资料提炼，不是实时持仓；实时数据以抓取结果为准。种子画像数据截至 2026-09-16。
> 第一人称回答仅是经理风格模拟，不代表经理本人观点，也不能冒充其最新言论。

## 目录结构

```
skill-my-fund-manager/
├── .codebuddy-plugin/plugin.json       # 清单：Agent 入口、版本与合规字段
├── .mcp.json                           # 只读 MCP Server 声明（stdio）
├── SKILL.md                            # 唯一执行契约：边界 + 主循环 + 路由 + 命令 + 输出
├── agents/my-fund-manager.md           # Agent 人设、执行原则与合规底线
├── scripts/                            # 抓取、蒸馏、量化、导出、MCP 等 25 个运行脚本
│                                        #   （含 _common.py 共享模块与 mcp_server.py，
│                                        #     目录中另有 4 个 upgrade_seed_* 一次性迁移脚本，不入包）
├── references/                         # 语言规范、玩法、数据源、数据结构、排错（按需加载）
├── data/                               # 种子库 + 公募索引（其它运行期数据不入包）
├── tests/                              # pytest 回归与技能合规测试
├── README.md
├── CHANGELOG.md
├── build_skill_package.py              # 技能上传包构建（开发期，不入包）
├── runtests.py / conftest.py / pytest.ini
└── clean.py                            # 上传前清理（开发期，不入包）
```

当前为**平铺技能交付形态**：`SKILL.md` 位于目录根部，由平台直接发现；`plugin.json` 只声明 Agent 入口与版本，不含 `skills` 字段，也不随包附带 `avatars/`。`build_skill_package.py` 产出的上传包保持同样的平铺结构。

### 文档分工

- 使用技能或修改行为时，以 `SKILL.md` 为准；不要从 Agent 或 README 复制出一套不同命令。
- 调整人设与合规时修改 `agents/my-fund-manager.md`；具体玩法、Prompt、端点、字段和排错分别放入 `references/`。
- README 只保留安装、上手、交付与测试；历史变化放入 `CHANGELOG.md`。
- 修改数字、版本或 CLI 后，同步所有受影响文档并运行合规测试，避免口径漂移。

## 快速开始

在技能根目录执行，三步走完最小闭环：

```bash
# 1) 查看/导入知名经理种子库（共 99 条；同名条目限制见 SKILL.md）
python scripts/famous_manager_importer.py list
python scripts/famous_manager_importer.py import_category 公募明星
python scripts/famous_manager_importer.py import_one 张坤
python scripts/roster_manager.py list

# 2) 抓取 + 蒸馏（<ID> 从 roster_manager.py list 取得）
python scripts/monthly_updater.py update_one <经理ID> auto
python scripts/monthly_updater.py smart_update
python scripts/monthly_updater.py status

# 3) 查询/导出/备份
python scripts/fetch_holdings.py manager <经理ID>
python scripts/export_table.py auto
python scripts/data_backup.py backup

# 4) 跑测试（唯一干净入口，不落缓存）
py -3.14 runtests.py
```

> 内置导出覆盖当前整个名单（Excel 4 个 sheet / CSV 3 个文件），不会自动只导出最近查询的经理；单经理筛选限制见 `SKILL.md` 第八节。
>
> 蒸馏引擎说明：`auto` 当前等价 `rules`（规则引擎）；对话 LLM 蒸馏走
> `distill_manager.py task <ID>` → Agent 产出 JSON → `distill_manager.py apply <ID> <结果JSON|->`。
> 结果 JSON 的字段与示例见 `references/distill-prompts.md` 第三节；只生成 task 而未 apply，不算完成。
> 命令契约以 `SKILL.md` 为准：`viewpoint_tracker.py record`、`qa_memory.py record`/`summarize`
> 都必须带 `<经理ID>`；清理脚本默认预览，只有 `--execute` 才删除，`--quiet` 只静默输出。

也可以直接用自然语言：`导入知名经理种子库`、`张坤的十大重仓`、`用萧楠的口吻分析消费行业`、`对比张坤和谢治宇的风格`。
纯风格问答先读本地画像，不必为了回答而全量更新；用户要求“最新”“当前”或具体报告期时，再抓取对应经理的数据。
`SKILL.md` 第二节给出执行主循环，第三节是意图路由，第十三节标注每份 `references/` 文档的加载时机——按任务按需读取即可，不必一次读完。

## 语言一致性（P0·最高优先级）

本技能的第一职责是**自动检测用户输入语言并严格以相同语言响应**，高于数据格式、模板与口吻等其它规则：

- **语言检测**：显式语言指令/翻译目标语言 ＞ 文字系统 ＞ 停用词/词汇统计 ＞ 会话锁定 ＞ 默认 `zh-CN`；每轮重检，用户显式切换或使用高置信度新语言时立即切换。
- **支持范围**：`zh-CN`/`zh-TW`/`en`/`ja`/`ko`/`es`/`fr`/`de`/`pt`/`ru`/`ar`/`hi`/`id`/`th`/`vi`；变体归一化，不支持语种改用英文并首次告知。
- **全局覆盖**：正文、标题、表头、标签、追问、报错、证据标签说明、固定免责声明与风格模拟声明一律使用检测到的 `L*`。
- **混用边界**：代码、命令、路径、数值、日期、报告期与专名保留原文；引用非 `L*` 术语须加括号释义；禁止无提示混用；用户显式要求双语或翻译时按指定语言输出。
- **冲突裁决**："怎么说"服从语言一致性（用 `L*` 说），"说什么"不突破数据真实与合规底线（用 `L*` 说真实且合规的内容）。

完整判定标准、执行流程、回退策略、自检清单、18 组示例与反模式见 `references/language-policy.md`；`SKILL.md` 第零节与 Agent 第零章为常驻摘要。

## 运行数据隔离

默认运行数据根目录是技能目录下的 `data/`。需要多实例、只读安装或迁移时，设置：

```bash
export MY_FUND_MANAGER_DATA_DIR="/absolute/path/to/runtime-data"
```

名单、经理档案、导出、进度、历史、备份、变化日志、公募索引缓存与 `runtime_status.json` 都会改道；种子库仍从技能目录读取。打包脚本只分发 `data/famous_managers_2025_2026.json` 与 `data/manager_index.json`，不会读取或删除用户运行数据。
当前实现不会在外部运行目录缺缓存时自动回退包内公募索引；首次使用外部目录且离线时，公募搜索可能无结果，需先联网建立缓存。
所有历史 JSONL 的文件名都经 `_common.safe_manager_id()` 清洗，与 `managers/{id}.json` 同一口径，带 `/`、`..` 或盘符的 ID 不会写到运行目录之外。

## MCP Server

技能根目录的 `.mcp.json` 声明 `my-fund-manager` 只读 stdio Server：

- 种子库：`list_seed_managers`、`search_seed_managers`、`get_seed_manager`。
- 本地数据：`list_roster`、`get_manager_profile`、`get_data_status`。
- 对比分析：`compare_managers`、`get_manager_metrics`、`find_similar_managers`。
- 历史与记忆：`detect_style_drift`、`get_turnover_changes`、`get_qa_context`。

Server 纯标准库实现，`stdout` 专用于 JSON-RPC 帧，日志走 stderr；不会写名单或档案。畸形请求（如 `params` 非对象）返回 `-32602`，单条坏消息不会终止服务。可执行 `python scripts/mcp_server.py --check` 检查版本与 12 个工具清单。

## 数据与口径

当前实现的行为边界（同名种子、自定义 ID、外部索引缓存、定期报告回退与量化权重例外等）集中列在 `references/troubleshooting.md` 的「当前版本的已知实现限制」；不要只按功能名称推断行为。

- **种子库** `data/famous_managers_2025_2026.json`：99 位经理，每位含投资风格、投资目标、代表性重仓、标志性话术四维画像，以及 13 项能力/话术字段（投资目标、市场点评、产品分析、投资建议、选股标准、组合构建、风控框架、行业配置、买卖时机、研究流程、决策框架、仓位管理、业绩归因风格）。导入后这四维与 13 项字段写入经理档案的 `seed_knowledge` 子对象。
- **公募索引** `data/manager_index.json`：4,418 人（2026-12-08 缓存），7 天缓存；过期且网络失败时降级使用当前运行目录的旧缓存，缓存缺 `meta.count` 时按 `managers` 实际条数回落。
- **私募**：通过 AMAC 公开产品搜索，不公开持仓/净值/季报；画像以管理人与公开资料为准。
- **实时数据**：十大重仓为季度披露（季末后 4–8 周），净值 T+1~T+2；输出必须标注报告期与抓取时间。
- **档案字段路径**：四维画像与 13 项能力字段写在经理档案的 `seed_knowledge` 子对象内（如 `seed_knowledge.investment_style`、`seed_knowledge.market_commentary_style`），**不在档案顶层**；顶层 `investment_style` 在种子导入模板里是空串占位、抓取创建的档案则无该键，蒸馏均不回填。实时重仓只在 `top_holdings`（无 `all_holdings` 抓取产物），业绩在 `performance`，人设在 `bio`/`viewpoint_human`/`style_dna`；顶层 `rhetoric` 由 `rules+seed` 写回，LLM 路径则按结果中实际提供的字段写入。完整对照见 `SKILL.md` 第四节与 `references/roster-schema.md`。
- **量化口径**：持仓展示使用 `avg_ratio`（单基金口径），`total_ratio` 是该股在全部在管产品上的占比之和（可 >100，仅用于跨产品排序）；归因三项（行业暴露 + 选股超额 + 择时）恒等于总收益。能力评分、归因、风险指标均为基于公开披露样本的**估算**，呈现时须标注样本区间与口径。当前规则集中度/行业描述、换手与重仓变化检测仍含 `total_ratio` 分支，多产品场景须披露放大风险。
- **后置分析**：`_post_update_hooks` 在 `update_one`/`update_all`/`stale` 与 `smart_update` 变化分支后写入言论指纹、能力评分、归因、风险指标及历史时序；无变化分支只刷新时间戳。风格雷达只追加历史，档案中的 `style_radar` 需另行运行 `style_radar.py <ID> --save`。
- **运行期产物**：`roster.json`、`managers/`、`exports/`、`*_history/`、`track_records/`、`change_log/`、`backups/`、`runtime_status.json` 在首次运行时创建，**不随专家包或技能包分发**。

## 清单与合规

- `displayDescription.zh` 42 字（平台要求 40–50 字）
- `tags` 3 项、`quickPrompts` 3 项，`defaultInitPrompt` 与首条快捷提示逐字一致
- `categoryId=08-FinanceInvestment`
- Agent frontmatter 含 `name`、英文 `description`、双语 `displayName`/`profession`、`maxTurns`、`version`、`skills`，不声明 `tools`
- 平铺交付不上传 `avatars/`；合规闸在 `tests/test_skill_compliance.py` 中校验结构与版本链、数字口径、CLI 契约与源码树零二进制

## 构建与验收

```bash
py -3.14 build_skill_package.py --clean  # 只清缓存/临时文件，不动用户数据
py -3.14 build_skill_package.py --check  # 只组装并做静态自检
py -3.14 build_skill_package.py --test   # 源目录全量测试
py -3.14 build_skill_package.py          # 源测试 + 打 zip + 解压副本冒烟验收
```

产物文件名为 `my-fund-manager-v<版本>.zip`（≤3MB、零二进制、单一顶层目录；平铺形态下输出目录为上级的 `dist/my-fund-manager/`）。构建会剔除 `upgrade_seed_*.py` 等一次性迁移脚本与运行期数据，只分发 25 个运行脚本、6 份参考文档与种子库/公募索引，并在包外临时目录解压后运行 MCP 与 CLI 冒烟测试。

## 测试

```bash
py -3.14 runtests.py
```

覆盖种子库完整性、名单 CRUD、抓取解析、蒸馏 fallback、能力/风险/风格算法、导出与备份恢复、MCP 协议、专家市场字段合规，以及 6.4.0 新增的语言一致性规则（核心职责、检测优先级、支持语言、混用边界、执行流程与模板断言）与 6.3.0 的历史路径安全、协议健壮性、CLI 契约与字段类型容错回归。CLI/协议冒烟分两层：进程内层始终运行（不启动子进程，安全沙箱内也能跑）；真实子进程端到端在环境禁止启动子进程时自动跳过。`runtests.py` 启动 pytest 子进程被拒绝时会回退为进程内 pytest。测试全部离线运行，不访问网络，运行期数据落在包外一次性目录。
