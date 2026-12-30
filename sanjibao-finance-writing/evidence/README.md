# 证据档案怎么读

本目录只放**可复核、可公开**的聚合统计与逐篇元数据/数值；不重分发 305 篇受版权保护的全文。

- `article_index.csv`：305 行，一篇一行。`id` 可回查样本编号（如 `ep:16`）；含媒体、日期、粗分类、传播信号标记、标题、原文 URL 及量化指标；不含正文。
- `style_baselines.json`：三报及按类型的聚合统计（样本量、中位/四分位、标题形式计数、正文关键词密度）。
- `../scripts/build_evidence.mjs`：用工作区 `corpus.json` 同时重建上面两个文件。corpus 不随本 skill 分发（含全文，避免再分发版权内容），复算者须自备同批语料。
- `README.md`：这张证据怎么来的、哪些数字不能用。

注意：`signal` 不是阅读量；`high_signal_candidate` 只是按月规则排序靠前的候选。标题和 URL 指向当时抓取的三报官网页面，页面可能更新或删改。

复算方法：以 `references/07_样本与统计方法.md` 和 `scripts/build_evidence.mjs` 的定义为准；从文章 URL 重新取正文后还须按相同的清理规则得到 `bodyClean`。只拿这份索引可直接核对各报样本量、标题符号/数字/小标题信号计数及既有逐篇指标的中位数，但不能在无正文情况下独立重算正文汉字或句长。

**口径注意**：逐篇 `cjk_chars`、句段、小标题信号等均由 `bodyClean` 重算，与 `style_baselines.json` 一致；不要拿上游抓取对象里较早的 `cjkChars`、`questionMarks` 等字段替代它。标题问号/叹号/数字列是「是否含」的 0/1；篇数按列求和。

重建命令（在 skill 根目录）：`node scripts/build_evidence.mjs <corpus.json> evidence`。本次已用它回算，三报样本量 114/74/117，逐篇 305 行；聚合基线复算一致。

生成时间：2026-12-23。样本：305 篇。
