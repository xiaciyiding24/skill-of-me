# -*- coding: utf-8 -*-
"""fund-advisor 数据运维 CLI (v12.1)。

子命令：
  status       数据新鲜度/更新元数据
  audit        数据质量审计 + 写 data_quality.json
  refresh      刷新派生数据（持仓归档/新鲜度/质量报告）
  update       在线增量/全量更新
  live-nav     实时估值/官方净值（可写入 nav_cache）
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True
_SCRIPTS = Path(__file__).resolve().parent
_ROOT = _SCRIPTS.parent
for _p in (str(_ROOT), str(_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from fund_advisor_paths import DATA_DIR  # noqa: E402


def data_status() -> Dict[str, Any]:
    from maintenance.auto_updater import AutoUpdater
    updater = AutoUpdater()
    status = updater.get_status()
    quality_path = DATA_DIR / "data_quality.json"
    if quality_path.exists():
        try:
            status["quality"] = json.loads(quality_path.read_text(encoding="utf-8"))
        except Exception:
            status["quality"] = {"status": "unreadable"}
    return status


def data_audit(write: bool = True) -> Dict[str, Any]:
    from data_collection.data_quality import audit
    return audit(write=write)


def refresh_derived() -> Dict[str, Any]:
    """刷新持仓归档、data_freshness.json 和数据质量报告。"""
    result: Dict[str, Any] = {"status": "ok", "steps": []}
    try:
        from data_collection.holdings_history import archive_current_holdings
        archived = archive_current_holdings()
        result["steps"].append({"step": "holdings_archive", "ok": True,
                                "path": archived or "", "note": "已存在或无数据" if not archived else "已归档"})
    except Exception as exc:
        result["steps"].append({"step": "holdings_archive", "ok": False, "error": str(exc)[:200]})
    try:
        from maintenance.auto_updater import AutoUpdater
        p = AutoUpdater().write_freshness_file()
        result["steps"].append({"step": "freshness", "ok": True, "path": str(p)})
    except Exception as exc:
        result["steps"].append({"step": "freshness", "ok": False, "error": str(exc)[:200]})
    try:
        q = data_audit(write=True)
        result["quality"] = {"status": q.get("status"), "score": q.get("score"),
                             "report_path": q.get("report_path"),
                             "issues": len(q.get("issues", []))}
        result["steps"].append({"step": "quality_audit", "ok": True})
    except Exception as exc:
        result["steps"].append({"step": "quality_audit", "ok": False, "error": str(exc)[:200]})
        result["status"] = "degraded"
    if any(not s.get("ok") for s in result["steps"]):
        result["status"] = "degraded"
    return result


def data_update(full: bool = False) -> Dict[str, Any]:
    from maintenance.auto_updater import AutoUpdater
    updater = AutoUpdater()
    ok = updater.run_full_update() if full else updater.run_incremental_update()
    derived = refresh_derived()
    return {"status": "ok" if ok else "failed", "mode": "full" if full else "incremental",
            "update_ok": ok, "derived": derived}

def data_live_nav(codes: List[str], days: int = 60, store: bool = True) -> Dict[str, Any]:
    from data_collection.live_fund_data import fetch_fund_snapshot, refresh_nav_cache
    snapshots = []
    for code in codes:
        try:
            snapshots.append(fetch_fund_snapshot(code, days=min(days, 60)))
        except Exception as exc:
            snapshots.append({"code": code, "error": str(exc)[:200], "quality": "unavailable"})
    result: Dict[str, Any] = {"status": "ok", "snapshots": snapshots}
    if store:
        try:
            result["cache_refresh"] = refresh_nav_cache(codes, days=days)
        except Exception as exc:
            result["cache_refresh"] = {"status": "failed", "error": str(exc)[:200]}
    return result


def _print(data: Dict[str, Any], as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return
    if "quality" in data and isinstance(data["quality"], dict):
        q = data["quality"]
        print(f"数据质量: {q.get('status')} | {q.get('score')}/100")
    for key, value in data.items():
        if key in ("quality", "derived"):
            continue
        if isinstance(value, (dict, list)):
            print(f"{key}: {json.dumps(value, ensure_ascii=False)[:500]}")
        else:
            print(f"{key}: {value}")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="fund-advisor 数据运维")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("status", help="数据新鲜度与更新状态")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("audit", help="数据质量审计")
    p.add_argument("--json", action="store_true")
    p.add_argument("--no-write", action="store_true")
    p.add_argument("--strict", action="store_true")

    p = sub.add_parser("refresh", help="刷新持仓归档/新鲜度/质量报告")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("update", help="在线数据更新")
    p.add_argument("--full", action="store_true", help="全量更新（较慢）")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("live-nav", help="基金实时估值/官方净值")
    p.add_argument("codes", nargs="+")
    p.add_argument("--days", type=int, default=60)
    p.add_argument("--no-store", action="store_true", help="不写入 nav_cache")
    p.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "status":
            data = data_status()
        elif args.cmd == "audit":
            from data_collection.data_quality import audit, format_summary
            data = audit(write=not args.no_write)
            if not args.json:
                print(format_summary(data))
            else:
                print(json.dumps(data, ensure_ascii=False, indent=2))
            return 2 if args.strict and data.get("status") != "healthy" else 0
        elif args.cmd == "refresh":
            data = refresh_derived()
        elif args.cmd == "update":
            data = data_update(full=args.full)
        elif args.cmd == "live-nav":
            data = data_live_nav(args.codes, days=args.days, store=not args.no_store)
        else:
            return 2
        _print(data, as_json=getattr(args, "json", False))
        return 0 if data.get("status") not in ("failed", "unusable") else 3
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)[:300]}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
