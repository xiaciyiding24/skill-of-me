#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一人农业公司 · 工资计算器

修复点(相对旧版):
  1. --month/--year 参数实际生效(旧版解析了但 main() 仍用 datetime.now(),bug)
  2. 复用 config.EXCHANGE_RATE_CNY_PER_USD(旧版硬编码 7.23,与 seed.py 的 7.25 不一致)
  3. 复用 config.TAX_BRACKETS / perf_coefficient / TENURE_BONUS_*(旧版重复定义)
  4. 复用 state.read("employees")(旧版直接 open,绕过统一 IO 层)

Usage: python payroll.py [--month N] [--year Y] [--employee ID] [--csv]
"""
from __future__ import annotations
import argparse
import csv
import sys
from datetime import datetime, date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import config
import state


def load_employees() -> list[dict]:
    """复用 state 统一 IO 层读取员工表。"""
    return state.read("employees")


def calc_tenure_bonus(hire_str: str, month: int, year: int) -> float:
    """司龄津贴:每年 200 元,封顶 2000。"""
    try:
        h = datetime.strptime(hire_str, "%Y-%m-%d")
    except (ValueError, TypeError):
        return 0
    years = date(year, month, 1).year - h.year
    if date(year, month, 1).month < h.month:
        years -= 1
    return min(max(0, years) * config.TENURE_BONUS_PER_YEAR_CNY,
               config.TENURE_BONUS_CAP_CNY)


def calc_income_tax(monthly_gross: float) -> float:
    """个税(简化:按月度 gross 扣起征点后套年化税率表,非累计预扣)。

    注:真实个税应为累计预扣预缴,此处为简化模型,供参考。
    修复:v2.3 补扣 config.TAX_MONTHLY_DEDUCTION_CNY(5000) 起征点,
         与 config 常量及农业 finance.py 对齐,避免高估税负。
    """
    annual_taxable = max(0, monthly_gross - config.TAX_MONTHLY_DEDUCTION_CNY) * 12
    tax_annual = 0.0
    for ceil, rate, ded in config.TAX_BRACKETS:
        if annual_taxable <= ceil:
            tax_annual = annual_taxable * rate - ded
            break
    return max(0, round(tax_annual / 12, 2))


def calc_payroll(emp: dict, month: int | None = None, year: int | None = None) -> dict:
    """计算单员工月度工资。"""
    now = datetime.now()
    if month is None:
        month = now.month
    if year is None:
        year = now.year
    base = emp.get("base_salary_cny", 0)
    hire = emp.get("hire_date", f"{year}-01-01")
    tenure = calc_tenure_bonus(hire, month, year)
    perf_score = emp.get("performance_score", 3.0)
    coeff = config.perf_coefficient(perf_score)
    perf_amt = round(coeff * base, 2)
    gross = round(base + perf_amt + tenure, 2)
    tax = calc_income_tax(gross)
    net = round(gross - tax, 2)
    return {
        "employee_id": emp.get("id", ""),
        "name": emp.get("name", ""),
        "position": emp.get("position", ""),
        "month": f"{year}-{month:02d}",
        "base_salary_cny": base,
        "perf_coefficient": coeff,
        "perf_amount_cny": perf_amt,
        "tenure_bonus_cny": tenure,
        "gross_cny": gross,
        "income_tax_cny": tax,
        "net_cny": net,
        "net_usd": round(net / (config.EXCHANGE_RATE_CNY_PER_USD
                                if config.EXCHANGE_RATE_CNY_PER_USD > 0 else 7.25), 2),
    }


def main():
    parser = argparse.ArgumentParser(description="一人农业公司 工资计算器")
    parser.add_argument("--month", type=int, default=None, help="月份(1-12),默认当月")
    parser.add_argument("--year", type=int, default=None, help="年份,默认当年")
    parser.add_argument("--employee", default="", help="只算指定员工 ID")
    parser.add_argument("--csv", "--export", action="store_true", help="导出 CSV")
    args = parser.parse_args()

    now = datetime.now()
    month = args.month if args.month is not None else now.month
    year = args.year if args.year is not None else now.year
    if not 1 <= month <= 12:
        parser.error("--month 必须在 1-12 之间")

    emps = load_employees()
    active = [e for e in emps if isinstance(e, dict) and e.get("status") == "active"]
    if args.employee:
        active = [e for e in active if e.get("id") == args.employee]
    if not active:
        print("No active employees. 用 `python seed.py --force` 初始化,或在 employees.json 添加员工。")
        return

    results = [calc_payroll(e, month, year) for e in active]
    t_gross = sum(r["gross_cny"] for r in results)
    t_net = sum(r["net_cny"] for r in results)
    t_tax = sum(r["income_tax_cny"] for r in results)

    sep = "-" * 86
    period = f"{year}-{month:02d}"
    print(f"\n  一人农业公司 · 工资单 {period}")
    print(f"  {sep}")
    print(f"  {'Name':<8} {'Position':<12} {'Base':>8} {'Coeff':>6} {'Tenure':>7} {'Gross':>9} {'Tax':>7} {'Net':>9} {'USD':>7}")
    print(f"  {sep}")

    for r in results:
        print(f"  {r['name']:<8} {r['position']:<12} "
              f"¥{r['base_salary_cny']:>7,.0f} {r['perf_coefficient']:>6.2f} "
              f"¥{r['tenure_bonus_cny']:>6,.0f} ¥{r['gross_cny']:>8,.0f} "
              f"¥{r['income_tax_cny']:>6,.0f} ¥{r['net_cny']:>8,.0f} ${r['net_usd']:>6,.0f}")

    print(f"  {sep}")
    print(f"  {'TOTAL':<8} {'':<12} {'':>8} {'':>6} {'':>7} "
          f"¥{t_gross:>8,.0f} ¥{t_tax:>6,.0f} ¥{t_net:>8,.0f} ${t_net/config.EXCHANGE_RATE_CNY_PER_USD:>6,.0f}")
    print()

    if args.csv:
        # v3.0.1:CSV 属二进制产物,写 skill 外部 OUTPUTS_DIR(禁止写入包内)
        out = config.OUTPUTS_DIR / f"payroll_{period}.csv"
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "w", newline="", encoding="utf-8-sig") as f:
            fields = ["employee_id", "name", "position", "month",
                      "base_salary_cny", "perf_coefficient", "perf_amount_cny",
                      "tenure_bonus_cny", "gross_cny", "income_tax_cny", "net_cny", "net_usd"]
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            for r in results:
                w.writerow({k: r.get(k, "") for k in fields})
        print(f"  Saved: {out}")


if __name__ == "__main__":
    main()
