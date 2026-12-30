# 📖 会议作战手册（meeting-playbook）：销售谈判 · 面试 · 商务洽谈

> 三大对外场景的**会前-会中-会后**全流程操作手册。工具实现见 `references/meeting-toolbox.md`（assist.py 三子命令 + scorecard.py）。
> 原则：脚本出确定性产物（预案/提示卡/评分/跟进日历），Agent 在脚本产物基础上做 LLM 深化（补充话术、复核评分、润色外发文案）。

## 0. 三阶段总览

| 阶段 | 谈判/洽谈（销售牵头） | 面试（HR 牵头） | 工具 |
|---|---|---|---|
| 会前 | 《谈判预案》/《商务洽谈预案》 | 《面试准备包》 | `python -m meeting.cli prepare` |
| 会前 | 建会 + PPT（含内部底线页） | 建会 + 面试 PPT | `python -m meeting.cli create` |
| 会中 | 实时提示卡（异议/信号/红线） | 实时提示卡（追问/评分提醒） | `python -m meeting.cli hint` |
| 会后 | 纪要+合同/MOU+推进日历 | 《面试分析报告》(scorecard 评分) | `python -m meeting.cli analyze` |
| 会后 | 客户分级跟进 + 《谈判复盘》 | 候选人对比 + offer/拒信草稿 | `python -m meeting.cli followup` |

## 1. 销售谈判（negotiation）

### 1.1 会前

```bash
# 1) 生成《谈判预案》(落 outputs/,提醒老板审阅)
python -m meeting.cli prepare --type negotiation --context '{
  "partner":"杭州本地餐饮工作室","customer_id":"CUST-20260720-001",
  "sku":"寿光番茄-A3","quantity":"1吨",
  "target_cny":6,"floor_cny":5,
  "concessions":["样品费","首单包装升级"],
  "must_keep":["账期不超过30天"]}'

# 2) 建会 + 谈判 PPT
python -m meeting.cli create --type negotiation --title "与杭州本地餐饮洽谈" \
  --start "2026-07-20 14:00" --attendees "客户,销售,老板" \
  --context '{"partner":"杭州本地餐饮工作室","sku":"寿光番茄-A3","price_cny":6,"price_usd":0.85,"floor_cny":5,"unit":"kg"}'
```

预案要点：
- **让步阶梯**：可让步项按"先小后大"排序，每让一步必须换到对方动作（"我让样品费，您今天确认首单量"）
- **must_keep 是红线**：账期/质量条款不进入让步范围，任何情况下不松口
- **BATNA**：谈崩了怎么办（其他在谈 lead、下一批次），有退路才有底气

### 1.2 会中（实时辅助）

腾讯会议字幕/聊天记录片段存文件（或管道 stdin），随时刷新提示卡：

```bash
python -m meeting.cli hint --type negotiation \
  --context '{"floor_cny":380,"concessions":["样品费"],"must_keep":["账期"]}' \
  --transcript frag.txt        # 或: cat frag.txt | python -m meeting.cli hint --type negotiation -
```

提示卡五段（无命中不显示）：【人格】DISC 主型+沟通策略 →【异议】原文+2 条话术+让步建议（仅限 concessions 内）→【信号】成交/流失 →【追问/让步】→【红线】我方发言触线告警。

**六类异议应对速查**（话术库在 assist.py 常量，可维护）：

| 异议 | 第一应答 | 第二应答 |
|---|---|---|
| 价格 | 拆单品成本 vs 市场行情 | 问对比对象，算性价比账 |
| 起订量 | 小批量试单 + 复购阶梯价 | 拼单/混批方案 |
| 账期 | 首单现款换折扣 | 阶梯账期（复购 N 次后延长） |
| 质量稳定性 | 检测/分级报告 + 批次留样追溯 | 参观基地/看当批采收 |
| 物流 | 运费含进价对比到岸价 | 冷链/保温包装+损耗赔付条款 |
| 竞争 | 不贬竞品，讲差异（产地直供/批次可溯） | 问最看重的点，单点对比 |

