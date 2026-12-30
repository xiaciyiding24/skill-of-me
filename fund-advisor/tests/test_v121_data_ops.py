# -*- coding: utf-8 -*-
"""v12.1 数据质量、实时净值与数据运维测试（全离线）。"""
from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from data_collection import live_fund_data as lfd
from data_collection.data_quality import audit


def test_parse_estimate_jsonp():
    text = 'jsonpgz({"fundcode":"001924","name":"华夏国企改革混合","jzrq":"2026-10-17",' \
           '"dwjz":"1.4150","gsz":"1.4210","gszzl":"0.42","gztime":"2026-10-20 14:55"});'
    data = lfd.parse_estimate_js(text, "001924")
    assert data["official_nav"] == 1.415
    assert data["estimated_nav"] == 1.421
    assert data["estimate_pct"] == 0.42
    assert data["quality"] == "estimated"


def test_parse_nav_history_sorts_and_validates():
    payload = {"Data": {"LSJZList": [
        {"FSRQ": "2026-10-20", "DWJZ": "1.4190", "LJJZ": "1.4190", "JZZZL": "0.28"},
        {"FSRQ": "2026-10-18", "DWJZ": "1.4150", "LJJZ": "1.4150", "JZZZL": "-0.12"},
        {"FSRQ": "2026-10-19", "DWJZ": "", "LJJZ": "1.4", "JZZZL": "0"},
    ]}}
    rows = lfd.parse_nav_history(payload)
    assert [r["date"] for r in rows] == ["2026-10-18", "2026-10-20"]
    assert rows[-1]["nav"] == 1.419


def test_parse_fund_page_official_nav():
    html = '''<title>华夏国企改革混合(001924)基金净值</title>
    <div class="fundDetail-tit"><div>华夏国企改革混合<span>(001924)</span></div></div>
    <dt><p><span><a href="#">单位净值</a></span> (</span>2026-10-20)</p></dt>
    <dd class="dataNums"><span class="ui-font-large ui-color-red ui-num">1.4190</span>
    <span class="ui-font-middle ui-color-red ui-num">0.28%</span></dd>'''
    data = lfd.parse_fund_page(html, "001924")
    assert data["name"] == "华夏国企改革混合"
    assert data["official_nav"] == 1.419
    assert data["nav_date"] == "2026-10-20"
    assert data["quality"] == "official_delayed"


