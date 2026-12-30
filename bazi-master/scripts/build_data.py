# -*- coding: utf-8 -*-
"""开发期数据生成器：用 sxtwl(寿星天文历) 生成 1900-2100 历法数据，
并与 lunar_python 全量交叉验证后写入 bazi/（v2.1.0：数据已扁平化直放）。

运行（开发期，需联网装库）：
    python scripts/build_data.py

运行时 skill 本体不依赖这两个库（数据已内嵌）。
"""
import sys
import datetime as _dt
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bazi"))

import sxtwl  # noqa: E402
from lunar_python import Solar as LPSolar, Lunar as LPLunar  # noqa: E402

Gan = "甲乙丙丁戊己庚辛壬癸"
Zhi = "子丑寅卯辰巳午未申酉戌亥"

# 我方规范节气序：小寒(0)...冬至(23)；sxtwl 序：冬至(0),小寒(1)...大雪(23)
TERM_NAMES = ["小寒", "大寒", "立春", "雨水", "惊蛰", "春分", "清明", "谷雨",
              "立夏", "小满", "芒种", "夏至", "小暑", "大暑", "立秋", "处暑",
              "白露", "秋分", "寒露", "霜降", "立冬", "小雪", "大雪", "冬至"]

YEAR0, YEAR1 = 1900, 2100
# 核验日期随数据快照走，不随 skill 版本漂移；重新生成时必须写回文件头。
VERIFIED_ON = "2026-10-21"

# 已知朔日边界争议：2057-09-28 23:59:32 合朔（距午夜28秒）。
# sxtwl(寿星天文历)取九月初一=09-28，符合 GB/T 33661-2017「朔所在日为初一」
# 及紫金山天文台编算规则；lunar_python 简化算法取 09-29。以 sxtwl 为准，
# 该农历月（2057九月初一~三十，公历09-28~10-27）跳过双库比对。
DISPUTE_WHITELIST = (_dt.date(2057, 9, 28), _dt.date(2057, 10, 27))


def jd_to_beijing(jd):
    """sxtwl 的 JD 已含北京时区信息，按纯 JD 解码即得北京时钟面时刻。"""
    unix = (jd - 2440587.5) * 86400.0
    return _dt.datetime(1970, 1, 1) + _dt.timedelta(seconds=round(unix))


def scan_year_terms(year):
    """逐日扫描某公历年，返回 24 节气 [(term_idx, month, day, hour, minute)]。"""
    out = []
    d = sxtwl.fromSolar(year, 1, 1)
    while d.getSolarYear() == year:
        if d.hasJieQi():
            sidx = d.getJieQi()          # sxtwl 索引：0=冬至(前周期)…
            tidx = 23 if sidx == 0 else sidx - 1
            t = jd_to_beijing(d.getJieQiJD())
            assert t.year == year, (year, TERM_NAMES[tidx], t)
            out.append((tidx, t.month, t.day, t.hour, t.minute))
        d = d.after(1)
    out.sort(key=lambda x: (x[1], x[2]))
    assert len(out) == 24, (year, len(out))
    assert [x[0] for x in out] == list(range(24)), year  # 逐年小寒→冬至完整
    return out


def cross_check_term(year, tidx, month, day, hour, minute):
    """lunar_python 侧验证：该时刻的当前节气名与时刻应一致（±2分钟）。"""
    s = LPSolar.fromYmdHms(year, month, day, hour, minute, 0)
    jq = s.getLunar().getCurrentJieQi()
    if jq is None:
        return False
    if jq.getName() != TERM_NAMES[tidx]:
        return False
    ts = jq.getSolar()
    dt = _dt.datetime(ts.getYear(), ts.getMonth(), ts.getDay(),
                      ts.getHour(), ts.getMinute(), ts.getSecond())
    me = _dt.datetime(year, month, day, hour, minute)
    return abs((dt - me).total_seconds()) <= 120


def lunar_from_sxtwl(d):
    y = d.getLunarYear()
    m = d.getLunarMonth()
    leap = d.isLunarLeap()
    return y, m, d.getLunarDay(), leap


