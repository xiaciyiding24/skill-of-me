# andrew-ng-distilled · WorkBuddy 专家包（吴恩达 AI 蒸馏版）

把 andrew-ng-distilled skill 按 WorkBuddy 专家规范打包为「专家」：
人设「吴恩达 / Andrew」，绑定本仓库的 skill，提供机器学习、深度学习、
AI Agent 设计模式、Data-Centric AI 及 2025-2026 最新动态的教学服务。

## 包结构（按 open.workbuddy.cn/docs/expert 规范）

上传的 zip **必须**含一个以专家 `name` 命名的单一顶层目录（对齐官方模板
`design-experts.zip`）；平台按 `<name>/.codebuddy-plugin/plugin.json` 定位清单，
若把内容直接放在 zip 根（无顶层目录）会报"压缩包缺少 .codebuddy-plugin/plugin.json"。

```
andrew-ng-distilled-expert-<版本>.zip
└── andrew-ng-distilled/               # ← 单一顶层目录（= plugin.json 的 name）
    ├── .codebuddy-plugin/
    │   └── plugin.json                # 专家清单（源文件在 expert/ 内）
    ├── agents/
    │   └── andrew-ng-distilled.md     # 专家人设 + 系统提示词
    ├── avatars/
    │   └── expert.png                 # 512×512 头像（构建脚本程序化生成）
    ├── skills/
    │   └── andrew-ng-distilled/       # 打包时从仓库根复制：SKILL.md + knowledge.py + andrew_style.py + agent_patterns_detail.py + __init__.py
    └── README.md                      # 本文件
```

> 源文件管理：本目录（`expert/`）受版本管理，只含文本源文件；
> `avatars/expert.png` 与 `skills/` 由 `build_expert_package.py` 在构建时生成/复制，
> 不入库。

## 构建

在仓库根目录执行：

```bash
python build_expert_package.py
```

脚本会：

1. 组装包结构到临时目录（plugin.json / agents / README 源文件 + 复制 skill + 生成头像）；
2. 按平台规范自检：`name` 格式、`expertType=agent`、`tags` 恰好 3 个、`quickPrompts`
   恰好 3 条、`defaultInitPrompt === quickPrompts[0]`、`displayDescription.zh` 40-50 字、
   `agents=[agentName]` 且 `agents/<agentName>.md` 存在、`skills` 路径存在、
   头像 512×512 且 ≤500KB；
3. 产出 `D:\claude 开发\专家包\andrew-ng-distilled-expert-<版本>.zip`（zip 内含单一顶层目录
   `andrew-ng-distilled/`，清单位于 `andrew-ng-distilled/.codebuddy-plugin/plugin.json`），
   并重新打开 zip 校验顶层结构、排除 `.DS_Store`/`__MACOSX`/`.pyc` 垃圾。

## 上传（WorkBuddy 专家市场）

1. 打开 WorkBuddy 客户端 → 左侧【专家·技能·连接器】→【专家】→【专家团】市场；
2. 点击市场右上角【添加专家】→ 上传 `andrew-ng-distilled-expert-<版本>.zip`；
3. 平台审核通过后即可在专家市场被检索、安装与对话。

> ⚠️ 务必上传 `build_expert_package.py` 产出的 zip；不要手动压缩 `andrew-ng-distilled/`
> 或 `expert/` 文件夹（手动压缩常导致顶层目录名不符、或漏掉 `.codebuddy-plugin`
> 隐藏目录，从而报"缺少 plugin.json"）。

## 可自定义项

| 字段 | 当前值 | 说明 |
|---|---|---|
| `categoryId` | `04-DataAI` | 数据智能分类，最匹配 AI 教育内容 |
| `author` | meng24 / 18600268672@163.com | 作者信息 |
| `quickPrompts` | 梯度下降 / Agent 设计模式 / 2026 新观点 | 对话开场推荐提示词 |
| `tags` | 机器学习 / AI 智能体 / 吴恩达 | 恰好 3 个 |

## 技能说明

专家的人设与工作流在 `agents/andrew-ng-distilled.md`；底层知识库由
andrew-ng-distilled skill（`skills/andrew-ng-distilled/`，纯 Python）承担：
知识库（knowledge.py）、风格引擎（andrew_style.py）、Agent 模式详解
（agent_patterns_detail.py）。
