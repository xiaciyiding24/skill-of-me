# -*- coding: utf-8 -*-
"""test_v104_halfyear.py — v10.4.0 半年报适配 + 潜伏缺陷修复回归测试（全离线）

覆盖五组修复/守卫：
  1. holdings_history 兜底季度标签修复（旧实现 strftime('%YQ%m') 生成 '2026Q08' 非法标签）
  2. auto_updater.run_full_update 路径改用实例 data_dir（原硬编码全局 DATA_DIR）
  3. 2026 半年报报告期标签适配（view_collector/database_builder/report_parser 等）
  4. 真实数据报告期校验（占位骨架状态自动跳过）
  5. 交付守卫：零二进制残留 + 入口字节码防护
"""
from __future__ import annotations

import inspect
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
QUARTER_LABEL = re.compile(r'^\d{4}Q[1-4]$')


# ── 1. holdings_history 兜底季度标签修复 ──────────────────────────────

def _make_holdings_dir(tmp_path: Path, meta: dict | None):
    """构造最小持仓库（无 quarter 或指定 quarter）"""
    data = {
        'h': [{'fc': '000001', 'fn': '测试基金', 'mg': '张三', 'co': '测试公司',
               'ss': [['600000', '浦发银行', 5.0]]}],
        'm': meta if meta is not None else {'count': 1, 'type': 'holdings'},
    }
    (tmp_path / 'holdings_database.json').write_text(
        json.dumps(data, ensure_ascii=False), encoding='utf-8')
    return tmp_path


def test_archive_fallback_quarter_label_is_valid(tmp_path):
    """meta 无 quarter 时，兜底标签必须是合法季度格式（如 2026Q3），而非 '2026Q08'"""
    from data_collection.holdings_history import archive_current_holdings
    base = _make_holdings_dir(tmp_path, meta={'count': 1})  # 无 quarter 键
    archived = archive_current_holdings(data_dir=base)
    assert archived is not None
    stem = Path(archived).stem
    assert QUARTER_LABEL.match(stem), f"兜底季度标签非法: {stem}"


def test_archive_fallback_label_never_month_format(tmp_path):
    """旧 bug 形态（Q+两位月份）不得复现"""
    from data_collection.holdings_history import archive_current_holdings
    base = _make_holdings_dir(tmp_path, meta={})
    archived = archive_current_holdings(data_dir=base)
    assert archived is not None
    assert not re.match(r'^\d{4}Q\d{2}$', Path(archived).stem), \
        "兜底标签退化回月份拼接格式（如 2026Q08）"


def test_archive_respects_existing_quarter(tmp_path):
    """已有 quarter 标识时按原标签归档（与持仓库快照对齐）"""
    from data_collection.holdings_history import archive_current_holdings
    base = _make_holdings_dir(tmp_path, meta={'count': 1, 'quarter': '2026Q2',
                                              'asof': '2026-06-30'})
    archived = archive_current_holdings(data_dir=base)
    assert archived is not None
    assert Path(archived).stem == '2026Q2'


def test_archive_no_overwrite_existing_snapshot(tmp_path):
    """同季度快照已存在时不覆写（历史不可变）"""
    from data_collection.holdings_history import archive_current_holdings
    base = _make_holdings_dir(tmp_path, meta={'count': 1, 'quarter': '2026Q2'})
    assert archive_current_holdings(data_dir=base) is not None
    assert archive_current_holdings(data_dir=base) is None


# ── 2. auto_updater 自定义 data_dir 支持 ──────────────────────────────

def test_run_full_update_uses_instance_data_dir():
    """run_full_update 的持仓库/产品路径必须走 self.data_dir，不再硬编码全局 DATA_DIR"""
    src = (ROOT / 'scripts' / 'maintenance' / 'auto_updater.py').read_text(encoding='utf-8')
    assert "self.data_dir / 'holdings_database.json'" in src
    assert "self.data_dir / 'fund_products.json'" in src
    # 回归防护：不得再出现模块级 DATA_DIR 拼路径的用法
    assert "DATA_DIR / 'holdings_database.json'" not in src
    assert "DATA_DIR / 'fund_products.json'" not in src


