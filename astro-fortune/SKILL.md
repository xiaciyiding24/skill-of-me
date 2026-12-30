---
name: astro-fortune
display_name: 星座运势预测
display_name_en: Astro Fortune
description: 星座运势预测工具（本命星盘、今日、本周、本月、半年、全年运势、情侣合盘、开运指南）：输入出生日期与出生地，输出太阳、月亮、上升星座、五档 0-100 量化评分与配对契合度，并可把报告同步到知识库。
description_zh: "输入出生日期（可选时辰）与出生地，生成太阳、月亮、上升星座与本命星盘，给出今日、本周、本月、半年、全年五档 0-100 量化运势，支持情侣合盘、开运指南与 11 类知识库同步；排盘与评分全程本地计算。"
description_en: "Astrology fortune predictor: enter a birth date and place to get sun, moon and rising signs, a full natal chart, five-horizon 0-100 fortune scores, couple synastry, lucky guidance and knowledge-base sync. Charting and scoring run fully offline."
examples_zh:
  - "帮我排盘：1990 年 5 月 20 日 14:30 出生在北京，看看太阳、月亮和上升星座"
  - "看看我本周和本月的运势，给出 0-100 分和关键时间点"
  - "我和伴侣的合盘契合度怎么样？顺便给点开运建议"
examples_en:
  - "Chart my birth data: May 20, 1990, 14:30 in Beijing — show my sun, moon and rising signs"
  - "Give me this week's and this month's fortune scores with key dates"
  - "How compatible are my partner and I? Add lucky-stone and color guidance"
version: 1.2.1
author: meng24
---

# astro-fortune 星座运势预测 v1.2.1

> 娱乐与文化参考用途：全部输出**不构成医疗、法律、投资或任何现实决策依据**。

## 何时使用

- 用户给出出生日期（+可选出生时间）和出生城市，想看自己的太阳/月亮/上升星座与星盘。
- 用户问"今天/这周/这个月/下半年/今年运势如何"，需要**量化评分**（0-100）而非笼统话术。
- 用户给出两个人的出生信息，想看情侣合盘/配对契合度（亲密/沟通/稳定/激情四维评分）。
- 用户想知道适合佩戴的饰品/水晶、幸运色、幸运数字、开运方位。
- 需要把星盘档案/运势卡同步到 ima、dify、Obsidian 等知识库，或做运势复盘校准。

## 能力总览

| 模块 | 说明 |
|---|---|
| 星历引擎 | Meeus 太阳（<0.01°）、月亮 13 项（<0.3°）、JPL Kepler 行星（<1-2°）；GMST/上升/中天 |
| 本命盘 | 12 星座/10 行星/12 宫位（Placidus，高纬度退化 Equal）/5 类相位/元素模式加权分布/逆行检测/宫位边界警告 |
| 量化运势 | raw = Σ(行运权重 × 相位吉凶 × 容许度因子)，tanh 归一 0-100 分 + 置信度（紧相位数）+ 未知时辰惩罚 |
| 五档推演 | 今日/本周/本月/未来半年/全年；快慢行运星分策；关键事件时间线 + 行星换座/入宫位 |
| 情侣合盘 | 双盘 12 点交叉相位（时辰已知含 ASC/MC）× 四维评分（亲密 0.30/沟通 0.25/稳定 0.20/激情 0.25，激情刑冲计张力火花）+ 元素化学 + 相处建议 |
| 开运指南 | 本命守护石（日月升）、元素补强、当期行运佩戴、幸运色/数字/方位/金属 |
| 知识库 | 11 类适配器（含 ima 三态 write_note、dify、Obsidian），md5 幂等 + 失败隔离 + 双链 MOC |
| 复盘校准 | analyze 自动落库 SQLite → rate 记录实际感受 1-5 → calibrate 输出 MAE/偏差 |
| MCP 工具层 | `astro_mcp_server.py`：12 个 stdio 工具直连上述全部能力，对话里免终端 |

## 权威体系

解读文本参考《当代占星研究》《内在的天空》《人生的十二个面向》及 Robert Hand《Planets in Transit》体系原创撰写；量化模型为自研（行运权重 × 相位性质 × 容许度），评分映射 `50 + 50·tanh(raw ÷ 3)`，置信度随紧相位（容许度因子≥0.6）数量递增。

## 流程（AI 执行）

1. **收集信息**：出生日期（公历）、出生城市（内置 100+ 城市，或经纬度）；时辰可选（未知则按正午排盘并自动标注、置信度 ×0.8）。合盘需**双方**出生信息。
2. **排盘推演**：运行 `astro_cli.py analyze`（完整报告）或 `daily`（今日速递）/ `synastry`（合盘），见下方速查；接入方支持 MCP 时直接调 `astro_*` 工具，能力与参数一致。
3. **解读输出**：按报告章节向用户解读——星盘总览（大三元/元素模式/相位）→ 量化评分 → 分时段运势（关键事件时间线）→ 开运指南；合盘按"总评四维 → 亮点暗点 → 元素化学 → 相处建议"；**必须保留免责声明**。
4. **沉淀（可选）**：`kb add-target` 登记知识库 → `kb sync` 推送星盘档案/运势卡/日报/双链 MOC；`rate`+`calibrate` 做复盘。

## CLI 速查

