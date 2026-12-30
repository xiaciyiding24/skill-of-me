# 内容底线：反编造、引注、规范表述、图文并茂

这四条是这个技能的硬约束，任何一条不满足就不能对外交付。

## 1. 数字、引文、日期只能来自查证结果

- 生成物里的每一条要点都是**原文摘录**（extractive），不是改写。要改写必须由使用者署名。
- 来源只有两个：素材库里已入库的文章、`knowledge/*.json` 内置知识包。两者都给不出来的，
  进 `gaps` 让使用者补采，绝不由模型补。
- 主题相关度闸门：`outline` 会自动剔除与主题最长公共片段太短的素材（历史上出现过
  "就业优先规划"被当成"理论学习"的命中）。被剔除的条目在 `coverage` / `gaps` 里可见。
- 素材条目带 `verify: true` 的（知识包里标了需要回查的），引用前必须回查原文。

## 2. 引注四要素

`references` 里每一行是 `标题｜出处｜日期｜URL`，缺任一项都要如实留空，不能编一个日期。
- `bibliography --outline-id <id>` 从大纲回收出处清单。
- `get --id <素材id>` 取正文，用于逐句核对材料里的引文是否真的出自这篇。

## 3. 规范表述检查（terms）

```
cli.py terms --text 草稿全文            # 只检查
cli.py terms --text ... --fix 1         # 给出改好的文本
```
返回 `{ok, clean, check:{issues, errors, warnings, errors_count, warnings_count, clean}}`。

- `ok` 表示检查跑完了；`clean` 才表示文本没问题。两者含义不同，别把 `ok:true` 当"可以发"。
- 检查项来自 `knowledge/terms.json`：`canonical`（20 条固定表述，带 `order_locked` 和 `wrong`
  反例，如"四个意识"的语序不可调换、不可简称）、`style_rules`（13 条，`bad` 正则 → `good` 写法，
  带 error/warning 级别，例如领导人职务称谓）、`title_conventions`（规范全称与简称）、
  `forbidden_in_output`（6 条禁用语）。
- **渲染前有一道闸**：生成 PPT/Word/PDF 时内部会跑 `check_or_raise`，有 error 级问题直接拒绝出成品。
  这是有意的——被拦下时先改文本，不要绕过。语序类错误（如"核心意识、政治意识…"）必须按
  官方顺序改回；拿不准就回查原文，不要自己臆造顺序。

## 4. 图文并茂（PPT/Word/HTML 的验收项）

`plan` 返回的 `slides` 统计里必须同时满足：

| 字段 | 要求 |
|---|---|
| `with_image` | > 0，页面里有图（抓来的原文配图或生成的数据图） |
| `with_figure` | > 0，至少一张由数据生成的图（柱状/时间轴/对比） |
| `with_source_image` | 尽量 > 0，来自素材原文的真实配图 |
| `figure_skipped` | 越少越好；不为 0 时 `figures.skipped` 会说明原因（缺 Pillow / 无数据） |
| `video_cards` | 需要视频时 > 0，科普视频做成卡片而不是纯文本链接 |

- `render` 返回的 `deck_stats` 是统计不是文件，`ok` 只看有没有真的产出成品文件。
- PPTX 结果里 `missing_images` 必须为空列表；DOCX 结果里 `images` 不能为 0。
- 图是零依赖生成的（Pillow 数据图 + 抓来的原文图）；**不接**任何外部配图/生图 API，
  党建材料用网图或生成图当"史料照片"是事故源。

## 5. 交付前的人工核对清单

产物 JSON 里这些字段不是装饰，每一条都要有人签字级确认：
- `gaps`：机器做不到的部分（学习体会、未确认的决议、缺少的原文）。
- `needs_confirmation`：关键词自动抽取的决议/行动项，下发前逐条核对。
- `lunar_pending`：农历节日（春节、中秋…）日期未换算，必须人工填。
- `verify_flagged`：带 verify 标记的条目清单。
- `mode`：会议纪要的取数方式（api/record/paste）——"系统同步"和"人工登记"必须写清。
