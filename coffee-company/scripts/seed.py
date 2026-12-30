#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Seed all memory JSON files for the agriculture skill.
Usage: python seed.py [--force] [--check] [--company NAME] [--region REGION] [--products A,B,C]

23 张表:公司/员工/天气/种植/验收/研发/销售/财务/营销/告警/会议/合同/
会议知识库/客户/邮件/ASR/行情/养殖/补贴/风险/品牌/节气/库存。

⚠️ 迁移/日常使用只跑 `python seed.py` 补建缺失表;绝不要 `--force`(会清空真实数据)。
"""
import json, sys
sys.dont_write_bytecode = True
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config

MEMORY_DIR = config.MEMORY_DIR

# ---------------------------------------------------------------------------
# 23 张表的初始 schema(黄金参考)
# ---------------------------------------------------------------------------
DEFAULTS = {
    # ---- 公司状态(老板维护)----
    "company_state.json": {
        "company": {"name": "示例家庭农场", "founded": "2026-01",
            "region": "山东", "land_area_mu": 8.0,
            "lat": 36.65, "lon": 117.12},
        "products": ["水稻", "番茄", "蛋鸡"],
        "quarterly_goal": {"quarter": "2026-Q3", "revenue_target_cny": 50000,
            "revenue_target_usd": 6900, "okr": "种养结合循环农业跑通"},
        "budget": {"monthly_cny": 15000, "monthly_usd": 2070,
            "spent_this_month_cny": 0, "pending_purchase": []},
        "fixed_assets": [], "headcount_authorized": 2, "lease": {},
        "version": 3, "last_updated": "",
    },
    # ---- 员工花名册(HR 维护)----
    "employees.json": [],  # 字段: id/name/position/base_salary_cny/hire_date/performance_score/status
    # ---- 天气日志(天气 Agent)----
    "weather_log.json": [],  # 字段: date/region/t_min/t_max/rainfall_mm/wind_level/wind_desc/alerts[]/ts
    # ---- 种植日志(种植 Agent)----
    "plantation_log.json": [],  # 字段: plot_id/type=crop/crop/area_mu/planting_date/growing_days/
                                #        expected_harvest_date/status/budget[]/ts
    # ---- 验收记录(验收 Agent)----
    "qc_records.json": [],  # 字段: batch_id/product/grade/defect_rate/weight_kg/human_signoff/ts
    # ---- 研发管线(研发 Agent)----
    "rnd_pipeline.json": {"trends": [], "candidates": [], "archive": [],
                          "version": 2, "last_updated": ""},
    # ---- 销售管线(销售 Agent)----
    "sales_pipeline.json": {"skus": [], "leads": [], "orders": [],
                            "version": 2, "last_updated": ""},
    # ---- 财务(老板+综合分析)----
    "finance.json": {
        "cash_balance": {"cny": 150000, "usd": 20690},
        "monthly_budget": {"cny": 50000, "usd": 6900},
        "transactions": [], "receivables": [],
        "income_summary": {"this_month_cny": 0, "last_month_cny": 0, "ytd_cny": 0},
        "expense_summary": {"this_month_cny": 0, "last_month_cny": 0, "ytd_cny": 0},
        "version": 2, "last_updated": "",
    },
    # ---- 营销日志(营销 Agent)----
    "marketing_log.json": {"published": [], "tracking": {}, "roi_summary": {},
                           "version": 2, "last_updated": ""},
    # ---- 告警(全员写,老板每天拉)----
    "alerts.json": [],  # 字段: level(info/urgent)/source(agent名)/title/detail/due/resolved/ts
    # ---- 会议元数据(老板/HR/销售)----
    "meetings.json": [],  # 字段: meeting_id/type/title/start_time/duration_minutes/attendees/status/ts
    # ---- 合同草稿(老板采购/销售销售)----
    "contracts.json": [],  # 字段: contract_id/type/partner/sku/quantity/price_cny/price_usd/status/ts
    # ---- 会议知识库(全员沉淀)----
    "meeting_kb.json": [],  # 字段: meeting_id/date/type/decisions[]/actions[]/risks[]/people[]/tags[]/ts
    # ---- 新增:客户邮箱/联系(CRM)----
    "customers.json": [],  # 字段: customer_id/name/company/platform/email/phone/wechat/country/status/first_contact/last_contact/notes/ts
    # ---- 新增:邮件发送日志(notify)----
    "email_log.json": [],  # 字段: to/subject/body_preview/attachments[]/status(sent/draft/failed)/message_id/ts
    # ---- 新增:ASR 转写缓存(meeting/asr)----
    "asr_cache.json": [],  # 字段: file_hash/engine/meeting_id/transcript_path/char_count/ts
    # ================= v2.3 农业模块(第二业务垂直) =================
    # ---- 农产品行情(行情)----
    "market_prices.json": [],  # 字段: date/product/origin/wholesale_cny/retail_cny/trend/ts
    # ---- 养殖批次日志(养殖)----
    "livestock_log.json": [],  # 字段: batch_id/species/count_head/start_date/expected_slaughter_date/
                               #        survive_head/avg_weight_kg/feed_kg/feed_cost_cny/
                               #        estimated_revenue_cny/estimated_net_cny/status/type/ts
    # ---- 补贴/保险申报日志(政策风险)----
    "subsidy_log.json": [],  # 字段: date/subsidy|plan/category(补贴|保险)/quantity/amount_cny/
                             #        premium_self_cny/status(申报中|待投保|已到账|已投保|被拒)/ts
    # ---- 风险事件日志(政策风险)----
    "risk_log.json": [],  # 字段: date/category(weather|pest|price|cashflow|quality|safety)/
                          #        level(info|warning|urgent)/title/description/action/status/ts
    # ---- 品牌素材库(品牌)----
    "brand_assets.json": [],  # 字段: asset_id/name/type(logo|packaging|video|copy)/format/path_or_url/
                              #        tags[]/status/ts
    # ---- 24 节气农事(老板,惰性写入)----
    "season_calendar.json": {"version": 1, "last_updated": ""},
    #       ↑ 节气条目由 planting_plan 用 upsert("season_calendar", <节气>, {"tasks":[...]}) 写入
    # ---- 库存与供应链(inventory.py,惰性创建)----
    "inventory.json": {"batches": [], "stock_movements": [], "purchase_orders": [],
                       "version": 2, "last_updated": ""},
}


def seed(force=False, company=None, region=None, products=None):
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    created, skipped = [], []
    ts = datetime.now().isoformat(timespec="seconds")
    for fname, tmpl in DEFAULTS.items():
        fp = MEMORY_DIR / fname
        if fp.exists() and not force:
            skipped.append(fname)
            continue
        data = json.loads(json.dumps(tmpl))  # 深拷贝避免引用污染
        if isinstance(data, dict) and "last_updated" in data:
            data["last_updated"] = ts
        if fname == "company_state.json":
            if company:
                data["company"]["name"] = company
            if region:
                data["company"]["region"] = region
            if products:
                data["products"] = [p.strip() for p in products.split(",")]
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        created.append(fname)
    return created, skipped


def check_all():
    status = {}
    for fname in DEFAULTS:
        fp = MEMORY_DIR / fname
        if not fp.exists():
            status[fname] = "missing"
        else:
            try:
                with open(fp, "r", encoding="utf-8") as f:
                    json.load(f)
                status[fname] = "ok"
            except Exception:
                status[fname] = "corrupt"
    return status


def main():
    args = sys.argv[1:]
    if "--check" in args or "-c" in args:
        st = check_all()
        ok = sum(1 for s in st.values() if s == "ok")
        for f, s in st.items():
            print(f"  [{s.upper():7s}] {f}")
        print(f"  Total: {ok}/{len(st)} OK")
        return

    force = "--force" in args or "-f" in args
    company = region = products = None
    for i, a in enumerate(args):
        if a == "--company" and i + 1 < len(args):
            company = args[i + 1]
        elif a == "--region" and i + 1 < len(args):
            region = args[i + 1]
        elif a == "--products" and i + 1 < len(args):
            products = args[i + 1]

    c, s = seed(force=force, company=company, region=region, products=products)
    print(f"\n  Seed done. Created: {len(c)}, Skipped: {len(s)}")
    if c:
        print(f"  Created: {', '.join(c)}")
    if s:
        print(f"  Skipped (use --force to overwrite): {', '.join(s)}")
    print(f"  Dir: {MEMORY_DIR}")


if __name__ == "__main__":
    main()
