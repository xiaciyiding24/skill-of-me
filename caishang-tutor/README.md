# caishang-tutor 投资者教育专员学练系统

带完整五阶 50 课原创投教课程体系的投资者教育 skill（WorkBuddy 技能包格式）。
**v3.0.0 重大定位调整**：从"财商教练"升级为"投资者教育专员"；删除所有
投资方法论内容（指数基金选基/资产配置/行情预测），保留纯投资者教育与
投资者保护内容。
当前版本：v3.1.0（2026-10-31）

## 功能全景

```
测评定级 ──► 计划确认 ──► 逐日日历 ──► 知识库落地 ──► 每日带练 ──► 考试结业
 (5题)      (30/60/90/180天)  (考试日+复习节点)  (10类适配器)  (简报+打卡)  (5题/单元+错题本+证书)
    ▲                                                            ▲    │
    └────────── ima 双向学习（发现/摄取/拓展资料）──────────────────────┘
                                        定时监督（每日催学+周报）──┘
```

- **测评定级**：5 题认知测评（现金流/应急/工具/防骗/目标五维），0-10 分映射 L1-L5 起点
- **计划与日历**：起点→L5 全程课程计划；逐日摊课+单元考试日+机动日；
  打卡后按艾宾浩斯 1/2/4/7/15 天自动排复习
- **知识库同步（10 类适配器）**：腾讯 ima（个人笔记，官方 OpenAPI 零依赖）/
  Obsidian（双链+MOC）/ 语雀 API / 思源笔记本地 API / flomo webhook / Notion API /
  本地 Markdown（飞书、印象笔记等可导入）/ SQLite / JSON / CSV（Excel、Anki 错题卡）；
  联网目标失败隔离、幂等续传
- **ima 双向学习**：从用户 ima 知识库/笔记发现并摄取投教资料（跨库聚合搜索、
  术语/课程自动关联、订阅库权限边界处理），生成新知识清单进每日简报与报告，
  并可把计划/课程/成果/新知识清单回写 ima（幂等，变更追加更新段）
- **视频快学**：每课 2 组精选搜索词 × B站/抖音/快手搜索直达
- **Word 离线学**：单元合集 / 周任务单 / 五阶全集 .docx
- **考试系统**：每单元 5 题（60 及格/80 优秀/重考换卷）、错题本、正确率、结业证书
- **监督体系**：每日简报、打卡（连续天数）、逾期分级预警、学习报告（薄弱课/预计完成日）、
  知识库同步与 ima 摄取待办提醒；`kbsync --what report` 可把报告按需入库
- **投教强化专题（v2.1.0）**：references/ 四篇——公募基金 R1-R5 产品风险等级与
  C1-C5 投资者风险承受能力及适当性匹配矩阵、指数基金分类/筛选/定投应用、
  非法集资特征与常见骗局图谱及一页式防骗自查清单、投资者保护维权渠道与纠纷调解全链路

## 快速开始

```bash
cd "D:\claude 开发\skill of me\caishang-tutor"
python scripts/assess.py --answers A,B,C,D,E        # 1. 测评定级（或交互式去掉 --answers）
python scripts/planner.py                            # 2. 计划草案（亮给用户选时长）
python scripts/planner.py --confirm --days 60        #    用户确认后落库
python scripts/calendar_gen.py                       # 3. 逐日学习日历
python scripts/kbsync.py add-target --name 我的库 --type obsidian --path "D:/ObsidianVault/投教学习"
python scripts/kbsync.py add-target --name ima笔记 --type ima
python scripts/kbsync.py sync                        # 4. 全部资料入库
python scripts/daily_brief.py --save                 # 5. 开始第一天
```

日常：`daily_brief`（每日简报）→ 学完 `checkin --lesson <key>` 打卡 →
单元末 `exam start/grade` 考试 → `report` 看进度。

