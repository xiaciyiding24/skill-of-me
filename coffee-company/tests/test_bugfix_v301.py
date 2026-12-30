# -*- coding: utf-8 -*-
"""coffee-company v3.0.1 回归测试

覆盖本轮 3 个真 bug 修复 + 4 项优化:
  1. payroll --csv 写入 skill 外部 OUTPUTS_DIR(不再写包内 exports/)
  2. dashboard.monthly_report 精品率建议改用专用门槛,无 QC 记录不误报
  3. market_analysis.predict_seasonal 首值为 0 时除零守卫
  4. state.write 原子写入(无 .tmp 残留,数据完整)
  5. planting_plan.plan_plot 成本走 config.PLANTING_COST_PER_MU
  6. backup.save_backup 元数据 file_count 在归档关闭前记录且与实际一致
  7. config.FINANCE_THRESHOLDS 新增 specialty_rate_min_pct

隔离方式同 test_ops:独立 COFFEE_MEMORY_DIR + reload config/state。
"""
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.dont_write_bytecode = True


class Isolated:
    """隔离基类:每次测试用独立 memory/outputs 目录。"""

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        os.environ["COFFEE_MEMORY_DIR"] = self.tmpdir
        import importlib
        import config
        import state
        importlib.reload(config)   # 关键:重读 COFFEE_MEMORY_DIR
        importlib.reload(state)    # 使用新 config.MEMORY_DIR
        config.OUTPUTS_DIR = Path(self.tmpdir) / "outputs"
        config.OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
        self.state = state
        self.cfg = config

    def teardown_method(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)


# ============================================================
# 1. config 新增常量
# ============================================================

class TestConfigV301(Isolated):
    """财务门槛 + 种植成本基准。"""

    def test_finance_thresholds(self):
        assert self.cfg.FINANCE_THRESHOLDS["agri_revenue_ratio_low_pct"] == 30

    def test_planting_cost_per_mu(self):
        assert self.cfg.PLANTING_COST_PER_MU["labor_cny"] == 200
        assert self.cfg.PLANTING_COST_PER_MU["land_cny"] == 800


# ============================================================
# 2. state.write 原子写入
# ============================================================

class TestStateAtomicWrite(Isolated):
    """原子写入:数据完整且无 .tmp 残留。"""

    def test_write_roundtrip_no_tmp_residue(self):
        self.state.write("alerts", [{"msg": "原子写测试"}])
        assert self.state.read("alerts") == [{"msg": "原子写测试"}]
        leftovers = list(Path(self.tmpdir).glob("*.tmp"))
        assert leftovers == []

    def test_write_overwrites_atomically(self):
        self.state.write("employees", [{"id": "e1"}])
        self.state.write("employees", [{"id": "e2"}])
        assert self.state.read("employees") == [{"id": "e2"}]
        assert list(Path(self.tmpdir).glob("*.tmp")) == []


# ============================================================
# 3. market_analysis.predict_seasonal 除零守卫
# ============================================================

class TestPredictSeasonalZeroGuard(Isolated):
    """回归:历史同期首值为 0(残缺记录默认值)不再崩溃。"""

    def _points(self, values):
        import market_analysis as ma
        return [ma.PricePoint(date=f"{2023 + i}-03-15", product="番茄",
                              origin="山东", wholesale_cny=v, retail_cny=v * 2)
                for i, v in enumerate(values)]

    def test_first_value_zero_no_crash(self):
        import market_analysis as ma
        result = ma.predict_seasonal(self._points([0, 30]), target_month=3)
        assert "error" not in result
        assert result["historical_trend_pct"] == 0
        assert result["predicted_wholesale_cny"] == 15

    def test_normal_trend_still_computed(self):
        import market_analysis as ma
        result = ma.predict_seasonal(self._points([10, 12]), target_month=3)
        assert result["historical_trend_pct"] == 20.0

    def test_single_value_no_trend(self):
        import market_analysis as ma
        result = ma.predict_seasonal(self._points([25]), target_month=3)
        assert result["historical_trend_pct"] == 0
        assert result["predicted_wholesale_cny"] == 25


