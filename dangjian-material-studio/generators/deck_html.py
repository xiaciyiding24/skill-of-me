# -*- coding: utf-8 -*-
"""零依赖 HTML 课件渲染器。

为什么必须有这一层：python-pptx 是可选依赖，装不上时不能就出不了材料。
HTML 版可以直接在浏览器里"打印成 PDF"，也能投屏讲。图片复制成同目录 assets/，
整个输出目录拷走就能用，不依赖 data/ 里的绝对路径。
"""
import html
import shutil
from pathlib import Path

from core.util import OUTPUT_DIR, ensure_dirs, now_cn, slug

CSS = """
@page{size:297mm 167mm;margin:0}
*{box-sizing:border-box;margin:0;padding:0}
body{background:#4a4a4a;font-family:"Microsoft YaHei","PingFang SC","Source Han Sans SC",sans-serif;
     color:#2d2d30;padding:24px 0}
.deck{max-width:1280px;margin:0 auto}
.slide{position:relative;width:1280px;height:720px;background:#fcfaf7;margin:0 auto 24px;
       padding:64px 72px 84px;overflow:hidden;box-shadow:0 6px 24px rgba(0,0,0,.35);
       page-break-after:always;break-after:page}
.slide:before{content:"";position:absolute;left:0;top:0;width:100%;height:10px;
       background:linear-gradient(90deg,#c41e26 0%,#8c1218 62%,#c9a24a 100%)}
.no{position:absolute;right:36px;bottom:30px;font-size:15px;color:#8a8a8e}
.footer{position:absolute;left:72px;right:120px;bottom:30px;font-size:14px;color:#6b6b70;
       border-top:1px solid #e3ddd4;padding-top:10px;line-height:1.5}
h1{font-size:52px;line-height:1.3;color:#8c1218;font-weight:700;letter-spacing:1px}
h2{font-size:38px;color:#8c1218;font-weight:700;margin-bottom:8px;line-height:1.3}
h2 .idx{color:#c9a24a;margin-right:14px;font-size:32px}
.part{font-size:20px;color:#8a8a8e;font-weight:400;margin-left:10px}
.sub{font-size:22px;color:#5a5a5e;margin-top:26px;line-height:1.8}
.rule{width:96px;height:5px;background:#c9a24a;margin:26px 0 34px}
.body{display:flex;gap:40px;align-items:flex-start;margin-top:18px}
.col{flex:1;min-width:0}
ul{list-style:none}
li{position:relative;padding-left:28px;margin-bottom:22px;font-size:21px;line-height:1.72}
li:before{content:"";position:absolute;left:0;top:12px;width:11px;height:11px;
       background:#c41e26;border-radius:2px;transform:rotate(45deg)}
.cite{display:block;font-size:14px;color:#8a8a8e;margin-top:7px;padding-left:0}
figure{width:380px;flex:0 0 380px;text-align:center}
figure img{max-width:100%;max-height:420px;border:1px solid #e3ddd4;background:#fff;padding:6px}
figcaption{font-size:14px;color:#6b6b70;margin-top:10px;line-height:1.5}
.quote{margin-top:40px;padding:38px 44px;background:#fff;border-left:8px solid #c41e26;
       box-shadow:0 2px 10px rgba(0,0,0,.06)}
.quote p{font-size:27px;line-height:1.85;color:#2d2d30}
.quote .src{font-size:16px;color:#8a8a8e;margin-top:22px;text-align:right}
.toc{margin-top:20px}
.toc li{font-size:26px;margin-bottom:26px;padding-left:0}
.toc .n{display:inline-block;width:52px;height:52px;line-height:52px;text-align:center;
       background:#8c1218;color:#fff;border-radius:50%;font-size:22px;margin-right:22px}
.toc .c{float:right;color:#a0a0a4;font-size:18px;line-height:52px}
.note{margin-top:34px;padding:30px 34px;background:#fff8e6;border:1px solid #e8d9a8;font-size:20px;
       line-height:1.85;color:#5a4a1a}
.note li{font-size:19px;margin-bottom:14px}
.note li:before{background:#c9a24a}
.refs{margin-top:24px}
.refs li{font-size:16px;line-height:1.7;margin-bottom:16px;padding-left:0;color:#4a4a4e;
       word-break:break-all}
.vcards{margin-top:22px}
.vcard{display:flex;gap:20px;background:#fff;border:1px solid #e3ddd4;padding:18px 22px;
       margin-bottom:18px;align-items:flex-start}
.vcard .badge{flex:0 0 62px;height:62px;background:#8c1218;color:#fff;border-radius:6px;
       display:flex;align-items:center;justify-content:center;font-size:26px}
.vcard .t{font-size:21px;font-weight:700;line-height:1.5;color:#2d2d30}
.vcard .m{font-size:15px;color:#8a8a8e;margin-top:8px;line-height:1.6}
.vcard a{font-size:15px;color:#1c4e84;word-break:break-all;text-decoration:none}
.vcard .ok{color:#21765a;font-weight:700}
.vcard .bad{color:#c41e26;font-weight:700}
.closing{text-align:center;padding-top:170px}
.closing h1{font-size:66px}
.big{font-size:26px;color:#5a5a5e;margin-top:40px;line-height:1.9}
.secwrap{padding-top:150px;text-align:center}
.secwrap .idx{font-size:110px;color:#c9a24a;font-weight:700;line-height:1}
.secwrap h2{font-size:46px;margin-top:24px}
@media print{
  body{background:#fff;padding:0}
  /* 一页一滑：幻灯片是 1280x720，纸按 16:9 给固定尺寸（@page 已声明 297mm 167mm）。
     用 100vh 在打印时不可靠——浏览器按纸张 DPI 折算，容易挤出半页空白。 */
  .deck{max-width:none}
  .slide{margin:0;box-shadow:none;width:297mm;height:167mm;
         page-break-after:always;break-after:page;overflow:hidden}
  .slide:last-child{page-break-after:auto;break-after:auto}
}
"""


