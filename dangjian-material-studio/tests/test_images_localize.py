# -*- coding: utf-8 -*-
"""配图下载与本地化：core/images.py 的直接覆盖（此前这个模块零直接覆盖）。

锁的都是"课件缺图"这类事故的真实源头——它不在渲染层，而在取材这一层：
1. 图没落盘时条目里只剩一串指向空气的路径，大纲照样把版面排给图，
   直到出 pptx 才报 missing_images（实测发生过：课件都做完了才发现没图）。
2. 相对地址（上游没拼成绝对 URL）老实现是静默跳过——课件看起来"有图"，
   实际是空壳，而且没人知道为什么缺。现在必须往 image_errors 里留原因。
3. Content-Type 不可信：12371 的图常给空 ctype / application/octet-stream，
   按 ctype 猜会落一堆 .img 文件，PPT/Word 都不认这种扩展名，插图全废。
   所以格式一律按文件头判，落对扩展名。

网络一律打桩 core.net.download_bytes；落盘一律 tmp_path（IMG_DIR 被指过去），
全程零 socket（conftest 的 session 级守卫碰到真联网会当场 AssertionError）。
"""
from pathlib import Path

import pytest

from core import images, net, store
from generators import outline as O
from support import article, write_png

OK_URL = "https://www.12371.cn/upload/2024/04/14/meeting.jpg"
DECOR_URLS = ["https://www.12371.cn/images/logo.png",
              "https://mp.weixin.qq.com/s/qrcode_88.png",
              "https://www.dangjian.cn/theme/icon-home.gif"]

#: 只留文件头、后面填零的"残图"：够 _sniff_ext 认格式，又故意让 PIL 解不出来，
#: 这样用例只考"按文件头落扩展名"这一件事，不掺进尺寸判断。
CRAFTED = {
    ".jpg": b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"\x00" * 48,
    ".png": b"\x89PNG\r\n\x1a\n" + b"\x00" * 40,
    ".gif": b"GIF89a" + b"\x00" * 40,
    ".webp": b"RIFF(\x00\x00\x00WEBPVP8 ",
    ".bmp": b"BM" + b"\x00" * 40,
}


@pytest.fixture
def img_dir(tmp_path, monkeypatch):
    """把配图落盘目录指到 tmp_path：目录仍由 _dir_for 真建，但源码树一个字节不写。"""
    root = tmp_path / "images"
    monkeypatch.setattr(images, "IMG_DIR", root)
    return root


def _stub(monkeypatch, responses, default=None):
    """桩掉 net.download_bytes，返回调用记录。

    images.py 是按 `net.download_bytes(fetcher, url, ...)` 调的，所以换模块属性就够，
    不用碰 Fetcher，也不会走 socket。
    """
    calls = []

    def fake(fetcher, url, referer="", max_bytes=None, site=None):
        calls.append({"fetcher": fetcher, "url": url, "referer": referer, "max_bytes": max_bytes})
        if url in responses:
            got = responses[url]
        elif default is not None:
            got = default
        else:
            raise AssertionError(f"用例没给 {url} 准备下载桩——放它过去就是要联网")
        if isinstance(got, BaseException):
            raise got
        return got

    monkeypatch.setattr(net, "download_bytes", fake)
    return calls


def _bytes_of(tmp_path, name, w=200, h=160):
    """造一张真实 PNG 的字节（短边 >=120，过得了尺寸闸门）。"""
    return write_png(tmp_path / name, w, h).read_bytes()


def _item(iid, urls, **extra):
    it = {"id": iid, "title": "配图测试素材",
          "images": [{"url": u, "alt": f"图 {u[-12:]}"} for u in urls]}
    it.update(extra)
    return it


# ------------------------------------------------------------------ 正常路径


