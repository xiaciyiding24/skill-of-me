# -*- coding: utf-8 -*-
"""三个源适配器（HtmlSource / ApiSearchSource / JsFeedSource）与 sources/base.py
的模块级 helper。

这里补的是"抓取层"的空洞：test_parse_dom.py 只测了 dom.py 的解析函数，而适配器
的每一条分支都是事故现场——

1. 编码：人民网家族内部 UTF-8 / GB2312 都不统一（党史频道 dangshi 就是 GB2312），
   响应头还常常不带 charset。BaseSource._get 必须按 **meta > 响应头 > 档案 encoding**
   嗅探，否则整页乱码直接进课件。
2. 栏目：栏目名写错要当场报错并列出可选栏目；站点没配栏目（学习强国那种被实测
   判死的 SPA）只能返回空，不能崩。
3. 列表：栏目页里混着"报刊导航/标签说明"（_NAV_TITLE）和 /bqsm/ 这种长得完全像
   文章的功能页（_INFRA_PATH），漏滤一条就浪费一次抓取并产出 0 字素材。
4. 正文四分支：news / photo / thin / 未命中正文选择器。抓不到正文必须如实标记，
   绝不"润色"成正文样子。
5. 检索：list_paths 要能逐级回落（gov.cn 的 catMap 分层）；含 % 的模板不能被
   str % 格式化搞崩（本包走 build_params 的 {占位}，未填值的键整条丢弃）；
   没有 url 的行必须丢；limit 必须熔断。
6. JS 数据源（党建网）：guide 三种空态都不能抛；单个 feed 文件挂了不能连累其它；
   详情页抖动就退化成元数据条目。

零网络：桩只打在构造参数 fetcher 上（三个适配器都支持注入），不动全局对象；
落盘全部走 conftest 的临时目录（本文件不写任何文件）。HTML 样张直接写在下面
的三引号字符串里——技能包只收两级目录，样张数量也被既有用例锁死为 2 个，
所以不新建 tests/fixture_*.html。
"""
import json
import urllib.parse

import pytest

from core import dom, net
from core.models import is_thin
from core.util import load_config, today_cn
from sources.base import (ApiSearchSource, BaseSource, HtmlSource, JsFeedSource,
                          _future_date, _looks_like_article, _meta_origin,
                          _reg_domain, _same_host)

CPC_HOME = "https://cpc.people.com.cn/GB/index.html"
ARTICLE_URL = "https://cpc.people.com.cn/n1/2024/0520/c40764-40240101.html"
NO_DATE_URL = "https://cpc.people.com.cn/GB/26436/list.html"

CN_ARTICLE = "党纪学习教育是加强党的纪律建设、推动全面从严治党向纵深发展的重要举措。"


# ------------------------------------------------------------------ 测试替身

class _Page:
    """本地样张：把字符串按指定编码编成真字节，接口对齐 core.net.Response。

    transport_encoding 用来还原"传输层猜错编码"的真实事故现场——真 Fetcher 会把
    档案 encoding 作为初值交给 Response，嗅探是 BaseSource._get 之后才做的，
    桩必须把这个台阶留出来，否则嗅探分支永远测不到。
    """

    def __init__(self, body, charset="utf-8", headers=None, transport_encoding=None,
                 status=200, final_url=None):
        self.body = body
        self.charset = charset
        self.headers = dict(headers or {})
        self.transport_encoding = transport_encoding
        self.status = status
        self.final_url = final_url

    def respond(self, url, site):
        raw = self.body.encode(self.charset) if isinstance(self.body, str) else self.body
        enc = self.transport_encoding
        if enc is None:
            enc = net._norm_charset((site or {}).get("encoding") or "utf-8")
        return net.Response(self.final_url or url, self.status, self.headers, raw, enc)


def json_page(obj, **kw):
    return _Page(json.dumps(obj, ensure_ascii=False), **kw)


class _Fetcher:
    """桩 fetcher 实例：对齐 net.Fetcher.get / post_json 的签名，逐字段记账。"""

    def __init__(self, pages=None, fail=()):
        self.pages = dict(pages or {})
        self.fail = list(fail)
        self.calls = []

    # -- 记账查询 --
    @property
    def urls(self):
        return [c["url"] for c in self.calls]

    def only(self, method=None):
        got = [c for c in self.calls if method is None or c["method"] == method]
        assert len(got) == 1, f"期望恰好一次 {method or ''} 调用，实际 {len(got)} 次：{self.urls}"
        return got[0]

    # -- net.Fetcher 接口 --
    def get(self, url, referer=None, site=None, timeout=None, retries=None, headers=None):
        self.calls.append({"method": "GET", "url": url, "referer": referer, "site": site,
                           "timeout": timeout, "retries": retries, "headers": headers,
                           "payload": None})
        return self._respond(url, site)

    def post_json(self, url, payload, referer=None, site=None, timeout=None, headers=None):
        self.calls.append({"method": "POST", "url": url, "referer": referer, "site": site,
                           "timeout": timeout, "headers": headers, "payload": payload})
        return self._respond(url, site)

    def _respond(self, url, site):
        for frag in self.fail:
            if frag in (url or ""):
                raise net.FetchError(f"模拟站点抖动：{frag}")
        page = self.pages.get(url)
        if page is None:
            # 检索接口会把参数拼在 query 上，样张只按接口地址登记
            page = self.pages.get((url or "").split("?", 1)[0])
        if page is None:
            raise AssertionError(f"用例没为 {url!r} 准备本地样张（测试不许联网）")
        return page.respond(url, site)


def _src(cls, site_cfg, pages, fail=(), site_id="demo"):
    cfg = {"sites": {site_id: site_cfg}}
    return cls(fetcher=_Fetcher(pages, fail), site_id=site_id, config=cfg)


# ------------------------------------------------------------------ 站点档案
# 形状取自 config/sites.json 的真实条目（字段名一个都没改），但不引用真配置，
# 免得以后新增站点动到这些用例。

PEOPLE_CFG = {"name": "中国共产党新闻网（人民网党建）", "host": "cpc.people.com.cn",
              "tier": "primary", "encoding": "utf-8", "charset_source": "meta",
              "body_selectors": ["#rm_txt_zw", ".rm_txt_con"],
              "title_selectors": ["h1", ".text_title h1", "#rm_txt_bt"],
              "channels": [{"id": "index", "url": CPC_HOME},
                           {"id": "thinking", "url": "https://cpc.people.com.cn/GB/67481/431391/index.html"}],
              "link_pattern": r"/n1/\d{4}/\d{4}/", "pace_seconds": 0.4}

CCDI_CFG = {"name": "中央纪委国家监委网站", "host": "www.ccdi.gov.cn", "tier": "secondary",
            "encoding": "utf-8", "charset_source": "header",
            "body_selectors": [".content", ".Article_61 .content", "#zoom"],
            "title_selectors": ["#NewsArticleTitle", "h1"],
            "channels": [{"id": "yaowenn", "url": "https://www.ccdi.gov.cn/yaowenn/"},
                         {"id": "zchk", "url": "https://www.ccdi.gov.cn/zchk/"},
                         {"id": "broken", "url": "https://www.ccdi.gov.cn/fenlei/broken/"}],
            "link_pattern": r"/\d{6}/t\d{8}_\d+\.html", "pace_seconds": 1.0}