def _esc(t):
    return html.escape(str(t or ""))


def _copy_assets(slides, out_dir):
    """把用到的图片复制到 <out>/assets/，输出目录自包含。"""
    assets = out_dir / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    mapping = {}
    for s in slides:
        img = s.get("image")
        if not img or not img.get("local"):
            continue
        src = Path(img["local"])
        if not src.is_file() or src in mapping:
            continue
        dest = assets / f"{len(mapping) + 1:02d}-{src.name}"
        try:
            shutil.copy2(str(src), str(dest))
            mapping[src] = dest
            img["rel"] = f"assets/{dest.name}"
        except OSError as e:
            img["copy_error"] = f"{type(e).__name__}: {e}"
    return [str(v) for v in mapping.values()]


def _slide_html(s):
    k = s.get("kind")
    title = _esc(s.get("title"))
    part = f'<span class="part">{_esc(s.get("part"))}</span>' if s.get("part") else ""
    inner = ""

    if k == "title":
        inner = (f'<div style="padding-top:120px"><h1>{title}</h1><div class="rule"></div>'
                 f'<div class="sub">{_esc(s.get("subtitle"))}</div></div>')
        if s.get("image"):
            inner += _figure_html(s["image"], wide=True)
    elif k == "toc":
        rows = "".join(f'<li><span class="n">{_esc(i.get("no"))}</span>{_esc(i.get("title"))}'
                       f'<span class="c">{_esc(i.get("count"))} 条要点</span></li>'
                       for i in s.get("items") or [])
        inner = f'<h2>{title}</h2><div class="rule"></div><ul class="toc">{rows}</ul>'
    elif k == "section":
        inner = (f'<div class="secwrap"><div class="idx">{_esc(s.get("no_label"))}</div>'
                 f'<h2>{title}</h2></div>')
    elif k == "bullets":
        lis = "".join(f'<li>{_esc(b.get("text"))}'
                      f'<span class="cite">出处：{_esc(b.get("cite"))}　{_esc(b.get("url"))}</span></li>'
                      for b in s.get("items") or [])
        inner = f'<h2>{title}{part}</h2><div class="rule"></div><div class="body"><div class="col"><ul>{lis}</ul></div>'
        if s.get("image"):
            inner += _figure_html(s["image"])
        inner += '</div>'
    elif k == "quote":
        inner = (f'<h2>{title}</h2><div class="rule"></div>'
                 f'<div class="quote"><p>“{_esc(s.get("text"))}”</p>'
                 f'<div class="src">—— {_esc(s.get("cite"))}</div></div>')
    elif k == "figure":
        inner = f'<h2>{title}</h2><div class="rule"></div>'
        if s.get("image"):
            inner += _figure_html(s["image"], wide=True)
        elif s.get("figure_skipped"):
            inner += f'<div class="note">{_esc(s["figure_skipped"])}</div>'
    elif k == "video":
        cards = "".join(_video_card(c) for c in s.get("cards") or [])
        inner = f'<h2>{title}</h2><div class="rule"></div><div class="vcards">{cards}</div>'
    elif k == "note":
        items = "".join(f'<li>{_esc(x)}</li>' for x in s.get("items") or [])
        body = _esc(s.get("text")) if not items else f'<ul>{items}</ul>'
        inner = f'<h2>{title}</h2><div class="rule"></div><div class="note">{body}</div>'
    elif k == "refs":
        lis = "".join(f'<li>{_esc(r)}</li>' for r in s.get("items") or [])
        inner = f'<h2>{title}{part}</h2><div class="rule"></div><ul class="refs">{lis}</ul>'
    elif k == "closing":
        inner = (f'<div class="closing"><h1>{_esc(s.get("text"))}</h1><div class="rule" '
                 f'style="margin:36px auto"></div><div class="big">{title}</div></div>')
    else:
        inner = f'<h2>{title}</h2>'

    return (f'<section class="slide" id="s{s.get("no")}">{inner}'
            f'<div class="footer">{_esc(s.get("footer"))}</div>'
            f'<div class="no">{_esc(s.get("no"))} / {_esc(s.get("total"))}</div></section>')