def test_localize_images_returns_the_same_list_it_stored_on_the_item(img_dir, tmp_path, monkeypatch):
    raw = _bytes_of(tmp_path, "src.png")
    calls = _stub(monkeypatch, {OK_URL: (raw, "image/png")})
    item = _item("item-normal", [OK_URL])
    item["images"][0]["width"] = 200

    out = images.localize_images(item, fetcher=object(), referer="https://www.12371.cn/a.shtml")

    assert len(out) == 1, "抓到一张真图就该有一条 images_local，空列表说明本地化链路断了"
    row = out[0]
    local = Path(row["local"])
    assert local.is_file(), "local 必须是盘上真实存在的文件，不能只是一串字符串"
    assert local.read_bytes() == raw, "落盘字节必须与抓到的字节一致，写坏了是渲染时才炸"
    assert local.parent == img_dir / "item-normal", "配图按素材 id 分目录落盘，换机器才找得回"
    assert local.name.startswith("01-") and local.suffix == ".png", "文件名要带 1 起的序号才排得稳"
    assert row["index"] == 1, "index 从 1 开始：0 会被下游当成“没有编号”"
    assert row["bytes"] == len(raw), "bytes 记的得是真实字节数，容量统计和缺图判断都靠它"
    assert row["url"] == OK_URL and row["alt"] == item["images"][0]["alt"], \
        "原图的 url/alt 要带下来：alt 是课件图注，url 是回查出处"
    assert out is item["images_local"], "返回值必须就是挂到条目上那个列表，不能两份副本"
    assert calls[0]["referer"] == "https://www.12371.cn/a.shtml", "12371 的图库认 Referer，不带给就不给图"
    assert calls[0]["max_bytes"] == images.MAX_BYTES, "抓图必须带体积上限，否则一个大文件就吃满磁盘"
    assert "image_errors" not in item, "全部成功就不该凭空多出缺图原因"


def test_referer_defaults_to_the_image_url_itself(img_dir, tmp_path, monkeypatch):
    raw = _bytes_of(tmp_path, "src2.png")
    calls = _stub(monkeypatch, {OK_URL: (raw, "image/png")})
    images.localize_images(_item("item-referer", [OK_URL]), fetcher=object())
    assert calls[0]["referer"] == OK_URL, "没给文章页 Referer 时至少要用图片自己的地址，空 Referer 会被图库挡掉"


# ------------------------------------------------- 相对地址 vs 装饰图（两类必须能区分）


def test_relative_image_url_is_recorded_as_a_failure_instead_of_being_skipped(img_dir, monkeypatch):
    """上游没把相对地址拼成绝对 URL 时必须留下原因。

    静默跳过的后果：条目里 images_local 是空的，但 images 有 3 条，
    看的人以为"图抓失败了"，实际上一张都没试着抓——课件里图位空着却没人知道为什么。
    """
    calls = _stub(monkeypatch, {})
    item = _item("item-relative", ["/upload/2024/04/meeting.jpg"])

    out = images.localize_images(item, fetcher=object())

    assert out == [], "相对地址本来就下不下来，不该产出“成功落地”的图"
    assert calls == [], "相对地址不该被当成 URL 送去下载"
    errs = item.get("image_errors") or []
    assert len(errs) == 1, f"相对地址必须记一条原因，实际是 {errs}"
    assert "相对地址未绝对化" in errs[0], f"原因要点明是相对地址没绝对化，实际是 {errs[0]}"
    assert "/upload/2024/04/meeting.jpg" in errs[0], "原因里要带上是哪张图，否则无法回页面排查"


def test_blank_url_is_reported_as_an_empty_address(img_dir, monkeypatch):
    _stub(monkeypatch, {})
    item = _item("item-blank", ["   "])
    images.localize_images(item, fetcher=object())
    assert item["image_errors"] == ["(空地址): 相对地址未绝对化"], \
        f"空地址也要留原因，而不是留一条没头没尾的记录，实际 {item['image_errors']}"


