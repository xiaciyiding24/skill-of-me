# fin-marketing-materials

金融营销宣传物料收集整理 skill **v1.5.0**

覆盖公募基金、理财子、**银行、保险公司、第三方投教平台**、券商资管、财经媒体、监管/协会投教、平台渠道的**产品营销 / 品牌营销 / 投教宣传**素材。

核心闭环：**多平台采集与导入 → 真实素材文件下载 → 三维分类与去重 → 本地归档（SQLite + JSON + 原始文件）→ Word 分析报告 + zip 交付包 → 10 类知识库同步**。机构名单支持用户自行维护，收集器支持插件式扩展。

## v1.5.0 主要更新

- **统一数据获取与真实文件下载**：不再只落 URL 元数据 JSON。默认下载 HTML 正文页、正文文本、正文图片、PDF/Office 附件到 `materials/<类型>/<机构>/<YYYY-MM>/files/<指纹前8位>/`，并在素材 JSON、CSV、Word 报告、Obsidian 素材卡中记录本地路径与下载状态（`ok / partial / failed / skipped`）。音视频下载需显式开启 `--download-kinds`。
- **11 类内置收集器**：
  - 通用：`web`（网页列表/详情）、`rss`（RSS/Atom，含 enclosure 附件与媒体标签）、`search`（必应/搜狗/360 搜索发现，解包必应跳转链接）
  - 平台：`wechat`（公众号 HTML/详情）、`weibo`（微博移动端接口 + 长文展开）、`bilibili`（B站 WBI 签名接口）、`douyin`（抖音分享口令 / RENDER_DATA）、`xueqiu`（雪球 token 预热 + 状态接口）
  - 通用协议与入口：`api`（自定义 JSON API 路径映射）、`browser`（Playwright 无头浏览器渲染，懒加载可选依赖）、`import`（URL / 分享口令 / CSV / Excel / JSON / TXT / 本地文件统一导入并自动路由富化）
- **断点续传与幂等**：同一 URL 已落盘文件直接复用；`download` 子命令可为存量素材批量补下或重试失败项；`state.json` 每合并完一个来源原子保存。
- **平台差异与异常处理**：按域配速、`robots.txt` 校验（CLI 默认开启）、编码自动识别（含 GBK）、SSL 证书错误单独分类、Cookie/自定义请求头 `${ENV}` 引用、图片/文档防盗链 Referer（用户显式配置优先）、风控页/假图拦截、单文件体积上限（超限不留半截文件）、同名归档防覆盖、Excel 公式注入防护。
- **运维与自检命令**：新增 `doctor`（依赖/浏览器/环境变量/目录可写自检，绝不打印凭证值）、`platforms`（平台能力矩阵）、`download`（存量补下）；新增 `python -m finmark` 入口。

## 安装

要求 Python ≥ 3.10。

```bash
# 核心依赖（必需：requests / PyYAML / matplotlib / python-docx / Pillow）
pip install -r requirements.txt

# 可选依赖（按需安装：browser 收集器需要 playwright，xlsx 导入需要 openpyxl）
pip install -r requirements-optional.txt
# 若使用 browser 收集器且本机没有 Edge/Chrome，再执行：
# playwright install chromium
```

## 快速开始

### 1. 环境自检与平台能力查看

```bash
python scripts/run_collection.py doctor              # 本地自检（--json 输出 JSON，--network 探测外网）
python scripts/run_collection.py platforms           # 平台输入/鉴权/下载内容矩阵（--json 输出 JSON）
```

### 2. 一键流程与按 URL / 文件导入

```bash
# 内置 95 家机构来源一键：采集 → 下载 → 分析 → Word 报告 → zip 交付包
python scripts/run_collection.py all --out output

# 直接给 URL / 分享口令 / 本地文件 / 清单文件（无需先登记机构）
python scripts/run_collection.py all --out output --url "https://mp.weixin.qq.com/s/xxxx"
python scripts/run_collection.py collect --out output --url-file links.txt --institution 手工收集

# 试运行（只跑前 5 个来源；--no-download 只采元数据）
python scripts/run_collection.py collect --limit-sources 5 --out output
python scripts/run_collection.py all --out output --url-file urls.csv --with-sources

# 单独生成分析与交付物
python scripts/run_collection.py analyze --out output       # 输出并落盘 analysis.json
python scripts/run_collection.py report --out output        # 金融营销素材分析报告.docx
python scripts/run_collection.py package --out output       # CSV + 金融营销素材交付包.zip
```