GOVCN_CFG = {"name": "中国政府网政策文件库", "host": "www.gov.cn", "kind": "search_api",
             "encoding": "utf-8", "search": {
                 "endpoint": "https://sousuo.www.gov.cn/search-gov/data", "method": "GET",
                 "referer": "https://www.gov.cn/",
                 "params": {"t": "zhengcelibrary_gw", "q": "{query}", "timetype": "timeqb",
                            "p": "{page}", "n": "{limit}"},
                 "list_paths": ["searchVO.listVO", "searchVO.catMap.gongwen.listVO",
                                "searchVO.catMap.bumenfile.listVO"],
                 "fields": {"url": "url", "title": "title", "date": "pubtimeStr",
                            "origin": "puborg", "summary": "summary", "doc_no": "pcode",
                            "category": "childtype", "doc_type": "wjlx"}},
             "body_selectors": ["#UCAP-CONTENT"], "title_selectors": ["h1", ".pages_title"],
             "channels": [], "search_first": True}

QS_CFG = {"name": "求是网", "host": "www.qstheory.cn", "kind": "search_api", "encoding": "utf-8",
          "search": {
              "endpoint": "https://search.qstheory.cn/api/search", "method": "POST",
              "referer": "https://www.qstheory.cn/",
              "json": {"keyword": "{query}", "searchField": "title", "timeRange": "custom",
                       "customStartTime": "{start}", "customEndTime": "{end}",
                       "pageNum": "{page}", "pageSize": "{limit}",
                       "matchRatio": "100% 精确匹配", "traceId": "{unbound_var}"},
              "list_path": "data.list", "total_path": "data.total",
              "fields": {"url": "origin_url", "title": "title", "date": "release_date",
                         "origin": "origin", "summary": "description"}},
          "body_selectors": ["#detailContent", ".text"], "title_selectors": ["h1", "#docTitle"],
          "channels": [{"id": "homepage", "url": "https://www.qstheory.cn/"}],
          "link_pattern": r"/qshyjx/\d{4}-\d{2}/\d{2}/c_\d+\.htm"}

ONE_CFG = {"name": "共产党员网", "host": "www.12371.cn", "kind": "search_api", "encoding": "utf-8",
           "search": {"endpoint": "https://search.12371.cn/search.php", "method": "GET",
                      "referer": "https://search.12371.cn/",
                      "params": {"t": "merge", "client": "0", "q": "{query}",
                                 "p": "{page}", "n": "{limit}"},
                      "kind_html": True},
           "body_selectors": ["#font_area", ".con"], "title_selectors": ["h1"],
           "channels": [{"id": "dnfg", "url": "https://www.12371.cn/special/dnfg/"}],
           "link_pattern": r"/\d{4}[/-]\d{2}[/-]\d{2}/(?:ARTI|VIDE)\d+\.shtml",
           "block_detect": {"min_bytes_valid": 20000}}

DJW_CFG = {"name": "党建网（中央党校主办）", "host": "www.dangjian.cn", "tier": "metadata_only",
           "kind": "js_feed", "encoding": "utf-8", "force_scheme": "http",
           "feed": {"guide": "http://www.dangjian.cn/js/50755/mi4_page_articles_guide.js",
                    "sub_template": "http://www.dangjian.cn/js/50755/{filename}",
                    "guide_var": "PAGE_INDEX_MAP", "article_var": "MI4_PAGE_ARTICLE",
                    "fields": {"title": "title", "url": "url", "date": "pub_date",
                               "summary": "miSummary", "column": "subNm", "origin": "miOrigin",
                               "tags": "miTags", "cover": "miCover169"}},
           "body_selectors": ["#tex.article", ".TRS_Editor"], "title_selectors": ["h1"]}

SPRA_CFG = {"name": "学习强国", "host": "www.xuexi.cn", "tier": "skip", "blocked": True}


# ------------------------------------------------------------------ HTML 样张

GBK_BODY = ("<html><head><meta http-equiv=\"Content-Type\" content=\"text/html; charset=gb2312\">"
            "<title>人民网党史频道</title></head><body>"
            "<div class=\"rm_txt_con\"><p>党纪学习教育的深刻启示：把纪律规矩转化为政治自觉、"
            "思想自觉、行动自觉。</p><p>整页都是带中文标点的长段落，专门用来验证 GB2312 页面"
            "必须按页面自己声明的编码来解，不能拿档案值或 ISO-8859-1 硬套。</p>"
            "<p>各级党委要把开展党纪学习教育作为重要政治任务，精心组织实施，加强督促落实。</p>"
            "</div></body></html>")

#: 同上，但把 <meta> 编码声明整条去掉——用来单独测"响应头 charset"和"档案 encoding"
#: 这两级回落（_META_CHARSET 只要看见任何 charset 声明就会先取它）。
BODY_NO_META = GBK_BODY.replace(
    '<meta http-equiv="Content-Type" content="text/html; charset=gb2312">', "")

PAGE_OK = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>高质量开展党纪学习教育_党建_中国共产党新闻网</title>
<meta name="publishdate" content="2024-05-20">
<meta name="source" content="人民日报"></head>
<body>
<div class="top-nav"><a href="/">首页</a><a href="/GB/394443/index.html">党建频道</a></div>
<div id="rm_txt_zw">
<h1>高质量开展党纪学习教育</h1>
<div class="info">来源：人民日报</div>
<p>党纪学习教育是加强党的纪律建设、推动全面从严治党向纵深发展的重要举措，是今年的一项重大政治任务，必须抓紧抓实抓出成效。</p>
<p>要原原本本学、联系实际学，坚持个人自学与集中学习相结合，紧扣党的政治纪律、组织纪律、廉洁纪律、群众纪律、工作纪律、生活纪律进行研讨，不断强化纪律意识。</p>
<p>各级党委要把开展党纪学习教育作为重要政治任务，精心组织实施，加强督促落实，确保学习教育取得实实在在的成效。</p>
</div>
<div class="relate">相关阅读<ul><li><a href="/n1/2024/0520/c40764-40240102.html">抓好整改任务</a></li></ul></div>
</body></html>"""

PAGE_NO_TITLE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>首页</title></head>
<body><h1>全部导航</h1>
<div class="rm_txt_con"><p>推动党纪学习教育走深走实，引导党员干部学纪、知纪、明纪、守纪，把纪律规矩转化为行动自觉，这是今年党建工作的重中之重，需要各级党委精心组织、久久为功。</p>
<p>另一个段落，继续把学习成果转化为推动工作的强大力量，以严明纪律凝聚力量、推动各项任务落地生根、见到实效。</p>
<p>第三个段落，坚持一手抓学习教育、一手抓履职本职，做到两手抓、两促进，确保党内组织生活的政治性时代性原则性战斗性不断增强。</p></div>
</body></html>"""

PAGE_PHOTO = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>红色影像里的党纪学习教育</title></head>
<body><h1>红色影像里的党纪学习教育</h1>
<div class="rm_txt_con"><p>延安整风文献图集。</p>
<p><img src="/n1/mediafile/2024/05/p1.jpg" alt="图集一"></p>
<p><img src="/n1/mediafile/2024/05/p2.jpg" alt="图集二"></p>
<p><img src="/n1/mediafile/2024/05/p3.jpg" alt="图集三"></p></div>
<div class="foot">相关图集一 相关图集二</div>
</body></html>"""

PAGE_THIN = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>党纪学习教育短评</title></head>
<body><h1>党纪学习教育短评</h1>
<div class="rm_txt_con"><p>学纪、知纪、明纪、守纪。</p>
<p><img src="/n1/mediafile/2024/05/thumb.jpg" alt="题图"></p></div>
</body></html>"""