@pytest.mark.parametrize("url", DECOR_URLS)
def test_decorative_images_are_skipped_without_polluting_the_error_list(img_dir, monkeypatch, url):
    """logo / 二维码 / 图标是按设计过滤的装饰图：静默跳过，不进 image_errors。

    它们和"相对地址没绝对化"是两类事：装饰图不算缺，报出来只会把真正的原因淹掉。
    """
    calls = _stub(monkeypatch, {})
    item = _item("item-decor", [url])

    out = images.localize_images(item, fetcher=object())

    assert out == [], "装饰图不该被当配图收进 images_local"
    assert calls == [], "装饰图连下载都不该发起，白白多打一次图库"
    assert "image_errors" not in item, f"装饰图被过滤是设计行为，不该记成缺图原因：{item.get('image_errors')}"


def test_decorative_skip_and_relative_failure_stay_distinguishable(img_dir, tmp_path, monkeypatch):
    raw = _bytes_of(tmp_path, "mixed.png")
    good = "https://www.12371.cn/upload/real_photo.jpg"
    _stub(monkeypatch, {good: (raw, "image/png")})
    item = _item("item-mixed", [DECOR_URLS[0], "/upload/miss.jpg", good])

    out = images.localize_images(item, fetcher=object())

    errs = item.get("image_errors") or []
    assert len(out) == 1 and out[0]["url"] == good, "该落的图要落，不能被同条目里的装饰图带崩"
    assert len(errs) == 1, f"只该有相对地址那一条原因，装饰图不许混进来，实际 {errs}"
    assert "相对地址未绝对化" in errs[0] and "logo.png" not in errs[0], f"两类必须能区分，实际 {errs[0]}"


def test_non_strict_run_localizes_images_but_writes_no_errors(img_dir, tmp_path, monkeypatch):
    raw = _bytes_of(tmp_path, "lenient.png")
    _stub(monkeypatch, {OK_URL: (raw, "image/png")})
    item = _item("item-lenient", ["/upload/x.jpg", OK_URL], image_errors=["别处已经记下的原因"])

    out = images.localize_images(item, fetcher=object(), strict=False)

    assert len(out) == 1 and Path(out[0]["local"]).is_file(), "strict=False 只关错误记录，不关下载和落盘"
    assert item["image_errors"] == ["别处已经记下的原因"], "strict=False 不许动 image_errors，更不能追加"


# ------------------------------------------------------------------ 认格式


@pytest.mark.parametrize("ext", sorted(CRAFTED))
def test_magic_bytes_decide_the_extension_when_content_type_is_useless(img_dir, monkeypatch, ext):
    raw = CRAFTED[ext]
    url = f"https://www.12371.cn/upload/pic{ext}"
    _stub(monkeypatch, {url: (raw, "application/octet-stream")})
    item = _item("item-sniff", [url])

    out = images.localize_images(item, fetcher=object())

    local = Path(out[0]["local"])
    assert len(out) == 1 and local.is_file(), f"octet-stream 也得按文件头认出 {ext} 并落盘"
    assert local.suffix == ext, f"文件头是 {ext} 却落成 {local.suffix}：PPT/Word 按扩展名选解码器，认错了图就坏了"
    assert ".img" not in local.name, "落成本无扩展名意义的 .img 是当年插图全废的直接原因"
    assert local.read_bytes() == raw, "落盘内容要和抓到的字节一字不差"
    assert "image_errors" not in item, f"五种常见格式都不该被判失败，实际 {item.get('image_errors')}"


def test_unrecognized_image_format_is_reported_and_never_written(img_dir, monkeypatch):
    raw = b"\x00\x00\x00\x1cftypavif" + b"\x00" * 40
    url = "https://www.12371.cn/upload/pic.avif"
    _stub(monkeypatch, {url: (raw, "image/avif")})
    item = _item("item-avif", [url])

    out = images.localize_images(item, fetcher=object())

    assert out == [], "认不出格式的图不许当配图用——python-pptx / python-docx 插进去也是坏图"
    errs = item.get("image_errors") or []
    assert len(errs) == 1 and "认不出图片格式" in errs[0] and "image/avif" in errs[0], \
        f"要指名道姓说清是格式认不出，实际 {errs}"
    assert not list((img_dir / "item-avif").iterdir()), "认不出的格式不许留下半截文件"


