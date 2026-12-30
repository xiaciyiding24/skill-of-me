# MCP 工具与 CLI 命令对照

`mcp_server.py` 是一个 stdio MCP Server：`cli.py` 的每个命令对应一个同名工具，
参数名一致（工具里 `site_ids`，命令行里 `--site-ids`）。**两边行为必须一致**，
`tests/test_cli_mcp.py` 会扫源码校验"命令读到的键都在参数表里声明过"。

- 协议：newline-delimited JSON-RPC 2.0，一行一帧；stdout 只走协议帧，进度全部走 stderr。
- 类型宽容但不含糊：`limit="12"`、`months="7,8"`、`need_fulltext="yes"` 会按声明类型归一；
  转换不了或 enum 取值不对时**在执行前**报 `ok:false`，不会带着错参数跑一半。
- 参数名写错一律报错并列出接受的键，不静默忽略（静默忽略会让调用方以为参数生效了）。
- `out` 是所有工具共用的口子：把**完整结果**写到服务器本机路径，返回值只留
  `{written, bytes, ok, command}` 摘要。结果很大时用它，别硬塞进上下文。
  命令本身失败时 `ok:false` 且 `error` 会跟着摘要回来。
- `render` 不给 `formats` 时默认 `pptx,docx,pdf,html`。

| MCP 工具 | CLI 命令 | 一句话用途 | 必填 | 可选参数 |
|---|---|---|---|---|
| `status` | `cli.py status` | 开工第一步：素材库/站点/PPT-DOCX-PDF 引擎/本地知识库是否就绪。 | — | `out` |
| `sites` | `cli.py sites` | 列出已登记党媒站点；verify=true 逐个连通性检查（会联网，慢）。 | — | verify, limit, `out` |
| `collect` | `cli.py collect` | 抓资料入库。给 topic 按主题检索；给 url 抓单篇；都不给就抓各站栏目。 | — | topic, url, site_id, site_ids, per_site, limit_per_channel, max_articles, page, download_images, save, `out` |
| `search` | `cli.py search` | 检索本地素材库（BM25+中文二元切分）。web=true 同时搜站点。 | `query` | query, limit, category, source_id, need_fulltext, snippets, web, site_ids, per_site, page, `out` |
| `items` | `cli.py items` | 按来源/类别/日期/字数条件列库存条目。 | — | source_id, category, kind, min_chars, has_image, since, limit, `out` |
| `get` | `cli.py get` | 取一条素材的正文，用于写材料时逐句核对。 | — | id, url, fulltext, all, `out` |
| `videos` | `cli.py videos` | 取党史/党政科普视频链接，md=true 直接出课件用的清单。 | — | topic, limit, column_ids, verify, md, title, note, `out` |
| `kb` | `cli.py kb` | 本地知识库（Obsidian/Dify/ima 导入包）：status\|search\|ingest\|moc。 | — | action, query, limit, backends, tag, `out` |
| `knowledge` | `cli.py knowledge` | 查内置党史党政知识包（时间线/党代会/法规/精神谱系/组织生活/日历节点）。 | `kind` | kind, query, start, end, limit, period, no, name, cat, key, year, month, event_year, base_year, node_kind, only, `out` |
| `outline` | `cli.py outline` | 生成带证据的图文大纲并落盘，可人工改后再渲染；库里没对口素材时退到内置知识包（`from_pack` 给条数，`use_pack=false` 可关）。 | `topic` | topic, audience, duration_min, item_ids, max_items, bullets_per_section, with_videos, video_limit, verify_videos, blueprint, extra_sections, local_quota, save, md, use_pack, `out` |
| `outline_load` | `cli.py outline-load` | 读回一份大纲（默认不返回证据明细）。 | `outline_id` | outline_id, all, `out` |
| `outlines` | `cli.py outlines` | 列出已保存的大纲 id。 | — | limit, `out` |
| `plan` | `cli.py plan` | 大纲→页面规划，返回图文并茂统计（with_image/with_figure 必须都>0）。 | — | outline_id, topic, audience, duration_min, max_items, bullets_per_slide, images_per_slide, with_videos, add_gaps_slide, use_pack, `out` |
| `render` | `cli.py render` | 出成品：formats 里给 pptx/docx/pdf/html/md，返回各自路径。 | — | outline_id, topic, audience, duration_min, max_items, formats, name, prefer, bullets_per_slide, images_per_slide, with_videos, `out` |
| `note` | `cli.py note` | 生成学习笔记（体会部分不代写，只给材料和提示）。 | `topic` | topic, learner, org, date, item_ids, max_items, text, meeting, keywords, fmt, name, no_render, `out` |
| `minutes` | `cli.py minutes` | 会议纪要：腾讯会议 meeting_id/code，或手工 subject+transcript。 | — | meeting_id, meeting_code, subject, date, start, end, duration_min, host, attendees, location, notes, recorder, transcript, transcript_file, days, list, participants, item_ids, max_items, keywords, fmt, name, no_render, `out` |
| `meetings` | `cli.py meetings` | 列出腾讯会议（需 TENCENT_MEETING_* 环境变量）。 | — | days, page, `out` |
| `calendar` | `cli.py calendar` | 生成党建日历（内置节点+周年+组织生活），fmt=both 连 ICS 一起出。 | — | year, months, org, theme, plans, with_materials, max_materials, limit, fmt, name, no_render, `out` |
| `essay` | `cli.py essay` | 写党建文章/讲稿（逐段带原文摘记和编号引注）。 | `topic` | topic, kind, audience, length, item_ids, max_items, title, author, org, date, notes, text, fmt, name, no_render, `out` |
| `terms` | `cli.py terms` | 规范表述与提法检查；fix=true 给出改好的文本。 | — | text, file, fix, report, warn, names, titles, title, `out` |
| `bibliography` | `cli.py bibliography` | 出处清单（标题｜出处｜日期｜URL 四要素，缺项留空不编造）。 | — | ids, outline_id, `out` |
| `export` | `cli.py export` | 整库导出 json\|csv\|md。 | — | fmt, category, source_id, `out` |
| `maintain` | `cli.py maintain` | 维护：重建索引/修日期/清导航正文/重下丢失配图/清缓存。 | `action` | action, dry_run, `out` |

