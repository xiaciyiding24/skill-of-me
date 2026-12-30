"""v1.5.0 多平台采集、统一下载、导入路由与新 CLI 命令测试（全程离线 mock，产物仅落 tmp_path）。"""
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path
from urllib.parse import quote, urlencode

import pytest
import requests
import yaml

import finmark
from finmark import cli
from finmark.collectors___init__ import build_collectors
from finmark.collectors_api import JsonApiCollector, dig_path, pick_value, render_url_template
from finmark.collectors_base import (
    BaseCollector, COLLECTOR_REGISTRY, CollectResult, SourceError,
    available_collector_names, expand_env, extract_urls, headers_for,
    platform_from_url, register_collector,
)
from finmark.collectors_browser import BrowserCollector
from finmark.collectors_import import ImportCollector, load_input_file
from finmark.collectors_platform import (
    BilibiliCollector, DouyinCollector, WechatCollector, WeiboCollector,
    XueqiuCollector, extract_aweme_id, extract_weibo_bid, get_mixin_key,
    is_wechat_block_page, parse_aweme_detail, parse_mblog, parse_wechat_html,
    parse_xueqiu_status, wbi_sign,
)
from finmark.downloader import AssetDownloader, DownloadPolicy, referer_for
from finmark.extract import extract_page_detail, parse_any_date
from finmark.http import (
    ERR_AUTH, ERR_BLOCKED, ERR_SSL, ERR_TOO_LARGE, FetchError, FetchResult,
    HttpClient, decode_text, filename_from_headers,
)
from finmark.models import Material
from finmark.package import CSV_HEADERS, build_deliverable
from finmark.pipeline import Pipeline
from finmark.sources import ChannelSource, Institution, SourceRegistry
from finmark.storage import Storage

ROOT = Path(__file__).resolve().parent.parent


# ==================================================================== 测试替身
class FakeResp:
    def __init__(self, content=b"", status_code=200, headers=None, url="",
                 apparent_encoding="", chunks=None):
        self.content = content if isinstance(content, bytes) else content.encode("utf-8")
        self.status_code = status_code
        self.headers = headers or {}
        self.url = url or "https://fake.local/"
        self.apparent_encoding = apparent_encoding
        self._chunks = chunks
        self.closed = False

    @property
    def text(self):
        return self.content.decode("utf-8", errors="replace")

    def iter_content(self, chunk_size=65536):
        if self._chunks is not None:
            for c in self._chunks:
                yield c
        else:
            yield self.content

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self):
        self.routes = {}
        self.calls = []
        self.headers = {}
        self.proxies = {}

    def get(self, url, **kw):
        self.calls.append(("GET", url, kw))
        item = self.routes.get(url)
        if item is None:
            return FakeResp(b"<html>ok</html>", 200, {"Content-Type": "text/html"}, url)
        return item(url) if callable(item) else item

    def post(self, url, **kw):
        self.calls.append(("POST", url, kw))
        item = self.routes.get(url)
        return item(url) if callable(item) else item


class FakeHttp:
    """模拟 HttpClient 接口（get/download/post），记录请求 URL 与请求头，绝不访问外网。"""

    def __init__(self, routes=None):
        self.routes = dict(routes or {})
        self.calls = []

    def _lookup(self, url):
        if url in self.routes:
            return self.routes[url]
        for k, v in self.routes.items():
            if k.endswith("*") and url.startswith(k[:-1]):
                return v
        raise FetchError("connection", f"未 mock 的请求: {url}")

    def get(self, url, headers=None, timeout=None, params=None):
        self.calls.append(("get", url, dict(headers or {})))
        r = self._lookup(url)
        return r(url) if callable(r) else r

    def post(self, url, json_body=None, data=None, headers=None, timeout=None):
        self.calls.append(("post", url, dict(headers or {}), json_body, data))
        r = self._lookup(url)
        return r(url) if callable(r) else r

    def download(self, url, max_bytes=50 * 1024 * 1024, headers=None, timeout=None):
        self.calls.append(("download", url, dict(headers or {})))
        r = self._lookup(url)
        res = r(url) if callable(r) else r
        if len(res.content or b"") > max_bytes:
            raise FetchError(ERR_TOO_LARGE, "超过大小上限")
        return res


def fr(text="", content=None, ctype="text/html; charset=utf-8", url="https://example.com/a"):
    if content is None:
        content = text.encode("utf-8")
    return FetchResult(url=url, status=200, content=content,
                       text=text if ctype.startswith("text/") or "json" in ctype else "",
                       final_url=url, content_type=ctype)


def make_inst(name="测试基金", itype="fund"):
    return Institution(name=name, type=itype)


def make_ch(collector="web", channel="official_site", urls=None, **kw):
    return ChannelSource(channel=channel, collector=collector, enabled=True,
                         start_urls=list(urls or []), **kw)


