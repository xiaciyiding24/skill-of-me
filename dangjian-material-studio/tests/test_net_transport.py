# -*- coding: utf-8 -*-
"""传输层 core/net.py 的直接覆盖（此前这个模块零直接覆盖：老用例都是自己写假
_Fetcher 把整个传输层绕开的，net 里任何一条分支回归都不会有人发现）。

锁住的都是已经发生或随时会发生的真实事故：
1. 编码：人民网家族内部 UTF-8 / GB2312 都不统一，响应头又常不带 charset，
   requests 会自作主张猜成 ISO-8859-1 直接乱码。Response.text() 的回退链
   （档案值 -> utf-8 -> gbk -> big5 -> replace）必须要么解对、要么不崩。
2. 站点档案：12371 的检索页落在 search.12371.cn，档案 host 写的却是 www.12371.cn。
   匹配一旦退回取第一个或只比末段，检索页就拿到空档案、丢掉 block_detect，
   200 + 3.4KB error.html 的拦截页会被当成正常文章入库。ccdi.gov.cn 同属 gov.cn
   子域，只有去掉 www. 后最长匹配才认得出中央纪委的档案。
3. 重试与退避：12371 的封禁是间歇性的，同一 URL 打三次才稳；退避 3-6-12-24-30 封顶。
   最后一次失败之后不许再睡——白等 30 秒照样抛错，采 30 篇就是十几分钟的空转。
4. urllib 分支：404 必须包成 Response 交给 _blocked（站方的过期页就是 404+正文），
   gzip 体必须解压，URLError/超时/OSError 必须转成 FetchError，否则 get() 的
   重试循环根本接不住它。
5. 响应头大小写：requests 把服务器的 Content-Type 原样带过来，而 download_bytes
   按小写查，查不到就回落 application/octet-stream，配图全被判成不是图片。

网络零依赖：桩一律打在 Fetcher._raw_get / Fetcher._session（假 opener）/
core.net.time（假时钟）上；需要走 requests 那条路时用假响应对象喂
Fetcher._wrap_requests，不发真请求。落盘不进源码树（本文件不写任何文件）。

文件末尾有一条用例专门锁 conftest 里 session 级的 socket 守卫仍在生效：技能包
承诺离线可测，而抓取层是整个包里唯一的联网入口，只要有个用例忘了打桩，换台断网
的机器就会整片变红、并且看起来像站点挂了；守卫当场 AssertionError 才能把联网的
用例直接点名。is_reachable 是靠吞掉一切异常活着的，所以它和守卫的关系必须单独钉住
——守卫不能变成它的崩溃源。
"""
import gzip
import io
import json
import socket
import urllib.error
import urllib.parse
import zlib

import pytest

from core import net
from core.util import load_config

ART_URL = "https://www.12371.cn/2024-05-24/ARTI1716524040240838.shtml"
CN_TEXT = "高质量开展党纪学习教育，把纪律规矩转化为政治自觉、思想自觉、行动自觉。"

#: 自建档案表：故意把 gov.cn 排在 ccdi 前面，这样退回取第一个匹配的写法会立刻红；
#: 条数与真实 sites.json 无关，以后新增站点不该动到这些用例。
SITES = {
    "govcn_policy": {"name": "中国政府网", "host": "www.gov.cn", "encoding": "utf-8",
                     "pace_seconds": 0.6},
    "ccdi": {"name": "中央纪委国家监委网站", "host": "www.ccdi.gov.cn", "encoding": "utf-8",
             "pace_seconds": 1.0},
    "onethreesevenone": {"name": "共产党员网", "host": "www.12371.cn", "encoding": "utf-8",
                         "pace_seconds": 3.5,
                         "block_detect": {"min_bytes_valid": 20000,
                                          "redirect_bad_suffixes": ["/error.html",
                                                                    "/notFound.html"]}},
    "dangjian_cn": {"name": "党建网", "host": "www.dangjian.cn", "encoding": "utf-8",
                    "force_scheme": "http", "pace_seconds": 1.8},
    "cpc_people": {"name": "中国共产党新闻网", "host": "cpc.people.com.cn", "encoding": "utf-8"},
    "dangjian_people": {"name": "人民网党建", "host": "dangjian.people.com.cn", "encoding": "gb2312"},
    "dangshi_people": {"name": "人民网党史", "host": "dangshi.people.com.cn", "encoding": "gb2312"},
}

#: 12371 那类档案，但把 pace 压到几乎为零，让退避序列独占 sleeps 记录
#: （限速本身有专门的用例，不跟这里混在一起）。
FAST_BLOCK_SITE = {"block_detect": {"min_bytes_valid": 20000,
                                    "redirect_bad_suffixes": ["/error.html"]},
                   "pace_seconds": 0.05}


# ------------------------------------------------------------------ 测试替身

def _resp(url=ART_URL, body="", status=200, headers=None, encoding="utf-8"):
    """造真的 net.Response：待测的是 net 自己的逻辑，不需要假 Response。"""
    raw = body.encode("utf-8") if isinstance(body, str) else body
    return net.Response(url, status, dict(headers or {}), raw, encoding)


class _Transport:
    """桩在实例 f._raw_get 上的假传输：按脚本给 Response 或抛异常，并记账。"""

    def __init__(self, *script):
        self.script = list(script)
        self.calls = []

    def __call__(self, url, referer, site, timeout, extra):
        self.calls.append({"url": url, "referer": referer, "site": site,
                           "timeout": timeout, "extra": extra})
        item = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(item, Exception):
            raise item
        return item

    @property
    def attempts(self):
        return len(self.calls)