def test_content_type_is_not_trusted_when_it_disagrees_with_the_bytes(img_dir, monkeypatch):
    """docstring 写了"别信 Content-Type"：站方头说 png、实际发 jpeg 时按 ctype 落 .png，
    渲染端按 png 解一张 jpeg，图直接坏掉（或被静默丢弃）。"""
    _stub(monkeypatch, {OK_URL: (CRAFTED[".jpg"], "image/png")})
    item = _item("item-liar", [OK_URL])

    out = images.localize_images(item, fetcher=object())

    local = Path(out[0]["local"])
    assert local.suffix == ".jpg", f"文件头是 JPEG 就必须落 .jpg，实际 {local.name}"
    assert local.read_bytes()[:3] == b"\xff\xd8\xff", "落盘的是真 JPEG 字节，扩展名必须与之一致"


def test_html_block_page_is_rejected_as_not_an_image(img_dir, monkeypatch):
    raw = "<html><body>您访问的页面已过期</body></html>".encode("utf-8")
    url = "https://www.12371.cn/upload/pic.jpg"
    _stub(monkeypatch, {url: (raw, "text/html; charset=utf-8")})
    item = _item("item-html", [url])

    out = images.localize_images(item, fetcher=object())

    assert out == [], "拦截页不是图"
    errs = item.get("image_errors") or []
    assert len(errs) == 1 and "不是图片" in errs[0] and "text/html" in errs[0], \
        f"要把 ctype 写进原因，人才看得出是被拦截页骗了，实际 {errs}"
    assert not list((img_dir / "item-html").iterdir()), "非图片字节不许落进图库"


def test_svg_passes_the_image_gate_on_content_type_alone(img_dir, monkeypatch):
    """现状：_looks_like_image 只看 ctype 以 image/ 开头就放行，svg 也一样被判成"图片"。

    这是个已知口子——python-pptx 根本插不进 svg。目前靠 _sniff_ext 认不出文件头
    把 svg 拦在落盘之前（所以下面端到端仍然报"认不出图片格式"），但错误原因说得
    很含糊。这条锁住当前两道闸门的真实组合，改动任何一道都会红。
    """
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360"><rect/></svg>'
    assert images._looks_like_image(svg, "image/svg+xml") is True, \
        "当前实现按 ctype 放行 svg：这张断言锁的是现状，别把它当'svg 能用'"
    assert images._looks_like_image(svg, "") is False, "没有 ctype 时 svg 会被第一道闸门挡下"

    _stub(monkeypatch, {OK_URL: (svg, "image/svg+xml")})
    item = _item("item-svg", [OK_URL])
    out = images.localize_images(item, fetcher=object())

    assert out == [], "svg 必须被第二道闸门（认不出文件头）挡住，不能进课件"
    assert any("认不出图片格式" in e for e in item["image_errors"]), "拦住了，但原因含糊（见汇报）"
    assert not list((img_dir / "item-svg").iterdir()), "svg 不许落盘"


# ------------------------------------------------------------------ 尺寸闸门


@pytest.mark.skipif(not images.HAS_PIL, reason="尺寸闸门依赖 Pillow，没装就只会走跳过检查那条路")
def test_icon_sized_image_is_deleted_from_disk_and_reported(img_dir, tmp_path, monkeypatch):
    small = _bytes_of(tmp_path, "small.png", 119, 400)
    edge = _bytes_of(tmp_path, "edge.png", 120, 400)
    small_url, edge_url = "https://www.12371.cn/upload/tiny.jpg", "https://www.12371.cn/upload/edge.jpg"
    _stub(monkeypatch, {small_url: (small, "image/png"), edge_url: (edge, "image/png")})
    item = _item("item-size", [small_url, edge_url])

    out = images.localize_images(item, fetcher=object())

    assert len(out) == 1 and out[0]["url"] == edge_url, "120px 是边界：短边等于 MIN_EDGE 不算过小"
    assert out[0]["index"] == 2, "边界图是第 2 张：index 要跟着原始序号走，不能重排"
    dropped = [p for p in (img_dir / "item-size").iterdir() if p.name.startswith("01-")]
    kept = [p for p in (img_dir / "item-size").iterdir() if p.name.startswith("02-")]
    assert not dropped, "尺寸过小的图要删掉：留在库里只会被下一轮又捡起来"
    assert len(kept) == 1, "过了闸门的图不能被误删"
    errs = item["image_errors"]
    assert len(errs) == 1 and f"尺寸过小(<{images.MIN_EDGE}px)" in errs[0], f"实际 {errs}"


