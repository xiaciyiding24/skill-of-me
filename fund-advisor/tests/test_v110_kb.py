# -*- coding: utf-8 -*-
"""test_v110_kb.py — v11.0.0 知识库互联回归测试（全离线）

覆盖：
  1. watchlist 目标产品池（增删改查/幂等/校验/优先级排序/富化）
  2. portfolio_store 组合录入（建删/加减仓/权重校验/现金余量/富化）
  3. kb_render 渲染（基金卡片/组合/目标产品/MOC + 降级诚实标注）
  4. 本地适配器写入+读回 roundtrip（markdown/obsidian/json/csv/sqlite）
  5. 联网适配器幂等与错误映射（ima/yuque/siyuan/flomo，monkeypatch 打桩）
  6. kb_sync 目标管理/失败隔离/空库护栏
  7. kb_reader 解析（frontmatter/持仓表/目标产品行）+ 组合导入闭环
  8. MCP v11.0 新工具直接调用 + 工具数 77（v12.2 起）
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


# ---------------------------------------------------------------- 测试夹具
def _seed_dir(tmp_path: Path) -> Path:
    """铺最小数据集（产品/经理/重仓/观点），返回数据目录。"""
    (tmp_path / "fund_products.json").write_text(json.dumps({
        "_f": ["code", "name", "type", "pinyin", "update"],
        "c": [["001924", "017424", "110022"],
              ["华夏国企改革混合", "易方达测试股票", "易方达消费行业"],
              ["混合型", "股票型", "混合型"], ["", "", ""], ["2026-08-31"] * 3],
        "m": {"count": 3}}, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "fund_managers_distilled.json").write_text(json.dumps({
        "_f": "c",
        "c": ["manager_id", "name", "company_name", "current_fund_code",
              "current_fund_name", "tenure_years", "total_scale", "investment_style"],
        "d": [["80000222", "艾邦妮", "华夏基金", "001924", "华夏国企改革混合",
               4.0, "2.93亿元", "均衡型"]],
        "m": {}}, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "holdings_database.json").write_text(json.dumps({
        "h": [{"fc": "001924", "fn": "华夏国企改革混合", "mg": "艾邦妮", "co": "华夏基金",
               "ss": [["600000", "浦发银行", 5.0], ["600036", "招商银行", 4.0]]}],
        "m": {"quarter": "2026Q2", "asof": "2026-06-30"}}, ensure_ascii=False),
        encoding="utf-8")
    (tmp_path / "manager_views.json").write_text(json.dumps({
        "views": [{"fund_code": "001924", "manager_name": "艾邦妮", "quarter": "2026Q2",
                   "report_date": "2026-08-20", "views": "看好下半年国企改革主线机会"}],
        "meta": {"quarter": "2026Q2"}}, ensure_ascii=False), encoding="utf-8")
    return tmp_path


@pytest.fixture()
def kb_env(tmp_path, monkeypatch):
    """种子数据目录 + 知识库包模块 + 渲染缓存隔离。"""
    d = _seed_dir(tmp_path)
    from knowledge_base import kb_render
    monkeypatch.setattr(kb_render, "_holdings_cache", {})
    return d


# ══ 1. watchlist ═══════════════════════════════════════════════════

def test_watchlist_add_enrich(kb_env):
    from knowledge_base import watchlist as wl
    r = wl.add_item("1924", note="主题", tags=["主动权益"], priority="高", data_dir=kb_env)
    assert r["success"] and r["action"] == "added"
    assert r["item"]["fund_code"] == "001924"  # zfill 补齐
    assert r["item"]["fund_name"] == "华夏国企改革混合"  # 自动反查


def test_watchlist_add_idempotent_update(kb_env):
    from knowledge_base import watchlist as wl
    wl.add_item("001924", note="旧备注", data_dir=kb_env)
    r = wl.add_item("001924", note="新备注", tags=["红利"], data_dir=kb_env)
    assert r["action"] == "updated" and r["total"] == 1
    items = wl.list_items(data_dir=kb_env)
    assert items[0]["note"] == "新备注" and items[0]["tags"] == ["红利"]


def test_watchlist_validation(kb_env):
    from knowledge_base import watchlist as wl
    assert not wl.add_item("abc", data_dir=kb_env)["success"]
    assert not wl.add_item("1234567", data_dir=kb_env)["success"]  # 超 6 位
    r = wl.add_item("12345", data_dir=kb_env)  # 纯数字短码自动补齐 012345
    assert r["success"] and r["item"]["fund_code"] == "012345"
    r = wl.add_item("000001", priority="超高", data_dir=kb_env)
    assert r["success"] and r["item"]["priority"] == "中"  # 非法优先级回落


def test_watchlist_remove_update_clear(kb_env):
    from knowledge_base import watchlist as wl
    wl.add_item("001924", data_dir=kb_env)
    assert not wl.remove_item("999999", data_dir=kb_env)["success"]
    r = wl.update_item("001924", alert_below=1.2, data_dir=kb_env)
    assert r["success"] and r["item"]["alert_below"] == 1.2
    assert not wl.update_item("999999", data_dir=kb_env)["success"]
    assert wl.clear(data_dir=kb_env)["cleared"] == 1
    assert wl.summary(data_dir=kb_env)["count"] == 0


def test_watchlist_priority_sort_and_view_enrich(kb_env):
    from knowledge_base import watchlist as wl
    wl.add_item("110022", priority="低", data_dir=kb_env)
    wl.add_item("001924", priority="高", data_dir=kb_env)
    items = wl.list_items(enrich=True, data_dir=kb_env)
    assert items[0]["fund_code"] == "001924"  # 高优先级在前
    assert items[0]["latest_view"]["quarter"] == "2026Q2"  # 观点富化
    assert items[1]["latest_view"] is None


# ══ 2. portfolio_store ═════════════════════════════════════════════

def test_portfolio_create_and_enrich(kb_env):
    from knowledge_base import portfolio_store as ps
    r = ps.create_portfolio("养老组合", [
        {"fund_code": "001924", "weight": 40},
        {"fund_code": "017424", "weight": 30}], note="长期", data_dir=kb_env)
    assert r["success"] and abs(r["cash_weight"] - 30) < 1e-6
    pf = ps.get_portfolio("养老组合", data_dir=kb_env)
    assert pf["positions"][0]["fund_name"] == "华夏国企改革混合"
    assert pf["positions"][0]["latest_view_quarter"] == "2026Q2"
    assert abs(pf["invested_weight"] - 70) < 1e-6


def test_portfolio_validation(kb_env):
    from knowledge_base import portfolio_store as ps
    assert not ps.create_portfolio("", [], data_dir=kb_env)["success"]
    assert not ps.create_portfolio("X", [{"fund_code": "abc", "weight": 10}],
                                   data_dir=kb_env)["success"]
    assert not ps.create_portfolio("X", [{"fund_code": "000001", "weight": 60},
                                         {"fund_code": "000002", "weight": 50}],
                                   data_dir=kb_env)["success"]  # 合计超 100
    assert not ps.create_portfolio("X", [{"fund_code": "000001", "weight": 30},
                                         {"fund_code": "000001", "weight": 20}],
                                   data_dir=kb_env)["success"]  # 重复代码
    assert not ps.create_portfolio("X", [{"fund_code": "000001", "weight": 0}],
                                   data_dir=kb_env)["success"]  # 零权重


def test_portfolio_name_conflict_and_delete(kb_env):
    from knowledge_base import portfolio_store as ps
    ps.create_portfolio("养老", [], data_dir=kb_env)
    assert not ps.create_portfolio("养老", [], data_dir=kb_env)["success"]
    assert not ps.delete_portfolio("不存在", data_dir=kb_env)["success"]
    assert ps.delete_portfolio("养老", data_dir=kb_env)["success"]
    assert ps.list_portfolios(data_dir=kb_env) == []


def test_portfolio_position_idempotent(kb_env):
    from knowledge_base import portfolio_store as ps
    ps.create_portfolio("养老", [{"fund_code": "001924", "weight": 40}], data_dir=kb_env)
    r = ps.add_position("养老", "001924", 50, data_dir=kb_env)  # 同码=调权重
    assert r["success"] and r["action"] == "updated"
    pf = ps.get_portfolio("养老", data_dir=kb_env)
    assert len(pf["positions"]) == 1 and pf["positions"][0]["weight"] == 50
    assert not ps.add_position("养老", "000001", 60, data_dir=kb_env)["success"]  # 超100
    assert ps.remove_position("养老", "001924", data_dir=kb_env)["success"]
    assert not ps.remove_position("养老", "001924", data_dir=kb_env)["success"]


# ══ 3. kb_render ═══════════════════════════════════════════════════

def test_render_fund_card_full(kb_env):
    from knowledge_base import kb_render
    card = kb_render.fund_card("001924", kb_env)
    assert not card["degraded"]
    assert card["manager"]["name"] == "艾邦妮"
    assert card["view"]["quarter"] == "2026Q2"
    md = kb_render.render_fund_card_md(card)
    assert "type: fund-card" in md and "code: 001924" in md
    assert "浦发银行" in md and "国企改革主线" in md
    assert "degraded: false" in md


def test_render_fund_card_degraded(kb_env):
    from knowledge_base import kb_render
    card = kb_render.fund_card("999999", kb_env)
    assert card["degraded"]
    md = kb_render.render_fund_card_md(card)
    assert "本地库未收录" in md and "degraded: true" in md


def test_render_portfolio_and_watchlist(kb_env):
    from knowledge_base import kb_render, portfolio_store as ps, watchlist as wl
    ps.create_portfolio("养老", [{"fund_code": "001924", "weight": 40}], data_dir=kb_env)
    pmd = kb_render.render_portfolio_md(ps.get_portfolio("养老", data_dir=kb_env), kb_env)
    assert "type: portfolio" in pmd and "| 001924 | 华夏国企改革混合 | 40.00 |" in pmd
    assert "现金/货币 60.0%" in pmd
    wl.add_item("001924", note="主题", tags=["红利"], data_dir=kb_env)
    wmd = kb_render.render_watchlist_md(wl.list_items(data_dir=kb_env), kb_env)
    assert "type: watchlist" in wmd
    assert "- [ ] 001924 华夏国企改革混合｜中｜主题 #红利" in wmd


# ══ 4. 本地适配器 roundtrip ════════════════════════════════════════

def _setup_kb(kb_env):
    """目标产品+组合+三类本地目标+同步，返回 (data_dir, paths)。"""
    from knowledge_base import watchlist as wl, portfolio_store as ps, kb_sync
    wl.add_item("001924", note="主题", tags=["红利"], priority="高", data_dir=kb_env)
    ps.create_portfolio("养老组合", [{"fund_code": "001924", "weight": 40},
                                     {"fund_code": "017424", "weight": 30}],
                        data_dir=kb_env)
    paths = {"markdown": str(kb_env / "kb_md"), "obsidian": str(kb_env / "kb_ob"),
             "json": str(kb_env / "kb_json"), "csv": str(kb_env / "kb_csv"),
             "sqlite": str(kb_env / "kb.db")}
    for t, p in paths.items():
        assert kb_sync.add_target(f"t_{t}", t, p, data_dir=kb_env)["success"]
    r = kb_sync.sync(data_dir=kb_env)
    assert r["success"] and len(r["ok"]) == 5
    return kb_env, paths


@pytest.mark.parametrize("t", ["markdown", "obsidian"])
def test_roundtrip_markdown_family(kb_env, t):
    from knowledge_base import kb_reader
    d, paths = _setup_kb(kb_env)
    tgt = {"name": "x", "type": t, "path": paths[t]}
    rf = kb_reader.read_fund_card("001924", tgt)
    assert rf["success"] and rf["card"]["manager"] == "艾邦妮"
    assert [s["stock_code"] for s in rf["card"]["top_holdings"]] == ["600000", "600036"]
    assert "国企改革主线" in rf["card"]["view_snippet"]
    rp = kb_reader.read_portfolio("养老组合", tgt)
    assert rp["success"] and len(rp["portfolio"]["positions"]) == 2
    assert rp["portfolio"]["positions"][0]["weight"] == 40
    rw = kb_reader.read_watchlist(tgt)
    assert rw["items"][0]["priority"] == "高" and rw["items"][0]["tags"] == ["红利"]
    s = kb_reader.search_kb("华夏", tgt)
    assert s["success"] and any("001924" in h["title"] for h in s["hits"])


def test_roundtrip_json_csv_sqlite(kb_env):
    from knowledge_base import kb_reader
    d, paths = _setup_kb(kb_env)
    rj = kb_reader.read_fund_card("001924", {"name": "j", "type": "json",
                                             "path": paths["json"]})
    assert rj["success"] and rj["card"]["name"] == "华夏国企改革混合"
    rc = kb_reader.read_fund_card("001924", {"name": "c", "type": "csv",
                                             "path": paths["csv"]})
    assert rc["success"] and rc["card"]["name"] == "华夏国企改革混合"
    rw = kb_reader.read_watchlist({"name": "c", "type": "csv", "path": paths["csv"]})
    assert rw["items"][0]["tags"] == ["红利"]
    rcp = kb_reader.read_portfolio("养老组合", {"name": "c", "type": "csv",
                                              "path": paths["csv"]})
    assert rcp["success"] and len(rcp["portfolio"]["positions"]) == 2
    tgt = {"name": "s", "type": "sqlite", "path": paths["sqlite"]}
    rs = kb_reader.read_fund_card("001924", tgt)
    assert rs["success"] and rs["card"]["manager"] == "艾邦妮"
    rp = kb_reader.read_portfolio("养老组合", tgt)
    assert rp["success"] and len(rp["portfolio"]["positions"]) == 2
    rw = kb_reader.read_watchlist(tgt)
    assert rw["success"] and rw["items"][0]["fund_code"] == "001924"
    ss = kb_reader.search_kb("001924", tgt)
    assert ss["success"] and ss["hits"]


def test_obsidian_moc_and_wikilinks(kb_env):
    d, paths = _setup_kb(kb_env)
    moc = (Path(paths["obsidian"]) / "基金顾问MOC.md").read_text(encoding="utf-8")
    assert "[[001924-华夏国企改革混合]]" in moc and "[[养老组合]]" in moc
    # markdown 目标是普通链接
    moc_md = (Path(paths["markdown"]) / "基金顾问MOC.md").read_text(encoding="utf-8")
    assert "](基金卡片/001924-华夏国企改革混合.md)" in moc_md


def test_import_portfolio_from_kb(kb_env):
    from knowledge_base import kb_reader
    d, paths = _setup_kb(kb_env)
    r = kb_reader.import_portfolio_from_kb(
        "养老组合", {"name": "m", "type": "markdown", "path": paths["markdown"]},
        data_dir=kb_env, save_as="导入组合")
    assert r["success"] and len(r["portfolio"]["positions"]) == 2
    assert r["portfolio"]["positions"][0]["fund_name"] == "华夏国企改革混合"


def test_read_unsupported_and_missing(kb_env):
    from knowledge_base import kb_reader
    r = kb_reader.read_fund_card("001924", {"name": "n", "type": "notion"})
    assert not r["success"] and "不支持读回" in r["error"]
    r = kb_reader.read_fund_card("001924", {"name": "m", "type": "markdown",
                                            "path": str(kb_env / "empty")})
    assert not r["success"]


# ══ 5. 联网适配器（打桩） ══════════════════════════════════════════

def _bundle(kb_env):
    from knowledge_base import kb_sync
    return kb_sync.build_bundle(["funds", "portfolios", "watchlist"],
                                fund_codes=["001924"], data_dir=kb_env)


def test_ima_idempotent_and_chunk(kb_env, monkeypatch):
    from knowledge_base import ima_client, kb_adapters
    posts = []

    class FakeClient:
        def __init__(self):
            self.store = {}

        def write_note(self, title, md, prev=None, today=None, folder_id=None):
            prev = prev or {}
            h = self.hash(md)
            if prev.get("hash") == h:
                return "unchanged", prev["note_id"], h
            if prev.get("note_id"):
                return "updated", prev["note_id"], h
            nid = f"note-{len(self.store)}"
            self.store[nid] = md
            return "created", nid, h

        @staticmethod
        def hash(md):
            import hashlib
            return hashlib.md5(md.encode()).hexdigest()

    monkeypatch.setattr(ima_client, "ImaClient", FakeClient)
    sm = {}
    tgt = {"name": "ima", "type": "ima", "options": {}}
    out1 = kb_adapters.sync_ima(tgt, _bundle(kb_env), sm)
    assert all(o.startswith("created") for o in out1)
    out2 = kb_adapters.sync_ima(tgt, _bundle(kb_env), sm)
    assert all(o.startswith("unchanged") for o in out2)  # 幂等：二次同步不重复写
    assert "notes" in sm["ima"]


def test_ima_client_write_note_semantics():
    """write_note：未变跳过 / 变更追加更新段 / 超长分块。"""
    from knowledge_base import ima_client
    c = ima_client.ImaClient.__new__(ima_client.ImaClient)  # 绕过凭证
    calls = []
    c.import_doc = lambda title, content, folder_id=None: calls.append(
        ("import", len(content))) or "n1"
    c.append_doc = lambda nid, content: calls.append(("append", len(content))) or nid
    a, nid, h = c.write_note("T", "正文")
    assert a == "created" and nid == "n1"
    a, _, _ = c.write_note("T", "正文", {"note_id": "n1", "hash": h})
    assert a == "unchanged"
    a, _, _ = c.write_note("T", "新正文", {"note_id": "n1", "hash": h})
    assert a == "updated" and calls[-1][0] == "append"
    long_md = "x" * (ima_client.NOTE_CHUNK * 2 + 5)
    calls.clear()
    a, _, _ = c.write_note("T", long_md)
    assert a == "created" and len(calls) == 3  # 1 import + 2 append 分块


def test_ima_error_mapping(monkeypatch):
    from knowledge_base import ima_client, kb_http
    monkeypatch.setenv("IMA_OPENAPI_CLIENTID", "cid")
    monkeypatch.setenv("IMA_OPENAPI_APIKEY", "key")
    c = ima_client.ImaClient(pace=0)
    monkeypatch.setattr(kb_http, "post_json",
                        lambda *a, **k: (200, {"code": 20002, "msg": "限频"}))
    with pytest.raises(ima_client.ImaError) as ei:
        c.post("openapi/note/v1/import_doc", {})
    assert ei.value.kind == "rate"
    monkeypatch.setattr(kb_http, "post_json",
                        lambda *a, **k: (200, {"code": 20004, "msg": "鉴权失败"}))
    with pytest.raises(ima_client.ImaError) as ei:
        c.post("x", {})
    assert ei.value.kind == "auth"
    monkeypatch.setattr(kb_http, "post_json",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
    with pytest.raises(ima_client.ImaError) as ei:
        c.post("x", {})
    assert ei.value.kind == "network"


def test_yuque_siyuan_flomo_idempotent(kb_env, monkeypatch):
    from knowledge_base import kb_adapters, kb_http
    monkeypatch.setenv("YUQUE_TOKEN", "t")
    calls = {"post": 0, "put": 0}
    monkeypatch.setattr(kb_http, "post_json",
                        lambda *a, **k: calls.__setitem__("post", calls["post"] + 1)
                        or (200, {"data": {"slug": "s1"}}))
    monkeypatch.setattr(kb_http, "put_json",
                        lambda *a, **k: calls.__setitem__("put", calls["put"] + 1)
                        or (200, {}))
    tgt = {"name": "yq", "type": "yuque", "options": {"repo": "u/repo"}}
    sm = {}
    b = _bundle(kb_env)
    kb_adapters.sync_yuque(tgt, b, sm)
    n_post = calls["post"]
    assert n_post > 0 and calls["put"] == 0
    out = kb_adapters.sync_yuque(tgt, b, sm)  # 二次：全部 unchanged
    assert all(o.startswith("unchanged") for o in out)
    assert calls["post"] == n_post and calls["put"] == 0

    # siyuan
    monkeypatch.setattr(kb_http, "post_json",
                        lambda *a, **k: (200, {"code": 0, "data": "doc1"}))
    tgt_sy = {"name": "sy", "type": "siyuan", "options": {"notebook": "nb"}}
    sm2 = {}
    out = kb_adapters.sync_siyuan(tgt_sy, b, sm2)
    assert any(o.startswith("created") for o in out)
    out = kb_adapters.sync_siyuan(tgt_sy, b, sm2)
    assert all(o.startswith("unchanged") for o in out)

    # flomo
    sent = []
    monkeypatch.setattr(kb_http, "post_json",
                        lambda url, body=None, **k: sent.append(body) or (200, {"code": 0}))
    monkeypatch.setenv("FLOMO_WEBHOOK", "https://flomoapp.com/iwh/xxx")
    tgt_f = {"name": "fl", "type": "flomo", "options": {}}
    sm3 = {}
    out = kb_adapters.sync_flomo(tgt_f, b, sm3)
    assert any(o.startswith("sent") for o in out)
    n = len(sent)
    out = kb_adapters.sync_flomo(tgt_f, b, sm3)
    assert all(o.startswith("unchanged") for o in out) and len(sent) == n
    # 基金不逐只推送：只有 watchlist+组合+目录卡
    keys = [k for k in sm3["fl"]["memos"]]
    assert "fund-index" in keys and not any(k.startswith("fund:001924") for k in keys)


def test_notion_missing_config(kb_env, monkeypatch):
    from knowledge_base import kb_adapters
    monkeypatch.delenv("NOTION_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="NOTION_TOKEN"):
        kb_adapters.sync_notion({"name": "n", "type": "notion", "options": {}},
                                _bundle(kb_env), {})


def test_yuque_missing_repo(kb_env, monkeypatch):
    from knowledge_base import kb_adapters
    monkeypatch.setenv("YUQUE_TOKEN", "t")
    with pytest.raises(RuntimeError, match="repo"):
        kb_adapters.sync_yuque({"name": "y", "type": "yuque", "options": {}},
                               _bundle(kb_env), {})


# ══ 6. kb_sync 引擎 ════════════════════════════════════════════════

def test_sync_target_management(kb_env):
    from knowledge_base import kb_sync
    assert not kb_sync.add_target("", "markdown", "/tmp/x", data_dir=kb_env)["success"]
    assert not kb_sync.add_target("x", "badtype", "/tmp/x", data_dir=kb_env)["success"]
    assert not kb_sync.add_target("x", "markdown", "", data_dir=kb_env)["success"]  # 缺路径
    assert kb_sync.add_target("x", "ima", data_dir=kb_env)["success"]  # 联网类型免路径
    assert not kb_sync.add_target("x", "ima", data_dir=kb_env)["success"]  # 重名
    assert len(kb_sync.list_targets(data_dir=kb_env)) == 1
    assert kb_sync.list_targets(data_dir=kb_env)[0]["net"] is True
    assert kb_sync.remove_target("x", data_dir=kb_env)["success"]
    assert not kb_sync.remove_target("x", data_dir=kb_env)["success"]


def test_sync_failure_isolation(kb_env, monkeypatch):
    """单个目标失败不影响其它目标，且 sync_state 仍落盘。"""
    from knowledge_base import kb_sync, watchlist as wl
    wl.add_item("001924", data_dir=kb_env)
    kb_sync.add_target("好目标", "markdown", str(kb_env / "ok"), data_dir=kb_env)
    kb_sync.add_target("坏目标", "notion", data_dir=kb_env)  # 无 token 必败
    monkeypatch.delenv("NOTION_TOKEN", raising=False)
    r = kb_sync.sync(data_dir=kb_env)
    assert r["ok"] == ["好目标"] and r["failed"] == ["坏目标"]
    assert "NOTION_TOKEN" in r["details"]["坏目标"][0]
    st = kb_sync.load_state(kb_env)
    assert st["last_sync"]  # 有成功者即刷新


def test_sync_empty_guard(kb_env):
    from knowledge_base import kb_sync
    kb_sync.add_target("空库", "markdown", str(kb_env / "empty"), data_dir=kb_env)
    r = kb_sync.sync(data_dir=kb_env)  # 无目标产品/组合/指定代码
    assert not r["success"] and "没有可同步的内容" in r["error"]
    r = kb_sync.sync(target="不存在", fund_codes=["001924"], data_dir=kb_env)
    assert not r["success"] and "未找到目标" in r["error"]
    r = kb_sync.sync(what=["bad"], data_dir=kb_env)
    assert not r["success"] and "未知 what" in r["error"]


def test_sync_what_subset_and_fund_filter(kb_env):
    from knowledge_base import kb_sync, watchlist as wl
    wl.add_item("001924", data_dir=kb_env)
    kb_sync.add_target("子集", "markdown", str(kb_env / "sub"), data_dir=kb_env)
    r = kb_sync.sync(what=["funds"], fund_codes=["110022"], data_dir=kb_env)
    assert r["success"]
    base = kb_env / "sub"
    assert (base / "基金卡片" / "110022-易方达消费行业.md").exists()
    assert (base / "基金卡片" / "001924-华夏国企改革混合.md").exists()  # 目标产品并入
    assert not (base / "组合").exists()  # what 子集未含 portfolios


# ══ 7. 解析器边界 ══════════════════════════════════════════════════

def test_parse_frontmatter_edge():
    from knowledge_base import kb_reader
    meta, body = kb_reader.parse_frontmatter("---\ntype: x\ntags:\n  - a\n  - b\n---\n正文")
    assert meta == {"type": "x", "tags": ["a", "b"]} and body == "正文"
    meta, body = kb_reader.parse_frontmatter("没有frontmatter")
    assert meta == {} and body == "没有frontmatter"
    meta, _ = kb_reader.parse_frontmatter('---\nname: "含:冒号"\n---\nx')
    assert meta["name"] == "含:冒号"


def test_parse_portfolio_md_dirty_lines():
    from knowledge_base import kb_reader
    md = ("---\ntype: portfolio\nname: 测试\n---\n# x\n"
          "| 基金代码 | 基金名称 | 权重% | 备注 |\n|---|---|---|---|\n"
          "| 001924 | 华夏国企改革混合 | 40.00 | 核心 |\n"
          "| — | （空仓） | 0.00 | |\n| 非代码 | x | 1 | |\n")
    pf = kb_reader.parse_portfolio_md(md)
    assert pf["name"] == "测试" and len(pf["positions"]) == 1
    assert pf["positions"][0]["fund_code"] == "001924"


# ══ 8. MCP 工具 ════════════════════════════════════════════════════

def _require_server():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import mcp_server
    if not hasattr(mcp_server, "server"):
        pytest.skip("mcp 包未安装，server 对象不可用（优雅降级模式）")
    return mcp_server


def test_mcp_v110_tools_registered():
    mcp_server = _require_server()
    tools = set(mcp_server.server._tool_manager._tools.keys())
    new = {"kb_add_target", "kb_list_targets", "kb_remove_target", "kb_sync",
           "kb_read_fund", "kb_read_portfolio", "kb_search",
           "import_portfolio_from_kb", "manage_watchlist", "get_watchlist",
           "manage_portfolio", "analyze_saved_portfolio"}
    assert new <= tools
    # v12.3: 工具只会增不会减，这里守住"不回退 + 声明数与实际注册数一致"，
    # 精确总数由 tests/test_v122_docs.py 的发布闸对账，避免每次加工具都要改历史用例。
    assert mcp_server.TOOL_COUNT >= 77
    assert len(tools) == mcp_server.TOOL_COUNT


def test_mcp_v110_tools_callable(tmp_path, monkeypatch):
    """v11.0 工具直接调用返回字符串；状态文件隔离到 tmp（不污染真实 data/）。"""
    mcp_server = _require_server()
    from knowledge_base import kb_sync, watchlist, portfolio_store
    # 把三个模块的持久化路径都指到 tmp
    monkeypatch.setattr(kb_sync, "DATA_DIR", tmp_path)
    monkeypatch.setattr(watchlist, "DATA_DIR", tmp_path)
    monkeypatch.setattr(portfolio_store, "DATA_DIR", tmp_path)
    assert isinstance(mcp_server.kb_list_targets(), str)
    assert "✅" in mcp_server.kb_add_target("测试库", "markdown", str(tmp_path / "kb"))
    assert "测试库" in mcp_server.kb_list_targets()
    assert "001924" in mcp_server.manage_watchlist("add", fund_code="001924", note="主题")
    assert "001924" in mcp_server.get_watchlist()
    assert "✅" in mcp_server.manage_portfolio(
        "create", name="测试组合",
        positions='[{"fund_code":"001924","weight":50}]')
    assert "测试组合" in mcp_server.manage_portfolio("list")
    assert isinstance(mcp_server.manage_portfolio("get", name="测试组合"), str)
    assert "同步完成" in mcp_server.kb_sync()
    assert "001924" in mcp_server.kb_read_fund("001924")
    assert "测试组合" in mcp_server.kb_read_portfolio("测试组合")
    assert isinstance(mcp_server.kb_search("001924"), str)
    assert isinstance(mcp_server.analyze_saved_portfolio("测试组合"), str)
    assert "导入" in mcp_server.import_portfolio_from_kb("测试组合", save_as="导入测试")
    assert "✅" in mcp_server.kb_remove_target("测试库")
    # 隔离验证：真实 data/ 无测试产物
    real_kb_state = ROOT / "data" / "kb_state.json"
    if real_kb_state.exists():
        targets = json.loads(real_kb_state.read_text(encoding="utf-8")).get("targets", [])
        assert not any(t.get("name") == "测试库" for t in targets), \
            "真实 data/kb_state.json 不应有测试目标残留"
