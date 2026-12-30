---
name: fin-marketing-materials
version: 1.5.0
agent_created: true
display_name: 金融营销素材收集
display_name_en: Fin Marketing Materials
description_zh: "金融营销物料全平台采集与下载：覆盖公募/理财子/银行/保险/券商资管/投教平台，并支持公众号、微博、B站、抖音、雪球、小红书等平台的 URL/分享文案/CSV 清单/本地文件输入，统一正文提取、图片海报/PDF/附件下载归档，生成图文并茂 Word 报告与 zip 交付包并同步知识库。"
description_en: "Cross-platform finance marketing collateral collector and downloader across funds, WMCs, banks, insurers, broker AM and education platforms, plus WeChat/Weibo/Bilibili/Douyin/Xueqiu and browser/URL/CSV/local-file imports, unified asset downloading, Word reports, zip bundles and knowledge-base sync."
description: 金融营销宣传物料收集、全平台数据获取与下载整理。覆盖公募基金、理财子、银行、保险公司、券商资管、第三方投教平台、财经媒体、监管/协会投教与平台渠道，并支持微信公众号、微博、B站（WBI 签名）、抖音、雪球、小红书/视频号（浏览器渲染）等社交平台采集；支持机构来源库、直接 URL、分享口令文案、CSV/JSON/XLSX 清单、本地海报/PDF 文件等多种输入来源。统一执行候选采集→三维分类（类型×形式×渠道）→URL/内容双重去重→资产下载与正文富化（HTML/正文 txt/海报图片/PDF 附件/可选音视频）→归档与资产清单，产出图文并茂 Word 报告与含真实素材文件的 zip 交付包，并可同步到 ima/dify/Obsidian 等 10 类知识库。提供 doctor 环境自检、platforms 能力矩阵、download 存量断点补下与 sources 名单维护。当用户需要全平台收集下载金融营销/投教素材、做多平台竞品素材调研、整理零散素材链接或截图海报、交付素材包+分析报告或沉淀知识库时使用。
---

# fin-marketing-materials 金融营销素材收集与下载（v1.5.0）

## 1. 核心能力与边界

- **全平台输入来源**（11 个内置收集器 + `register_collector` 扩展）：
  - 基础来源：`web`（官网/通用网页链接扫描）、`rss`（RSS2/Atom/enclosure/相对路径/智能日期）、`search`（bing/baidu/sogou/so360，支持必应跳转解码，默认关闭易触发风控）。
  - 社交平台：`wechat`（公众号文章标题/正文/封面/mmbiz 图片）、`weibo`（微博移动接口单条+长文展开+用户时间线）、`bilibili`（公开 view 接口 + UP主空间 WBI 签名）、`douyin`（分享口令/短链解析与 RENDER_DATA 提取）、`xueqiu`（xq_a_token 预热+自动重试 1 次）。
  - 扩展来源：`api`（通用 JSON API 点分路径映射与 URL 模板）、`browser`（Playwright + 系统 Edge/Chrome 渲染 JS 页面并支持 Cookie 注入）、`import`（URL/分享口令/CSV/JSON/JSONL/XLSX 清单/本地文件导入并按域名自动路由平台富化）。
- **统一获取与下载闭环**：候选采集 → 分类（关键词打分，标题权重 2、摘要 1，6 位基金代码强信号）→ 去重（归一化 URL 指纹 + 内容哈希）→ **统一下载与详情富化**（保存 HTML、正文 txt、封面/正文图、PDF 等附件；图片自动带平台防盗链 Referer；单文件默认 50MB 上限、二进制文件数与图片数上限；**资产级断点续传**，同 URL 已落盘文件不重复下载）→ 落盘元数据卡与资产清单（`extra.assets`、`local_files`）。
- **稳定性与失败隔离**：按域加锁配速（默认 2s/域，多线程并行 fetch 但主线程合并下载与写库保证 SQLite 安全）、UA 轮换、超时/5xx/429 退避重试（429 遵循 Retry-After）、智能编码识别（header charset → meta charset → apparent → utf-8 → gb18030）、SSL/重定向/风控错误专项分类、单来源与单文件失败均隔离、`state.json` 原子写入且每源完成即保存、zip/CSV/YAML 原子替换不产半截文件、下载失败保留元数据正常参与统计与报告。
- **合规红线（必须遵守）**：素材著作权归原发布机构，交付物仅供内部研究与竞品分析；不绕过登录墙、滑块或验证码；遇到风控/验证如实报 `blocked`/`auth_required` 并建议用户配置自有 Cookie（`${ENV}` 环境变量引用，禁止把 Cookie 明文写进配置或报告）、改用 `browser` 收集器或人工/浏览器插件收集后导入。CLI 默认开启 robots.txt 校验（`--no-robots` 可关）。

