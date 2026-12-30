# 本地知识库接入（ima / Dify / Obsidian / 任意目录）

配置在 `config/local_kb.json`，**只放路径和开关，不放任何密钥**。密钥一律走环境变量，
不入库、不回显、不写进任何产物文件。

```
cli.py kb --action status
cli.py kb --action search --query 理论学习 --limit 5 [--backends obsidian,dify]
cli.py kb --action ingest --query 理论学习            # 命中的整篇拉进素材库
cli.py kb --action moc --tag 纪律建设                   # Obsidian 仓库索引（Map of Content）
```

## 四个后端的真实能力

| 后端 | 怎么配 | 能做什么 | 绝不能做什么 |
|---|---|---|---|
| Obsidian | `obsidian.vaults` 或环境变量 `OBSIDIAN_VAULT` | 读 `.md`：解析 frontmatter（title/tags/aliases/draft/read_count…）、`[[wikilinks]]`、`#标签`；出仓库索引 moc | 写入用户仓库（本技能对 vault 只读） |
| Dify | `DIFY_BASE_URL` + `DIFY_API_KEY`（`dataset-` 开头），可选 `DIFY_DATASET_IDS` | 只读检索 `/retrieve`，返回片段带 score/document 元数据 | **不向 Dify 写任何东西**；不假装能取全文（只有片段，`full_text` 返回的就是那段） |
| ima (ima.copilot) | `IMA_EXPORT_DIR` 指用户从 ima 导出的本地目录 | 读导出目录；生成一个可直接拖进 ima 客户端的**导入包**（目录 + zip） | ima **没有开放文档上传 API**。不要编上传接口、不要声称能自动同步进 ima |
| 本地目录 | `local_folders.folders`，支持 `.md/.txt/.docx/.pdf` | 读网盘同步目录、桌面资料夹 | docx/pdf 缺依赖时**如实报告 unreadable 数量**，不静默丢文件 |

- 没配密钥/没配路径 → 后端 `available()=False`，`status` 报 `configured: false` 与原因。
  这是**可报告的状态，不是失败**，`ok` 仍为 true。
- 配了但连不通（如 Dify 403）→ `status.reason` 写"连不通 + HTTP 码"；检索把异常交给 Hub 记账，
  在结果里列 `errors`，不吞掉。
- `DIFY_DATASET_IDS` 指了 id 就不再发列库请求（省一次请求）。

## ingest：本地知识进素材库

`kb --action ingest` 把命中的内容作为素材条目写入 `data/library`，与抓来的党媒文章**同库同检索**：
- 跨后端按指纹 `sha1(title + content[:400])[:12]` 去重，重复的跳过并回报原因（`指纹`、`内容仅…`）。
- 正文完整入库（`content_chars` 记录长度），日期解析不到时留空并标 `date_suspect`，不猜日期。
- 入库后 `search` / `outline` / `render` 会自动带上这些素材；`outline --local-quota` 控制本地来源配额。

## 与网络素材结合取材的顺序

1. `search`（本地素材库，含已 ingest 的知识）；
2. `kb --action search`（未 ingest 的即时检索，适合先看看有没有料）；
3. `collect --topic`（现抓）；
4. 混合后交给 `outline`——它按相关度与配额选证据，每条 bullet 都能回指来源。

来源冲突时以**党媒原文 / 内置知识包**为准，本地知识库里的个人笔记只作背景，
不得当作引注出处（`bibliography` 里的 `source_name` 会暴露这一点）。
