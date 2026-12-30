---
name: dangjian-material-studio
version: 1.0.0
display_name: "学习资料采集与制作"
display_name_en: "Learning Material Studio"
description: "学习资料采集与材料制作：从已登记的媒体站点抓取资料入库，接入本地知识库（ima / Dify / Obsidian / 任意目录），生成图文并茂的课件 PPT/Word/PDF/HTML、学习笔记、会议纪要（腾讯会议）、日历（含 ICS）与讲稿；每条要点可回指原文出处，带规范表述检查。支持完全离线的本地大模型问答：文档解析、知识库构建、语义检索与问答生成四模块，全流程只连 127.0.0.1 不出本机。首次使用需导入领域数据包（见 knowledge/README.md）。当用户提到学习资料采集、课件制作、讲稿、学习笔记、会议纪要、日历、知识库出材料、离线问答时使用。"
description_zh: "学习资料采集与材料制作：从已登记的媒体站点抓取资料入库，接入本地知识库（ima / Dify / Obsidian / 任意目录），生成图文并茂的课件 PPT/Word/PDF/HTML、学习笔记、会议纪要（腾讯会议）、日历（含 ICS）与讲稿；每条要点可回指原文出处，带规范表述检查。支持完全离线的本地大模型问答：文档解析、知识库构建、语义检索与问答生成四模块，全流程只连 127.0.0.1 不出本机。首次使用需导入领域数据包（见 knowledge/README.md）。当用户提到学习资料采集、课件制作、讲稿、学习笔记、会议纪要、日历、知识库出材料、离线问答时使用。"
description_en: "Learning material collection and production: fetch articles from registered media sites, connect local knowledge bases (ima / Dify / Obsidian / any directory), and produce illustrated courseware (PPT/Word/PDF/HTML), study notes, meeting minutes (Tencent Meeting), calendar (with ICS), and speeches. Every bullet traces back to its source. Includes terminology consistency checks. Supports fully offline local-LLM question answering via four modules (document parsing, knowledge-base construction, semantic retrieval, answer generation) that talk only to 127.0.0.1. Import the domain data pack on first use (see knowledge/README.md)."
---

# 学习资料采集与制作

## 这个技能做什么

一句话：**把原文素材和本地知识库的料，做成能拿去讲、能存档、每一句都能回指来源的课件和文字材料**。

产出物四类，全部要求"图文并茂 + 引注可查"：
1. 课件：PPTX / DOCX / PDF / HTML（HTML 整个目录拷走可离线讲）；
2. 文字材料：学习笔记、会议纪要、讲稿（宣讲提纲/评论员文章/学习体会…）、方案；
3. 日历：Markdown + `.ics`（可导入客户端），含固定节点、周年、组织生活、素材关联；
4. 素材库：抓来的原文 + 图片 + 视频链接 + 本地知识库 ingest 进来的文档，长期可检索。

## 铁律（违反任何一条就不能交付）

1. **不编造**。数字、日期、届次、引文只能来自素材库或 `knowledge/*.json`；查不到就写进 `gaps`，
   让使用者补采。模型的"印象"在正式材料里是事故源。
2. **要点必须是原文摘录**。生成的 bullets/quotes 是原句，不是改写；要改写须由使用者署名。
3. **图文并茂是验收项**。`plan` 统计里 `with_image` 与 `with_figure` 必须都 > 0，
   PPTX 的 `missing_images` 必须为空，DOCX 的 `images` 不能为 0。做不到就补素材，别交纯文字稿。
   前提是库里确实有素材：素材库为空时这一条无从验起，`gaps` 会写"需要补采"。
4. **规范表述过闸**。渲染前内部会跑 `terms` 检查，error 级问题（语序、称谓、简称）直接拒绝出成品。
   被拦下就改文本，不要绕过。数据包未导入时不检查，`status` 会提示。
5. **体会、决议确认不代写**。笔记的 `reflections`、纪要的 `decisions/actions` 只出候选与提示，
   必须本人/组织确认。
6. **视频链接实时抓 + 回访确认**。绝不按标题猜 URL、绝不写死在知识文件里；
   `reachable` 不成立的条目不进成品。
7. **凭证只从环境变量读**，不写进 config、不进产物、不进日志。
8. **ima 没有开放上传 API**，只能生成让用户拖进客户端的导入包；Dify 只做只读检索，不写入。

## 上手

```bash
# 在本技能目录下执行。Windows 用 py -3.14，其它环境用 python3。
py -3.14 cli.py --commands      # 命令一览（与 MCP 工具一一对应）
py -3.14 cli.py status          # 开工第一步：库/站点/引擎/本地知识库是否就绪
py -3.14 scripts/smoke.py       # 装完自检：全链路跑一遍（--no-pdf 可跳过 PDF）
```

