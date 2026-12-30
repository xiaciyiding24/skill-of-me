# 腾讯会议辅助 HR 面试 Skill

把一次招聘从"简历筛选"到"面试结果通知"的全流程串起来。**七个阶段**按需触发（Phase 0 简历筛选为可选前置），状态持久化在 `./interviews/<interview-id>/`，支持多轮面试与多候选人横向对比。

## 核心能力

| 阶段 | 能力 |
|---|---|
| **Phase 0 简历筛选** | JD + 多份简历 → 四维匹配度（技能/经验/领域/亮点）→ 分级 + 推荐 + 批量排序与落盘 |
| Phase 1 面试日历安排 | HR 录入候选人信息/岗位JD/面试官/时间段，结构化为候选人档案+面试日历 |
| Phase 2 面试通知与会议预定 | 腾讯会议三路径预定（API自动建会/手动会议号/手动链接）+ 三份差异化邮件 + .ics日历邀请 + 提醒计划 |
| Phase 3 面试题目生成 | **题库优先**：先检索复用题库，按 JD+简历定制，缺口补充自动入库；HR可调整 |
| Phase 4 面试实时评估 | **多面试官协作**：多面试官独立打分 + 分歧检测（极差≥1.0提示/≥1.5强制）+ 共识聚合 |
| Phase 5 面试分析报告 | 加权计算综合得分 + 4级verdict + 硬否决门 + 生成md/docx报告发HR；可另导出 PDF/Excel/PPT |
| Phase 6 面试结果通知 | 录用入职/不录用感谢/进入下一轮三种邮件模板，预览确认后发送候选人 |
| **跨阶段：候选人横向对比** | 同岗位多名候选人聚合 screening+assessment → 排名 + 维度领袖 + 建议推进名单 + Excel/MD |

## 评分体系（核心）

### 四维度权重（按岗位级别）

| 维度 | 初级 | 中级 | 高级 |
|---|---|---|---|
| 专业技能/技术能力 | 35% | 35% | 30% |
| 沟通表达能力 | 25% | 20% | 20% |
| 问题解决/逻辑思维 | 25% | 30% | 30% |
| 文化匹配度 | 15% | 15% | 20% |

### 4 级 Verdict

| 加权得分 | Verdict | 含义 |
|---|---|---|
| 4.0-5.0 | Strong Hire | 强烈推荐录用 |
| 3.5-3.9 | Lean Hire | 倾向录用 |
| 2.5-3.4 | Lean Pass | 倾向不录用 |
| 1.0-2.4 | Strong Pass | 不推荐录用 |

### 硬否决门

- 任一维度均分≤1.0 -> verdict 上限 Lean Pass
- 文化≤2 且 专业≤2 -> 强制 Strong Pass
- 诚信问题 -> 强制 Strong Pass 并标记

详见 `references/scoring-rubric.md`。

## 快速开始

### 1. 配置环境变量（必需：邮件；可选：腾讯会议API、腾讯云ASR）

```bash
# 邮件（必需，用于发通知/报告/结果）
export EMAIL_IMAP_HOST="imap.qq.com"          # 仅收信需要，可不设
export EMAIL_SMTP_HOST="smtp.qq.com"
export EMAIL_USER="hr@company.com"
export EMAIL_PASSWORD="授权码"

# 腾讯会议企业版 API（可选，缺失则手动提供会议号）
export TENCENT_MEETING_APP_ID="..."
export TENCENT_MEETING_SDK_ID="..."
export TENCENT_MEETING_SECRET_ID="..."
export TENCENT_MEETING_SECRET_KEY="..."
# 旧变量 TENCENT_MEETING_SECRET 向后兼容（同时充当 SECRET_ID 和 SECRET_KEY，建议迁移）

# 腾讯云 ASR（可选，缺失则面试官手动录入回答）
export TENCENTCLOUD_SECRETID="..."
export TENCENTCLOUD_SECRETKEY="..."
export TENCENT_ASR_APPID="..."
```

各邮箱授权码获取方式见 `references/detection.md` 第 3 节。

### 2. 安装 Python 依赖

```bash
# 核心必装
pip3 install python-docx openpyxl

# 可选（多格式导出 PDF / PPT）
pip3 install reportlab python-pptx
```

> `.ics` 日历邀请由纯标准库生成，腾讯会议 API 用标准库 `urllib` 调用，**无需** `icalendar` / `requests`。

### 3. 检测环境

```bash
python scripts/interview_state.py detect          # 人类可读
python scripts/interview_state.py detect --json   # 结构化
```