class _Clock:
    """替换 net.time 的假时钟：sleep 只记账（可选把时间往前推），绝不真等。"""

    def __init__(self, now=1000.0, advance=True):
        self.now = now
        self.advance = advance
        self.sleeps = []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        if self.advance:
            self.now += seconds


class _HttpResp:
    """urllib opener.open() 返回的假响应（本身是上下文管理器）。"""

    def __init__(self, body=b"", headers=None, url=ART_URL, status=200):
        self.raw_body = body if isinstance(body, bytes) else body.encode("utf-8")
        self.headers = dict(headers or {})
        self.url = url
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.raw_body

    def geturl(self):
        return self.url


class _Opener:
    """假 urllib opener：按脚本返回 _HttpResp 或抛异常，并记下发出去的请求。"""

    def __init__(self, *script):
        self.script = list(script)
        self.requests = []

    def open(self, req, timeout=None):
        self.requests.append({"url": req.full_url, "method": req.get_method(),
                              "data": req.data, "timeout": timeout, "req": req})
        item = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(item, Exception):
            raise item
        return item


class _RequestsResp:
    """只喂给 Fetcher._wrap_requests 的假 requests 响应，不发真请求。"""

    def __init__(self, content=b"", headers=None, url=ART_URL, status_code=200):
        self.content = content if isinstance(content, bytes) else content.encode("utf-8")
        self.headers = dict(headers or {})
        self.url = url
        self.status_code = status_code


def _sent_headers(req):
    """urllib 的 Request 把头名首字母大写存着（User-agent），比对前先归一小写。"""
    return {k.lower(): v for k, v in req.headers.items()}


def _fetcher(sites=None, transport="urllib", **kw):
    return net.Fetcher(config={"sites": SITES if sites is None else sites},
                       force_transport=transport, **kw)


def _stub_transport(monkeypatch, *script):
    """返回 (fetcher, 桩)：桩住 _raw_get，get() 的重试与退避逻辑照常真跑。"""
    f = _fetcher()
    tp = _Transport(*script)
    f._raw_get = tp
    return f, tp


def _clock(monkeypatch, now=1000.0, advance=True):
    c = _Clock(now, advance)
    monkeypatch.setattr(net, "time", c)
    return c


# ------------------------------------------------------------------ 1. 编码回退链

def test_text_decodes_utf8_bytes_even_when_the_profile_says_gbk():
    """档案写错编码时不能跟着错：gbk 解 UTF-8 中文字节会炸，必须回落到 utf-8。"""
    got = _resp(body=CN_TEXT, encoding="gbk").text()
    assert got == CN_TEXT, f"档案 gbk + 字节 UTF-8 时必须回落到 utf-8，实际拿到 {got[:24]!r}"
    assert "\ufffd" not in got, f"兜底替换字符不该出现，说明解错了：{got[:24]!r}"


def test_text_falls_back_to_gbk_when_the_profile_says_utf8():
    """人民网党史/党建是 GB2312 家族：档案给 utf-8 也解不出来，得靠 gbk 兜住。"""
    resp = net.Response(ART_URL, 200, {}, CN_TEXT.encode("gbk"), "utf-8")
    assert resp.text() == CN_TEXT, "utf-8 解 GBK 字节失败后必须回落到 gbk，不能返回乱码"


def test_text_maps_the_iso_8859_1_guess_to_utf8():
    """requests 猜的 ISO-8859-1 是最典型的坑：别名表不认它就直接整页乱码。"""
    resp = net.Response(ART_URL, 200, {}, CN_TEXT.encode("utf-8"), "iso-8859-1")
    got = resp.text()
    assert got == CN_TEXT, f"ISO-8859-1 必须归一成 utf-8，实际拿到 {got[:24]!r}"


def test_text_degrades_to_replacement_instead_of_raising():
    """三种编码全崩的脏字节（截断页/混合编码页）只能 replace 兜底，不许抛。"""
    raw = b"\x81\x30\x81\x30" + CN_TEXT.encode("gbk") + b"\xff \x81"
    for name in ("utf-8", "gbk", "big5"):
        with pytest.raises(UnicodeDecodeError):
            raw.decode(name)
    got = net.Response(ART_URL, 200, {}, raw, "utf-8").text()
    assert isinstance(got, str) and "\ufffd" in got, f"解不出时应替换而不是抛，实际 {got!r}"
    assert got, "兜底分支不能把正文吞成空串"


# ------------------------------------------------------------------ 2. JSON 壳

def test_json_accepts_a_bare_object_or_array():
    assert _resp(body='{"total": 2505, "list": []}').json() == {"total": 2505, "list": []}
    assert _resp(body="[]").json() == [], "空数组本身就是合法 JSON，不能当成没有 JSON 片段"
    assert _resp(body='[{"url": "x"}]').json()[0]["url"] == "x"


def test_json_peels_a_js_variable_shell():
    """dangjian.cn 的 feed 是 var X = {...}; ，直接 loads 必挂。"""
    assert _resp(body='var PAGE_INDEX_MAP = {"total": 30, "items": ["a"]};\n').json() == \
        {"total": 30, "items": ["a"]}
    assert _resp(body='document.write([{"title": "党纪学习教育"}]);').json()[0]["title"] == \
        "党纪学习教育"


