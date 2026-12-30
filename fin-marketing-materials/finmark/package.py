"""打包层：导出明细 CSV + zip 交付包（原子写入，包含已下载素材文件）。"""
from __future__ import annotations

import csv
import os
import zipfile
from pathlib import Path

from . import __version__

CSV_HEADERS = ["fingerprint", "publish_date", "institution", "institution_type",
               "material_type", "material_form", "channel", "title", "url",
               "local_path", "tags", "collected_at",
               "download_status", "local_files", "file_count"]


def _csv_safe(v) -> str:
    """防止 Excel 公式注入（= + - @ 开头的文本前置单引号；纯数字日期不受影响）。"""
    s = "" if v is None else str(v)
    if s[:1] in ("=", "+", "-", "@"):
        return "'" + s
    return s


def export_csv(storage, out_path, limit: int = 100000) -> str:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.name + ".tmp")
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(CSV_HEADERS)
        n = 0
        for m in storage.iter_all(status="ok"):
            if n >= limit:
                break
            files = list(getattr(m, "local_files", []) or [])
            w.writerow([_csv_safe(m.fingerprint), _csv_safe(m.publish_date), _csv_safe(m.institution),
                        m.institution_type, m.material_type, m.material_form,
                        m.channel, _csv_safe(m.title), _csv_safe(m.url), m.local_path,
                        "|".join(m.tags or []), m.collected_at,
                        getattr(m, "download_status", "") or "",
                        "|".join(files), len(files)])
            n += 1
    os.replace(str(tmp), str(out_path))
    return str(out_path)


def make_zip(out_zip, files=(), dirs=(), comment: str = "") -> str:
    """把文件与目录打进 zip（先写 .tmp 再原子替换，避免留下损坏的半截压缩包）。"""
    out_zip = Path(out_zip)
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_zip.with_name(out_zip.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        seen_names = set()
        for fp in files:
            fp = Path(fp)
            if fp.exists() and fp.name not in seen_names:
                zf.write(fp, fp.name)
                seen_names.add(fp.name)
        for d in dirs:
            d = Path(d)
            if not d.exists():
                continue
            for fp in sorted(d.rglob("*")):
                if fp.is_file() and not fp.name.endswith(".tmp") and not fp.name.startswith("."):
                    arc = str(fp.relative_to(d.parent)).replace("\\", "/")
                    if arc not in seen_names:
                        zf.write(fp, arc)
                        seen_names.add(arc)
        if comment:
            zf.comment = comment.encode("utf-8")[:65535]
    os.replace(str(tmp), str(out_zip))
    return str(out_zip)


def build_deliverable(storage, out_zip, report_path=None, include_materials=True) -> dict:
    """一键产出交付 zip：素材目录（元数据+下载文件） + 明细 CSV + Word 报告 + 分析 JSON + README。"""
    out_zip = Path(out_zip)
    bundle = out_zip.parent / (out_zip.stem + "_bundle")
    bundle.mkdir(parents=True, exist_ok=True)

    csv_path = export_csv(storage, bundle / "素材明细.csv")
    report_name = Path(report_path).name if report_path and Path(report_path).exists() else "（未生成）"
    total_files = sum(len(getattr(m, "local_files", []) or [])
                      for m in storage.iter_all(status="ok"))
    readme = bundle / "README_说明.txt"
    readme.write_text(
        "金融营销素材收集整理交付包\n"
        f"生成工具：fin-marketing-materials v{__version__}\n"
        "目录结构：\n"
        "  materials/      按 机构类型/机构/月份 归档的素材元数据卡（JSON）\n"
        "  materials/**/files/<指纹>/  已下载或导入的真实素材文件（HTML/正文txt/海报图片/PDF/音视频等）\n"
        "  素材明细.csv     全量素材索引（Excel 可直接打开，UTF-8-BOM，含 local_files 与 download_status 列）\n"
        f"  {report_name}  图文并茂的趋势/来源/形式分析报告\n"
        "  analysis.json   统计分析结果（若已生成）\n"
        f"本次交付包含本地素材文件 {total_files} 个。\n"
        "说明：素材著作权归原发布机构所有，仅供内部研究与竞品分析，请勿公开传播；\n"
        "      download_status=partial/failed 的条目可在网络或凭证就绪后用 download 子命令补下。\n",
        encoding="utf-8")

    files = [csv_path, readme]
    if report_path and Path(report_path).exists():
        files.append(Path(report_path))
    analysis_json = Path(storage.root) / "analysis.json"
    if analysis_json.exists():
        files.append(analysis_json)
    dirs = [Path(storage.root) / "materials"] if include_materials else []
    make_zip(out_zip, files=files, dirs=dirs,
             comment=f"fin-marketing-materials v{__version__}")
    return {"zip": str(out_zip), "csv": csv_path, "readme": str(readme),
            "local_files_total": total_files}
