# 四柱文化研究助手（bazi-master）v2.1.0

[![WorkBuddy Expert](https://img.shields.io/badge/WorkBuddy-Expert-00d4aa.svg)](https://open.workbuddy.cn)

以传统历法与公开文献为依据的四柱文化研究工具。真太阳时校正、节气精确到分钟、子时两派可配；
运用子平法进行旺衰评分→格局判定→用神喜忌的**全程推理链展示**，提供**当年（逐月）、近三年、十年、二十年、一生**的
人生阶段文化解读，给出**财运、事业、婚姻、子女、健康**分域走势参考（附应期置信度）；
根据**现居住地与房屋坐向**做**八宅+玄空九运**传统环境文化研究（支持罗盘度数坐向、
兼向替卦盘、当年流年飞星/五黄二黑/太岁岁破叠加），并**推算居住方位**
（用神参考方位 + 命卦参考方位 + 目标城市实测方位角 + 推荐城市）；
给出**五行穿搭与饰品**文化参考、**生肖关系分析**（12属相全表 + 多人组合和合度）
与**传统民俗提示**（颜色/数字/方位/属相/行业/太岁年）。
提供**大白话解读**（术语对照 + 日主画像 + 走势说人话）与**模糊推演**
（时辰/日期记不清时枚举候选盘 + 大事反推校时）。
支持**语音交互**（时辰不知道自动引导模糊推演，可随时说"大白话"切通俗播报）与 **MCP 工具集成**。

> **口径说明**：所有输出为传统文化研究参考，**不作决定论断言**。评分分档
> （顺畅/较顺/平稳/起伏/低迷）为传统模型的**相对走势描述**，不是吉凶判决；
> 健康提示以就医优先；决定权始终在用户手中。

零第三方依赖（核心功能），Windows/macOS/Linux 通用。

## 快速开始

```bash
# 一条命令：排盘 + 全档分析 + 环境文化研究 + 穿搭饰品生肖民俗居住方位 + Word 报告
python scripts/bazi_cli.py --name 李工 --gender male \
    --birth "1990年8月15日早上7点半" --city 济南 \
    --range all --fengshui "坐北朝南" --target-city 上海 \
    --zodiac "羊,鼠,虎" --plain --save

# 农历输入（闰月直接写"闰"）
python scripts/bazi_cli.py --gender female \
    --lunar "1995年闰八月二十" --time 22:30 --city 成都 --range 10y

# 模糊推演：时辰记不清 → 时段词缩候选 + 大事反推校时给推荐时辰
python scripts/bazi_cli.py --name 小周 --gender female \
    --birth "1995年9月14日" --city 成都 \
    --period "晚上" --events "2019年结婚,2021年生子" --plain

# 罗盘实测坐向（度数直报，兼向自动起替卦参考盘）
python scripts/bazi_cli.py --name 李工 --gender male \
    --birth "1990年8月15日7:30" --city 济南 \
    --fengshui "坐355度朝175度"

# 结构化输出与自检
python scripts/bazi_cli.py --version          # 版本
python scripts/bazi_cli.py --selfcheck        # 数据+引擎+一致性自检（历法/城市/调候/版本/路径）
python scripts/bazi_cli.py --consistency       # 🆕v2.1.0 发布前一致性校验（--json 输出机读报告）
python scripts/bazi_cli.py --gender male --birth "1990-08-15 07:30" --json   # JSON 摘要

# 语音会话（可说可打字；无麦克风自动降级；支持"我和属X的合不合""去上海发展"等口语）
python scripts/bazi_voice.py
python scripts/bazi_voice.py --demo        # 演示模式（含"大白话""用神是什么意思"）
python scripts/bazi_voice.py --demo-fuzzy  # 模糊推演演示（时辰不知道→反推校时）

# 跑全量测试（免 pytest 一键全量）
python tests/runtests.py
```

`--residence` 指定现居住城市（环境文化研究用，默认同出生地）；`--fuzzy` 在生辰不全时
强制走候选盘枚举（只缺时辰时会自动开启，无需显式指定）。

## MCP 工具（可选）

`scripts/mcp_server.py` 为纯标准库的 stdio 行分隔 JSON-RPC 服务，供支持 MCP 的客户端直接接入：

```bash
python scripts/mcp_server.py   # 由 MCP 客户端以 stdio 方式拉起
```

提供 12 个工具：`paipan`（排盘+分析）、`fuzzy_paipan`（模糊推演）、`dayun`、`liunian`、
`forecast`、`key_years`（应期）、`zodiac_compat`、`residence`、`fengshui`、
`explain_term`、`references`、`selfcheck`。
若客户端未接入 MCP，直接使用 CLI 或 `bazi/` 引擎模块即可。

## 安装（离线直装，不依赖平台下载）

技能平台为纯前端 SPA、包体需登录后才能在平台内安装时，
拿到本目录源码即可本地一键安装：

```bash
# 方式1：一键离线安装（自动探测 ~/.claude/skills 等技能目录，装后自动跑全量自验）
python scripts/install.py

# 常用参数
python scripts/install.py --list          # 看候选技能目录
python scripts/install.py --target D:/my-skills   # 装到指定目录（自动追加技能名）
python scripts/install.py --dry-run       # 只预览不落盘
python scripts/install.py --force         # 已安装过则覆盖升级

# 方式2：手动拷贝——把整个 bazi-master 目录复制到技能目录（如 ~/.claude/skills/）

# 打包分发（生成在包外，可传给他人离线安装）
python scripts/install.py --pack ../bazi-master.zip
```

安装完成后在目标目录内即可使用：`python scripts/bazi_cli.py --help`。

## 它是怎么"研究"的（文化研究逻辑 → 确定性规则）

| 环节 | 规则 | 出处 |
|---|---|---|
| 年柱 | 立春精确时刻分界（分钟级内置表） | 《渊海子平》 |
| 月柱 | 十二节分界 + 五虎遁 | 子平法通例 |
| 日柱 | 儒略日推算，1949-10-01 甲子日锚 | 史实三重验证 |
| 时柱 | 真太阳时 + 五鼠遁；子时两派可配 | 主流子初换日/夜子时派 |
| 旺衰 | 月令40+通根24+党众24+合会12 透明评分 | 《滴天髓》扶抑 |
| 格局 | 月令透干定格/建禄/月刃/从格（保守标注） | 《子平真诠》体系 |
| 用神 | 扶抑为主 + 《穷通宝鉴》120条调候 + 通关 | 《穷通宝鉴》 |
| 分析 | 流年×大运×命局三方作用规则库（五合合化/天克地冲/天月德缓和/岁运鸳鸯合/补三刑三合/旬空打折），逐条给推理链 | 《三命通会》 |
| 应期 | 配偶星/红鸾天喜/驿马/财库/岁运并临等标志年 + 置信度（高≥3信号/中2/低1） | 通行神煞法 |
| 传统环境文化研究 | 命卦东四西四 + 大游年 + 九运下卦飞星 + 罗盘24山度数坐向 + 兼向替卦盘 + 流年飞星叠加 + 磁偏角 | 《八宅明镜》《沈氏玄空学》 |
| 穿搭饰品 | 用神主色+喜神辅色+忌神避色；材质/佩戴法/生肖造型避忌（文化参考） | 五行类象通行法 |
| 生肖关系分析 | 六合三合/冲刑害五档计分 + 三合局多人组合检测（不构成婚配建议） | 生肖合冲通行法 |
| 传统民俗提示 | 忌神颜色/数字/方位/行业/脏腑民俗参考 + 值太岁/冲太岁年（知而不过惧） | 河图数/太岁通行法 |
| 居住方位 | 用神八卦方位 + 命卦参考方位 + 城市间实测方位角(atan2) + 推荐城市 | 五行方位/八宅 |
| 大白话解读 | 术语对照表 + 十日主性格画像 + 五行调和动作 + 走势说人话 | 自研通俗层 |
| 模糊推演 | 时段词→候选时辰枚举（≤24盘）+ 全候选一致稳定结论 + 大事反推校时排序 | 自研校时法 |

**数据可信度**：内置 1900-2100 历法数据由寿星天文历（sxtwl）× lunar_python
双库**逐日交叉验证**生成（73,473 天农历 + 4,824 个节气时刻全部一致），
2026-10-21 完整性核验通过（201 年农历表 + 201 年×24 节气表 + 356 城市 + 120 调候条，
日期以 `_meta.json.data_verified` 为准，不随包版本漂移）；
2057-09-28 朔日边界争议依 GB/T 33661-2017 取"朔所在日为初一"。
每一步排盘结论都可复算、可测试（同八字同流年输出恒定，无随机漂移）。

## v2.1.0 更新内容（2026-11-29）

### 1. 新增发布前一致性闸
- 新增 `bazi/consistency.py` 与 CLI `python scripts/bazi_cli.py --consistency [--json]`：
  一次对账版本链（SKILL / _meta / README / plugin / `__init__` / agent / design 共 7 处）、
  文档命令路径、插件清单路径、MCP 工具清单、CLI 参数双向对齐、数据规模声明与交付卫生，
  失败项逐条列出并以退出码 1 结束。
- `--selfcheck` 纳入"跨文件一致性"检查；`tests/test_v210_consistency.py` 覆盖正常树与漂移检测。

### 2. 修复文档与清单的悬空引用
- 删除不存在的 `build_expert_package.py` 与 `skills/bazi-master/` 说法：本目录即包根，
  `plugin.json` 的 `skills` 改为 `./`；打包改用已有的 `scripts/install.py --pack`。
- 头像不引用包外路径；`outputs/` 明确为运行期生成目录。

### 3. 补全功能说明与数据口径
- 文档补齐已实现但漏写的 `--residence`、`--fuzzy`、`--consistency`；
  agent 定义改用 `--selfcheck` 正确写法。
- `_meta.json` 拆分包更新日期 `date` 与历法核验日期 `data_verified`，避免版本升级时
  把数据快照日期误改；`scripts/build_data.py` 修正节气串长度注释（192 字符而非 96）
  并在生成文件头保留核验日期，防止重新生成后丢失溯源信息。
- 测试入口对 Windows 嵌入式 Python 加兜底：子进程优先用系统 `py` 启动器并剔除宿主
  `PYTHONHOME`/`PYTHONPATH`，免 pytest 入口在受限解释器下也能全绿。

## v2.0.0 更新内容

### 1. 去迷信化口径改造（全包）
- 评分分档由 大吉/吉/平/小凶/凶 改为 **顺畅/较顺/平稳/起伏/低迷**（相对走势描述）
- 八宅/玄空评级、方位建议、生肖配对、民俗提示全部改为文化参考口径
- 移除"铁口直断/化解/开运/人丁财禄"等断语式表达，改为"稳定结论/缓和/文化参考/传统说法"
- 免责声明强化：决定权在用户、就医优先、不制造恐惧、不宣称改运

### 2. 数据核验与快照
- 历法表完整性核验（201 年农历 + 201×24 节气）、城市坐标库核验（356 城）、
  调候表核验（120 条）；数据源说明与核验日期写入数据文件头与 `_meta.json`

### 3. 功能完善
- 新增 `--version` / `--selfcheck` / `--json`（CLI）
- 新增 MCP 服务 `scripts/mcp_server.py`（stdio 行分隔 JSON-RPC，纯标准库）
- 数据包扁平化（`bazi/data/` → `bazi/` 直放），适配技能包目录深度限制

### 4. 专家包规范适配
- `.codebuddy-plugin/plugin.json` 按市场规范重写（15 必填字段/中英双键/3 标签/3 提示词）；上传入口拒二进制，清单不写 avatar、包内零图片，头像由平台表单单独上传，包内不引用包外头像路径
- Agent 定义重写（人设/四条铁律/边界与求助渠道），SKILL.md 与文档全面同步 v2.0.0

## 目录结构

```
bazi-master/
├── .codebuddy-plugin/      # WorkBuddy 专家平台配置
│   └── plugin.json         # 专家元数据（名称/版本/分类/标签/提示词）
├── agents/                 # Agent 定义文件
│   └── bazi-master.md      # 专家角色定义与工作流程
├── SKILL.md                # 技能入口（含调用规范与边界）
├── scripts/
│   ├── bazi_cli.py         # 命令行入口（--json/--version/--selfcheck/--consistency）
│   ├── bazi_voice.py       # 语音会话入口
│   ├── mcp_server.py       # MCP 服务（stdio，纯标准库）
│   ├── install.py          # 离线一键安装器（安装/自验/打包分发）
│   └── build_data.py       # 开发期数据生成（双库交叉验证）
├── bazi/                   # 核心包（运行时零第三方依赖）
│   ├── calendar_cn.py      # 公农历互转 + 二十四节气
│   ├── lunar_table.py      # 1900-2100 农历年表（生成数据）
│   ├── solar_terms.py      # 1900-2100 二十四节气表（生成数据）
│   ├── selfcheck.py        # 自检（CLI/MCP 复用，含一致性闸）
│   ├── consistency.py      # 🆕v2.1.0 发布前跨文件一致性校验
│   ├── pillar.py           # 四柱排盘（真太阳时/子时两派/口语解析）
│   ├── elements.py         # 五行十神神煞纳音长生刑冲合害
│   ├── analysis.py         # 旺衰评分/格局/用神（含调候表120条）
│   ├── dayun.py            # 起运/大运/流年/流月
│   ├── fortune.py          # 财·事业·婚姻·子女·健康 分域研究引擎（含应期置信度）
│   ├── fengshui.py         # 命卦/八宅大游年/九运飞星/24山度数/替卦/流年飞星
│   ├── plain.py            # 大白话解读（术语对照/日主画像/走势说人话）
│   ├── fuzzy.py            # 模糊推演（候选盘枚举/稳定结论/大事反推校时）
│   ├── lifestyle.py        # 穿搭饰品/生肖关系分析/传统民俗提示/居住方位推算
│   ├── cities.py           # 356 城市坐标（真太阳时/方位角用）
│   └── report.py           # Markdown + Word 报告（十六节结构）
├── references/design.md    # 完整设计蓝图（所有规则逐步分析）
├── tests/                  # 全量离线测试 + runtests.py
├── examples/               # 样例报告（男命公历/女命农历闰月）
└── outputs/                # --save 输出目录（运行期生成）
```

## WorkBuddy 专家平台集成

本技能已按 WorkBuddy 专家包规范组织，可作为专家发布到专家市场。

### 专家信息

| 字段 | 值 |
|------|-----|
| 名称 | bazi-master |
| 显示名称 | 四柱文化研究助手 |
| 职业 | 四柱文化研究顾问 |
| 分类 | 行业顾问（12-IndustryConsultant） |
| 标签 | 四柱排盘 / 传统历法 / 传统文化 |
| 版本 | 2.1.0 |

### 发布到 WorkBuddy

1. 本目录即专家包根：`SKILL.md` 位于根，`.codebuddy-plugin/plugin.json` 的 `skills` 指向 `./`；**没有** `skills/bazi-master/` 子目录，也没有 `build_expert_package.py` 脚本
2. 打包用仓库内已有的安装器：`python scripts/install.py --pack ../bazi-master.zip`；专家市场通道按平台表单提交本目录，技能通道上传同一份源码
3. 上传前先跑 `python scripts/bazi_cli.py --consistency`（退出码 0 才可上传），确认零二进制/无扩展名残留

## 可选依赖（不装也能用）

```bash
pip install python-docx           # Word 报告（缺省自动降级 Markdown）
pip install pyttsx3               # TTS 语音合成（缺省用 PowerShell SAPI）
pip install SpeechRecognition pyaudio  # 麦克风语音输入（缺省打字）
```

## 免责声明

本工具是传统子平文化与八宅/玄空环境文化研究规则的**确定性演绎程序**，输出属
**传统文化研究参考**，不构成预测，也不构成医疗、投资、婚姻等任何现实决策依据；
健康提示以就医优先，心理危机请拨打 12356。请理性看待，决定权始终在你自己。