def test_json_with_two_variable_shells_fails_loudly_not_silently():
    """如实记下现状：抠壳用的是贪婪正则，两个壳会被并成一坨，只能抛 FetchError。

    这条防的是接口哪天改成一次返回两个对象、却没人意识到抓不到；同时确认漏给
    上游的是 FetchError（上游只兜 FetchError）。
    """
    with pytest.raises(net.FetchError) as ei:
        _resp(body='var a = {"x": 1}; var b = {"y": 2};').json()
    assert "JSON 解析失败" in str(ei.value), f"要的是解析失败而不是别的异常：{ei.value}"
    assert _resp(body='cb({"data": [{"x": 1}, {"y": 2}]});').json() == \
        {"data": [{"x": 1}, {"y": 2}]}, "单个壳套数组必须照旧能解"


def test_json_raises_fetcherror_for_empty_or_jsonless_body():
    with pytest.raises(net.FetchError) as ei_empty:
        _resp(body="").json()
    assert "响应不是 JSON" in str(ei_empty.value), f"空 body 的原因要说清：{ei_empty.value}"
    with pytest.raises(net.FetchError) as ei_html:
        _resp(body="<html><body>系统繁忙</body></html>").json()
    assert "系统繁忙" in str(ei_html.value), "失败消息要带正文片段，否则没法查站点"
    assert "JSONDecodeError" not in repr(ei_html.value), "不能把 JSONDecodeError 漏给上游"


# ------------------------------------------------------------------ 3. 站点档案匹配

def test_search_subdomain_inherits_the_block_detect_of_its_parent_site():
    """最要紧的一条：search.12371.cn 拿不到 block_detect，拦截页就会当文章入库。"""
    sid, site = _fetcher().site_for_url("https://search.12371.cn/search.php?t=merge&q=%E5%85%9A")
    assert sid == "onethreesevenone", f"检索子域必须认到共产党员网，实际 {sid!r}"
    assert "block_detect" in site, "档案里必须带着 block_detect，否则 200+error.html 无人拦"
    assert site["block_detect"]["min_bytes_valid"] == 20000
    assert site["pace_seconds"] == 3.5, "12371 的限速是探针测出来的，不能被丢掉"


def test_longest_host_match_wins_over_a_shorter_parent_domain():
    f = _fetcher()
    sid, site = f.site_for_url("https://ccdi.gov.cn/bqsm/202004/t20200426_17825.html")
    assert sid == "ccdi", f"gov.cn 排在 ccdi 前面，取第一个匹配就会错认 govcn_policy：{sid!r}"
    assert site["name"] == "中央纪委国家监委网站"
    assert f.site_for_url("https://www.gov.cn/zhengce/")[0] == "govcn_policy"
    assert f.site_for_url("https://sousuo.www.gov.cn/search-gov/data")[0] == "govcn_policy"
    assert f.site_for_url("https://dangshi.people.com.cn/GB/index.html")[0] == "dangshi_people", \
        "人民网家族几个子域不能互相认错，编码档不一样"


def test_www_prefixed_url_matches_the_www_prefixed_profile():
    f = _fetcher()
    assert f.site_for_url("http://www.dangjian.cn/ds/2026-03-01/detail.html")[0] == "dangjian_cn"
    assert f.site_for_url("https://12371.cn/2024-05-24/ARTI1.shtml")[0] == "onethreesevenone"
    sid, site = f.site_for_url("https://news.12371.cn/dzybmbdj/zzb/gzdt/")
    assert sid == "onethreesevenone", f"多级子域也要认出来：{sid!r}"
    assert site.get("force_scheme") is None, "认到的必须是 12371 档案，不能串到降级开关"


def test_hostless_or_unknown_urls_get_an_empty_profile():
    f = _fetcher()
    assert f.site_for_url("detail_202603017838303.html") == ("", {}), \
        "相对路径没有 host，只能给空档案"
    assert f.site_for_url("") == ("", {})
    assert f.site_for_url("https://unlisted.example.org/a.html") == ("", {})
    assert f.site_for_url("https://www.xuexi.cn/2024-05-24/ARTI1.shtml") == ("", {}), \
        "没登记的站点绝不能蹭到相似档案"


def test_real_sites_json_resolves_search_12371():
    """自建档案之外，真实 config/sites.json 也必须命中（改 host 字段时这条会红）。"""
    sid, site = net.Fetcher(config=load_config(), force_transport="urllib") \
        .site_for_url("https://search.12371.cn/search.php?t=merge")
    assert sid == "onethreesevenone"
    assert "/error.html" in site["block_detect"]["redirect_bad_suffixes"], \
        "真实档案里 error.html 后缀必须还在，这是 12371 唯一的拦截信号"
    assert net.Fetcher(config=load_config()).site_for_url(
        "http://www.dangjian.cn/js/50755/x.js")[0] == "dangjian_cn"


# ------------------------------------------------------------------ 4. 封禁识别

def test_blocked_reports_the_error_html_redirect_even_with_uppercase_url():
    f = _fetcher()
    hit = f._blocked(_resp(url="https://WWW.12371.cn/2024/05/ERROR.HTML"),
                     SITES["onethreesevenone"])
    assert "error.html" in hit and "拦截页" in hit, f"final_url 大小写混排也要认出来：{hit!r}"
    assert f._blocked(_resp(url="https://a.gov.cn/x/notfound.html"), {}) != "", \
        "没配 block_detect 时默认后缀表（含 /notfound.html）要照旧生效"


def test_blocked_reports_the_statuses_sites_use_for_walls():
    f = _fetcher()
    for status in (403, 429, 503):
        reason = f._blocked(_resp(body="denied", status=status), {})
        assert reason == f"HTTP {status}", f"{status} 是最直白的封禁，实际判定 {reason!r}"
    r404 = f._blocked(_resp(body="您访问的页面已过期", status=404), {})
    assert "404" in r404 and "页面已过期" in r404, f"404 必须算拦截（dangjian.cn 靠它抖）：{r404!r}"