```bash
cd scripts

# 排盘 + 五档运势 + 开运指南（自动落库 SQLite）
python astro_cli.py analyze --name 张三 --birth 1990-05-20 --time 14:30 --city 北京

# 对话式精简输出：今日速递（不落文件）/ 多时段速览
python astro_cli.py daily --name 张三 --birth 1990-05-20 --time 14:30 --city 北京
python astro_cli.py analyze --birth 1990-05-20 --city 北京 --periods day,week --concise

# 情侣合盘（双方出生信息；--save 与 --json 可落 outputs/）
python astro_cli.py synastry --name-a 张三 --birth-a 1990-05-20 --time-a 14:30 --city-a 北京 \
    --name-b 李四 --birth-b 1992-11-03 --time-b 09:15 --city-b 上海

# 只看部分时段；保存报告；附加 JSON；并同步知识库
python astro_cli.py analyze --birth 1990-05-20 --city 北京 --periods day,week --save --json --sync

# 时辰未知 / 经纬度直给 / 指定起始日
python astro_cli.py analyze --birth 1990-05-20 --no-time --city 上海
python astro_cli.py analyze --birth 1990-05-20 --lat 30.0 --lon 120.0 --date 2026-09-02

# 知识库：登记 → 列表 → 同步 → 检索（11 类：markdown、obsidian、sqlite、json、csv、ima、dify、notion、语雀、思源、flomo）
python astro_cli.py kb add-target --name 我的Obsidian --type obsidian --path "D:/vault"
python astro_cli.py kb list-targets
python astro_cli.py kb sync --name 张三 --birth 1990-05-20 --city 北京 --target 我的Obsidian
python astro_cli.py kb search --query 金牛座
python astro_cli.py kb remove-target --name 我的Obsidian
# 联网目标（ima/dify/notion/语雀/flomo）的凭证走环境变量，--option 只放非敏感参数

# 复盘闭环：历史趋势 → 实际打分 → 校准误差
python astro_cli.py history --name 张三 --birth 1990-05-20 --city 北京 --period day
python astro_cli.py rate --name 张三 --birth 1990-05-20 --city 北京 --date 2026-09-02 --score 4 --note 工作顺利
python astro_cli.py calibrate --name 张三 --birth 1990-05-20 --city 北京

python astro_cli.py --list-cities   # 内置城市坐标库
```

## MCP 工具（stdio，12 个）

`python scripts/astro_mcp_server.py` 起一个行分隔 JSON-RPC 2.0 服务，把上面的能力
原样暴露成工具，对话里不用再经终端。工具只做参数桥接与协议包装，不重复实现业务。

| 工具 | 用途 |
|---|---|
| `astro_chart` | 本命盘（大三元/行星落座落宫/相位/元素分布），返回卡片 Markdown + 结构体 |
| `astro_daily` | 今日速递（排版好的中文，直接可读） |
| `astro_forecast` | 五档量化运势（评分/置信度/关键行运/过宫换座/建议），`period=day..year` |
| `astro_remedy` | 开运：守护石/幸运色/数字/方位/当期佩戴 |
| `astro_synastry` | 情侣合盘（四维评分 + 元素化学 + 相处建议） |
| `astro_knowledge` | 内置释义库（星座/行星/宫位/相位/行运/时段），键名容忍"金星""第5宫" |
| `astro_cities` | 城市坐标库确认；未收录时提示改用 `lat`/`lon` |
| `astro_history` / `astro_rate` / `astro_calibrate` | 落库历史、实际打分、预测-实际校准 |
| `astro_kb` | 知识库目标管理与同步（`action` 支持 `list_targets`、`add_target`、`remove_target`、`sync`、`search`） |
| `astro_self_check` | 版本一致性、模块可导入、引擎体检 |

约定：`persist=true` 才写 `ASTRO_STATE_DIR`；每个结果都带 `disclaimer`；业务失败回
`isError: true` + 人话说明（不会带走进程）；调试用 `--inspect`（工具表→stderr）、
`--check`（自检）。客户端配置示例：

```json
{"mcpServers": {"astro-fortune": {
  "command": "python", "args": ["scripts/astro_mcp_server.py"]}}}
```

## 工程要点

- 纯标准库（math、sqlite3、http.client），零第三方依赖；排盘与评分完全本地计算，
  只有推送 6 类在线知识库（ima、dify、notion、语雀、思源、flomo）时才联网。
- 中国 1986-1991 夏令时按**出生那一刻**还原（只给日期按正午判定），跨切换日不会差一小时。
- 状态目录 `ASTRO_STATE_DIR`（默认位于用户主目录下的 `.astro-fortune` 目录）：
  `astro.db` 星运历史 + kb 目标注册表。
- 联网适配器失败隔离：单点失败不影响其他目标；md5 幂等防重复写入；目标凭证只走环境变量，
  注册表回显一律脱敏。
- 开发期测试 418 例（pytest 套件，不随技能包分发），含 Swiss Ephemeris 宫位/行星对照
  （未装 `pyswisseph` 自动跳过）与 MCP 子进程端到端协议测试。

## 版本

v1.2.1（2026-11-17）：修复技能市场把标准库模块名单误判为缺失资源的问题；SKILL.md frontmatter
按 WorkBuddy 技能市场文档对齐（一句话 description、详情页中英简介、中英使用案例各 3 条），
引用资源改为可校验的包内路径；新增技能包构建模式与资源引用/目录层级/零二进制交付守门。

v1.2.0（2026-10-14）：引擎精度对齐（Placidus 半弧三分、JPL 行星叠加岁差+章动、换座事件补报、
时段推演按当地时区取样、置信度改看最紧相位强度）；新增 `astro_mcp_server.py` 12 个 stdio MCP 工具；
CLI/知识库/报告层 16 处缺陷修复（参数人话报错、档案键城市归一、文件名净化、schema 迁移、
选项脱敏）；测试 233 → 414 例。

v1.1.0（2026-09-03）：新增情侣合盘（交叉相位四维评分 + 元素化学）、`daily` 今日速递与 `analyze --concise` 对话式精简输出；SKILL frontmatter 补 author。

v1.0.0（2026-09-02）首版交付。
