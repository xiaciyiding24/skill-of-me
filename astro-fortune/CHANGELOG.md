# CHANGELOG

## v1.2.1（2026-11-17）技能市场资源校验修复 + frontmatter 对齐

### 修复

- 技能市场解析失败：SKILL.md 里用斜杠并列标准库模块名，被平台误判为缺失文件
  `math`、`sqlite3`、`http.client`。已改为中文顿号分隔，并把同类“斜杠列举”统一改成可读写法。
- SKILL.md 不再引用 `tests/runtests.py` 等不随技能包分发的开发文件；平台只校验技能包内资源。

### 变更

- frontmatter 按 WorkBuddy 技能市场文档对齐：`description` 收敛为一句话（含“星座/运势/星盘/合盘”
  触发词），`description_zh` / `description_en` 精简为详情页简介，新增 `examples_zh` /
  `examples_en` 各 3 条；必填字段 `name`、`display_name`、`display_name_en`、`description`、
  `description_zh`、`description_en`、`version`、`author` 齐备，frontmatter 约 1.5KB（上限 6144 bytes）。
- `build_expert_package.py` 新增 `--skill` 模式：输出 `astro-fortune-skill-<版本>.zip` 到本目录父级，
  包内仅含 SKILL.md、scripts/、examples/（requirements.txt 仅留源码目录给开发者）；新增
  frontmatter 契约、资源引用、两级目录、零二进制、文件数与体积自检。
- 新增 4 项技能包守卫测试；测试数 414 → 418。
- `examples/` 保留 1.2.0 生成的静态样例（1.2.1 未改引擎与评分，不重算）。

## v1.2.0（2026-10-14）引擎精度对齐 + MCP 工具层 + 交付面修复

### 星历与宫位（同一生日的宫位与评分会变，属破坏性精度修正）

- Placidus 宫位改按 Swiss Ephemeris `CalcH` 的半弧三分法迭代求解，十二宫头保持循环单调、
  总跨度恰为 360°；高纬度无解退化 Equal 并标注。
- JPL Kepler 行星黄经叠加一般岁差（`P_GENERAL = 1.3969711°/儒略世纪`）与章动主项 Δψ，
  落到"当回归年分点"与太阳/月亮/宫位同框——此前定标停留在 J2000，离 J2000 越远偏得越多。
- 换座补报：新增 `_sign_ingress_events` 扫出行运星跨星座边界事件（日/周档跟月亮，
  月档及以上跟太阳），与慢星过宫并列渲染进卡片与日报的「过宫与换座」。
- 时段推演按**当地时区**取样（`forecast_all(..., tz_offset=)`），关键事件日期不再偏一天。
- 置信度去饱和：由"紧相位计数累加"（十来个相位后恒顶 0.95、时段之间失去区分度）改为
  "|score| 最大的 5 个相位的平均容许度系数"；时辰未知仍 ×0.8。
- 中国 1986-1991 夏令时按**出生那一刻**判定（`is_dst(date, hour)`，凌晨 02:00 切换），
  只给日期按正午判定；切换日两侧不再差一小时。
- 新增 `tests/test_swisseph_golden.py`（84 例，未装 `pyswisseph` 整体跳过）：
  同一样本网格上逐宫头、逐行星与 Swiss Ephemeris 比对。

### MCP 工具层（新增）

- `scripts/astro_mcp_server.py`：行分隔 JSON-RPC 2.0 over stdio，12 个工具
  （chart/daily/forecast/remedy/synastry/knowledge/cities/history/rate/calibrate/kb/self_check），
  只做参数桥接与协议包装，能力仍走 `astro_cli`/`astro_report`/知识库层，不重复实现业务。
  三条硬规矩：stdout 只出协议帧（调用期内改道，stray print 救进 `_stdout_capture`，
  **不做导入期全局改道**）；一行一帧写完即 flush；业务失败回 `isError: true` + 人话，
  连 CLI 的 `SystemExit` 也必须接住。
- 参数容错集中在边界层：坐标收数字也收字符串、时段收 `week`/'本周'/'未来半年运势'、
  释义键收 '金星'/'venus'/'第5宫'，缺参数报错点名缺了哪几个。
- 新增 `tests/test_mcp_server.py` 41 例，含**真子进程**端到端：握手、tools/list schema、
  12 工具逐个走 stdio、坏 JSON 行后仍能恢复、错误帧不带走进程、`--inspect` 不污染 stdout。

### CLI / 知识库 / 报告层（16 处）

1. 日期解析统一 `_to_date`：支持 `2026-09-03`/`2026/9/3`/`2026年9月3日`，非法历日给人话报错而非裸 `ValueError`。
2. `safe_filename` 净化 Windows 非法文件名字符，`--name ../../evil` 无法越出 `outputs/`。
3. `--option` 缺 `=` 时报错说明写法。
4. `build_profile` 导出 `_tz_offset` 供推演层使用。
5. `render_json` 不再外泄 `_jd_ut`/`_time_known`/`_tz_offset` 内部键。
6. `kb add-target/list-targets/remove-target/search` 不再强制 `--birth`（模块自述示例此前直接失败）。
7. `rate` 校验 1-5；`history/rate/calibrate` 城市名归一后再拼档案键。
8. `astro_store` 的 `SCHEMA` 由 `TABLES` 单一来源生成，`_migrate` 按声明补列并保持类型亲和（旧库补出的 lat/lon 不再是 TEXT）。
9. `profile_key` 规范化城市：'北京市' 与 '北京' 归同一档案，历史不再被拆成两条。
10. `save_chart` 允许省略 chart（落档案摘要）。
11. `kb_sync` 修正 `sys.path` 多剥一层 dirname 的导入错误；目标选项回显脱敏（`kb_state.json` 仍存原值）。
12. `kb_adapters`：文件名净化、卡片标题与键带 `profile_key`（两个用户不再互相覆盖）、
    sqlite 目标真正写入 chart 行（此前只算 key 不落库）、dify URL 分段 quote、删除死参数 `wikilinks`。