def test_blocked_reads_only_the_first_1200_chars_for_markers():
    """正文里出现人机验证四个字不等于被拦：只看前 1200 字。"""
    f = _fetcher()
    inside = "党" * 1196 + "人机验证" + "党" * 40
    outside = "党" * 1300 + "访问过于频繁：详见文末说明"
    near = f._blocked(_resp(body=inside), {})
    assert "人机验证" in near and "拦截特征" in near, f"1200 字内的特征必须抓到：{near!r}"
    assert f._blocked(_resp(body=outside), {}) == "", \
        "特征掉在 1200 字之后（正文引用/附录）不该误判成拦截"


def test_blocked_uses_min_bytes_valid_for_short_pages():
    f = _fetcher()
    thin = "欢迎浏览 党员教育 栏目索引 " * 300
    reason = f._blocked(_resp(body=thin), SITES["onethreesevenone"])
    assert "判定为拦截" in reason, f"几 KB 的壳页正是 12371 的拦截页形状：{reason!r}"
    assert str(len(thin.encode("utf-8"))) in reason and "20000B" in reason, \
        f"原因要带上真实字节数和阈值：{reason!r}"
    assert f._blocked(_resp(body="党纪学习教育 " * 4000), SITES["onethreesevenone"]) == "", \
        "超过阈值的正常文章不能被字节数闸门拦掉"


def test_blocked_custom_suffix_list_replaces_the_defaults():
    """档案给了 redirect_bad_suffixes 就不再套默认表：拦截页另有名字的站点靠这个。"""
    f = _fetcher()
    site = {"block_detect": {"redirect_bad_suffixes": ["/deny.html"]}}
    assert f._blocked(_resp(url="https://x.cn/a/error.html", body="正常正文"), site) == "", \
        "默认后缀不该被硬塞给自定义档案"
    assert "/deny.html" in f._blocked(_resp(url="https://x.cn/a/deny.html", body="正常正文"), site)


def test_blocked_passes_a_plain_page_and_a_500_with_clean_body():
    f = _fetcher()
    assert f._blocked(_resp(url="https://x.cn/a.html", body=CN_TEXT * 50), {}) == "", \
        "正常页必须返回空串，get() 靠空串放行"
    assert f._blocked(_resp(body="内部错误堆栈", status=500), {}) == "", \
        "现状：500 不在名单里，只能靠正文特征/字节数兜（补名单时这条会提醒）"


# ------------------------------------------------------------------ 5. 重试与退避

def test_blocked_profile_gets_three_attempts_and_3_6_backoff(monkeypatch):
    clk = _clock(monkeypatch)
    f, tp = _stub_transport(monkeypatch, _resp(url="https://www.12371.cn/error.html", body="拦"))
    with pytest.raises(net.FetchError):
        f.get("https://www.12371.cn/2024-05-24/ARTI1.shtml", site=FAST_BLOCK_SITE)
    assert tp.attempts == 3, f"带 block_detect 的档案默认必须打满三次：{tp.attempts}"
    assert clk.sleeps == [3.0, 6.0], f"退避必须是 3 然后 6，且最后一次不睡：{clk.sleeps}"


def test_transport_error_does_not_sleep_after_the_last_attempt(monkeypatch):
    """刚修的坑：最后一次失败还去 sleep，等于白等 30 秒再抛同样的错。"""
    clk = _clock(monkeypatch)
    f, tp = _stub_transport(monkeypatch, net.FetchError("连接被重置(第一次)"),
                            net.FetchError("连接被重置(第二次)"), net.FetchError("读超时(第三次)"))
    with pytest.raises(net.FetchError) as ei:
        f.get("https://www.12371.cn/a.shtml", site=FAST_BLOCK_SITE)
    assert tp.attempts == 3 and clk.sleeps == [3.0, 6.0], \
        f"三次尝试只该睡两次：{tp.attempts}, {clk.sleeps}"
    assert "读超时(第三次)" in str(ei.value), f"要带出最后一次原因：{ei.value}"
    assert "第一次" not in str(ei.value), f"不许把过期的首次原因当结论：{ei.value}"
    assert "https://www.12371.cn/a.shtml" in str(ei.value), "失败消息必须带 URL"


def test_backoff_doubles_and_caps_at_thirty_seconds(monkeypatch):
    clk = _clock(monkeypatch)
    f, tp = _stub_transport(monkeypatch, net.FetchError("一直炸"))
    with pytest.raises(net.FetchError):
        f.get("https://www.12371.cn/a.shtml", site=FAST_BLOCK_SITE, retries=6)
    assert tp.attempts == 7, f"retries=6 应该总共试 7 次：{tp.attempts}"
    assert clk.sleeps == [3.0, 6.0, 12.0, 24.0, 30, 30], f"退避要翻倍并封顶 30s：{clk.sleeps}"


def test_retries_zero_tries_once_and_never_sleeps(monkeypatch):
    """图片、回访这类试一下就罢的调用：不许偷偷变成三次，也不许睡。"""
    clk = _clock(monkeypatch)
    f, tp = _stub_transport(monkeypatch, _resp(url="https://www.12371.cn/error.html", body="拦"))
    with pytest.raises(net.FetchError):
        f.get("https://www.12371.cn/a.shtml", site=FAST_BLOCK_SITE, retries=0)
    assert tp.attempts == 1 and clk.sleeps == [], \
        f"retries=0 就是一次尝试零次睡觉：{tp.attempts}, {clk.sleeps}"