def _figure_html(img, wide=False):
    src = img.get("rel") or img.get("local") or ""
    if not src:
        return ""
    if img.get("copy_error"):
        return f'<div class="note">配图复制失败：{_esc(img["copy_error"])}</div>'
    w = ' style="width:100%"' if wide else ""
    cap = _esc(img.get("alt") or "")
    if img.get("generated"):
        cap = (cap + "　" if cap else "") + "（本图由素材数据生成）"
    return (f'<figure{w}><img src="{_esc(src)}" alt="{_esc(img.get("alt") or "")}">'
            f'<figcaption>{cap}</figcaption></figure>')


def _video_card(c):
    state = ""
    if c.get("reachable") is True:
        state = '<span class="ok">✓ 采集时已确认可访问</span>'
    elif c.get("reachable") is False:
        state = '<span class="bad">✗ 采集时已失效，请勿使用</span>'
    else:
        state = '<span class="m">未回访，请点开确认</span>'
    meta = "　".join(x for x in [_esc(c.get("column")), _esc(c.get("site")),
                                 _esc(c.get("published")), state] if x)
    return (f'<div class="vcard"><div class="badge">▶</div><div class="col">'
            f'<div class="t">{_esc(c.get("title"))}</div>'
            f'<div class="m">{meta}</div>'
            f'<a href="{_esc(c.get("url"))}" target="_blank" rel="noopener">{_esc(c.get("url"))}</a>'
            f'</div></div>')


def render(slides, outline, name=None):
    """输出 index.html + assets/。返回 (html_path, 输出目录)。"""
    ensure_dirs()
    stem = slug(name or outline.get("topic") or "deck", 40)
    out_dir = OUTPUT_DIR / f"{stem}-课件-{now_cn()[:10]}"
    out_dir.mkdir(parents=True, exist_ok=True)
    copied = _copy_assets(slides, out_dir)
    body = "\n".join(_slide_html(s) for s in slides)
    doc = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(outline.get('topic'))}·党课课件</title>
<style>{CSS}</style></head>
<body><div class="deck">
{body}
</div>
<!-- 生成时间 {now_cn()} ｜ 共 {len(slides)} 页 ｜ 抽取式生成，每条要点均标注出处 -->
<!-- 打印为 PDF：浏览器 Ctrl+P，纸张选横向、边距选无、勾选"背景图形" -->
</body></html>"""
    path = out_dir / "index.html"
    path.write_text(doc, encoding="utf-8", newline="\n")
    return str(path), str(out_dir), copied


def to_pdf_hint(html_path):
    return (f"HTML 课件已生成：{html_path}\n"
            f"转 PDF：用浏览器打开 → Ctrl+P → 目标选\"另存为 PDF\" → 布局横向 → 边距无 → 勾选背景图形。\n"
            f"若本机装了 LibreOffice，可用 pdf_build.py 自动转换。")