def lunar_from_lp(d):
    l = LPSolar.fromYmdHms(d.getSolarYear(), d.getSolarMonth(), d.getSolarDay(),
                           12, 0, 0).getLunar()
    m = l.getMonth()
    return l.getYear(), abs(m), l.getDay(), m < 0


def main():
    errors = []

    # ============ 1) 节气表（sxtwl 生成 + lunar_python 全量交叉验证） ============
    terms = {}
    for y in range(YEAR0, YEAR1 + 1):
        lst = scan_year_terms(y)
        for (tidx, mo, dd, hh, mi) in lst:
            if not cross_check_term(y, tidx, mo, dd, hh, mi):
                errors.append(f"节气交叉验证失败 {y} {TERM_NAMES[tidx]}")
        terms[y] = lst
        if y % 40 == 0:
            print(f"  节气 {y} 完成")
    print(f"节气表：{len(terms)}年 × 24节 = {len(terms)*24} 条，"
          f"{'全部通过双库验证' if not errors else f'错误{len(errors)}条'}")

    # ============ 2) 农历年表（逐日扫描 1900-2101，双库交叉验证） ============
    # 每农历年: (春节月, 春节日, 闰月或0, 月天数bits) ；bit_i=1 表示第i个月30天
    lunar_years = {}
    cur_y, cur_first, months, cur_leap = None, None, [], 0
    last = None
    d = sxtwl.fromSolar(YEAR0, 1, 1)
    end = sxtwl.fromSolar(YEAR1 + 1, 3, 1)
    ndays = 0
    while d.getSolarYear() < end.getSolarYear() or (
            d.getSolarYear() == end.getSolarYear() and d.getSolarMonth() < 3):
        ly, lm, ld, leap = lunar_from_sxtwl(d)
        gdate = _dt.date(d.getSolarYear(), d.getSolarMonth(), d.getSolarDay())
        y2, m2, d2, leap2 = lunar_from_lp(d)
        if (ly, lm, ld, leap) != (y2, m2, d2, leap2):
            if not (DISPUTE_WHITELIST[0] <= gdate <= DISPUTE_WHITELIST[1]):
                errors.append(f"农历交叉验证失败 公历{gdate} "
                              f"sxtwl={ly,lm,ld,leap} lp={y2,m2,d2,leap2}")
        if ly != cur_y:
            if cur_y is not None and YEAR0 <= cur_y <= YEAR1:
                lunar_years[cur_y] = (cur_first, cur_leap, months)
            cur_y, cur_first, months, cur_leap = ly, (d.getSolarMonth(), d.getSolarDay()), [], 0
            if ld != 1:
                errors.append(f"农历年切换异常 {ly}-{lm}-{ld}")
        if ld == 1:
            months.append(0)
            if leap:
                if cur_leap:
                    errors.append(f"双闰月 {ly}")
                cur_leap = lm
        months[-1] = max(months[-1], ld)
        last = (d.getSolarMonth(), d.getSolarDay())
        ndays += 1
        d = d.after(1)
    lunar_years[cur_y] = (cur_first, cur_leap, months)
    lunar_years = {k: v for k, v in lunar_years.items()
                   if YEAR0 <= k <= YEAR1}
    print(f"农历年表：{len(lunar_years)}个农历年（{ndays}天扫描），"
          f"{'双库逐日一致' if not errors else f'错误{len(errors)}条'}")

    # 月天数必须29或30
    for ly, (_f, _l, ms) in lunar_years.items():
        for ml in ms:
            if ml not in (29, 30):
                errors.append(f"月长异常 {ly}: {ms}")
    # 无闰月年12个月、闰月年13个月
    for ly, (_f, lm_, ms) in lunar_years.items():
        if (lm_ != 0) != (len(ms) == 13):
            errors.append(f"闰月月数异常 {ly}: leap={lm_} months={len(ms)}")

    # ============ 3) 已知锚点抽检 ============
    anchors = [
        ((2024, 2, 10), (2024, 1, 1, False)),    # 2024春节
        ((1949, 10, 1), (1949, 8, 10, False)),
        ((2000, 1, 1), (1999, 11, 25, False)),
        ((2020, 6, 6), (2020, 4, 15, True)),     # 闰四月十五
        ((2057, 9, 28), (2057, 9, 1, False)),    # 2057朔日争议裁定锚点
    ]
    for (gy, gm, gd), (ly, lm, ld, leap) in anchors:
        got = lunar_from_sxtwl(sxtwl.fromSolar(gy, gm, gd))
        if (got[0], got[1], got[2], got[3]) != (ly, lm, ld, leap):
            errors.append(f"锚点失败 {gy}-{gm}-{gd}: {got}")
    jq_anchor = terms[2024][2]  # 立春
    if jq_anchor[:5] != (2, 2, 4, 16, 26):
        errors.append(f"2024立春锚点失败: {jq_anchor}")
    # 历法自洽铁律：每年冬至必须落在冬月(十一月，含闰冬月) —— 置闰法的根本约束
    d = sxtwl.fromSolar(YEAR0, 1, 1)
    while d.getSolarYear() <= YEAR1:
        if d.hasJieQi() and d.getJieQi() == 0:  # sxtwl索引0=冬至
            ly, lm, leap = d.getLunarYear(), abs(d.getLunarMonth()), d.isLunarLeap()
            if lm != 11:
                errors.append(f"冬至未落冬月 {d.getSolarYear()}: 农历{ly}年{lm}月")
        d = d.after(1)
    print("锚点抽检 + 冬月铁律 =", "通过" if not errors else "见错误")

    if errors:
        print("\n".join(errors[:20]))
        sys.exit(1)

    # ============ 4) 写文件 ============
    data_dir = ROOT / "bazi"
    data_dir.mkdir(exist_ok=True)

    # 节气：每串192字符 = 24节 × MMDDHHmm（8 字符/节）
    lines = ["# -*- coding: utf-8 -*-",
             '"""1900-2100 二十四节气表（北京时间，分钟级）。自动生成，勿手改。',
             f'生成：scripts/build_data.py（sxtwl×lunar_python 双库交叉验证）；'
             f'{VERIFIED_ON} 完整性核验"""',
             f"# 我方序：{('、'.join(TERM_NAMES))}",
             "TERM_NAMES = " + repr(TERM_NAMES),
             "TERMS = {"]
    for y in range(YEAR0, YEAR1 + 1):
        s = "".join(f"{mo:02d}{dd:02d}{hh:02d}{mi:02d}"
                    for (_i, mo, dd, hh, mi) in terms[y])
        lines.append(f"    {y}: {s!r},")
    lines.append("}\n")
    (data_dir / "solar_terms.py").write_text("\n".join(lines), encoding="utf-8")

    # 农历：year -> (春节月,春节日,闰月,月天数bits)
    lines = ["# -*- coding: utf-8 -*-",
             '"""1900-2100 农历年表。自动生成，勿手改。',
             f'每项: (正月初一公历月, 日, 闰月月号或0, 月大小bits)；bit_i=1→第i月30天'
             f'；数据源：sxtwl×lunar_python 双库交叉验证；{VERIFIED_ON} 完整性核验"""',
             "LUNAR_YEARS = {"]
    for ly in sorted(lunar_years):
        fm, flm, ms = lunar_years[ly]
        bits = sum(1 << i for i, ml in enumerate(ms) if ml == 30)
        lines.append(f"    {ly}: ({fm[0]}, {fm[1]}, {flm}, {bits}),")
    lines.append("}\n")
    (data_dir / "lunar_table.py").write_text("\n".join(lines), encoding="utf-8")

    print(f"\n写入 {data_dir / 'solar_terms.py'} "
          f"({(data_dir / 'solar_terms.py').stat().st_size // 1024}KB) 和 "
          f"{data_dir / 'lunar_table.py'} "
          f"({(data_dir / 'lunar_table.py').stat().st_size // 1024}KB)")
    print("全部完成 ✓")


if __name__ == "__main__":
    main()
