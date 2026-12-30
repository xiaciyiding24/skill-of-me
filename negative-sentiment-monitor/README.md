# 负面舆情监控与一键投诉处理（negative-sentiment-monitor）

**当前版本: v3.0.0**

全平台负面舆情监控与一键投诉处理系统：50+ 平台全覆盖（权威媒体/投资论坛/社交/AI 问答）、源头溯源与传播路径追踪、内容交叉核实验证、自动扫描处理闭环、CLI/MCP/对话三入口、邮件与 Webhook 告警、一键日报三件套。

## 快速开始

### 1. 安装依赖（全部可选，缺失自动降级）

```bash
pip install -r requirements.txt
```

### 2. 初始化

```bash
python scripts/cli.py init
```

### 3. 添加监控对象

```bash
python scripts/cli.py monitor add --name "阿里巴巴" --type company --keywords "阿里巴巴,淘宝" --aliases "天猫"
python scripts/cli.py monitor list
```

### 4. 执行扫描

```bash
# 全平台扫描（并行 + TTL 缓存 + 溯源 + 核实 + 告警）
python scripts/cli.py scan

# 带溯源核实的扫描
python scripts/cli.py scan --keywords "阿里巴巴" --trace-source --verify

# 指定平台（含投资论坛）
python scripts/cli.py scan --keywords "阿里巴巴" --platforms eastmoney,xueqiu,tonghuashun,tiantian

# 按监控对象扫描
python scripts/cli.py scan --monitor "阿里巴巴" --max 30
```

### 5. 查询负面与出报告

```bash
python scripts/cli.py negatives --severity urgent --today
python scripts/cli.py report --days 1     # 一键日报三件套（Excel+Word+图表）
```

### 6. 投诉与调度

```bash
python scripts/cli.py complain <负面条目ID>
python scripts/cli.py schedule set --name "每日扫描" --freq daily --time 09:00 --install
```

## MCP 工具服务器

```bash
python scripts/mcp_server.py
```

20+ 个工具：监控管理、扫描分析（含溯源/核实）、投诉处理、报告导出、调度管理、知识库同步、系统状态。

## 核心模块（scripts/）

| 模块 | 职责 |
|------|------|
| scan_pipeline.py | 扫描编排管线：并行搜索→情感分析→源头溯源→内容核实→去重→入库→转载→告警→投诉 |
| source_tracer.py | **v3.0** 溯源模块：SourceIdentifier 来源识别、OriginTracer 传播追踪、ContentVerifier 交叉核实 |
| search_engine.py | 50+ 平台统一搜索引擎（24 权威媒体 + 10 投资论坛 + 5 社交 + 3 AI + 4 live 通道） |
| cli.py | 命令行入口 |
| mcp_server.py | MCP 工具服务器（stdio JSON-RPC，20+ 工具） |
| cache_manager.py | 搜索 TTL 缓存 + URL 指纹去重 |
| crawler_live_channels.py | 4 个在线实装通道（搜狗微信/百度资讯/东财API/新浪财经） |
| crawler_media_crawlers.py | 24 个权威媒体爬虫 |
| crawler_forum_crawlers.py | 10 个投资论坛/社区爬虫 |
| sentiment_analyzer.py | 情感分析（规则引擎 + 情感词典） |
| daily_report.py | 一键日报三件套 |
| complaint_strategy/generator/submitter.py | 投诉策略/文案/提交 |
| fact_checker.py | 硬性错误检测 + 来源可靠性评估 + 交叉验证 |
| spread_tracker.py | 转载与舆情演绎追踪 |
| archive_manager.py | 处理全流程存档 |
| scheduler.py | 定时任务 + Webhook/SMTP 邮件告警 |
| knowledge_sync.py | 知识库同步（本地/ima/dify/Obsidian） |
| database.py | SQLite 统一连接管理（线程锁） |
| export_manager.py | Excel/Word/CSV/图表导出 |
| calendar_sync.py | 日历集成（ICS/Windows/本地） |
| dialog_parser.py | 自然语言指令解析 |
| config_manager.py | 监控对象配置管理 |

## 平台覆盖

| 分类 | 数量 | 平台 |
|------|------|------|
| 权威媒体 | 24 | 新华网/人民网/央视网/新京报/澎湃/中证报/上证报/证券时报/财新/界面/第一财经/21世纪/每经/经济观察/和讯/央视财经/新华财经/南方日报/凤凰网/搜狐/网易/财新国际/财经网/证券时报网 |
| 投资论坛 | 10 | 东方财富股吧/雪球/天天基金/同花顺/格隆汇/好买基金/公募基金论坛/格雷资产/百度贴吧/知乎 |
| 社交平台 | 5 | 微信/微博/小红书/头条/百家号 |
| AI 问答 | 3 | 豆包/DeepSeek/Kimi |
| live 通道 | 4 | 搜狗微信/百度资讯/东方财富API/新浪财经 |

## 溯源核实能力

- **源头媒体识别**: 从内容提取来源引用（"据XX报道"/"来源：XX"/"转自XX"），评分央媒=0.9/省级=0.7/商业=0.5/自媒体=0.4
- **传播路径追踪**: 首发 vs 转载判断，跨平台传播链构建
- **多源交叉核实**: 多源一致性评分，矛盾检测，真实性概率计算
- **事实核查**: 数值矛盾/名称错误/时间错误/状态错误检测

## 测试

```bash
py -3.11 runtests.py      # 全量测试
```

## 合规说明

- 严格遵守 robots 协议与请求配速，仅使用公开页面与公开 API
- 解析失败或反爬拦截时返回空结果并如实标注，不伪造数据
- 投诉内容需真实合法

## License

MIT License