`status` 的五块要看清：
- `engines.pptx/docx/pdf`：false 说明缺 python-pptx / python-docx / PDF 引擎，
  成品会回落到 md/html，先 `pip install -r requirements.txt`；
- `pack`：`knowledge_files_missing` / `sites_config_missing` / `ready`——
  首次使用先看这里，缺包按 `knowledge/README.md` 导入，不导入也能用但功能有限；
- `library`：`items`、`with_fulltext`、`images`、`videos`、`date_suspect`（这批要人工看）；
- `local_kb`：四个后端各自的 `configured` 状态——**未配置不是失败**；
- `tencent_meet`：没配凭证时走 `minutes` 的手工录入路径，照样能出纪要。

数据目录：环境变量 `DANGJIAN_DATA_DIR` 优先，默认落在本技能 `data/`。
素材条目在 `data/library/items/`，成品在 `data/outputs/`，离线 RAG 索引在 `data/rag/`。

离线问答（断网环境用本机模型）单独查：`py -3.14 cli.py rag --action status`，
四个模块的状态分开报，见下文「离线问答：本地大模型 RAG」。

## 领域数据包

技能包本身不含站点注册表和内置知识，首次使用需要导入领域数据包
（见 `knowledge/README.md`）。未导入时引擎可用，但：
- 采集不可用（无站点注册表）；
- 日历无内置节点；
- 规范表述检查不启用；
- 大纲无内置知识包兜底，`gaps` 如实写"查不到"。

数据包由技能源码或管理员分发，不在技能市场上传。

## 主流程：从主题到课件

```bash
# 1. 采料（先看库里有没有）
py -3.14 cli.py search --query <主题词> --limit 8
py -3.14 cli.py collect --topic <主题词> --max-articles 20 --download-images 1
py -3.14 cli.py collect --url "<文章 URL>"   # 用户给了链接

# 2.（可选）把本地知识库的料并进同一个库
py -3.14 cli.py kb --action status
py -3.14 cli.py kb --action ingest --query <主题词>

# 3. 出大纲（带证据、可人工改）
py -3.14 cli.py outline --topic <主题词> --audience <受众> --duration-min 45 --save 1
py -3.14 cli.py outline-load --outline-id <id>          # 读回来看
#   ↑ 这一步之后必须人工核对：gaps / coverage.empty_sections / word_budget.fits / verify 标记
#   ↑ 返回里 from_pack>0 表示库里没有对口素材、正文依据的是内置知识包（引注没有链接）

# 4. 页面规划，验图文并茂
py -3.14 cli.py plan --outline-id <id>

# 5. 出成品
py -3.14 cli.py render --outline-id <id> --formats pptx,docx,pdf,html --name <文件名>
```

`render` 的 `ok` 只看有没有真产出文件；某个格式失败列在 `errors`，其余成品仍然可用
（PDF 档位问题最常见，见 `references/deck-and-materials.md`）。

## 其它四类产物

```bash
py -3.14 cli.py note     --topic <主题词> --learner 张三 --org <组织> --fmt md
py -3.14 cli.py minutes  --meeting-id <腾讯会议 id> --fmt docx
py -3.14 cli.py minutes  --subject <会议主题> --date 2026-10-09 --transcript-file 转写.txt
py -3.14 cli.py calendar --year 2026 --months 7,10 --org <组织> --fmt both
py -3.14 cli.py essay    --topic <主题词> --kind <文体> --length 1800 --author 张三
py -3.14 cli.py terms    --text 草稿全文 --fix 1          # 单独检查一段稿子
py -3.14 cli.py bibliography --outline-id <id>            # 出处清单
```

字段含义、哪些必须人工填，见 `references/writing-meeting-calendar.md`。

## 用 MCP 而不是命令行

`mcp_server.py` 把同样的命令一一暴露成工具（stdio，一行一个 JSON-RPC 帧）。
配置示例与返回契约见 `references/mcp-tools.md`。三条使用要点：

- 工具里参数名用 `site_ids`，命令行里是 `--site-ids`，其余一致；写错参数名会得到
  `ok:false` + 可接受键列表，而不是静默忽略。
- 结果很大时用 `out`：把完整结果写到服务器本机路径，返回值只有 `{written, bytes, ok}` 摘要。
  CLI 侧默认把长列表截到 20 条、长字符串截到 300 字并留 `…(共N字)` 痕迹，
  `--out` 落盘的一定是全量（`--raw` 只影响 stdout）。
