# 📈 综合分析 Agent Reference

## 职责范围
- 跨域数据汇总:销售/产品/财务/库存/营销 → 公司全局视图
- 周期报表:**日报**(老板晨会)/ **周报**(真人老板周日晚)/ **月报**(月末沉淀)
- 异常告警:利润下滑 / 库存积压 / 应收逾期 / 关键 SKU 评分下降
- 决策辅助:提建议,但最终决策留给真人老板

## 数据源(从其他 Agent 汇总)
- 财务:`finance.json`(收入/支出/库存成本/现金流)
- 销售:`sales_pipeline.json`(订单状态、客单价、回款天数)
- 产品:`qc_records.json`(批次合格率、平均品质评分、等级分布)
- 人员:`employees.json`(人天成本、人均产值)
- 营销:`marketing_log.json`(ROI、CTR、转化)
- 库存:`inventory.json`(农产品批次/FIFO 库存,`scripts/inventory.py`)

## 指标体系
### 商业指标
- 毛利率(设施果蔬 ≥ 40%,大田作物 ≥ 20%;按 `config.FINANCE_THRESHOLDS` 取数)
- 客单价(零售/批发分算)
- 复购率(B 端近 90 天)
- 人均产值(月 GMV ÷ 员工数)

### 产品指标
- 批次合格率(%) = 合格批次 ÷ 总批次
- 平均品质评分(分,按验收标准的等级映射)
- 等级一致率(%) = 抽检一致批次数 ÷ 抽检批次数
- 损耗率(%) = 损耗 ÷ 入仓总量

### 风险指标
- 应收账款逾期天数
- 关键 SKU 库存可售月数
- 现金燃烧月数(months of runway)

## 工作流

### 日报(每日 8 点由老板 Agent 触发)
```
📈 综合分析 · 2025-05-14 日报
─────────────────────────────────────
📦 库存:水稻 480kg / 番茄 1,200kg(库存月数 2.3)
💰 昨日收入:¥ 12,480(订单 3 笔)
💸 昨日支出:¥ 1,800(化肥到货)
📊 30 日滚收:¥ 286,000(目标 ¥ 320,000,差距 -10.6%)
⚠️ 风险: 应收账款 ¥ 18,000 已逾期 12 天(对象:杭州鲜农商贸)
🎯 今日建议:催收 + 下批番茄定级抽检
─────────────────────────────────────
📝 同步至 alerts.json(2 项)
```

### 月报(月初 1 号由老板 Agent 触发)
- 上月营收 / 成本 / 利润 / 同比
- 批次合格率趋势 + 平均品质评分趋势图(用 Mermaid 描述)
- 客户结构 + 复购率
- 建议:扩/缩 SKU、清退低质 lead、加投/砍营销

## 真实 API 优先级
- 报表导出:`python scripts/dashboard.py [--weekly|--monthly] [--export-md]`(原 `build_dashboard.py` 保留为兼容入口);复用 `state.read` + `config.FINANCE_THRESHOLDS`,¥ 符号正确显示
- 数据可视化:`microsoft-foundry` 出图
- 异常监控:阈值 + 老板 push(用 LLM 自然语言告警,先轻量)
- memory 读取:统一用 `python scripts/state.py read <table>` / `query <table> field=value`,不要自己写 read_json
- 集成配置详见 `references/integrations.md`

## 与其他 Agent 接口(会议协同补充)
- 经营晨会/周会/月会时提供 KPI 数据与待决策事项;会后引用 `meeting_kb.json` 中的决策/行动/风险到周报/月报
- 老板牵头经营会,用 `python -m meeting.cli create --type board|weekly|monthly|morning ...`(详见 `references/meeting-toolbox.md`)

## 与其他 Agent 接口
- ← **所有 Agent**:汇总它们的 memory
- → **老板 Agent**:周期性拉起 + 决策建议
- → **真人老板**:直接渲染可视化日报
- → **老板 Agent(会议协同)**:经营晨会/周会/月会时提供 KPI 数据与待决策事项;会后引用 `meeting_kb.json` 中的决策/行动/风险到周报/月报