PAGE_NOMATCH = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>把纪律规矩转化为行动自觉</title>
<meta name="publishdate" content="2024-06-11"></head>
<body><h1>把纪律规矩转化为行动自觉</h1>
<p>全党要扎实开展党纪学习教育，引导党员干部学纪知纪明纪守纪，切实把纪律规矩挺在前面。</p>
<p>要坚持一手抓学习教育、一手抓履职本职，做到两手抓、两促进、两不误。</p>
<p>要以严明纪律凝聚力量、推动各项工作落地生根、见到实实在在的成效。</p>
<div class="foot">设为首页 联系我们 版权声明</div>
</body></html>"""

PAGE_FUTURE = PAGE_NOMATCH.replace('content="2024-06-11"', 'content="2030-06-06"')

CCDI_YAOWEN = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>要闻_中央纪委国家监委网站</title></head><body>
<div class="nav"><a href="/bqsm/202004/t20200426_17825.html">标签说明</a>
<a href="/yaowenn/202405/t20240511_160000.html">报刊导航</a>
<a href="/yaowenn/202405/index.html">更多</a>
<a href="mailto:jubao@example.gov.cn">举报邮箱</a><a href="#top">返回顶部</a>
<a href="http://www.ncs.gov.cn/202405/t20240510_159000.html">驻委纪检组系统公告</a></div>
<ul class="list">
<li><a href="/yaowenn/202405/t20240519_167000.html">党纪学习教育走深走实</a></li>
<li><a href="/yaowenn/202405/t20240517_165000.html">持续加大监督执纪力度</a></li>
<li><a href="/yaowenn/202405/t20240517_165000.html">持续加大监督执纪力度（同一条重复行）</a></li>
<li><a href="https://news.ccdi.gov.cn/202405/t20240516_164000.html">推进政治监督具体化精准化常态化</a></li>
</ul></body></html>"""

CCDI_ZCHK = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>审查调查</title></head><body>
<ul class="list">
<li><a href="/zchk/202404/t20240428_150000.html">纪律审查情况通报</a></li>
<li><a href="/yaowenn/202405/t20240519_167000.html">党纪学习教育走深走实</a></li>
</ul></body></html>"""

QS_HOME = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>求是网</title></head><body>
<div class="nav"><a href="/qshyjx/2024-01/05/c_1130000005.htm">报刊导航</a></div>
<ul><li><a href="/qshyjx/2024-04/14/c_1130109114.htm">新质生产力的内涵特征和发展重点</a></li>
<li><a href="https://www.qstheory.cn/qshyjx/2024-03/01/c_1130090001.htm">高质量开展党纪学习教育</a></li>
<li><a href="/qshyjx/index.htm">理论频道</a></li></ul></body></html>"""

QS_ARTICLE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<title>新质生产力的内涵特征和发展重点_理论_求是网</title>
<meta name="publishdate" content="2024-04-14"><meta name="source" content="求是网"></head>
<body><h1>新质生产力的内涵特征和发展重点</h1>
<div id="detailContent">
<p>新质生产力是创新起主导作用，摆脱传统经济增长方式、生产力发展路径，具有高科技、高效能、高质量特征的先进生产力质态。</p>
<p>发展新质生产力，必须进一步扩大高水平对外开放，形成生产、投资、创新的全球联动格局，在更高质量合作中拓展发展空间。</p>
<p>要以新发展理念为引领，坚持从实际出发，根据本地的资源禀赋、产业基础、科研条件，有选择地推动新产业、新模式、新动能发展。</p>
</div></body></html>"""

ONE_SEARCH_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>搜索结果</title></head>
<body><div class="result">
<a href="https://www.12371.cn/2024-05-24/ARTI1716524040240838.shtml">党纪学习教育如何落地见效</a>
<a href="https://www.12371.cn/2024/06/01/VIDE1717200000000100.shtml">党课开讲啦：把纪律规矩讲进党员心里</a>
<a href="https://www.12371.cn/special/dkkjl/index.html">专栏首页</a>
<a href="https://www.12371.cn/2024-05-20/ARTI1716100000000200.shtml">原原本本学条例</a>
</div></body></html>"""


# ------------------------------------------------------------------ 检索接口样本

GOV_SEARCH_DATA = {
    "searchVO": {
        "totalCount": 3,
        # 接口降级时 listVO 是一段字符串而不是列表：必须跳过它继续往下找
        "listVO": "检索服务降级，这里是一段提示文案",
        "catMap": {"gongwen": {"listVO": [
            {"title": "国务院关于加强纪律建设的意见",
             "url": "https://www.gov.cn/zhengce/content/2024-01/content_6925678.htm",
             "pubtimeStr": "2024-01-30", "puborg": "新华社",
             "summary": "  要 原原本本学 、 联系实际学  ",
             "pcode": "国发〔2024〕1号", "childtype": "gongwen", "wjlx": "意见"},
            "接口偶尔塞进来的字符串行",
            {"title": "没有 url 的行（不许入库）"},
            {"title": "第三条 党纪学习教育实施方案",
             "url": "/zhengce/content/2024-02/content_6930000.htm",
             "pubtimeStr": "2024-02-08", "puborg": "中国政府网"},
        ]}},
    }
}

QS_SEARCH_DATA = {"data": {"total": 12, "list": [
    {"origin_url": "https://www.qstheory.cn/qshyjx/2024-04/14/c_1130109114.htm",
     "title": "新质生产力的内涵特征和发展重点<em>党纪学习教育</em>",
     "release_date": "2024-04-14 09:30:00", "origin": "《求是》",
     "description": "摘要 含 空白"},
    {"origin_url": "https://www.qstheory.cn/qshyjx/2024-03/01/c_1130090001.htm",
     "title": "高质量开展<em>党纪学习教育</em>", "release_date": "2024-03-01",
     "origin": "求是网"},
    {"origin_url": "https://www.qstheory.cn/dangshi/x.htm", "title": "第三条"},
    {"origin_url": "https://www.qstheory.cn/dangshi/y.htm", "title": "第四条"},
]}}


# ================================================================== 1 编码嗅探

def test_get_sniffs_meta_charset_before_header_and_archive():
    """人民网党史频道是 GB2312，档案却常被配成 utf-8、传输层还会猜成 ISO-8859-1；
    不按页面自己的 <meta charset> 来，整页乱码就直接进课件。"""
    url = "http://dangshi.people.com.cn/n1/2024/0618/c204162-40982000.html"
    src = _src(BaseSource, {"name": "人民网党史频道", "host": "dangshi.people.com.cn",
                            "encoding": "utf-8", "charset_source": "meta"},
               {url: _Page(GBK_BODY, charset="gbk", transport_encoding="iso-8859-1",
                           headers={"content-type": "text/html; charset=utf-8"})})
    resp = src._get(url)
    assert resp.encoding == "gbk", "gb2312 要归一成 gbk，且必须盖掉档案的 utf-8 与响应头"
    assert "党纪学习教育" in resp.text(), "解错编码时这句中文会变成乱码"
    assert "\ufffd" not in resp.text(), "不许出现替换符乱码"


def test_get_prefers_response_header_when_page_declares_no_charset():
    """页面里根本没有 meta 声明时才轮到响应头的 charset（新华网那种
    charset_source=header）；档案写着 utf-8 也不许盖掉头里的 gbk。"""
    url = "https://www.news.cn/politics/20240520/abcdef0123456789abcdef0123456789/c.html"
    src = _src(BaseSource, {"name": "新华网时政", "host": "www.news.cn", "encoding": "utf-8"},
               {url: _Page(BODY_NO_META, charset="gbk", transport_encoding="iso-8859-1",
                           headers={"content-type": "text/html; charset=gbk"})})
    resp = src._get(url)
    assert resp.encoding == "gbk", "头里写的 gbk 必须赢过档案里的 utf-8"
    assert "党纪学习教育" in resp.text()


