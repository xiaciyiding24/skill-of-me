# -*- coding: utf-8 -*-
"""大运层：起运推算 + 大运排布（阳男阴女顺排/阴男阳女逆排）+ 流年流月。

规则：《三命通会》——阳男阴女顺行，阴男阳女逆行；
起运数 = 距节天数 ÷ 3（1天折4个月，1个时辰折10天，1小时折5天）。
"""
import datetime as _dt

try:
    from . import calendar_cn as C
    from . import elements as E
    from .calendar_cn import GAN, ZHI
except ImportError:
    import calendar_cn as C  # type: ignore
    import elements as E  # type: ignore
    from calendar_cn import GAN, ZHI  # type: ignore


def liunian_gz(year):
    """流年干支序（以立春为界的公历年干支），甲子=0。"""
    return (year - 4) % 60


def liunian_name(year):
    return C.gz_name(liunian_gz(year))


def _gz_plus(g, z, step):
    """从干支 (g,z) 起顺数 step 位（step 可负）。孙子定数：k≡g(10),k≡z(12)。"""
    base = (6 * g - 5 * z) % 60
    nk = (base + step) % 60
    return nk % 10, nk % 12


def calc_qiyun(chart):
    """起运：返回 dict(顺逆, 距节天数, 起运岁数文字, 起运日期)。"""
    yang = C.YANG_GAN[chart.year_gan]
    forward = (yang and chart.gender == "male") or \
              ((not yang) and chart.gender == "female")
    birth = chart.true_solar_dt or chart.birth_local
    prev_jie, next_jie = chart.jieqi_context["prev_jie"], chart.jieqi_context["next_jie"]
    if forward:
        delta = (next_jie - birth).total_seconds() / 86400.0
        ref = next_jie
    else:
        delta = (birth - prev_jie).total_seconds() / 86400.0
        ref = prev_jie
    months_total = delta * 4.0            # 1天=4个月
    years = int(months_total // 12)
    months = int(round(months_total % 12))
    if months == 12:
        years, months = years + 1, 0
    qiyun_date = chart.birth_local.replace(tzinfo=None) + _dt.timedelta(
        days=0)
    qiyun_date = _add_ym(chart.birth_local, years, months)
    return {"forward": forward, "days_to_jie": round(delta, 2),
            "ref_jie": ref, "years": years, "months": months,
            "text": f"{years}岁{months}个月起运" if months else f"{years}岁起运",
            "qiyun_date": qiyun_date}


def _add_ym(dt, years, months):
    y = dt.year + years + (dt.month - 1 + months) // 12
    m = (dt.month - 1 + months) % 12 + 1
    d = min(dt.day, 28)
    return _dt.datetime(y, m, d, dt.hour, dt.minute)


def calc_dayun(chart, n_steps=11):
    """大运排布：n_steps 步，每步十年。"""
    qy = calc_qiyun(chart)
    mp = chart.pillars[1]
    step_sign = 1 if qy["forward"] else -1
    runs = []
    for i in range(1, n_steps + 1):
        g, z = _gz_plus(mp.gan, mp.zhi, step_sign * i)
        age0 = qy["years"] + 10 * (i - 1)
        age1 = age0 + 9
        y0 = chart.birth_local.year + age0
        y1 = y0 + 9
        runs.append({
            "index": i, "gan": g, "zhi": z, "name": GAN[g] + ZHI[z],
            "age": (age0, age1),
            "age_text": f"{age0}-{age1}岁",
            "year": (y0, y1),
            "year_text": f"{y0}-{y1}",
            "shishen": E.ten_god(chart.day_gan, g),
            "branch_god": E.ten_god(chart.day_gan, E.ZHI_CANGGAN[z][0]),
        })
    return qy, runs


def liuyue_of(year):
    """某公历年十二流月 [{zhi, name, start(节气datetime)}]，按时间升序。"""
    yin_start = {0: 2, 5: 2, 1: 4, 6: 4, 2: 6, 7: 6, 3: 8, 8: 8, 4: 0, 9: 0}
    year_gan = liunian_gz(year) % 10
    first_gan = yin_start[year_gan]        # 寅月天干（五虎遁）
    jies = [(1, 0), (2, 2), (3, 4), (4, 6), (5, 8), (6, 10), (7, 12),
            (8, 14), (9, 16), (10, 18), (11, 20), (0, 22)]  # 丑寅…子
    out = []
    for zhi, tidx in jies:
        t = C.term_datetime(year, tidx)
        gan = (first_gan + (zhi - 2) % 12) % 10
        out.append({"zhi": zhi, "gan": gan, "name": GAN[gan] + ZHI[zhi],
                    "start": t})
    return out