def test_http_404_counts_as_blocked_and_exhausts_the_budget(monkeypatch):
    """dangjian.cn 在 200 与 404 之间抖，404 必须走重试而不是当成功返回。"""
    clk = _clock(monkeypatch)
    f, tp = _stub_transport(monkeypatch, _resp(body="您访问的页面已过期", status=404))
    with pytest.raises(net.FetchError) as ei:
        f.get("http://www.dangjian.cn/ds/detail.html", site=FAST_BLOCK_SITE)
    assert tp.attempts == 3 and clk.sleeps == [3.0, 6.0], \
        f"404 也得打满三次：{tp.attempts}, {clk.sleeps}"
    assert "404" in str(ei.value)
    f2, tp2 = _stub_transport(monkeypatch, _resp(body="not found", status=404))
    with pytest.raises(net.FetchError):
        f2.get("https://www.gov.cn/x.html", site={})
    assert tp2.attempts == 2, "没有 block_detect 的档案是 1+1 两次，不是三次"


def test_get_returns_the_first_clean_page_without_sleeping(monkeypatch):
    clk = _clock(monkeypatch)
    good = _resp(body=CN_TEXT * 2000)
    f, tp = _stub_transport(monkeypatch,
                            _resp(url="https://www.12371.cn/error.html", body="拦"), good)
    assert f.get("https://www.12371.cn/a.shtml", site=FAST_BLOCK_SITE) is good, \
        "第二次放行后必须把那个 Response 原样交出去"
    assert tp.attempts == 2 and clk.sleeps == [3.0], f"放行之后不该再退避：{clk.sleeps}"


# ------------------------------------------------------------------ 6. 按 host 限速

def test_wait_paces_the_same_host_and_lets_a_fresh_host_through(monkeypatch):
    clk = _clock(monkeypatch, advance=False)   # 冻结时钟：睡完时间不前进
    f = _fetcher()
    site = {"pace_seconds": 3.5}
    f._wait("https://www.12371.cn/a.shtml", site)
    assert clk.sleeps == [], "同一 host 的第一次不该等"
    assert f._pace["www.12371.cn"] == clk.now, "打过之后必须记下时间戳，否则下次不会等"
    f._wait("https://www.12371.cn/b.shtml", site)
    assert len(clk.sleeps) == 1 and clk.sleeps[0] == pytest.approx(3.5), \
        f"同 host 连打第二次必须睡满档案里的 pace：{clk.sleeps}"
    clk.now += 4.0
    f._wait("https://www.12371.cn/c.shtml", site)
    assert len(clk.sleeps) == 1, f"间隔已超过 pace 就不该再补睡：{clk.sleeps}"
    f._wait("https://www.ccdi.gov.cn/yaowenn/", {"pace_seconds": 1.0})
    assert len(clk.sleeps) == 1, "限速按 host 分桶，别的站不该被连坐"


def test_wait_falls_back_to_the_default_pace_for_unlisted_sites(monkeypatch):
    clk = _clock(monkeypatch, advance=False)
    f = _fetcher()
    f._wait("https://whatever.example.org/a.html", {})
    f._wait("https://whatever.example.org/b.html", {})
    assert clk.sleeps and clk.sleeps[0] == pytest.approx(0.3), \
        f"没配 pace_seconds 时默认 0.3s：{clk.sleeps}"


# ------------------------------------------------------------------ 7. scheme 降级

def test_scheme_fix_only_downgrades_profiles_that_ask_for_http():
    fix = net.Fetcher._scheme_fix
    assert fix("https://www.dangjian.cn/a.html", SITES["dangjian_cn"]) == \
        "http://www.dangjian.cn/a.html", "dangjian.cn 的 HTTPS 证书 hostname 不匹配，必须降级"
    assert fix("https://www.12371.cn/a.shtml", SITES["onethreesevenone"]) == \
        "https://www.12371.cn/a.shtml", "档案没 force_scheme 时一个字符都不许动"
    assert fix("http://www.dangjian.cn/a.html", SITES["dangjian_cn"]) == \
        "http://www.dangjian.cn/a.html", "只有 https 到 http 的单向降级，不能反向抬"
    assert fix("https://x.cn/", {"force_scheme": "https"}) == "https://x.cn/", \
        "force_scheme 只认 http，写成别的值不能把 URL 改坏"


def test_get_downgrades_the_scheme_before_the_transport_runs(monkeypatch):
    f, tp = _stub_transport(monkeypatch, _resp(body=CN_TEXT * 2000))
    f.get("https://www.dangjian.cn/ds/detail.html", site=SITES["dangjian_cn"])
    assert tp.calls[0]["url"] == "http://www.dangjian.cn/ds/detail.html", \
        f"降级必须在 get 入口就生效，否则 transport 又撞上坏证书：{tp.calls[0]['url']}"


# ------------------------------------------------------------------ 8. 编码嗅探

def test_sniff_encoding_prefers_meta_over_header_and_profile():
    f = _fetcher()
    html = '<html><head><meta charset=gb2312><title>党纪</title></head>'
    resp = net.Response(ART_URL, 200, {"content-type": "text/html; charset=utf-8"},
                        html.encode("utf-8"), "utf-8")
    got = net.sniff_encoding(resp, {"encoding": "utf-8"})
    assert got == "gbk", ("meta 要压过响应头和档案，gb2312 还得经别名表归一成 gbk", got)
    later = ('<html><head><meta http-equiv=Content-Type content=text/html; charset=utf-8>'
             '<meta charset=gb2312>')
    late = net.Response(ART_URL, 200, {"content-type": "text/html; charset=utf-8"},
                        later.encode("utf-8"), "utf-8")
    back = net.sniff_encoding(late, {"encoding": "gbk"})
    assert back == "utf-8", (
        "现状：只认第一个带 charset 的 meta，head 里的 http-equiv 会先把它盖掉", back)
    assert f._encoding_hint(ART_URL, {"encoding": "GB2312"}) == "gbk"