def test_is_placeholder_holdings_detects_skeleton(tmp_path):
    """占位骨架（{"h":[]}）必须判为占位，触发重建而非误保留"""
    from maintenance.auto_updater import _is_placeholder_holdings
    p = tmp_path / 'holdings_database.json'
    p.write_text(json.dumps({'h': [], 'm': {}}), encoding='utf-8')
    assert _is_placeholder_holdings(p) is True
    p.write_text(json.dumps({'h': [{'fc': '000001'}], 'm': {}}), encoding='utf-8')
    assert _is_placeholder_holdings(p) is False


# ── 3. 2026 半年报报告期标签适配 ──────────────────────────────────────

def test_database_builder_maps_2026q2_to_halfyear_date(tmp_path):
    from data_collection.database_builder import DatabaseBuilder
    builder = DatabaseBuilder(data_dir=str(tmp_path))
    assert builder._quarter_to_date('2026Q2') == '2026-06-30'


def test_fetch_all_holdings_period_defaults_to_auto():
    """v12.2：报告期不再写死半年报，缺省按披露法规自动推算（quarter/asof=None）。"""
    from data_collection.full_data_refresh import fetch_all_holdings
    sig = inspect.signature(fetch_all_holdings)
    assert sig.parameters['quarter'].default is None
    assert sig.parameters['asof'].default is None
    assert 'funds' in sig.parameters  # 支持预排序的基金清单（季度全量驱动用）


def test_view_collector_prefers_latest_disclosed_reports():
    """观点采集报告期自适应：标签首位对应目标报告期，与持仓库口径同源"""
    vc = pytest.importorskip('data_collection.view_collector',
                             reason='需 requests/PyPDF2 可选依赖')
    from data_collection import report_period as rp
    target = rp.latest_completed_quarter()
    assert vc.TARGET_QUARTER == target
    assert vc.REPORT_TYPES_LABEL == rp.report_type_labels(target)
    assert rp.parse_title_quarter(vc.REPORT_TYPES_LABEL[0]) == target
    # 半年报/中期报告标题仍在白名单内（东财公告标题过滤）
    assert any(kw in ''.join(vc._INCLUDE_TITLE) for kw in ('中期报告', '半年报'))


def test_attach_url_prefers_fund_domain_with_fallback():
    """公告附件接口：基金专用域优先，stock 域为备用（实测 stock 域对基金公告限流）。
    用离线 fake session 验证：主域抛连接异常时自动降级到备用域。"""
    vc_mod = pytest.importorskip('data_collection.view_collector',
                                 reason='需 requests/PyPDF2 可选依赖')
    import threading

    class FakeResp:
        def json(self):
            return {'data': {'attach_list': [
                {'attach_url': 'https://pdf.dfcfw.com/pdf/H2_TEST.pdf'}]}}

    class FakeSession:
        """主域（fund）抛连接异常 → 验证自动降级到备用域（stock）"""
        def __init__(self):
            self.calls = []

        def get(self, url, params=None, timeout=None):
            self.calls.append(url)
            if 'np-cnotice-fund' in url:
                raise ConnectionError('Remote end closed connection')
            return FakeResp()

        def close(self):
            pass

    collector = vc_mod.ViewCollector(workers=1)
    fake = FakeSession()

    class _KeepLocal(threading.local):
        """阻止异常路径的会话重建删掉 fake（保证降级重试仍走 fake）"""
        def __delattr__(self, name):
            if name == 'session':
                return
            super().__delattr__(name)

    collector._local = _KeepLocal()
    collector._local.session = fake
    # monkeypatch time.sleep 加速测试（退避等待不真等）
    orig_sleep = vc_mod.time.sleep
    vc_mod.time.sleep = lambda _s: None
    try:
        url = collector._get_attach_url('AN_TEST')
    finally:
        vc_mod.time.sleep = orig_sleep
    assert url == 'https://pdf.dfcfw.com/pdf/H2_TEST.pdf'
    # 主域失败后降级到备用域并成功拿到附件；两域都被尝试过（优先顺序：fund 在前）
    assert fake.calls and 'np-cnotice-fund' in fake.calls[0]
    assert any('np-cnotice-stock' in c for c in fake.calls)


