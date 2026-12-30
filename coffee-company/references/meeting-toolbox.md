# 🧰 会议工具箱总览(meeting-toolbox)

> 本文件集中说明 13 种会议类型、CLI 子命令、9 个 PPT builder、10 个 analyzer、3 类降级路径、三阶段辅助(assist.py+scorecard.py)。
> 老板/HR/销售 三 Agent 共用此工具箱;各 Agent reference 只描述自己牵头的场景。
> 实现代码:`meeting/` 包(位于 skill 根目录,薄兼容入口 `scripts/meeting_automation.py` 仍可用)。从 skill 根目录运行 `python -m meeting.cli`。
> 三大对外场景(销售谈判/面试/商务洽谈)的会前-会中-会后操作手册见 `references/meeting-playbook.md`。

## 1. 13 种会议类型 & 牵头归属

| type | 中文名 | 牵头 Agent | 协同 | 核心产出 |
|---|---|---|---|---|
| `interview` | 工人面试 / 入职培训 | HR | 老板 | 面试 PPT、《面试分析报告》 |
| `negotiation` | 销售谈判 | 销售 | 老板 | 谈判 PPT、《会议纪要》《合同草稿》《推进日历》 |
| `biz_talk` | 商务洽谈(渠道/联名/寄售/定制) | 销售 | 老板 | 洽谈 PPT、《会议纪要》《合作备忘录 MOU 草稿》《推进日历》 |
| `procurement` | 采购谈判 | 老板 | 种植/验收 | 谈判 PPT、《采购合同》《采购推进日历》 |
| `board` | 经营会(通用) | 老板 | 综合分析+全员 | 经营 PPT、《会议纪要》 |
| `weekly` | 周会 | 老板 | 综合分析 | 同 board,period=周会 |
| `monthly` | 月会 | 老板 | 综合分析 | 同 board,period=月会 |
| `morning` | 晨会 | 老板 | 综合分析 | 同 board,period=晨会 |
| `inspection` | 远程巡检会 | 老板 | 种植/验收/天气 | 巡检检查表 PPT、《巡检记录》 |
| `creative_review` | 营销审片会 | 老板 | 营销 | 一页一素材 PPT、《修改清单》(go/kill/modify) |
| `rnd_review` | 新品研发评审会 | 老板 | 研发/营销/销售 | 评审 PPT、《评审结论》《上市任务表》 |
| `emergency` | 灾害应急会 | 老板 | 天气/种植/HR | 应急指挥 PPT、《应急任务清单》(urgent) |
| `roadshow` | 投资人/股东路演 | 老板 | 综合分析 | 路演 PPT、《投资人 Q&A 纪要》 |

> `MEETING_TYPES` / `MEETING_OWNER` 在 `scripts/config.py` 集中维护,新增类型只改一处。

## 2. CLI 子命令(`python -m meeting.cli`,旧 `meeting_automation.py` 兼容入口仍可用)