def test_get_falls_back_to_archive_encoding_when_nothing_declares_it():
    """页面和头都不说话时，档案 encoding 是最后一道防线（党建类站常有这种裸页，
    而传输层猜的 ISO-8859-1 解出来全是乱码）。"""
    url = "http://www.dangjian.cn/ll/2026-03-01/detail_202603017838303.html"
    src = _src(BaseSource, {"name": "党建网", "host": "www.dangjian.cn", "encoding": "gbk"},
               {url: _Page(BODY_NO_META, charset="gbk", transport_encoding="iso-8859-1",
                           headers={"content-type": "text/html"})})
    resp = src._get(url)
    assert resp.encoding == "gbk", "meta 与头都没有 charset 时，只能用档案 encoding"
    assert "党纪学习教育" in resp.text()
    assert "党纪学习教育" in src._tree(url)[0].text()


def test_tree_parses_gbk_page_and_keeps_final_url_as_base():
    """_tree = _get + dom.parse，编码链路必须一路带到节点树；base 用 resp.url，
    否则 301 到另一台机器之后页面上的相对链接会拼回原始域名。"""
    url = "http://dangshi.people.com.cn/GB/index.html"
    final = "http://dangshi.people.com.cn/GB/index_1.html"
    src = _src(HtmlSource, {"name": "人民网党史频道", "host": "dangshi.people.com.cn",
                            "encoding": "utf-8",
                            "body_selectors": [".rm_txt_con"], "channels": []},
               {url: _Page(GBK_BODY, charset="gbk", transport_encoding="iso-8859-1",
                           final_url=final)})
    tree, resp = src._tree(url)
    body = dom.select_one(tree, ".rm_txt_con")
    assert body is not None and "党纪学习教育" in body.text()
    assert resp.url == final and tree.base == final, "相对链接要以最终地址为基准"


# ================================================================== 2 栏目地址

def test_channel_url_resolves_ids_and_lists_candidates_when_id_is_wrong():
    src = _src(HtmlSource, PEOPLE_CFG, {})
    assert src.channel_url("thinking") == \
        "https://cpc.people.com.cn/GB/67481/431391/index.html"
    assert src.channel_url() == CPC_HOME, "不填栏目默认取第一个，不能抛"
    with pytest.raises(ValueError) as exc:
        src.channel_url("thinkng")
    msg = str(exc.value)
    assert "thinkng" in msg and "index" in msg and "thinking" in msg, \
        "拼错栏目名时必须把可选栏目列出来，否则运维只能翻配置猜"


def test_channel_url_returns_empty_for_site_without_channels():
    """学习强国/政策文件库这种登记了但没配栏目的站点，只能拿到空串（抓 0 篇是
    如实结果），不能拿 chans[0] 崩在采集循环里。用真实 sites.json 锁。"""
    real = load_config()
    for sid in ("xuexi_cn", "govcn_policy"):
        src = BaseSource(fetcher=_Fetcher({}), site_id=sid, config=real)
        assert src.channel_url() == "" and src.channel_url("yaowenn") == ""
        assert src.channels() == []
    assert _src(HtmlSource, SPRA_CFG, {}).channel_url("index") == ""


def test_unregistered_site_id_raises_but_manual_and_local_are_exempt():
    """站点不在 sites.json 里必须当场报错（配置写错最容易被静默吞掉），
    但 manual/local 是人工录入/本地导入的合法身份，本来就没有站点档案。"""
    with pytest.raises(ValueError) as exc:
        BaseSource(fetcher=_Fetcher({}), site_id="people_cn", config={"sites": {}})
    assert "people_cn" in str(exc.value)
    for sid in ("manual", "local"):
        src = BaseSource(fetcher=_Fetcher({}), site_id=sid, config={"sites": {}})
        assert src.site == {} and src.name == sid and src.host == ""
        assert src.home == "https:///", "无档案时 home 退化成占位，不许抛"
    assert _src(HtmlSource, DJW_CFG, {}).home == "http://www.dangjian.cn/", \
        "dangjian.cn 证书 hostname 不匹配，必须按 force_scheme 降级 http"


# ================================================================== 3 list_channel

def test_list_channel_drops_nav_titles_infra_pages_and_foreign_hosts():
    """ccdi 要闻页第一条"文章链接"其实是"标签说明"，/bqsm/ 功能页长得和文章
    一模一样，还混着驻委纪检组的外域链接——三种都要挡掉。"""
    src = _src(HtmlSource, CCDI_CFG, {CCDI_CFG["channels"][0]["url"]: _Page(CCDI_YAOWEN)})
    rows = src.list_channel("yaowenn", limit=20)
    titles = [r["title"] for r in rows]
    assert titles == ["党纪学习教育走深走实", "持续加大监督执纪力度",
                      "推进政治监督具体化精准化常态化"], \
        "导航标题/功能页/外域链接必须挡光，重复 URL 也要在页面级就去重"
    assert all(r["url"].startswith(("https://www.ccdi.gov.cn", "https://news.ccdi.gov.cn"))
               for r in rows), "相对链接要按栏目页地址绝对化"
    assert src.fetcher.only()["referer"] == "https://www.ccdi.gov.cn/"


def test_list_channel_applies_limit_and_derives_the_column_field():
    src = _src(HtmlSource, CCDI_CFG,
               {CCDI_CFG["channels"][0]["url"]: _Page(CCDI_YAOWEN),
                CCDI_CFG["channels"][1]["url"]: _Page(CCDI_ZCHK)})
    assert len(src.list_channel("yaowenn", limit=1)) == 1, "limit 是抓取预算，不能超发"
    one = src.list_channel("zchk", limit=5)[0]
    assert one["column"] == "zchk" and one["source_id"] == "demo"
    assert one["source_name"] == "中央纪委国家监委网站"
    default = src.list_channel("", limit=5)
    assert default[0]["column"] == "yaowenn", "不填栏目时 column 要回落第一个栏目 id"


# ================================================================== 4 全栏目

def test_list_all_channels_only_touches_the_requested_channel_ids():
    src = _src(HtmlSource, CCDI_CFG,
               {CCDI_CFG["channels"][0]["url"]: _Page(CCDI_YAOWEN),
                CCDI_CFG["channels"][1]["url"]: _Page(CCDI_ZCHK)})
    rows = src.list_all_channels(limit_per_channel=8, channel_ids=["zchk"])
    assert src.fetcher.urls == [CCDI_CFG["channels"][1]["url"]], "指定栏目就别再打其它栏目页"
    assert [r["title"] for r in rows] == ["纪律审查情况通报", "党纪学习教育走深走实"]


def test_list_all_channels_degrades_a_broken_channel_to_an_error_row():
    """一个栏目 505 不能整批失败（否则"抓回 0 篇"永远查不出是哪一站挂了），
    同时跨栏目重复的 URL 只能入库一次。"""
    src = _src(HtmlSource, CCDI_CFG,
               {CCDI_CFG["channels"][0]["url"]: _Page(CCDI_YAOWEN),
                CCDI_CFG["channels"][1]["url"]: _Page(CCDI_ZCHK)},
               fail=[CCDI_CFG["channels"][2]["url"]])
    rows = src.list_all_channels(limit_per_channel=8)
    errors = [r for r in rows if r.get("error")]
    assert len(errors) == 1 and errors[0]["error"].startswith("broken: FetchError"), \
        f"降级行要写清是哪个栏目、什么异常：{errors}"
    urls = [r["url"] for r in rows if r["url"]]
    assert len(urls) == len(set(urls)), "两个栏目都有的那条要闻不许出现两次"
    assert "https://www.ccdi.gov.cn/yaowenn/202405/t20240519_167000.html" in urls


# ================================================================== 5 fetch_article

def _people(pages, fail=()):
    return _src(HtmlSource, PEOPLE_CFG, pages, fail)