- `ok:true` ≠ 内容合格：`terms` 看 `clean`，未配置服务看 `configured`，待办看 `gaps`。

## 内置知识包能查什么

导入领域数据包后（`knowledge/*.json`），用 `cli.py knowledge --kind <kind>` 查：
时间线、届次会议、规范表述、精神谱系、党内法规、组织建设、日历节点。
写材料前先拿它核对年份、届次、全称简称，再拿 `get --id` 核对引文是否真出自那篇原文。

## 离线问答：本地大模型 RAG

断网环境（保密网、内网、演示现场）里，用本机模型把素材库和内置知识包变成可问答、
可引用的知识库。**全程只连 `127.0.0.1`，材料不出这台机器。**

```bash
py -3.14 cli.py rag --action status    # 四个模块各自的就绪情况
py -3.14 cli.py rag --action build     # 建索引：解析 → 分块 → 向量 → 落盘
py -3.14 cli.py rag --action ask --query "党纪学习教育怎么开展"
py -3.14 cli.py rag --action search --query "党纪学习教育" --limit 5
```

### 四个模块的边界

| 模块 | 做什么 | 不做 | 输入 → 输出 |
|---|---|---|---|
| **M1 文档解析** | 素材库条目与内置知识包条目切成带出处的段落 | 不联网、不改写、不做 OCR | 素材 + 知识包 → `[{id, text, title, cite}]` |
| **M2 知识库构建** | 分块 → 批量向量化 → 落盘 `data/rag/` | 不检索、不生成 | 段落 → `index.json` / `chunks.jsonl` / `vectors.json` |
| **M3 语义检索** | BM25 词法路 + 向量路 → RRF 融合 → 阈值过滤 | 不生成、不改写 | 问题 + 索引 → Top-5 段落（带出处） |
| **M4 问答生成** | 拼上下文 → 调本地模型 → 校验引注 → 后处理 | 不用模型知识补事实 | 段落 + 问题 → 带 `[编号]` 的正文 + 出处四要素 |

### 三条不可让的底线

1. **检索不到就说找不到。** `rag --action ask` 返回 `answered=false` 和 `gaps`，
   不给正文。模型的知识不是证据。
2. **没有出处的句子不进正文。** 模型输出逐行校验，没带合法 `[编号]` 的行整行丢掉
   （只放行 Markdown 标题）。一行都不剩就退回原文直出，不收模型的产出。
3. **出处四要素齐全。** 标题｜出处｜日期｜URL，缺项留空不编；内置知识包条目写
   「(无链接，需回查原文)」。

### 降级是常态，不是故障

| 情况 | 行为 |
|---|---|
| 没起本地模型 | `build` 照常成功（纯词法索引），`ask` 退回原文直出 |
| 模型连不上/超时 | 返回 `llm="unavailable"` + 原因，材料照样能用 |
| 模型输出没引注 | 返回 `llm="rejected"`，已退回原文直出 |
| 索引没建 | `status` 报 `missing`，提示先跑 `build` |

> 退回原文不是失败态——「给原文」本身就是材料工作需要的形态，很多场合比模型改写过的段落更可靠。

### 本地服务配置（只走环境变量）

```bash
DANGJIAN_LLM=1
DANGJIAN_LLM_BASE_URL=http://127.0.0.1:11434/v1   # 只能是本机，写公网地址直接拒绝
DANGJIAN_LLM_MODEL=qwen2.5:7b-instruct
DANGJIAN_LLM_EMBED_MODEL=bge-small-zh-v1.5
DANGJIAN_LLM_TIMEOUT=120
```

支持 Ollama / llama.cpp / vLLM / LM Studio，统一按 OpenAI 兼容接口调用。
断网前先把权重拉好（`ollama pull`）；运行时不会去网上拉任何东西。

接口规范、索引方案、优化目标与排障表见
`references/offline-local-llm.md` 与 `references/offline-rag.md`。

## 排障

