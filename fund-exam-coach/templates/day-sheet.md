# 日课单 · {date}

> 科目：{subjects}　阶段：{phase}　计划用时：{minutes} 分钟　距考试：{remaining_days} 天
> 声明：本材料内容为按大纲自撰的练习与讲解（needs-verify，未与现行统编教材逐条核对）；
> 中国证券投资基金业协会不公布真题，本包题目全部是按大纲自主命题的练习材料。

## 今日任务

1. 【精读】{chapter} — {title}（{minutes} 分钟）
   学完后标记：`cli.py study {chapter}`
2. 【章末测】{quiz_chapter} — {size} 题（{minutes} 分钟）
   做题：`cli.py quiz {quiz_chapter} --size {size}`
3. 【模考】{subject} 全真卷（120 分钟）
   做题：`cli.py mock {subject}`
4. 【错题复习】今日到期 {due_count} 题
   做题：`cli.py review --due` / `cli.py review --retest`

## 配速参照

官方口径 120 分钟 / 100 题 = 72 秒/题。交卷时报得出用时请记 `cli.py submit <卷号> "1=B …" --seconds <秒>`；
自报优先于机器计时。练习卷无时限时只给参照线，不写"配速安全"。

## 今日交付

- [ ] 学习完并 `study` 标记
- [ ] 章末测已 `submit` 判分
- [ ] 错题按 1/2/4/7/15/30 天间隔排入复习
- [ ] 分值口径已带（章末测只算练手，缩卷模考不给过线结论）
