#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一人农业公司 · 数据备份与恢复

一键备份全部 memory/ JSON 到 ZIP 归档，支持时间点恢复。

用法：
  python backup.py save                                  # 备份到 config.BACKUP_DIR
  python backup.py save --name 季度备份                   # 命名备份
  python backup.py list                                  # 列出所有备份
  python backup.py restore backups/backup_20260726.zip   # 恢复备份
  python backup.py export --format csv                   # 导出为 CSV
"""
from __future__ import annotations
import argparse, json, os, re, sys, zipfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import config

# v3.0:备份目录默认在 skill 外部(tempdir),避免二进制 zip 被平台拒
BACKUP_DIR = config.BACKUP_DIR
BACKUP_DIR.mkdir(exist_ok=True, parents=True)


def save_backup(name: str = "") -> str:
    """打包所有 memory/ JSON 为 ZIP，返回备份路径。"""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    # 只保留安全字符,避免 --name 中的路径分隔符写入目录外
    label = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", name).strip("_") if name else ""
    filename = f"backup_{ts}_{label}.zip" if label else f"backup_{ts}.zip"
    out_path = BACKUP_DIR / filename

    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(config.MEMORY_DIR.glob("*.json")):
            zf.write(f, f"memory/{f.name}")
        # 也备份 reports/
        if config.REPORTS_DIR.exists():
            for f in sorted(config.REPORTS_DIR.glob("*.md")):
                zf.write(f, f"reports/{f.name}")
        # 在归档关闭前记录文件数(防御:不依赖关闭后的归档状态)
        file_count = len(zf.namelist())

    # 写备份元数据
    meta = {
        "backup_time": ts,
        "name": name or "自动备份",
        "file_count": file_count,
    }
    meta_path = out_path.with_suffix(".json")
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    return str(out_path)


def list_backups() -> list:
    """列出所有备份。"""
    backups = []
    for f in sorted(BACKUP_DIR.glob("backup_*.zip"), reverse=True):
        meta = f.with_suffix(".json")
        info = {"file": str(f.name), "size_kb": round(f.stat().st_size / 1024, 1)}
        if meta.exists():
            try:
                info.update(json.loads(meta.read_text(encoding="utf-8")))
            except (ValueError, OSError) as exc:
                info["meta_error"] = f"元数据损坏:{exc}"
        backups.append(info)
    return backups


def restore_backup(zip_path: str):
    """从 ZIP 恢复 memory/ JSON 与 reports/ Markdown（覆盖现有数据）。

    修复:v2.3 解压到临时目录再拷贝,避免往仓库根目录写残留文件;
    v4.1 同步恢复归档内的 reports,避免备份有报告却恢复不回来。
    """
    import tempfile
    src = Path(zip_path)
    if not src.exists():
        return {"error": f"备份文件不存在: {zip_path}"}

    restored = reports = 0
    with zipfile.ZipFile(src, "r") as zf, tempfile.TemporaryDirectory() as tmp:
        for member in zf.namelist():
            if member.startswith("memory/") and member.endswith(".json"):
                zf.extract(member, tmp)
                target = config.MEMORY_DIR / Path(member).name
                target.write_bytes(Path(tmp, member).read_bytes())
                restored += 1
            elif member.startswith("reports/") and member.endswith(".md"):
                zf.extract(member, tmp)
                config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
                target = config.REPORTS_DIR / Path(member).name
                target.write_bytes(Path(tmp, member).read_bytes())
                reports += 1

    return {"success": True, "restored_from": str(src.name),
            "restored": restored, "reports_restored": reports}


def export_csv(table: str, output_dir: str = None):
    """将指定 JSON 表导出为 CSV。"""
    import csv
    import state

    try:
        data = state.read(table)
    except ValueError:
        return {"error": f"未知表: {table}"}

    out_dir = Path(output_dir or config.OUTPUTS_DIR)
    out_dir.mkdir(exist_ok=True, parents=True)
    out_path = out_dir / f"{table}.csv"

    if isinstance(data, list) and data:
        fieldnames = list(data[0].keys())
        with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(data)
    elif isinstance(data, list):
        # 空 list 表也要产出文件,否则调用方拿到的 output 路径并不存在
        with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerow(["_note"])
            csv.writer(f).writerow(["empty table"])
    elif isinstance(data, dict):
        # dict 表：展平为两列 (key, value)
        with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["key", "value"])
            for k, v in data.items():
                writer.writerow([k, json.dumps(v, ensure_ascii=False)])

    return {"success": True, "output": str(out_path), "rows": len(data) if isinstance(data, list) else len(data)}


def cli():
    ap = argparse.ArgumentParser(description="数据备份与恢复")
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("save", help="保存备份").add_argument("--name", default="", help="备份名称")
    sub.add_parser("list", help="列出所有备份")

    p_restore = sub.add_parser("restore", help="恢复备份")
    p_restore.add_argument("zip_path", help="备份 ZIP 路径")

    p_export = sub.add_parser("export", help="导出为 CSV")
    p_export.add_argument("--table", required=True, help="表名")
    p_export.add_argument("--output", help="输出目录")

    args = ap.parse_args()
    if not args.cmd:
        ap.print_help()
        return

    if args.cmd == "save":
        path = save_backup(args.name)
        print(f"✅ 备份完成: {path}")
    elif args.cmd == "list":
        backups = list_backups()
        if not backups:
            print("暂无备份")
        for b in backups:
            print(f"  {b.get('file')}  {b.get('size_kb')}KB  {b.get('backup_time','')}")
    elif args.cmd == "restore":
        print(json.dumps(restore_backup(args.zip_path), ensure_ascii=False, indent=2))
    elif args.cmd == "export":
        print(json.dumps(export_csv(args.table, args.output), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    cli()