13. `kb_reader`：ima 回退改调真实存在的 `search_note`（原来调不存在的 `search()`）；dify retrieve URL quote。
14. `kb_render`：复用 `astro_ephemeris.PLANET_CN`（删本地重复字典）、本命行星名本地化、渲染过宫与换座。
15. `astro_kb_ima_client` 直跑模式的导入回退路径修正（原来指向包根的上一级，永远解析不到 `kb_http`）。
16. Markdown 双链与实际落盘文件名同名（`[[星盘卡 张三]]` 指向真实文件）。

### 交付与文档

- 文档纠偏：`urllib` → `http.client`；"零联网"改为"排盘与评分本地计算，联网只发生在推送
  6 类在线知识库"；CLI 速查里 kb 管理命令多余的 `--birth` 删除；补 MCP 章节与客户端配置样例。
- 版本链 1.2.0：`scripts/astro___init__.py`/`_meta.json`（新增 `mcp` 入口）/`SKILL.md`/
  `expert/plugin.json`/交付守门测试。
- 上传适配：源目录零二进制（旧专家包快照 `_legacy/` 挪到包外同级目录）、`expert/` 源文件
  拍平为 `plugin.json`+`astro-fortune.md`（原 `.codebuddy-plugin/`、`agents/` 嵌套会报
  "目录层级超限"，构建脚本组装时还原 zip 布局）、交付守门新增"目录 ≤ 两级"检查。
- 测试 233 → 414 例全绿。

## v1.1.0（2026-09-03）情侣合盘 + 对话式输出 + WorkBuddy 专家包

- 情侣合盘（`astro_synastry.py` + CLI `synastry`）：双人本命盘 12 点交叉相位
  （双方时辰已知时含 ASC/MC），四维评分 0-100（亲密 0.30/沟通 0.25/稳定 0.20/激情 0.25，
  tanh 归一），激情维度刑冲相位计「张力火花」加成；合相性质分按双方行星吉凶度均值。
- 元素化学：主导元素/太阳/月亮/上升互照十组亲和表（同源 0.90/互补 0.80/磨合 0.45-0.55）
  + 原创注解；合盘报告含总评、亮点暗点 Top5、相处建议三条、权威体系与免责声明。
- 任一方时辰未知：合盘置信度 ×0.8，报告标注。
- `daily` 子命令：今日运势速递，对话式精简 Markdown（综合/六域/三句话解读/关键行运/开运贴士），
  stdout 直出不落文件。
- `analyze --concise`：多时段精简速览（--save 时保存的仍是完整报告）。
- `astro_report.py` 新增 `render_daily_digest` / `render_concise` /
  `render_synastry_markdown` / `render_synastry_json`。
- SKILL.md frontmatter 补 `author`/`category` 字段（WorkBuddy 技能规范兼容）。
- 新增 tests/test_synastry.py 36 例 + test_cli.py 9 例；全量测试 233 例全绿。
- WorkBuddy 专家包：`expert/`（plugin.json + agents/astro-fortune.md 人设 + README）
  + `build_expert_package.py`（纯标准库程序化生成 512×512 星空插画头像 + 规范自检 + 桌面 zip）。

## v1.0.0（2026-09-02）首版交付

- 星历引擎：Meeus 太阳/月亮 13 项/JPL Kepler 行星，Newton 求解开普勒方程，GMST+上升/中天。
- 本命盘：Placidus 宫位（高纬度退化 Equal）、5 类相位（合8°/冲8°/刑6°/拱6°/六合4°）、
  元素/模式加权分布、逆行检测、宫位边界警告、未知时辰模式。
- 量化运势：行运权重 × 相位吉凶 × 容许度因子，tanh 归一 0-100 + 置信度 + 未知时辰 ×0.8。
- 五档推演：今日/本周/本月/未来半年/全年；快慢行运分策；关键事件时间线；行星换座与入宫位（半年/全年）。
- 开运指南：日月升守护石、元素补强、当期行运佩戴、幸运色/数字/方位/金属。
- 知识库：11 类适配器（markdown/obsidian/sqlite/json/csv/ima/dify/notion/yuque/siyuan/flomo），
  md5 幂等、失败隔离、ima 三态 write_note、双链 MOC、读回检索。
- 复盘闭环：analyze 自动落库 → rate 实际打分 → calibrate MAE/偏差。
- 中国 1986-1991 夏令时还原；CLI 全子命令（analyze/kb/history/rate/calibrate）。
- 修复：CLI kb 子命令 --name 冲突导致 parser 构建失败；kb sync 子命令 periods 子集渲染 KeyError；sync_sqlite 域分拍平契约不一致。
- ima 节流环境变量更名 ASTRO_IMA_PACE（默认 0.35s/次，兼容旧 LICAI_IMA_PACE）。
