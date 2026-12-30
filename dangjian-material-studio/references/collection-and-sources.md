# 素材采集与入库

## 站点清单（config/sites.json，实测核对日期见文件 `_verified`）

| site_id | host | 级别 | 可用方式 | 注意点 |
|---|---|---|---|---|
| cpc_people | cpc.people.com.cn | primary | 栏目 | WAF 为 wswaf/RMW-WEB，实测未拦截；**无分页**（index_1.html 404，?page=2 内容不变） |
| dangjian_people | dangjian.people.com.cn | primary | 栏目 | GB2312，编码以 meta 为准，硬按 UTF-8 解会乱码 |
| dangshi_people | dangshi.people.com.cn | primary | 栏目 | 回忆录、专题资料主力源 |
| news_cn | www.news.cn | primary | 栏目 | — |
| govcn_policy | www.gov.cn | primary | 搜索+栏目 | 必须带 Referer；2.6 万字长文用 lxml 会被截断，本项目用 html.parser |
| qstheory | www.qstheory.cn | primary | 搜索+栏目 | 理论文章 |
| onethreesevenone | www.12371.cn | primary | 搜索+栏目+视频 | 栏目最全（法规库、工作动态、先进典型…）；搜索参数必须是 `q=`，用 `keyword=` 返回 JS 壳 |
| ccdi | www.ccdi.gov.cn | secondary | 仅栏目 | 搜索 `/was5/web/search` 是 TRS-WAS5 JS 挑战，**不可用** |
| dswxyjy | www.dswxyjy.org.cn | secondary | 仅栏目 | 权威口径源，无搜索 API |
| gmw_theory | theory.gmw.cn | secondary | 栏目 | — |
| mil81 | www.81.cn | secondary | 栏目 | `search.81.cn` DNS 不可解析 |
| dangjian_cn | www.dangjian.cn | metadata_only | 元数据 | 详情页在 200 与 404（"您访问的页面已过期"）之间抖动；标题/摘要/来源/日期齐全，可做素材卡片，**不要当成正文** |
| xuexi_cn | www.xuexi.cn | skip | — | 纯 SPA，页面 29KB 可见文本 4 字，无公开 API；猜的文章 URL 一律 302 到 notFound |

## 抓取动作

```
cli.py sites --verify 1                    # 先确认站点连通
cli.py collect --topic 理论学习             # 按主题在可搜索站点检索并入库
cli.py collect --url <单篇链接>             # 抓单篇（用户贴链接时走这条）
cli.py collect --site-ids onethreesevenone --per-site 8
cli.py search --query <关键词> --web 1      # 库里检索 + 同时搜站点
```

- 默认节奏来自 `collect_defaults`：`limit_per_channel=12`、`max_articles=30`、`download_images=true`、`dedupe=true`。
- 每站有独立 `pace_seconds`，调度器串行按站节流；**不要**为了快把它改成并发打同一个域名。
- 图片只落 `image_hosts_allow` 里的域名；站外图床一律不下载，课件里保留原链。

## 入库与查重

- 指纹 `sha1(title + content[:400])[:12]`，同指纹跳过并回报 `skipped` 原因；正文只有导航（`内容仅…`）的也跳过。
- 日期解析不出来的条目标 `date_suspect`，`status` 会汇总数量——这批要人工看一眼，别直接进材料。
- 正文与元数据分文件存：`data/library/items/<id>.json` 是正文，索引在 `library/meta.json`；
  `maintain --action rebuild-index` 重建索引，`repair-dates` / `repair-bodies` 修历史数据。
- 配图是"条目里的路径 + 磁盘上的文件"两件事：清了 `data/images` 或换了机器，
  条目仍说自己有图，出课件时才报缺图。先 `maintain --action repair-images --dry_run 1`
  看坏引数量，再去掉 `--dry_run` 按原 URL 重下；取不回来的图不再进课件，改用数据图补版面。

## 找不到料时的顺序（不要跳过）

1. `search` 换关键词（短词、同义词、去掉"关于/学习/贯彻"这类虚词）；
2. `collect --topic` 现搜现入库；
3. `kb` 查本地知识库（见 local-knowledge-bases.md）；
4. 让用户贴原文链接 `collect --url`；
5. 素材库为空时 `outline` 自动退到内置知识包当依据（`stats.pack_items`>0，
   `evidence_from_pack` 列出用了哪几条，gaps 里注明"依据知识包、没有原文链接、需回查"）——
   这是让新装的机器也能出可用课件的兜底，不是正常状态；
6. 都没有 → 在产物里留 `gaps` 说明缺什么，**不要**用模型记忆补内容。