def test_fetch_estimate_falls_back_to_page(monkeypatch):
    calls = {"n": 0}
    html = '''<title>测试基金(001924)</title><dt>单位净值</a> (</span>2026-10-20)</p></dt>
    <span class="ui-font-large ui-num">1.23</span><span class="ui-font-middle ui-num">0.5%</span>'''
    def fake_get(url, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise lfd.DataFetchError("fundgz unavailable")
        return html
    monkeypatch.setattr(lfd, "_http_get", fake_get)
    data = lfd.fetch_estimate("001924")
    assert data["official_nav"] == 1.23
    assert data["source"] == "天天基金 fund page"
    assert calls["n"] == 2


def test_refresh_nav_cache_writes_lineage(monkeypatch, tmp_path):
    records = [{"date": "2026-10-18", "nav": 1.1, "acc_nav": 1.1, "daily_pct": 0.1},
               {"date": "2026-10-20", "nav": 1.2, "acc_nav": 1.2, "daily_pct": 0.2}]
    monkeypatch.setattr(lfd, "fetch_nav_history", lambda code, days=120, timeout=12: records)
    class FakeCache:
        def store_nav_batch(self, code, rows):
            assert code == "001924" and len(rows) == 2
            return 2
        def get_stats(self):
            return {"total_records": 2}
    monkeypatch.setattr("data_collection.nav_cache.get_nav_cache", lambda: FakeCache())
    result = lfd.refresh_nav_cache(["001924"], days=30, data_dir=tmp_path)
    assert result["items"][0]["records_stored"] == 2
    lineage = json.loads((tmp_path / "live_nav_ingested.json").read_text(encoding="utf-8"))
    assert lineage["items"][0]["code"] == "001924"
    assert lineage["items"][0]["last_date"] == "2026-10-20"


def _write_min_dataset(base: Path):
    base.mkdir(parents=True, exist_ok=True)
    managers = [
        {"manager_id": "1", "name": "张三", "company_name": "测试基金",
         "current_fund_code": "000001", "last_updated": "2026-10-20"},
        {"manager_id": "2", "name": "李四", "company_name": "测试基金",
         "current_fund_code": "000002", "last_updated": "2026-10-20"},
    ]
    products = [
        {"code": "000001", "name": "测试基金A", "type": "混合型", "update": "2026-10-20"},
        {"code": "000002", "name": "测试基金B", "type": "债券型", "update": "2026-10-20"},
    ]
    companies = [{"name": "测试基金", "manager_count": 2, "manager_ids": ["1", "2"]}]
    holdings = {"h": [{"fc": "000001", "fn": "测试基金A", "mg": "张三", "co": "测试基金",
                       "ss": [["600000", "浦发银行", 5.0]]}],
                "m": {"count": 1, "quarter": "2026Q2", "asof": "2026-06-30"}}
    (base / "fund_managers_distilled.json").write_text(json.dumps(managers, ensure_ascii=False), encoding="utf-8")
    (base / "fund_products.json").write_text(json.dumps(products, ensure_ascii=False), encoding="utf-8")
    (base / "fund_companies_distilled.json").write_text(json.dumps(companies, ensure_ascii=False), encoding="utf-8")
    (base / "holdings_database.json").write_text(json.dumps(holdings, ensure_ascii=False), encoding="utf-8")
    (base / "manager_views.json").write_text(json.dumps({"000001": [{"views": "看好"}]}, ensure_ascii=False), encoding="utf-8")
    (base / "manager_news.json").write_text(json.dumps({"news": [{"title": "测试新闻"}]}, ensure_ascii=False), encoding="utf-8")


def test_audit_counts_and_cross_coverage(tmp_path):
    _write_min_dataset(tmp_path)
    result = audit(data_dir=tmp_path, write=True)
    assert result["counts"]["managers"] == 2
    assert result["counts"]["products"] == 2
    assert result["counts"]["holdings_funds"] == 1
    assert result["counts"]["views"] == 1
    assert result["counts"]["news"] == 1
    assert result["coverage"]["manager_current_fund_in_products_pct"] == 100.0
    assert result["coverage"]["holdings_fund_in_products_pct"] == 100.0
    assert (tmp_path / "data_quality.json").exists()
    assert result["score"] > 0


def test_audit_missing_core_is_unusable(tmp_path):
    (tmp_path / "fund_products.json").write_text("[]", encoding="utf-8")
    result = audit(data_dir=tmp_path, write=False)
    assert result["status"] == "unusable"
    assert any(i["severity"] == "error" and "缺少核心" in i["message"]
               for i in result["issues"])


def test_data_quality_cli_json(tmp_path):
    from data_collection import data_quality
    _write_min_dataset(tmp_path)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = data_quality.main(["--data-dir", str(tmp_path), "--json", "--no-write"])
    assert code == 0
    payload = json.loads(buf.getvalue())
    assert payload["counts"]["managers"] == 2


def test_data_cli_audit_via_package():
    import subprocess
    r = subprocess.run([sys.executable, "-m", "fund_advisor", "data", "audit", "--json", "--no-write"],
                       cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    payload = json.loads(r.stdout)
    assert payload["counts"]["managers"] > 0
    assert payload["schema"] == "fund-advisor/data-quality@1"


def test_fetch_all_managers_manager_code_regression(monkeypatch):
    """回归：manager_id 必须取 rec[0] 经理代码，不能误用 rec[2] 公司代码。"""
    from data_collection import full_data_refresh as fdr
    js = ('var returnjson= {data:['
          '["M001","张三","C001","公司A","000001","基金A","100","10%","000001","基金A","1亿","10%"],'
          '["M002","李四","C001","公司A","000002","基金B","200","20%","000002","基金B","2亿","20%"]'
          '], pages:1, records:2, curpage:1}')
    monkeypatch.setattr(fdr, "http_get", lambda *a, **k: js)
    monkeypatch.setattr(fdr.time, "sleep", lambda *_: None)
    monkeypatch.setattr(fdr, "save_json", lambda data, name, compress=False: ("/tmp/fake", 1))
    rows = fdr.fetch_all_managers()
    assert [r["manager_id"] for r in rows] == ["M001", "M002"]
    assert [r["company_id"] for r in rows] == ["C001", "C001"]
    assert [r["raw_id"] for r in rows] == ["M001", "M002"]
