---
name: database-schema
version: 12.9.1
date: 2026-12-29
description: 数据库结构定义：列式存储、文本信封分发压缩、各文件字段与主键、派生报告口径。
---

# 数据库结构定义

> 本文描述 **v12.9.1 / 2026-12-29** 交付态的现场结构。规模数字随刷新变化，现场核对用
> `python -m fund_advisor data status` 与 `data audit --json`；本文只固定结构与口径，不充当计数事实源。

## 一、磁盘形态（四种，都走统一解码器）

| 形态 | 结构 | 用在哪些文件 |
|---|---|---|
| 旧版列式 | `{"_f": "c", "c": [列名...], "d": [[值...]...], "m": {...}}` | `fund_managers_distilled.json`、`fund_companies_distilled.json` |
| 新版列式 | `{"_f": [列名...], "c": [[列数组]...], "m": {...}}` | `fund_products.json` |
| 行式字典 | `{"items" / "views" / "news" / "h": [...], "meta" / "m": {...}}` | `manager_views.json`、`manager_news.json`、`holdings_database.json`、季度快照、`style_profiles.json` |
| 文本信封 | `{"_enc": "zlib+base64", "d": "<ASCII>"}` | 套在上面三种之外，仅三张大表 |

旧版列式的字段含义：`_f="c"` 是格式标识，`c` 是列名数组，`d` 是按 `c` 索引的行数组，`m` 是元数据。
新版列式的 `_f` 直接是列名数组，`c` 是等长的列数组，`m` 是元数据（产品表 `m` 内容见下）。
`load_json_data()` 的解码结果统一变成 `{"items": [{列名: 值}], "meta": {...}}`，调用方不必分辨新旧版；
v12.9 的等长列快路径用 `dict(zip)` 建行，ragged 数据退回逐格路径，语义不变。

### 文本信封分发（v12.5 起）

上传通道按扩展名把 `.json.gz` 判二进制整批拒收，明文 minify 后整包 17 MB 又越过 10 MB 上限，
故三张大表存成**仍是合法 JSON 纯文本、纯 ASCII** 的信封：

```json
{"_enc": "zlib+base64", "d": "<zlib(明文JSON) 的 base64，全部 ASCII>"}
```

| 文件 | 信封（交付态） | 解包后 minify | 数据来源 |
|------|------------|------|----------|
| `data/fund_products.json` | 1.58 MB | 8.72 MB | 天天基金 fundcode_search.js + 东方财富排行接口 |
| `data/manager_views.json` | 1.41 MB | 3.51 MB | 定期报告 PDF 摘录 |
| `data/manager_news.json` | 0.02 MB（24 KB） | 0.59 MB | 东财搜索 API + 天天基金公告 + 经理档案页 |

`fund_advisor_paths.load_json_data()` 检测到 `_enc` 即自动还原；`write_json_data(pack=None)` 按盘上形态回写
（`indent=None` 时真正 minify），所以采集器刷新后不会把明文落回分发表。
发布前 `python clean.py --pack` 打包、`--unpack` 还原缩进明文、`--check` 查残留。

### 读取方式（唯一正确姿势）

```python
from fund_advisor_paths import load_json_data, normalize_holdings

data = load_json_data("fund_products.json")   # 信封 + 列式都透明处理
rows = data["items"]                          # 已解码成 dict 列表
meta = data["meta"]

prod = next(r for r in rows if r["code"] == "110022")
print(prod["name"], prod.get("perf_1y"))

holding_rows = normalize_holdings(load_json_data("holdings_database.json"))  # h/m 紧凑格式
```

直接 `json.load()` 只会拿到列式结构甚至信封壳（正文是 base64 串，看起来"库是空的"），
是历史事故的高发点——只有在写 `data_quality` 这类底层模块时才自己开文件，且开完必须先过 `unpack_envelope()`。
持仓库不走列式解码，用 `normalize_holdings()` 把 `h/m` 展开成
`{fund_code, fund_name, manager, company, stock_code, stock_name, weight, quarter, date}` 行。

---

## 二、当期数据清单（2026-12-17 交付态）

| 文件 | 形态 | 规模 | 主键 / 去重口径 | 数据日期 |
|---|---|---|---|---|
| `fund_managers_distilled.json` | 旧版列式，25 列 | 4,423 行 | `manager_id` | 2026-12-17 |
| `fund_companies_distilled.json` | 旧版列式，6 列 | 162 行 | `name` | 2026-12-17 |
| `fund_products.json` | 信封 + 新版列式，31 列 | 30,927 行 | `code`（6 位） | 2026-12-17（净值日以 2026-12-16 为主） |
| `holdings_database.json` | `h/m` 紧凑 | 632 只基金 / 5,929 行 / 1,219 只个股 | `fc` + 股票代码 + `q` | 报告期 2026Q3（2026-09-30），快照 2026-10-28 |
| `holdings_history/2026Q2.json` | `h/m` 紧凑 | 211 只基金 | `fc` + 股票代码 | 2026-06-30 |
| `holdings_history/2026Q3.json` | `h/m` 紧凑 | 632 只基金 | `fc` + 股票代码 + `q` | 2026-09-30 |
| `manager_views.json` | 信封 + 行式，11 字段 | 1,400 条（Q3 1,222 + Q2 178） | `fund_code` × `report_date` | 快照 2026-10-29 |
| `manager_news.json` | 信封 + 行式，8 字段 | 1,185 条（新闻 991 / 访谈 193 / 公告 1） | `manager_id` + `title` + `date` | 2026-12-17 |
| `style_profiles.json` | 行式 | 6 类风格画像 | `style` | 配置常量（v5.2.0） |
| `external_data.json` | 行式占位 | `{"ratings": [], "m": {}}` | — | 需单独采集，不伪造 |
| `emotional_records.json` | 行式占位 | `{}` | `client_id` | 运行期写入 |