### 3. 存量素材补下 / 重试下载

```bash
python scripts/run_collection.py download --out output --limit 50
python scripts/run_collection.py download --out output --retry-failed --names 某基金 某银行
python scripts/run_collection.py download --out output --all          # 含已有文件的素材（同 URL 已落盘仍幂等跳过）
```

> 全局参数（`--out` / `--config` / `--user-config` / `--settings`）写在子命令前后均可。入口同时支持 `python -m finmark ...`。
> 程序默认开启真实文件下载（`collect` / `all`），传 `--no-download` 可退回仅元数据模式；`robots.txt` 校验在 CLI 采集默认开启（`--no-robots` 可关闭）。

## 平台、Cookie 与配置

各平台支持哪些输入、需要什么鉴权、能下载什么文件，详见：
- `references/platforms.md` — 平台能力矩阵、Cookie 获取与注入方式、Playwright 用法、import 文件列名别名、错误分类表。
- `references/configuration.md` — `settings.yaml` 全局配置、用户名单合并规则、`ChannelSource` 全字段（`headers` / `options` / `exclude_keywords`）、环境变量、目录与字段语义、`register_collector` 扩展指南。
- `references/troubleshooting.md` — 空结果、登录墙、风控、防盗链假图、SSL/编码、体积超限等排查手册。

配置样例（复制后按需修改，不要直接把含真实 Cookie 的文件提交到仓库）：
- `config/settings.example.yaml` — 超时、重试、并发、下载开关与体积上限、代理、robots 等全局参数。
- `config/platforms.example.yaml` — 11 类收集器的 `sources` 配置片段（Cookie 一律用 `${MY_COOKIE}` 环境变量占位，敏感平台默认 `enabled: false`）。

Cookie 与请求头支持三种来源（优先级从高到低）：
1. `ChannelSource.headers` 或 CLI `sources add --header "Referer: ..."`（用户显式 Referer 优先于平台默认防盗链 Referer）
2. CLI `--cookie "k=v; ..."`（建议传 `"Cookie: ${XUEQIU_COOKIE}"` 形式的环境变量引用）或 `settings.yaml` 中的 `extra_headers` / `cookie`
3. 平台收集器自动维护的会话 Cookie（如雪球首页预热的 `xq_a_token`）

合规边界：**不绕过登录墙、滑块/验证码或付费墙**。抖音/微博/小红书等平台遇到未登录拦截时，会如实返回 `auth_required` / `blocked` 并给出配置自有 Cookie、改用 Playwright 或人工导出链接导入的建议。

## 机构名单维护（sources 子命令）

内置 `config/sources.yaml` 95 家机构（20 公募基金 / 15 理财子 / 15 银行 / 10 保险 / 10 第三方投教平台 / 5 券商资管 / 10 财经媒体 / 6 监管协会 / 4 平台渠道）。用户维护写入 `config/user_sources.yaml`（或用 `--user-config` 指定路径），不改动内置文件：

```bash
python scripts/run_collection.py sources list
python scripts/run_collection.py sources add --name 某基金 --type fund \
    --collector wechat --url "https://mp.weixin.qq.com/s/xxxx" \
    --exclude-keywords 招聘 广告 --option max_links=20
python scripts/run_collection.py sources add --name 雪球专栏 --type platform \
    --collector xueqiu --url "https://xueqiu.com/u/123456" --header "Cookie: ${XUEQIU_COOKIE}"
python scripts/run_collection.py sources disable --name 某机构
python scripts/run_collection.py sources enable --name 某机构
python scripts/run_collection.py sources remove --name 某机构         # 内置机构转停用，用户机构删除
```

机构类型：`fund / wmc / bank / insurance / broker_am / edu_platform / media / regulator / platform / other`（`other` 用于手工导入与跨行业来源）。

## 知识库同步（kb 子命令）

```bash
# 本地目录型：markdown / obsidian / json / csv
python scripts/run_collection.py kb add-target --name 我的vault --type obsidian --path D:/ObsidianVault/金融素材

# 联网型：ima / dify / notion / yuque / siyuan / flomo（凭证走环境变量）
python scripts/run_collection.py kb add-target --name ima笔记 --type ima --option notebook_id=xxx
python scripts/run_collection.py kb add-target --name dify库 --type dify --option dataset_id=xxx

python scripts/run_collection.py kb push --out output
python scripts/run_collection.py kb status --out output
python scripts/run_collection.py kb remove-target --name 我的vault
```

