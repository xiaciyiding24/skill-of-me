# Offer 尽调 · 求职避雷调查官（Skill 包）

当前版本：**1.5.1**（按 WorkBuddy 技能包官方规范重构：`references/` + `scripts/` + `templates/`）

面向**校招与社招求职者**的单位背景调查技能：查拖欠压薪、996/007、职场 PUA、恶意裁员、
风险转嫁、仲裁高发、HR 套方案、虚假招聘等，逐条挂证据与出处，数据不足如实标注。

> 核心立场：**"没查到"不等于"没有问题"。** 被登录墙和反爬挡住的渠道会原样出现在报告里。

## 技能包结构

```
employer-vetting/                  # 根目录（zip 顶层单一目录）
├── SKILL.md                       # 技能定义（官方 frontmatter + 指令正文，必须）
├── README.md / CHANGELOG.md
├── build_skill_package.py         # 构建与校验（不入包）
├── references/                    # 二级目录：参考资料（AI 读取的只读上下文）
│   ├── knowledge-base.md          # 知识库导航（@references/knowledge-base.md）
│   └── *.json                     # 风险分类、平台表、法条、薪酬基准、单位类型
├── scripts/                       # 二级目录：可执行脚本（Bash 调用）
│   ├── mcp_server.py              # MCP 入口，stdio JSON-RPC，25 工具
│   ├── analysis.py / output.py / workflows.py   # 聚合层
│   ├── *.py                       # 引擎模块（models/utils/pipeline/…）
│   ├── config.json / requirements.txt / pytest.ini
│   └── run_tests.py / clean.py
├── templates/                     # 二级目录：模板文件
│   ├── report-template.md         # 报告章节结构
│   └── checklist-template.md      # 核查清单结构
└── tests/                         # 二级目录：离线回归测试 + 技能包规范守卫
```

> 所有文件最多位于「根目录/二级目录/文件」；禁止三级及以上嵌套。

## 快速开始

```bash
# 1) 依赖（可选：仅第②层直连抓取需要 requests）
pip install -r scripts/requirements.txt

# 2) 进入脚本目录（脚本命令均以 scripts/ 为工作目录）
cd scripts

# 3) 离线背调：只用你贴回的材料复算
python -c "from pipeline import run; print(run('帮我背调某某科技有限公司', layers=('manual',), pasted_texts=['22 点才下班，加班费一分钱没有'], formats=['dialog','markdown'])['dialog'])"

# 4) MCP Server（stdio JSON-RPC，25 工具）
python mcp_server.py
python mcp_server.py --selftest

# 5) 测试与清理（上传前必跑）
python run_tests.py
python clean.py --check

# 6) 回到技能根打包，zip 保存到上一级 skill of me 目录
cd ..
python build_skill_package.py
```

## 能力一览

| 模块 | 内容 |
|---|---|
| 三种范围 | 单一公司 / 地区×行业整类扫描（综合分强制 0） / 多家横纵对比 |
| 三层采集 | 外部 MCP 桥 → 内置直连抓取 → 可点开的检索式与人工回填清单 |
| 风险维度 | 13 项负面 + 5 项正面；命中分强/中/弱，否定窗口与疑问句检查 |
| 评分 | `100 × (1 − exp(−0.55 × Σ置信度加权命中))`，A–E 五级；风险转嫁与经营合规风险一票否决 |
| 单位类型 | 17 类主体 + 编制/备案制/合同制/派遣/外包/规培等身份；只改解读口径，不改分数 |
| 五个专项 | 工时加班、薪酬核验、招聘真实性、口碑主题、纵向时间线 |
| 交付 | 对话框分级摘要、Markdown / HTML / CSV，附面谈反问清单与维权渠道 |

覆盖 36 个渠道：招聘平台 9、自媒体 7、论坛 7、权威公示源 8、搜索引擎 5。

## MCP 工具（25 个）

全流程 `run_vetting`、`quick_verdict`、`render_report`、`dialog`；采集 `collect_evidence`、`build_checklist`、`mcp_sources`；规则与评分 `scan_text`、`score_evidence`；专项 `analyze_overtime`、`analyze_salary`、`analyze_recruitment`、`analyze_reviews`、`analyze_turnover`；对比 `compare_evidence`、`timeline_evidence`；知识层 `list_dimensions`、`list_platforms`、`legal_reference`、`minimum_wage`；单位类型 `unit_types`、`unit_playbook`、`identify_unit_type`；台账与自检 `evidence_ledger`、`health_check`。

协议是行分隔 JSON-RPC 2.0，stdout 只走协议帧，诊断日志走 stderr。

## 配置与数据边界

- 只读知识库在 `references/`；运行期台账、缓存与导出文件默认落系统临时目录，不写回技能包。
- `EMPLOYER_VETTING_DATA_DIR` / `EMPLOYER_VETTING_EXPORT_DIR` 可重定向运行期目录。
- `EMPLOYER_VETTING_MCP_COMMAND` / `_NAME` / `EMPLOYER_VETTING_MCP_ENV_*` 用于注册外部 MCP 源；密钥只走环境变量。
- 请求间隔随机 2~6 秒，命中反爬即停并如实报 `blocked`，不硬闯、不冒充空结果。
- `anti_fabrication.rules`：不编金额、日期、案号、法条号、参保人数与薪资分位；报告只陈述事实与出处。

## 打包

```bash
python build_skill_package.py          # → ../employer-vetting-skill-<版本>.zip
python build_skill_package.py --verify # 只校验已存在的 zip
```

zip 顶层为单一 `employer-vetting/` 目录，内含 `SKILL.md`、`references/`、`scripts/`、
`templates/` 与 `tests/`，不含专家配置、头像或任何二进制，且所有文件均在两级目录以内。
构建前自动校验官方 frontmatter 字段、子资源目录、目录深度、版本链、工具数对账与二进制白名单；
构建后重开 zip 终检。

## 免责

输出是**风险信号分级**，不是"这公司好不好"的道德裁决，也不是法律意见。
数据来源为公开渠道与用户提供的材料；涉及维权时效等硬期限请咨询 12333 或律师。
