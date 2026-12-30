# -*- coding: utf-8 -*-
"""coffee-company 循环农业模块单元测试

覆盖 circular_agriculture.py 的核心功能：
- 种植副产品→饲料转化计算
- 养殖粪肥→有机肥转化计算
- 循环农业模式推荐
- 种养协同效益计算
- 错峰用工安排

隔离方式:每次测试独立 COFFEE_MEMORY_DIR
"""
import json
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
        importlib.reload(config)
        importlib.reload(state)
        self.state = state
        self.cfg = config

    def teardown_method(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)


class TestWasteToFeed(Isolated):
    """种植副产品→饲料转化计算"""

    def test_rice_straw(self):
        from circular_agriculture import calc_waste_to_feed
        result = calc_waste_to_feed("水稻", 10)
        
        assert result["crop"] == "水稻"
        assert result["area_mu"] == 10
        assert result["total_feed_kg"] > 0
        
        # 水稻秸秆: 500kg/亩 × 10亩 × 60%转化率 = 3000kg
        assert result["total_feed_kg"] == 3000.0
        
        # 应有秸秆输出
        assert len(result["waste_outputs"]) > 0
        assert any(o["waste_type"] == "秸秆" for o in result["waste_outputs"])

    def test_corn_straw(self):
        from circular_agriculture import calc_waste_to_feed
        result = calc_waste_to_feed("玉米", 5)
        
        # 玉米秸秆: 600kg/亩 × 5亩 × 70%转化率 = 2100kg
        # 玉米麸皮: 50kg/亩 × 5亩 × 90%转化率 = 225kg
        # 合计: 2325kg
        assert result["total_feed_kg"] == 2325.0

    def test_unknown_crop(self):
        from circular_agriculture import calc_waste_to_feed
        result = calc_waste_to_feed("未知作物", 5)
        
        # 未知作物应返回0
        assert result["total_feed_kg"] == 0
        assert len(result["waste_outputs"]) == 0

    def test_feed_value_estimation(self):
        from circular_agriculture import calc_waste_to_feed
        result = calc_waste_to_feed("水稻", 10)
        
        # 饲料价值 = 3000kg × 2.5元/kg = 7500元
        assert result["total_feed_value_cny"] == 7500.0


class TestManureToFertilizer(Isolated):
    """养殖粪肥→有机肥转化计算"""

    def test_pig_manure(self):
        from circular_agriculture import calc_manure_to_fertilizer
        result = calc_manure_to_fertilizer("生猪", 20)
        
        assert result["livestock"] == "生猪"
        assert result["count_head"] == 20
        assert result["manure_total_kg"] > 0
        
        # 生猪: 3kg/头/天 × 20头 × 365天 = 21900kg
        assert result["manure_total_kg"] == 21900.0
        
        # 沤肥后: 21900 × 0.7 = 15330kg
        assert result["compost_total_kg"] == 15330.0
        
        # 可供面积: 15330 / 1000 = 15.33亩
        assert result["mu_supplied"] == 15.3

    def test_chicken_manure(self):
        from circular_agriculture import calc_manure_to_fertilizer
        result = calc_manure_to_fertilizer("肉鸡", 1000)
        
        # 肉鸡: 0.12kg/只/天 × 1000只 × 365天 = 43800kg
        assert result["manure_total_kg"] == 43800.0

    def test_unknown_livestock(self):
        from circular_agriculture import calc_manure_to_fertilizer
        result = calc_manure_to_fertilizer("未知畜禽", 100)
        
        assert "error" in result

    def test_nutrient_content(self):
        from circular_agriculture import calc_manure_to_fertilizer
        result = calc_manure_to_fertilizer("生猪", 10)
        
        nutrients = result["nutrients"]
        assert nutrients["nitrogen_kg"] > 0
        assert nutrients["phosphorus_kg"] > 0
        assert nutrients["potassium_kg"] > 0


