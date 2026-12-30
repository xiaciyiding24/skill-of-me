# how-to-live-better-guide

《高性价比人生指南》本地知识库技能。把 675 条人生决策建议内嵌到本地，AI 回答「该不该做、值不值、怎么选、先做什么、犯不犯法」时先查条目再答，每条注明出处（第几节第几条），不凭记忆编数字。

> **合规定位**：本包是面向普通公民的法务与健康风险防范知识，用途是帮人守法、避险、维权。涉法条目一律是「不要做／踩了会怎样」的普法口径，不提供任何可操作的违法手法、器具规格或入罪数额门槛。正文为上游开源作品的合规删节改写版（见文末「来源与许可」）。

## 内容

- `SKILL.md` — 技能入口与方法论（怎么定位、怎么排序、怎么写答复、边界）
- `book/` — 34 章正文（675 条，合规删节改写版，条目编号、六字段、出处齐全，含成本/说人话/收益/证据等级/来源/备注）
- `docs/` — 9 篇长文（结婚划不划算、家庭应急装备清单、被裁了之后先做什么 等）
- `references/README-upstream.md` — 上游 README（问题→章节对照表）
- `scripts/kb_search.py` — 纯 stdlib 检索脚本（search / get / chapters / filter / stats / docs / dsearch / dget / version）
- `scripts/mcp_server.py` — MCP Server（stdio 行分隔 JSON-RPC，9 个工具）
- `scripts/build_index.py` — 可选：生成 `references/_index.json` 并校验解析
- `tests/` — 完整性、检索、MCP 端到端测试（共 69 项）

## 用法

```bash
cd scripts
python kb_search.py search 担保 借钱      # 关键词检索
python kb_search.py get 8.17              # 取第 8 节第 17 条
python kb_search.py filter --ratio 极高    # 114 条性价比极高
python kb_search.py filter --lens 人身自由 # 口径别名自动归一；参数认不出会退出码 2 并列出可用值
python kb_search.py stats                 # 统计
python kb_search.py docs                  # 9 篇长文一览
python kb_search.py dsearch 离婚 冷静期    # 长文分节检索，返回命中的整节
python kb_search.py dget 结婚 --section 退出成本  # 按名字取长文，可只取相关节
python kb_search.py version --json        # 版本与库规模（脚本实时解析）
```

MCP server（在支持 MCP 的客户端里注册 `scripts/mcp_server.py`）提供：
`search_items` / `get_item` / `list_chapters` / `filter_items` / `stats` / `get_methodology` / `search_docs` / `get_doc` / `list_docs`。
参数没认出来时回 `ok:false` + `invalid` + `need`，不会用一片假的 0 条冒充"书里没写"。

## 测试

```bash
python tests/test_integrity.py   # 9 项：675 条、六字段、标签合法、长文解析、统计对得上上游
python tests/test_kb_search.py   # 39 项：检索/取条/筛选/统计/长文分节检索/参数校验/CLI
python tests/test_mcp_server.py  # 21 项：子进程端到端，含长文工具，stderr 无污染
```

## 来源与许可

正文取自 [github.com/eternity4719/HowToLiveBetter](https://github.com/eternity4719/HowToLiveBetter)，CC BY 4.0。本技能的脚本与测试为新增，MIT。数据快照：见 `book/` 当前内容（上游持续更新，可用 `git pull` 比对后重新复制）。

**合规删节改写说明**：为符合内容安全要求，本包在保留全部条目编号、六字段结构、交叉引用、统计口径与出处的前提下，对少数高风险条目（涉政治与暴恐、涉黄、武器与管制器具规格、网络犯罪手法、器官与人口买卖等）做了删节改写——去掉可操作的违法手法、器具参数和入罪数额门槛，只保留「这一行为的法律性质与后果」的普法结论。CC BY 4.0 允许在署名前提下改写。改写后条目总数（675）、章节数（34）、长文数（9）及证据等级、性价比分布均不变，`tests/test_integrity.py` 照常通过。
