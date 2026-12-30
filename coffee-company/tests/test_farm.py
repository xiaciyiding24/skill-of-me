# -*- coding: utf-8 -*-
"""coffee-company 农业模块(第二业务垂直 · v2.3)单元测试

覆盖 6 个农业脚本:market_analysis / planting_plan / livestock_plan /
risk_alert / subsidy / finance,以及新增 6 张表。
隔离方式:每次测试独立 COFFEE_MEMORY_DIR,同时 reload config + state
(修复 test_core 只 reload state 不 reload config 的真实隔离缺陷)。
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.dont_write_bytecode = True


class Isolated:
    """隔离基类:每次测试用独立 memory 目录。"""

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        os.environ["COFFEE_MEMORY_DIR"] = self.tmpdir
        import importlib
        import config
        import state
        importlib.reload(config)   # 关键:重读 COFFEE_MEMORY_DIR
        importlib.reload(state)    # 使用新 config.MEMORY_DIR
        self.state = state
        self.cfg = config
        for m in ("market_analysis", "planting_plan", "livestock_plan",
                  "risk_alert", "subsidy", "finance"):
            if m in sys.modules:
                importlib.reload(sys.modules[m])

    def teardown_method(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)


# ============================================================
# 1. config.py 农业常量
# ============================================================

class TestFarmConfig(Isolated):
    """config.py 新增农业常量。"""

    def test_solar_terms_count(self):
        assert len(self.cfg.SOLAR_TERMS) == 24

    def test_pesticide_interval(self):
        assert self.cfg.PESTICIDE_INTERVAL["有机磷"] >= 14
        assert self.cfg.PESTICIDE_INTERVAL["生物源(Bt等)"] == 0

    def test_veterinary_withdrawal(self):
        assert self.cfg.VETERINARY_WITHDRAWAL["磺胺类"] == 28

    def test_yield_benchmarks(self):
        assert self.cfg.YIELD_BENCHMARKS["水稻"][0] > 0

    def test_livestock_benchmarks(self):
        assert self.cfg.LIVESTOCK_BENCHMARKS["生猪_料肉比"] == (2.8, 3.2)

    def test_subsidy_benchmarks(self):
        assert "种粮直补_水稻" in self.cfg.SUBSIDY_BENCHMARKS

    def test_farm_risk_thresholds(self):
        assert self.cfg.FARM_RISK_THRESHOLDS["cashflow_runway_urgent_months"] == 2
        assert self.cfg.FARM_RISK_THRESHOLDS["price_anomaly_pct"] == 15.0

    def test_tax_free_agricultural(self):
        assert self.cfg.TAX_FREE_PRODUCT is True
        assert self.cfg.SMALL_BUSINESS_THRESHOLD == 100_000


# ============================================================
# 2. market_analysis.py 行情
# ============================================================

class TestMarketAnalysis(Isolated):
    """行情分析:纯函数 + LIST 表写映射。"""

    def test_yoy_pct(self):
        from market_analysis import compute_yoy_pct
        assert compute_yoy_pct(120, 100) == 20.0
        assert compute_yoy_pct(80, 100) == -20.0
        assert compute_yoy_pct(100, 0) == 0.0

    def test_mom_pct(self):
        from market_analysis import compute_mom_pct
        assert compute_mom_pct(110, 100) == 10.0

    def test_analyze_trend(self):
        from market_analysis import analyze_trend
        assert analyze_trend([1, 2, 3]) == "数据不足"
        assert analyze_trend([100, 110, 120, 115, 130, 140]) == "↑ 上涨"

    def test_detect_anomalies(self):
        from market_analysis import PricePoint, detect_anomalies
        prices = [
            PricePoint(date="2026-01-01", product="番茄", origin="山东",
                       wholesale_cny=4.0, retail_cny=6.0),
            PricePoint(date="2026-01-02", product="番茄", origin="山东",
                       wholesale_cny=4.0, retail_cny=6.0),
            PricePoint(date="2026-01-03", product="番茄", origin="山东",
                       wholesale_cny=5.0, retail_cny=7.5),
        ]
        anomalies = detect_anomalies(prices)
        assert len(anomalies) == 1
        assert anomalies[0]["alert_level"] == "urgent"

    def test_generate_daily_report(self):
        from market_analysis import PricePoint, generate_daily_report
        prices = [
            PricePoint(date="2026-08-01", product="番茄", origin="山东",
                       wholesale_cny=4.0, retail_cny=6.0),
        ]
        report = generate_daily_report(prices)
        assert "番茄" in report
        assert "行情日报" in report

    def test_append_read_mapping(self):
        """LIST 表写映射:append 自动补 ts,可重建 PricePoint。"""
        import market_analysis as ma
        from state import append, read
        append("market_prices", {
            "date": "2026-08-01", "product": "番茄", "origin": "山东",
            "wholesale_cny": 4.0, "retail_cny": 6.0,
        })
        raw = read("market_prices")
        assert len(raw) == 1
        assert "ts" in raw[0]  # append 自动补 ts
        pts = ma._load_prices()
        assert pts[0].product == "番茄"

    def test_incomplete_record_tolerated(self):
        """回归:残缺行情记录(缺 date/origin/retail)不崩溃。"""
        import market_analysis as ma
        from state import append
        append("market_prices", {"product": "残缺", "wholesale_cny": 3.0})
        pts = ma._load_prices()
        assert len(pts) == 1
        assert pts[0].origin == "未知"  # 缺字段用默认值
        assert "行情日报" in ma.generate_daily_report(pts)


# ============================================================
# 3. planting_plan.py 种植
# ============================================================

class TestPlantingPlan(Isolated):
    """种植规划:纯函数 + plantation_log(type=crop) 写映射。"""

    def test_crops_count(self):
        from planting_plan import CROPS
        assert len(CROPS) >= 8

    def test_get_solar_term(self):
        from planting_plan import get_solar_term_tasks
        assert "春耕备耕" in get_solar_term_tasks("立春")

    def test_suggest_rotation(self):
        from planting_plan import suggest_rotation
        recs = suggest_rotation("A1", "番茄")
        assert "番茄" not in recs
        assert len(recs) >= 1

    def test_calc_input_budget(self):
        from planting_plan import calc_input_budget
        items = calc_input_budget("水稻", 5.0)
        assert len(items) >= 3
        assert any(i.category == "种子" for i in items)

    def test_fruit_seed_regression(self):
        """回归:苹果/草莓按株计价,种子量不为 0。"""
        from planting_plan import calc_input_budget
        for crop in ("苹果", "草莓"):
            seed = [i for i in calc_input_budget(crop, 5.0) if i.category == "种子"][0]
            assert seed.quantity > 0, f"{crop} 种子量应为正"
            assert seed.unit == "株"

    def test_plan_plot(self):
        from planting_plan import plan_plot
        plan = plan_plot("A1", 5.0, "水稻", "大白菜")
        assert plan["crop"] == "水稻"
        assert plan["type"] == "crop"  # 与养殖批次区分
        assert plan["expected_revenue_cny"] > 0

    def test_unknown_crop_raises(self):
        """回归:未知作物抛 ValueError(CLI 据此优雅报错而非 traceback)。"""
        import pytest
        from planting_plan import plan_plot
        with pytest.raises(ValueError):
            plan_plot("A1", 1.0, "不存在的作物")

    def test_save_mapping(self):
        """planting 计划写入 plantation_log(list 表) 带 type=crop。"""
        from planting_plan import plan_plot, save_plot
        from state import read
        plan = plan_plot("A1", 5.0, "水稻", "大白菜")
        save_plot(plan)
        rows = read("plantation_log")
        crop_rows = [r for r in rows if r.get("type") == "crop"]
        assert len(crop_rows) == 1
        assert crop_rows[0]["plot_id"] == "A1"


# ============================================================
# 4. livestock_plan.py 养殖
# ============================================================

class TestLivestockPlan(Isolated):
    """养殖规划:纯函数 + livestock_log(type=livestock) 写映射。"""

    def test_plan_batch(self):
        from livestock_plan import plan_batch
        plan = plan_batch("肉鸡", 1000, "2026-08-01")
        assert plan["expected_slaughter_date"] == "2026-09-15"
        assert plan["estimated_revenue_cny"] > 0

    def test_egg_layer_regression(self):
        """回归:蛋鸡无出栏体重,产出为鸡蛋不崩溃。"""
        from livestock_plan import plan_batch
        plan = plan_batch("蛋鸡", 200, "2026-08-01")
        assert "鸡蛋" in plan["main_output"]
        assert plan["survive_head"] > 0

    def test_feed_budget_days(self):
        """回归:分月饲料按当月实际天数(8月31天)。"""
        from livestock_plan import feed_budget
        b = feed_budget("生猪", 20, "2026-08-01", months=2)
        assert b["monthly_rows"][0]["days"] == 31
        assert b["monthly_rows"][1]["days"] == 30

    def test_project_slaughter(self):
        from livestock_plan import project_slaughter
        r = project_slaughter("生猪", 20, "2026-08-01")
        assert "feed_healthy" in r

    def test_save_batch_mapping(self):
        """批次写入 livestock_log(list 表) 带 type=livestock。"""
        from livestock_plan import plan_batch, save_batch
        from state import read
        plan = plan_batch("肉鸡", 1000, "2026-08-01")
        save_batch(plan)
        rows = read("livestock_log")
        assert len(rows) == 1
        assert rows[0]["batch_id"] == plan["batch_id"]
        assert rows[0]["type"] == "livestock"


# ============================================================
# 5. risk_alert.py 风险
# ============================================================

class TestRiskAlert(Isolated):
    """风险预警:纯函数 + alerts/risk_log 写映射。"""

    def test_cashflow_urgent(self):
        from risk_alert import check_cashflow_risk
        assert check_cashflow_risk(5000, 10000, 3000).level == "urgent"

    def test_cashflow_warning(self):
        from risk_alert import check_cashflow_risk
        assert check_cashflow_risk(20000, 10000, 5000).level == "warning"

    def test_price_anomaly(self):
        from risk_alert import check_price_anomaly
        alert = check_price_anomaly("番茄", 2.0, 4.0, 6.0)
        assert alert is not None
        assert alert.category == "price"

    def test_price_anomaly_no_range(self):
        """回归:未提供正常区间(0)时不除零崩溃。"""
        from risk_alert import check_price_anomaly
        assert check_price_anomaly("番茄", 5.0, 0, 0) is None
        assert check_price_anomaly("番茄", 5.0, 0, 6.0) is None  # 只给上限

    def test_pest_alert(self):
        from risk_alert import pest_alert
        alert = pest_alert("水稻", 7)
        assert "稻纵卷叶螟" in alert.description

    def test_pesticide_safety(self):
        from risk_alert import check_pesticide_safety
        assert check_pesticide_safety("2026-08-01", "拟除虫菊酯", "2026-08-10")["safe"] is True
        assert check_pesticide_safety("2026-08-10", "有机磷", "2026-08-15")["safe"] is False

    def test_veterinary_withdrawal(self):
        from risk_alert import check_veterinary_withdrawal
        assert check_veterinary_withdrawal("2026-07-01", "青霉素", "2026-07-15")["safe"] is True
        assert check_veterinary_withdrawal("2026-08-05", "磺胺类", "2026-08-15")["safe"] is False

    def test_check_all_with_prices(self):
        from risk_alert import check_all
        alerts = check_all(
            current_cash=100000, monthly_burn=10000, monthly_revenue=20000,
            crops=["水稻"], current_month=7,
            price_checks=[{"product": "番茄", "current_price": 2.0,
                           "normal_min": 4.0, "normal_max": 6.0}],
        )
        categories = {a.category for a in alerts}
        assert "price" in categories

    def test_log_alerts_mapping(self):
        """告警写入 alerts(list) + risk_log(list)。"""
        from risk_alert import RiskAlert, log_alerts
        from state import read
        alert = RiskAlert(level="urgent", category="cashflow", title="测试",
                          description="d", action="a")
        n = log_alerts([alert])
        assert n == 1
        assert len(read("alerts")) == 1
        assert len(read("risk_log")) == 1
        assert read("alerts")[0]["source"] == "农业风险"
        assert read("risk_log")[0]["status"] == "open"


# ============================================================
# 6. subsidy.py 补贴
# ============================================================

class TestSubsidy(Isolated):
    """补贴申报:匹配/估算 + subsidy_log 写映射。"""

    def test_match(self):
        from subsidy import match
        hits = match(crops=["水稻", "番茄"], livestock=["生猪"])
        assert "耕地地力保护补贴" in hits
        assert "能繁母猪保险" in hits

    def test_estimate(self):
        from subsidy import estimate
        r = estimate("耕地地力保护补贴", 8)
        assert r["estimate_cny"] == 800

    def test_checklist(self):
        from subsidy import checklist
        info = checklist("能繁母猪保险")
        assert len(info["materials"]) >= 1

    def test_log_application_mapping(self):
        """申报记录写入 subsidy_log(list) 自动补 ts。"""
        from subsidy import log_application
        from state import read
        log_application("水稻保险", 8, 4800, status="已到账")
        rows = read("subsidy_log")
        assert len(rows) == 1
        assert rows[0]["status"] == "已到账"
        assert "ts" in rows[0]


# ============================================================
# 7. finance.py 农业财务
# ============================================================

class TestFarmFinance(Isolated):
    """农业财务:免税/现金流 + finance.transactions 写映射。"""

    def test_tax_agricultural_free(self):
        from finance import calculate_tax
        assert calculate_tax(50000, is_agricultural_self_production=True)["vat_cny"] == 0.0

    def test_tax_small_business(self):
        from finance import calculate_tax
        assert calculate_tax(80000, is_agricultural_self_production=False)["vat_cny"] == 0.0

    def test_tax_general(self):
        from finance import calculate_tax
        assert calculate_tax(200000, is_agricultural_self_production=False)["vat_cny"] == 18000.0

    def test_forecast_cashflow(self):
        from finance import forecast_cashflow
        assert not forecast_cashflow(50000, 10000, 8000, months=6).is_negative()
        assert forecast_cashflow(5000, 1000, 8000, months=6).is_negative()

    def test_transaction_mapping(self):
        """农业收支写 finance.transactions(中文 收入/支出),analyze 可聚合。"""
        from finance import _append_transaction, analyze_period
        _append_transaction({"type": "收入", "date": "2026-08-01",
                             "period": "2026-08", "customer": "农贸市场",
                             "product": "番茄", "quantity_kg": 100,
                             "unit_price_cny": 4.0, "channel": "批发",
                             "amount_cny": 400.0})
        _append_transaction({"type": "支出", "date": "2026-08-02",
                             "period": "2026-08", "category": "农资",
                             "item": "复合肥", "amount_cny": 300.0})
        r = analyze_period(2026, 8)
        assert r.total_revenue_cny == 400.0
        assert r.total_expense_cny == 300.0
        assert r.net_profit_cny == 100.0
        assert r.by_product["番茄"]["revenue"] == 400.0

    def test_string_amount_tolerated(self):
        """回归:金额为字符串的脏记录不崩溃,按 0 计。"""
        from finance import analyze_period
        from state import write
        write("finance", {"transactions": [
            {"type": "收入", "period": "2026-08", "product": "脏数据",
             "amount_cny": "abc"},   # 脏字符串金额
            {"type": "支出", "period": "2026-08", "category": "农资",
             "item": "化肥", "amount_cny": 100.0},
        ]})
        r = analyze_period(2026, 8)
        assert r.total_revenue_cny == 0.0    # abc 按 0 计
        assert r.total_expense_cny == 100.0


# ============================================================
# 8. 集成:农业数据并入经营仪表盘
# ============================================================

class TestFarmIntegration(Isolated):
    """农业收支 → 经营仪表盘月报自动合并。"""

    def test_dashboard_merges_farm_transactions(self):
        from finance import _append_transaction
        from dashboard import monthly_report
        from datetime import date
        
        # 使用当月日期，确保数据被 dashboard 过滤到
        today = date.today()
        current_period = today.strftime("%Y-%m")
        today_str = today.isoformat()
        
        _append_transaction({"type": "收入", "date": today_str,
                             "period": current_period, "customer": "农贸市场",
                             "product": "番茄", "quantity_kg": 100,
                             "unit_price_cny": 4.0, "channel": "批发",
                             "amount_cny": 400.0})
        _append_transaction({"type": "支出", "date": today_str,
                             "period": current_period, "category": "农资",
                             "item": "复合肥", "amount_cny": 300.0})
        # dashboard.monthly_report() 返回 Markdown str,农业收支应自动并入
        report = monthly_report()
        assert isinstance(report, str)
        assert "¥400" in report   # 农业收入并入月报
        assert "¥300" in report   # 农业支出并入月报

    def test_state_has_23_tables(self):
        assert len(self.state.VALID_TABLES) == 23
        assert "season_calendar" in self.state.DICT_TABLES
        assert "inventory" in self.state.DICT_TABLES
        assert "market_prices" in self.state.LIST_TABLES
        assert "livestock_log" in self.state.LIST_TABLES
        assert "subsidy_log" in self.state.LIST_TABLES
        assert "risk_log" in self.state.LIST_TABLES
        assert "brand_assets" in self.state.LIST_TABLES