def test_size_gate_is_skipped_when_pillow_is_missing(img_dir, tmp_path, monkeypatch):
    """装不了 Pillow 的机器：量不出尺寸就不能判"过小"，更不许把图删掉。"""
    monkeypatch.setattr(images, "HAS_PIL", False)
    tiny = _bytes_of(tmp_path, "tiny40.png", 40, 40)
    _stub(monkeypatch, {OK_URL: (tiny, "image/png")})
    item = _item("item-nopil", [OK_URL])

    out = images.localize_images(item, fetcher=object())

    assert len(out) == 1 and Path(out[0]["local"]).is_file(), "没有 PIL 时把图删掉是纯误杀"
    assert "image_errors" not in item, "没量过尺寸就不该冒出“尺寸过小”"


def test_broken_image_stays_in_the_library_because_the_size_check_swallows_errors(img_dir, tmp_path, monkeypatch):
    """现状：_too_small 把 Image.open 的异常咽掉返回 False，截断/坏图会被留在库里。

    后果是这张坏图会一路进到课件，直到渲染器（pptx 的 add_picture）才炸。
    这条锁住现状行为：真要改成"解不开就删+记原因"，得先改这里。
    """
    good = _bytes_of(tmp_path, "broken_src.png", 200, 160)
    broken = good[:32]                      # 只剩 PNG 文件头，解不出一张图
    _stub(monkeypatch, {OK_URL: (broken, "image/png")})
    item = _item("item-broken", [OK_URL])

    out = images.localize_images(item, fetcher=object())

    assert len(out) == 1, "文件头是 PNG，当前实现就认为它可用（哪怕解不开）"
    local = Path(out[0]["local"])
    assert local.is_file() and local.read_bytes() == broken, "坏图当前不会被删——它就是这么留在库里的"
    assert "image_errors" not in item, "当前实现不会为坏图留任何原因，缺图信息在这里就断了（见汇报）"
    assert images._too_small(local) is False, "_too_small 吞异常返回 False，这是上面的直接证据"


# ------------------------------------------------------------------ 数量上限


def test_limit_caps_both_the_images_kept_and_the_ones_downloaded(img_dir, tmp_path, monkeypatch):
    raw = _bytes_of(tmp_path, "many.png")
    urls = [f"https://www.12371.cn/upload/{i}.jpg" for i in range(1, 9)]
    calls = _stub(monkeypatch, {u: (raw, "image/png") for u in urls})
    item = _item("item-limit", urls)

    out = images.localize_images(item, fetcher=object(), limit=3)

    assert len(out) == 3, "给了 8 张只该落 limit 张：图库里塞太满，课件版面也吃不下"
    assert len(calls) == 3, f"够了 3 张就该收手，不该把 8 张全拖下来，实际下载 {len(calls)} 次"
    assert sorted(r["index"] for r in out) == [1, 2, 3], "落的是最靠前的 3 张，顺序就是页面上的顺序"
    assert len(list((img_dir / "item-limit").iterdir())) == 3, "盘上也只该有 3 个文件"