```bash
# 建腾讯会议 + 生成 PPT(真实 API 优先,无 key 自动 mock)
python -m meeting.cli create --type <type> --title "..." --start "YYYY-MM-DD HH:MM" \
    --duration 60 --attendees "a,b" --context '{...}'

# 只生成 PPT(无 python-pptx 时回退 Markdown 结构)
python -m meeting.cli ppt --type <type> --context '{...}' --output ...

# 会后分析:支持 --recording(自动 ASR)或 --transcript(现成文本)
python -m meeting.cli analyze --type <type> --meeting-id ... \
    --recording <音视频路径>            # 新增:自动转写
    --context '{...}' --terms '{...}'

python -m meeting.cli analyze --type <type> --meeting-id ... \
    --transcript <转写文件>              # 旧路径,仍支持
    --context '{...}' --terms '{...}'

# 单独出纪要 / 合同 / 日历
python -m meeting.cli minutes --context '{...}' --output ...
python -m meeting.cli contract --partner ... --terms '{...}' --output ... [--procurement]
python -m meeting.cli calendar --title ... --milestones '[...]'

# 智能排程(综合天气/农事/销售/排班推荐时间)
python -m meeting.cli schedule --type <type> --participants ... --duration 60 --preferred "2026-08-12"

# 待办提醒(老板每天/启动时拉一次,看未来 3 天待办)
python -m meeting.cli todos                     # 新增:推进日历 + 待办提醒

# ── 三阶段辅助(negotiation / biz_talk / interview 专用,详见 meeting-playbook.md)──
# 会前:生成准备包(谈判预案/洽谈预案/面试准备包)
python -m meeting.cli prepare --type <negotiation|biz_talk|interview> --context '{...}'

# 会中:实时提示卡(DISC 人格/异议话术/成交信号/红线告警;面试为追问+评分提醒)
python -m meeting.cli hint --type <type> --context '{...}' --transcript <片段文件>
cat frag.txt | python -m meeting.cli hint --type negotiation --context '{...}' -   # stdin 也可

# 会后跟进:谈判=客户分级节奏(写 alerts)+《谈判复盘》;面试=候选人对比+offer/拒信草稿
python -m meeting.cli followup --type <type> --meeting-id <id> --context '{...}'
```

### 关键参数说明
- `--recording`:给音视频文件路径,自动走 `meeting/asr.py` detect-adapt(腾讯云 ASR 尚未接入 → Whisper 本地 → 提示手动上传转写文本);录制不存在或转写失败会自动回退 `--transcript`。转写结果缓存到 `memory/asr_cache.json`(key 为文件 SHA256),并落 `config.TRANSCRIPTS_DIR/<meeting_id>.txt`。
- `--transcript`:旧路径,给现成文本文件。两者二选一,都不给则报错。
- `--context`:JSON 字符串,各 analyzer 用它取 candidate/role/batch/period/checklist/items 等结构化字段。
- `--terms`:JSON 字符串,合同生成用(partner/quantity/price_cny/price_usd/todos 等)。
- `--output`:输出路径(省略则按文件名规范落到 `outputs/`)。
- `--procurement`:生成采购合同(否则销售合同)。
- `--format`:默认 `md`(纯文本 Markdown)。`docx`/`both` 需 python-docx,且仅写入 skill 外部 `config.OUTPUTS_DIR`,禁止写入 skill 包内。
- `--scores`:**新增**,仅 `analyze --type interview` 生效。人工评分覆盖(JSON,如 `'{"实操表现":5}'`),优先级高于启发式评分,报告标注"人工评分";其他类型忽略并提示。

## 3. PPT 9 个 builder(`meeting/ppt.py`)

每个 type 对应一个 `_build_*_ppt()` 函数,无 python-pptx 时回退 `_generate_ppt_markdown()`(纯文本结构)。

| type | builder | 页数 | 关键页 |
|---|---|---|---|
| interview | `_build_interview_ppt` | 7-10 | 封面/议程/公司简介/岗位职责+KPI/面试题×3/实操题/结束 |
| negotiation | `_build_negotiation_ppt` | 8-12 | 封面/议程/产地批次优势/SKU 报价 ¥+USD/合作模式/质量验收/物流/内部底线(不共享)/签约/结束 |
| biz_talk | `_build_biz_talk_ppt` | 8-10 | 封面/议程/双方介绍/合作模式对比(经销·联名·寄售·定制)/利益点交换/框架条款/行动项/结束 |
| board | `_build_board_ppt` | 10-15 | 封面/议程/核心 KPI/销售/库存/财务/营销/天气农事/待决策/下周重点/结束 |
| inspection | `_build_inspection_ppt` | 1/检查项 | 检查项名称/合格标准/现场画面占位/记录栏 |
| creative_review | `_build_creative_review_ppt` | 1/素材 | 素材预览/go-kill-modify/修改点/负责人/截止 |
| rnd_review | `_build_rnd_review_ppt` | 8-12 | 封面/议程/本月趋势/SKU 候选×N/卖点/成本/上市时间线/决议/结束 |
| emergency | `_build_emergency_ppt` | 6-10 | 封面/预警详情/影响时段地块/可采批次/可调人员/物资/任务分配/通讯录 |
| roadshow | `_build_roadshow_ppt` | 12-18 | 封面/公司故事/市场/产品/财务/团队/竞品/融资条款/资金用途/Q&A/联系/结束 |