从 ima 学新知识：`kb_learn.py discover --query 货币基金 --notes` 发现候选 →
`ingest --all` 摄取（术语/课程自动关联）→ 新知识清单自动进简报/报告，
`kbsync.py sync --what knowledge` 存回知识库形成闭环；`kb_learn.py quiz --id` 生成术语挖空自测卡。
详细工作流见 `SKILL.md`；知识库接入见 `references/kb-guide.md`；
定时监督模板见 `references/supervision-cron.md`。

## 目录结构

```
SKILL.md                 agent 工作流主文档
scripts/
  caishang_common.py     公共：状态管理/日期/课程查询
  assess.py              5 题测评 → L1-L5 定级
  planner.py             学习计划（草案+确认）
  calendar_gen.py        逐日日历（考试日+机动日）
  checkin.py             学习/复习打卡
  daily_brief.py         每日简报（正文+视频+复习+逾期+ima 拓展资料）
  exam.py                单元考试（出卷/判分/错题本/证书）
  kbsync.py              十类知识库适配器（联网目标失败隔离+幂等）
  kb_learn.py            ima 学习闭环（发现/摄取/课程关联/新知识清单）
  ima_client.py          ima 官方 OpenAPI 零依赖客户端（幂等写入/分块/节流）
  http_util.py           零依赖 HTTP 工具（ima/语雀/思源/flomo 共用）
  word_export.py         Word 学习资料（python-docx）
  report.py              学习报告（含 ima 新知识统计/同步提醒）
  supervise.py           监督检查（定时任务调用）
  course_data_*.py       课程数据模块：五阶50课 + 术语表45 + 题库100 + 视频引导（course_data___init__ 为加载器）
references/              知识库接入指南（含 ima 学习闭环）/ 定时监督模板 / 投教强化专题四篇
templates/               报告/证书模板片段
tests/                   全量测试（runtests.py 驱动）
workspace/               默认用户状态目录（state.json，可 --workspace 换位置）
outputs/verify_v2/       ima 双向学习真实验证样例（已同步到 ima 的 state 记录）
```

## 依赖

- Python 3.8+，标准库即可运行全部核心功能（ima/语雀/思源/flomo 适配器零第三方依赖）
- `pip install python-docx` —— Word 导出
- `pip install requests` —— 仅 Notion 同步需要（+环境变量 NOTION_TOKEN）
- ima 凭证：环境变量 `IMA_OPENAPI_CLIENTID`/`IMA_OPENAPI_APIKEY` 或
  `~/.config/ima/{client_id,api_key}`（ima.qq.com/agent-interface 获取）

## 测试

```bash
python runtests.py          # 离线全量（111 例，含 ima 双向学习回归与交付守卫，全绿才算改完）
```

## 升级记录

- **v2.1.0**（投教强化轮）：新增 references/ 四篇投教专题——
  ① `risk-level-suitability.md`：公募基金 R1-R5 产品风险等级、C1-C5 投资者风险
  承受能力、适当性匹配矩阵与超风险购买程序、销售适当性四环节；
  ② `index-fund-guide.md`：指数基金分类（宽基/行业/策略加权）、运作原理与
  跟踪误差、五看筛选指标、定投与止盈再平衡；
  ③ `anti-fraud-checklist.md`：非法集资六大特征、常见骗局图谱速查、四查两问
  甄别法、一页式防骗自查清单、被骗后应急动作；
  ④ `investor-protection.md`：法规框架、信息披露要求、维权渠道阶梯
  （12386 等）、纠纷调解机制、典型侵权情形与投诉材料清单；
  SKILL.md 新增「强化知识引用」章节 + 新增 test_v210 回归。