def test_sniff_encoding_uses_the_header_when_there_is_no_meta():
    resp = net.Response(ART_URL, 200, {"content-type": "text/html; charset=ISO-8859-1"},
                        b"<html><body>x</body></html>", "gbk")
    assert net.sniff_encoding(resp, {"encoding": "gbk"}) == "utf-8", \
        "响应头猜 ISO-8859-1 时必须归一到 utf-8，不能拿 latin1 当正文编码"
    resp2 = net.Response(ART_URL, 200, {"Content-Type": "text/html; charset=gbk"},
                         b"<p>x</p>", "utf-8")
    assert net.sniff_encoding(resp2, {}) == "gbk", "requests 路径的大写头名也要认"
    resp3 = net.Response(ART_URL, 200, {}, b"<p>x</p>", "utf-8")
    assert net.sniff_encoding(resp3, {"encoding": "big5"}) == "big5", "两头都没有才轮到档案"
    assert net.sniff_encoding(resp3, {}) == "utf-8", "档案也没有时默认 utf-8"


def test_sniff_encoding_reads_the_xml_declaration():
    resp = net.Response("https://www.gov.cn/feed.xml", 200, {},
                        b'<?xml version="1.0" encoding="gb2312"?><rss></rss>', "utf-8")
    assert net.sniff_encoding(resp, {}) == "gbk", "XML 声明也是编码来源，feed 走这条"


def test_sniff_encoding_ignores_a_meta_tag_past_the_first_2000_bytes():
    """如实记下现状：嗅探只看前 2000 字节，长 head 的页面会退回档案编码。"""
    late = b"<p>" + b"a" * 2100 + b"</p><meta charset=" + b'"gb2312">'
    assert net.sniff_encoding(net.Response(ART_URL, 200, {}, late, "utf-8"),
                              {"encoding": "utf-8"}) == "utf-8", \
        "meta 掉出嗅探窗口时不能假装认出来了"


def test_fetch_html_relabels_the_response_with_the_sniffed_charset():
    """抓取层解出 meta 后必须改写 resp.encoding，否则下游仍按档案编码读。"""
    html = '<html><head><meta charset="gbk"></head><body>' + CN_TEXT + "</body></html>"
    f = _fetcher(sites={"demo": {"host": "www.qstheory.cn", "encoding": "utf-8"}})
    f._raw_get = _Transport(_resp(url="https://www.qstheory.cn/a.htm", body=html,
                                  headers={"content-type": "text/html"}))
    resp = f.fetch_html("https://www.qstheory.cn/a.htm", site_id="demo")
    assert resp.encoding == "gbk", f"fetch_html 要把嗅探结果写回响应：{resp.encoding}"
    assert CN_TEXT in resp.text(), "换编码之后正文必须仍然读得出来"


# ------------------------------------------------------------------ 9. 参数模板

def test_build_params_drops_placeholders_that_were_not_filled():
    """没给值的可选参数整条丢掉：把 {limit} 原样发出去，站方回的是错误页。"""
    got = net.build_params({"t": "zhengcelibrary_gw", "q": "{query}", "p": "{page}",
                            "n": "{limit}"}, {"query": "党纪学习教育", "page": 1})
    assert got == {"t": "zhengcelibrary_gw", "q": "党纪学习教育", "p": "1"}, \
        f"缺 limit 时 n 必须整条消失：{got}"
    assert "{limit}" not in json.dumps(got, ensure_ascii=False)
    assert net.build_params({"url": "http://www.dangjian.cn/js/{filename}?p={page}"},
                            {"filename": "a.js"}) == {}, "只填了一半的模板也不能发出去"
    assert net.build_params(None, {}) == {} and net.build_json({"a": "{x}"}, {}) == {}


def test_build_params_keeps_non_string_values_untouched():
    got = net.build_params({"pageSize": 20, "flags": {"a": 1}, "q": "{query}"}, {"query": "纪律"})
    assert got["pageSize"] == 20 and got["flags"] == {"a": 1}, \
        f"数字与字典原样保留，不能被字符串化：{got}"
    assert got["q"] == "纪律"
    assert net.build_params({"a": "{n}"}, {"n": 0})["a"] == "0", "0 也要填得进去，不能当缺值丢掉"


def test_to_query_percent_encodes_chinese_as_utf8():
    q = net.to_query({"q": "党纪学习教育", "n": 10})
    assert "党纪" not in q, f"中文必须被百分号编码：{q}"
    assert urllib.parse.unquote(q, encoding="utf-8") == "q=党纪学习教育&n=10"
    assert "q=%E5%85%9A" in q, f"必须是 UTF-8 百分号编码而不是 GBK：{q}"


# ------------------------------------------------------------------ 10. 二进制下载

def test_download_bytes_refuses_an_oversized_file_and_says_the_size(monkeypatch):
    f, tp = _stub_transport(monkeypatch, _resp(body="图" * 4000))
    with pytest.raises(net.FetchError) as ei:
        net.download_bytes(f, "https://www.12371.cn/p.jpg", max_bytes=1024)
    assert "文件过大" in str(ei.value) and str(4000 * 3) in str(ei.value), \
        f"要把真实大小报出来：{ei.value}"
    assert tp.attempts == 1, "download_bytes 必须是 retries=0，一张坏图不能拖 9 秒"
    raw, _ = net.download_bytes(f, "https://www.12371.cn/p.jpg", max_bytes=6 * 1024 * 1024)
    assert len(raw) == 4000 * 3, "没超限时得原样返回字节"