## 4. Analyzer 10 个(`meeting/analyze.py`)

`ANALYZERS` dict 把 type 映射到 `analyze_*` 函数。每个 analyzer 调用 `_extract_decisions_actions_risks()`(关键词规则抽取,LLM 辅助接口预留)抽取决策/行动/风险,然后调对应的 report/minutes/contract/calendar 生成器,最后写 `meetings.json` + `meeting_kb.json` + `alerts.json`。

| type | analyzer | 主要产出 |
|---|---|---|
| interview | `analyze_interview` | 《面试分析报告》(scorecard.py 证据驱动评分,支持 `--scores` 人工覆盖) |
| negotiation | `analyze_negotiation` | 纪要 + 销售合同 + 推进日历 |
| biz_talk | `analyze_biz_talk` | 纪要 + 《合作备忘录 MOU 草稿》+ 推进日历 |
| procurement | `analyze_procurement` | 纪要 + 采购合同 + 推进日历 |
| board | `analyze_board` | 纪要(通用 board) |
| weekly/monthly/morning | 复用 `analyze_board` | 纪要(period 不同) |
| inspection | `analyze_inspection` | 《巡检记录》 |
| creative_review | `analyze_creative_review` | 《修改清单》 |
| rnd_review | `analyze_rnd_review` | 纪要 + 上市任务表 |
| emergency | `analyze_emergency` | 《应急任务清单》(urgent) |
| roadshow | `analyze_roadshow` | 投资人 Q&A 纪要 |

## 5. 降级路径(detect-adapt)

### 5.1 腾讯会议 API(`meeting/tencent.py`)
1. 有 `TENCENT_MEETING_APP_ID/SECRET/USER_ID` + `requests` → 真实创建会议(HMAC-SHA256 签名,已修复)
2. 无 key / requests 缺失 / 调用异常 → 返回 mock 会议号 + mock join_url,`note` 字段标注"未配置腾讯会议 API,使用 mock"
3. 录制查询/下载接口同样三级降级

### 5.2 ASR 转写(`meeting/asr.py`)
1. 腾讯云 ASR:待接入 COS 上传 + 任务轮询,当前恒返回 None,`detect_engines()` 不再报告为可用
2. 首选 `openai-whisper` 本地(`whisper.load_model("base")`,无网络)
3. 降级:返回 None,CLI 提示"请手动上传转写文本到 `config.TRANSCRIPTS_DIR`"或回退 `--transcript`
转写结果缓存到 `asr_cache.json`(key=文件 SHA256,避免重复转写)。

### 5.3 合同模板(`meeting/contract.py`)
1. 优先 `IMA_TOKEN` → 调 ima API 读知识库内合同模板
2. 无 token → 读 `contract_templates/sales_template.md` 或 `procurement_template.md`
3. 再降级 → 内置 fallback 模板
`load_contract_template()` 返回 `(template, source)`,source 标注来源便于追溯。

### 5.4 PPT 生成(`meeting/ppt.py`)
1. `python-pptx` 已装 → 生成真实 `.pptx`
2. 未装 → 回退 `_generate_ppt_markdown()`,输出 `.md` 结构文件(平台禁止二进制上传,默认走这条)

### 5.5 邮件发送(`notify.py`,见 integrations.md)
1. `SMTP_HOST/USER/PASS` 齐全 → SMTP 真实发送
2. 缺失 → 生成 `.eml` 草稿到 `outputs/`,提示"请手动用邮件客户端打开发送"