### 1.3 会后

```bash
# 1) 分析(纪要+合同草稿+推进日历,合同【等老板确认】再用 notify.py 外发)
python -m meeting.cli analyze --type negotiation --meeting-id <id> \
  --recording config.RECORDINGS_DIR/<id>.mp4 \
  --terms '{"partner":"杭州本地餐饮工作室","quantity":"1吨","price_cny":"6","todos":[...]}'

# 2) 客户分级跟进 + 《谈判复盘》
python -m meeting.cli followup --type negotiation --meeting-id <id> --context '{
  "partner":"杭州本地餐饮工作室","grade":"A",
  "result":"首批1吨达成,价格6元/kg,样品周四寄",
  "unresolved":["账期延长至45天的要求未答应"],
  "concessions_used":["样品费"]}'
```

**客户分级与跟进节奏**（跟进项逐条写 alerts.json，老板 todos 机制自动提醒）：

| 级 | 判定 | 节奏 |
|---|---|---|
| A 强意向 | 谈了价格/合同/付款细节；明确采购时间 | T+0 纪要合同 / T+1 样品确认 / T+2 电话推进 / T+4 促单 / T+7 收口或降级 |
| B 有兴趣 | 认可品质但要对比/商量 | T+0 / T+2 资料案例 / T+5 回访 / T+10 邀约参观或寄样 / T+15 评估 |
| C 弱意向 | 只了解不表态 | T+1 / T+7 价值触达 / T+21 再邀约 |
| D 无意向 | 明确拒绝或两次无回应 | T+3 礼貌收尾 / T+30 激活一次 |

降级/升级随时用 `followup` 重跑（新 grade 覆盖旧节奏）。

## 2. 面试（interview，HR 牵头）

### 2.1 会前

```bash
# 《面试准备包》:胜任力维度+12 题结构化题库+可打印评分卡+追问树
python -m meeting.cli prepare --type interview --context '{
  "candidate":"王大山","role":"种植技术员","focus":["病虫害防治","水肥一体化"]}'

python -m meeting.cli create --type interview --title "种植技术员面试-王大山" \
  --start "2026-07-20 14:00" --attendees "王大山,HR,老板" \
  --context '{"candidate":"王大山","role":"种植技术员"}'
```

### 2.2 会中

```bash
python -m meeting.cli hint --type interview \
  --context '{"role":"种植技术员","checklist":["实操经验","稳定性","薪资期望"]}' \
  --transcript frag.txt
```

- 回答空泛 → 按追问树追：「能举个具体例子吗？当时什么情况？你做了什么？结果如何？」
- 每谈完一个 checklist 项，提示卡自动打勾；结束前确认薪资期望/到岗时间两个必谈项

### 2.3 会后

```bash
# 1) 分析:scorecard 证据驱动评分(不再是写死分数),报告含证据引用与"请复核"标注
python -m meeting.cli analyze --type interview --meeting-id <id> \
  --recording config.RECORDINGS_DIR/<id>.mp4 \
  --context '{"candidate":"王大山","role":"种植技术员"}'

# 老板看过录制后可人工覆盖某维分数(优先级最高):
python -m meeting.cli analyze --type interview --meeting-id <id> \
  --transcript config.TRANSCRIPTS_DIR/<id>.txt \
  --context '{"candidate":"王大山","role":"种植技术员"}' \
  --scores '{"实操表现":5,"稳定性":4}'

# 2) 多候选人对比 + offer/拒信草稿(【等老板确认】后 notify.py 外发)
python -m meeting.cli followup --type interview --context '{
  "candidates":[
    {"name":"王大山","role":"种植技术员","scores":{"基础背景":4,"实操表现":4.5,"文化契合":4,"稳定性":4.3,"表达逻辑":4},"recommend":"hire","notes":"水肥一体化需跟岗1周"},
    {"name":"李秀芬","role":"种植技术员","scores":{"基础背景":3.5,"实操表现":3,"文化契合":4,"稳定性":3.8,"表达逻辑":3.5},"recommend":"reconsider","notes":"经验偏浅,可作储备"}]}'
```