def test_entries_beyond_two_times_the_limit_are_never_even_examined(img_dir, tmp_path, monkeypatch):
    """扫描窗口是 limit*2：超出窗口的条目连看都不看。

    这条锁的是"别为了凑够 limit 张把整页图都下一遍"——12371 一篇文章能挂几十张图，
    没有窗口上限，limit=1 也会把人家的图库薅一遍。
    """
    raw = _bytes_of(tmp_path, "late.png")
    late = "https://www.12371.cn/upload/late.jpg"
    calls = _stub(monkeypatch, {late: (raw, "image/png")}, default=(raw, "image/png"))
    item = _item("item-window", ["/rel/1.jpg", "/rel/2.jpg", late, OK_URL])

    out = images.localize_images(item, fetcher=object(), limit=1)

    assert calls == [], f"第 3、4 张在 1*2 的扫描窗口外，一次下载都不该发生，实际 {calls}"
    assert out == [], "窗口内两张都是相对地址，没有图可落"
    assert len(item["image_errors"]) == 2, "只记窗口内那两张的原因，超窗口的不许记（它根本没被看过）"


# ------------------------------------------------------------------ 写盘与下载失败


def test_write_failure_is_recorded_and_that_path_is_not_handed_back(img_dir, tmp_path, monkeypatch):
    raw = _bytes_of(tmp_path, "disk.png")
    _stub(monkeypatch, {OK_URL: (raw, "image/png")})

    def boom(self, data):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "write_bytes", boom)
    item = _item("item-disk", [OK_URL])
    out = images.localize_images(item, fetcher=object())

    assert out == [], "写盘失败却把路径交回下游，等于大纲排了图位、pptx 再报 missing_images"
    errs = item["image_errors"]
    assert len(errs) == 1 and errs[0].startswith("写盘失败"), f"实际 {errs}"
    assert "No space left" in errs[0], "OSError 的原始信息要带出来，才知道是磁盘问题还是权限问题"
    assert not list((img_dir / "item-disk").iterdir()), "失败的图不能留下文件"


def test_download_failure_is_recorded_with_the_exception_type(img_dir, monkeypatch):
    long_url = "https://www.12371.cn/upload/" + "a" * 200 + ".jpg"
    _stub(monkeypatch, {OK_URL: net.FetchError("文件过大 7MB"), long_url: net.FetchError("x")})
    item = _item("item-fetch", [OK_URL])
    other = _item("item-long", [long_url])

    assert images.localize_images(item, fetcher=object()) == []
    assert item["image_errors"] == [f"{OK_URL}: FetchError"], \
        f"原因里要有地址和异常类型，实际 {item['image_errors']}"

    images.localize_images(other, fetcher=object())
    reason = other["image_errors"][0]
    assert reason.startswith(long_url[:70]) and len(reason) < 90, \
        f"超长 URL 必须截断到 70 字，否则大纲的配图抓取失败一节会被一条查询串撑爆：{reason!r}"


# ------------------------------------------------------------------ hero / 库存


def test_hero_prefers_an_already_localized_image_over_the_original_list():
    item = {"images_local": [{"url": "a.jpg", "alt": "没落地的"},
                             {"url": "b.jpg", "local": "C:/imgs/02-b.jpg"}],
            "images": [{"url": "c.jpg", "local": "C:/imgs/c.jpg"}]}
    hero = images.hero_image(item)
    assert hero["local"] == "C:/imgs/02-b.jpg", "封面必须取已经落地的图，images_local 优先于 images"
    assert hero["url"] == "b.jpg", "取的是 images_local 里带 local 的那条，不是第一条"


def test_hero_falls_back_to_images_when_images_local_is_an_empty_list():
    """坑在 [] 是假值：images_local 空掉时必须回落到 images，不能因为"键存在"就返回 None。"""
    item = {"images_local": [], "images": [{"url": "c.jpg", "local": "C:/imgs/c.jpg"}]}
    hero = images.hero_image(item)
    assert hero is not None and hero["local"] == "C:/imgs/c.jpg", f"空列表时应回落到 images，实际 {hero}"


def test_hero_returns_none_when_no_candidate_has_a_local_file():
    assert images.hero_image({"images_local": [{"url": "a"}], "images": [{"url": "c"}]}) is None, \
        "只有网络地址的图不能当封面：pptx 插图要读本地文件"
    assert images.hero_image({}) is None, "空条目不该抛 KeyError"