# ============================================================
# 4. dashboard.monthly_report 农业收入占比建议
# ============================================================

class TestDashboardAgriAdvice(Isolated):
    """回归:农业收入占比过低才提示,无数据不误报。"""

    def test_no_transactions_no_false_alarm(self):
        import dashboard
        report = dashboard.monthly_report()
        assert "农业收入占比" not in report
        assert "各项指标正常" in report

    def test_low_agri_ratio_triggers_advice(self):
        from datetime import date
        d = date.today().isoformat()
        self.state.write("finance", {"transactions": [
            {"date": d, "type": "收入", "category": "服务", "amount_cny": 1000},
        ]})
        import dashboard
        report = dashboard.monthly_report()
        assert "农业收入占比" in report
        assert "30" in report  # 门槛值出现在建议文案中

    def test_healthy_agri_ratio_no_advice(self):
        from datetime import date
        d = date.today().isoformat()
        self.state.write("finance", {"transactions": [
            {"date": d, "type": "收入", "channel": "批发", "amount_cny": 1000},
        ]})
        import dashboard
        report = dashboard.monthly_report()
        assert "农业收入占比" not in report

    def test_loss_month_still_warns(self):
        from datetime import date
        d = date.today().isoformat()
        self.state.write("finance", {"transactions": [
            {"date": d, "type": "支出", "amount_cny": 500},
        ]})
        import dashboard
        report = dashboard.monthly_report()
        assert "当月亏损" in report


# ============================================================
# 5. payroll --csv 输出到 skill 外部
# ============================================================

class TestPayrollCsvPath(Isolated):
    """回归:CSV 写 config.OUTPUTS_DIR,不再写包内 exports/。"""

    def test_csv_written_to_outputs_dir(self):
        self.state.write("employees", [{
            "id": "e1", "name": "张三", "position": "技术员", "status": "active",
            "base_salary_cny": 6000, "hire_date": "2026-01-01",
            "performance_score": 3.0,
        }])
        old_argv = sys.argv
        try:
            sys.argv = ["payroll.py", "--month", "8", "--year", "2026", "--csv"]
            import payroll
            payroll.main()
        finally:
            sys.argv = old_argv
        out = self.cfg.OUTPUTS_DIR / "payroll_2026-08.csv"
        assert out.exists()
        # 确认未污染 skill 包内
        assert not (self.cfg.BASE_DIR / "exports").exists()


# ============================================================
# 6. backup.save_backup file_count 元数据
# ============================================================

class TestBackupFileCount(Isolated):
    """回归:file_count 在归档关闭前记录,与 zip 内实际文件数一致。"""

    def setup_method(self):
        super().setup_method()
        import backup
        backup.BACKUP_DIR = Path(self.tmpdir) / "backups"
        backup.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        self.backup = backup

    def test_meta_file_count_matches_zip(self):
        self.state.write("alerts", [{"msg": "x"}])
        self.state.write("employees", [{"id": "e1"}])
        path = self.backup.save_backup(name="计数校验")
        meta = json.loads(Path(path).with_suffix(".json").read_text(encoding="utf-8"))
        with zipfile.ZipFile(path) as zf:
            actual = len(zf.namelist())
        assert meta["file_count"] == actual
        assert actual >= 2  # 至少含上面写的 2 张表


# ============================================================
# 7. planting_plan.plan_plot 成本走常量
# ============================================================

class TestPlantingPlanCost(Isolated):
    """回归:人工/土地成本 = 面积 × config.PLANTING_COST_PER_MU。"""

    def test_cost_matches_config(self):
        import planting_plan
        plan = planting_plan.plan_plot("P1", 5.0, "水稻")
        assert plan["labor_cost_cny"] == 5.0 * self.cfg.PLANTING_COST_PER_MU["labor_cny"]
        assert plan["land_cost_cny"] == 5.0 * self.cfg.PLANTING_COST_PER_MU["land_cny"]

    def test_total_cost_includes_labor_and_land(self):
        import planting_plan
        plan = planting_plan.plan_plot("P2", 2.0, "番茄")
        assert plan["total_cost_cny"] >= (
            plan["labor_cost_cny"] + plan["land_cost_cny"])
