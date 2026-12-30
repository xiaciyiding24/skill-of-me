# FAQ、反模式与已知局限

三份内容合成一页，出问题先来这里查：
**① 症状索引**（报错/空结果怎么办）→ **② 反模式**（用法没错但结论错）→ **③ 已知局限**（这工具答不了什么）。
逐步的真实输出见 `references/first-run-walkthrough.md`。

---

## ① 症状索引

### 环境与启动

| 症状 | 原因 | 处置 |
|---|---|---|
| `ModuleNotFoundError: mcp` | 只有启动 MCP Server 才需要的依赖 | `pip install mcp`（1.x/2.x 均可）；不装也能用 CLI 与 Python API |
| MCP 工具列表为空 | `mcp` 未装或版本不兼容 | `pip install -U mcp`，再 `python mcp_server.py` 直接跑一次看真实报错 |
| `[SKIP] 数据质量审计不可用` | 可选增强层缺模块 | 不是失败；主功能照常。要该能力就确认 `scripts/data_collection/data_quality.py` 在包内 |
| 控制台中文乱码 | Windows 默认 GBK 代码页 | `set PYTHONIOENCODING=utf-8`；PowerShell 用 `chcp 65001` |
| 包里多出 `__pycache__`/`.pyc` | 直接跑过 python | 发布前 `set PYTHONDONTWRITEBYTECODE=1`，并跑 `python clean.py --check` |

### 数据

| 症状 | 原因 | 处置 |
|---|---|---|
| 查询一律"未找到" | 库是占位骨架或损坏 | `python scripts/update_data.py full`（4–10 分钟，零依赖） |
| 数据文件 TOO SMALL | 文件被截断 | 同上，或确认自己在读信封态：`load_json_data()` 会自动 `zlib+base64` 还原 |
| `json.load()` 读出来是空 | 列式压缩格式 `{"_f":[…],"c":[…]}` 或文本信封 `{"_enc":…}` | 必须用 `fund_advisor_paths.load_json_data()`；裸读信封拿到的是 base64 壳，看起来"库是空的" |
| 环比提示"缺少上一季快照" | `data/holdings_history/` 只有一季 | 正常：本季刚建基线，下季刷新后即可对比 |
| `data audit` 分数低于 70 | 缺失/重复主键/新鲜度掉分 | `data audit --json` 看 `issues[].level`；error 级先重建，warning 级可放行 |
| 换季后数字没变 | 只跑了 `data update`（增量） | 名录类走 `products update`；持仓与观点要 `update_data.py full` + `view_collector.py --quarter <季>` |
| `data/manager_views.json` 打开是一串 base64 | 分发版为兼顾"零二进制 + 10 MB 上限"把三张大表存成文本信封 | 正常。一律走 `load_json_data()`；要直读明文用 `python clean.py --unpack` |
| 上传报"不支持的文件类型: xxx.json.gz" | 盘上残留了 v12.4 的 `.gz` 副本 | 删掉即可（`clean.py` 会清）。v12.5 起读取侧不认 `.gz`，上传通道按扩展名判二进制整批拒收 |
| 上传报"不允许的文件类型: .gitignore" | 无扩展名文件不在平台白名单 | 已移出包（`clean.py` 会清）。交付物扩展名只允许 `.py/.json/.md/.toml/.ini/.example`，`tests/test_v125_text_pack.py` 有白名单闸 |

### 功能行为

| 症状 | 原因 | 处置 |
|---|---|---|
| 外部 MCP 数据桥工具报错 | 未注册源且未配环境变量 | 预期行为（静默降级）。`mcp-bridge add` 或设 `FUND_ADVISOR_EXTERNAL_MCP_COMMAND`；连不上看 `mcp-bridge check` 的冷却与 `last_error` |
| 经理对话/定报观点为空 | 未采当季观点 | `py scripts/data_collection/view_collector.py --quarter 2026Q3`（支持断点续采，每 50 条增量落盘） |
| 知识库同步失败 | 联网目标缺凭证 | 报错会点名缺哪个环境变量；本地类型（obsidian/markdown/sqlite/json/csv）零配置可用；失败按目标隔离不互相拖垮 |
| 截图 OCR 失败 | 未装 Tesseract | 装完后 `import_holdings_screenshot` 才可用；Excel/CSV/Word/PDF 通道不依赖它 |
| 观点里 LLM 没生效 | `.env` 无 `DEEPSEEK_API_KEY` | 不配也能跑（词典法离线打分）；配了才启用蒸馏 |
| 实时估值拿不到 | 盘中估值接口失败 | 自动回退官方净值页并标 `quality=official_delayed`，不会伪造盘中数 |

---

## ② 反模式：❌ 别这么用 → ✅ 这么用

**1. 把分位数当排名**
- ❌ "分位 18%，说明它排在同类前 18%，很优秀"
- ✅ 分位越大越好：`44/1097 → 96%` 是跑赢 96% 同类；`828/1008 → 18%` 是落后于 82% 同类。

**2. 把 `—` 当 0%**
- ❌ "近3年收益 — ，即持平" → 转述给客户是错的
- ✅ `—`/空值 = 该周期无可比披露（多为成立不满三年）。成立满三年才有 3 年数，缺失要如实说"没有数据"。

**3. 跨类型比大小**
- ❌ "偏股第 1 名 +107.98% 比指数第 1 名 +31.70% 好，推荐前者"
- ✅ 排行与分位只在同类样本内成立（`样本 4485 只` vs `3187 只` 是两个池子）；跨类型只能比风险等级和费率结构。