| 现象 | 处理 |
|---|---|
| `engines.pptx: false` | `pip install python-pptx python-docx Pillow pywin32` |
| PDF 出不来 | `status` 看 PDF 档位：LibreOffice → Office COM（Word/PPT）→ 无头浏览器打印；都没有则按返回里的手动打印提示走 |
| `pack.ready: false` | 按 `knowledge/README.md` 导入领域数据包 |
| 抓回 0 篇 | 站点结构会变：`sites --verify 1` 定位哪个站不通，再按 `references/collection-and-sources.md` 的选择器说明修 `config/sites.json` |
| 课件正文全是"未找到原文" | 素材库为空。`outline` 的 `from_pack` 告诉你知识包顶上了一条没有；`collect --topic` 采料后重出大纲 |
| pptx 报 `missing_images` / 图不见了 | 配图文件被清或换了机器：`maintain --action repair-images --dry_run 1` 看坏引，再去掉 `--dry_run` 按原 URL 重下 |
| 中文乱码 | 站点编码以 meta 为准（人民网 GB2312），确认没被强行按 UTF-8 解 |
| 大纲 `word_budget.fits:false` | 素材不够或时长要求太高；加素材或降时长，**不要**靠改写注水 |
| 术语检查拦截 | 按 `terms --fix 1` 的建议改，改完再渲染；拿不准回查原文，别自拟语序 |
| 结果被截断 | 用 `--out 路径` 或 MCP 的 `out` 取全量 |
| `rag` 说连不上本地模型 | 服务没起：`ollama serve`；或 `DANGJIAN_LLM=0` 关掉这条链路 |
| `rag` 报 `HTTP 404` | `DANGJIAN_LLM_BASE_URL` 少了 `/v1` |
| `rag` 说 `model not found` | 用 `ollama list` 的名字原样填（含 tag） |
| `rag` 检索结果为空 | 素材库是空的：先 `collect` 采料，或导入领域数据包 |
| `rag` 答案里出处对不上 | 素材库改过没重建索引：重跑 `rag --action build` |
| `rag` 的 `with_vectors` 是 false | 没起模型服务（或没装嵌入模型）；重建后仍 false 就是嵌入模型没就位 |

## 参考文档（按需读，别一次性全Load）

- `references/collection-and-sources.md` — 站点的可用方式、栏目、反爬与编码坑、入库去重
- `references/content-standards.md` — 反编造、引注四要素、terms 闸、图文并茂验收、人工核对清单
- `references/deck-and-materials.md` — 大纲蓝图、页面类型、plan/render 字段、PDF 三级回落、视频规则
- `references/local-knowledge-bases.md` — ima/Dify/Obsidian/目录 的配置、能力边界、ingest
- `references/offline-local-llm.md` — 本地大模型调用方式与接口规范、环境变量、降级状态
- `references/offline-rag.md` — 离线 RAG 四模块契约、索引方案、优化目标、离线排障
- `references/writing-meeting-calendar.md` — 笔记/纪要/日历/文章的字段与必须人工填的部分
- `references/mcp-tools.md` — 工具×命令对照、返回契约、服务配置

## 改代码时

测试是离线、零网络的（不碰真实站点、不带真凭证），**测试不随技能包发布**：

```bash
py -3.14 -m pytest tests/ -q                 # 全离线；PDF 用例默认跳过
DANGJIAN_TEST_PDF=1 py -3.14 -m pytest tests/ -q   # 连 PDF 引擎一起验（慢，起 Office/浏览器）
```

- `tests/test_cli_mcp.py` 末尾的**子进程 stdio 测试**不是可选项：只测进程内 `handle_request`
  测不出"协议帧根本发不出去"这一类致命 bug。改 `mcp_server.py` 必须保留这类用例。
- 命令、参数、用途三张表（`cli.COMMANDS` / `mcp_server.PARAMS` / `USAGE`）要一起加，
  测试会扫源码抓漏。

改完要打包，打包必须连带验收解压副本：

```bash
py -3.14 clean.py                                  # 清缓存与跑出来的目录（不动素材库）
py -3.14 build_package.py --clean --quiet --test   # zip 落到上级目录，并在副本里 compileall+status+smoke
```

- 源码树必须零二进制：`.pyc` / `__pycache__` / `.db` 会让技能上传通道直接拒收，
  `build_package.py` 打包前先断言干净，打包后再复查 zip 清单有没有夹带。
- `data/` 不在白名单：素材库是各人自己抓的料，不进包。
- 领域数据（knowledge/*.json + config/sites.json）由 `build_package.py` 另出
  `*-data-*.zip` sidecar 数据包，不在技能包内——内容审核会打回含敏感词的 zip。
- 包只允许两级目录（根 / 一级子目录 / 文件），`collect()` 会拦下三层路径。
- `--test` 是在**临时解压副本**里跑的，不是源码目录。只测源码目录测不出"包漏文件"
  和"导入路径依赖源树布局"这类 bug，别跳过。
- 白名单和 import 必须对得上：`tests/test_cli_mcp.py` 末尾的打包用例扫每个进包的 `.py`，
  引用了未进包的本目录脚本就红。SKILL.md 里写了要跑的命令，包里就得有那个脚本。
- `scripts/smoke.py` 里"图文并茂"在素材库为空时是有说明的跳过（`skipped`），
  不是通过；`图链路` 那一步不依赖素材库，装了 Pillow 就必须真画出 PNG。