# 课件与成品：大纲 → 页面规划 → 渲染

## 三步流水线

```
cli.py outline --topic 理论学习 --audience 机关全体党员 --duration-min 45 --save 1
cli.py plan    --outline-id <上一步的 id>
cli.py render  --outline-id <id> --formats pptx,docx,pdf,html --name 党课
```

也可以一步到位：`render --topic 理论学习 --formats pptx,docx`（内部现场生成大纲）。
**改内容要走大纲**：`outline` 落盘的是 JSON，人工核对/改写后再 `render`，不要直接改产物。

## outline 返回

`{ok, topic, blueprint, sections[], stats, coverage, word_budget, references, videos, gaps, id, path, next}`

- `sections[i]`：`{no, title, bullets[], figure, image}`。`bullets` 是原文摘录句。
- `stats`：`evidence_items / sections / bullets / with_image / figures / figures_available / pack_items`。
- `coverage`：`empty_sections`、`evidence_without_date`、`total_evidence`、`ok`——空节必须补素材或删掉。
- `word_budget`：`chars / est_slides / est_minutes / fits`。`fits:false` 说明按当前素材撑不起
  要求的时长，要么加素材要么减时长，别靠注水。
- `next`：下一步命令提示（含 outline_id）。

## 素材库为空时：知识包兜底

库里一篇都对不上主题时，`outline` 会退到内置知识包取依据（`--use-pack 0` 可关）：

- 依据条目 id 形如 `pack:timeline:1942-延安整风运动`，`evidence_from_pack` 列出用了哪几条，
  `stats.pack_items` 给数量；要点仍是知识包原话，`references` 里出处写"内置知识包·××"、
  **URL 一律留空**（没有链接就留空，不许编）。
- 每一类知识包单独收口：主题能整条命中条目名（"长征精神"）时只列那一条，
  避免"精神"两个字把 30 条精神全拖进课件；知识包里写给使用人的提醒
  （"引用时必须写明年份"）不会变成讲课内容。
- 用了兜底就一定有一条 `gaps`：说明依据是知识包、没有原文链接、正式授课前要 `collect` 补采或自行回查。
- 覆盖度按主题差别很大：大事录/精神谱系/党代会/组织生活规程较厚，
  纪律类主题库里往往只有一两条，这时课件正文会短，属于素材不足而不是引擎坏了。

## 大纲蓝图（按主题自动选，可 `--blueprint` 指定）

| blueprint | 触发词 | 四节骨架 |
|---|---|---|
| history | 党史/历程/纪念/周年/长征/抗战/建党/改革开放 | 历史背景 → 重大事件与节点 → 精神内涵 → 现实启示 |
| discipline | 党纪/纪律/廉政/反腐/作风/规矩/监督/从严治 | 为什么要抓 → 学什么 → 怎么学 → 落到行动上 |
| policy | 政策/规划/条例/意见/通知/办法/决定/纲要/十五五 | 出台背景 → 主要内容 → 重点条款解读 → 落实举措 |
| theory | 思想/理论/精神/党课/学习/阐释/论述/新质生产力 | 时代背景 → 核心要义 → 理论贡献 → 实践要求 |
| general | 兜底 | 背景与意义 → 主要内容 → 重点把握 → 落实要求 |

`--extra-sections` 追加自定义节；`--local-quota` 控制本地知识库素材在证据里的配额。

## plan 返回（图文并茂就在这里验）

`{ok, outline_id, slides(统计), figures{rendered,paths,skipped}, kinds[]}`

页面类型 `by_kind`：`title / toc / section / bullets / quote / figure / video / note / refs / closing`。
验收看四个数：`with_image`、`with_figure`、`with_source_image`、`video_cards`，
以及 `figure_skipped` 不为 0 时 `figures.skipped` 里的原因。

## render 返回

按格式给路径：`pptx{path,slides,missing_images,engine,size_kb}`、`docx{path,engine,size_kb,sections,bullets,images}`、
`html{path,dir,assets[]}`、`pdf{ok,path,engine,size_kb,pages}`、`md{path,markdown_chars}`，
外加 `deck_stats`（统计，不算成品）。

- `ok` 只回答"有没有真的产出文件"。某个格式失败列在 `errors`，已生成的仍可使用（`hint` 会说明）。
- 全部失败时才有顶层 `error`。
- HTML 课件资源走相对路径 `assets/`，整个目录拷走还能离线打开；视频是 `class="vcard"` 卡片 + 可点链接。

## PDF 引擎三级回落

`status` 里 `engines.pdf` 会列出本机可用档位，`pdf_build` 按优先级尝试：

1. **LibreOffice** headless（若装了）；
2. **Office COM**（pywin32 + 本机 Word/PowerPoint，engine 报 `word_com`/`powerpoint_com`）；
3. **无头浏览器**（Edge/Chrome `--print-to-pdf`，用于 HTML 课件，版式与浏览器一致）；
4. 都没有 → 不报错糊弄，返回 `ok:false` 并给出手动打印指引。

`--prefer pptx` 决定 PDF 从哪个源转换。PDF 测试默认跳过，显式 `DANGJIAN_TEST_PDF=1` 才跑
（要起 Office/浏览器进程，慢）。

## 视频链接

```
cli.py videos --topic 榜样 --limit 6 --md 1     # 实时抓 + 出课件用清单
cli.py outline ... --with-videos 1 --verify-videos 1
```
- 链接一律从 `knowledge/videos.json` 登记的**栏目页实时抓取**，绝不写死、绝不按标题猜 URL。
- `reachable` / `http_status` 是回访确认结果；确认失败的条目要剔除或标注，不能留在成品里。
- 课件中的视频页含 `column`（来源专栏）、`published`、`cover`，讲稿备注里保留原链。
