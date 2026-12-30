# -*- coding: utf-8 -*-
"""用 PIL 画数据图与版式图（时间轴/柱状/占比/流程/引文卡/大数字卡）。

党媒的理论长文和政策文件常常零配图，"图文并茂"不能退化成"能插就插"。这里的
图由材料里的真实数字和日期生成，画的是已有信息，不引入新事实。
"""
import re

from .util import DATA_DIR, ensure_dirs, slug

try:
    from PIL import Image, ImageDraw, ImageFont  # type: ignore
    HAS_PIL = True
except ImportError:
    Image = ImageDraw = ImageFont = None
    HAS_PIL = False

PALETTE = {
    "party_red": (196, 30, 38),
    "deep_red": (140, 18, 24),
    "gold": (201, 162, 74),
    "ink": (45, 45, 48),
    "grey": (128, 130, 134),
    "bg": (252, 250, 247),
    "blue": (28, 78, 132),
    "green": (33, 118, 86),
}
SERIES = [PALETTE["party_red"], PALETTE["gold"], PALETTE["blue"], PALETTE["green"], PALETTE["grey"]]

_FONT_CANDIDATES = [
    r"C:/Windows/Fonts/msyh.ttc", r"C:/Windows/Fonts/msyhbd.ttc",
    r"C:/Windows/Fonts/simhei.ttf", r"C:/Windows/Fonts/simsun.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
]
_FONT_CACHE = {}


def figures_available():
    return HAS_PIL