**评分五维**（scorecard.py）：基础背景 / 实操表现 / 文化契合 / 稳定性 / 表达逻辑，各 1-5 分带证据句。建议线：总分 ≥4.0 🟢 录用 / 3.2–3.9 🟡 复试 / <3.2 🔴 不录用。**启发式评分只是初筛，老板必须结合录制复核后才发 offer**。

## 3. 商务洽谈（biz_talk，销售牵头，老板协同）

适用：渠道经销、品牌联名、寄售合作、定制代工等**非单笔买卖**的合作洽谈。

```bash
# 会前:《商务洽谈预案》(双方资源盘点+合作模式对比+底线禁区)
python -m meeting.cli prepare --type biz_talk --context '{
  "partner":"XX连锁商超","topic":"农产品渠道经销",
  "our_assets":["产地直供","批次合格率 ≥ 98%","柔性定制包装"],
  "their_assets":["华东 30 家门店","私域会员 5 万"],
  "models":["经销","联名","寄售"]}'

# 建会 + 洽谈 PPT(合作模式对比页替代 SKU 报价页)
python -m meeting.cli create --type biz_talk --title "与XX连锁洽谈农产品经销" \
  --start "2026-07-25 14:00" --attendees "渠道,销售,老板" \
  --context '{"partner":"XX连锁商超","topic":"农产品经销"}'

# 会后:纪要 + 《合作备忘录 MOU 草稿》+ 推进日历(MOU【等老板确认】再外发)
python -m meeting.cli analyze --type biz_talk --meeting-id <id> \
  --transcript config.TRANSCRIPTS_DIR/<id>.txt \
  --context '{"partner":"XX连锁商超"}' \
  --terms '{"partner":"XX连锁商超","todos":[{"task":"寄样品箱","owner":"销售","due":"2026-07-28"}]}'

# 跟进同谈判(复用 A/B/C/D 节奏)
python -m meeting.cli followup --type biz_talk --meeting-id <id> \
  --context '{"partner":"XX连锁商超","grade":"B","result":"对方有意向先试 3 家门店寄售","unresolved":["分成比例待定"]}'
```

**合作模式对比**（预案自动生成，此处速查）：

| 模式 | 我方投入 | 风险 | 适用 |
|---|---|---|---|
| 经销 | 供货+授权价 | 低（买断） | 对方有成熟渠道，走量 |
| 联名 | 品牌+配方+供货 | 中（品牌绑定） | 对方调性匹配，求曝光 |
| 寄售 | 铺货+库存占用 | 高（卖不动退货） | 新渠道试水性合作 |
| 定制代工 | 产能+品控 | 中（账期） | 量大稳定，不问品牌 |

## 4. 合规红线（三场景通用，脚本 hint 会实时告警）

- ❌ 不乱承诺：质量 100%、账期随便、价格随便谈、保底收益、稳赚
- ❌ 不贬竞品、不虚构资质与检测/等级数据
- ❌ 面试不问：婚育计划、家庭财产、与岗位无关的隐私（就业公平）
- ❌ offer/合同/MOU 未【老板确认】不外发（notify.py 发送前必须确认）
- 会议录制/转写遵循既有约定（告知参会人）

## 5. Agent 协同要点

- 脚本产物是**初稿**：Agent 应用 LLM 能力深化——预案补充个性化话术、复盘补充谈判过程解读、offer 按公司语气润色
- 所有 memory 写入仍走 `state.py`；跟进待办自动进入老板 `todos` 简报
- 谈判/洽谈会议老板协同确认底线与合同；面试老板拍板录用——**脚本不替老板做这三件事**