# ==================================================================== 1. HTTP 与编码
class TestHttpV150:
    def test_decode_text_gbk_meta_and_header(self):
        raw_gbk = "<html><meta charset='gb2312'><body>红利基金</body></html>".encode("gbk")
        assert "红利基金" in decode_text(raw_gbk, {})
        raw_utf8 = "<meta charset='utf-8'>投教".encode("utf-8")
        assert "投教" in decode_text(raw_utf8, {"Content-Type": "text/html; charset=utf-8"})
        assert decode_text(b"", {}) == ""

    def test_decode_text_skips_latin1_apparent(self):
        raw = "<p>基金定投</p>".encode("utf-8")
        assert "基金定投" in decode_text(raw, {"Content-Type": "text/html"}, apparent_encoding="ISO-8859-1")

    def test_filename_from_headers(self):
        h = {"Content-Disposition": "attachment; filename*=UTF-8''%E7%99%BD%E7%9A%AE%E4%B9%A6.pdf"}
        assert filename_from_headers(h) == "白皮书.pdf"
        assert filename_from_headers({"Content-Disposition": 'attachment; filename="a.pdf"'}) == "a.pdf"
        assert filename_from_headers({}) == ""

    def test_download_stream_too_large_no_partial_file(self):
        sess = FakeSession()
        resp = FakeResp(b"", headers={"Content-Type": "application/pdf"},
                        chunks=[b"x" * 80, b"y" * 80])
        sess.routes["https://cdn.example/big.pdf"] = resp
        hc = HttpClient(session=sess, min_interval=0, retries=0)
        with pytest.raises(FetchError) as ei:
            hc.download("https://cdn.example/big.pdf", max_bytes=100)
        assert ei.value.kind == ERR_TOO_LARGE
        assert resp.closed is True

    def test_download_content_length_precheck(self):
        sess = FakeSession()
        resp = FakeResp(b"small", headers={"Content-Length": "9999999"})
        sess.routes["https://cdn.example/cl.pdf"] = resp
        hc = HttpClient(session=sess, min_interval=0, retries=0)
        with pytest.raises(FetchError) as ei:
            hc.download("https://cdn.example/cl.pdf", max_bytes=1024)
        assert ei.value.kind == ERR_TOO_LARGE
        assert resp.closed is True

    def test_ssl_error_classified_not_retried(self):
        class SslSession(FakeSession):
            def get(self, url, **kw):
                raise requests.exceptions.SSLError("self signed certificate")

        hc = HttpClient(session=SslSession(), min_interval=0, retries=3)
        with pytest.raises(FetchError) as ei:
            hc.get("https://selfsigned.example/a")
        assert ei.value.kind == ERR_SSL

    def test_post_json_and_429_retry_after(self):
        sess = FakeSession()
        sleeps = []
        sess.routes["https://api.example/list"] = FakeResp(b'{"ok":1}', 200, {"Content-Type": "application/json"})
        hc = HttpClient(session=sess, min_interval=0, retries=0)
        out = hc.post("https://api.example/list", json_body={"page": 1})
        assert json.loads(out.text)["ok"] == 1
        assert sess.calls[-1][2]["json"] == {"page": 1}

        # 429 触发按 Retry-After 退避重试
        state = {"n": 0}

        def _rl(url):
            state["n"] += 1
            if state["n"] == 1:
                return FakeResp(b"rate limit", 429, {"Retry-After": "3"})
            return FakeResp(b"ok", 200)

        sess.routes["https://api.example/rl"] = _rl
        hc2 = HttpClient(session=sess, min_interval=0, retries=2,
                         backoff=1.0, sleeper=sleeps.append)
        assert hc2.get("https://api.example/rl").text == "ok"
        assert 3.0 in sleeps

    def test_robots_disallow_cached(self):
        sess = FakeSession()
        sess.routes["https://r.example/robots.txt"] = FakeResp(
            "User-agent: *\nDisallow: /private/\n", 200, {"Content-Type": "text/plain"})
        hc = HttpClient(session=sess, min_interval=0, retries=0, respect_robots=True)
        with pytest.raises(FetchError) as ei:
            hc.get("https://r.example/private/a")
        assert ei.value.kind == ERR_BLOCKED
        # robots.txt 每个 origin 只请求一次
        robots_calls = [c for c in sess.calls if c[1].endswith("/robots.txt")]
        assert len(robots_calls) == 1

    def test_headers_for_env_and_expand_env(self, monkeypatch):
        monkeypatch.setenv("FINMARK_TEST_CK", "tok123")
        ch = make_ch(headers={"Cookie": "a=${FINMARK_TEST_CK}", "X-Empty": ""},
                     options={"headers": {"X-Opt": "1"}})
        h = headers_for(ch)
        assert h["Cookie"] == "a=tok123" and h["X-Opt"] == "1" and "X-Empty" not in h
        assert expand_env("${UNSET_VAR_XYZ}") == "${UNSET_VAR_XYZ}"

    def test_platform_from_url_and_extract_urls(self):
        plat, ch, col = platform_from_url("https://mp.weixin.qq.com/s/abc")
        assert (plat, ch, col) == ("wechat", "wechat", "wechat")
        plat, ch, col = platform_from_url("https://www.bilibili.com/video/BV1xx411c7mD")
        assert col == "bilibili"
        assert platform_from_url("file:///D:/a.txt")[0] == "local_file"
        urls = extract_urls("快看 https://v.douyin.com/abc/ ，还有 https://x.com/1。")
        assert urls == ["https://v.douyin.com/abc/", "https://x.com/1"]


# ==================================================================== 2. 提取与日期
class TestExtractV150:
    def test_parse_any_date_formats(self):
        assert parse_any_date("2026年1月5日") == "2026-01-05"
        assert parse_any_date("1700000000").startswith("2023-")
        assert parse_any_date("1700000000000") == parse_any_date("1700000000")
        assert parse_any_date("not a date") == ""

    def test_extract_page_detail_content_and_assets(self):
        html = """<html><head><title>兜底标题</title></head><body>
        <h1 id="activity-name">基金定投白皮书发布</h1>
        <div id="js_content"><p>这是关于指数基金定投的正文段落。</p>
          <img data-src="https://mmbiz.qpic.cn/mmbiz_png/x/640" src="data:image/gif;base64,abc">
          <img class="logo" src="https://example.com/logo.png">
          <a href="https://example.com/files/report.pdf">下载报告PDF</a>
          <video src="https://example.com/v.mp4"></video>
        </div></body></html>"""
        d = extract_page_detail(html, base_url="https://mp.weixin.qq.com/s/1", content_id="js_content")
        assert "基金定投" in d["title"]
        assert "指数基金定投" in d["text"]
        assert "https://mmbiz.qpic.cn/mmbiz_png/x/640" in d["images"]
        assert not any("logo.png" in u for u in d["images"])
        assert any(u.endswith("report.pdf") for _, u in d["attachments"])
        assert "https://example.com/v.mp4" in d["videos"]


