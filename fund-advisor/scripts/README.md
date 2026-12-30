# 数据采集脚本说明

本目录为数据采集与解析脚本，各司其职，勿合并（功能分散，调用方分散）。
v12.3 清掉了一批无人引用的一次性脚本（amac/eastmoney/external/extended 采集、股吧爬虫、fix_data/fill_style、
full_collector/enhanced_collector/extended_holdings_collector/report_opinion_collector 等），采集能力由
full_data_refresh.py + view_collector.py + product_metrics.py 覆盖；为满足分发文件数上限（200）而精简。

## 主采集链路（推荐使用）

| 脚本 | 用途 | 调用方 |
|------|------|--------|
| `full_data_refresh.py` | 全量重建入口：经理/公司/产品/持仓/档案增强 | `python scripts/data_collection/full_data_refresh.py` |
| `view_collector.py` | 经理观点采集（季报/年报，按报告期增量去重） | `monthly_updater.py` |
| `fund_profile_collector.py` | 产品档案增强（投资目标/范围/策略/费率/基准） | `full_data_refresh.py` |
| `product_metrics.py` | 产品业绩采集（净值 + 10 个周期收益 + 申购费率） | `python -m fund_advisor products update` |

## 二线采集（专题用）

| 脚本 | 用途 |
|------|------|
| `news_collector.py` | 新闻情感分析（东方财富/新浪/凤凰） |
| `report_parser.py` | 报告解析 |

## 工具脚本（一次性使用）

| 脚本 | 用途 |
|------|------|
| `database_builder.py` | 数据库构建（初始化用） |
| `manager_full_collector.py` | 全量经理采集（天天基金） |
| `company_product_collector.py` | 公司产品采集 |
| `fee_collector.py` | 费率数据采集 |

## 说明

- **不要合并**：各采集脚本职责单一，调用方分布在不同模块，合并反而造成耦合
- **月度更新唯一入口**：`monthly_updater.py`（通过 cron job 调度），其余脚本均为辅助
