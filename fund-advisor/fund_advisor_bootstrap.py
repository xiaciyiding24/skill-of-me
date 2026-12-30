"""
fund_advisor_bootstrap.py — 自检

零依赖：core skill 只需 Python 3.8+ 标准库。
本模块只做两件事:
  1. 检查 Python 版本
  2. 检查本地 data/ 下的关键 JSON 是否就位

纯本地运行，无需联网，无需 API Key。
"""
from __future__ import annotations
import importlib
import sys
from pathlib import Path
from typing import Tuple
ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"

DATA_FILES = [
    # (文件名, 最小KB, 说明, 是否阻塞) — 可选增强层（观点/新闻/外部数据）仅提示不阻塞
    ("fund_managers_distilled.json", 200, "基金经理档案", True),
    ("fund_companies_distilled.json", 30, "公司档案", True),
    ("holdings_database.json", 50, "持仓明细（v10: 212+ 只基金的紧凑库约 80KB）", True),
    ("manager_views.json", 1, "经理观点（可选增强，view_collector 采集）", False),
    ("manager_news.json", 1, "经理新闻/采访（可选增强，v10.0）", False),
    ("style_profiles.json", 1, "风格画像", True),
    ("external_data.json", 1, "外部数据（多源，按需抓取）", False),
    ("fund_products.json", 100, "基金产品目录", True),
    ("data_quality.json", 1, "数据质量审计报告（v12.1，可选）", False),
]

# v10.0: 新增模块导入自检（全部零依赖，失败仅提示不阻塞）
NEW_MODULES = [
    ("client_manager.manager_persona", "经理人设卡"),
    ("client_manager.manager_dialogue", "经理对话"),
    ("client_manager.manager_follower", "跟仓引擎"),
    ("data_collection.holdings_history", "持仓历史"),
    ("data_collection.manager_news_collector", "经理新闻采集"),
    ("data_collection.fund_profile_collector", "产品档案采集"),
    ("client_manager.behavioral_profile", "行为偏差画像"),
    ("client_manager.report_scheduler", "报告订阅调度"),
    ("maintenance.manager_change_monitor", "经理变动监控"),
    # v11.0 知识库互联
    ("knowledge_base.kb_sync", "知识库同步"),
    ("knowledge_base.kb_reader", "知识库读取"),
    ("knowledge_base.watchlist", "目标产品池"),
    ("knowledge_base.portfolio_store", "组合录入"),
    # v12.0 外部 MCP 数据接入
    ("data_collection.mcp_data_bridge", "外部MCP数据桥"),
    # v12.1 数据质量与实时净值
    ("data_collection.data_quality", "数据质量审计"),
    ("data_collection.live_fund_data", "实时估值/官方净值"),
    # v12.2 季度持仓环比
    ("analysis.quarterly_diff", "季度持仓环比引擎"),
    ("data_ops", "数据运维 CLI"),
    # v12.3 产品业绩数据与筛选排行
    ("data_collection.product_metrics", "产品业绩采集"),
    ("analysis.product_screener", "产品筛选引擎"),
]

def _check_python() -> Tuple[bool, str]:
    """Python 版本 >= 3.8"""
    v = sys.version_info
    ok = v >= (3, 8)
    return ok, f"Python {v.major}.{v.minor}.{v.micro} (要求 >= 3.8)"


def _check_data() -> list[tuple]:
    """检查 data/ 下关键文件（含阻塞标记；可选增强层仅提示）

    v12.5：大表是同名 .json 里的文本信封，体积看的就是这个文件，不再认 .gz。
    """
    results = []
    for item in DATA_FILES:
        fname, min_kb, note = item[0], item[1], item[2]
        blocking = item[3] if len(item) > 3 else True
        p = DATA_DIR / fname
        if p.exists():
            size = p.stat().st_size / 1024
            ok = size >= min_kb
            tag = "OK" if ok else "TOO SMALL"
            results.append((fname, ok, f"{tag} ({size:.1f} KB) — {note}", blocking))
        else:
            results.append((fname, False, f"MISSING — {note}", blocking))
    return results


def run_check(verbose: bool = True) -> bool:
    """跑全量自检，返回是否全通过"""
    all_ok = True
    if verbose:
        print("=" * 60)
        print("  fund-advisor 自检（零依赖，纯本地）")
        print("=" * 60)

    ok, msg = _check_python()
    if verbose:
        print(f"  [{'OK' if ok else 'FAIL'}] Python: {msg}")
    all_ok = all_ok and ok

    if verbose:
        print(f"\n  数据文件:")
    for fname, ok, note, blocking in _check_data():
        if verbose:
            # 可选增强层缺数据不算失败，标 FAIL 会和「全部通过」自相矛盾
            label = 'OK' if ok else ('FAIL' if blocking else '可选')
            print(f"    [{label}] {fname}: {note}")
        if blocking:
            all_ok = all_ok and ok

    # v10.0: 新增模块导入自检（缺失只警告，不影响整体判定）
    if verbose:
        print(f"\n  新功能模块:")
    for mod_name, note in NEW_MODULES:
        try:
            importlib.import_module(mod_name)
            m_ok = True
        except Exception:
            m_ok = False
        if verbose:
            print(f"    [{'OK' if m_ok else 'SKIP'}] {note}（{mod_name}）")

    # v12.1: 数据质量审计（只读，不写报告；unusable 才阻塞）
    try:
        if str(ROOT / "scripts") not in sys.path:
            sys.path.insert(0, str(ROOT / "scripts"))
        from data_collection.data_quality import audit
        q = audit(write=False)
        q_ok = q.get("status") != "unusable"
        all_ok = all_ok and q_ok
        if verbose:
            print(f"    [{'OK' if q_ok else 'FAIL'}] 数据质量: {q.get('status')} "
                  f"{q.get('score')}/100，问题 {len(q.get('issues', []))} 条")
    except Exception as exc:
        if verbose:
            print(f"    [SKIP] 数据质量审计不可用（{str(exc)[:100]}）")

    # v12.4: 密钥形态扫描（交付文本里不该出现真凭证；命中即判失败）
    try:
        if str(ROOT / "scripts") not in sys.path:
            sys.path.insert(0, str(ROOT / "scripts"))
        import secret_scan
        s = secret_scan.scan(ROOT)
        s_ok = s.get("status") == "clean"
        all_ok = all_ok and s_ok
        if verbose:
            if s_ok:
                print(f"    [OK] 密钥形态: clean（扫 {s.get('scanned_files')} 个交付文本）")
            else:
                print(f"    [FAIL] 密钥形态: 命中 {s.get('finding_count')} 处，"
                      f"凭证值不该出现在包内")
                for f in (s.get("findings") or [])[:5]:
                    print(f"           {f['file']}:{f['line']} {f['kind']} → {f['matched']}")
    except Exception as exc:
        if verbose:
            print(f"    [SKIP] 密钥形态扫描不可用（{str(exc)[:100]}）")

    if verbose:
        print()
        print("=" * 60)
        if all_ok:
            print("  全部通过！无需配置，直接使用。")
        else:
            print("  有 FAIL 项目：数据缺失或 Python 版本太低。")
        print("=" * 60)

    return all_ok


if __name__ == '__main__':
    run_check(verbose=True)