# ==================================================================== 3. 平台收集器
WECHAT_HTML = """<html><head><meta property="og:title" content="2026年红利基金定投策略解析"></head>
<body><strong id="js_name">示例基金</strong>
<h1 class="rich_media_title" id="activity-name">2026年红利基金定投策略解析</h1>
<div id="js_content"><p>本文讲解红利指数基金定投与资产配置方法，适合长期投资参考。</p>
<img data-src="https://mmbiz.qpic.cn/mmbiz_jpg/abc/640?wx_fmt=jpeg"></div>
<script>var ct = "1700000000"; var msg_cdn_url = "https://mmbiz.qpic.cn/mmbiz_jpg/cover/0?wx_fmt=jpeg";</script>
</body></html>"""


class TestPlatformCollectors:
    def test_wechat_parse_and_fetch(self):
        url = "https://mp.weixin.qq.com/s/test001"
        parsed = parse_wechat_html(WECHAT_HTML, url=url)
        assert parsed and parsed["title"] == "2026年红利基金定投策略解析"
        assert parsed["author"] == "示例基金"
        assert parsed["images"] and parsed["cover"]
        c = WechatCollector(FakeHttp({url: fr(WECHAT_HTML, url=url)}))
        res = c.fetch(make_inst(), make_ch("wechat", "wechat", [url]))
        assert res.errors == [] and len(res.materials) == 1
        m = res.materials[0]
        assert m.channel == "wechat" and m.collector == "wechat"
        assert m.extra["skip_detail_fetch"] is True
        assert m.extra["content_text"] and getattr(m, "_raw_html")

    def test_wechat_block_page_reported(self):
        url = "https://mp.weixin.qq.com/s/blocked"
        block_html = "<html><title>验证</title>当前环境异常，请完成以下操作验证</html>"
        assert is_wechat_block_page(block_html) is True
        assert parse_wechat_html(block_html) is None
        res = WechatCollector(FakeHttp({url: fr(block_html, url=url)})).fetch(
            make_inst(), make_ch("wechat", "wechat", [url]))
        assert res.materials == [] and res.errors[0].kind == ERR_BLOCKED
        assert "建议" in res.errors[0].message

    def test_weibo_parse_and_long_text_expand(self):
        bid = "N7xYz1234"
        assert extract_weibo_bid(f"https://weibo.com/1234567890/{bid}") == bid
        api_show = f"https://m.weibo.cn/statuses/show?id={bid}"
        api_ext = "https://m.weibo.cn/statuses/extend?id=555000"
        show = {"ok": 1, "data": {
            "id": "555000", "mid": "555000", "bid": bid, "isLongText": True,
            "text": "<p>前段文字</p>", "created_at": "Wed Nov 15 10:00:00 +0800 2023",
            "user": {"screen_name": "基金君"},
            "pics": [{"large": {"url": "https://wx1.sinaimg.cn/large/1.jpg"}}],
            "page_info": {"page_title": "债券基金科普"},
        }}
        ext = {"ok": 1, "data": {"longTextContent": "<p>完整长文：债券基金与利率债投资的区别详解。</p>"}}
        res = WeiboCollector(FakeHttp({api_show: fr(json.dumps(show), ctype="application/json"),
                                       api_ext: fr(json.dumps(ext), ctype="application/json")})).fetch(
            make_inst(), make_ch("weibo", "weibo", [f"https://weibo.com/1234567890/{bid}"]))
        assert len(res.materials) == 1
        m = res.materials[0]
        assert "完整长文" in m.extra["content_text"]
        assert m.extra["images"] == ["https://wx1.sinaimg.cn/large/1.jpg"]

    def test_weibo_login_wall_html_blocked(self):
        api = "https://m.weibo.cn/statuses/show?id=AbCdEf1234"
        res = WeiboCollector(FakeHttp({api: fr("<html>login 登录</html>")})).fetch(
            make_inst(), make_ch("weibo", "weibo", [f"https://weibo.com/1/AbCdEf1234"]))
        assert res.materials == [] and res.errors[0].kind == ERR_BLOCKED

    def test_wbi_sign_offline_deterministic(self):
        img = "7cd084941338484aae1ad9425b84077c"
        sub = "4932caff0ff746eab6042ad3e5f43e44"
        p1 = wbi_sign({"mid": 2, "b": "a!'()*"}, img, sub, wts=1700000000)
        p2 = wbi_sign({"b": "a!'()*", "mid": 2}, img, sub, wts=1700000000)
        assert p1 == p2 and p1["wts"] == 1700000000
        assert len(get_mixin_key(img + sub)) == 32
        mixin = get_mixin_key(img + sub)
        q = urlencode({"b": "a", "mid": 2, "wts": 1700000000})
        assert p1["w_rid"] == hashlib.md5((q + mixin).encode("utf-8")).hexdigest()

    def test_bilibili_view_and_error_codes(self):
        bv = "BV1xx411c7mD"
        view_url = f"https://api.bilibili.com/x/web-interface/view?bvid={bv}"
        payload = {"code": 0, "data": {
            "bvid": bv, "aid": 1, "cid": 999, "title": "三分钟看懂货币基金",
            "desc": "投教短视频介绍货币基金流动性。", "pubdate": 1700000000,
            "pic": "//i0.hdslb.com/bfs/archive/abc.jpg", "owner": {"name": "投教官方"},
        }}
        res = BilibiliCollector(FakeHttp({view_url: fr(json.dumps(payload), ctype="application/json")})).fetch(
            make_inst(), make_ch("bilibili", "bilibili", [f"https://www.bilibili.com/video/{bv}"]))
        assert len(res.materials) == 1
        m = res.materials[0]
        assert m.channel == "bilibili" and m.material_form == "video"
        assert m.extra["cover"].startswith("https://i0.hdslb.com/")

        risk_payload = {"code": -412, "message": "request was banned"}
        res2 = BilibiliCollector(FakeHttp({view_url: fr(json.dumps(risk_payload))})).fetch(
            make_inst(), make_ch("bilibili", "bilibili", [f"https://www.bilibili.com/video/{bv}"]))
        assert res2.materials == [] and res2.errors[0].kind == ERR_BLOCKED

    def test_douyin_render_data_and_login_wall(self):
        aid = "7351234567890123456"
        assert extract_aweme_id(f"https://www.douyin.com/video/{aid}") == aid
        obj = {"app": {"detail": {
            "awemeId": aid, "desc": "一分钟看懂红利低波基金", "createTime": "1700000000",
            "author": {"nickname": "投教君"},
            "video": {"cover": {"urlList": ["https://p3.douyinpic.com/c.jpg"]},
                      "playAddr": {"urlList": ["https://www.douyin.com/play/x.mp4"]}},
        }}}
        html = f'<html><script id="RENDER_DATA" type="application/json">{quote(json.dumps(obj))}</script></html>'
        parsed = DouyinCollector(None).parse_html(html, aweme_id=aid)
        assert parsed and parsed["title"] == "一分钟看懂红利低波基金"
        assert parsed["author"] == "投教君" and parsed["cover"]

        # 登录墙：如实报 auth_required，不尝试绕过
        url = f"https://www.douyin.com/video/{aid}"
        wall_html = "<html><title>抖音</title>登录后查看更多精彩内容</html>"
        res = DouyinCollector(FakeHttp({url: fr(wall_html, url=url)})).fetch(
            make_inst(), make_ch("douyin", "douyin", [f"3.55 复制打开抖音 https://www.douyin.com/video/{aid}"]))
        assert res.materials == []
        assert res.errors[0].kind == ERR_AUTH and "browser" in res.errors[0].message

    def test_xueqiu_warmup_retry_and_auth_error(self):
        api = "https://xueqiu.com/statuses/show.json?id=123456"
        st = {"id": 123456, "text": "<p>债市观点更新</p>", "target": "/1001/123456",
              "created_at": 1700000000000, "user": {"screen_name": "固收哥"}}
        seq = {"n": 0}

        def _route(url):
            seq["n"] += 1
            if seq["n"] == 1:
                return fr("", content=b"<html>need cookie</html>")
            return fr(json.dumps(st), ctype="application/json")

        http = FakeHttp({"https://xueqiu.com/": fr("<html>home</html>"), api: _route})
        res = XueqiuCollector(http).fetch(
            make_inst(), make_ch("xueqiu", "xueqiu", ["https://xueqiu.com/1001/123456"]))
        assert len(res.materials) == 1 and "债市观点" in res.materials[0].extra["content_text"]
        assert seq["n"] == 2 and http.calls[0][1] == "https://xueqiu.com/"

        err_json = json.dumps({"error_code": 10022, "error_description": "登录态失效"})
        res2 = XueqiuCollector(FakeHttp({"https://xueqiu.com/": fr("ok"), api: fr(err_json)})).fetch(
            make_inst(), make_ch("xueqiu", "xueqiu", ["https://xueqiu.com/1001/123456"]))
        assert res2.materials == [] and res2.errors[0].kind == ERR_AUTH

    def test_xueqiu_parse_status(self):
        d = parse_xueqiu_status({"id": 1, "text": "纯债基金回撤怎么看", "target": "/1/1"})
        assert d and d["url"] == "https://xueqiu.com/1/1"