关联关系约定：素材卡带 `[[机构-x]]`、`[[类型-x]]`、`[[形式-x]]`、`[[渠道-x]]` 双链并返回 `[[MOC-总索引]]`，有本地下载文件的素材卡附本地文件相对路径清单；机构档案含结构概览与素材清单；`relations.json` 提供结构化关联导出。写入幂等，单目标失败不拖垮其它目标。

凭证环境变量：
- ima：`IMA_OPENAPI_CLIENTID` / `IMA_OPENAPI_APIKEY`（或 `IMA_CLIENT_ID` / `IMA_API_KEY`，可选 `IMA_BASE_URL`）
- dify：`DIFY_API_KEY`（可选 `DIFY_BASE_URL`）
- notion：`NOTION_TOKEN`（option `database_id`）
- 语雀：`YUQUE_TOKEN`（option `repo`）
- 思源：`SIYUAN_TOKEN`（option `notebook` 或 `SIYUAN_ENDPOINT`）
- flomo：`FLOMO_WEBHOOK`（flomo 只推总索引）

## 输出目录结构

```text
output/
├── materials.db                          # SQLite 索引（WAL 模式，含素材元数据 JSON）
├── state.json                            # 断点与运行状态（原子写入）
├── analysis.json                         # 结构化分析结果
├── 素材清单.csv                           # 前 12 列固定兼容，末尾追加 download_status / local_files / file_count
├── 金融营销素材分析报告.docx
├── 金融营销素材交付包.zip                  # 含 materials/（含真实下载文件）、CSV、报告、analysis.json
└── materials/
    └── <material_type>/<机构>/<YYYY-MM>/
        ├── <标题>-<指纹前8位>.json         # 元数据 JSON（local_path 指向该文件自身相对路径）
        └── files/<指纹前8位>/             # 下载/复制的真实文件：page.html、body.txt、图片、PDF 等
```

## 目录说明（扁平模块布局）

为保持向后兼容，`finmark/` 下的模块**全部平铺**，不使用 `finmark/collectors/` 或 `finmark/kb/` 子包：

- `config/` — `sources.yaml`（内置 95 家）、`user_sources.yaml`（用户名单）、`settings.example.yaml`、`platforms.example.yaml`
- `finmark/` — 核心包：
  - 基础：`models.py`、`sources.py`、`registry_admin.py`、`http.py`、`classify.py`、`dedup.py`、`storage.py`
  - 收集器：`collectors_base.py`（含注册表与 `register_collector`）、`collectors___init__.py`（`build_collectors`）、`collectors_web.py`、`collectors_rss.py`、`collectors_search.py`、`collectors_platform.py`（微信/微博/B站/抖音/雪球）、`collectors_api.py`、`collectors_browser.py`、`collectors_import.py`
  - 下载与流水线：`extract.py`（正文/图片/附件/日期解析）、`downloader.py`（统一资产下载与本地文件复制）、`pipeline.py`、`analyze.py`、`charts.py`、`report.py`、`package.py`、`cli.py`
  - 知识库：`kb_render.py`、`kb_adapters.py`、`kb_sync.py`、`kb_ima_client.py`、`kb_kb_http.py` 等 `kb_*.py` 平铺模块
- `references/` — `platforms.md`、`configuration.md`、`troubleshooting.md`（按需加载的详细文档）
- `scripts/run_collection.py` — CLI 入口（等价于 `python -m finmark`）
- `tests/` — pytest 测试套件（`python runtests.py` 运行，自动禁止 `.pyc` 落盘并清理缓存）

## 测试

```bash
python runtests.py
```

测试全部使用离线 mock 与临时目录，不访问真实外网，也不在仓库目录留下二进制文件、隐藏文件或 `__pycache__`。

## 合规说明

素材著作权归原发布机构，采集与下载内容仅供内部研究、竞品分析与投教学习，请勿直接对外转发或商用。采集遵守目标站点 `robots.txt` 与访问频率限制，不绕过登录鉴权、验证码与访问控制；使用 Cookie 时请使用本人账号并注意账号安全与隐私保护。