def test_scrub_page_furniture_variants():
    """PDF 页眉页脚剥除：带/不带「共 N 页」、被截断的「第9页共1」、紧贴页码的报告抬头都要剪掉，
    但正文里的《2026年第2季度报告》引用与「第 3 页」跨页拼接不能吃掉句子。"""
    vc_mod = pytest.importorskip('data_collection.view_collector',
                                 reason='需 requests/PyPDF2 可选依赖')
    scrub = vc_mod.ViewCollector._scrub_page_furniture
    # 尾部：抬头紧贴页码（截断态只剩「共1」）——真实记录里页码在段尾，前面已有整句
    assert scrub('回顾三季度，海外方面，美国经济继续呈现K型分化走势，经济增长主要由AI资本开支贡献。'
                 ' 工银瑞信薪金货币市场基金2026年第2季度报告 第9页共1') \
        == '回顾三季度，海外方面，美国经济继续呈现K型分化走势，经济增长主要由AI资本开支贡献。'
    # 尾部：ETF 名称紧贴抬头
    assert scrub('展望2026年第3季度，我们仍然维持之前的观点。 2000增强ETF2026年第2季度报告 第9页共1') \
        == '展望2026年第3季度，我们仍然维持之前的观点。'
    # 开头：整段页眉（含空格的名字与「第6页」无「共 N 页」）
    assert scrub('天弘中证同业存单 AAA指数 7天持有期证券投资基金 2026年第 3季度报告 第6页 三季度经济总体平稳运行。') \
        == '三季度经济总体平稳运行。'
    # 正文中间的跨页页码：只删标记，两侧句子都保住
    assert scrub('前半段继续说。 第 3 页 共 12 页 后半段继续说。') == '前半段继续说。 后半段继续说。'
    # 纯页码尾巴
    assert scrub('提高组合的收益水平。 第10页共1') == '提高组合的收益水平。'
    # 无页码的正文原样保留（含对报告的正当引用）
    assert scrub('详见《2026年第2季度报告》第三章。') == '详见《2026年第2季度报告》第三章。'
    assert scrub('') == ''


def test_shipped_manager_views_free_of_page_furniture():
    """落盘观点库不得残留 PDF 页码/目录点线（占位骨架跳过）——采集器改了剥除逻辑也要能验证存量。

    读取走 load_json_data：观点库以文本信封分发时明文正文不存在，
    旧的裸读会把这条存量校验静悄悄 skip 掉。
    """
    from fund_advisor_paths import load_json_data
    try:
        payload = load_json_data('manager_views.json')
    except FileNotFoundError:
        pytest.skip('manager_views.json 不存在')
    views = payload.get('views') or payload.get('items') or []
    if not views:
        pytest.skip('占位骨架')
    dirty = [(v.get('fund_code'), f) for v in views
             for f in ('views', 'outlook', 'performance')
             if re.search(r'第\s*\d+\s*页', v.get(f) or '')]
    assert not dirty, f"残留页码标记: {dirty[:5]}"
    # 目录页的「简要展望 ……… 13」曾被当成正文入库（v12.4 修掉的第 1 号缺陷）
    toc = [(v.get('fund_code'), f) for v in views
           for f in ('views', 'outlook', 'performance')
           if re.search(r'[.…·]{3,}\s*\d{1,4}', v.get(f) or '')]
    assert not toc, f"残留目录点线: {toc[:5]}"


def test_report_parser_seasons_include_halfyear():
    src = (ROOT / 'scripts' / 'data_collection' / 'report_parser.py').read_text(encoding='utf-8')
    assert "'2026半年报'" in src


# ── 4. 真实数据报告期校验（占位态跳过）────────────────────────────────

def _load_holdings_db():
    path = ROOT / 'data' / 'holdings_database.json'
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding='utf-8'))
    rows = data.get('h') or data.get('holdings') or []
    if not rows:
        return None  # 占位骨架
    return data


def test_holdings_meta_matches_latest_disclosed_period():
    """持仓库报告期必须跟上披露进度（v12.2 起不再钉死 2026 半年报），
    且 quarter 标签与 asof 必须由同一报告期推出，不能各说各话。"""
    data = _load_holdings_db()
    if data is None:
        pytest.skip('占位骨架态（分发版），重建后本校验生效')
    from data_collection import report_period as rp
    m = data.get('m') or data.get('meta') or {}
    q = str(m.get('quarter') or '')
    assert rp.asof_of(q), f'非法报告期标签: {q!r}'
    assert m.get('asof') == rp.asof_of(q), f'{q} 的 asof 应为 {rp.asof_of(q)}'
    latest = rp.latest_completed_quarter()
    y, n = int(latest[:4]), int(latest[-1])
    prev = rp.quarter_label(y - 1, 4) if n == 1 else rp.quarter_label(y, n - 1)
    assert q in (latest, prev), f'持仓库报告期 {q} 落后于披露进度（应接近 {latest}）'