# ==================================================================== 4. API / Browser / Import
class TestApiBrowserImport:
    def test_dig_and_template(self):
        obj = {"data": {"list": [{"detail": {"title": "产品A"}, "id": 42}]}}
        assert dig_path(obj, "data.list.0.detail.title") == "产品A"
        assert pick_value(obj["data"]["list"][0], "missing, detail.title") == "产品A"
        assert render_url_template("https://x.com/a/{id}.html", {"id": 42}) == "https://x.com/a/42.html"

    def test_api_collector_get_post_and_bad_list_path(self):
        ep = "https://api.example.com/contents"
        payload = {"code": 0, "data": {"records": [
            {"name": "养老FOF基金开放申购", "articleId": "a100", "publishTime": "2026-02-01",
             "desc": "<p>养老目标基金</p>", "coverUrl": "//img.example.com/c.jpg"},
        ]}}
        http = FakeHttp({ep: fr(json.dumps(payload), ctype="application/json")})
        ch = make_ch("api", "official_site", [ep],
                     options={"params": {"page": 1}, "list_path": "data.records",
                              "title_key": "title,name", "url_template": "https://www.example.com/p/{articleId}.html",
                              "image_key": "coverUrl"})
        # FakeHttp 精确匹配优先，使用带 query 的 URL 作为 key
        full_url = ep + "?page=1"
        http.routes[full_url] = fr(json.dumps(payload), ctype="application/json")
        res = JsonApiCollector(http).fetch(make_inst(), ch)
        assert res.errors == [] and len(res.materials) == 1
        m = res.materials[0]
        assert m.title == "养老FOF基金开放申购" and m.publish_date == "2026-02-01"
        assert m.url == "https://www.example.com/p/a100.html"
        assert m.extra["cover"] == "https://img.example.com/c.jpg"
        assert m.extra["skip_detail_fetch"] is True

        # POST + 错误 list_path 提示顶层键
        ch_post = make_ch("api", "official_site", [ep],
                          options={"method": "POST", "json_body": {"page": 1},
                                   "list_path": "wrong.path"})
        res2 = JsonApiCollector(http).fetch(make_inst(), ch_post)
        assert res2.errors[0].kind == "config" and "code" in res2.errors[0].message
        assert any(c[0] == "post" for c in http.calls)

    def test_browser_missing_playwright_dependency(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "playwright", None)
        monkeypatch.setitem(sys.modules, "playwright.sync_api", None)
        res = BrowserCollector(None).fetch(make_inst(), make_ch("browser", "other", ["https://xhs.example.com/a"]))
        assert res.materials == [] and res.errors[0].kind == "dependency"
        assert "pip install playwright" in res.errors[0].message

    def test_import_csv_chinese_columns(self, tmp_path):
        csv_p = tmp_path / "links.csv"
        csv_p.write_text("标题,链接,发布时间,摘要,机构\n红利基金科普,https://example.com/a,2026-01-05,定投摘要,某基金公司\n",
                         encoding="utf-8")
        rows = load_input_file(csv_p)
        assert len(rows) == 1
        res = ImportCollector(None).fetch(make_inst("默认机构"),
                                          make_ch("import", "other", [str(csv_p)], options={"enrich": False}))
        assert res.errors == [] and len(res.materials) == 1
        m = res.materials[0]
        assert m.title == "红利基金科普" and m.url == "https://example.com/a"
        assert m.institution == "某基金公司" and m.publish_date == "2026-01-05"
        assert m.extra["title_explicit"] is True

    def test_import_share_text_and_local_file(self, tmp_path):
        txt = tmp_path / "poster.txt"
        txt.write_text("黄金ETF定投笔记：分散配置、长期持有。", encoding="utf-8")
        share = "8.94 复制打开抖音，看看作品 https://v.douyin.com/abc123/ 复制此链接"
        res = ImportCollector(None, enrich=False).fetch(
            make_inst("手工导入"), make_ch("import", "other", [share, str(txt)], options={"enrich": False}))
        assert len(res.materials) == 2
        local_m = [m for m in res.materials if m.url.startswith("file://")][0]
        assert local_m.extra["local_inputs"] == [str(txt.resolve())]
        assert local_m.extra["skip_detail_fetch"] is True

    def test_import_enrich_wechat_route_and_explicit_title_preserved(self, tmp_path):
        url = "https://mp.weixin.qq.com/s/route1"
        http = FakeHttp({url: fr(WECHAT_HTML, url=url)})
        res = ImportCollector(http).fetch(
            make_inst("导入"), make_ch("import", "other", [], options={
                "enrich": True,
                "items": [{"标题": "清单指定标题", "链接": url, "机构": "指定机构", "机构类型": "bank"}],
            }))
        assert res.errors == [] and len(res.materials) == 1
        m = res.materials[0]
        assert m.extra["import_routed"] == "wechat"
        assert m.title == "清单指定标题" and m.institution == "指定机构"
        assert m.institution_type == "bank" and m.channel == "wechat"

    def test_import_enrich_failure_keeps_stub_and_error(self):
        url = "https://mp.weixin.qq.com/s/failed1"
        res = ImportCollector(FakeHttp({url: fr("<html>当前环境异常</html>", url=url)})).fetch(
            make_inst("导入"), make_ch("import", "other", [url]))
        assert len(res.materials) == 1 and res.materials[0].url == url
        assert res.errors and res.errors[0].kind == ERR_BLOCKED
        assert "import_enrich_error" in res.materials[0].extra

    def test_import_json_and_jsonl_and_invalid_file(self, tmp_path):
        jp = tmp_path / "list.json"
        jp.write_text(json.dumps({"items": [{"title": "A", "url": "https://a.com/1"}]}), encoding="utf-8")
        assert len(load_input_file(jp)) == 1
        jl = tmp_path / "list.jsonl"
        jl.write_text('{"title":"A","url":"https://a.com/1"}\n{"title":"B","url":"https://a.com/2"}\n',
                      encoding="utf-8")
        assert len(load_input_file(jl)) == 2
        # .txt 消歧：内容不含链接时按本地文本素材归档；内容含链接时按 URL 清单解析
        note = tmp_path / "note.txt"
        note.write_text("这是一句没有链接也不是路径的普通文本\n", encoding="utf-8")
        res_note = ImportCollector(None).fetch(make_inst(), make_ch("import", "other", [str(note)]))
        assert len(res_note.materials) == 1 and res_note.materials[0].extra["local_inputs"]

        url_txt = tmp_path / "urls.txt"
        url_txt.write_text("https://example.com/1\nhttps://example.com/2\n", encoding="utf-8")
        res_txt = ImportCollector(None, enrich=False).fetch(
            make_inst(), make_ch("import", "other", [str(url_txt)], options={"enrich": False}))
        assert len(res_txt.materials) == 2

        # 非专属平台 URL 在默认 enrich=True 下也不得丢弃，应保留为通用网页素材等待下载器富化
        res_web = ImportCollector(None).fetch(
            make_inst("普通导入"), make_ch("import", "other", ["https://www.bank-example.com.cn/licai/1"]))
        assert len(res_web.materials) == 1
        assert res_web.materials[0].url == "https://www.bank-example.com.cn/licai/1"
        assert not res_web.materials[0].extra.get("skip_detail_fetch")

        # 不存在的路径/无链接字符串明确报错
        res_err = ImportCollector(None).fetch(make_inst(), make_ch("import", "other", ["完全无效的输入字符串"]))
        assert res_err.materials == [] and res_err.errors[0].kind == "config"


