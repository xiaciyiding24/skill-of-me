# -*- coding: utf-8 -*-
"""coffee-company 核心运营脚本单元测试(此前未覆盖)

覆盖 payroll / inventory / backup / notify / dashboard。
隔离:独立 COFFEE_MEMORY_DIR + reload config/state;输出目录打到 tmpdir。
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.dont_write_bytecode = True


class Isolated:
    """隔离基类:memory 与输出目录均指向临时目录。"""

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        os.environ["COFFEE_MEMORY_DIR"] = self.tmpdir
        import importlib
        import config
        import state
        importlib.reload(config)
        config.OUTPUTS_DIR = Path(self.tmpdir) / "outputs"
        config.OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
        importlib.reload(state)   # 使用新 MEMORY_DIR
        self.state = state
        self.cfg = config

    def teardown_method(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)


# ============================================================
# 1. payroll.py 工资
# ============================================================

class TestPayroll(Isolated):
    """工资计算:个税/司龄津贴/工资条。"""

    def test_income_tax_deduction(self):
        """回归:个税扣 5000 起征点(6000→30,10000→290)。"""
        import payroll
        assert payroll.calc_income_tax(6000) == 30.0
        assert payroll.calc_income_tax(10000) == 290.0
        assert payroll.calc_income_tax(5000) == 0.0
        assert payroll.calc_income_tax(3000) == 0.0

    def test_income_tax_high_bracket(self):
        import payroll
        # 50000 gross → taxable 45000 → annual 540000 → 30% 档
        assert payroll.calc_income_tax(50000) == 9090.0

    def test_tenure_bonus(self):
        import payroll
        assert payroll.calc_tenure_bonus("2023-01-01", 8, 2026) == 600  # 3 年
        assert payroll.calc_tenure_bonus("2026-06-01", 8, 2026) == 0    # 不满 1 年
        assert payroll.calc_tenure_bonus("bad-date", 8, 2026) == 0     # 无效日期

    def test_calc_payroll_structure(self):
        import payroll
        r = payroll.calc_payroll({
            "id": "E001", "name": "老王", "position": "技术员",
            "base_salary_cny": 6000, "hire_date": "2023-01-01",
            "performance_score": 4.0,
        }, month=8, year=2026)
        assert r["employee_id"] == "E001"
        assert r["month"] == "2026-08"
        assert r["perf_coefficient"] == 1.0      # 4 分 → 1.0
        assert r["tenure_bonus_cny"] == 600      # 3 年
        assert r["gross_cny"] == 6000 + 6000 + 600  # base + perf + tenure
        assert r["net_cny"] == round(r["gross_cny"] - r["income_tax_cny"], 2)
        assert r["net_usd"] > 0


# ============================================================
# 2. inventory.py 库存
# ============================================================

class TestInventory(Isolated):
    """库存:入库/出库 FIFO/溯源/总览/临期/采购。"""

    def test_stock_in_out(self):
        import inventory
        b = inventory.stock_in("TOMATO-001", 50, "番茄", category="农产品", origin="山东")
        assert b["quantity_kg"] == 50
        assert b["category"] == "农产品"
        r = inventory.stock_out("番茄", 10, batch_id="TOMATO-001")
        assert r["success"] is True
        trace = inventory.trace_batch("TOMATO-001")
        assert trace["count"] == 2                 # 1 入 + 1 出
        assert trace["batch"]["quantity_kg"] == 40

    def test_stock_insufficient(self):
        import inventory
        inventory.stock_in("B1", 10, "番茄")
        r = inventory.stock_out("番茄", 20, batch_id="B1")
        assert "error" in r
        assert "库存不足" in r["error"]

    def test_stock_out_unknown_batch(self):
        import inventory
        r = inventory.stock_out("番茄", 5, batch_id="不存在")
        assert "error" in r

    def test_stock_out_fifo(self):
        import inventory
        inventory.stock_in("T-OLD", 30, "番茄", entry_date="2026-10-01")
        inventory.stock_in("T-NEW", 30, "番茄", entry_date="2026-10-20")
        inventory.stock_out("番茄", 40)
        trace_old = inventory.trace_batch("T-OLD")
        trace_new = inventory.trace_batch("T-NEW")
        assert trace_old["batch"]["quantity_kg"] == 0
        assert trace_new["batch"]["quantity_kg"] == 20

    def test_stock_summary(self):
        import inventory
        inventory.stock_in("B-FRESH", 50, "番茄", category="农产品")
        inventory.stock_in("B-PROCESS", 20, "番茄酱", category="加工品")
        s = inventory.stock_summary()
        assert s["total_batches"] == 2
        assert s["by_category"]["农产品"] == 50
        assert s["by_category"]["加工品"] == 20
        assert s["total_quantity_kg"] == 70

    def test_expiring_batches(self):
        import inventory
        from datetime import date, timedelta
        soon = (date.today() + timedelta(days=3)).isoformat()
        inventory.stock_in("B-EXP", 12, "生菜", expiry_date=soon)
        rows = inventory.expiring_batches(days=7)
        assert any(r["batch_id"] == "B-EXP" for r in rows)

    def test_low_stock_detection(self):
        import inventory
        inventory.stock_in("B-LOW", 5, "番茄")   # <10 但 >0
        s = inventory.stock_summary()
        assert "B-LOW" in s["low_stock_batches"]

    def test_purchase_order(self):
        import inventory
        po = inventory.create_purchase_order("农资公司", "有机肥", 200, "kg", 1.5)
        assert po["po_id"].startswith("PO-")
        assert po["total_cny"] == 300.0
        s = inventory.stock_summary()
        assert s["pending_purchase_orders"] == 1

    def test_cross_process_persistence(self):
        """回归:库存数据持久化在 memory/inventory.json(修复跨进程丢失)。"""
        import inventory
        inventory.stock_in("PERSIST-1", 30, "green")
        # 模拟新进程:重新读文件
        import json
        data = json.loads((Path(self.tmpdir) / "inventory.json").read_text(encoding="utf-8"))
        assert len(data["batches"]) == 1
        assert data["batches"][0]["batch_id"] == "PERSIST-1"


# ============================================================
# 3. backup.py 备份
# ============================================================

class TestBackup(Isolated):
    """备份:save/list/restore/export。"""

    def setup_method(self):
        super().setup_method()
        import backup
        backup.BACKUP_DIR = Path(self.tmpdir) / "backups"
        backup.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        self.backup = backup

    def test_save_and_list(self):
        self.state.append("alerts", {"msg": "test"})
        path = self.backup.save_backup(name="测试备份")
        assert Path(path).exists()
        backups = self.backup.list_backups()
        assert len(backups) >= 1
        assert backups[0]["file"].endswith(".zip")

    def test_restore_roundtrip(self):
        self.state.append("employees", {"name": "张三", "role": "技术员"})
        path = self.backup.save_backup(name="roundtrip")
        # 清空 employees 再恢复
        self.state.write("employees", [])
        r = self.backup.restore_backup(path)
        assert r["success"] is True
        emps = self.state.read("employees")
        assert len(emps) == 1
        assert emps[0]["name"] == "张三"

    def test_restore_missing_file(self):
        r = self.backup.restore_backup("不存在.zip")
        assert "error" in r

    def test_export_csv_list_table(self):
        self.state.append("alerts", {"msg": "a"})
        r = self.backup.export_csv("alerts", output_dir=str(Path(self.tmpdir) / "out"))
        assert r["success"] is True
        assert Path(r["output"]).exists()
        assert r["rows"] == 1

    def test_export_csv_unknown_table(self):
        r = self.backup.export_csv("不存在的表")
        assert "error" in r

    def test_export_csv_dict_table(self):
        self.state.upsert("company_state", "company", {"name": "测试"})
        r = self.backup.export_csv("company_state", output_dir=str(Path(self.tmpdir) / "out"))
        assert r["success"] is True
        assert r["rows"] >= 1


# ============================================================
# 4. notify.py 通知
# ============================================================

class TestNotify(Isolated):
    """通知:无 SMTP 生成 .eml 草稿,微信出稿件,写 email_log。"""

    def test_send_email_draft(self):
        import notify
        r = notify.send_email("a@x.com", "测试主题", "正文")
        assert r["status"] == "draft"
        assert Path(r["draft_path"]).exists()

    def test_email_log_written(self):
        import notify
        notify.send_email("a@x.com", "主题2", "正文2")
        logs = self.state.read("email_log")
        assert len(logs) == 1
        assert logs[0]["to"] == "a@x.com"
        assert logs[0]["status"] == "draft"

    def test_send_wechat_draft(self):
        import notify
        r = notify.send_wechat_draft("杭州鲜农商贸", "合同已发,请查收")
        assert r["status"] == "draft"
        content = Path(r["draft_path"]).read_text(encoding="utf-8")
        assert "合同已发,请查收" in content

    def test_build_message_with_attachment(self):
        import notify
        att = Path(self.tmpdir) / "note.txt"
        att.write_text("hello", encoding="utf-8")
        msg = notify._build_message("a@x.com", "主题", "正文", [str(att)])
        # 附件应被编码进 MIME
        assert any("note.txt" in str(p) for p in msg.walk() if p.get_content_disposition())
        assert msg["To"] == "a@x.com"


# ============================================================
# 5. dashboard.py 仪表盘
# ============================================================

class TestDashboard(Isolated):
    """仪表盘:日报/周报/月报均为 Markdown 文本。"""

    def _add_income(self, amount, date_str):
        from state import read, write
        data = read("finance")
        data.setdefault("transactions", []).append({
            "type": "收入", "date": date_str, "period": date_str[:7],
            "amount_cny": amount,
        })
        write("finance", data)

    def test_daily_report(self):
        from dashboard import daily_report
        report = daily_report()
        assert "日报" in report
        assert "现金流" in report

    def test_weekly_report(self):
        from dashboard import weekly_report
        report = weekly_report()
        assert "周报" in report
        assert "营收" in report

    def test_monthly_report_contains_income(self):
        from dashboard import monthly_report
        from datetime import date
        today = date.today()
        self._add_income(400, today.isoformat())
        report = monthly_report()
        assert "¥400" in report

    def test_reports_include_farm_transactions(self):
        """农业收支(type=收入)自动并入经营报表。"""
        from dashboard import daily_report
        from datetime import date
        self._add_income(888, date.today().isoformat())
        assert "¥888" in daily_report()