def test_inventory_counts_usable_images_and_stays_quiet_when_there_are_some(tmp_path):
    png = write_png(tmp_path / "inv.png", 200, 160)
    item = {"images_local": [{"local": str(png)}, {"url": "http://x/no.jpg"}]}
    inv = images.image_inventory(item)
    assert inv["usable"] == 1 and len(inv["images"]) == 1, "只数真带 local 的那条"
    assert inv["note"] == "", "有可用图就不该劝生成器改用数据图"
    assert inv["errors"] == [], "没失败过就不要凭空造出原因"


def test_inventory_falls_back_to_the_images_field(tmp_path):
    png = write_png(tmp_path / "inv2.png", 200, 160)
    inv = images.image_inventory({"images_local": [], "images": [{"local": str(png)}]})
    assert inv["usable"] == 1, "images_local 为空列表时要回落到 images，和 hero_image 保持一致"


def test_inventory_tells_the_generator_to_use_figures_when_nothing_is_usable():
    item = {"images_local": [], "images": [{"url": "http://x/1.jpg"}],
            "image_errors": ["http://x/1.jpg: FetchError"]}
    inv = images.image_inventory(item)
    assert inv["usable"] == 0 and inv["images"] == []
    assert "figures" in inv["note"], "一张可用图都没有时必须点名改用 core/figures.py，否则课件交白卷"
    assert inv["errors"] == item["image_errors"], "缺图原因要原样透传给生成器，不能被吞"


def test_inventory_currently_counts_a_local_path_whose_file_is_gone(tmp_path):
    """现状（已知缺口）：image_inventory 只看有没有 local 字段，不验盘上的文件在不在。

    目前没暴露成空壳课件，是因为取材那一层（generators/outline.py 选 hero 时自己
    做了 Path(...).is_file()）兜住了；但任何直接信 usable 的调用方都会被骗。
    这条锁现状：将来改成"只数盘上真存在的文件"时，断言要跟着改成 0。
    """
    png = write_png(tmp_path / "gone.png", 200, 160)
    was = str(png)
    Path(png).unlink()
    inv = images.image_inventory({"images_local": [{"local": was}]})
    assert Path(was).is_file() is False, "前提：文件确实已经不在盘上了"
    assert inv["usable"] == 1, "当前实现仍然把它算成可用图（改动这一点请同时改这条）"


# ------------------------------------------------------------------ 与 store/outline 的契约


def test_image_errors_survive_the_library_and_reach_the_outline(img_dir, tmp_path, monkeypatch):
    """防"缺图原因在生成链上被吞掉"：images → 库 → 大纲 → markdown 一条链走通。

    localize_images 记进条目的原因，要能穿过 store 的 JSON 落盘、
    被 select_evidence 取回来、出现在大纲的 image_errors 里，
    最后落到"配图抓取失败"那一节——否则使用者永远只看得到一张空白图位。
    """
    _stub(monkeypatch, {})
    row = article(title="高质量开展党纪学习教育", images=[{"url": "/upload/miss.jpg", "alt": "会议现场"}])
    item = dict(row)
    out = images.localize_images(item, fetcher=object())
    assert out == [] and item.get("image_errors"), "前提：取材阶段已经记下原因"

    store.save_item(item, quiet=True)
    store.rebuild_index()
    back = store.get_item(item["id"])
    assert back.get("image_errors") == item["image_errors"], "原因必须能过 JSON 落盘再取回来"

    o = O.build_outline("高质量开展党纪学习教育", item_ids=[item["id"]], with_videos=False)
    reasons = [e["error"] for e in o["image_errors"] if e["id"] == item["id"]]
    assert item["image_errors"][0] in reasons, f"大纲里必须看得到那条缺图原因，实际 {o['image_errors']}"
    md = O.to_markdown(o)
    assert "配图抓取失败" in md and "相对地址未绝对化" in md, "使用者看得见的 markdown 里也要有这一节"