# ==================================================================== 5. 统一资产下载器
class TestAssetDownloader:
    def _material(self, url="https://blog.example.com/a/1"):
        return Material(title="资产配置白皮书解读", url=url, institution="示例基金",
                        institution_type="fund", channel="official_site",
                        publish_date="2026-03-01")

    def test_download_and_persist_meta_and_resume(self, tmp_path):
        out = tmp_path / "out"
        s = Storage(out)
        detail_html = """<html><body><h1>资产配置白皮书解读（2026春季版）</h1>
        <div id="js_content"><p>核心观点：股债性价比处于历史中位区间，建议均衡配置。</p>
        <img src="https://mmbiz.qpic.cn/mmbiz_jpg/body1/640?wx_fmt=jpeg">
        <a href="/files/report.pdf">附件下载</a></div></body></html>"""
        http = FakeHttp({
            "https://blog.example.com/a/1": fr(detail_html, url="https://blog.example.com/a/1"),
            "https://mmbiz.qpic.cn/mmbiz_jpg/body1/640?wx_fmt=jpeg": fr(
                content=b"\xff\xd8\xff\xe0fakejpg", ctype="image/jpeg"),
            "https://blog.example.com/files/report.pdf": fr(
                content=b"%PDF-1.4 fakepdf", ctype="application/pdf"),
        })
        m = self._material()
        s.add(m)
        dl = AssetDownloader(http, s, DownloadPolicy())
        dl.process(m)
        m = s.get(m.fingerprint)
        assert m.download_status == "ok"
        assert len(m.local_files) >= 3
        assert "股债性价比" in m.content_text
        for lp in m.local_files:
            assert (out / lp).is_file()
        # save_asset 不改 local_path（元数据路径由 save_meta 设置）
        assert m.local_path == ""
        lp_meta = s.save_meta(m)
        disk_meta = json.loads((out / lp_meta).read_text(encoding="utf-8"))
        assert disk_meta["local_files"] == m.local_files and disk_meta["download_status"] == "ok"

        # 断点续传：重新加载同一素材再跑 process，已落盘二进制不重复 download
        http2 = FakeHttp({})  # 若发起新的 download 会抛 connection 错 -> failed
        dl2 = AssetDownloader(http2, s, DownloadPolicy())
        m2 = s.get(m.fingerprint)
        dl2.process(m2)
        assert not [c for c in http2.calls if c[0] == "download"]
        assert m2.download_status == "ok"
        s.close()

    def test_html_disguised_image_blocked_not_saved(self, tmp_path):
        s = Storage(tmp_path / "out")
        img_url = "https://mmbiz.qpic.cn/mmbiz_jpg/fake/0"
        http = FakeHttp({img_url: fr("<html>风控验证页面</html>", ctype="text/html")})
        m = self._material()
        m.extra["images"] = [img_url]
        m.extra["skip_detail_fetch"] = True
        s.add(m)
        AssetDownloader(http, s, DownloadPolicy(fetch_detail=False)).process(m)
        assert m.local_files == [] and m.download_status == "failed"
        errs = [a for a in m.extra["assets"] if a["status"] == "error"]
        assert errs and "防盗链" in errs[0]["error"]
        s.close()

    def test_referer_priority(self, tmp_path):
        s = Storage(tmp_path / "out")
        img_url = "https://mmbiz.qpic.cn/mmbiz_jpg/ref/0"
        http = FakeHttp({img_url: fr(content=b"\x89PNG\r\n", ctype="image/png")})
        pol = DownloadPolicy(fetch_detail=False, headers={"Referer": "https://policy.example/"})
        dl = AssetDownloader(http, s, pol)
        m1 = self._material("https://a.com/1")
        m1.extra["images"] = [img_url]
        s.add(m1)
        ch_custom = make_ch(headers={"Referer": "https://custom.example/page"})
        dl.process(m1, ch_custom)
        ref_sent = [c[2].get("Referer") for c in http.calls if c[0] == "download"][-1]
        assert ref_sent == "https://custom.example/page"

        m2 = self._material("https://a.com/2")
        m2.extra["images"] = [img_url]
        s.add(m2)
        dl.process(m2)  # 无用户 Referer -> 默认 mmbiz 防盗链优先于 policy？用户显式 policy 也优先于平台默认
        # policy Referer 属于用户/策略显式配置，优先于平台默认
        ref_sent2 = [c[2].get("Referer") for c in http.calls if c[0] == "download"][-1]
        assert ref_sent2 == "https://policy.example/"
        assert referer_for("https://mmbiz.qpic.cn/x.jpg") == "https://mp.weixin.qq.com/"
        s.close()

    def test_default_platform_referer_when_no_explicit(self, tmp_path):
        s = Storage(tmp_path / "out")
        img_url = "https://mmbiz.qpic.cn/mmbiz_jpg/def/0"
        http = FakeHttp({img_url: fr(content=b"\x89PNG\r\n", ctype="image/png")})
        m = self._material()
        m.extra["images"] = [img_url]
        s.add(m)
        AssetDownloader(http, s, DownloadPolicy(fetch_detail=False)).process(m)
        assert http.calls[-1][2]["Referer"] == "https://mp.weixin.qq.com/"
        s.close()

    def test_local_docx_import_copy_and_idempotent(self, tmp_path):
        import docx
        doc_path = tmp_path / "投教材料.docx"
        d = docx.Document()
        d.add_paragraph("跨境ETF溢价风险提示与投资者适当性说明")
        d.save(str(doc_path))

        s = Storage(tmp_path / "out")
        http = FakeHttp({})
        im_res = ImportCollector(http, enrich=False).fetch(
            make_inst("手工导入"), make_ch("import", "other", [str(doc_path)], options={"enrich": False}))
        m = im_res.materials[0]
        s.add(m)
        dl = AssetDownloader(http, s, DownloadPolicy())
        dl.process(m)
        assert any(p.endswith(".docx") for p in m.local_files)
        assert "跨境ETF溢价" in m.content_text
        assert m.material_form == "document"
        assert all(a["status"] == "ok" for a in m.extra["assets"])
        assert m.download_status == "ok"
        n_files, n_assets = len(m.local_files), len(m.extra["assets"])

        # 再处理一次（包括 file:// 路径兜底分支）不重复落盘
        dl.process(m)
        assert len(m.local_files) == n_files and len(m.extra["assets"]) == n_assets
        s.close()

    def test_max_bytes_limit_recorded(self, tmp_path):
        s = Storage(tmp_path / "out")
        pdf_url = "https://cdn.example/huge.pdf"
        http = FakeHttp({pdf_url: fr(content=b"0123456789abcdef", ctype="application/pdf")})
        m = self._material(pdf_url)
        s.add(m)
        AssetDownloader(http, s, DownloadPolicy(max_file_mb=0.000001, fetch_detail=False)).process(m)
        assert m.local_files == [] and m.download_status == "failed"
        assert "too_large" in m.extra["assets"][0]["error"]
        s.close()


