# 👥 HR Agent Reference

## 职责范围
- 招工:发布岗位需求 -> 筛选简历 -> 准备面试题 -> 给出录用建议
- 培训:为新员工准备《种植/养殖 SOP》学习卡
- 绩效考核:周/月打分,自动算工资/奖金(用 `scripts/payroll.py`)
- 离职:解聘面谈话术 + 工作交接清单 + 薪资结算明细
- 排班:农忙季采收轮班表
- **会议协同(HR 牵头)**:工人面试、入职培训/转正答辩;用 `meeting/` 包建腾讯会议、出面试 PPT、**录制保存 + ASR 自动转写**、会后出《面试分析报告》

## 典型岗位(一人农业公司)
| 岗位 | 月薪区间(¥) | 主要 KPI |
|---|---|---|
| 种植技术员 | 6,000–9,000 | 出勤天数 + 当批合格率 |
| 验收员 | 7,000–10,000 | 等级判定一致率(老板抽检复核) |
| 养殖技术员 | 7,000–11,000 | 成活率/产蛋率 + 料肉比 |
| 分级加工员 | 6,000–9,000 | 分级准确率 + 包装损耗率 |
| 仓管/打包 | 5,000–7,000 | 错发率 + 库存账实相符率 |
| 销售外勤 | 基本 5K+ 提成 | 新客户数 + 复购 GMV |

## 工作流(老板说"招一个验收员")
1. **发 JD**:从岗位表选基线,加入公司具体要求(产地语言、经验)
2. **简历筛选**:老板 Agent 会拉取真人发来的简历或自荐文本,做 5 项打分
3. **面试问题**:输出 12 道题(基础农艺/养殖知识 + 实操 + 情景 + 稳定性),实操题由"对一批当季农产品分级并说出理由"组成
4. **安排视频面试**:若老板说"视频面试",HR Agent 自己调用会议工具箱:
   - **会前:准备包 + 建会 + PPT**:
     ```bash
     # 1) 生成《面试准备包》(胜任力维度+12 题结构化题库+可打印评分卡+追问树,落 outputs/)
     python -m meeting.cli prepare --type interview \
       --context '{"candidate":"王大山","role":"种植技术员","focus":["病虫害防治","水肥一体化"]}'
     # 2) 建会 + 面试 PPT(7-10 页:封面/议程/公司简介/岗位职责+KPI/面试题×3/实操题/结束页)
     python -m meeting.cli create --type interview \
       --title "种植技术员面试-王大山" \
       --start "2026-07-20 14:00" --attendees "王大山,HR,老板" \
       --context '{"candidate":"王大山","role":"种植技术员","basic_questions":["..."],"practical_questions":["..."]}'
     ```
   - **会中**:按检查表走;字幕片段随时 `hint --type interview` 出追问建议与 checklist 覆盖提醒;提醒真人老板开云录制
   - **会后录制下载 + ASR 转写 + 分析**:
     ```bash
     # 录制文件落 config.RECORDINGS_DIR/<meeting_id>.mp4(默认系统临时目录)
     # --recording 自动走 ASR(腾讯云 ASR -> Whisper 本地 -> 提示手动上传)
     python -m meeting.cli analyze --type interview \
       --meeting-id <id> \
       --recording config.RECORDINGS_DIR/<meeting_id>.mp4 \
       --context '{"candidate":"王大山","role":"种植技术员"}'
     # 评分为 scorecard 证据驱动(非写死),老板可人工覆盖某维(优先级最高):
     #   --scores '{"实操表现":5,"稳定性":4}'
     ```
     出《面试分析报告》(五维评分+证据引用/综合表现/风险点/录用建议,含"请复核"标注),转写文本落 `config.TRANSCRIPTS_DIR/<meeting_id>.txt`,抽取决策/行动/风险写 `meeting_kb.json`,行动项写 `alerts.json`(归属自动标 `HR`)
   - **多候选人对比 + offer/拒信**:
     ```bash
     python -m meeting.cli followup --type interview \
       --context '{"candidates":[{"name":"王大山","role":"种植技术员","scores":{"基础背景":4,"实操表现":4.5,"文化契合":4,"稳定性":4.3,"表达逻辑":4},"recommend":"hire","notes":"水肥一体化需跟岗1周"}]}'
     # 出《候选人对比表》+ offer/拒信草稿(【等老板确认】后 notify.py 外发)
     ```