## 6. 会议知识库沉淀(`meeting_kb.json`)

每次会后 `analyze` 自动抽取并写入:
```json
{
  "meeting_id": "PROC-20260718-001",
  "date": "2026-07-18",
  "type": "procurement",
  "decisions": ["采购化肥5吨,单价3200,下周三到货,账期30天"],
  "actions": [{"task": "到货验收", "owner": "种植", "due": "2026-07-20", "status": "pending"}],
  "risks": ["..."],
  "people": ["云南农资供应商"],
  "tags": ["采购", "合同"]
}
```
用途:下次会议前自动回顾;老板问"上次和供应商谈了什么"快速检索;综合分析周报/月报引用。

## 7. 输出格式约定

- 报告/纪要/合同/日历默认生成 `.md`;如需 `.docx`/`both`,仅在 skill 外部 `config.OUTPUTS_DIR` 生成,禁止写入 skill 包内(平台禁止二进制上传)。
- 录制/转写文件分别落 `config.RECORDINGS_DIR/`、`config.TRANSCRIPTS_DIR/`。
- 产出报告默认落 `config.REPORTS_DIR`(可用 `COFFEE_REPORTS_DIR` 覆盖)。
- 合同草稿必须 [等老板确认] 再外发(`notify.py` 发送或真人手动)。

## 8. 待办提醒机制(`meeting/calendar.py`)

`generate_calendar_md()` 把会议待办生成推进日历(Markdown 表格)。
`check_pending_todos(lookahead_days=3)` 扫描 `alerts.json` 中未来 3 天到期的待办,返回待办列表。
`format_todo_briefing()` 把待办格式化为简报文本。

老板 Agent 每次启动 / 每天早 8 点:
1. `python -m meeting.cli todos` 拉未来 3 天待办简报
2. 在回复开头输出"⏰ 未来 3 天待办:..."
3. 提示真人老板按时推进

这就是"老板 agent 提示按时推进任务"机制的实现。

## 9. 三阶段辅助(`meeting/assist.py` + `meeting/scorecard.py`,v2.1 新增)

针对三大对外场景(销售谈判 negotiation / 商务洽谈 biz_talk / 面试 interview)的**会前-会中-会后**增强,详细操作手册与话术库见 `references/meeting-playbook.md`。

### 9.1 `assist.py` 三个子命令

| 子命令 | 阶段 | 产物 |
|---|---|---|
| `prepare --type <type> --context '{...}'` | 会前 | 《谈判预案》(客户历史+让步阶梯+BATNA+预案异议)/《商务洽谈预案》(资源盘点+合作模式对比)/《面试准备包》(题库+评分卡+追问树) |
| `hint --type <type> --context '{...}' --transcript <片段>` | 会中 | 实时提示卡:DISC 人格+异议话术+成交/流失信号+红线告警(面试模式为追问建议+checklist 覆盖提醒) |
| `followup --type <type> --meeting-id <id> --context '{...}'` | 会后 | 谈判/洽谈:客户 A/B/C/D 分级跟进节奏(逐条写 alerts.json,接入 todos 机制)+《谈判复盘》;面试:候选人对比表+offer/拒信草稿 |

- 词库/话术库为模块顶部常量字典,可维护;纯标准库零依赖
- 红线(乱承诺质量/账期/价格)只对我方发言告警
- 分级跟进节奏:A=T+0/1/2/4/7,B=T+0/2/5/10/15,C=T+1/7/21,D=T+3/30(详见 playbook §1.3)

### 9.2 `scorecard.py` 面试评分(修复硬编码)

`score_interview(transcript, role, override)` 按五维(基础背景/实操表现/文化契合/稳定性/表达逻辑)从转写提取证据句给 1-5 分;`--scores` 人工覆盖优先(标注"人工评分")。报告必含"启发式评分仅供参考,请老板结合录制复核"。建议线:≥4.0 🟢 / 3.2-3.9 🟡 / <3.2 🔴。