# ==================================================================== 6. 存储与交付包
class TestStorageAndPackageV150:
    def test_same_title_not_overwritten_and_zip_contains_files(self, tmp_path):
        s = Storage(tmp_path / "out")
        http = FakeHttp({})
        paths = []
        for i in (1, 2):
            m = Material(title="同名基金营销海报", url=f"https://x.com/{i}",
                         institution="某基金", institution_type="fund",
                         channel="official_site", publish_date="2026-03-10")
            s.add(m)
            m.extra["content_text"] = f"第{i}份素材正文内容"
            AssetDownloader(http, s, DownloadPolicy()).process(m)
            p1 = s.save_meta(m)
            paths.append(p1)
            assert m.local_path.endswith(".json")
        assert paths[0] != paths[1]
        assert all((s.root / p).is_file() for p in paths)

        res = build_deliverable(s, tmp_path / "deliver.zip")
        assert res["local_files_total"] >= 2
        with zipfile.ZipFile(res["zip"]) as zf:
            names = zf.namelist()
            assert any("/files/" in n and n.endswith("body.txt") for n in names)
            assert "素材明细.csv" in names
        csv_text = Path(res["csv"]).read_text(encoding="utf-8-sig").splitlines()
        header = csv_text[0].split(",")
        assert CSV_HEADERS[0] == header[0] and "download_status" in header and "local_files" in header
        s.close()


