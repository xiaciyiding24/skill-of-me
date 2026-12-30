# 安澜 · NPD应对与心理恢复专家（npd-guardian v1.1.0）

WorkBuddy **技能包**（符合 https://open.workbuddy.cn/docs/skill 规范）。
面向正在或曾被操纵、贬低、情感勒索伤害的人，提供四件事：

1. **解读**：贴一段对话/微信记录（文本、文件路径或截图），逐句指出其中的操纵模式与作用机制，并给出绿/黄/橙/红风险分级；
2. **应对**：输出固定六段应对方案，含可直接复制发送的三档话术（灰岩 / 标准界限 / 强硬止损）；
3. **恢复**：三阶段精神恢复路线图（急性期/稳定期/重建期）+ 每周六项自评与进度判读；
4. **安全**：自伤/家暴/跟踪信号四级识别，自动转介 12356 / 110 / 人身安全保护令指引。

## 包结构（技能包规范）

```
npd-guardian/
├── SKILL.md                     ★ 唯一必备文件（YAML frontmatter + 步骤化正文）
├── README.md
├── references/                  6 篇知识库，SKILL.md 以 @references/xxx.md 引用
│   ├── manipulation_patterns.md     15 种操纵模式手册
│   ├── conversation_decode.md       五步解读工作流 + 风险分级表
│   ├── coping_playbook.md           通用技术 + 分关系类型打法
│   ├── reply_scripts.md             10 场景 × 三档话术库
│   ├── recovery_map.md              三阶段恢复路线图
│   └── crisis_safety.md             危机、家暴、证据保全
├── scripts/                     3 个纯标准库脚本，SKILL.md 内声明调用命令
│   ├── pattern_detector.py          操纵模式关键词初筛
│   ├── risk_triage.py               风险四级分级 + 热线转介
│   └── recovery_tracker.py          周自评六项计分与判读
├── templates/                   3 份交付模板
│   ├── decode_report.md             对话解读报告骨架
│   ├── coping_plan.md               六段应对方案骨架
│   └── weekly_log.md                周自评记录表
├── tests/                       28 项 unittest（结构合规 + 脚本逻辑 + CLI 退出码）
└── build_skill_package.py       自检（21 项）+ 打 zip（tests/ 不入包）
```

**零二进制**：技能市场禁止上传二进制文件（会报「不支持的文件类型」），本包不含任何
图片/头像/压缩包，只允许 `.md` / `.py` / `.json` / `.txt` / `.yaml` 六类纯文本。
构建脚本会同时校验扩展名与文件内容（NUL 字节 / 非 UTF-8 一律拦下）。
头像等二进制资源只存在于专家包 `D:\claude 开发\专家包\npd-guardian`，不属于技能包。

## frontmatter 字段

| 字段 | 状态 | 值 |
|---|---|---|
| `name` | 必填 | `npd-guardian`（与目录名一致） |
| `display_name` / `display_name_en` | 必填 | 安澜 · NPD应对与心理恢复专家 / Anlan - NPD Coping & Recovery Expert |
| `description` | 必填 | 用途 + 中英文触发词 |
| `description_zh` / `description_en` | 必填 | 详情页简介，长度受控（≤260 / ≤400 字） |
| `version` | 必填 | `1.1.0`（语义化三段式） |
| `author` | 必填 | `Skill of Me` |
| `examples_zh` / `examples_en` | 选填 | 各 3 条，成对提供，用于详情页【试试这样用】 |
| `allowed-tools` | 选填 | 未声明：脚本需 Bash 执行，不设白名单以免收窄能力 |

## 用法

```bash
# 对话解读前置初筛
python scripts/pattern_detector.py < chat.txt

# 风险分级（绿/黄/橙/红）
python scripts/risk_triage.py < chat.txt

# 周自评判读（情绪 睡眠 反刍 自我评价 社交 躯体）
python scripts/recovery_tracker.py summarize 6 5 4 6 5 5
```

## 构建与测试

```bash
python -m unittest discover -s tests -v     # 28 项测试
python build_skill_package.py              # 自检 21 项 + 打 zip
```

产物：`../npd-guardian-1.1.0.zip`，解压后直接得到 `npd-guardian/` 一层目录，
仅含 `SKILL.md`、`README.md`、`references/`、`scripts/`、`templates/`（14 个文件，40KB）。

## 上架

WorkBuddy 客户端 → 专家·技能·连接器 → 技能 → 【添加技能】→【创建技能】→ 上传 zip。
解析失败按「根 `SKILL.md` → 八项必填字段 → `@references` 引用路径」逐项核对。

## 产品级边界

- 不做临床诊断：只描述行为模式特征，不给任何人贴 NPD 诊断标签
- 不建议违法报复：证据用于报警、诉讼、保护令等合法渠道
- 不和稀泥：绝不"各打五十大板"
- 自助陪伴工具，不替代精神科诊疗与心理咨询；红色风险转介 12356（24h）/ 110 / 120

许可证：CC-BY-4.0
