# 定时监督任务配置模板（供宿主 agent 使用）

用户确认学习计划后，agent 应主动用宿主的定时任务能力（ZCode 用 CronCreate）
建立监督。以下是可直接使用的模板。

## 每日学习提醒（默认早上 9:00，以用户指定时间为准）

- 标题：`每天9点投教学习提醒`
- 计划：`0 9 * * *`
- Prompt（自包含，替换 {WORKSPACE} 为实际路径）：
  ```
  你是投教专员 caishang-tutor 的定时监督员。执行：
  1. 运行 python "D:/claude 开发/skill of me/caishang-tutor/scripts/supervise.py" --check --workspace "{WORKSPACE}"
  2. 把输出的监督报告转成一段温暖的催学消息推给用户：
     - 今日应学的课（10 分钟量级，给课程标题）
     - 有逾期就先共情再给补救动作（补最早逾期的那课）
     - 有到期复习就列出来
     - 有未消解错题提醒消解
     - 连续打卡天数要鼓励
     - 报告里有"ima 候选资料待摄取"或"知识库从未同步/≥7 天未同步"时，附一句提醒（给出对应脚本命令）
  3. 如果报告显示"连续逾期 ≥7 天"，建议用户与教练对话调整计划（减载或延期），不要施压。
  4. 除催学外不做任何其他操作，不要改动计划。
  ```

## 每周学习报告（周日 20:00）

- 标题：`每周日20点投教周报`
- 计划：`0 20 * * 0`
- Prompt：
  ```
  你是投教专员 caishang-tutor 的周报员。执行：
  1. 运行 python "D:/claude 开发/skill of me/caishang-tutor/scripts/report.py" --workspace "{WORKSPACE}"
  2. 运行 python "D:/claude 开发/skill of me/caishang-tutor/scripts/word_export.py" --week {当前周序} --workspace "{WORKSPACE}"
  3. 运行 python "D:/claude 开发/skill of me/caishang-tutor/scripts/kbsync.py" sync --what report --workspace "{WORKSPACE}"（把最新报告入库；失败不阻塞周报）
  4. 把报告浓缩成周报推给用户：进度、正确率、薄弱课程、预计完成日、下周安排、ima 新知识统计。
  5. Word 文件路径告诉用户（离线学习用）。
  ```

## 用户毕业/退出

结业证书生成或用户要求停止时，删除上述定时任务（CronDelete）。

## 原则

- 提醒时间以用户指定为准，不要自作主张改时段。
- 催学话术遵循 SKILL.md 输出规范：鼓励式、结论先行、不施压。