### 4. 触发 skill

直接用自然语言描述需求，例如：

- "帮我筛简历，这岗位收了20份"（触发 Phase 0）
- "批量评估候选人匹配度"（触发 Phase 0）
- "帮我安排张三的Java后端面试"（触发 Phase 1）
- "发面试通知给候选人和面试官"（触发 Phase 2）
- "根据JD和简历出面试题"（触发 Phase 3，题库优先）
- "开始面试评分，两位面试官分别打分"（触发 Phase 4）
- "出面试分析报告发HR"（触发 Phase 5）
- "给候选人发录用通知"（触发 Phase 6）
- "对比这几个候选人，出排名表"（触发跨阶段对比）
- "检索 Java 后端的专业技能题库"（触发题库管理）

### 5. 配置提醒轮询（可选，自动发面试前提醒）

```bash
# Linux/macOS cron（每小时整点，覆盖 24h 与 1h 两档提醒）
0 * * * * cd /path/to/skill && python3 scripts/check_interview_reminders.py --interviews-dir ./interviews >> ./interviews/reminders.log 2>&1

# Windows Task Scheduler（建议用 python3；若不在 PATH 则改用 py -3）
schtasks /create /tn "HRInterviewReminders" /tr "python3 C:\path\to\check_interview_reminders.py --interviews-dir C:\path\to\interviews" /sc hourly /st 09:00 /f
```

## 文件结构

```
tencent-meeting-hr-interview/
├── SKILL.md                              # 主编排器
├── README.md                             # 本文件
├── requirements.txt                      # Python 依赖清单
├── gitignore_rules.txt                   # 上传/打包排除规则
├── question-bank.json                    # 全局面试题库（运行时生成，可复用）
├── references/
│   ├── detection.md                      # 能力探测+降级决策树+安装命令
│   ├── phase-0-screening.md              # 简历筛选与JD匹配度
│   ├── phase-1-calendar.md               # 面试日历安排
│   ├── phase-2-notification.md           # 面试通知与会议预定
│   ├── phase-3-questions.md              # 面试题目生成（题库优先）
│   ├── question-bank.md                  # 面试题库管理
│   ├── phase-4-assessment.md             # 面试实时评估（多面试官协作）
│   ├── phase-5-report.md                 # 面试分析报告
│   ├── phase-6-result.md                 # 面试结果通知
│   ├── candidate-comparison.md           # 多候选人横向对比
│   ├── scoring-rubric.md                 # 多维度评分标准
│   ├── email-and-calendar.md             # 邮件 + .ics 生成
│   └── tencent-meeting-api.md            # 腾讯会议REST API
├── scripts/
│   ├── tm_meeting.py                     # 腾讯会议 REST API（鉴权/建会/查询）
│   ├── interview_mailer.py               # HTML 邮件发送（附件/抄送/Outlook 特例/降级存文件）
│   ├── interview_ics.py                  # 纯标准库 .ics 日历邀请生成
│   ├── interview_state.py                # interview-state.json 状态机 + 能力探测
│   ├── interview_scoring.py              # 评分引擎（权重/verdict/否决门/多轮聚合/多面试官协作）
│   ├── report_docx.py                    # Markdown 报告转 Word（缺 python-docx 降级 .md）
│   ├── export_reports.py                 # 多格式报告导出（Word/PDF/Excel/PPT）
│   ├── check_interview_reminders.py      # 提醒轮询脚本
│   ├── resume_matcher.py                 # 简历-JD匹配度引擎（技能/经验/领域/亮点四维）
│   ├── question_bank.py                  # 面试题库管理（CRUD/检索/导入）
│   └── candidate_compare.py              # 多候选人横向对比（排名/维度领袖/建议推进）
├── tests/                                # pytest 用例（python -m pytest tests -q，共 243 个）
├── interviews/                           # 面试数据持久化（运行时生成）
│   └── <interview-id>/
│       ├── interview-state.json          # 状态机
│       ├── candidate-profile.json        # 候选人档案
│       ├── screening.json                # 简历匹配度报告（Phase 0）
│       ├── interviewers.json             # 面试官清单
│       ├── interview-calendar.json       # 面试日历
│       ├── resume.txt / jd.txt           # 简历与 JD 文本
│       ├── meeting.json                  # 腾讯会议信息
│       ├── notification.json             # 通知发送回执
│       ├── notification-preview.html     # 通知正文预览（留档）
│       ├── interview-invite.ics          # 日历邀请
│       ├── reminders.json                # 提醒计划
│       ├── questions.json                # 面试题目库
│       ├── scoring.json                  # 评分记录（支持多面试官格式）
│       ├── transcript.txt                # 转录全文（ASR模式）
│       ├── assessment.json               # 评估结果（含多面试官分歧信息）
│       ├── report.md / report.docx       # 面试分析报告
│       ├── report-dispatch.json          # 报告发送回执
│       ├── result-notification.json      # 结果通知回执
│       └── exports/                      # 多格式导出（PDF/Excel/PPT）
└── comparisons/                          # 多候选人对比产出（运行时生成）
    └── <position>-<timestamp>/
        ├── comparison.json               # 对比数据
        ├── comparison.md                 # Markdown 对比表
        └── comparison.xlsx               # Excel 对比表（需 openpyxl）
```

