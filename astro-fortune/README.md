# astro-fortune 星座运势预测

输入出生年月日（可选时辰）与出生地，输出太阳/月亮/上升星座、本命星盘与
**今日/本周/本月/未来半年/全年**五档量化运势（0-100 分 + 置信度）；支持**情侣合盘**
（双人交叉相位 × 亲密/沟通/稳定/激情四维评分 + 元素化学）；附开运指南
（守护石/幸运色/幸运数字/开运方位），并可同步至 ima、dify、Obsidian 等 11 类知识库。
排盘与评分全部本地计算（纯 Python 标准库）；另提供 12 个 stdio MCP 工具，支持 MCP 的
客户端里不用经终端。

> 娱乐与文化参考用途，不构成医疗、法律、投资或任何现实决策依据。

## 快速开始

```bash
cd scripts
python astro_cli.py analyze --name 张三 --birth 1990-05-20 --time 14:30 --city 北京
python astro_cli.py daily --name 张三 --birth 1990-05-20 --time 14:30 --city 北京   # 今日速递
python astro_cli.py synastry --birth-a 1990-05-20 --city-a 北京 --birth-b 1992-11-03 --city-b 上海  # 情侣合盘

python astro_mcp_server.py --check     # 引擎体检（JSON 输出）
python astro_mcp_server.py --inspect   # 12 个 MCP 工具表（走 stderr）
```

完整命令见 [SKILL.md](SKILL.md)；WorkBuddy 技能包与专家包共用
`build_expert_package.py`：

```bash
python build_expert_package.py --skill   # 技能包 zip（输出到本目录父级）
python build_expert_package.py           # 专家包 zip（输出到桌面，默认）
```

专家包细节见 [expert/README.md](expert/README.md)。

## 目录结构

```
astro-fortune/
├── _meta.json              # 交付元信息（版本/入口/MCP 入口/测试）
├── SKILL.md                # skill 说明（AI 使用指南）
├── README.md               # 本文件
├── CHANGELOG.md            # 版本历史
├── build_expert_package.py # WorkBuddy 技能包/专家包构建脚本（校验+zip）
├── expert/                 # WorkBuddy 专家包源（拍平：plugin.json/astro-fortune.md/README）
├── scripts/                # 扁平模块（astro_* 引擎 + astro_kb_* 知识库层）
│   ├── astro_cli.py        # CLI 入口（analyze/daily/synastry/kb/history/rate/calibrate）
│   ├── astro_mcp_server.py # MCP stdio 服务（12 工具，包装 CLI 能力，不重复实现）
│   ├── astro_synastry.py   # 情侣合盘（交叉相位/四维评分/元素化学）
│   ├── astro_ephemeris.py  # 星历（太阳/月亮/行星/GMST/上升中天）
│   ├── astro_chart.py      # 本命盘（宫位/相位/元素模式）
│   ├── astro_knowledge.py  # 权威解读知识体系（12星座/10行星/12宫位/相位/行运）
│   ├── astro_scoring.py    # 量化评分（tanh 归一 + 置信度）
│   ├── astro_forecast.py   # 五档行运推演（关键事件/换座/入宫位）
│   ├── astro_remedy.py     # 开运指南（守护石/颜色/数字/方位）
│   ├── astro_report.py     # Markdown/JSON/今日速递/精简速览/合盘报告渲染
│   └── astro_kb_*.py       # 11 类 KB 适配器 + SQLite 星运历史库
├── tests/                  # pytest 套件（python tests/runtests.py）
└── examples/               # 示例报告
```

## 测试

```bash
python tests/runtests.py     # 需系统 Python 3.11（非 hermes venv）
```

MCP 服务用**真子进程**跑 stdio 协议端到端（发帧/收帧/stdout 纯净度都断言），不需要额外依赖。
可选装上 `pyswisseph` 后，`tests/test_swisseph_golden.py` 会拿权威星历逐宫头、逐行星对照；
未安装时这批用例自动跳过。