def test_download_bytes_returns_body_and_content_type(monkeypatch):
    jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"\x00" * 64
    f, _ = _stub_transport(monkeypatch, _resp(body=jpeg, url="https://www.12371.cn/p.jpg",
                                              headers={"content-type": "image/jpeg"}))
    raw, ctype = net.download_bytes(f, "https://www.12371.cn/p.jpg")
    assert raw == jpeg and ctype == "image/jpeg", f"小写头时正常取到 ctype：{ctype}"
    f2, _ = _stub_transport(monkeypatch, _resp(body=jpeg, url="https://www.12371.cn/p.jpg"))
    assert net.download_bytes(f2, "https://www.12371.cn/p.jpg")[1] == "application/octet-stream", \
        "彻底没有 content-type 时才回落 octet-stream"


def test_requests_headers_are_lowercased_so_images_keep_their_content_type(monkeypatch):
    """requests 带过来的 Content-Type 是大写，而 download_bytes 按小写查。

    这行大小写一漏，配图全部判成 application/octet-stream，素材里就只剩一句
    "不是图片(application/octet-stream)"，课件一张图都插不上。
    """
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    fake = _RequestsResp(content=png, url="https://www.dangjian.cn/p.png",
                         headers={"Content-Type": "image/png", "Content-Length": "72"})
    f = _fetcher(transport="requests")
    f._raw_get = lambda *a, **kw: f._wrap_requests(fake, a[0], {}, None)
    raw, ctype = net.download_bytes(f, "https://www.dangjian.cn/p.png")
    assert ctype == "image/png", f"包装层必须把头名转小写，否则 ctype 丢掉：{ctype}"
    assert raw == png
    wrapped = f._raw_get("https://www.dangjian.cn/p.png", None, {}, None, None)
    assert set(wrapped.headers) == {"content-type", "content-length"}, \
        f"头名一律小写才能和 urllib 那条路对齐：{sorted(wrapped.headers)}"
    assert wrapped.status == 200 and wrapped.url == fake.url, "包装层不能丢状态和最终地址"


# ------------------------------------------------------------------ 11. 可达性

@pytest.mark.parametrize("boom", [RuntimeError("栏目页炸了"), ValueError("bad"),
                                  net.FetchError("被封"), socket.timeout("超时"),
                                  AssertionError("守卫误伤")])
def test_is_reachable_returns_false_instead_of_raising(monkeypatch, boom):
    """回访视频链接时任何异常都只能得到 False：一个坏链接不能掀掉整轮采集。"""
    def _boom(self, *a, **kw):
        raise boom
    monkeypatch.setattr(net.Fetcher, "_raw_get", _boom)
    assert net.is_reachable("https://www.12371.cn/2026-09-25/VIDE1790319624153700.shtml") is False, \
        f"{type(boom).__name__} 必须被吞掉并给出 False"


def test_is_reachable_reports_true_for_a_live_page(monkeypatch):
    """只吞异常还不够，还得真能给出 True，否则回访永远是链接死了。"""
    def _ok(self, url, referer, site, timeout, extra):
        return _resp(url=url, body=CN_TEXT * 200)
    monkeypatch.setattr(net.Fetcher, "_raw_get", _ok)
    assert net.is_reachable(ART_URL) is True


def test_is_reachable_swallows_the_offline_guard(monkeypatch):
    monkeypatch.setattr(net, "HAS_REQUESTS", False)
    assert net.is_reachable("https://www.12371.cn/2026-09-25/VIDE1790319624153700.shtml") is False, \
        "真联网会被 conftest 守卫打成 AssertionError，is_reachable 必须咽下去返回 False"


# ------------------------------------------------------------------ 12. urllib 分支

def test_urllib_wraps_a_404_page_into_a_response_so_the_detector_can_read_it():
    """站方的过期页就是 404+正文：这里若直接抛，_blocked 连看都看不到。"""
    err = urllib.error.HTTPError("http://www.dangjian.cn/ds/gone.html", 404, "Not Found",
                                 {"Content-Type": "text/html"},
                                 io.BytesIO("您访问的页面已过期".encode("utf-8")))
    f = _fetcher()
    f._session = lambda host: _Opener(err)
    got = f._raw_get("http://www.dangjian.cn/ds/gone.html", None, {}, 5, None)
    assert isinstance(got, net.Response) and got.status == 404, "HTTPError 要包成 Response"
    assert got.text() == "您访问的页面已过期", "404 页的正文要留着，_blocked 靠它认特征"
    assert got.headers == {"content-type": "text/html"}, f"urllib 路径也要小写头：{got.headers}"
    assert "404" in f._blocked(got, SITES["dangjian_cn"]), "404 必须能被 _blocked 判成拦截"
    with pytest.raises(net.FetchError):
        f.get("http://www.dangjian.cn/ds/gone.html", site=SITES["dangjian_cn"], retries=0)


