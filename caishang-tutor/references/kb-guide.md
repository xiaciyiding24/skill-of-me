# 知识库/数据库接入指南（kbsync 十类适配器 + ima 学习闭环）

`kbsync.py` 把 学习计划 / 学习日历 / 50 课全文笔记 / 术语表 / 考试记录 / 错题本 /
结业证书 / **新知识清单** 写入用户指定的目标。一个 workspace 可配置**多个**目标同时同步；
联网目标失败自动隔离（单库失败不影响其它库，修好后重跑 sync 续传）。

## 适配器总览

| 类型 | 适合的知识库 | 说明 |
|------|--------------|------|
| `ima` | 腾讯 ima（个人笔记） | 官方 OpenAPI，零依赖；写入+读取双向，见下文 ima 章节 |
| `obsidian` | Obsidian（推荐）、Logseq | frontmatter + `[[双链]]` + MOC 索引页 |
| `markdown` | 本地文件夹、飞书文档、印象笔记、FlowUs、Typora | 标准 md 目录树，各平台均有 md 导入 |
| `yuque` | 语雀 | REST API 原地更新，需 token |
| `siyuan` | 思源笔记 | 本地 API（127.0.0.1:6806），原地更新 |
| `flomo` | flomo（Pro） | webhook 推送碎片卡片；课程合并为一张目录卡 |
| `notion` | Notion | 官方 API 写入 database（联网） |
| `sqlite` | 任何支持 SQLite 的工具（DBeaver/BI/自研系统） | 单文件关系库 |
| `json` | 任意系统二次开发 | 完整交换包 `caishang_bundle.json` |
| `csv` | Excel / WPS / Anki / Google Sheets | lessons/calendar/exams/mistakes 四表 |

## 腾讯 ima（重点：双向学习闭环）

ima 是唯一支持**双向**的目标：既能把学习资料写进去，也能从里面学新知识。

### 写入（kbsync --type ima）

```bash
python scripts/kbsync.py add-target --name ima笔记 --type ima
python scripts/kbsync.py sync
```

- 写入的是**个人笔记**（官方 OpenAPI，凭证读取顺序：环境变量 `IMA_OPENAPI_CLIENTID`/
  `IMA_OPENAPI_APIKEY` → `~/.config/ima/{client_id,api_key}`，在 ima.qq.com/agent-interface 获取）。
- **为什么写笔记不写知识库条目**：账号若无「可添加的知识库」（订阅库只读），知识库条目
  无法写入；个人笔记始终可写。若你有可添加的知识库，可
  `--option kb_id=xxx` 让写入的笔记同时挂到该库。
- 可选 `--option notebook_id=ima笔记本ID` 指定笔记本。
- **幂等**：写入映射存 `state.json` 的 `sync_state`；重复 sync 内容未变自动跳过，
  变了追加「🔄 更新」段（ima 无覆盖更新接口，历史段保留可追溯）。
- 超长内容自动分块（防单次写入超限 100009）。

### 读取学习（kb_learn.py，从 ima 学新知识）

```bash
python scripts/kb_learn.py discover --query 货币基金 [--notes] [--limit 每库条数]
python scripts/kb_learn.py ingest --all          # 拉正文→术语/课程匹配→摘要
python scripts/kb_learn.py list                  # 查看清单与状态
python scripts/kb_learn.py show --id note:xxx    # 看单条详情
python scripts/kb_learn.py link --id note:xxx --lesson l2_05   # 人工校正关联
python scripts/kb_learn.py review --id note:xxx  # 标记已复习（进报告）
python scripts/kb_learn.py quiz --id note:xxx    # 术语挖空自测卡
python scripts/kb_learn.py archive --id note:xxx
```

工作方式与边界（实测口径）：
- `discover` 跨**全部知识库**聚合搜索 + 可选搜个人笔记正文；单库搜索失败只告警不中断
  （ima 搜索时好时坏，反复跑 discover 会增量累积候选）。
- **订阅知识库的文件正文拉不动**（平台错误 220030，OpenAPI 权限边界）：
  候选会标 `⛔受限`，`ingest --all` 默认跳过（`--include-restricted` 强制）。
  想让 caishang-tutor 学订阅库里的内容：在 ima 客户端里**转存为个人笔记**再摄取。
- 个人笔记正文可正常拉取学习（笔记标题/正文搜索都支持）。
- 自动课程关联偏保守（得分 ≥2 才挂，防误挂）；可随时用 `link` 人工校正，
  人工关联优先于自动匹配。
