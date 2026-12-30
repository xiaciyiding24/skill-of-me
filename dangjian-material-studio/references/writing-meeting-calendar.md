# 学习笔记 · 会议纪要 · 党建日历 · 党建文章

四类"文字活"的共同点：机器只做**整理与核对**，凡是代表本人立场、需要组织确认、
或算不准的日期，一律留白并写进 `gaps`。

## 学习笔记 note

```
cli.py note --topic 理论学习 --learner 张三 --org 机关第一党支部 --fmt md
cli.py note --topic ... --text "<自己粘的原文>"      # 不依赖素材库
```
返回 `{ok, title, stats{excerpts,concepts,gaps}, gaps, id, rendered?}`。

- `excerpts`：逐条原文摘录 + 出处/日期/URL；
- `concepts`：从知识包挑的关键概念（精神谱系 formulation / 党内法规 note+类别+日期 / 规范术语），
  带 `verify` 标记的会在 gaps 里提示回查；
- **学习体会不代写**。`reflections` 为空时会给 `prompts`（写作提示），必须本人填。
  这条不是谦虚——代写的体会与本人岗位无关，是这类材料最常见的空话来源。
- `actions`（下一步打算）同样要人填，为空会进 gaps。

## 会议纪要 minutes

```
cli.py meetings --days 7                          # 先列会议（需环境变量）
cli.py minutes --meeting-id <id> --fmt docx       # 从腾讯会议取
cli.py minutes --subject 支部委员会 --date 2026-10-09 --transcript-file 转写.txt
```

三种取数模式，结果里的 `mode` 必须如实写：`api`（配了凭证，系统同步）/ `record`（人工登记会议信息）/
`paste`（粘贴转写）。**"从腾讯会议自动同步"和"人工登记"是两件事**，混着说等于让人以为纪要被系统核对过。

- 需要的环境变量（只从环境读，不落盘不回显）：`TENCENT_MEETING_SECRET_ID`、`SECRET_KEY`、
  `USER_ID`（必需），`APP_ID`、`SDK_ID`、`BASE_URL`（可选）。
- 没配凭证不算失败：`meetings` 返回 `{ok:true, configured:false}` + 手工录入提示。
- 边界：开放接口给的是**录制文件下载地址**，不是转写文本。要转写必须在客户端开智能纪要，
  或下载音频自行转写后再 `--transcript` 进来。本模块不解析根本不存在的转写字段。
- `decisions` / `actions` 是关键词抽取的**候选**，`needs_confirmation` 会提醒逐条确认后才能下发。

## 党建日历 calendar

```
cli.py calendar --year 2026 --months 7,10 --org 机关第一党支部 --fmt both
```
返回 `{ok, year, months, entries[], focus, stats, gaps, needs_confirmation, lunar_pending, verify_flagged, id}`。

- 条目 = 固定节点（国庆、建党节…）+ 周年（按事件年计算，`anniversary_basis` 展示算式）+
  农历节日 + 组织生活（`san_hui_yi_ke`、主题党日、党课）+ 库存素材关联（`materials`）。
- **农历日期不自行推算**：`lunar_pending` 里列出的必须人工核对，别把猜的日期写进通知。
- `--fmt both` 同时出 Markdown 和 `.ics`（RFC 5545，行宽 75 字节折行，可直接导入日历客户端）。
- `--plans` 传入支部年度计划，会把 duty 项挂到对应月份；`--with-materials` 给节点配素材卡片。

## 党建文章 essay

```
cli.py essay --topic 理论学习 --kind 党课讲稿 --audience 机关全体党员 --length 1800 --author 张三
```
`kind` 可选：党课讲稿 / 宣讲提纲 / 评论员文章 / 学习体会 / 工作通讯 / 主题党日方案。

- 产出是**带引注的骨架**：每节有 `prompts` 与 `target_words`，正文位置由摘录句和 `facts` 表填，
  `facts` 每条都带 `source` 或 `url`（精神谱系表述、党代会、党内法规、党史事件、日历节点、素材原文）。
- 渲染前过 `terms` 闸（error 级问题直接拒绝出成品）。
- 未确认的事实进 `gaps`；`bibliography` 出 GB/T 式出处清单。

## 查知识（不产文件，用于核对）

`knowledge --kind` 可选：`timeline` / `timeline_search` / `congress` / `regulation` / `spirit` /
`organisation` / `periods` / `campaigns` / `month_plan` / `anniversary` / `video_rules` / `nodes` /
`san_hui_yi_ke` / `check_verify`。写材料时拿它核对年份、届次、表述，比凭印象敲键盘安全。