def test_urllib_keeps_the_final_url_after_a_redirect_so_error_html_shows_up():
    f = _fetcher()
    op = _Opener(_HttpResp(body="<html>error</html>", url="https://www.12371.cn/error.html"))
    f._session = lambda host: op
    got = f._raw_get(ART_URL, "https://search.12371.cn/", SITES["onethreesevenone"], 7, None)
    assert got.url == "https://www.12371.cn/error.html", "geturl 的最终地址必须带回去"
    assert "error.html" in f._blocked(got, SITES["onethreesevenone"]), \
        "200 但被跳到 error.html，正是 12371 的拦截形状"
    sent = _sent_headers(op.requests[0]["req"])
    assert sent["referer"] == "https://search.12371.cn/", (
        "12371 降封靠正确 Referer，不能把它丢掉")
    assert sent["user-agent"] == net.DEFAULT_UA, "UA 必须发出去，空 UA 秒被封"
    assert op.requests[0]["timeout"] == 7, "调用点给的超时要传下去"


def test_urllib_decompresses_a_gzipped_body():
    """档案声明 Accept-Encoding: gzip，不解压就把 gzip 字节当 HTML 解析。"""
    payload = CN_TEXT.encode("utf-8")
    f = _fetcher()
    f._session = lambda host: _Opener(_HttpResp(
        body=gzip.compress(payload), headers={"Content-Type": "text/html",
                                              "Content-Encoding": "gzip"}))
    got = f._raw_get(ART_URL, None, {}, 5, None)
    assert got.raw == payload, "gzip 响应体必须解压后再交给下游"
    assert got.text() == CN_TEXT
    assert got.headers["content-encoding"] == "gzip", "解压了也保留原头，便于查站点"


@pytest.mark.parametrize("exc, needle", [
    (urllib.error.URLError("Name or service not known"), "URLError"),
    (socket.timeout("timed out"), "timed out"),
    (ConnectionResetError(10054, "远程主机强迫关闭了一个现有的连接"), "10054"),
])
def test_urllib_transport_failures_surface_as_fetcherror(exc, needle):
    """转成 FetchError 才谈得上重试：裸 OSError 会把整轮采集带崩。"""
    f = _fetcher()
    f._session = lambda host: _Opener(exc)
    with pytest.raises(net.FetchError) as ei:
        f._raw_get("https://www.12371.cn/a.shtml", None, {}, 5, None)
    assert needle in str(ei.value), f"要带上原始原因：{ei.value}"


def test_decompress_returns_unreadable_payloads_unchanged():
    """伪装成 gzip 的响应很多，解不开就原样给回去，不能抛。"""
    assert net._decompress(b"definitely not gzip", "gzip") == b"definitely not gzip"
    assert net._decompress(b"nonsense", "deflate") == b"nonsense"
    assert net._decompress(b"", "") == b"" and net._decompress(b"x", None) == b"x"
    assert net._decompress(gzip.compress(b"ok"), "GZIP") == b"ok", "头里的大写 GZIP 也要认"
    assert net._decompress(zlib.compress(b"ok"), "Deflate") == b"ok"


# ------------------------------------------------------------------ 13. transport 选择

def test_transport_falls_back_to_urllib_when_requests_is_missing(monkeypatch):
    monkeypatch.setattr(net, "HAS_REQUESTS", False)
    plain = net.Fetcher(config={"sites": SITES})   # 不给 force_transport，看默认选择
    assert plain.transport == "urllib", "requests 没装时默认就该走 urllib"
    assert _fetcher(transport="requests").transport == "urllib", (
        "requests 没装还硬走 requests，第一条采集就会 ImportError 崩掉")
    monkeypatch.setattr(net, "HAS_REQUESTS", True)
    chosen = net.Fetcher(config={"sites": SITES}).transport
    assert chosen == "requests", (
        "装了就走 requests，复用 cookie 是 12371 的降封手段", chosen)
    assert _fetcher(transport="urllib").transport == "urllib", "force_transport 要能压住默认选择"


def test_post_json_sends_unescaped_utf8_json_through_the_urllib_path():
    f = _fetcher()
    op = _Opener(_HttpResp(body=b'{"code":0,"data":[]}'))
    f._session = lambda host: op
    got = f.post_json("https://search.qstheory.cn/api/search", {"keyword": "党纪学习教育"},
                      referer="https://www.qstheory.cn/")
    sent = op.requests[0]
    assert sent["method"] == "POST", "带 body 就必须是 POST"
    assert sent["data"] == json.dumps({"keyword": "党纪学习教育"},
                                      ensure_ascii=False).encode("utf-8"), \
        "关键词要原样 UTF-8 送出，转成 u 转义序列求是网会零命中"
    hdr = _sent_headers(sent["req"])
    assert hdr["content-type"] == "application/json;charset=UTF-8"
    assert hdr["referer"] == "https://www.qstheory.cn/"
    assert got.json() == {"code": 0, "data": []}


# ------------------------------------------------------------------ 守卫本身

def test_offline_guard_is_still_armed_for_every_transport_path():
    """conftest 的 session 级守卫必须还生效：真联网在这里当场 AssertionError。

    抓取层所有用例都靠打桩，桩一旦漏接（比如哪天 _raw_get 改了签名），表现就是这条
    红，而不是整套测试在断网机器上莫名全崩、看起来像站点挂了。
    """
    with pytest.raises(AssertionError) as ei:
        socket.create_connection(("www.12371.cn", 443))
    assert "联网" in str(ei.value), f"守卫消息要能指出是联网被拦：{ei.value}"
    with pytest.raises(AssertionError):
        socket.getaddrinfo("www.12371.cn", 80)
    with pytest.raises(AssertionError):
        socket.socket().connect(("1.1.1.1", 80))
    with pytest.raises(AssertionError):
        _fetcher(timeout=1).get(ART_URL, site=SITES["onethreesevenone"], retries=0)
