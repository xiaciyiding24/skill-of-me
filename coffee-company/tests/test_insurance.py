# -*- coding: utf-8 -*-
"""insurance.py 单元测试:保费测算 / 推荐匹配 / 投保记录。"""
import os
import shutil
import sys
import tempfile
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
        self.cfg = config
        self.state = state

    def teardown_method(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)


class TestQuote(Isolated):
    def test_rice_quote_math(self):
        import insurance
        q = insurance.quote("水稻种植险", 10)
        assert q["coverage_cny"] == 6000
        assert q["premium_cny"] == 360
        assert q["gov_subsidy_cny"] == 288
        assert q["self_paid_cny"] == 72
        assert q["unit"] == "亩"
        assert q["materials"]

    def test_unknown_plan_raises(self):
        import insurance
        try:
            insurance.quote("不存在的险种", 10)
        except ValueError as exc:
            assert "未知保险" in str(exc)
        else:
            raise AssertionError("应抛 ValueError")

    def test_negative_quantity_raises(self):
        import insurance
        try:
            insurance.quote("水稻种植险", -1)
        except ValueError:
            pass
        else:
            raise AssertionError("应抛 ValueError")


class TestRecommend(Isolated):
    def test_crop_and_poultry_matching(self):
        import insurance
        items = insurance.recommend({"水稻": 10}, {"蛋鸡": 200})
        plans = {i["plan"]: i for i in items}
        assert "水稻种植险" in plans
        assert "家禽养殖险" in plans
        assert plans["水稻种植险"]["matched"] == ["水稻"]
        assert plans["家禽养殖险"]["matched"] == ["蛋鸡"]

    def test_sorted_by_self_paid(self):
        import insurance
        items = insurance.recommend({"水稻": 10}, {"蛋鸡": 200})
        self_paid = [i["self_paid_cny"] for i in items]
        assert self_paid == sorted(self_paid)

    def test_no_structure_returns_empty(self):
        import insurance
        assert insurance.recommend({}, {}) == []

    def test_recommend_from_memory(self):
        import insurance
        self.state.write("plantation_log", [
            {"plot_id": "A1", "type": "crop", "crop": "水稻", "area_mu": 12, "status": "growing"},
        ])
        self.state.write("livestock_log", [
            {"batch_id": "L1", "type": "livestock", "species": "蛋鸡",
             "count_head": 300, "status": "growing"},
        ])
        items = insurance.recommend_from_memory()
        plans = {i["plan"] for i in items}
        assert "水稻种植险" in plans
        assert "家禽养殖险" in plans


class TestInsuranceLog(Isolated):
    def test_log_policy_writes_subsidy_table(self):
        import insurance
        rec = insurance.log_policy("水稻种植险", 10)
        assert rec["category"] == "保险"
        assert rec["plan"] == "水稻种植险"
        assert rec["premium_self_cny"] == 72
        rows = self.state.read("subsidy_log")
        assert len(rows) == 1
        assert rows[0]["status"] == "待投保"

    def test_format_recommendation(self):
        import insurance
        text = insurance.format_recommendation(insurance.recommend({"水稻": 10}))
        assert "农业保险建议" in text
        assert "合计保额" in text
        assert "以当地" in text

    def test_format_empty(self):
        import insurance
        assert "未从 memory 读到" in insurance.format_recommendation([])
