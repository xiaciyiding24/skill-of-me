# caishang-tutor · WorkBuddy 专家包（投教专员·小满 InvestorEdu）

把 caishang-tutor 投资者教育学练系统 skill 按 WorkBuddy 专家规范打包为「专家」：
人设「投教专员·小满 / InvestorEdu」，绑定本仓库的 skill，提供**纯投资者教育
与投资者保护**服务——五阶 50 课带学（测评定级 → 个性化计划 → 逐日日历 →
每日带练 → 单元考试 → 结业证书）与四篇投保强化专题（适当性披露阅读、
信息披露阅读、防骗自查、维权保护）。

## v3.0.0 重大定位调整（与 v2.x 不兼容）

| v2.x 财商教练 | v3.0.0 投教专员 |
|---|---|
| 教"指数基金怎么选" / "定投止盈" | 不教产品选择；引导到持牌投资顾问 |
| 教"风险等级匹配"（R 等级 ↔ C 等级） | 教"风险等级披露义务"（机构必须告诉你什么） |
| 关键词含"基金/定投/指数" | 关键词改为"投教/权益/维权/披露/防骗/调解" |
| `references/index-fund-guide.md` | **已删除**（产品选择方法论） |
| `references/disclosure-reading.md` | **新增**（信息披露阅读指南） |
| `references/risk-level-suitability.md` | 重新定位：从"匹配"改为"披露阅读" |

**核心承诺**：本专家不推荐具体标的、不输出投资策略、不预测市场。
教的是**方法论与权利**——投资者权益、风险认识、信息披露、维权渠道、纠纷调解、
官方信息源核验。

## 包结构（按 open.workbuddy.cn/docs/expert 规范）

上传的 zip **必须**含一个以专家 `name` 命名的单一顶层目录（对齐官方模板
`design-experts.zip`）；平台按 `<name>/.codebuddy-plugin/plugin.json` 定位清单，
若把内容直接放在 zip 根（无顶层目录）会报"压缩包缺少 .codebuddy-plugin/plugin.json"。

```
caishang-tutor-expert-<版本>.zip
└── caishang-tutor/               # ← 单一顶层目录（= plugin.json 的 name）
    ├── .codebuddy-plugin/
    │   └── plugin.json           # 专家清单（v3.0.0 重写：投教/投保导向）
    ├── agents/
    │   └── caishang-tutor.md     # 专家人设 + 系统提示词（v3.0.0 重写：投教专员）
    ├── skills/
    │   └── caishang-tutor/       # 打包时从仓库根全量复制（见下）
    └── README.md                 # 本文件
```

> ⚠️ v3.0.0 删除 `avatars/` 目录（平台禁止二进制上传；plugin.json 头像改为 emoji 🛡️）。

`skills/caishang-tutor/` 完整包含 skill 的全部内容，不遗漏任何课程与功能：

```
SKILL.md            agent 工作流主文档（v3.0.0 重写：定位变化/官方信息源章节）
scripts/            23 个脚本：七流程 CLI + 五阶 50 课课程数据 + 100 题题库
                    + 45 词条术语表 + 资料引导 + ima 官方 OpenAPI 客户端
references/         kb-guide.md / supervision-cron.md + 投教强化专题四篇
                    （risk-level-suitability / disclosure-reading / anti-fraud-checklist / investor-protection）
templates/          coach-scripts.md 教练话术模板
tests/              全量测试（runtests.py 驱动，含交付守卫与 v3.0.0 回归）
conftest.py / pytest.ini / requirements.txt / runtests.py
README.md / _meta.json
```

> ⚠️ v3.0.0 references 变更：
> - ❌ 删除 `references/index-fund-guide.md`（产品选择方法论）
> - ✅ 新增 `references/disclosure-reading.md`（信息披露阅读指南）
> - 🔄 调整 `references/risk-level-suitability.md`：从"风险等级匹配"改为
>   "适当性披露阅读"，只讲披露义务，不评判产品选择

## 构建

在仓库根目录执行：

```bash
python build_expert_package.py
```

脚本会：