## 2. 开工前检查与依赖

```bash
pip install -r requirements.txt                  # 核心依赖：requests/PyYAML/matplotlib/python-docx/Pillow
# 按需安装可选依赖（browser 收集器需要 playwright，导入 .xlsx 清单需要 openpyxl）
pip install -r requirements-optional.txt

python scripts/run_collection.py doctor --network   # 自检 Python/依赖/系统浏览器/环境变量是否已设置/配置可写
python scripts/run_collection.py platforms          # 打印各平台输入方式、鉴权差异与可下载物矩阵
```

- Python ≥ 3.10。`browser` 收集器默认优先调用系统 Edge/Chrome，通常无需执行 `playwright install chromium`。
- `doctor` 对环境变量只报告是否已设置，**绝不打印 Cookie 或密钥的值**。

## 3. 快速执行流程（CLI）

所有命令通过 `python scripts/run_collection.py <子命令>` 执行；全局参数 `--out` / `--config` / `--user-config` / `--settings` 写在子命令前后均可。输出目录请放在 skill 目录之外（避免污染仓库交付守卫）。

### 3.1 按机构注册库采集（默认开启下载）

```bash
# 小范围试运行（前 5 个来源）
python scripts/run_collection.py collect --limit-sources 5 --out D:/data/finmark_out

# 一键全流程：采集+下载 → analysis.json → Word 报告 → zip 交付包
python scripts/run_collection.py all --out D:/data/finmark_out

# 按机构类型过滤（fund/wmc/bank/insurance/broker_am/edu_platform/media/regulator/platform/other）
python scripts/run_collection.py collect --types fund wmc --names 工银瑞信基金 招银理财 --out D:/data/finmark_out

# 只跑元数据、不下载正文与图片文件
python scripts/run_collection.py collect --no-download --limit-sources 10 --out D:/data/finmark_out

# 已有数据时单独重跑分析 / 报告 / 打包（--no-materials 可打不含 materials 目录的轻量包）
python scripts/run_collection.py analyze --out D:/data/finmark_out
python scripts/run_collection.py report --out D:/data/finmark_out
python scripts/run_collection.py package --out D:/data/finmark_out
```

### 3.2 多平台零散输入（--url / --url-file，按 URL 自动识别平台）

传入 `--url` 或 `--url-file` 后，**默认只采集这些输入**（不启动机构库 95 家来源）；如需同时跑机构库加 `--with-sources`。

```bash
# 混合传入公众号文章、B站视频、微博链接、抖音分享口令、本地海报文件（可重复 --url）
python scripts/run_collection.py collect --out D:/data/adhoc \
  --url "https://mp.weixin.qq.com/s/xxxxxxxx" \
  --url "https://www.bilibili.com/video/BV1xxxxxxxx" \
  --url "4.82 复制打开抖音... https://v.douyin.com/xxxxx/" \
  --url "D:/下载/双11海报.jpg" \
  --institution 竞品调研 --institution-type fund

# 从清单文件导入（支持 txt/csv/tsv/json/jsonl/xlsx，含中文列名；本地文件路径亦可直接写入清单）
python scripts/run_collection.py collect --url-file D:/素材清单.csv --out D:/data/adhoc

# 存量库补下/重试本地文件（断点续传；--retry-failed 重试 partial/failed；--limit 控制单次处理条数）
python scripts/run_collection.py download --out D:/data/finmark_out --limit 200
python scripts/run_collection.py download --out D:/data/finmark_out --retry-failed --limit 500
```