派生报告：`data/data_quality.json`（审计）、`data/data_freshness.json`（新鲜度）、
`data/update_meta.json`（更新历史）随刷新重跑；运行期 `nav_cache.db`、`mcp_sources.json`、
`mcp_ingested.json`、`live_nav_ingested.json`、`data/reports|clients|uploads/` 不入交付包，由 `clean.py` 清理。

---

## 三、各文件列定义

### fund_managers_distilled.json（4,423 行，25 列）

`m`: `{total_count: 4423, last_update: "2026-12-17", source: "天天基金 + 本地蒸馏",
style_distribution: {均衡型: 2736, 成长型: 368, 价值型: 1319}}`。
数组型字段在列式里以 JSON 字符串存放（例如 `sectors` 是 `"[\"金融\", \"消费\"]"`），取用前按需 `json.loads`。

| 列名 | 类型 | 说明 |
|------|------|------|
| `manager_id` | string | 经理 ID（主键） |
| `name` | string | 姓名 |
| `company_name` | string | 所属公司 |
| `current_fund_code` / `current_fund_name` | string | 当前管理基金代码 / 名称 |
| `tenure_days` / `tenure_years` | int / float | 任职天数 / 年数 |
| `total_scale` | string | 管理规模（如 `"2.48亿元"`） |
| `best_return` | string | 最佳收益（如 `"17.20%"`） |
| `investment_style` | string | 均衡型 / 成长型 / 价值型 |
| `sectors` / `sector_description` | string(JSON) / string | 重仓行业 / 行业配置描述 |
| `stock_pool` / `bond_pool` / `fund_pool` | string(JSON) | 重仓股 / 重仓债 / 重仓基金池 |
| `fund_stage` / `stage_description` | string | 基金阶段 / 阶段描述 |
| `investment_advice` / `risk_warning` | string | 投资建议 / 风险提示 |
| `suitable_investors` / `investment_period` | string | 适合投资者 / 建议投资周期 |
| `strengths` | string(JSON) | 优势标签 |
| `infrastructure_investment` | bool | 是否涉基础设施投资 |
| `raw_id` | string | 天天基金原始 ID |
| `last_updated` | string | 行级更新日期 |

### fund_companies_distilled.json（162 行，6 列）

`m`: `{total_count: 162, last_update: "2026-12-17", source: "从基金经理数据聚合"}`。

| 列名 | 类型 | 说明 |
|------|------|------|
| `name` | string | 公司名称（主键） |
| `manager_count` | int | 旗下经理数 |
| `total_scale` | float | 管理总规模（亿元） |
| `manager_ids` | string(JSON) | 经理 ID 列表 |
| `style_code` | string | 主风格代码（BALANCED/GROWTH/VALUE 等） |
| `alt_style_codes` | string(JSON) | 备选风格代码列表 |

### fund_products.json（30,927 行，31 列）

键 `code`（6 位）；`m` 含 `type` / `count` / `updated` / `source` / `columns` / `perf_source`
/ `perf_updated` / `profile_enriched`（约 500 行重点基金带深度档案）/ `carried_from`
/ `perf_count`（20,907）/ `perf_coverage_pct`（67.6%）/ `note`。
v12.3 前只有 15 列；v12.9 全量重建时按 `code` 回填非目录列，业绩列由
`scripts/data_collection/product_metrics.py` 采自东方财富排行接口。

| 列组 | 列名 | 覆盖与说明 |
|------|------|------|
| 主键与分类 | `code` `name` `type` `pinyin` `update` | 30,927 行全量 |
| 档案 | `scale` `inception_date` `manager` `management_fee` `custodian_fee` | 约 500 行有深度值 |
| 风险 | `risk_level` `risk_return_profile` | R1 981 / R2 5,018 / R3 6,818 / R4 10,064 / R5 7,993 / 无类型 53；长文原文在 `risk_return_profile` |
| 业绩 | `nav` `nav_date` `perf_1d` `perf_1w` `perf_1m` `perf_3m` `perf_6m` `perf_1y` `perf_2y` `perf_3y` `perf_ytd` `perf_since` | 单位净值与 10 个周期收益率（%）：21,093 只带 `nav`、18,911 只有 `perf_1y`、14,021 只有 `perf_3y`；缺失为空值，筛选/排行只在有数据的同类样本内进行 |
| 费率 | `purchase_fee` | 21,083 只有值，形如 `"0.15%"` |
| 溯源 | `perf_source` `perf_updated` | 21,094 行有 `perf_source`；`perf_updated=2026-12-17` 共 20,907 行，另 187 行为 `2026-10-29`（`carried_from` 口径） |
| 档案长文 | `investment_goal` `investment_scope` `investment_strategy` `benchmark` | 约 500 行有值 |

