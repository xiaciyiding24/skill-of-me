---
name: negative-sentiment-monitor
description: "全平台负面舆情监控与一键投诉处理系统：50+平台全覆盖（权威媒体/投资论坛/社交/AI问答），源头溯源与传播路径追踪，内容交叉核实验证，扫描管线自动编排，CLI/MCP/对话三入口，邮件与Webhook告警，一键日报"
display_name: 负面舆情监控与一键投诉处理
display_name_en: Negative Sentiment Monitor
description_zh: "全平台负面舆情监控，50+平台扫描管线（权威媒体全覆盖+投资论坛+社交+AI问答），源头溯源与传播路径追踪，内容交叉核实验证，规则引擎+情感词典精准识别，8大投诉分类一键处理，自动定时扫描与舆情处理闭环，邮件与Webhook告警，一键日报。CLI/MCP/对话三入口。"
description_en: "Full-platform negative sentiment monitoring with 50+ platform scan pipeline (authoritative media, investment forums, social, AI Q&A), source tracing and spread tracking, cross-source content verification, rule-engine detection, 8 complaint categories, auto-scheduled scanning with closed-loop processing, email/webhook alerts, daily reports. CLI/MCP/dialog interfaces."
version: 3.0.0
author: WorkBuddy
tags:
  - 舆情监控
  - 投诉处理
  - 溯源核实
---

# 负面舆情监控与一键投诉处理 Skill

**版本**: v3.0.0 | **类型**: WorkBuddy 专家包 | **分类**: 办公自动化

## 功能概述

全平台负面舆情监控与一键投诉处理系统。v3.0.0 大幅扩展监控覆盖至 50+ 平台（权威媒体全覆盖、主流投资论坛/投资平台社区、社交、AI 问答），新增源头溯源与传播路径追踪、内容交叉核实验证、自动定时扫描与舆情处理闭环。

## 核心功能

### 1. 全渠道舆情监控（50+ 平台，6 大分类）

| 分类 | 平台数 | 平台清单 | 状态 |
|------|--------|----------|------|
| 权威媒体 | 24 | 新华网、人民网、央视网、新京报、澎湃、中证报、上证报、证券时报、财新、界面、第一财经、21世纪经济报道、每日经济新闻、经济观察报、和讯网、央视财经、新华财经、南方日报、凤凰网、搜狐新闻、网易新闻、财新国际、财经网、证券时报网 | degraded |
| 投资论坛 | 10 | 东方财富股吧、雪球、天天基金、同花顺论坛、格隆汇、好买基金、公募基金论坛、格雷资产、百度贴吧、知乎 | degraded（东财 live 覆盖） |
| 社交平台 | 5 | 微信、微博、小红书、头条、百家号 | degraded（微信 live 覆盖） |
| AI 问答 | 3 | 豆包、DeepSeek、Kimi | degraded |
| 新闻聚合 | 3 | 百度资讯、新浪财经、东方财富网 | live（百度/新浪 live） |
| 地方媒体 | 5+ | 通过权威媒体源自动扩展覆盖全国各省主要媒体 | degraded |

**4 个在线实装通道**（`crawler_live_channels.py`）：
- SogouWechatChannel — 微信文章（搜狗微信搜索）
- BaiduNewsChannel — 百度资讯（会话指纹 + 配速 + 熔断落盘）
- EastmoneyLiveChannel — 东方财富（站内 API JSONP）
- SinaFinanceChannel — 新浪财经（站内搜索 GBK）

### 2. 源头溯源与传播路径追踪（source_tracer.py）

**SourceIdentifier 源头媒体识别**：
- 自动从内容提取来源引用（"据XX报道"、"来源：XX"、"转自XX"、"XX网/报/台 记者"）
- 来源可信度评分：央媒=0.9 / 省级媒体=0.7 / 商业媒体=0.5 / 自媒体=0.4 / 匿名=0.2
- 来源分类：首发确认 / 疑似转载 / 来源不明

**OriginTracer 传播路径追踪**：
- 基于发布时间和内容指纹判断首发 vs 转载
- 构建传播链：首发平台 → 最早转载 → 最新传播
- 跨平台传播统计：传播平台数、转载次数、时间跨度
- 传播风险等级评估：高/中/低

**ContentVerifier 交叉核实验证**：
- 多源交叉比对：同一事件多个独立来源的报道一致性
- Agreement Score（一致度评分）：多源确认率
- 矛盾检测：发现不同来源之间的事实冲突
- 真实性概率计算：基于来源数量、来源权威性、报道一致性

### 3. 扫描管线自动编排（scan_pipeline.py）

一次 `run_scan` 完整链路：
1. 并行搜索（ThreadPoolExecutor，6 workers）→ 结果缓存（TTL 24h）
2. URL 指纹去重（跨扫描增量）
3. 情感分析（词典 + 规则引擎 + 误报过滤）
4. **源头溯源**（自动识别来源媒体、计算可信度、追踪传播路径）
5. **内容核实**（多源交叉验证、事实核查）
6. 负面入库（SQLite）
7. 转载注册（SpreadTracker）
8. **自动告警**（webhook + 邮件，紧急/严重级别）
9. **舆情处理闭环**（自动生成投诉方案 → 自动提交 → 进度跟踪）

### 4. 智能负面识别（sentiment_analyzer.py）

三大引擎协同：
- **SentimentAnalyzer**：254 负面词 / 45 正面词 / 误报过滤 / 三级严重度
- **KeywordMatcher**：simple / regex / boolean（AND/OR/NOT 递归下降解析器）
- **RuleEngine**：25 条规则（keyword/regex/boolean/context）

### 5. 智能投诉处理