def test_fetch_article_normal_body_is_news_and_keeps_full_metadata():
    src = _people({ARTICLE_URL: _Page(PAGE_OK)})
    item = src.fetch_article(ARTICLE_URL, column="index")
    assert item["kind"] == "news" and item["url"] == ARTICLE_URL
    assert item["title"] == "高质量开展党纪学习教育", "站名尾巴要被剥干净"
    assert item["content_chars"] >= 120 and not is_thin(item)
    assert item["published"] == "2024-05-20" and item["origin"] == "人民日报"
    assert item["column"] == "index" and item["raw_html_len"] > 0
    assert item["extra"]["body_selector"] == "#rm_txt_zw"
    assert "note" not in item["extra"], "正常文章不该带降级说明"
    assert item["summary"].startswith("党纪学习教育")


def test_fetch_article_photo_page_with_short_text_and_two_plus_images():
    """图集页正文只有几十字，但配图就是内容本身（党史老图常见这种页）。"""
    url = "https://cpc.people.com.cn/n1/2024/0520/c40764-40240999.html"
    src = _people({url: _Page(PAGE_PHOTO)})
    item = src.fetch_article(url, column="index")
    assert item["kind"] == "photo"
    assert "图集页" in item["extra"]["note"] and "3 张" in item["extra"]["note"]
    assert len(item["images"]) == 3, "配图要全部留着，课件里直接用"
    assert item["images"][0]["url"] == "https://cpc.people.com.cn/n1/mediafile/2024/05/p1.jpg"
    assert item["content_chars"] < 120, "图集页正文短是常态，不能当成抓取失败"


def test_fetch_article_thin_page_is_marked_as_a_clue_only():
    url = "https://cpc.people.com.cn/n1/2024/0520/c40764-40240888.html"
    src = _people({url: _Page(PAGE_THIN)})
    item = src.fetch_article(url, column="index")
    assert item["kind"] == "thin" and "正文过短" in item["extra"]["note"]
    assert is_thin(item) and len(item["images"]) == 1, "只有一张图不算图集"
    assert item["title"] == "党纪学习教育短评", "线索条目也得有能看的标题"


def test_fetch_article_with_no_body_match_keeps_title_and_empty_content():
    """正文选择器全不命中（改版/新模板）时只能留元数据，绝不能把页面导航当正文。"""
    src = _people({ARTICLE_URL: _Page(PAGE_NOMATCH)})
    item = src.fetch_article(ARTICLE_URL, column="index")
    assert item["content"] == "" and item["content_chars"] == 0
    assert item["title"] == "把纪律规矩转化为行动自觉"
    assert item["extra"]["note"] == "未命中正文选择器，仅保留元数据"
    assert "body_selector" not in item["extra"]
    assert item["published"] == "2024-06-11", "正文没了，日期还得从 meta 拿"


def test_fetch_article_falls_back_to_cleaned_search_title_when_page_has_none():
    """gov.cn 文件页没有 h1，检索接口的标题还带 <em> 高亮和站名尾巴：
    回落时必须先洗干净，否则脏标题会永久留在素材库里。"""
    dirty = "推动<em>党纪学习教育</em>走深走实————要闻——中央纪委国家监委网站"
    src = _people({ARTICLE_URL: _Page(PAGE_NO_TITLE)})
    item = src.fetch_article(ARTICLE_URL, column="index", known_title=dirty)
    assert item["title"] == "推动党纪学习教育走深走实"
    assert "<em>" not in item["title"] and "中央纪委" not in item["title"]
    assert "search_title" not in item["extra"], "回落用的就是它自己，不必再重复记一份"


def test_fetch_article_records_search_title_but_page_title_wins():
    """检索接口把关键词挪到末尾（求是实测），页面标题可用时以页面为准，
    命中片段清洗后只作为 search_title 存档备查。"""
    src = _people({ARTICLE_URL: _Page(PAGE_OK)})
    item = src.fetch_article(ARTICLE_URL, known_title="高质量开展<em>党纪学习教育</em>的通知_党建_求是网")
    assert item["title"] == "高质量开展党纪学习教育", "页面标题优先，脏片段不许盖掉它"
    assert item["extra"]["search_title"] == "高质量开展党纪学习教育的通知"


def test_fetch_article_refuses_to_build_an_item_without_url():
    """没有 url 的素材不许入库——课件里的引用必须能核验。"""
    src = _people({"": _Page(PAGE_OK)})
    with pytest.raises(ValueError) as exc:
        src.fetch_article("")
    assert "url" in str(exc.value)


def test_fetch_article_never_writes_a_future_publish_date():
    """站方 meta 里冒出 2030 这种未来日期（模板残留/测试数据）时不能写进条目，
    否则按时间排序的材料直接乱掉；同时日期还得能回落到 URL。"""
    src = _people({NO_DATE_URL: _Page(PAGE_FUTURE), ARTICLE_URL: _Page(PAGE_FUTURE)})
    assert src.fetch_article(NO_DATE_URL, column="index")["published"] == ""
    got = src.fetch_article(ARTICLE_URL, column="index")
    assert got["published"] == "2024-05-20", "未来 meta 被拒后要按 URL 日期补上"


# ================================================================== 6 ApiSearchSource

def test_get_search_walks_nested_list_paths_and_drops_unusable_rows():
    """gov.cn 的检索结果按 catMap 分层，顶层 listVO 降级时是一段字符串：
    list_paths 必须逐级回落；字符串行和没有 url 的行都不许入库。"""
    src = _src(ApiSearchSource, GOVCN_CFG,
               {"https://sousuo.www.gov.cn/search-gov/data": json_page(GOV_SEARCH_DATA)})
    rows = src.search("党纪学习教育", limit=2, page=3)
    call = src.fetcher.only("GET")
    assert call["referer"] == "https://www.gov.cn/", "不带 Referer 会被 WAF 弹回拦截页"
    assert call["site"] is GOVCN_CFG, "站点档案要整份传给传输层，否则 block_detect/编码全丢"
    q = urllib.parse.quote("党纪学习教育")
    assert f"q={q}" in call["url"], "中文关键词必须百分号编码，否则接口按空串检索"
    assert "t=zhengcelibrary_gw" in call["url"] and "p=3" in call["url"] and "n=2" in call["url"]
    assert call["url"].startswith("https://sousuo.www.gov.cn/search-gov/data?")
    assert len(rows) == 2, "limit 是熔断，接口给 40 条也只能留 2 条"
    first = rows[0]
    assert first["title"] == "国务院关于加强纪律建设的意见"
    assert first["date"] == "2024-01-30" and first["origin"] == "新华社"
    assert first["doc_no"] == "国发〔2024〕1号" and first["doc_type"] == "意见"
    assert first["summary"] == "要 原原本本学 、 联系实际学", "空白要归一"
    assert first["source_id"] == "demo" and first["source_name"] == "中国政府网政策文件库"
    kept = [r["url"] for r in src.search("党纪学习教育", limit=10)]
    assert kept == ["https://www.gov.cn/zhengce/content/2024-01/content_6925678.htm",
                    "https://www.gov.cn/zhengce/content/2024-02/content_6930000.htm"], \
        "字符串行被丢、缺 url 的行被丢、相对 url 被绝对化"