CSV 清单列名支持中英文别名：`title/标题`、`url/链接`、`publish_date/日期`、`summary/摘要`、`image/cover/海报`（本地路径复制或 http 图床下载）、`file/本地文件`（本地海报/PDF/docx/txt 直接归档）、`institution/机构`、`institution_type`、`channel`。

### 3.3 下载策略参数（collect / all / download 通用）

- `--download-kinds html text image document`：默认这四类；传 `video`/`audio` 或 `all` 开启音视频（体积仍受限）。B站视频还需渠道 `options.download_video: true`。
- `--max-file-mb 50`（单文件上限）、`--max-files-per-item 8`（单素材二进制文件数预算）、`--max-images-per-item 6`（图片数上限）。
- `--no-detail-fetch`：不回抓详情页（只落收集器候选元数据与收集器已提取的封面/正文/图片）。
- 网络与凭证：`--min-interval`（默认 2.0s）、`--timeout`、`--retries`、`--proxy`、`--no-verify-ssl`（仅排查自签证书）、`--no-robots`、`--cookie "${MY_COOKIE}"`（推荐用环境变量引用）。

## 4. 输出目录与关键字段（务必按此口径向用户解释）

```
<out>/
├── index.db                                 # SQLite（WAL 模式，按指纹主键检索）
├── state.json                               # 断点状态与上次运行统计（含 errors 明细，原子更新）
├── kb_state.json                            # 知识库目标与幂等映射（kb 子命令产生）
├── materials/<机构类型>/<机构>/<YYYY-MM>/
│   ├── <标题>-<fp8>.json                     # 元数据卡（对应 Material.local_path）
│   └── files/<fp8>/<page.html|body.txt|图片|PDF...>  # 真实下载/导入的素材文件
├── charts/*.png  ├── analysis.json
├── 金融营销素材分析报告.docx
└── 金融营销素材交付包.zip                     # 含 materials/（元数据+files 资产）+ 素材明细.csv + 报告 + README
```

- **`Material.local_path`** 仍指元数据卡 `.json`（向后兼容）；真实下载文件清单在 **`Material.local_files`**（列表）与 **`Material.extra["assets"]`**（每项 `{url, local_path, kind, bytes, mime, status, error}`）。`素材明细.csv` 末尾新增 `download_status`、`local_files`、`|`-分隔文件列表、`file_count` 三列（前 12 列顺序不变，UTF-8-BOM，含公式注入防护）。
- **`download_status` 口径**：`""`（未执行下载）、`ok`、`partial`（部分文件下载失败）、`failed`（尝试下载全部失败）、`skipped`。**下载失败不会把素材 `status` 置为 error**——有效元数据照常进入报告、CSV、zip 与知识库，用户可用 `download` 子命令补下。
- **去重**：URL 归一化（去 utm/spm/from/ref/share 等跟踪参数、fragment、默认端口、尾斜杠）取指纹 + 标题摘要内容哈希双重去重。注意短锚文本同标题可能触发内容去重（如需关闭可用 `filter_new(..., check_content=False)`）。

## 5. 机构名单维护（sources 子命令）

- 内置 `config/sources.yaml` 95 家机构不改；用户维护写入用户名单（默认 `config/user_sources.yaml`，支持 `--user-config` 或放在自定义 `--config` 同目录自动识别；`--config` 也支持指定别的 `sources.yaml`）。
- **同名覆盖规则（重要）**：`user_sources.yaml` 中与内置同名的机构会**整条目覆盖**内置机构的所有 `channels`（不是追加）。`sources add` 同名机构时也只写入新渠道——若用户想保留内置官网渠道再加新平台渠道，必须提醒用户在 `user_sources.yaml` 里把内置渠道与新渠道一起写进 `channels`。

