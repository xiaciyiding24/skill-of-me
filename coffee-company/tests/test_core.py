# -*- coding: utf-8 -*-
"""coffee-company 核心模块单元测试"""
import json
import os
import sys
import tempfile
from pathlib import Path

# 将 scripts/ 加入 path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.dont_write_bytecode = True


class TestConfig:
    """config.py 常量测试"""

    def test_exchange_rate_default(self):
        import config
        assert config.EXCHANGE_RATE_CNY_PER_USD == 7.25

    def test_perf_coefficient_bounds(self):
        import config
        # 公式: max(0.6, min(1.3, round(0.6 + max(0, score-2) * 0.2, 2)))
        assert config.perf_coefficient(5) == 1.2  # 0.6 + 3*0.2
        assert config.perf_coefficient(3) == 0.8  # 0.6 + 1*0.2
        assert config.perf_coefficient(1) == 0.6  # clamped
        assert config.perf_coefficient(0) == 0.6  # clamped

    def test_tax_brackets_structure(self):
        import config
        assert len(config.TAX_BRACKETS) == 7
        assert config.TAX_MONTHLY_DEDUCTION_CNY == 5000

    def test_weather_thresholds(self):
        import config
        assert config.WEATHER_THRESHOLDS["rainfall_24h_mm_warning"] == 80
        assert config.WEATHER_THRESHOLDS["temp_min_frost_c"] == 5

    def test_agri_thresholds(self):
        import config
        assert config.FINANCE_THRESHOLDS["agri_revenue_ratio_low_pct"] == 30
        assert config.INSURANCE_PLANS["水稻种植险"]["gov_subsidy_rate"] == 0.8

    def test_meeting_types_count(self):
        import config
        assert len(config.MEETING_TYPES) == 13  # v4.0 维持 13 类会议

    def test_meeting_owner_coverage(self):
        import config
        for mt in config.MEETING_TYPES:
            assert mt in config.MEETING_OWNER, f"missing owner for {mt}"

    def test_owner_of(self):
        import config
        assert config.owner_of("interview") == "HR"
        assert config.owner_of("negotiation") == "销售"
        assert config.owner_of("board") == "老板"
        assert config.owner_of("unknown") == "老板"


class TestState:
    """state.py 核心 IO 测试（使用临时目录）"""

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        os.environ["COFFEE_MEMORY_DIR"] = self.tmpdir
        # 重新加载 config + state 以使用新的 MEMORY_DIR
        # (必须 reload config,否则 config.MEMORY_DIR 缓存旧值,state 读不到新目录)
        import importlib
        import config
        import scripts.state as st
        importlib.reload(config)
        importlib.reload(st)
        self.state = st

    def teardown_method(self):
        # 清理
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_write_read_list_table(self):
        self.state.write("alerts", [{"msg": "test"}])
        data = self.state.read("alerts")
        assert len(data) == 1
        assert data[0]["msg"] == "test"

    def test_write_read_dict_table(self):
        self.state.write("company_state", {"company": {"name": "测试"}})
        data = self.state.read("company_state")
        assert data["company"]["name"] == "测试"

    def test_append_list_table(self):
        self.state.write("alerts", [])
        self.state.append("alerts", {"msg": "first"})
        self.state.append("alerts", {"msg": "second"})
        data = self.state.read("alerts")
        assert len(data) == 2
        assert data[0]["ts"] is not None

    def test_batch_append(self):
        self.state.write("alerts", [])
        self.state.batch_append("alerts", [{"msg": "a"}, {"msg": "b"}])
        data = self.state.read("alerts")
        assert len(data) == 2

    def test_upsert_dict_table(self):
        self.state.write("company_state", {})
        self.state.upsert("company_state", "budget", {"total_cny": 100000})
        self.state.upsert("company_state", "budget", {"used_cny": 50000})
        data = self.state.read("company_state")
        assert data["budget"]["total_cny"] == 100000
        assert data["budget"]["used_cny"] == 50000

    def test_upsert_list_table(self):
        self.state.write("employees", [])
        self.state.upsert_list("employees", "name", {"name": "张三", "role": "技术员"})
        self.state.upsert_list("employees", "name", {"name": "张三", "salary": 5000})
        data = self.state.read("employees")
        assert len(data) == 1
        assert data[0]["role"] == "技术员"
        assert data[0]["salary"] == 5000

    def test_query_list_table(self):
        self.state.write("employees", [
            {"name": "张三", "role": "技术员"},
            {"name": "李四", "role": "销售"},
        ])
        results = self.state.query("employees", role="技术员")
        assert len(results) == 1
        assert results[0]["name"] == "张三"

    def test_query_one(self):
        self.state.write("employees", [
            {"name": "张三", "role": "技术员"},
        ])
        r = self.state.query_one("employees", name="张三")
        assert r["role"] == "技术员"
        assert self.state.query_one("employees", name="不存在") is None

    def test_check_health(self):
        self.state.upsert("company_state", "company", {"name": "Solo Elephant"})
        self.state.upsert("finance", "cash_balance",
                          {"cny": 100000, "usd": 0})
        h = self.state.health()
        assert h["ok"] >= 2

    def test_invalid_table_raises(self):
        import pytest
        with pytest.raises(ValueError):
            self.state.read("nonexistent_table")

    def test_append_to_dict_raises(self):
        import pytest
        self.state.write("company_state", {})
        with pytest.raises(TypeError):
            self.state.append("company_state", {"msg": "bad"})


class TestPayroll:
    """payroll.py 工资计算测试"""

    def test_perf_coefficient_values(self):
        import config
        assert config.perf_coefficient(5) == 1.2
        assert config.perf_coefficient(4) == 1.0
        assert config.perf_coefficient(3) == 0.8
        assert config.perf_coefficient(2) == 0.6
        assert config.perf_coefficient(1) == 0.6
        assert config.perf_coefficient(6) == 1.3   # clamped


class TestCRM:
    """crm.py 客户管理测试"""

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        os.environ["COFFEE_MEMORY_DIR"] = self.tmpdir
        import importlib
        import config
        import state            # crm.py 内部 import state(顶层)
        import scripts.state as st
        import scripts.crm as crm_mod
        importlib.reload(config)
        importlib.reload(state)  # crm 用顶层 state,必须一并 reload
        importlib.reload(st)     # 测试读取用 scripts.state
        importlib.reload(crm_mod)
        self.state = st
        self.crm = crm_mod

    def teardown_method(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_add_customer(self):
        cust = self.crm.add_customer("张三测试", email="test@example.com")
        assert cust["name"] == "张三测试"
        assert cust["email"] == "test@example.com"
        assert cust["customer_id"].startswith("CUST-")

    def test_list_customers(self):
        self.crm.add_customer("张三", email="a@x.com")
        self.crm.add_customer("李四", email="b@x.com")
        all_cust = self.state.read("customers")
        assert len(all_cust) >= 2

    def test_find_customer(self):
        self.crm.add_customer("王五", email="wang@x.com")
        found = self.crm.find_customer(name="王五")
        assert found is not None


def test_no_bytecode():
    """确保 sys.dont_write_bytecode 生效"""
    assert sys.dont_write_bytecode is True