class TestCircularModeRecommendation(Isolated):
    """循环农业模式推荐"""

    def test_recommend_for_large_area(self):
        from circular_agriculture import recommend_circular_mode
        recommendations = recommend_circular_mode(20, 100000)
        
        assert len(recommendations) > 0
        
        # 应包含林下养鸡（面积20亩符合）
        modes = [r["mode"] for r in recommendations]
        assert "林下养鸡" in modes

    def test_recommend_for_small_area(self):
        from circular_agriculture import recommend_circular_mode
        recommendations = recommend_circular_mode(2, 100000)
        
        # 小面积应推荐蔬菜大棚+猪圈
        modes = [r["mode"] for r in recommendations]
        assert "蔬菜大棚+猪圈" in modes

    def test_recommend_with_low_budget(self):
        from circular_agriculture import recommend_circular_mode
        recommendations = recommend_circular_mode(10, 5000)
        
        # 低预算应筛选掉高投资模式
        for rec in recommendations:
            investment = rec["investment_cny"]
            # 解析投资范围
            parts = investment.split("-")
            min_investment = int(parts[0].replace(",", ""))
            assert min_investment <= 5000

    def test_recommend_scoring(self):
        from circular_agriculture import recommend_circular_mode
        recommendations = recommend_circular_mode(10, 50000)
        
        # 应按匹配度排序
        if len(recommendations) >= 2:
            assert recommendations[0]["match_score"] >= recommendations[1]["match_score"]


class TestSynergyBenefit(Isolated):
    """种养协同效益计算"""

    def test_synergy_with_both(self):
        from circular_agriculture import calc_synergy_benefit
        crops = [{"crop": "水稻", "area_mu": 10}]
        livestock = [{"species": "生猪", "count_head": 20}]
        
        result = calc_synergy_benefit(crops, livestock)
        
        # 应有饲料和有机肥数据
        assert result["waste_to_feed"]["total_feed_kg"] > 0
        assert result["manure_to_fertilizer"]["total_compost_kg"] > 0
        assert result["synergy_summary"]["annual_savings_cny"] > 0

    def test_synergy_crops_only(self):
        from circular_agriculture import calc_synergy_benefit
        crops = [{"crop": "水稻", "area_mu": 10}]
        livestock = []
        
        result = calc_synergy_benefit(crops, livestock)
        
        # 只有种植，无有机肥
        assert result["waste_to_feed"]["total_feed_kg"] > 0
        assert result["manure_to_fertilizer"]["total_compost_kg"] == 0

    def test_synergy_livestock_only(self):
        from circular_agriculture import calc_synergy_benefit
        crops = []
        livestock = [{"species": "生猪", "count_head": 20}]
        
        result = calc_synergy_benefit(crops, livestock)
        
        # 只有养殖，无饲料转化
        assert result["waste_to_feed"]["total_feed_kg"] == 0
        assert result["manure_to_fertilizer"]["total_compost_kg"] > 0

    def test_self_sufficiency_calculation(self):
        from circular_agriculture import calc_synergy_benefit
        crops = [{"crop": "水稻", "area_mu": 10}]
        livestock = [{"species": "生猪", "count_head": 20}]
        
        result = calc_synergy_benefit(crops, livestock)
        
        # 生猪20头可供应约15亩，总面积10亩，自给率100%
        assert result["synergy_summary"]["organic_fertilizer_self_sufficiency_pct"] >= 100


class TestLaborSchedule(Isolated):
    """错峰用工安排"""

    def test_labor_schedule_basic(self):
        from circular_agriculture import calc_labor_schedule
        crops = [{"crop": "水稻", "area_mu": 10}]
        livestock = [{"species": "生猪", "count_head": 20}]
        
        result = calc_labor_schedule(crops, livestock)
        
        # 应有12个月的数据
        assert len(result["monthly_labor"]) == 12
        
        # 应有峰值月份
        assert result["peak_month"] in range(1, 13)
        assert result["peak_days"] > 0

    def test_harvest_month_has_high_labor(self):
        from circular_agriculture import calc_labor_schedule
        crops = [{"crop": "水稻", "area_mu": 10}]
        livestock = []
        
        result = calc_labor_schedule(crops, livestock)
        
        # 9-10月是秋收高峰
        assert result["monthly_labor"][9]["planting_days"] > 0
        assert result["monthly_labor"][10]["planting_days"] > 0

    def test_labor_suggestions(self):
        from circular_agriculture import calc_labor_schedule
        crops = [{"crop": "水稻", "area_mu": 10}]
        livestock = [{"species": "生猪", "count_head": 20}]
        
        result = calc_labor_schedule(crops, livestock)
        
        # 应有建议
        assert len(result["suggestions"]) > 0


def test_no_bytecode():
    """确保 sys.dont_write_bytecode 生效"""
    assert sys.dont_write_bytecode is True