def test_post_search_fills_json_template_and_survives_a_percent_in_it():
    """求是网的检索模板里有 "100% 精确匹配" 这种字面量：只要有人改回 str % 格式化
    就在这里当场抛异常，表现是"检索永远 0 命中"。本包走 build_params 的 {占位}，
    没给值的占位整条键丢掉，字面 % 原样带过。"""
    src = _src(ApiSearchSource, QS_CFG,
               {"https://search.qstheory.cn/api/search": json_page(QS_SEARCH_DATA)})
    rows = src.search("党纪学习教育", limit=2, page=2)
    call = src.fetcher.only("POST")
    assert call["url"] == "https://search.qstheory.cn/api/search", "POST 不能再挂 query"
    assert call["referer"] == "https://www.qstheory.cn/"
    payload = call["payload"]
    assert payload["keyword"] == "党纪学习教育"
    assert payload["pageNum"] == "2" and payload["pageSize"] == "2"
    assert payload["customStartTime"] == "2020-01-01"
    assert payload["customEndTime"] == _future_date()
    assert payload["matchRatio"] == "100% 精确匹配", "模板里的 % 不许被格式化吃掉"
    assert "traceId" not in payload, "没给值的占位键要整条丢弃，不能把 {unbound_var} 发出去"
    assert len(rows) == 2
    assert rows[0]["title"] == "新质生产力的内涵特征和发展重点党纪学习教育", "<em> 要清掉"
    assert rows[0]["date"] == "2024-04-14" and rows[0]["origin"] == "《求是》"
    assert rows[0]["url"].endswith("c_1130109114.htm")


def test_search_with_kind_html_parses_article_and_video_links_from_html():
    """12371 的检索接口返回 HTML 而不是 JSON（用 keyword= 还会拿到 JS 壳），
    ARTI 文章和 VIDE 视频混排都要能出链接，日期只能从 URL 抠。"""
    src = _src(ApiSearchSource, ONE_CFG,
               {"https://search.12371.cn/search.php": _Page(ONE_SEARCH_HTML)})
    rows = src.search("党纪学习教育", limit=5)
    assert [r["url"] for r in rows] == [
        "https://www.12371.cn/2024-05-24/ARTI1716524040240838.shtml",
        "https://www.12371.cn/2024/06/01/VIDE1717200000000100.shtml",
        "https://www.12371.cn/2024-05-20/ARTI1716100000000200.shtml"], \
        "同一篇文章站方交替发两种日期写法，两种都得认，专栏 index 页要挡掉"
    assert [r["date"] for r in rows] == ["2024-05-24", "2024-06-01", "2024-05-20"]
    assert rows[1]["title"].startswith("党课开讲啦")
    assert rows[0]["origin"] == "" and rows[0]["summary"] == ""

    assert len(src.search("党纪学习教育", limit=1)) == 1, "HTML 检索也要吃 limit"


def test_search_without_a_search_section_raises_before_any_request():
    """没配 search 段的站点（比如登记成 skip 的学习强国）必须当场说明原因，
    而不是发一个畸形请求再报 0 命中。"""
    src = _src(ApiSearchSource, SPRA_CFG, {})
    with pytest.raises(ValueError) as exc:
        src.search("党纪学习教育")
    assert "search" in str(exc.value)
    assert src.fetcher.calls == [], "抛错前一个字节都不该发出去"


def test_api_source_list_channel_delegates_to_html_or_returns_empty():
    """检索型站点同样配了 channels（求是首页、12371 各专栏）：栏目抓取要复用
    HTML 源的实现；政策文件库栏目页 403，配置里就是空的，只能返回 []。"""
    html_src = _src(ApiSearchSource, QS_CFG, {"https://www.qstheory.cn/": _Page(QS_HOME)})
    rows = html_src.list_channel("homepage", limit=5)
    assert [r["title"] for r in rows] == ["新质生产力的内涵特征和发展重点",
                                         "高质量开展党纪学习教育"]
    assert rows[0]["column"] == "homepage" and html_src.fetcher.urls == ["https://www.qstheory.cn/"]
    api_only = _src(ApiSearchSource, GOVCN_CFG, {})
    assert api_only.list_channel("index", limit=5) == []
    assert api_only.fetcher.calls == [], "没栏目就别打网络"


def test_api_source_fetch_article_reuses_html_parser_and_defaults_column_to_site_name():
    url = "https://www.qstheory.cn/qshyjx/2024-04/14/c_1130109114.htm"
    src = _src(ApiSearchSource, QS_CFG, {url: _Page(QS_ARTICLE)})
    item = src.fetch_article(url, known_title="发展新质生产力的<em>内涵特征</em>和发展重点")
    assert item["column"] == "求是网", "检索命中回抓时，没给栏目就用站名"
    assert item["kind"] == "news" and item["content_chars"] > 120
    assert item["title"] == "新质生产力的内涵特征和发展重点"
    assert item["extra"]["search_title"] == "发展新质生产力的内涵特征和发展重点"
    assert item["origin"] == "求是网" and item["published"] == "2024-04-14"


def test_future_date_bounds_the_search_window():
    """检索的结束日期取"明年 12-31"：只填今天会把预发布/带未来日期的稿子全部筛掉。"""
    assert _future_date() == f"{int(today_cn()[:4]) + 1}-12-31"
    assert _future_date() > today_cn()


# ================================================================== 7/8 JsFeedSource

DJW_GUIDE = ("var PAGE_INDEX_MAP = {\"ds\":\"mi4_page_ds.js\",\"page_1\":\"mi4_page_p1.js\","
             "\"txt\":\"mi4_page_notes.txt\",\"ll\":\"mi4_page_ll.js\"};")


def _feed_js(records, var_name="MI4_PAGE_ARTICLE"):
    return f"var {var_name} = " + json.dumps(records, ensure_ascii=False) + ";"


DS_RECORDS = [
    {"title": "党纪学习教育｜<em>原原本本学</em>",
     "url": "http://www.dangjian.cn/ds/2026-03-01/detail_202603017838303.html",
     "pub_date": "2026-03-01", "miSummary": " 要 坚持 个人自学 与 集中学习 相结合 ",
     "subNm": "党史资料", "miOrigin": "光明日报", "miTags": "党史,党纪",
     "miCover169": "/n1/2026/03/cover1.jpg"},
    {"title": "推进党的自我革命", "url": "http://www.dangjian.cn/ll/2026-02-11/detail_2.html",
     "pub_date": "2026年2月11日", "subNm": "理论", "miTags": "", "miOrigin": ""},
    {"title": "同一条的重复推送", "url": "http://www.dangjian.cn/ds/2026-03-01/detail_202603017838303.html"},
    {"title": "没有 url 的记录", "url": ""},
]
LL_RECORDS = [{"title": "把纪律规矩转化为行动自觉",
               "url": "http://www.dangjian.cn/ll/2026-01-05/detail_1.html",
               "pub_date": "2026-01-05", "miSummary": "以严明纪律凝聚力量", "subNm": "要闻",
               "miOrigin": "经济日报", "miCover169": "http://www.dangjian.cn/p/2.jpg"}]


def _djw(extra_pages=None, fail=(), text_var=None):
    """text_var 改的是 JS 文件里的变量名（配置里仍按 MI4_PAGE_ARTICLE 找），
    用来测主正则失配时的通用数组兜底。"""
    cfg = dict(DJW_CFG)
    feed = dict(cfg["feed"])
    cfg["feed"] = feed
    var = text_var or feed["article_var"]
    ds_url = feed["sub_template"].replace("{filename}", "mi4_page_ds.js")
    ll_url = feed["sub_template"].replace("{filename}", "mi4_page_ll.js")
    pages = {feed["guide"]: _Page(DJW_GUIDE),
             ds_url: _Page(_feed_js(DS_RECORDS, var)),
             ll_url: _Page(_feed_js(LL_RECORDS, var))}
    pages.update(extra_pages or {})
    return _src(JsFeedSource, cfg, pages, fail)