### holdings_database.json / holdings_history/*.json（h/m 紧凑格式）

顶层 `{"h": [基金...], "m": {元数据}}`，没有列式压缩。

| 字段 | 说明 |
|------|------|
| `h[].fc` / `fn` / `mg` / `co` | 基金代码 / 名称 / 经理 / 公司 |
| `h[].q` / `d` | 该基金重仓的记录报告期（如 `2026Q3`）/ 报告期截止日 |
| `h[].ss` | 十大重仓 `[[股票代码, 股票名称, 占净值比例%], ...]` |
| `m` | `count` / `quarter` / `asof` / `target_quarter` / `disclosure_status` / `period_mix` / `period_ratio` / `page_parsed` / `fetched_at` / `source` / `success_rate` |

当期库的 `period_mix` 里 594/632 只基金整只都是 2026Q3，其余沿用其最近已披露报告期；
行口径 97%（5,747/5,929）为 2026Q3。2026Q2 快照的 `h[]` 没有 `q`/`d` 字段（当时未逐行标报告期，
由 `m.quarter` 统一给），环比引擎按两季快照整体对比。

### manager_views.json（1,400 条，11 字段）

顶层 `{"views": [...], "meta": {...}}`，记录字段：
`manager_id` `manager_name` `company` `fund_code` `fund_name` `report_date` `report_title`
`views` `outlook` `performance` `quarter`。
`meta` 含 `total_views` `last_update`（2026-10-29）`source` `report_types` `quarter`
`target_quarter` `disclosure_status` `quarter_mix`（Q3 1,222 / Q2 178）。
采集按 `(基金代码, 报告期)` 去重，正文按汉字数 ≥20 过滤；`outlook` 为空表示没解析到正文，不代表经理没写展望。

### manager_news.json（1,185 条，8 字段）

顶层 `{"news": [...], "meta": {...}}`，记录字段：
`manager_id` `manager_name` `title` `date` `source` `url` `type` `summary`。
`meta` 含 `total` `managers_scanned`（4,423）`last_update`（2026-12-17）`source`。
`type` 分布：新闻 991 / 访谈 193 / 公告 1。全量链与月度更新共用
`scripts/data_collection/manager_news_collector.py`，扁平 schema 是
`advisor_engine` / `manager_persona` / `market_pulse` 的读取契约，不要改回嵌套 `articles`。

### style_profiles.json / 占位文件

`style_profiles.json`：`{profiles: [{style, name, description, indicators, weight}, ...], _meta: {version: "5.2.0", ...}}`，
6 类（`value_growth` / `deep_value` / `aggressive_growth` / `quality` / `momentum` / `index`）。
`external_data.json` 为 `{"ratings": [], "m": {}}`，`emotional_records.json` 为 `{}`——占位骨架不填假数据，
`check` 会如实标为可选/过小。

### 派生报告

| 文件 | 关键字段 |
|---|---|
| `data_quality.json` | `generated_at` `status` `score` `counts`（managers/products/companies/holdings_rows/holdings_funds/holdings_stocks/views/news）`duplicates` `coverage` `freshness`（逐库 date/days_old/status）`files`（名称/size_kb/rows）`issues` `components` |
| `data_freshness.json` | `initialized` `generated_at` `placeholder` `files.<库>.{status, days_old, count}` |
| `update_meta.json` | `update_count` `last_update` `history[]`（`type` / `time` / `results` / `note`）；`results.holdings` 记基金数，行数另记 `holdings_rows`，与 `data_quality.counts` 同口径 |

`consistency_check.py` 对账 `databaseStats` ↔ `data_quality.counts` ↔ `data_freshness.files` ↔ `update_meta` 末条计数，
以及 `files.<库>.rows` 与 `counts.*` 自洽；任何一项漂移 `--strict` 退出 1。

---

## 四、数据索引设计

按公司名称/风格查经理（旧版列式原始结构，`data` 为解码前的字典）：

```python
from collections import defaultdict

columns = data["c"]
company_idx = columns.index("company_name")
manager_by_company = defaultdict(list)
for row in data["d"]:
    manager_by_company[row[company_idx]].append(row[columns.index("manager_id")])

style_idx = columns.index("investment_style")
manager_by_style = defaultdict(list)
for row in data["d"]:
    manager_by_style[row[style_idx]].append(row[columns.index("manager_id")])
```

日常查询优先用 `load_json_data()` 解码后的 `items`；v12.9 的 `product_screener._code_index()`
已按 `rows` 对象身份缓存 `code → row` 索引（LRU 上限 4），不要在调用方再叠一层常驻索引。