# ==================================================================== 7. Pipeline 与 CLI
class _FixedCollector(BaseCollector):
    name = "web"

    def __init__(self, http=None, items=None):
        self.http = http
        self._items = items or []

    def fetch(self, institution, channel_source):
        return CollectResult(materials=[Material.from_dict(dict(m.to_dict())) for m in self._items])


class TestPipelineAndCliV150:
    def test_pipeline_download_true_and_default_offline(self, tmp_path):
        detail_html = ("<html><body><h1>新发基金募集公告</h1>"
                       "<p>本基金将于近期公开发售，投资于高等级信用债。</p></body></html>")
        http = FakeHttp({"https://fund.example/a/1": fr(detail_html, url="https://fund.example/a/1")})
        m1 = Material(title="新发基金募集公告", url="https://fund.example/a/1",
                      institution="某基金", institution_type="fund", channel="official_site")
        reg = SourceRegistry([make_inst()])
        reg._institutions[0].channels = [make_ch("web", "official_site", ["https://fund.example"])]
        st1 = Storage(tmp_path / "dl_on")
        pipe = Pipeline(reg, {"web": _FixedCollector(items=[m1])}, st1, http=http,
                        downloader=AssetDownloader(http, st1, DownloadPolicy()))
        stats = pipe.run(workers=1, download=True)
        assert stats.new == 1 and stats.downloaded_files >= 1
        saved = list(st1.iter_all())[0]
        assert saved.download_status == "ok" and saved.local_files
        assert (tmp_path / "dl_on" / "state.json").exists()
        st1.close()

        # 默认 download=None 且无 downloader：不发起详情页下载（保护离线单测兼容）
        http2 = FakeHttp({"https://fund.example/a/1": fr(detail_html)})
        m2 = Material(title="新发基金募集公告", url="https://fund.example/a/1",
                      institution="某基金", institution_type="fund", channel="official_site")
        st2 = Storage(tmp_path / "dl_default")
        stats2 = Pipeline(reg, {"web": _FixedCollector(items=[m2])}, st2, http=http2).run(workers=1)
        assert stats2.new == 1
        assert list(st2.iter_all())[0].local_files == []
        assert http2.calls == []
        st2.close()

    def test_cli_doctor_json_hides_secret(self, tmp_path, monkeypatch, capsys):
        secret = "super_secret_cookie_value_9f8e"
        monkeypatch.setenv("XUEQIU_COOKIE", secret)
        rc = cli.main(["--out", str(tmp_path / "o"), "doctor", "--json"])
        out = capsys.readouterr().out
        assert rc == 0
        assert secret not in out
        data = json.loads(out)
        assert data["version"] == finmark.__version__ == "1.5.0"
        assert data["env_credentials_set"]["XUEQIU_COOKIE"] is True

    def test_cli_platforms_json(self, capsys):
        assert cli.main(["platforms", "--json"]) == 0
        data = json.loads(capsys.readouterr().out)
        assert set(("web", "wechat", "weibo", "bilibili", "douyin", "xueqiu",
                    "api", "browser", "import")).issubset(set(data["collectors"]))
        assert len(data["matrix"]) >= 10

    def _minimal_cfg(self, tmp_path):
        cfg_dir = tmp_path / "cfg"
        cfg_dir.mkdir(exist_ok=True)
        cfg = cfg_dir / "sources.yaml"
        cfg.write_text(
            "institutions:\n"
            "  - name: 内置A\n    type: fund\n    channels:\n"
            "      - {channel: official_site, collector: web, start_urls: ['https://never.example/a']}\n",
            encoding="utf-8")
        return cfg

    def test_cli_collect_url_only_adhoc_and_package(self, tmp_path, monkeypatch, capsys):
        cfg = self._minimal_cfg(tmp_path)
        local_txt = tmp_path / "理财笔记.txt"
        local_txt.write_text("稳健理财第一课：先留足应急资金，再做基金定投。", encoding="utf-8")
        out = tmp_path / "out"
        http = FakeHttp({})  # 本地文件导入不应产生网络下载
        monkeypatch.setattr(cli, "_build_http", lambda *a, **k: http)
        rc = cli.main(["--out", str(out), "--config", str(cfg),
                       "--user-config", str(tmp_path / "u.yaml"),
                       "collect", "--url", str(local_txt), "--institution", "手工收集"])
        assert rc == 0
        stats = json.loads(capsys.readouterr().out)
        assert stats["new"] == 1 and stats["sources_total"] == 1  # 未误跑内置来源
        assert stats["downloaded_files"] == 1

        rc = cli.main(["--out", str(out), "--config", str(cfg), "package"])
        assert rc == 0 and (out / "金融营销素材交付包.zip").exists()
        with zipfile.ZipFile(out / "金融营销素材交付包.zip") as zf:
            assert any(n.endswith(".txt") and "/files/" in n for n in zf.namelist())

    def test_cli_download_backfill(self, tmp_path, monkeypatch, capsys):
        cfg = self._minimal_cfg(tmp_path)
        out = tmp_path / "backfill"
        st = Storage(out)
        m = Material(title="资产配置白皮书PDF", url="https://cdn.example/report.pdf",
                     institution="某基金", institution_type="fund", channel="official_site")
        st.add(m)
        st.save_meta(m)
        st.close()

        pdf_bytes = b"%PDF-1.4\n%mock pdf body\n"
        monkeypatch.setattr(cli, "_build_http", lambda *a, **k: FakeHttp({
            "https://cdn.example/report.pdf": fr(content=pdf_bytes, ctype="application/pdf"),
        }))
        rc = cli.main(["--out", str(out), "--config", str(cfg),
                       "--user-config", str(tmp_path / "u.yaml"), "download"])
        assert rc == 0
        res = json.loads(capsys.readouterr().out)
        assert res["processed"] == 1 and res["new_local_files"] >= 1
        st2 = Storage(out)
        m2 = list(st2.iter_all())[0]
        assert m2.download_status == "ok" and any(p.endswith(".pdf") for p in m2.local_files)
        st2.close()

    def test_cli_sources_add_new_options(self, tmp_path, capsys):
        cfg = self._minimal_cfg(tmp_path)
        ucfg = tmp_path / "user_sources.yaml"
        rc = cli.main([
            "--config", str(cfg), "--user-config", str(ucfg), "sources", "add",
            "--name", "微博测试号", "--type", "fund", "--collector", "weibo",
            "--url", "https://weibo.com/u/123456789", "--header", "Cookie: ${WEIBO_COOKIE}",
            "--option", "max_pages=2", "--exclude-keywords", "招聘", "广告",
        ])
        assert rc == 0
        capsys.readouterr()
        data = yaml.safe_load(ucfg.read_text(encoding="utf-8"))
        ch = data["institutions"][0]["channels"][0]
        assert ch["collector"] == "weibo" and ch["channel"] == "weibo"
        assert ch["headers"]["Cookie"] == "${WEIBO_COOKIE}"
        assert ch["options"]["max_pages"] == 2
        assert ch["exclude_keywords"] == ["招聘", "广告"]
        # 校验合并加载可过 SourceRegistry.validate
        reg = SourceRegistry.load_merged(cfg, user_path=ucfg)
        assert "微博测试号" in reg.names()

    def test_custom_collector_registration_and_build(self):
        class MyCollector(BaseCollector):
            name = "unit_custom"

            def fetch(self, institution, channel_source):
                return CollectResult()

        register_collector("unit_custom", MyCollector)
        try:
            assert "unit_custom" in available_collector_names()
            reg = SourceRegistry([Institution(name="自定义", type="fund", channels=[
                make_ch("unit_custom", "other", ["https://custom.example"])])])
            reg.validate()  # 不抛异常即通过
            built = build_collectors(FakeHttp())
            assert "unit_custom" in built and len(built) >= 12
        finally:
            COLLECTOR_REGISTRY.pop("unit_custom", None)

    def test_example_yaml_valid_and_registry_accepts(self):
        settings = yaml.safe_load((ROOT / "config" / "settings.example.yaml").read_text(encoding="utf-8"))
        assert settings["download"] is True and settings["max_file_mb"] == 50
        plat_text = (ROOT / "config" / "platforms.example.yaml").read_text(encoding="utf-8")
        data = yaml.safe_load(plat_text)
        reg = SourceRegistry.from_dict(data)
        reg.validate()
        assert len(reg.names()) >= 11


# ==================================================================== 兼容入口冒烟
def test_module_dunder_main_smoke():
    from finmark.__main__ import main as dm_main  # noqa: F401 - 导入即可验证入口可用
    assert finmark.__version__ == "1.5.0"