- 摄取产物进 `state.json` 的 `kb_knowledge`，并生成「新知识清单」：
  - `kbsync.py sync --what knowledge` 可把清单存回任何知识库（含 ima，形成闭环）；
  - 每日简报自动附「📚 ima 拓展资料（今日课程相关）」；
  - 学习报告/监督报告给出摄取与复习统计。
- 分层原则：**本地 50 课是权威教材，ima 摄取内容一律是拓展资料**（渲染时带来源标注）。
  本模块对 ima 只读不写——回写统一走 kbsync，绝不修改你的已有笔记。

## Obsidian（本地首选）

```bash
python scripts/kbsync.py add-target --name 我的vault --type obsidian --path "D:/ObsidianVault/投教学习"
python scripts/kbsync.py sync
```
生成 `投教学习MOC.md`（总索引）+ `01-课程/` 50 篇 + 计划/日历/术语/考试/错题/新知识清单。
课程间 prereq/related 双链可点。

## 语雀（yuque）

1. 语雀「设置 → 账户 → 开发者」创建 Token：`export YUQUE_TOKEN=xxx`（Windows `setx`）。
2. 知识库 URL 里取 namespace（`yuque.com/用户名/知识库slug`）：
   ```bash
   python scripts/kbsync.py add-target --name 语雀库 --type yuque --option repo=用户名/知识库slug
   python scripts/kbsync.py sync --target 语雀库
   ```
   每项内容一篇文档（markdown），变更原地更新（PUT），重复同步不产生重复文档。

## 思源笔记（siyuan）

1. 思源左栏笔记本图标 → 右键复制笔记本 ID。
2. ```bash
   python scripts/kbsync.py add-target --name 思源 --type siyuan --option notebook=笔记本ID
   python scripts/kbsync.py sync --target 思源
   ```
   默认连 `http://127.0.0.1:6806`；「设置→关于→API token」配置了就
   `--option token=xxx` 或 `export SIYUAN_TOKEN=xxx`。文档树落在 `/投教学习/` 下；
   变更原地更新（updateBlock），文档被删自动重建。

## flomo（flomo）

flomo Pro → 扩展能力 → API，复制 webhook（`https://flomoapp.com/iwh/xxx`）：

```bash
export FLOMO_WEBHOOK=https://flomoapp.com/iwh/xxx     # 或 --option webhook=
python scripts/kbsync.py add-target --name flomo --type flomo
python scripts/kbsync.py sync --target flomo
```
设计为碎片卡片：计划/考试/错题/新知识各一张卡，**课程合并为一张「目录+进度」卡**
（绝不 50 条刷屏）；超 8000 字符截断并提示看完整库。`#投教专员` 标签便于在 flomo 里聚合。

## Notion（官方 API，联网）

1. https://www.notion.so/my-integrations 新建 integration，复制 token。
2. 建 database（属性：标题 `标题`，文本 `课程`、`考试`、`分钟`），与 integration 共享，
   复制 database id。
3. ```bash
   export NOTION_TOKEN=xxx
   python scripts/kbsync.py add-target --name notion库 --type notion --option database_id=数据库ID
   python scripts/kbsync.py sync --target notion库
   ```
   当前写入学习日历行；课程全文建议同时配一个 markdown 目标再整库导入 Notion。

## SQLite / Excel / Anki / JSON

```bash
python scripts/kbsync.py add-target --name 数据库 --type sqlite --path "D:/caishang.db"
python scripts/kbsync.py add-target --name 表格 --type csv --path "D:/caishang_csv"
```
- SQLite 六表幂等 upsert；csv 为 UTF-8-BOM（Excel 直接开不乱码），
  `mistakes.csv` 可导入 Anki 做间隔重复错题卡。
- `json` 适配器输出完整交换包，任何自建系统直接消费。

## 常见问题

- **同步范围控制**：`sync --what lessons,plan,knowledge`（可选：
  lessons/plan/calendar/glossary/exams/wrongbook/certificate/knowledge；另有按需项
  `report`＝当前学习报告快照，不进默认全集）。
- **失败隔离**：联网目标（ima/yuque/siyuan/flomo/notion）失败不影响其它目标；
  全部失败才整体报错。部分失败时 sync 退出码为 1，提示失败清单。
- **重复同步**：本地类（obsidian/markdown/sqlite/json/csv）天然幂等；
  联网类靠 sync_state 幂等（未变跳过/变更更新）。清掉 `state.json` 的
  `sync_state.<目标名>` 可强制重写（ima 会生成新笔记，旧的需手动删）。
- **限频**：ima 客户端默认 0.35s/次节流（`CAISHANG_IMA_PACE` 可调）；遇到 20002
  限频错误稍等重跑即可（幂等映射保证不会重复写入）。
- **多设备**：把 `--workspace DIR` 指向网盘同步目录，state.json 跟着走。