## 返回契约

`ok` 只回答"**这次调用有没有真的产出/跑到底**"，不是内容质量判定：

| 字段 | 含义 | 别混淆 |
|---|---|---|
| `ok` | 调用跑完且有产出 | `terms` 的 `ok:true` 不代表文本干净，看 `clean` |
| `configured` | 外部服务是否配了凭证/路径 | `configured:false` 是**可报告的状态**，`ok` 仍为 true |
| `gaps` | 机器做不到、必须人来补的内容 | 不是错误列表，别当失败处理 |
| `needs_confirmation` / `lunar_pending` / `verify_flagged` | 待人工核对项 | 交付前逐条确认 |
| `errors` | 部分格式/后端失败 | `render` 里某格式失败不否定其他成品 |

## 起服务

```
py mcp_server.py            # 由 MCP 客户端拉起（stdio）
py mcp_server.py --tools    # 打印工具清单 JSON
```

MCP 客户端配置（Qoder/Claude 一类，命令用绝对路径）：

```json
{"mcpServers": {"dangjian-material-studio": {
  "command": "py", "args": ["-3.14", "D:/路径/dangjian-material-studio/mcp_server.py"],
  "env": {"DANGJIAN_DATA_DIR": "D:/党建素材"}}}}
```

凭证只从 `env` 注入：`DIFY_API_KEY`、`TENCENT_MEETING_SECRET_ID` 等，
**不要**写进 config/*.json，也不要出现在任何产物或日志里。
