#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""构建孙思邈上传包（零依赖）。

产出（与本 skill 目录同级）：
  sun-simiao-expert.zip  专家包：单一顶层目录 sun-simiao/，含 .codebuddy-plugin/plugin.json 与头像 PNG
                         → 上传入口：WorkBuddy【专家·技能·连接器】→【专家】→【创建专家】
  sun-simiao-skill.zip   技能包：SKILL.md 根结构，**不含任何二进制文件**（无 png/pyc）
                         → 上传入口：【技能】上传；头像仅在专家路径需要

用法：python scripts/build_package.py
"""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # sun-simiao/
OUT_DIR = ROOT.parent                                   # skill of me/
ASSET = OUT_DIR / "_assets" / "sun-simiao-expert.png"   # 头像存 skill 目录外，保证源目录零二进制
NAME = ROOT.name

SKIP_PARTS = {"__pycache__", ".pytest_cache", "workspace", "outputs", "vibe_images", ".git", "avatars"}
JUNK_SUFFIX = {".pyc", ".pyo", ".db", ".sqlite", ".tmp", ".log"}


def is_junk(rel: Path) -> bool:
    if any(p in SKIP_PARTS for p in rel.parts[:-1]):
        return True
    return rel.suffix.lower() in JUNK_SUFFIX


def iter_files():
    for p in sorted(ROOT.rglob("*")):
        if p.is_file():
            rel = p.relative_to(ROOT)
            if is_junk(rel):
                continue
            yield rel, p


def binary(rel: Path) -> bool:
    return rel.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".ico", ".pyc", ".db", ".zip"}


def build():
    made = []
    if not ASSET.is_file():
        print(f"警告：未找到头像素材 {ASSET}，专家包将缺 avatars/expert.png（专家入口必传）")
    with zipfile.ZipFile(OUT_DIR / f"{NAME}-expert.zip", "w", zipfile.ZIP_DEFLATED) as zf:
        for rel, p in iter_files():
            zf.write(p, f"{NAME}/{rel.as_posix()}")
        if ASSET.is_file():
            zf.write(ASSET, f"{NAME}/avatars/expert.png")
    made.append(OUT_DIR / f"{NAME}-expert.zip")
    with zipfile.ZipFile(OUT_DIR / f"{NAME}-skill.zip", "w", zipfile.ZIP_DEFLATED) as zf:
        for rel, p in iter_files():
            if binary(rel):
                continue
            zf.write(p, rel.as_posix())
    made.append(OUT_DIR / f"{NAME}-skill.zip")
    for z in made:
        print(f"{z}  ({z.stat().st_size//1024} KB)")
    return made


def verify():
    BIN = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".pyc", ".db", ".zip", ".so", ".dll", ".exe"}
    for z, top_level in [
        (OUT_DIR / f"{NAME}-expert.zip", True),
        (OUT_DIR / f"{NAME}-skill.zip", False),
    ]:
        zf = zipfile.ZipFile(z)
        names = zf.namelist()
        if top_level:
            assert all(n.startswith(NAME + "/") for n in names), "专家包须单一顶层目录"
            hits = [n for n in names if "plugin.json" in n]
            assert hits == [f"{NAME}/.codebuddy-plugin/plugin.json"], f"plugin.json 位置异常: {hits}"
            if ASSET.is_file():
                assert f"{NAME}/avatars/expert.png" in names, "专家包缺头像"
        else:
            assert "SKILL.md" in names, "技能包须 SKILL.md 在根"
            bin_hits = [n for n in names if Path(n).suffix.lower() in BIN]
            assert not bin_hits, f"技能包含二进制: {bin_hits}"
        print(f"OK  {z.name}  {len(names)} 个文件")


if __name__ == "__main__":
    build()
    verify()
    print("提示：专家包传【专家】入口；技能包传【技能】入口（技能入口禁二进制，故不含头像）。")