- **FactChecker**：数值矛盾 + 名称错误 + 时间错误 + 状态错误 + 逻辑矛盾 + **来源可靠性评估**
- **ComplaintStrategyEngine**：事实核查 → 8 类分类 → 渠道选择 → 文案生成 → 预估成功率
- **平台适配器**（`platform_adapters.json`）：18 个平台配置（含投资论坛专用投诉模板）
- **ComplaintSubmitter**：Playwright 浏览器自动化，投诉进度跟踪

### 6. 告警与通知

- Webhook 通知（钉钉 markdown 格式）
- SMTP 邮件告警（SSL/非SSL）
- 紧急/严重级别自动触发

### 7. 报告与知识库

- **一键日报三件套**：Excel 明细 + Word 摘要 + 7 种可视化图表
- **知识库同步**：Ima / Dify / Obsidian / 本地 Markdown 四适配器

### 8. 三种使用入口

**CLI**（8 组命令）：
```bash
python scripts/cli.py init
python scripts/cli.py monitor add --name 阿里巴巴 --type company --keywords 阿里巴巴,淘宝
python scripts/cli.py scan --keywords 阿里巴巴 --platforms eastmoney,xueqiu,tonghuashun
python scripts/cli.py scan --monitor 阿里巴巴 --trace-source --verify
python scripts/cli.py negatives --severity urgent --today
python scripts/cli.py report --days 1
python scripts/cli.py complain <ID>
python scripts/cli.py schedule set --name 每日扫描 --freq daily --time 09:00 --install
python scripts/cli.py status
```

**MCP 工具服务器**（20+ 工具）：
```bash
python scripts/mcp_server.py
```
工具覆盖：监控管理、扫描分析（含溯源/核实）、投诉、报告、调度、知识库、系统状态

**对话式交互**：
```
添加公司监控:阿里巴巴,别名:阿里,天猫,淘宝
扫描全部平台
对第 3 条负面舆情发起投诉并溯源
每天上午 9 点扫描并自动处理
查询今天的扫描结果
```

### 9. 任务调度与日历

- 定时扫描（daily/weekly/biweekly/monthly）
- Windows 计划任务注册（schtasks）
- iCalendar 导出

## 配置说明

### 监控配置 (data/monitors.json)

```json
[{"id":"xxx","name":"阿里巴巴","type":"company","keywords":["阿里巴巴","阿里"],"aliases":["天猫","淘宝"],"enabled":true}]
```

### 调度配置 (data/schedule_config.json)

```json
{"tasks":[{"id":"xxx","name":"每日扫描","frequency":"daily","time":"09:00","platforms":["all"],"enabled":true}],"notification":{"enabled":true,"webhook_url":"https://..."}}
```

## 数据存储

| 文件 | 说明 |
|------|------|
| `data/monitor.db` | SQLite 主库（6+ 张表，含溯源/核实表） |
| `data/search_cache.json` | 搜索缓存（TTL 24h） |
| `data/circuit_breaker.json` | 熔断状态 |
| `data/schedule_config.json` | 调度配置 |
| `data/archives/` | 存档目录 |
| `data/exports/` | 报告导出目录 |

## 依赖说明

所有依赖均为可选，缺少时自动降级：

| 依赖 | 用途 | 降级行为 |
|------|------|----------|
| requests>=2.28 | live 通道、Webhook | 降级为 degraded 爬虫 |
| openpyxl>=3.0 | Excel 导出 | 降级为 CSV |
| python-docx>=0.8.11 | Word 导出 | 降级为 TXT |
| matplotlib>=3.5 | 可视化图表 | 跳过图表 |
| playwright>=1.40 | 投诉自动提交 | 降级为手动模式 |
| pytest>=7.0 | 测试 | 仅开发 |

## 测试

```bash
py -3.11 runtests.py                    # 全部测试
py -3.11 runtests.py tests/test_scan_pipeline.py -q  # 特定测试
```

## 合规说明

- 严格遵守 robots 协议与请求配速
- 仅使用公开页面与公开 API
- 本地存储为主，云端同步需授权
- 投诉内容需真实合法
- 解析失败时返回空结果并如实标注，不伪造数据

## 版本历史

- **v3.0.0** (2026-09-14): 全面扩展与溯源核实
  - 平台覆盖 24→50+：新增权威媒体（第一财经/21世纪经济报道/每日经济新闻/经济观察报/和讯网/央视财经/新华财经/南方日报/凤凰网/搜狐/网易等）、投资论坛（天天基金/同花顺/格隆汇/好买基金/公募基金论坛/格雷资产）
  - 新增源头溯源模块（source_tracer.py）：SourceIdentifier 来源识别+可信度评分、OriginTracer 传播路径追踪、ContentVerifier 多源交叉核实验证
  - 扫描管线集成溯源核实：搜索→分析→溯源→核实→入库→告警→投诉自动闭环
  - 平台适配器扩展至 18 个（含投资论坛专用投诉模板：东方财富股吧/雪球/天天基金/同花顺/格隆汇）
  - 转载追踪域名映射扩展至 40+ 平台
- **v2.0.0** (2026-09-11): 架构升级
  - 扫描编排管线、CLI/MCP 双入口、4 个在线实装通道、邮件告警、知识库 4 适配器、一键日报
- **v1.4.0** (2026-09-11): 全面优化
  - 情感词典扩充、规则库扩展、误报过滤、代码质量修复
- **v1.3.0** (2026-09-11): 转载与舆情演绎监控
- **v1.2.0** (2026-09-11): 存档管理系统
- **v1.1.0** (2026-09-11): 投诉系统增强
- **v1.0.0** (2026-09-11): 首次发布
