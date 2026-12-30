# -*- coding: utf-8 -*-
"""官方考试大纲抓取与解析 → config/outline_SX.json。

这个脚本是技能里唯一"从官方来源取内容"的入口，也是**时效哨兵**：
协会改大纲时，跑一次 `--check` 就能看到考点条目增减，而不用等考完才发现学的是旧版。

    py -3.14 scripts/fetch_outline.py                 # 从协会官网下载并解析三科大纲
    py -3.14 scripts/fetch_outline.py --local DIR     # 用已下载的 PDF（离线/已翻墙不便时）
    py -3.14 scripts/fetch_outline.py --check         # 只比对，不覆盖，报告差异

依赖 pypdf（开发期依赖，不进 requirements 的硬约束——技能本体运行不需要它）。
"""
from __future__ import annotations

import argparse
import sys
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import outline as outline_mod          # noqa: E402
from core import store                            # noqa: E402

PDF_MAGIC = b"%PDF"


def _extract_text(pdf: Path) -> str:
    """按版面模式抽取：大纲是三列表格，列位置是解析的唯一依据。

    默认的顺序抽取会把翻页处的两列尾巴粘成一行（'体系 责'），core/outline.py
    就没办法判断哪个字属于节名、哪个属于考点表述了。
    """
    try:
        from pypdf import PdfReader
    except ImportError:
        raise SystemExit("缺少 pypdf。请先执行：py -3.14 -m pip install pypdf")
    reader = PdfReader(str(pdf))
    pages = []
    for i, page in enumerate(reader.pages):
        pages.append(f"<<<PAGE {i + 1}>>>")
        try:
            text = page.extract_text(extraction_mode="layout") or ""
        except TypeError:                       # 旧版 pypdf 没有 layout 模式
            text = page.extract_text() or ""
            print(f"  警告：pypdf 版本不支持 layout 抽取，翻页处可能出现串列")
        pages.append(text)
    return "\n".join(pages)


def _download(url: str, dest: Path) -> Path:
    if dest.is_file() and dest.read_bytes()[:4] == PDF_MAGIC:
        return dest
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
    if data[:4] != PDF_MAGIC:
        raise SystemExit(f"{url} 返回的不是 PDF（可能被拦截或已失效）：{data[:60]!r}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return dest


def _diff(old: dict, new: dict) -> list:
    old_ids = {k["outline_id"]: k for k in outline_mod.flatten(old or {"chapters": []})}
    new_ids = {k["outline_id"]: k for k in outline_mod.flatten(new)}
    out = []
    for uid, row in new_ids.items():
        if uid not in old_ids:
            out.append(("新增", uid, f"{row['level']} {row['statement']}"))
        elif old_ids[uid]["level"] != row["level"]:
            out.append(("等级变化", uid,
                        f"{old_ids[uid]['level']} → {row['level']} {row['statement']}"))
        elif old_ids[uid]["statement"] != row["statement"]:
            out.append(("表述变化", uid, row["statement"]))
    for uid, row in old_ids.items():
        if uid not in new_ids:
            out.append(("删除", uid, f"{row['level']} {row['statement']}"))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="抓取并解析基金从业官方考试大纲")
    ap.add_argument("--local", help="已下载大纲 PDF 所在目录（文件名须为 S1.pdf/S2.pdf/S3.pdf）")
    ap.add_argument("--check", action="store_true", help="只与现有 outline_SX.json 比对差异")
    ap.add_argument("--outdir", default=str(ROOT / "config"), help="输出目录，默认 config/")
    args = ap.parse_args(argv)

    config = store.read_json(ROOT / "config" / "exam_config.json")
    if not config:
        raise SystemExit("缺少 config/exam_config.json")
    pdf_urls = config["outline"]["pdf"]
    src_dir = Path(args.local) if args.local else ROOT / "data" / "outline_pdf"
    outdir = Path(args.outdir)
    changed_total = 0

    for subject_cfg in config["subjects"]:
        code = subject_cfg["code"]
        pdf = src_dir / f"{code}.pdf"
        if not args.local:
            pdf = _download(pdf_urls[code], pdf)
        if not pdf.is_file():
            raise SystemExit(f"找不到 {pdf}，用 --local 指定已下载的大纲 PDF 目录")
        text = _extract_text(pdf)
        parsed = outline_mod.parse_outline(text, code, subject_cfg["name"],
                                           subject_cfg.get("chapters", []))
        st = outline_mod.stats(parsed)
        dest = outdir / f"outline_{code}.json"
        old = store.read_json(dest) if dest.is_file() else None
        diffs = _diff(old, parsed) if old else []
        changed_total += len(diffs)
        print(f"[{code}] {st['subject_name']}：{st['chapters']} 章 / "
              f"{st['sections']} 节 / {st['kps']} 条考点｜"
              f"掌握 {st['by_level'].get('掌握', 0)}、"
              f"理解 {st['by_level'].get('理解', 0)}、了解 {st['by_level'].get('了解', 0)}")
        if args.check:
            if diffs:
                print(f"  与包内大纲相比有 {len(diffs)} 处变化：")
                for kind, uid, detail in diffs[:25]:
                    print(f"    {kind} {uid} {detail[:60]}")
            else:
                print("  与包内大纲一致" if old else "  包内尚无该科目大纲文件")
            continue
        if diffs:
            print(f"  注意：相比现有文件有 {len(diffs)} 处变化，旧文件的 knowledge/ 讲解与 "
                  f"questions/ 挂靠需按上述差异复核")
        payload = dict(parsed, source={
            "publisher": "中国证券投资基金业协会",
            "outline_version": config["outline"]["version"],
            "pdf_url": pdf_urls[code],
            "fetched_from": str(pdf), "notice": config["outline"]["notice"],
            "parsed_by": "scripts/fetch_outline.py",
            "note": "考点编号/能力等级/考点表述取自官方大纲表格原文"})
        store.write_json(dest, payload)
        print(f"  → {dest.relative_to(ROOT)}")
    if args.check:
        print(("大纲一致，无需改动" if changed_total == 0
               else f"共 {changed_total} 处变化，请复核知识与题库层"))
        return 0 if changed_total == 0 else 2
    print("完成。下一步：py -3.14 cli.py status 查看讲解与题库覆盖情况")
    return 0


if __name__ == "__main__":
    sys.exit(main())
