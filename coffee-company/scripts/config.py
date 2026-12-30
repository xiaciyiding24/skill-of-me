#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""coffee-company(一人农业公司)· 全局配置常量

所有脚本统一从此处读取常量,杜绝硬编码。
环境变量优先于本文件的默认值。
"""
from __future__ import annotations
import os
import sys
sys.dont_write_bytecode = True
from pathlib import Path

# ---------------------------------------------------------------------------
# 路径常量
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent  # coffee-company/
MEMORY_DIR = Path(os.environ.get("COFFEE_MEMORY_DIR", str(BASE_DIR / "memory")))
ASSETS_DIR = BASE_DIR / "assets"
CONTRACT_TEMPLATES_DIR = BASE_DIR / "contract_templates"
KB_DIR = BASE_DIR / "kb"  # ima 本地知识库运行时填充


def _external_dir(env_name: str, fallback: str) -> Path:
    """运行时产物目录默认放 skill 外部(tempdir),可用环境变量覆盖。

    禁止在 skill 包内生成 .pptx/.zip/.mp4/.eml/.csv 等二进制文件
    (平台上传会被拒);报表/晨报等运行产物也一并外置,避免污染安装目录。
    """
    v = os.environ.get(env_name)
    if v:
        return Path(v)
    import tempfile
    return Path(tempfile.gettempdir()) / fallback


OUTPUTS_DIR = _external_dir("COFFEE_OUTPUTS_DIR", "coffee-company/outputs")
MEETINGS_ASSETS_DIR = _external_dir("COFFEE_MEETINGS_DIR", "coffee-company/meetings")
RECORDINGS_DIR = _external_dir("COFFEE_RECORDINGS_DIR", "coffee-company/recordings")
TRANSCRIPTS_DIR = _external_dir("COFFEE_TRANSCRIPTS_DIR", "coffee-company/transcripts")
BACKUP_DIR = _external_dir("COFFEE_BACKUP_DIR", "coffee-company/backups")
REPORTS_DIR = _external_dir("COFFEE_REPORTS_DIR", "coffee-company/reports")

# 公司默认名(company_state 未初始化时用于合同/PPT 抬头)
DEFAULT_COMPANY_NAME = os.environ.get("COFFEE_COMPANY_NAME", "一人农业公司")

# ---------------------------------------------------------------------------
# 财务常量
# ---------------------------------------------------------------------------
EXCHANGE_RATE_CNY_PER_USD = float(os.environ.get("COFFEE_EXCHANGE_RATE", "7.25"))

# 中国个税 7 级累计预扣预缴表(年化口径)
# (年累计应纳税所得额上限, 税率%, 速算扣除数)
TAX_BRACKETS = [
    (36000, 0.03, 0),
    (144000, 0.10, 2520),
    (300000, 0.20, 16920),
    (420000, 0.25, 31920),
    (660000, 0.30, 52920),
    (960000, 0.35, 85920),
    (float("inf"), 0.45, 181920),
]

# 绩效系数映射(performance_score 5 分制 -> 0.6~1.3 系数)
def perf_coefficient(performance_score: float) -> float:
    """5 分制绩效分 -> 0.6~1.3 系数。"""
    return max(0.6, min(1.3, round(0.6 + max(0, performance_score - 2) * 0.2, 2)))

# 司龄津贴:每年 200 元,封顶 2000
TENURE_BONUS_PER_YEAR_CNY = 200
TENURE_BONUS_CAP_CNY = 2000

# 起征点(月度减除费用)
TAX_MONTHLY_DEDUCTION_CNY = 5000

# ---------------------------------------------------------------------------
# 农业经营常量
# ---------------------------------------------------------------------------
# 农业免税
TAX_FREE_PRODUCT = True                       # 农业生产者销售自产农产品免征增值税
SMALL_BUSINESS_THRESHOLD = 100_000            # 小规模纳税人月销 10 万以下免征

# 农业收支识别口径(dashboard / agri_reports 共用,避免各写一套)
AGRI_REVENUE_CHANNELS = {
    "批发", "零售", "农贸市场", "社区团购", "团购", "电商",
    "餐饮", "直供", "订单农业", "采摘", "直播",
}
AGRI_EXPENSE_CATEGORIES = {
    "农资", "种子", "种苗", "化肥", "农药", "饲料", "兽药",
    "雇工", "土地", "农机", "水电", "防疫", "包装", "物流",
}

# 亩产基准（kg/亩）
YIELD_BENCHMARKS = {
    "水稻": (450, 650),
    "小麦": (350, 500),
    "玉米": (450, 700),
    "大白菜": (4500, 7000),
    "番茄": (4000, 7000),
    "黄瓜": (4000, 6000),
    "苹果": (1500, 3000),
    "柑橘": (2000, 4000),
    "葡萄": (1000, 2000),
    "草莓": (1500, 2500),
}

# 养殖出栏参数
LIVESTOCK_BENCHMARKS = {
    "蛋鸡_产蛋率": (0.70, 0.90),
    "蛋鸡_料蛋比": (2.2, 2.5),
    "肉鸡_出栏体重_kg": (2.0, 3.0),
    "生猪_出栏体重_kg": (110, 130),
    "生猪_料肉比": (2.8, 3.2),
    "肉牛_出栏月龄": (18, 24),
    "草鱼_出塘规格_kg": (1.5, 2.5),
}

# 农药安全间隔期（天）
PESTICIDE_INTERVAL = {
    "有机磷": 14,
    "拟除虫菊酯": 7,
    "新烟碱": 14,
    "生物源(Bt等)": 0,
    "杀菌剂_三唑": 14,
}

# 兽药休药期（天）
VETERINARY_WITHDRAWAL = {
    "青霉素": 7,
    "土霉素": 7,
    "恩诺沙星": 8,
    "磺胺类": 28,
    "伊维菌素": 14,
    "阿苯达唑": 14,
}

# 农业补贴基准（元/亩 或 元/头保额）
SUBSIDY_BENCHMARKS = {
    "耕地地力保护": (100, 200),
    "种粮直补_水稻": (100, 150),
    "种粮直补_小麦": (80, 120),
    "种粮直补_玉米": (70, 100),
    "能繁母猪保险": 1000,
    "育肥猪保险": 800,
    "水稻保险": 600,
    "小麦保险": 500,
}

# 雇工日薪（元/天）
EMPLOYEE_DAILY_RATE = {
    "散工": (100, 200),
    "技术工": (200, 400),
    "机械操作": (250, 500),
    "技术工_管理": (300, 500),
}

# 农资常见单价（元/kg 或 元/只/头）
INPUT_PRICES = {
    "尿素": 2.5,
    "复合肥_15-15-15": 3.5,
    "有机肥_商品": 1.5,
    "土鸡饲料": 3.5,
    "猪浓缩料": 5.0,
    "鸡苗": 3.5,
    "猪苗_30kg": 600,
    "牛苗_200kg": 4500,
}

# 24 节气（农事关键节点）
SOLAR_TERMS = [
    "立春", "雨水", "惊蛰", "春分", "清明", "谷雨",
    "立夏", "小满", "芒种", "夏至", "小暑", "大暑",
    "立秋", "处暑", "白露", "秋分", "寒露", "霜降",
    "立冬", "小雪", "大雪", "冬至", "小寒", "大寒",
]

# 农业风险阈值（risk_alert.py 使用，替代脚本内硬编码）
FARM_RISK_THRESHOLDS = {
    "cashflow_runway_urgent_months": 2,   # 现金可维持 <2 月 → urgent
    "cashflow_runway_warning_months": 4,  # <4 月 → warning
    "price_anomaly_pct": 15.0,            # 单日涨跌 >15% 视为异常
    "price_crash_factor": 0.85,           # 跌破区间下限 ×0.85 预警
    "price_spike_factor": 1.20,           # 高于区间上限 ×1.20 预警
}

# 种植成本基准(planting_plan.py plan_plot 使用,元/亩)
PLANTING_COST_PER_MU = {
    "labor_cny": 200,                     # 每亩人工成本(含雇工/自有工折价)
    "land_cny": 800,                      # 每亩土地租金(或自有地机会成本)
}

# ---------------------------------------------------------------------------
# 农业天气阈值(weather.py / risk_alert.py 共用)
# ---------------------------------------------------------------------------
WEATHER_THRESHOLDS = {
    "rainfall_24h_mm_warning": 80,     # 24h 降雨>80mm -> 排水+抢收
    "temp_min_frost_c": 5,             # 最低温<5°C -> 幼苗覆盖防霜布
    "temp_max_heat_c": 32,             # 最高温>32°C -> 遮阳网+增滴灌
    "wind_level_warning": 10,          # 风速>10 级 -> 加固支架,停止登高
    "dry_days_warning": 10,            # 连续无雨>10 天 -> 启动灌溉
    "humidity_high_pct": 85,           # 高湿>85% -> 病害风险
    "humidity_high_hours": 48,         # 持续 48h -> 真菌性病害风险
}

# 天气数据源(和风天气)。无 key 时自动用 assets/mock_weather.json 并标注模拟。
WEATHER_API_KEY = os.environ.get("QWEATHER_API_KEY", "")
WEATHER_API_HOST = os.environ.get("QWEATHER_API_HOST", "https://devapi.qweather.com")
WEATHER_TIMEOUT_S = float(os.environ.get("QWEATHER_TIMEOUT", "8"))
WEATHER_DEFAULT_DAYS = 3

# 财务指标门槛(综合分析用)
FINANCE_THRESHOLDS = {
    "runway_months_warning": 3,          # 现金可维持<3 月告警
    "agri_revenue_ratio_low_pct": 30,    # 农业收入占比偏低线
    "profit_margin_low_pct": 10,         # 净利率偏低线
}

# ---------------------------------------------------------------------------
# 政策性农业保险基准(insurance.py)
# coverage_per_unit: 单位保额(元/亩、元/头、元/只)
# premium_rate: 保险费率; gov_subsidy_rate: 财政保费补贴比例(以当地文件为准)
# ---------------------------------------------------------------------------
INSURANCE_PLANS = {
    "水稻种植险": {
        "category": "种植", "target": "水稻", "unit": "亩",
        "coverage_per_unit_cny": 600, "premium_rate": 0.06, "gov_subsidy_rate": 0.80,
        "risks": ["洪涝", "干旱", "病虫害", "倒伏"],
        "materials": ["土地承包经营权证", "种植面积确认表", "身份证", "一卡通"],
    },
    "小麦种植险": {
        "category": "种植", "target": "小麦", "unit": "亩",
        "coverage_per_unit_cny": 500, "premium_rate": 0.06, "gov_subsidy_rate": 0.80,
        "risks": ["冻害", "干旱", "干热风", "病虫害"],
        "materials": ["土地承包经营权证", "种植面积确认表", "身份证", "一卡通"],
    },
    "玉米种植险": {
        "category": "种植", "target": "玉米", "unit": "亩",
        "coverage_per_unit_cny": 500, "premium_rate": 0.06, "gov_subsidy_rate": 0.80,
        "risks": ["洪涝", "干旱", "风灾", "病虫害"],
        "materials": ["土地承包经营权证", "种植面积确认表", "身份证", "一卡通"],
    },
    "能繁母猪养殖险": {
        "category": "养殖", "target": "生猪", "unit": "头",
        "coverage_per_unit_cny": 1000, "premium_rate": 0.06, "gov_subsidy_rate": 0.80,
        "risks": ["疫病", "意外死亡", "自然灾害"],
        "materials": ["动物防疫条件合格证", "耳标清单", "养殖档案", "身份证"],
    },
    "育肥猪养殖险": {
        "category": "养殖", "target": "生猪", "unit": "头",
        "coverage_per_unit_cny": 800, "premium_rate": 0.05, "gov_subsidy_rate": 0.80,
        "risks": ["疫病", "意外死亡", "自然灾害"],
        "materials": ["动物防疫条件合格证", "存栏清单", "养殖档案", "身份证"],
    },
    "家禽养殖险": {
        "category": "养殖", "target": "家禽", "unit": "只",
        "coverage_per_unit_cny": 30, "premium_rate": 0.05, "gov_subsidy_rate": 0.70,
        "risks": ["疫病", "极端天气", "意外死亡"],
        "materials": ["动物防疫条件合格证", "存栏清单", "养殖档案", "身份证"],
    },
    "肉牛养殖险": {
        "category": "养殖", "target": "肉牛", "unit": "头",
        "coverage_per_unit_cny": 8000, "premium_rate": 0.05, "gov_subsidy_rate": 0.70,
        "risks": ["疫病", "意外死亡", "自然灾害"],
        "materials": ["动物防疫条件合格证", "耳标清单", "养殖档案", "身份证"],
    },
}
INSURANCE_TARGET_ALIASES = {
    "水稻": ("水稻",), "小麦": ("小麦",), "玉米": ("玉米",),
    "生猪": ("生猪", "能繁母猪", "育肥猪"),
    "家禽": ("肉鸡", "蛋鸡", "鸡", "鸭", "鹅"),
    "肉牛": ("肉牛", "牛"),
}
INSURANCE_DISCLAIMER = "保额、费率与财政补贴比例以当地农业农村局/承保机构当年条款为准。"

# ---------------------------------------------------------------------------
# 腾讯会议 REST API
# ---------------------------------------------------------------------------
TENCENT_APP_ID = os.environ.get("TENCENT_MEETING_APP_ID", "")
TENCENT_SECRET = os.environ.get("TENCENT_MEETING_SECRET", "")
TENCENT_USER_ID = os.environ.get("TENCENT_MEETING_USER_ID", "")
TENCENT_SDK_ID = os.environ.get("TENCENT_MEETING_SDK_ID", TENCENT_APP_ID)
TENCENT_HOST_ID = os.environ.get("TENCENT_MEETING_HOST_ID", TENCENT_USER_ID)
TENCENT_API_BASE = "https://api.meeting.qq.com"

# ---------------------------------------------------------------------------
# ASR 语音转写
# ---------------------------------------------------------------------------
# 优先级:1) 腾讯云 ASR  2) openai-whisper 本地  3) 降级提示手动上传
ASR_TENCENT_SECRET_ID = os.environ.get("TENCENT_ASR_SECRET_ID", "")
ASR_TENCENT_SECRET_KEY = os.environ.get("TENCENT_ASR_SECRET_KEY", "")
ASR_TENCENT_REGION = os.environ.get("TENCENT_ASR_REGION", "ap-shanghai")
ASR_WHISPER_MODEL = os.environ.get("ASR_WHISPER_MODEL", "base")  # tiny/base/small/medium/large

# ---------------------------------------------------------------------------
# 腾讯 ima 知识库(合同模板来源)
# ---------------------------------------------------------------------------
IMA_TOKEN = os.environ.get("IMA_TOKEN", "")
IMA_API_BASE = os.environ.get("IMA_API_BASE", "https://ima.qq.com/api")
IMA_KB_ID = os.environ.get("IMA_KB_ID", "")  # 知识库 ID(存放合同模板)

# ---------------------------------------------------------------------------
# 邮箱 SMTP
# ---------------------------------------------------------------------------
SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "465"))
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASS = os.environ.get("SMTP_PASS", "")
SMTP_FROM_NAME = os.environ.get("SMTP_FROM_NAME", "一人农业公司")
SMTP_USE_SSL = os.environ.get("SMTP_USE_SSL", "1") == "1"

# ---------------------------------------------------------------------------
# 会议类型(13 种)与牵头 Agent 归属
# ---------------------------------------------------------------------------
MEETING_TYPES = {
    "interview": "面试",
    "negotiation": "销售谈判",
    "biz_talk": "商务洽谈",
    "procurement": "采购谈判",
    "board": "经营会",
    "weekly": "周会",
    "monthly": "月会",
    "morning": "晨会",
    "inspection": "远程巡检",
    "creative_review": "营销审片",
    "rnd_review": "新品评审",
    "emergency": "灾害应急",
    "roadshow": "投资人路演",
}

# 会议类型 -> 牵头 Agent(用于 alerts 归属)
MEETING_OWNER = {
    "interview": "HR",
    "negotiation": "销售",
    "biz_talk": "销售",
    "procurement": "老板",
    "board": "老板",
    "weekly": "老板",
    "monthly": "老板",
    "morning": "老板",
    "inspection": "老板",
    "creative_review": "老板",
    "rnd_review": "老板",
    "emergency": "老板",
    "roadshow": "老板",
}


def owner_of(meeting_type: str) -> str:
    """返回某类会议的牵头 Agent,用于 alerts 归属。"""
    return MEETING_OWNER.get(meeting_type, "老板")


def ensure_dirs() -> None:
    """确保所有运行时目录存在。"""
    for d in (MEMORY_DIR, MEETINGS_ASSETS_DIR, RECORDINGS_DIR, TRANSCRIPTS_DIR,
              OUTPUTS_DIR, REPORTS_DIR, KB_DIR, CONTRACT_TEMPLATES_DIR):
        d.mkdir(parents=True, exist_ok=True)


# 启动时确保目录存在
ensure_dirs()