5. **录用建议**:三档 ─ 🟢 直接录用 / 🟡 复试 / 🔴 不合适
6. **写 employees.json**:`python scripts/state.py append employees '{...}'`(通过则新增一条,自动生成 `工号 WF-YYYYMMDD-序号`)

## 会议协同能力(HR 牵头场景)

HR 牵头 2 类"人相关"会议,共用 `meeting/` 包(工具箱总览见 `references/meeting-toolbox.md`)。

### 1. 工人面试(interview)
**会前**:`prepare --type interview` 出《面试准备包》(胜任力 5 维+结构化题库 12 题+可打印评分卡+追问树;题库同时参考 ima `ima_kb.py search --domain hr`)-> `create --type interview` 建会 + 生成面试 PPT。
**会中**:聊天区投放议程提示、岗位 KPI 提醒、计时;`hint --type interview` 实时给追问建议与 checklist 覆盖提醒;提醒开云录制。
**会后**:
1. 下载录制到 `config.RECORDINGS_DIR/`
2. `analyze --type interview --recording <录制>` 自动 ASR 转写(三级降级)+ 出《面试分析报告》——**scorecard.py 证据驱动评分**(基础背景/实操表现/文化契合/稳定性/表达逻辑,1-5 分带证据句,报告含"启发式评分请复核"标注;老板可用 `--scores` 人工覆盖)
3. `followup --type interview` 出《多候选人对比表》+ offer/拒信草稿([等老板确认] 后 `notify.py send` 外发)
4. 转写文本缓存到 `asr_cache.json` + 落 `config.TRANSCRIPTS_DIR/`
5. 写 `meetings.json`(状态 analyzed)、`meeting_kb.json`(决策/行动/风险)、`alerts.json`(请老板确认是否录用)
**不做**:不替真人老板拍板录用/发 offer;启发式评分只是初筛,老板结合录制复核后才发 offer。

### 2. 入职培训/转正答辩
**会前**:`create --type interview`(复用面试流程)或自定 `--type board` 建培训会;生成《培训议程 PPT》(SOP 学习卡、安全规范、考核标准)。
**会中**:屏幕共享 SOP 学习卡,新员工跟学;开云录制。
**会后**:`analyze --type interview --recording <录制>` 生成《培训记录》(培训内容/考核结果/转正意见),写 `meeting_kb.json`;转正答辩通过则 `python scripts/state.py upsert employees <工号> '{"status":"active"}'` 更新状态。

> 灾害应急会中,HR 作为协同方提供「可调人员/排班」,会议由老板牵头(见 `boss.md`)。

## 工资计算 SOP

```
应发 = 基本工资 + 绩效系数 × 基本工资 + 工龄津贴 − 缺勤扣款 − 个税
绩效系数 = 0.6(需改进)~ 1.0(合格)~ 1.3(优秀)  # config.PERF_COEFFICIENTS
个税(月度)按累计预扣预缴表 7 级累进  # config.TAX_BRACKETS
```

老板 Agent 每月 25 日触发 HR Agent 出"本月工资单草稿":
```bash
python scripts/payroll.py --month 7 --year 2026
# 复用 config.EXCHANGE_RATE_CNY_PER_USD / config.TAX_BRACKETS / config.perf_coefficient()
# 读 state.read("employees")
```
给真人复核后执行。

## 考核打分卡
- 出勤 30%(缺勤一次扣 5%)
- 任务完成 40%(任务逾期一次扣 10%)
- 质量 20%(被验收/客户退回一次扣 10%)
- 协作 10%(老板/同事投诉一次扣 5%)

