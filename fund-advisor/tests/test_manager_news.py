# -*- coding: utf-8 -*-
"""v10.0 测试：经理新闻采集（manager_news_collector）"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


def test_classify_types():
    from data_collection.manager_news_collector import _classify
    assert _classify("张坤专访：谈谈白酒") == "访谈"
    assert _classify("关于基金经理变更的公告") == "公告"
    assert _classify("张坤最新调仓路径曝光") == "新闻"


def test_strip_html():
    from data_collection.manager_news_collector import _strip_html
    assert _strip_html("<a href='x'>标题</a>  <span>内容</span>") == "标题 内容"


def test_parse_manager_page_links(monkeypatch, tmp_path):
    """用合成 HTML 验证经理档案页解析（不联网；真实页面约 45KB，mock 需加长）"""
    from data_collection.manager_news_collector import ManagerNewsCollector, http_get
    html = """
    <html><body>
      <div class="news">
        <li><a href="https://fund.eastmoney.com/a/202608011234567.html">张坤最新调仓路径曝光</a><span class="time">08-01</span></li>
        <li><a href="https://fund.eastmoney.com/a/202607281111222.html">张坤访谈实录：谈消费板块投资机会</a></li>
        <li><a href="https://fund.eastmoney.com/a/202607201234567.html">随便一个不相关的链接标题</a></li>
      </div>
    </body></html>
    """ + "<!-- padding -->" * 500  # 真实档案页约 45KB，反爬壳页 <5KB 视为空
    monkeypatch.setattr("data_collection.manager_news_collector.http_get", lambda *a, **k: html)
    coll = ManagerNewsCollector()
    items = coll._fetch_from_manager_page(
        {"manager_id": "M001", "name": "张坤"})
    titles = [i["title"] for i in items]
    assert "张坤最新调仓路径曝光" in titles
    assert "张坤访谈实录：谈消费板块投资机会" in titles
    # 不相关标题被过滤
    assert "随便一个不相关的链接标题" not in titles
    # type 分类
    inter = next(i for i in items if "访谈" in i["title"])
    assert inter["type"] == "访谈"
    assert inter["manager_id"] == "M001"


def test_manager_page_stub_returns_empty(monkeypatch):
    """反爬壳页（<5KB）应返回空列表而非误报"""
    from data_collection.manager_news_collector import ManagerNewsCollector
    monkeypatch.setattr("data_collection.manager_news_collector.http_get",
                        lambda *a, **k: "<html>redirect stub</html>")
    coll = ManagerNewsCollector()
    assert coll._fetch_from_manager_page({"manager_id": "M001", "name": "张坤"}) == []


def test_search_api_parse(monkeypatch):
    """东财官方搜索 API（JSONP）解析：标题/URL/日期/类型/摘要"""
    from data_collection.manager_news_collector import ManagerNewsCollector
    jsonp = (
        'cb({"code":0,"hitsTotal":1000,"result":{"cmsArticleWebOld":['
        '{"title":"张坤最新调仓路径曝光，二季报仓位降至75%","date":"2026-08-13 17:34:56",'
        '"url":"http://fund.eastmoney.com/a/202608133840564293.html",'
        '"mediaName":"东方财富网","content":"这只基金于今年5月增聘两名基金经理"},'
        '{"title":"张坤专访：谈消费板块中长期机会","date":"2026-08-04 07:38:20",'
        '"url":"http://finance.eastmoney.com/a/202608043830274229.html",'
        '"mediaName":"东方财富网","content":"张坤表示…"},'
        '{"title":"普通股票新闻一则","date":"2026-08-01",'
        '"url":"http://x.eastmoney.com/a/1.html","mediaName":"X","content":""}'
        ']}});'
    )
    monkeypatch.setattr("data_collection.manager_news_collector.http_get", lambda *a, **k: jsonp)
    coll = ManagerNewsCollector()
    items = coll._fetch_from_search_api({"manager_id": "M001", "name": "张坤"})
    assert len(items) == 2  # 不相关标题被过滤
    first = items[0]
    assert first["title"].startswith("张坤最新调仓")
    assert first["url"].startswith("http://fund.eastmoney.com")
    assert first["date"] == "2026-08-13"
    assert first["type"] == "新闻"
    assert first["summary"]
    inter = next(i for i in items if "专访" in i["title"])
    assert inter["type"] == "访谈"


def test_search_api_bad_response(monkeypatch):
    """搜索 API 异常/空响应应返回空列表不崩"""
    from data_collection.manager_news_collector import ManagerNewsCollector
    monkeypatch.setattr("data_collection.manager_news_collector.http_get", lambda *a, **k: "")
    coll = ManagerNewsCollector()
    assert coll._fetch_from_search_api({"manager_id": "M001", "name": "张坤"}) == []
    monkeypatch.setattr("data_collection.manager_news_collector.http_get", lambda *a, **k: "not jsonp at all")
    assert coll._fetch_from_search_api({"manager_id": "M001", "name": "张坤"}) == []


def test_save_news_file(tmp_path):
    from data_collection.manager_news_collector import ManagerNewsCollector
    import fund_advisor_paths
    # save 用 DATA_DIR，这里 monkeypatch 模块级 DATA_DIR
    monkey_holder = {}
    orig = fund_advisor_paths.DATA_DIR
    try:
        fund_advisor_paths.DATA_DIR = tmp_path
        import data_collection.manager_news_collector as mnc
        mnc.DATA_DIR = tmp_path
        path = mnc.ManagerNewsCollector.save(
            [{"manager_id": "M001", "manager_name": "张坤", "title": "t",
              "date": "", "source": "s", "url": "", "type": "新闻"}],
            scanned=1)
        data = json.loads(tmp_path.joinpath("manager_news.json").read_text(encoding="utf-8"))
        assert data["meta"]["total"] == 1
        assert data["news"][0]["manager_name"] == "张坤"
        assert str(path).startswith(str(tmp_path))
    finally:
        fund_advisor_paths.DATA_DIR = orig


def test_load_managers_legacy_fallback(tmp_path, monkeypatch):
    """经理库缺失时应返回空列表而不崩（v10: 隔离真实数据目录）"""
    import fund_advisor_paths
    monkeypatch.setattr(fund_advisor_paths, "DATA_DIR", tmp_path)
    from data_collection.manager_news_collector import ManagerNewsCollector
    coll = ManagerNewsCollector()
    assert coll.load_managers() == []


def test_search_api_dict_wrapped_rows(monkeypatch):
    """v12.9: cmsArticleWebOld 被包成 {"list": [...]} 时仍应正常解析"""
    from data_collection.manager_news_collector import ManagerNewsCollector
    jsonp = ('cb({"result":{"cmsArticleWebOld":{"list":['
             '{"title":"张坤最新调仓路径曝光","date":"2026-12-01","url":"http://x/1.html",'
             '"mediaName":"X","content":"c"}]}}});')
    monkeypatch.setattr("data_collection.manager_news_collector.http_get", lambda *a, **k: jsonp)
    items = ManagerNewsCollector()._fetch_from_search_api({"manager_id": "M001", "name": "张坤"})
    assert len(items) == 1 and items[0]["title"] == "张坤最新调仓路径曝光"


def test_search_api_non_dict_rows_skipped(monkeypatch):
    """v12.9: 行列表混入字符串元素 / result 为字符串都不应崩（旧整批炸批根因）"""
    from data_collection.manager_news_collector import ManagerNewsCollector
    coll = ManagerNewsCollector()
    jsonp = ('cb({"result":{"cmsArticleWebOld":["bad", '
             '{"title":"张坤访谈实录","date":"2026-12-01","url":"http://x/2.html",'
             '"mediaName":"X","content":""}]}});')
    monkeypatch.setattr("data_collection.manager_news_collector.http_get", lambda *a, **k: jsonp)
    items = coll._fetch_from_search_api({"manager_id": "M001", "name": "张坤"})
    assert len(items) == 1 and items[0]["type"] == "访谈"
    monkeypatch.setattr("data_collection.manager_news_collector.http_get",
                        lambda *a, **k: 'cb({"result":"oops"});')
    assert coll._fetch_from_search_api({"manager_id": "M001", "name": "张坤"}) == []


def test_announcements_bad_shape(monkeypatch):
    """v12.9: 公告接口 Data 为 dict/混入字符串行时返回空而不崩"""
    from data_collection.manager_news_collector import ManagerNewsCollector
    coll = ManagerNewsCollector()
    mgr = {"manager_id": "M001", "name": "张坤", "current_fund_code": "005827"}
    monkeypatch.setattr("data_collection.manager_news_collector.http_get",
                        lambda *a, **k: '{"Data": {"oops": 1}}')
    assert coll._fetch_from_announcements(mgr) == []
    monkeypatch.setattr("data_collection.manager_news_collector.http_get",
                        lambda *a, **k: '{"Data": ["str-row"]}')
    assert coll._fetch_from_announcements(mgr) == []


def test_collect_isolates_bad_manager(monkeypatch):
    """v12.9: 单个经理采集异常不得丢弃整批已采结果"""
    import data_collection.manager_news_collector as mnc
    coll = mnc.ManagerNewsCollector(delay=0)
    managers = [{"manager_id": "M001", "name": "甲", "total_scale": "100亿"},
                {"manager_id": "M002", "name": "乙", "total_scale": "50亿"}]

    def fake_search(m, page_size=8):
        if m["name"] == "甲":
            raise AttributeError("'str' object has no attribute 'get'")
        return [{"manager_id": m["manager_id"], "manager_name": m["name"],
                 "title": "乙的基金新闻", "date": "2026-12-01", "source": "s",
                 "url": "", "type": "新闻", "summary": ""}]

    monkeypatch.setattr(coll, "_fetch_from_search_api", fake_search)
    monkeypatch.setattr(mnc, "http_get", lambda *a, **k: "")
    news = coll.collect(managers, with_search=False)
    assert len(news) == 1 and news[0]["manager_name"] == "乙"


def test_save_preserves_envelope(tmp_path, monkeypatch):
    """v12.9: 盘上已是文本信封时 save 必须保持信封（纯 ASCII 闸与体积预算）"""
    import fund_advisor_paths as fap
    import data_collection.manager_news_collector as mnc
    monkeypatch.setattr(mnc, "DATA_DIR", tmp_path)
    payload = {"news": [{"manager_id": "M001", "manager_name": "张坤", "title": "t",
                         "date": "", "source": "s", "url": "", "type": "新闻"}],
               "meta": {"total": 1}}
    fap.write_json_data(tmp_path / "manager_news.json", payload, pack=True)
    path = mnc.ManagerNewsCollector.save(payload["news"], scanned=1)
    raw = path.read_bytes()
    assert raw.isascii() and b'"_enc"' in raw[:64]
    back = fap.load_json_data(path, use_cache=False)
    assert back["meta"]["total"] == 1 and back["news"][0]["manager_name"] == "张坤"