**4. 拿十大重仓当全部持仓**
- ❌ "这基金持有 10 只股票" / "换手 100% 说明经理频繁交易"
- ✅ 十大重仓是**定期报告披露口径**（占净值比例），是可见下限；穿透/环比结论必须带"可见样本内"。

**5. 对无上一季记录的基金要求环比**
- ❌ 直接把 `新进 10 / 退出 0` 当经理动作
- ✅ v12.4 起，缺上一季披露记录的基金不进换手排名，输出里会写"另有 N 只缺上一季记录"。看到 `平均换手 100%` 要区分：是 **新进10 且退出10** 的真实全换仓，还是采集覆盖问题——后者的行不会出现。

**6. 把经理口吻对话当成经理本人说的**
- ❌ 转述"张坤说看好消费"
- ✅ `chat_with_manager` 是基于其公开定报观点/履历/新闻的**风格化模拟**，输出必须带人设声明；引用观点只认 `manager_views` 里的原文与报告期。

**7. 直接 `json.load()` 读库文件**
- ❌ 读到 `{}` 或 `KeyError: 'items'`
- ✅ `from fund_advisor_paths import load_json_data`；键名各文件不同（`managers`/`products`/`views`/`news`/`companies`），持仓用 `normalize_holdings()`。

**8. 用估值当净值**
- ❌ 盘中估值直接写进客户账单
- ✅ 两者分字段：估值走 `live_fund_data` 且标质量；落账只认官方净值（`nav_cache.db` / `data live-nav`）。

**9. 未配置外部 MCP 时反复重试**
- ❌ 循环调 `mcp_query` 期待"再试一次就连上了"
- ✅ 桥接器空闲是设计行为；连续失败 3 次自动进 30 秒冷却。先 `mcp-bridge check` 看 `env_configured`/`registered_sources`，没配就换本地路径。

**10. 把报告二进制留在包内**
- ❌ `docx/pdf/pptx/png` 落进 skill 目录（市场上传会拒）
- ✅ 只写 `data/reports/` 或用户指定输出目录；发布前 `python clean.py --check` 会拦残留二进制与密钥形态。

**11. 凭文档里的静态数字回答"数据新不新"**
- ❌ 引用 SKILL.md/README 的规模数
- ✅ 现场取数：`python -m fund_advisor data status` 与 `data audit`。文档数字只是某次刷新的快照。

**12. 在代码里写死报告期**
- ❌ `QUARTER = "2026Q2"`
- ✅ 由 `report_period.latest_completed_quarter()` 推算或读数据 meta；发布闸 `test_no_frozen_report_period_in_live_code` 会拦。

**13. `xray_portfolio` 传元组**
- ❌ `xray_portfolio([("001924", 60), …])` → `AttributeError: 'tuple' object has no attribute 'get'`
- ✅ 传 dict：`xray_portfolio([{"code": "001924", "weight": 60}, …])`；CLI 侧的 `--funds 001924:60,017424:40` 才是"冒号"写法。

**14. 重建数据后不审计就交付**
- ❌ 跑完 `update_data.py full` 直接出报告
- ✅ 顺序是 重建 → `products update`（补业绩/费率/风险列）→ `data audit` → `check` 全 `[OK]` 才算成功。

---

## ③ 已知局限（诚实清单）

- **观点是摘录不是全文**：`manager_views` 的 `views`/`outlook` 来自定报 §4.4/§4.6 正文，单段最长 1000/800 字，
  长段落会在句中截断（实测约半数 Q3 记录接近上限）。引用时说明是节选，别当成经理的完整表述。
- **观点只有"有汉字"的段才入库**：解析器按汉字数 ≥20 判定正文，目录点线（「简要展望 ……… 13」）、
  页码、纯数字表格都会被丢弃。所以某基金 `outlook` 为空意味着**没解析到正文**（版式特殊、PDF 损坏或还没披露），
  不等于经理没写展望——别把空值解读成"该经理未表态"。
- **覆盖**：十大重仓库只收录被采集的经理现任基金（当前 632 只），不是全市场 30,927 只产品；X 光与环比对未收录基金返回 `unmatched`/`degraded`，不会硬算。该库是 2026-10-28 的 2026Q3 采集快照，v12.9 刷新时未重采，`data_freshness.json` 会如实标 `stale`。
- **口径**：所有"换手/集中度/重叠/加仓 pp"都是**披露口径的差值**，不等于经理的真实资金流。
- **时点**：披露窗口内（季报后 30 天、半年报后 60 天、年报后 90 天）数据逐条标记 `q`，未披露的基金沿用其最近已披露报告期——同一库里报告期是混合的，不整批盖章。
- **业绩列**：21,093 / 30,927 只产品带单位净值（68.2%）、18,911 只有近1年收益、21,083 只带申购费率；未进入全市场排行样本的基金保留空值，筛选只在有数据的同类样本内做。
- **预测**：回测/蒙特卡洛/趋势预测是概率区间与历史模拟，不是承诺；`probability_of_success` 依赖假设（对数正态、给定年化），输出里连同假设一起给。
- **因子**：缺数据的因子逐条标 `degraded` 并回退，不会用伪值填补。
- **不做的判断**：不做股票短线择时、不给非基金类理财建议、不替代持牌投顾意见；`--limit`/冷却等运维参数不为绕过风控而调小。
- **实时性**：默认全离线。盘中估值只在用户主动 `data live-nav` 时发生，失败即回退官方净值并标注。