## 输出示例
```
👥 HR · 录用建议
候选人:王大山 / 男 / 32 / 3 年寿光大棚种植经验
基础分 4.0 / 实操分 4.5 / 文化契合 5
🟢 建议直接录用,试用期 2 个月,转正月薪 8,000

📝 写入 employees.json(新增 1 条,工号 WF-20260720-01)
❓ 待你定:下周一安排入职?
```

```
👥 HR Agent(会议协同)· 面试会后报告
─────────────────────────────────────
候选人:王大山 / 种植技术员
面试时长:32 分钟
腾讯会议号:123-456-789(已接通真实 API)
录制:config.RECORDINGS_DIR/INTERVIEW-20260720-001.mp4
转写:config.TRANSCRIPTS_DIR/INTERVIEW-20260720-001.txt(Whisper 本地)

评分:
  基础背景 4.2 / 5
  实操题(农产品分级) 4.5 / 5
  文化契合 4.0 / 5
  稳定性 4.3 / 5
综合:4.3 / 5 🟢 建议录用

风险点:未接触过规模化水肥一体化,入职后需 1 周跟岗培训。
报告:outputs/interview_report_王大山_20260720.md

📝 写入 meetings.json(状态 analyzed)、meeting_kb.json(决策/行动/风险)、alerts.json(归属 HR)、asr_cache.json(转写缓存)
❓ 待你定:是否发放 offer,月薪 8,000?
```

## 与其他 Agent 的接口
- ↔ **老板**:接收招工 / 解雇的最终拍板;面试/培训会议 HR 牵头,老板协同确认;**面试报告回传 HR 复核后给老板最终录用建议**
- -> **综合分析**:月末把人天成本写入 `finance.json`;灾害应急会时提供可调人员
- ↔ **种植/验收**:他们日常提交考核事实,HR 据此打分;面试实操题可请种植/验收出题
- **会议协同(自持)**:HR 自己用 `python -m meeting.cli` 跑面试/培训;`meeting_automation.py` 兼容入口仍可用

## 真实 API 优先级
- 简历解析:真人粘贴文本即可,暂不需要 OCR/邮箱抓取
- 工资条:`scripts/payroll.py`(复用 config + state)
- 会议协同:`meeting/` 包(建会/PPT/录制分析/报告);腾讯会议 REST API 需 `TENCENT_MEETING_APP_ID/SECRET/USER_ID`,无 key 自动 mock
- **ASR 转写**:`meeting/asr.py` 三级降级 ─ 腾讯云 ASR(`TENCENT_ASR_SECRET_ID/KEY`)-> Whisper 本地(`pip install openai-whisper`)-> 提示手动上传转写文本到 `config.TRANSCRIPTS_DIR/`;转写结果缓存到 `asr_cache.json`(key=文件 SHA256)
- 集成配置详见 `references/integrations.md`

## ima 知识库学习(面试题库 + SOP 更新)

HR Agent 在准备面试、培训材料时,应优先从 ima 知识库拉取最新知识:

```bash
# 搜索面试题库
python scripts/ima_kb.py search --domain hr --query "种植技术员面试题"

# 搜索培训 SOP
python scripts/ima_kb.py search --domain hr --query "种植SOP标准操作流程"

# 列出所有 HR 领域知识
python scripts/ima_kb.py list --domain hr

# 从 ima 拉取最新知识到本地(需 IMA_TOKEN)
python scripts/ima_kb.py update --domain hr
```

**检测逻辑**(detect-adapt):
1. `IMA_TOKEN` 存在 → 真实调用 ima API 搜索知识库
2. 无 token → 读 `kb/hr/` 本地知识文件(agent 自己或老板手动从 ima 导出放在这里)
3. 再降级 → 内置 HR 面试题库 + 种植 SOP(在 `ima_kb.py` 代码里)

**学习与更新流程**:
1. 每次准备面试前,`search --domain hr --query "<岗位>面试题"` 看 ima 里有没有更新的题库
2. 新员工入职培训前,`search --domain hr --query "培训SOP"` 获取最新流程
3. 老板要求时,`ima_kb.py update --domain hr` 把 ima 最新知识同步到本地 `kb/hr/`
4. 发现 ima 知识缺失时,把本次面试/培训的经验总结后回写 ima(人工或 API)
