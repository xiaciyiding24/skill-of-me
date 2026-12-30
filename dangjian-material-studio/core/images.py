# -*- coding: utf-8 -*-
"""把党媒文章里的配图抓到本地并落盘，供 PPT/Word/PDF 插图使用。

站点没图时不要放弃插图：改用 core/figures.py 把材料里的数字、年份、流程画成图。
"""
import hashlib
import re

from . import net
from .util import DATA_DIR, ensure_dirs

IMG_DIR = DATA_DIR / "images"
MIN_EDGE = 120          # 小于这个边长的多是图标/二维码
MAX_IMAGES_PER_ITEM = 6
MAX_BYTES = 4 * 1024 * 1024
BAD_HOST = re.compile(r"(qq\.com/logo|weixin|qrcode|code2|erweima|/count|stat\.|pixel|"
                      r"analytics|logo\.png|icon)", re.I)

try:
    from PIL import Image  # type: ignore
    HAS_PIL = True
except ImportError:
    Image = None
    HAS_PIL = False


def _dir_for(iid):
    ensure_dirs()
    path = IMG_DIR / str(iid)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _looks_like_image(raw, ctype):
    if ctype and ctype.startswith("image/"):
        return True
    return (raw or b"")[:6].startswith((b"\xff\xd8\xff", b"\x89PNG", b"GIF8", b"BM", b"RIFF"))


def _too_small(path):
    if not HAS_PIL:
        return False
    try:
        with Image.open(path) as im:
            w, h = im.size
        return w < MIN_EDGE or h < MIN_EDGE
    except Exception:
        return False


def _sniff_ext(raw, ctype):
    """按文件头认格式，别信 Content-Type。

    12371 的图返回的 ctype 常常是空的或 application/octet-stream，
    按 ctype 猜会落一堆 .img 文件——PPT/Word 都不认这种扩展名，插图就全废了。
    """
    b = raw or b""
    if b[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if b[:4] == b"\x89PNG":
        return ".png"
    if b[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return ".webp"
    if b[:2] == b"BM":
        return ".bmp"
    c = (ctype or "").lower()
    for key, ext in (("jpeg", ".jpg"), ("png", ".png"), ("gif", ".gif"),
                     ("webp", ".webp"), ("bmp", ".bmp")):
        if key in c:
            return ext
    return ""


def localize_images(item, fetcher=None, referer="", limit=MAX_IMAGES_PER_ITEM, strict=True):
    """下载 item['images'] 到 data/images/<id>/，返回带 local 字段的列表。

    strict=True 时把每张失败原因记进 item['image_errors']：材料缺图要让使用者看见，
    而不是静默生成一份"看起来有图"的空壳。
    """
    fetcher = fetcher or net.Fetcher()
    iid = item.get("id") or "misc"
    out, errors = [], []
    dest = _dir_for(iid)
    for idx, img in enumerate((item.get("images") or [])[:limit * 2]):
        url = (img.get("url") or "").strip()
        if not url.startswith("http"):
            # 走到这里说明上游没把相对地址拼成绝对地址：图一定下不下来，
            # 静默跳过的话课件里就只剩"看起来有图"的空壳，原因得让人看见。
            errors.append(f"{url[:70] or '(空地址)'}: 相对地址未绝对化")
            continue
        if BAD_HOST.search(url):
            continue
        try:
            raw, ctype = net.download_bytes(fetcher, url, referer=referer or url, max_bytes=MAX_BYTES)
        except Exception as e:
            errors.append(f"{url[:70]}: {type(e).__name__}")
            continue
        if not _looks_like_image(raw, ctype):
            errors.append(f"{url[:70]}: 不是图片({ctype})")
            continue
        ext = _sniff_ext(raw, ctype)
        if not ext:
            errors.append(f"{url[:70]}: 认不出图片格式({ctype})，不敢当图用")
            continue
        name = f"{idx + 1:02d}-{hashlib.sha1(url.encode()).hexdigest()[:8]}{ext}"
        path = dest / name
        try:
            path.write_bytes(raw)
        except OSError as e:
            errors.append(f"写盘失败 {name}: {e}")
            continue
        if _too_small(path):
            try:
                path.unlink()
            except OSError:
                pass
            errors.append(f"{url[:70]}: 尺寸过小(<{MIN_EDGE}px)")
            continue
        row = dict(img)
        row.update({"local": str(path), "bytes": len(raw), "index": idx + 1})
        out.append(row)
        if len(out) >= limit:
            break
    if errors and strict:
        item["image_errors"] = errors
    item["images_local"] = out
    return out


def hero_image(item):
    """挑一张当封面/页首图。"""
    for im in (item.get("images_local") or []) + (item.get("images") or []):
        if im.get("local"):
            return im
    return None


def image_inventory(item):
    """给生成器看的库存说明：有几张可用图、缺图原因是什么。"""
    usable = [im for im in (item.get("images_local") or item.get("images") or []) if im.get("local")]
    return {
        "usable": len(usable),
        "images": usable,
        "errors": item.get("image_errors") or [],
        "note": "" if usable else "无可用配图，建议改用 core/figures.py 生成数据图补足版面",
    }
