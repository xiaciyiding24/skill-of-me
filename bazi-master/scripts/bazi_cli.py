# -*- coding: utf-8 -*-
"""bazi-master 命令行入口。

用法示例：
  python bazi_cli.py --name 张三 --gender male --birth "1990年8月15日早上7点半" --city 济南
  python bazi_cli.py --gender female --lunar "1990年六月廿五" --time 07:30 --city 青岛 --range 10y
  python bazi_cli.py --gender male --birth 1990-08-15 --time 07:30 --city 济南 \
      --range all --fengshui "坐北朝南" --residence 济南 --save
  python bazi_cli.py --json --gender male --birth 1990-08-15 --time 07:30 --city 济南
  python bazi_cli.py --selfcheck
"""
import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bazi"))

import pillar as P          # noqa: E402
import analysis as A        # noqa: E402
import dayun as D           # noqa: E402
import fortune as F         # noqa: E402
import fengshui as FS       # noqa: E402
import report as R          # noqa: E402
import fuzzy as FZ          # noqa: E402
import selfcheck as SC      # noqa: E402
import consistency as CS    # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="四柱文化研究助手（子平法·零依赖）")
    ap.add_argument("--version", action="version",
                    version=f"bazi-master v{SC.__version__}")
    ap.add_argument("--selfcheck", action="store_true",
                    help="数据与引擎自检（历法表/城市/调候/排盘锚点/版本/一致性）")
    ap.add_argument("--consistency", action="store_true",
                    help="发布前一致性校验（版本链/文档路径/工具/参数/数据/交付卫生）")
    ap.add_argument("--json", action="store_true",
                    help="输出结构化 JSON（机读形态，替代 Markdown 报告）")
    ap.add_argument("--name", default="来宾", help="称呼")
    ap.add_argument("--gender", default=None, choices=["male", "female"],
                    help="性别（男 male / 女 female，大运与命卦必需）")
    ap.add_argument("--birth", default=None,
                    help="公历生辰，支持口语：'1990年8月15日早上7点半'、'1990-08-15 07:30'")
    ap.add_argument("--lunar", default=None,
                    help="农历生辰：'1990年六月廿五'（闰月写'闰六月'）")
    ap.add_argument("--time", default=None, help="出生时间 HH:MM（可并入 --birth）")
    ap.add_argument("--city", default="北京", help="出生地城市")
    ap.add_argument("--residence", default=None, help="现居住城市（风水用，默认同出生地）")
    ap.add_argument("--range", dest="rng", default="all",
                    choices=["year", "3y", "10y", "20y", "life", "all"],
                    help="推演档位")
    ap.add_argument("--fengshui", default=None,
                    help='房屋坐向，如 "坐北朝南" / "坐子山午向"')
    ap.add_argument("--target-city", default=None,
                    help="想去/想定居的城市（居住方位实测判断，如 上海）")
    ap.add_argument("--zodiac", default=None,
                    help='指定属相查验（可多个），如 "羊,鼠" 或 "属马和属狗"')
    ap.add_argument("--no-true-solar", action="store_true", help="关闭真太阳时")
    ap.add_argument("--zishi", default="midnight", choices=["midnight", "night"],
                    help="子时派别：midnight=子初换日（默认） night=夜子时")
    ap.add_argument("--married", action="store_true", help="已婚（影响桃花判读）")
    ap.add_argument("--plain", action="store_true",
                    help="报告追加『大白话解读』章节（说人话版）")
    ap.add_argument("--fuzzy", action="store_true",
                    help="模糊推演：时辰/日期不全时遍历候选盘；未给时辰时自动开启")
    ap.add_argument("--period", default=None,
                    help="模糊时段：'上午/下午/晚上/凌晨' 等，缩小候选时辰范围")
    ap.add_argument("--days", default=None,
                    help="候选日（日期记不清时）：'15,16' 或 '15-17'")
    ap.add_argument("--events", default=None,
                    help="大事反推校时：'2018年结婚,2020生子,2022破财'")
    ap.add_argument("--save", action="store_true", help="保存报告到 outputs/")
    args = ap.parse_args()

    if args.consistency:
        report = CS.check(ROOT)
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(CS.format_summary(report))
        sys.exit(0 if report["ok"] else 1)

    if args.selfcheck:
        result = SC.run_selfcheck()
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            for c in result["checks"]:
                print(f"[{'OK' if c['ok'] else 'FAIL'}] {c['name']}：{c['detail']}")
            print(f"自检{'通过' if result['ok'] else '未通过'}"
                  f"（bazi-master v{result['version']}）")
        sys.exit(0 if result["ok"] else 1)

    if not args.birth and not args.lunar:
        ap.error("必须提供 --birth（公历）或 --lunar（农历）之一")
    if not args.gender:
        ap.error("必须提供 --gender（男 male / 女 female）")

    text = args.birth or args.lunar
    if args.time:
        text = f"{text} {args.time}"
    parsed = P.parse_birth_text(text)
    if args.lunar:
        parsed["calendar"] = "lunar"
        if "闰" in text:
            parsed["leap"] = True

    # 模糊推演判定：仅缺时辰自动开启；或显式 --fuzzy
    days = None
    if args.days:
        days = []
        for part in args.days.split(","):
            part = part.strip()
            if "-" in part:
                a, b = part.split("-", 1)
                days.extend(range(int(a), int(b) + 1))
            elif part:
                days.append(int(part))
    hour_missing = parsed["missing"] == ["hour"]
    fuzzy_mode = args.fuzzy or hour_missing or days

    if parsed["missing"] and not fuzzy_mode:
        print(f"⚠️ 生辰解析不全，缺：{parsed['missing']}，请用 YYYY-MM-DD HH:MM 格式重试")
        sys.exit(2)
    if parsed["missing"] and parsed["missing"] != ["hour"]:
        print(f"⚠️ 生辰解析不全，缺：{parsed['missing']}（模糊推演仅支持缺时辰/日期候选）")
        sys.exit(2)

    fz = None
    ref_hour, ref_minute = parsed["hour"], parsed["minute"]

    def info(msg):
        """人类可读提示：--json 时走 stderr，保证 stdout 只有 JSON。"""
        print(msg, file=sys.stderr if args.json else sys.stdout)

    if fuzzy_mode:
        fz = FZ.fuzzy_report(
            args.name, args.gender, parsed["year"], parsed["month"],
            parsed["day"], calendar=parsed["calendar"], leap=parsed["leap"],
            city_name=args.city,
            period_text=args.period or (text if hour_missing else None),
            days=days, hour=None if hour_missing else parsed["hour"],
            minute=parsed["minute"], events_text=args.events,
            zishi=args.zishi)
        if fz["recommended"]:
            ref_z = fz["recommended"]
            cand = next(c for c in fz["candidates"] if c["label"] == ref_z["label"])
            ref_hour, ref_minute = cand["hour"], 0
            if days:
                parsed["day"] = cand["day"]
            info(f"🔎 模糊推演 {fz['n']} 盘：推荐 {ref_z['label']}"
                  f"（置信度{fz['confidence']}），主报告按此盘展开；"
                  f"完整候选对比见文末模糊推演章节。\n")
        elif fz["ranking"]:
            pick = fz["ranking"][0]
            cand = next(c for c in fz["candidates"]
                        if c["label"] == pick["label"])
            ref_hour, ref_minute = cand["hour"], 0
            if days:
                parsed["day"] = cand["day"]
            info(f"🔎 模糊推演 {fz['n']} 盘：无显著胜出（置信度"
                  f"{fz['confidence']}），主报告按反推第一 {pick['label']} "
                  f"参考盘展开；候选对比见文末。\n")
        else:
            info(f"🔎 模糊推演 {fz['n']} 盘：主报告按午时参考盘展开，"
                  f"稳定/分歧结论见文末模糊推演章节。\n")

    chart = P.build_chart(
        args.name, args.gender, parsed["year"], parsed["month"], parsed["day"],
        ref_hour, ref_minute, calendar=parsed["calendar"],
        leap=parsed["leap"], city_name=args.city,
        use_true_solar=not args.no_true_solar, zishi=args.zishi,
        married=args.married)
    ann = A.analyze(chart)
    ranges = ("year", "3y", "10y", "20y", "life") \
        if args.rng == "all" else (args.rng,)
    zodiac_check = None
    if args.zodiac:
        import lifestyle as LST
        zodiac_check = [z for z in LST.ZODIAC if z in args.zodiac]
    report_kwargs = dict(ranges=ranges, fengshui_text=args.fengshui,
                         city_name=args.residence or args.city,
                         target_city=args.target_city,
                         zodiac_check=zodiac_check,
                         plain=args.plain, fuzzy=fz)
    if args.json:
        print(json.dumps(R.json_report(chart, ann, **report_kwargs),
                         ensure_ascii=False, indent=2))
    else:
        print(R.md_report(chart, ann, **report_kwargs))
    if args.save:
        if args.json:
            json_path = R.save_json(chart, ann, **report_kwargs)
            print(f"\n✅ JSON 报告已保存：{json_path}")
        else:
            md_path, docx_path = R.save_reports(chart, ann, **report_kwargs)
            print(f"\n✅ 报告已保存：{md_path}")
            if docx_path:
                print(f"✅ Word 版：{docx_path}")
            else:
                print("（未安装 python-docx，Word 版跳过）")


if __name__ == "__main__":
    main()