- **v2.0.0**（ima 双向学习轮）：
  - **ima 适配器**：`http_util.py` + `ima_client.py`——官方 OpenAPI 零依赖客户端
    （小写头直发、凭证三级回退、限频 20002 节流、单次写入超限自动分块、
    note_id+哈希幂等写入：未变跳过/变更追加更新段）；
  - **从 ima 学**：`kb_learn.py`——跨全部知识库聚合发现（搜索不稳定容错）、
    正文摄取（个人笔记/网页可读；订阅库 220030 平台权限边界自动识别并给行动建议）、
    术语/课程自动关联（保守阈值+人工校正）、复习标记、新知识清单渲染；
  - **存回知识库**：kbsync 新增 ima/语雀/思源/flomo 四适配器（幂等原地更新、
    失败隔离、部分失败退出码 1）+ `knowledge` 内容项；daily_brief 接入
    「ima 拓展资料」，report/supervise 接入新知识统计与同步提醒；
  - 实测验证：真实账号全链路（发现 67 候选→摄取→自动关联 l2_05/l1_08→
    计划/日历/新知识清单/50 课回写 ima 笔记→重跑幂等 unchanged）。
- **v1.1.0**（测试优化升级）：修复 7 处潜伏缺陷——① Obsidian MOC 完成标记 ✅ 死代码；
  ② 重考再错同题错题本堆重复条目（现合并并计 attempts）；③ 连续天数中断后展示不归零、
  监督"今天还没打卡"预警失效（新增 effective_streak 展示口径）；④ 结业证书平均分把通过后
  刷分重考累加（改每单元取最佳及格分）；⑤ assess 已有画像时 --answers 静默覆盖（需 --retake）；
  ⑥ 未学课程可打复习卡（加守卫）；⑦ 每日简报防坑尾注缺核心反诈条款。健壮性：状态/文本原子写入、
  state.json 损坏容错、11 脚本字节码防护；新增 test_v110（11 例）与 test_delivery_guard（7 例）；
  交付守卫拦下 outputs/demo 残留 .docx（移出包），并用修复版脚本重生成样例知识库同步。
- **v1.0.0**：首发。

## 合规声明

本 skill 是投资者教育内容，不构成投资建议；历史案例不代表未来收益；
涉及具体产品决策时请回到课程方法论（适当性/风险匹配/官方核验）。

## WorkBuddy 技能包规范合规（v3.1.0）

依据 open.workbuddy.cn/docs/skill 完成规范合规升级，教学工作流不变：

- SKILL.md frontmatter 补齐必填字段 `author`，新增 `examples_zh` / `examples_en` 各 3 例（市场详情页【试试这样用】展示）
- `description` 重构为「用途 + 触发词 + 能力 + 合规边界」结构（规范要求 description 写清用途和触发词）
- `references/` 引用统一为 `@references/xxx.md` 规范格式；`templates/` 沿用路径引用
- 正文骨架对齐规范示例「当用户需要做 XX 时，按以下步骤执行」
- 版本统一 3.1.0（SKILL.md frontmatter / 正文标题 / _meta.json / README 四处同步，修复 v3.0.1 版本漂移）
- SKILL.md 只保留 AI 执行内容，开发者维护章节移至本 README「开发者」章节
- 新增 `build_skill_package.py` 与 `tests/test_v310.py`（规范回归守护）

打包发布：`py -3.14 build_skill_package.py`，产物为技能目录旁的
`caishang-tutor-v{版本}.zip`，内含 `SKILL.md + references/ + scripts/ + templates/ + README.md`。

## 开发者

- 课程正文在 `scripts/course_data_content_l1~l5.py`（源自《投教系统知识库》，
  v3.0.0 已重命名为投资者教育方向），改内容改这里；术语表在 `course_data_glossary.py`；
  题库在 `course_data_question_bank.py`（每课 1 单选+1 判断）；资料搜索词在
  `course_data_video_guide.py`（平台改版只改 PLATFORMS 模板）。
- ima 对接层：`scripts/http_util.py`（零依赖 HTTP）→ `scripts/ima_client.py`
  （官方 OpenAPI 客户端：小写头/幂等写入/分块/限频节流）→ `scripts/kb_learn.py`
  （学习闭环）与 `scripts/kbsync.py` 的 ima 适配器（回写）。订阅库 220030 权限边界、
  搜索不稳定聚合容错、limit≤20 等约束均已内置。
- 测试：`py -3.14 -m pytest tests -q`（116+ 例，含 ima 双向学习回归、交付守卫与规范回归，全绿才算改完）。