## 典型流程示例

```
HR: "帮我安排张三的Java后端中级面试，邮箱 zhangsan@example.com，简历在 resume.pdf，
     JD 在 jd.txt，面试官王技术 wangtech@company.com，时间 7月22日14:00-15:00"
  -> Phase 1: 生成 candidate-profile / interviewers / interview-calendar

HR: "发面试通知"
  -> Phase 2: 腾讯会议预定 + 三份邮件 + .ics + reminders.json

HR: "根据JD和简历出面试题"
  -> Phase 3: 先检索题库复用，再按简历定制，缺口生成并入库；HR调整后确认

[面试进行中]
HR: "开始面试评分"
  -> Phase 4: 混合采集 + 逐题评分 + 分歧检测 + 实时累计

HR: "出面试报告发HR"
  -> Phase 5: 加权计算 + verdict + md/docx报告 + 邮件发HR

HR: "给候选人发录用通知，入职日期8月1日"
  -> Phase 6: 录用邮件模板 + 预览确认 + 发送候选人
```

## 合规与风险

- **录音转录合规**：Phase 4 ASR 模式启动前必须确认已征得候选人同意，建议 Phase 2 通知中预先告知
- **候选人数据保护**：简历/评分仅存本地，腾讯云 ASR 上传音频，敏感岗位评估是否使用
- **对外发送不可撤销**：Phase 2/5/6 邮件发送强制预览确认
- **评分仅作辅助**：所有 verdict 与得分仅作内部参考，最终录用决策由 HR/面试官人工确认
- **录用通知效力**：Phase 6 录用邮件具有要约性质，关键条款需 HR 复核

## 设计参考

本 skill 与 `tencent-meeting-followup` 同构（Router模式 + 阶段状态机），复用其邮件/腾讯会议/icalendar/提醒轮询模式。评分体系参考 `skill-startup-analysis` 的 job-applicant-framework（加权1-5分+4级verdict）与 `skill-skill-creator` 的 quality-rubric（分数带锚点+显式阈值+硬否决门）。

## 测试

scripts/ 下的工具脚本均有 pytest 用例覆盖：

```bash
python -m pytest tests -q
```

## 版本

- v2.1.0：能力矩阵探测口径修正（`tm_api` 与 `tm_meeting.load_credentials()` 对齐，避免误报就绪）；依赖探测改为脚本实际使用的 `docx`/`openpyxl`，`icalendar`/`requests` 不再计入（`.ics` 与腾讯会议 API 均用标准库）；新增 `py_extras` 能力项（reportlab/pptx）；`interview_state.py` 新增 `detect` 子命令与 `phase-0`/`skipped` 状态；`check_interview_reminders.py` 新增 `--json`；`export_reports.py` 修复 `--demo` 崩溃；`resume_matcher.py rank` 新增 `--out-dir` 批量落盘 `screening.json`；文档统一"七阶段"口径、修正 Phase 0 分级档位、Phase 3 补题库优先流程、Phase 5 补多格式导出
- v2.0.0 (2026-08-11)：招聘能力大升级 — 新增 Phase 0 简历筛选与 JD 匹配度（`resume_matcher.py`）；多面试官协作打分（分歧检测 + mean/median 聚合）；多候选人横向对比（`candidate_compare.py`）；面试题库复用（`question_bank.py`）
- v1.3.0 (2026-07-28)：导出升级 — Word 真表格斑马纹 + 双字体；新增 `export_reports.py` 多格式导出（PDF/Excel/PPT）
- v1.2.0 (2026-07)：跨 Skill 联动
- v1.1.0 (2026-07-21)：落地 7 个工具脚本，修正文档矛盾与悬空引用
- v1.0.0 (2026-07-21)：初版，六阶段全流程