def test_manager_and_product_counts_after_rebuild():
    """2026-08-31 全量重建规模校验（占位态跳过）"""
    from fund_advisor_paths import load_json_data
    mgr = load_json_data('fund_managers_distilled.json')
    managers = mgr.get('items') or mgr.get('managers') or []
    if not managers:
        pytest.skip('占位骨架态（分发版），重建后本校验生效')
    assert len(managers) > 4000, f"经理数异常: {len(managers)}"
    prod = load_json_data('fund_products.json')
    products = prod.get('products') or prod.get('items') or []
    if products:
        assert len(products) > 27000, f"产品数异常: {len(products)}"


def test_quarter_snapshot_archived_for_holdings_period():
    """持仓库报告期对应的季度快照应已归档（跟仓环比的前置条件；占位态跳过）"""
    data = _load_holdings_db()
    if data is None:
        pytest.skip('占位骨架态（分发版），重建后本校验生效')
    q = str((data.get('m') or data.get('meta') or {}).get('quarter') or '')
    snap = ROOT / 'data' / 'holdings_history' / f'{q}.json'
    assert snap.exists(), f'报告期 {q} 的持仓快照未归档'


# ── 5. 交付守卫：零二进制残留 + 字节码防护 ────────────────────────────

class TestNoBinaryResidue:
    """交付守卫：模拟交付前清理时点判定（测试运行中导入产生的字节码不算残留，
    clean.py/conftest 会在交付与启动时各清一次）"""

    @staticmethod
    def _sweep():
        import shutil
        for pyc in list(ROOT.rglob('*.pyc')) + list(ROOT.rglob('*.pyo')):
            try:
                pyc.unlink()
            except OSError:
                pass
        for pc in list(ROOT.rglob('__pycache__')):
            try:
                shutil.rmtree(pc)
            except OSError:
                pass

    def test_no_pyc_files(self):
        self._sweep()  # 模拟交付前清理；清后仍残留才是真问题（如只读锁死文件）
        pycs = list(ROOT.rglob('*.pyc')) + list(ROOT.rglob('*.pyo'))
        assert not pycs, f"清理后仍有字节码残留: {[str(p) for p in pycs[:5]]}"

    def test_no_pycache_dirs(self):
        self._sweep()
        dirs = list(ROOT.rglob('__pycache__'))
        assert not dirs, f"清理后仍有缓存目录残留: {[str(d) for d in dirs[:5]]}"

    def test_no_pytest_cache(self):
        assert not (ROOT / '.pytest_cache').exists()

    def test_clean_check_passes_after_sweep(self):
        """clean.py --check 应在清理后通过（部分测试会运行期重建 data/clients、
        data/uploads 空目录，故断言「清后干净」而非「当前干净」）"""
        import subprocess
        py = sys.executable
        assert subprocess.run([py, str(ROOT / 'clean.py')],
                              capture_output=True).returncode == 0
        r = subprocess.run([py, str(ROOT / 'clean.py'), '--check'], capture_output=True)
        assert r.returncode == 0, f"清理后仍有残留: {r.stdout.decode(errors='ignore')}"

    def test_cli_entries_set_bytecode_guard(self):
        """主要 CLI 入口必须在导入本地模块前设置 sys.dont_write_bytecode"""
        for rel in ('mcp_server.py', 'fund_advisor/__main__.py', 'scripts/update_data.py'):
            txt = (ROOT / rel).read_text(encoding='utf-8')
            assert 'sys.dont_write_bytecode = True' in txt, f"{rel} 缺字节码防护"

    def test_conftest_cleans_stale_pycache(self):
        """conftest 启动清理逻辑存在（历史残留防线）"""
        txt = (ROOT / 'tests' / 'conftest.py').read_text(encoding='utf-8')
        assert '__pycache__' in txt and 'shutil.rmtree' in txt
