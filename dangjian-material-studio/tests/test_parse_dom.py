# -*- coding: utf-8 -*-
"""HTML 解析与正文/标题/日期/出处抽取。

这里的用例全部对着**真实页面的坑**写：站名尾巴、导航壳、正文里的历史日期、
冒标语的 og:site_name。解析层一旦松口，课件里的引用和排序就全错了。
"""
from pathlib import Path

from core import dom
from core.models import is_thin
from sources.base import (HtmlSource, _extract_body, _looks_like_article,
                          _meta_origin, _NAV_TITLE)

ARTICLE_URL = "http://www.qstheory.cn/qshyjx/2024-04/14/c_1130109114.htm"
VIDEO_URL = "https://www.12371.cn/2026/09/25/VIDE1790319624153700.shtml"
FIXTURES = Path(__file__).resolve().parent  # 样张平铺在 tests/，见 conftest 的说明


class _Resp:
    """只喂本地 HTML 的假响应，接口对齐 net.Response。"""

    def __init__(self, html, url):
        self.url = url
        self.status = 200
        self.raw = html.encode("utf-8")
        self.headers = {"content-type": "text/html; charset=utf-8"}
        self.encoding = "utf-8"
        self.bytes_len = len(self.raw)

    def text(self):
        return self.raw.decode("utf-8")


class _Fetcher:
    def __init__(self, pages):
        self.pages = pages
        self.requested = []

    def get(self, url, referer=None, site=None, timeout=None, retries=None, headers=None):
        self.requested.append(url)
        return _Resp(self.pages[url], url)


def _article_tree(fixture_html):
    return dom.parse(fixture_html("fixture_article.html"), ARTICLE_URL)


def _source(site_cfg, pages):
    cfg = {"sites": {"demo": site_cfg}}
    return HtmlSource(fetcher=_Fetcher(pages), site_id="demo", config=cfg)


# ------------------------------------------------------------------ 标题


def test_title_strips_site_and_column_suffix(fixture_html):
    assert dom.extract_title(_article_tree(fixture_html)) == "高质量开展党纪学习教育"


def test_clean_title_handles_dashes_and_highlight_tags():
    raw = "推动<em>党纪学习教育</em>走深走实————要闻——中央纪委国家监委网站"
    assert dom.clean_title(raw) == "推动党纪学习教育走深走实"


def test_clean_title_keeps_a_title_ending_with_a_real_word():
    assert dom.clean_title("中国共产党纪律处分条例") == "中国共产党纪律处分条例"


# ------------------------------------------------------------------ 日期


def test_date_prefers_meta_over_body_history_dates():
    """党史正文里满是"1927年4月5日"，扫全文必错，只能信元数据和日期栏。"""
    html = ("<html><body><div class='info'>发布时间：2024-03-01</div>"
            "<p>1927年4月5日，中共中央机关迁往武汉。</p></body></html>")
    tree = dom.parse(html, "http://www.dangjian.cn/ds/detail.html")
    assert dom.extract_date(tree, tree.raw, url="http://www.dangjian.cn/ds/detail.html") == "2024-03-01"


def test_date_never_falls_back_to_a_pre_1990_date():
    html = "<html><body><p>1927年4月5日，中共中央机关迁往武汉。</p></body></html>"
    tree = dom.parse(html, "http://www.dangjian.cn/ds/detail.html")
    assert dom.extract_date(tree, tree.raw, url="http://www.dangjian.cn/ds/detail.html") == ""


def test_date_from_url_shapes():
    assert dom.date_from_url(ARTICLE_URL) == "2024-04-14"
    assert dom.date_from_url(VIDEO_URL) == "2026-09-25"
    assert dom.date_from_url("https://www.ccdi.gov.cn/bqsm/202004/t20200426_17825.html") == "2020-04-26"
    assert dom.date_from_url("https://www.people.com.cn/n1/index.html") == ""
    # gov.cn 路径里只有年+月，缺"日"就不许拼一个出来——宁缺，回落到页面日期栏或人工核实
    assert dom.date_from_url("https://www.gov.cn/zhengce/202401/content_6925678.htm") == ""


# ------------------------------------------------------------------ 正文


def test_body_selector_skips_navigation_and_keeps_paragraphs(fixture_html):
    body, matched = _extract_body(_article_tree(fixture_html), [".content"])
    paras = body.paragraphs()
    assert matched == ".content" and len(paras) >= 4
    joined = "\n".join(paras)
    assert "原原本本学" in joined and "设为首页" not in joined and "登录" not in joined


def test_body_falls_back_to_largest_block_when_selectors_miss(fixture_html):
    body, matched = _extract_body(_article_tree(fixture_html), [".not_exists"])
    assert body is not None and "原原本本学" in "\n".join(body.paragraphs())
    assert matched.startswith("auto:"), "兜底要说明自己是兜底，便于事后查配置"


def test_relative_image_urls_are_absolute_and_alt_kept(fixture_html):
    body, _ = _extract_body(_article_tree(fixture_html), [".content"])
    assert dom.iter_images(body) == [{"url": "http://www.qstheory.cn/p1.jpg", "alt": "会议现场"}]


# ------------------------------------------------------------------ 出处


def test_meta_origin_uses_the_site_name_not_the_slogan(fixture_html):
    assert _meta_origin(_article_tree(fixture_html)) == "求是网"


def test_meta_origin_rejects_slogan_from_video_page(fixture_html):
    tree = dom.parse(fixture_html("fixture_video_page.html"), VIDEO_URL)
    assert _meta_origin(tree) == "", "og:site_name 冒标语时必须退回站名，不能把标语当出处"


# ------------------------------------------------------------------ 列表页


def test_nav_titles_are_filtered_out_of_channel_lists():
    html = ('<html><body><div class="list">'
            '<a href="/2024-05-20/ARTI1.shtml">深入开展党纪学习教育</a>'
            '<a href="/2024-05-19/ARTI2.shtml">报刊导航</a>'
            '<a href="/">首页</a>'
            '<a href="/about.html">关于我们</a>'
            '</div></body></html>')
    tree = dom.parse(html, "https://www.cpcnews.cn/index.html")
    kept = [l["title"] for l in dom.links_matching(tree, r"\.shtml$")
            if _looks_like_article(l["url"], "www.cpcnews.cn") and not _NAV_TITLE.match(l["title"])]
    assert kept == ["深入开展党纪学习教育"]


# ------------------------------------------------------------------ 整页视频


def test_video_page_is_collected_as_a_link_clue_not_a_body(fixture_html):
    """视频页正文天生短（这里干脆没有），不能因为"没正文"就丢——链接要能进课件。"""
    src = _source({"name": "共产党员网", "host": "www.12371.cn",
                   "body_selectors": [".article", "#content"], "title_selectors": ["h2"]},
                  {VIDEO_URL: fixture_html("fixture_video_page.html")})
    item = src.fetch_article(VIDEO_URL, column="ds")
    assert item["kind"] == "video" and item["url"] == VIDEO_URL
    assert item["published"] == "2026-09-25"
    assert item["title"].startswith("系列节目《党史故事精粹》")
    assert not item["origin"], "假出处不许入库"
    assert is_thin(item) and item["content"] == "", "视频页只能当线索，不能直接进正文"
    assert item["images"], "封面图要保留，课件里可以用"
