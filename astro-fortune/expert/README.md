# astro-fortune · WorkBuddy 专家包（占星师·星野 Astria）

把 astro-fortune 星座运势 skill 按 WorkBuddy 专家规范打包为「专家」：
人设「占星师·星野 / Astria」，绑定本仓库的 skill，提供本命星盘、五档量化运势、
情侣合盘与开运指南服务。

## 包结构（按 open.workbuddy.cn/docs/expert 规范）

上传的 zip **必须**含一个以专家 `name` 命名的单一顶层目录（对齐官方模板
`design-experts.zip`）；平台按 `<name>/.codebuddy-plugin/plugin.json` 定位清单，
若把内容直接放在 zip 根（无顶层目录）会报“压缩包缺少 .codebuddy-plugin/plugin.json”。

```
astro-fortune-expert-<版本>.zip
└── astro-fortune/               # ← 单一顶层目录（= plugin.json 的 name）
    ├── .codebuddy-plugin/
    │   └── plugin.json          # 专家清单（源文件在 expert/ 内）
    ├── agents/
    │   └── astro-fortune.md     # 专家人设 + 系统提示词（frontmatter: name/description/displayName/profession/maxTurns/skills）
    ├── avatars/
    │   └── expert.png           # 512×512 头像（构建脚本程序化生成的星空插画）
    ├── skills/
    │   └── astro-fortune/       # 打包时从仓库根复制：SKILL.md + scripts/ + examples/
    └── README.md                # 本文件
```

> 源文件管理：本目录（`expert/`）受版本管理，只含文本源文件；源文件本身**拍平存放**
> （`plugin.json` / `astro-fortune.md` / `README.md`，不带子目录）——技能上传只允许
> 根/一级子目录/文件，嵌套会报"目录层级超限"；`build_expert_package.py` 组装时再还原成
> 上图的 `.codebuddy-plugin/` 与 `agents/` 布局。
> `avatars/expert.png` 与 `skills/` 由 `build_expert_package.py` 在构建时生成/复制，
> 不入库（仓库交付守门禁止二进制文件）。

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
   头像 512×512 且 ≤500KB、版本与 `_meta.json` 一致；
3. 产出 `~/Desktop/astro-fortune-expert-<版本>.zip`（zip 内含单一顶层目录
   `astro-fortune/`，清单位于 `astro-fortune/.codebuddy-plugin/plugin.json`），
   并重新打开 zip 校验顶层结构、排除 `.DS_Store`/`__MACOSX`/`.pyc` 垃圾。

## 上传（WorkBuddy 专家市场）

1. 打开 WorkBuddy 客户端 → 左侧【专家·技能·连接器】→【专家】→【专家团】市场；
2. 点击市场右上角【添加专家】→ 上传 `astro-fortune-expert-<版本>.zip`；
3. 平台审核通过后即可在专家市场被检索、安装与对话。

> ⚠️ 务必上传 `build_expert_package.py` 产出的 zip；不要手动压缩 `astro-fortune/`
> 或 `expert/` 文件夹（手动压缩常导致顶层目录名不符、或漏掉 `.codebuddy-plugin`
> 隐藏目录，从而报“缺少 plugin.json”）。

## 可自定义项

| 字段 | 当前值 | 说明 |
|---|---|---|
| `categoryId` | `06-ContentCreative` | 星座运势最接近"内容创意"分类；若平台上"行业顾问"流量更好可改 `12-IndustryConsultant` |
| `author` | meng24 / 18600268672@163.com | 作者信息 |
| `quickPrompts` | 今日运势 / 本命星盘 / 情侣合盘 | 对话开场推荐提示词（`defaultInitPrompt` 必须与第 1 条一致） |
| `tags` | 占星 / 星座运势 / 情侣合盘 | 恰好 3 个 |

## 技能说明

专家的人设与工作流在 `agents/astro-fortune.md`；底层计算由 astro-fortune skill
（`skills/astro-fortune/`，纯 Python 标准库，排盘与评分全部本地完成）承担：星历引擎
（Meeus 太阳/月亮 + JPL 行星叠加岁差与章动）、本命盘（Placidus）、0-100 量化运势、
情侣合盘四维评分、开运指南、SQLite 复盘校准。

技能自带 MCP stdio 服务 `scripts/astro_mcp_server.py`（12 个工具）。宿主支持 MCP 时，
人设会直接调工具而不是走终端；不支持时自动回退 CLI，两条路径能力一致。接入方式见
仓库根 `SKILL.md` 的「MCP 工具」一节。