1. 组装包结构到临时目录（plugin.json / agents / README 源文件 + 全量复制 skill）；
2. 按平台规范自检：`name` 格式、`expertType=agent`、`tags` 恰好 3 个、
   `quickPrompts` 恰好 3 条、`defaultInitPrompt === quickPrompts[0]`、
   `displayDescription.zh` 40-50 字、`agents=[agentName]` 且对应 md 存在、
   `skills` 路径存在、版本链一致、课程完整性（50 课、100 题、45 词条）、
   迁移完整性（SKILL.md / scripts×23 / references / templates / tests 全部在包内）；
3. 产出 `D:\claude 开发\专家包\caishang-tutor-expert-<版本>.zip`（zip 内含
   单一顶层目录 `caishang-tutor/`，清单位于
   `caishang-tutor/.codebuddy-plugin/plugin.json`），并重新打开 zip 校验
   顶层结构、目录深度、排除 `.DS_Store`/`__MACOSX`/`.pyc`/二进制图片。

## 上传（WorkBuddy 专家市场）

1. 打开 WorkBuddy 客户端 → 左侧【专家·技能·连接器】→【专家】→【专家团】市场；
2. 点击右上角【创建专家】/【我的专家】→ 上传 `caishang-tutor-expert-<版本>.zip`；
3. 平台解析通过、审核上架后，用户即可在专家市场检索、召唤与对话。

> ⚠️ 务必上传 `build_expert_package.py` 产出的 zip；不要手动压缩
> `caishang-tutor/` 或 `expert/` 文件夹（手动压缩常导致顶层目录名不符、
> 或漏掉 `.codebuddy-plugin` 隐藏目录，从而报"缺少 plugin.json"）。
>
> ⚠️ 上传前请确认 zip 内**无二进制文件**（无 `.png`/`.jpg`/`.pyc` 等），平台
> 扫描会拦截。`avatars/` 目录已删除，头像改为 plugin.json 中的 emoji `🛡️`。

## 可自定义项

| 字段 | 当前值（v3.0.0） | 说明 |
|---|---|---|
| `version` | `3.0.0` | 重大定位调整，主版本升级 |
| `categoryId` | `08-FinanceInvestment` | 金融投资分类（投教/投保目标用户集中） |
| `author` | meng24 / 18600268672@163.com | 作者信息 |
| `displayName` | InvestorEdu·Xiaoman / 投教专员·小满 | 专家市场展示名 |
| `avatar` | `🛡️` | emoji 头像（v3.0.0 删除 PNG 二进制） |
| `quickPrompts` | 了解权利 / 识别骗局 / 投诉维权 | 开场推荐提示词（投教/投保导向） |
| `tags` | 投资者教育 / 投资者保护 / 权益认知 | 恰好 3 个（移除"基金投资"） |

## 专家与技能说明

- 专家人设与工作流在 `agents/caishang-tutor.md`（v3.0.0 重写）：
  - 角色从"财商教练"重塑为"投教专员"
  - 明确列出 v3.0.0 不再提供的内容（产品选择/资产配置/行情预测等）
  - 强化 4 篇投保专题 + 8:30 闹钟 + 官方信息源导航
  - 表达风格与边界安全（**6 项强约束合规边界**：不荐标的/不给策略/不预测市场）
- 底层内容与计算由 caishang-tutor skill（`skills/caishang-tutor/`，纯 Python
  标准库、离线）承担：五阶 50 课原创课程（约 520 分钟正文）、100 题题库、
  45 词条术语表、艾宾浩斯复习调度、十类知识库同步、ima 官方 OpenAPI
  双向学习、Word 离线资料、单元考试与结业证书、监督催学。

## 边界声明（v3.0.0 加强）

**本专家不构成投资建议**。具体边界：

- ❌ 不推荐具体标的（不荐股/不荐基/不给目标价）
- ❌ 不输出投资策略（不给仓位/不给配置/不给买卖时点/不给止盈止损）
- ❌ 不预测市场（不预测行情/不评价个股买卖时点）
- ✅ 教方法论：风险披露义务、信息披露阅读、防骗识别、维权路径、纠纷调解
- ✅ 教权利：投资者权益清单、官方信息源核验、投诉路径、举证要点

如用户需要投资顾问服务，建议咨询持牌投资顾问；如涉及诈骗，请引导
报警 110 / 96110 反诈专线并申请紧急止付。