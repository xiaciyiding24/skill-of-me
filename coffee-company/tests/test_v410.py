# -*- coding: utf-8 -*-
"""v4.1.0 可用性加固回归测试。

覆盖:会议 CLI 启动路径、临期库存 CLI、残缺行情日期、人工评分容错、
说话人归类、字符串列表报告、备份恢复/空导出、风险检查自动取数、
state 并发临时文件、自检 CLI 检查。
"""
import importlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.dont_write_bytecode = True


class Isolated:
    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        os.environ["COFFEE_MEMORY_DIR"] = self.tmpdir
        import config
        import state
        importlib.reload(config)
        importlib.reload(state)
        config.OUTPUTS_DIR = Path(self.tmpdir) / "outputs"
        config.REPORTS_DIR = Path(self.tmpdir) / "reports"
        config.BACKUP_DIR = Path(self.tmpdir) / "backups"
        for d in (config.OUTPUTS_DIR, config.REPORTS_DIR, config.BACKUP_DIR):
            d.mkdir(parents=True, exist_ok=True)
        self.config = config
        self.state = state

    def teardown_method(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        os.environ.pop("COFFEE_MEMORY_DIR", None)


class TestEntryPoints:
    def test_meeting_cli_imports_with_only_root_on_path(self):
        """模拟 `python -m meeting.cli`:sys.path 只有 skill 根目录。"""
        saved_path = list(sys.path)
        names = [k for k in sys.modules
                 if k == "meeting" or k.startswith("meeting.")
                 or k in ("config", "state")]
        saved = {k: sys.modules.pop(k) for k in names}
        try:
            sys.path[:] = [str(ROOT)]
            cli = importlib.import_module("meeting.cli")
            assert callable(cli.main)
        finally:
            sys.path[:] = saved_path
            for k in list(sys.modules):
                if k == "meeting" or k.startswith("meeting.") or k in ("config", "state"):
                    sys.modules.pop(k, None)
            sys.modules.update(saved)

    def test_compat_entry_point_imports(self):
        spec = importlib.util.spec_from_file_location(
            "_v410_meeting_automation", SCRIPTS / "meeting_automation.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        assert callable(mod.cli.main)

    def test_selfcheck_detects_cli(self):
        import selfcheck
        assert selfcheck.check_cli()["ok"] is True


class TestCorrectness(Isolated):
    def test_inventory_expiring_cli(self, capsys):
        import inventory
        inventory.stock_in("B-1", 5.0, "番茄", expiry_date="2020-01-01")
        sys.argv = ["inventory.py", "expiring", "--days", "7"]
        inventory.cli()
        rows = json.loads(capsys.readouterr().out)
        assert any(r["batch_id"] == "B-1" for r in rows)

    def test_market_predict_ignores_invalid_dates(self):
        import market_analysis as ma
        points = [
            ma.PricePoint("2025-06-01", "番茄", "产地", 4.0, 6.0),
            ma.PricePoint("not-a-date", "番茄", "产地", 0.0, 0.0),
            ma.PricePoint("", "番茄", "产地", 0.0, 0.0),
            ma.PricePoint("2026-06-01", "番茄", "产地", 5.0, 7.0),
        ]
        result = ma.predict_seasonal(points, 6)
        assert result["sample_count"] == 2

    def test_invalid_manual_score_falls_back(self):
        from meeting import scorecard
        result = scorecard.score_interview(
            "我: 我负责过 100 亩基地,完成销售目标", override={"实操表现": "高"})
        assert result["实操表现"]["source"] == "heuristic"

    def test_self_statement_is_not_our_side(self):
        from meeting import assist
        theirs, ours = assist._parse_speakers("我: 我负责基地日常管理")
        assert theirs and not ours

    def test_reports_accept_string_lists(self):
        from meeting import reports
        r1 = reports.generate_inspection_report(
            "BATCH-1", "地块 A", ["长势", "病虫害"], ["明天复查"],
            output_path=Path(self.tmpdir) / "inspection.md")
        assert Path(r1["md"]).exists()
        r2 = reports.generate_creative_review_report(
            ["素材一", "素材二"], output_path=Path(self.tmpdir) / "review.md")
        assert Path(r2["md"]).exists()

    def test_state_write_leaves_no_temp_file(self):
        for i in range(5):
            self.state.write("alerts", [{"msg": str(i)}])
        assert not list(Path(self.tmpdir).glob("*.tmp"))


class TestDataIntegrity(Isolated):
    def test_backup_restores_reports(self):
        import backup
        backup.BACKUP_DIR = self.config.BACKUP_DIR
        backup.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        report = self.config.REPORTS_DIR / "note.md"
        report.write_text("会议纪要", encoding="utf-8")
        archive = backup.save_backup(name="回归")
        report.unlink()
        result = backup.restore_backup(archive)
        assert result["reports_restored"] == 1
        assert report.exists()

    def test_export_empty_table_creates_file(self):
        import backup
        out = Path(self.tmpdir) / "empty"
        result = backup.export_csv("alerts", output_dir=str(out))
        assert (out / "alerts.csv").exists()
        assert result["rows"] == 0

    def test_risk_check_reads_state_inputs(self):
        import risk_alert
        self.state.upsert("finance", "cash_balance", {"cny": 100000})
        self.state.upsert("finance", "monthly_budget", {"cny": 50000})
        self.state.upsert("finance", "income_summary", {"this_month_cny": 20000})
        self.state.append("plantation_log", {"crop": "水稻", "plot_id": "P1"})
        cash, burn, revenue, crops = risk_alert._check_inputs_from_state()
        assert (cash, burn, revenue) == (100000.0, 50000.0, 20000.0)
        assert "水稻" in crops

    def test_calendar_yearless_due_rolls_over(self):
        from meeting.calendar import _parse_due_date
        assert _parse_due_date("1-5 前", date(2026, 12, 31)) == date(2027, 1, 5)
