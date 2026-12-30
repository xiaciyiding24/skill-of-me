# -*- coding: utf-8 -*-
"""inventory.py 农产品批次模型测试:旧 schema 迁移 / FIFO / 保质期。"""
import os
import shutil
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.dont_write_bytecode = True


class Isolated:
    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        os.environ["COFFEE_MEMORY_DIR"] = self.tmpdir
        import importlib
        import config
        import state
        importlib.reload(config)
        importlib.reload(state)
        self.state = state
        self.cfg = config

    def teardown_method(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)


class TestMigration(Isolated):
    def test_legacy_fields_migrated(self):
        import inventory
        self.state.write("inventory", {
            "batches": [{
                "batch_id": "OLD-1", "bean_type": "green", "stock_kg": 30,
                "product": "旧批次", "status": "in_stock",
            }],
            "stock_movements": [], "purchase_orders": [], "version": 1,
        })
        stock = inventory.stock_summary()
        assert stock["by_category"]["农产品"] == 30
        raw = self.state.read("inventory")
        assert raw["version"] == inventory.INVENTORY_VERSION
        assert "stock_kg" not in raw["batches"][0]
        assert raw["batches"][0]["quantity_kg"] == 30

    def test_invalid_category_rejected(self):
        import inventory
        try:
            inventory.stock_in("B-X", 10, "某物", category="不存在的类别")
        except ValueError as exc:
            assert "未知库存类别" in str(exc)
        else:
            raise AssertionError("应拒绝未知类别")

    def test_non_positive_quantity_rejected(self):
        import inventory
        try:
            inventory.stock_in("B-0", 0)
        except ValueError:
            pass
        else:
            raise AssertionError("应拒绝 0 入库")


class TestFifoAndExpiry(Isolated):
    def test_fifo_deduction_across_batches(self):
        import inventory
        inventory.stock_in("B-OLD", 20, "生菜", entry_date="2026-10-01")
        inventory.stock_in("B-NEW", 20, "生菜", entry_date="2026-10-10")
        r = inventory.stock_out("生菜", 25)
        assert sorted(d["batch_id"] for d in r["deductions"]) == ["B-NEW", "B-OLD"]
        assert inventory.trace_batch("B-OLD")["batch"]["quantity_kg"] == 0
        assert inventory.trace_batch("B-NEW")["batch"]["quantity_kg"] == 15

    def test_depleted_excluded_from_expiring(self):
        import inventory
        soon = (date.today() + timedelta(days=2)).isoformat()
        inventory.stock_in("B-DONE", 10, "菠菜", expiry_date=soon)
        inventory.stock_out("菠菜", 10)
        assert inventory.expiring_batches(7) == []

    def test_expired_included(self):
        import inventory
        past = (date.today() - timedelta(days=1)).isoformat()
        inventory.stock_in("B-PAST", 5, "菠菜", expiry_date=past)
        rows = inventory.expiring_batches(7)
        assert rows[0]["days_left"] == -1

    def test_trace_unknown(self):
        import inventory
        assert "error" in inventory.trace_batch("NOPE")