def test_feed_dates_is_empty_for_all_three_empty_states_without_raising():
    """党建网只有一个 JS 入口：guide 没配 / 页面里没有 PAGE_INDEX_MAP / JSON 解不开
    （半截被截断的 JS），三种情况都必须返回空列表并让采集继续往下走。"""
    no_guide = _src(JsFeedSource, {"name": "党建网", "host": "www.dangjian.cn",
                                   "feed": {"sub_template": "http://www.dangjian.cn/js/{filename}"}},
                    {})
    assert no_guide.feed_dates() == []
    assert no_guide.fetcher.calls == [], "没配 guide 连请求都不该发"

    no_map = _src(JsFeedSource, DJW_CFG, {DJW_CFG["feed"]["guide"]: _Page("var OTHER = {\"a\":1};")})
    assert no_map.feed_dates() == []

    bad_json = _src(JsFeedSource, DJW_CFG,
                    {DJW_CFG["feed"]["guide"]: _Page('var PAGE_INDEX_MAP = {"ds":"a.js",};')})
    assert bad_json.feed_dates() == []
    assert len(bad_json.fetcher.urls) == 1


def test_feed_dates_keeps_only_js_index_entries_not_page_prefixes():
    src = _djw()
    assert src.feed_dates() == [("ds", "mi4_page_ds.js"), ("ll", "mi4_page_ll.js")], \
        "非 .js 的文件和 page_ 开头的分页项都不该被当栏目抓"


def test_list_channel_dedupes_urls_and_honours_both_limit_layers():
    src = _djw()
    rows = src.list_channel(limit=10)
    urls = [r["url"] for r in rows]
    assert urls == ["http://www.dangjian.cn/ds/2026-03-01/detail_202603017838303.html",
                    "http://www.dangjian.cn/ll/2026-02-11/detail_2.html",
                    "http://www.dangjian.cn/ll/2026-01-05/detail_1.html"], \
        "同一条重复推送和没有 url 的记录都要被丢"
    first = rows[0]
    assert first["title"] == "党纪学习教育｜原原本本学", "<em> 与空白都要清"
    assert first["date"] == "2026-03-01" and first["column"] == "党史资料"
    assert first["origin"] == "光明日报" and first["tags"] == ["党史", "党纪"]
    assert first["summary"] == "要 坚持 个人自学 与 集中学习 相结合"
    assert first["cover"] == "/n1/2026/03/cover1.jpg", "列表阶段还是原始封面，绝对化留给 fetch_article"
    assert rows[1]["tags"] == [] and rows[1]["date"] == "2026-02-11"
    assert src.fetcher.urls == [DJW_CFG["feed"]["guide"],
                                DJW_CFG["feed"]["sub_template"].replace("{filename}", "mi4_page_ds.js"),
                                DJW_CFG["feed"]["sub_template"].replace("{filename}", "mi4_page_ll.js")]

    tight = _djw()
    assert len(tight.list_channel(limit=2)) == 2
    assert tight.fetcher.urls[-1].endswith("mi4_page_ds.js"), \
        "外层 limit 到了就不该再去抓第二个 feed 文件"


def test_list_channel_skips_a_broken_feed_file_and_keeps_the_others():
    """一个 JS 文件 404/抖动不能连累整站——党建网本来就在 200/404 之间跳。"""
    ds_url = DJW_CFG["feed"]["sub_template"].replace("{filename}", "mi4_page_ds.js")
    src = _djw(fail=[ds_url])
    rows = src.list_channel(limit=10)
    assert [r["url"] for r in rows] == ["http://www.dangjian.cn/ll/2026-01-05/detail_1.html"]
    assert ds_url in src.fetcher.urls and rows[0]["source_name"] == "党建网（中央党校主办）"


def test_feed_list_survives_when_dangjian_renames_the_article_variable():
    """党建网改版把 MI4_PAGE_ARTICLE 换了名：主正则失配时要回落到"第一个数组"，
    否则整站直接抓回 0 篇。"""
    src = _djw(text_var="MI4_PAGE_NEWARTICLE")
    rows = src.list_channel(limit=10)
    assert len(rows) == 3, f"变量名对不上时要按通用数组兜底，实际只拿到 {len(rows)} 条"


def test_search_never_returns_everything_for_an_empty_query():
    src = _djw()
    assert src.search("") == [] and src.search("   ") == []
    hits = src.search("党纪")
    assert [r["url"] for r in hits] == ["http://www.dangjian.cn/ds/2026-03-01/detail_202603017838303.html"]
    assert src.search("把纪律", limit=1) and src.search("不存在的词") == []


DJW_DETAIL = """<!DOCTYPE html><html><head><meta charset="utf-8">
<title>党纪学习教育：原原本本学_党建网（中央党校主办）</title>
<meta name="publishdate" content="2026-03-01"></head>
<body><h1>党纪学习教育：原原本本学</h1>
<div id="tex" class="article">
<p>党纪学习教育是加强党的纪律建设、推动全面从严治党向纵深发展的重要举措，中央党校报刊系统开设了专题栏目持续跟进解读。</p>
<p>要原原本本学、联系实际学，坚持个人自学与集中学习相结合，紧扣党的政治纪律、组织纪律、廉洁纪律进行研讨，不断强化纪律意识。</p>
<p>各级党委要把开展党纪学习教育作为重要政治任务，精心组织实施，加强督促落实，确保学习教育取得实实在在的成效。</p>
<p><img src="/n1/2026/03/inpage.jpg" alt="会议现场"></p>
</div></body></html>"""

DJW_DETAIL_WITH_COVER = DJW_DETAIL.replace("/n1/2026/03/inpage.jpg", "/n1/2026/03/cover1.jpg")


def test_fetch_article_degrades_to_a_feed_backed_thin_item_when_detail_page_fails():
    """详情页在 200/404 之间抖动：抓不到也要如实给出一条元数据条目，
    标题/日期/来源/摘要/封面全部来自 JS feed。"""
    detail = "http://www.dangjian.cn/ds/2026-03-01/detail_202603017838303.html"
    src = _djw(fail=[detail])
    item = src.fetch_article(detail)
    assert item["kind"] == "thin" and item["content"] == ""
    assert item["url"] == detail
    assert item["title"] == "党纪学习教育｜原原本本学"
    assert item["published"] == "2026-03-01" and item["origin"] == "光明日报"
    assert item["column"] == "党史资料"
    assert item["summary"] == "要 坚持 个人自学 与 集中学习 相结合"
    assert item["images"][0]["url"] == "http://www.dangjian.cn/n1/2026/03/cover1.jpg", \
        "相对封面要按站点 home 绝对化，否则课件里显示不出来"
    assert "详情页不可达" in item["extra"]["note"]
    assert is_thin(item)


def test_fetch_article_puts_the_feed_cover_first_when_the_page_lacks_it():
    detail = "http://www.dangjian.cn/ds/2026-03-01/detail_202603017838303.html"
    src = _djw({detail: _Page(DJW_DETAIL)})
    item = src.fetch_article(detail, column="ds")
    assert item["kind"] == "news" and item["content_chars"] > 120
    assert item["column"] == "ds", "显式栏目优先于 feed 里的 subNm"
    assert item["images"][0] == {"url": "http://www.dangjian.cn/n1/2026/03/cover1.jpg", "alt": "封面"}
    assert [im["url"] for im in item["images"]] == [
        "http://www.dangjian.cn/n1/2026/03/cover1.jpg",
        "http://www.dangjian.cn/n1/2026/03/inpage.jpg"]
    assert item["title"] == "党纪学习教育：原原本本学", "页面标题优先于 feed 标题"
    assert item["published"] == "2026-03-01"


