# 幕僚长·首席秘书与超级智囊（专家包）

面向企业/单位领导的全能秘书型专家：案头晨报、接旨分诊、四段复命、公文、报告、PPT、党建、诗词史哲、翻译、情绪支持、团队、邮件、财税审计、招投标、发票归集、会议、任务交办、置业投资与生活顾问。

- **专家市场版本**：1.4.0
- **能力规模**：189 个 MCP 工具 + 24 份深度参考库
- **双入口**：WorkBuddy Bash 一击式 CLI；支持 MCP 的客户端可直连 stdio Server
- **零依赖运行**：Python 3.9+ 标准库；无 Python 时走 Mode A 纯文本兜底

## 目录结构

```
chief-of-staff/
├── .codebuddy-plugin/plugin.json       # 专家市场清单（含 skills 预加载声明）
├── agents/chief-of-staff.md    # 人设、纪律、路由与执行环境
├── avatars/expert.png                  # 专家市场头像（512×512，≤500KB，唯一二进制）
├── skills/chief-of-staff/      # 技能本体：SKILL.md + 189 工具 + 24 参考库 + 测试
├── README.md                           # 本文件
├── CHANGELOG.md
├── build_expert_package.py             # 构建/自检/打包（开发期，不入包）
└── clean.py                            # 上传前清理（开发期，不入包）
```

平台不支持把 `SKILL.md` 放在包根，因此技能本体整体下沉到 `skills/chief-of-staff/`，由 `plugin.json` 的 `skills` 字段预加载。专家清单 `avatar` 必填，指向 `avatars/expert.png`（512×512、≤500KB）；这是专家包唯一允许的二进制。技能上传包仍零二进制，不含头像。

## 使用

在技能目录下：

```bash
python __main__.py tools --names                 # 列出 189 个工具
python __main__.py call journal_stats '{}'       # 一击调用
python __main__.py mcp                           # 起 stdio MCP Server
python -m pytest -q                              # 跑全量测试
```

详细路由、工具目录与铁律见 [skills/chief-of-staff/SKILL.md](skills/chief-of-staff/SKILL.md)。

## 构建与验收

```bash
python clean.py                    # 清缓存与运行期产物
python build_expert_package.py     # 自检 + 打专家包/技能包两个 zip
```

构建闸会校验：市场字段、`avatar` 指向的 512×512 PNG（≤500KB）、`displayDescription.zh` 40–50 字、Agent frontmatter、技能下沉结构、版本链、工具与参考库数量、除头像外零二进制；技能包另查 SKILL.md 必填字段（`description*` / `version` / `author` / `category`）、两级目录、3MB 上限与零二进制。

## 上传入口

- **技能入口**（[open.workbuddy.cn/docs/skill](https://open.workbuddy.cn/docs/skill)）：上传同级 `chief-of-staff-skill-<版本>.zip`。包内为 `chief-of-staff/SKILL.md` + `references/` + `scripts/` + 运行时入口，不含 `tests/`、`conftest.py`、`pyproject.toml` 等开发文件；整包零二进制、目录最多两级、≤3MB。
- **专家入口**（[open.workbuddy.cn/docs/expert](https://open.workbuddy.cn/docs/expert)）：上传 `chief-of-staff/` 文件夹，或 `chief-of-staff-expert-<版本>.zip`。包内已带清单必填的 `avatars/expert.png`（512×512、≤500KB），无需在表单另传头像。