def _font(size, bold=False):
    if not HAS_PIL:
        return None
    key = (size, bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    order = ([r"C:/Windows/Fonts/msyhbd.ttc"] if bold else []) + _FONT_CANDIDATES
    found = None
    for path in order:
        try:
            found = ImageFont.truetype(path, size)
            break
        except Exception:
            continue
    if found is None:
        try:
            found = ImageFont.load_default()
        except Exception:
            found = None
    _FONT_CACHE[key] = found
    return found


def _canvas(w, h, bg=None):
    im = Image.new("RGB", (w, h), bg or PALETTE["bg"])
    return im, ImageDraw.Draw(im)


def _wrap(draw, text, font, width):
    """中文按字断行（没有空格可依赖）。"""
    lines, cur = [], ""
    for ch in str(text):
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        trial = cur + ch
        if draw.textlength(trial, font=font) > width and cur:
            lines.append(cur)
            cur = ch
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def _text_w(draw, text, font):
    try:
        return draw.textlength(text, font=font)
    except Exception:
        return len(str(text)) * (getattr(font, "size", 20) or 20)


def bar_chart(values, path, title="", unit="", width=900, height=520):
    """values: [(label, number)]。党员人数、覆盖率、年度对比。"""
    if not HAS_PIL:
        return None
    im, d = _canvas(width, height)
    f_title, f_axis, f_val = _font(30, True), _font(18), _font(20, True)
    if title:
        d.text((36, 24), title, font=f_title, fill=PALETTE["deep_red"])
    top, bottom, left, right = 96, height - 84, 68, width - 40
    nums = [float(v) for _, v in values] or [0.0]
    hi = max(nums) or 1.0
    plot_w, plot_h = right - left, bottom - top
    n = max(len(values), 1)
    gap = max(10, int(plot_w / n * 0.26))
    bw = max(18, int((plot_w - gap * (n + 1)) / n))
    d.line([(left, bottom), (right, bottom)], fill=PALETTE["grey"], width=2)
    for i, (label, val) in enumerate(values):
        val = float(val)
        h = int(plot_h * (val / hi))
        x = left + gap + i * (bw + gap)
        d.rectangle([x, bottom - h, x + bw, bottom], fill=SERIES[i % len(SERIES)])
        d.text((x + bw / 2, bottom - h - 28), f"{val:g}{unit}", font=f_val,
               fill=PALETTE["ink"], anchor="mm")
        lbl = str(label)
        if _text_w(d, lbl, f_axis) > bw + gap - 6:
            short = lbl
            while short and _text_w(d, short + "…", f_axis) > bw + gap - 6:
                short = short[:-1]
            lbl = (short + "…") if short else lbl
        d.text((x + bw / 2, bottom + 14), lbl, font=f_axis, fill=PALETTE["ink"], anchor="ma")
    im.save(path, "PNG")
    return str(path)


def pie_chart(values, path, title="", width=900, height=520):
    """values: [(label, number)]。结构占比（年龄/学历/领域分布）。"""
    if not HAS_PIL:
        return None
    im, d = _canvas(width, height)
    total = sum(float(v) for _, v in values) or 1.0
    cx, cy, r = 230, height // 2 + 24, min(height // 2 - 76, 168)
    start = -90.0
    for i, (label, val) in enumerate(values):
        sweep = 360.0 * float(val) / total
        d.pieslice([cx - r, cy - r, cx + r, cy + r], start, start + sweep,
                   fill=SERIES[i % len(SERIES)], outline=PALETTE["bg"], width=3)
        start += sweep
    if title:
        d.text((36, 24), title, font=_font(30, True), fill=PALETTE["deep_red"])
    lx, f_leg = cx + r + 56, _font(21)
    for i, (label, val) in enumerate(values):
        yy = 96 + i * 44
        d.rectangle([lx, yy, lx + 24, yy + 24], fill=SERIES[i % len(SERIES)])
        d.text((lx + 36, yy), f"{label}  {val:g}（{100.0 * float(val) / total:.1f}%）",
               font=f_leg, fill=PALETTE["ink"])
    im.save(path, "PNG")
    return str(path)


def timeline(events, path, title="", width=1400, height=560):
    """events: [(年份, 事件)]。党史时间轴是本技能最高频的图。"""
    if not HAS_PIL:
        return None
    im, d = _canvas(width, height)
    f_title, f_year, f_body = _font(34, True), _font(26, True), _font(19)
    if title:
        d.text((40, 26), title, font=f_title, fill=PALETTE["deep_red"])
    n = max(len(events), 1)
    margin, y_line = 70, height // 2 + 24
    step = (width - margin * 2) / n
    d.line([(margin, y_line), (width - margin, y_line)], fill=PALETTE["party_red"], width=4)
    for i, (when, what) in enumerate(events):
        x = margin + step * (i + 0.5)
        d.ellipse([x - 9, y_line - 9, x + 9, y_line + 9], fill=PALETTE["gold"],
                  outline=PALETTE["deep_red"], width=3)
        up = (i % 2 == 0)
        box_w = max(60, int(step) - 16)
        lines = _wrap(d, str(what), f_body, box_w)[:3]
        if up:
            year_y = y_line - 62 - len(lines) * 26
            d.line([(x, y_line), (x, year_y + 40)], fill=PALETTE["grey"], width=2)
            d.text((x, year_y), str(when), font=f_year, fill=PALETTE["deep_red"], anchor="mm")
            for j, ln in enumerate(lines):
                d.text((x - box_w / 2, year_y + 34 + j * 26), ln, font=f_body, fill=PALETTE["ink"])
        else:
            year_y = y_line + 40
            d.line([(x, y_line), (x, year_y)], fill=PALETTE["grey"], width=2)
            d.text((x, year_y), str(when), font=f_year, fill=PALETTE["deep_red"], anchor="mm")
            for j, ln in enumerate(lines):
                d.text((x - box_w / 2, year_y + 28 + j * 26), ln, font=f_body, fill=PALETTE["ink"])
    im.save(path, "PNG")
    return str(path)


def stat_card(number, caption, path, sub="", width=760, height=380):
    """大数字卡：单点强调（周年数、覆盖人数、场次）。"""
    if not HAS_PIL:
        return None
    im, d = _canvas(width, height, PALETTE["party_red"])
    d.rectangle([0, 0, width, 10], fill=PALETTE["gold"])
    d.text((width // 2, height // 2 - 44), str(number), font=_font(92, True),
           fill=(255, 245, 224), anchor="mm")
    d.text((width // 2, height // 2 + 60), str(caption), font=_font(32, True),
           fill=(255, 255, 255), anchor="mm")
    if sub:
        for j, ln in enumerate(_wrap(d, sub, _font(20), width - 120)[:2]):
            d.text((width // 2, height - 78 + j * 28), ln, font=_font(20),
                   fill=(255, 226, 200), anchor="mm")
    im.save(path, "PNG")
    return str(path)


def flow_chart(steps, path, title="", width=1400, height=420):
    """步骤图：发展党员五阶段、三会一课流程、整改闭环。"""
    if not HAS_PIL:
        return None
    im, d = _canvas(width, height)
    if title:
        d.text((40, 24), title, font=_font(32, True), fill=PALETTE["deep_red"])
    n = max(len(steps), 1)
    margin, arrow = 46, 30
    box_w = max(90, min(260, int((width - margin * 2 - arrow * (n - 1)) / n)))
    box_h = 196
    y = height // 2 - box_h // 2 + 24
    f_idx, f_body = _font(26, True), _font(18)
    for i, step in enumerate(steps):
        x = margin + i * (box_w + arrow)
        d.rounded_rectangle([x, y, x + box_w, y + box_h], radius=14,
                            fill=(255, 255, 255), outline=PALETTE["party_red"], width=3)
        d.rectangle([x, y, x + box_w, y + 46], fill=PALETTE["party_red"])
        d.text((x + box_w / 2, y + 23), str(i + 1), font=f_idx, fill=(255, 245, 224), anchor="mm")
        for j, ln in enumerate(_wrap(d, str(step), f_body, box_w - 28)[:5]):
            d.text((x + 14, y + 62 + j * 26), ln, font=f_body, fill=PALETTE["ink"])
        if i < n - 1:
            ax, ay = x + box_w + arrow / 2, y + box_h / 2
            d.line([(ax - 9, ay), (ax + 7, ay)], fill=PALETTE["gold"], width=4)
            d.polygon([(ax + 7, ay - 8), (ax + 19, ay), (ax + 7, ay + 8)], fill=PALETTE["gold"])
    im.save(path, "PNG")
    return str(path)


def quote_card(text, path, source="", width=1200, height=420):
    """引文卡。text 必须是抓取原文里的句子，不允许自行拟写。"""
    if not HAS_PIL:
        return None
    im, d = _canvas(width, height, (250, 244, 240))
    d.rectangle([0, 0, 12, height], fill=PALETTE["party_red"])
    f_q, f_s = _font(32, True), _font(22)
    lines = _wrap(d, str(text), f_q, width - 160)[:6]
    total_h = len(lines) * 48
    y0 = max(56, height // 2 - total_h // 2 - 16)
    d.text((40, max(10, y0 - 40)), "“", font=_font(72, True), fill=PALETTE["gold"])
    for j, ln in enumerate(lines):
        d.text((78, y0 + j * 48), ln, font=f_q, fill=PALETTE["ink"])
    if source:
        d.text((78, min(height - 50, y0 + total_h + 16)), f"—— {source}",
               font=f_s, fill=PALETTE["grey"])
    im.save(path, "PNG")
    return str(path)


FIGURE_FUNCS = {"bar": bar_chart, "pie": pie_chart, "timeline": timeline,
                "stat": stat_card, "flow": flow_chart, "quote": quote_card}


def render(spec, name=None):
    """按声明式 spec 出图。spec = {"kind": "timeline", "data": [...], "title": "..."}。

    供 PPT/Word 生成器批量调用，避免每种材料各写一遍画图代码。
    """
    kind = (spec or {}).get("kind")
    fn = FIGURE_FUNCS.get(kind)
    if not fn:
        raise ValueError(f"未知图型 {kind!r}，可选：{', '.join(sorted(FIGURE_FUNCS))}")
    if not HAS_PIL:
        return None
    path = out_path(name or spec.get("name") or kind)
    data = spec.get("data") or []
    if kind == "stat":
        return fn(data[0], data[1], path, spec.get("sub", "")) if len(data) >= 2 else None
    if kind == "quote":
        return fn(data[0], path, spec.get("source", "")) if data else None
    if kind == "bar":
        # bar_chart 有 unit 参数，别的图型没有。少了它柱子顶端只写"12"，
        # 读者不知道是 12 篇还是 12 条，图就失去了自证能力。
        return fn(data, path, spec.get("title", ""), spec.get("unit", ""))
    return fn(data, path, spec.get("title", ""))


def out_path(name, subdir="figures"):
    ensure_dirs()
    base = DATA_DIR / subdir
    base.mkdir(parents=True, exist_ok=True)
    return base / f"{slug(name, 44)}.png"