```bash
python scripts/run_collection.py sources list
python scripts/run_collection.py sources add --name 某机构 --type fund \
  --url "https://mp.weixin.qq.com/s/xxx" "https://www.example.com/news" \
  --collector wechat --channel wechat --keywords 投教 理财
python scripts/run_collection.py sources add --name 某微博号 --type fund \
  --url "https://weibo.com/u/123456789" --collector weibo --header 'Cookie=${WEIBO_COOKIE}' --option max_items=20
python scripts/run_collection.py sources disable --name 某机构   # / enable / remove
```

`ChannelSource` 扩展字段：`headers`（请求头，值支持 `${ENV}`）、`options`（收集器参数；未知顶层字段也会自动归入 `options`）、`exclude_keywords`。渠道值新增支持 `xiaohongshu/kuaishou/zhihu/toutiao/video_account`，机构类型新增 `other`。配置示例直接参考 `config/platforms.example.yaml` 与 `config/settings.example.yaml`。

## 6. 知识库同步（kb 子命令，保持 v1.4 全部能力）

支持 10 类目标：本地 `markdown / obsidian / json / csv` 与联网 `ima / dify / notion / yuque / siyuan / flomo`。素材卡自动建立 `[[机构-x]]`/`[[类型-x]]`/`[[形式-x]]`/`[[渠道-x]]`/`[[MOC-总索引]]` 双链并导出 `relations.json`；有本地文件的素材卡会附加本地文件清单。写入幂等、单目标失败隔离。

```bash
python scripts/run_collection.py kb add-target --name 我的vault --type obsidian --path D:/ObsidianVault/金融素材
python scripts/run_collection.py kb add-target --name ima笔记 --type ima --option notebook_id=xxx
python scripts/run_collection.py kb push --out D:/data/finmark_out
python scripts/run_collection.py kb status --out D:/data/finmark_out
```
凭证环境变量：`IMA_OPENAPI_CLIENTID`/`IMA_OPENAPI_APIKEY` 或别名 `IMA_CLIENT_ID`/`IMA_API_KEY`（ima，可选 `IMA_BASE_URL`）、`DIFY_API_KEY`（dify，option `dataset_id`，可选 `DIFY_BASE_URL`）、`NOTION_TOKEN`（notion，option `database_id`）、`YUQUE_TOKEN`（yuque，option `repo`）、`SIYUAN_TOKEN`（siyuan，option `notebook`，可选 `SIYUAN_ENDPOINT`）、`FLOMO_WEBHOOK`（flomo 只推总索引）。

## 7. 按需加载的参考资料（不要一次性全部读入）

- `references/platforms.md` — **处理具体平台或平台报错时读**：各平台输入形态、Cookie 获取与注入、options 参数（微博长文/时间线、B站 WBI 与预览流、雪球 token 重试、抖音口令/RENDER_DATA、API 路径映射、browser links/detail 模式、import 清单中文列名）、强风控平台替代工作流（用户自有 Cookie / Playwright / 浏览器插件 + import）、完整错误分类表。
- `references/configuration.md` — **改 YAML 配置、凭证、存储口径或写自定义收集器时读**：settings 优先级、`ChannelSource` 全字段、env 清单、下载归档目录与字段语义、`register_collector` 自定义收集器开发示例、不可破坏的测试兼容契约。
- `references/troubleshooting.md` — **遇到空结果、风控、乱码、SSL、磁盘/打包问题时读**：按现象定位的排障步骤与退出码说明（0=流程跑完但需看来源失败数、1=业务失败、2=参数/配置/文件错误、130=手动中断已落盘）。

## 8. 面向用户的交付表述要求

1. 区分「候选采集成功」与「资产下载成功」：向用户报告时同时说明 `new`（新入库素材条数）、`downloaded_files`（下载落盘文件数）和 `download_status=partial/failed` 的素材数，不要把只入库链接说成已下载文件。
2. 对登录墙平台（如抖音、小红书）明确说明哪些因未登录未获取、给了什么替代方案；绝不把占位链接或错误页当正文交付。
3. 自检命令：`python runtests.py`（运行 pytest 并自动清理字节码与缓存，当前含 v1.5.0 全量回归测试）。