def test_fetch_article_duplicates_the_cover_when_the_page_already_carries_it():
    """党建网详情页的正文第一张图往往就是 feed 那张封面：无条件 insert(0, 封面)
    会让同一张图在 images 里出现两次，图文并茂统计和课件配图都被带偏。
    去重后封面仍要在第一位（feed 封面通常质量最高），但全表只许出现一次。"""
    detail = "http://www.dangjian.cn/ds/2026-03-01/detail_202603017838303.html"
    src = _djw({detail: _Page(DJW_DETAIL_WITH_COVER)})
    urls = [im["url"] for im in src.fetch_article(detail)["images"]]
    cover = "http://www.dangjian.cn/n1/2026/03/cover1.jpg"
    assert urls.count(cover) == 1, f"同一张封面不许在 images 里出现两次：{urls}"
    assert urls[0] == cover


# ================================================================== 9 helpers

@pytest.mark.parametrize("host, expected", [
    ("www.12371.cn", "12371.cn"),
    ("news.12371.cn", "12371.cn"),
    ("WWW.People.COM.CN", "people.com.cn"),
    ("cpc.people.com.cn", "people.com.cn"),
    ("www.ccdi.gov.cn", "ccdi.gov.cn"),
    ("www.gov.cn", "gov.cn"),
    ("www.cas.ac.cn", "cas.ac.cn"),
    ("www.acetc.edu.cn", "acetc.edu.cn"),
    ("www.dangjian.cn:8080", "dangjian.cn"),
    ("dangjian.cn", "dangjian.cn"),
    ("", ""),
])
def test_reg_domain_strips_www_and_keeps_two_level_public_suffixes(host, expected):
    """com.cn / gov.cn / edu.cn 这类两级公共后缀必须留三段：留两段会把
    ccdi.gov.cn 和别的 xx.gov.cn 捏成同一个域，跨站过滤当场失效。"""
    assert _reg_domain(host) == expected


@pytest.mark.parametrize("url, host, expected", [
    ("https://news.12371.cn/2024-05-24/ARTI1716524040240838.shtml", "www.12371.cn", True),
    ("https://people.com.cn/n1/2024/0520/c40764-40240101.html", "cpc.people.com.cn", True),
    ("https://www.ccdi.gov.cn/yaowenn/202405/t20240519_167000.html", "ccdi.gov.cn", True),
    ("http://www.ncs.gov.cn/202405/t20240510_159000.html", "www.ccdi.gov.cn", False),
    ("https://www.gov.cn/zhengce/content_6925678.htm", "www.ccdi.gov.cn", False),
    ("/n1/2024/0520/c40764-40240101.html", "www.people.com.cn", True),
])
def test_same_host_compares_registered_domain_not_full_name(url, host, expected):
    """12371 的栏目页在 news 子域、链接却指 www；ccdi 要闻页混着 ncs.gov.cn 的外链。
    比全名会漏抓，比末两段会把 ccdi.gov.cn 和 gov.cn 混为一谈。"""
    assert _same_host(url, host) is expected


@pytest.mark.parametrize("url, expected", [
    ("https://www.12371.cn/2024-05-24/ARTI1716524040240838.shtml", True),
    ("https://www.12371.cn/2024/06/01/VIDE1717200000000100.shtml", True),
    ("https://www.gov.cn/zhengce/content/2024-01/content_6925678.htm", True),
    ("http://www.dangjian.cn/ds/2026-03-01/detail_202603017838303.html", True),
    ("http://www.81.cn/jwtt/202405201234567.html", True),
    ("https://www.ccdi.gov.cn/bqsm/202004/t20200426_17825.html", False),
    ("https://www.ccdi.gov.cn/wzsm/202004/t20200426_17825.html", False),
    ("https://www.dangjian.cn/search/list.php", False),
    ("https://www.12371.cn/n1/2024/icon.png", False),
    ("https://www.12371.cn/js/50755/app.js", False),
    ("https://www.12371.cn/special/dkkjl/index.html", False),
    ("https://www.12371.cn/", False),
    ("mailto:jubao@example.gov.cn", False),
    ("#top", False),
    ("javascript:void(0)", False),
    ("", False),
])
def test_looks_like_article_url_shape_rules(url, expected):
    """/bqsm/ 功能页长得完全像文章，只能按目录名黑名单挡；js/png/index 一律不是素材。"""
    host = "www.12371.cn" if "12371" in url else "www.ccdi.gov.cn" if "ccdi" in url else ""
    assert _looks_like_article(url, host) is expected


def test_looks_like_article_rejects_foreign_hosts_only_when_a_host_is_known():
    """栏目页里的外域链接（驻委纪检组邮箱系统）要挡掉，但没登记 host 的站点
    只能看 URL 形态，不能因为比不出同源就一片全灭。"""
    art = "https://www.ccdi.gov.cn/yaowenn/202405/t20240519_167000.html"
    assert _looks_like_article(art, "www.12371.cn") is False
    assert _looks_like_article(art, "") is True


def _tree_of(html, url="http://www.qstheory.cn/qshyjx/2024-04/14/c_1130109114.htm"):
    return dom.parse(html, url)


def test_meta_origin_prefers_meta_source_over_the_body_byline():
    """页面 meta 已经写了出处，就不要再拿正文里那句"来源：新华社"去覆盖它——
    正文那句经常是转载链条上的最初出处，和本站署名不一致。"""
    html = ('<html><head><meta name="source" content="人民日报"></head><body>'
            '<div class="info">来源：新华社　发布时间：2024-04-14</div><p>' + CN_ARTICLE + '</p>'
            '</body></html>')
    assert _meta_origin(_tree_of(html)) == "人民日报"


def test_meta_origin_falls_back_through_mediaid_and_og_site_name():
    """meta 缺失或冒的是标语时：先试别的 meta（og:site_name/mediaid），
    再退到正文"来源：X"，最后才是空——空出处比假出处好。"""
    og = ('<html><head><meta property="og:site_name" content="求是网"></head><body><p>'
          + CN_ARTICLE + '</p></body></html>')
    assert _meta_origin(_tree_of(og)) == "求是网"

    mediaid = ('<html><head><meta name="mediaid" content="中央纪委网站"></head><body><p>'
               + CN_ARTICLE + '</p></body></html>')
    assert _meta_origin(_tree_of(mediaid)) == "中央纪委网站"

    weibo = ('<html><head><meta name="weibo: article:media_name" content="学习时报"></head>'
             '<body><p>' + CN_ARTICLE + '</p></body></html>')
    assert _meta_origin(_tree_of(weibo)) == "学习时报"

    byline = '<html><body><div class="info">来源：新华社</div><p>' + CN_ARTICLE + '</p></body></html>'
    assert _meta_origin(_tree_of(byline)) == "新华社"


def test_meta_origin_rejects_slogans_and_keeps_nothing_when_nothing_is_plausible():
    """12371 视频页的 meta 里会冒出"于我们坚守的理论"这种横幅标语，写进引注会
    拖垮整份材料的可信度；标语被拒后要能继续往下找，全都不可信就留空。"""
    with_slogan = ('<html><head><meta name="source" content="于我们坚守的理论">'
                   '<meta property="og:site_name" content="求是网"></head>'
                   '<body><p>' + CN_ARTICLE + '</p></body></html>')
    assert _meta_origin(_tree_of(with_slogan)) == "求是网", "标语被拒后要接着找下一个可用 meta"

    only_slogan = ('<html><head><meta name="source" content="于我们坚守的理论"></head>'
                   '<body><p>' + CN_ARTICLE + '</p></body></html>')
    assert _meta_origin(_tree_of(only_slogan)) == ""

    empty = '<html><body><p>' + CN_ARTICLE + '</p></body></html>'
    assert _meta_origin(_tree_of(empty)) == ""
