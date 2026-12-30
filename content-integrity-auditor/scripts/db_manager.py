"""版权数据库管理器：本地 JSON 库 CRUD + 网络补充。

支持 fonts_db / image_sources_db / patent_databases / trademark_db /
music_sources_db / cc_licenses。
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True  # 禁止生成 .pyc（平台禁止上传二进制文件）

import json
from datetime import datetime, timezone
from pathlib import Path


class LocalDB:
    """本地预置数据库管理。"""

    SUPPORTED = {
        "fonts_db.json": "字体版权方字典",
        "image_sources_db.json": "图像/设计素材库",
        "patent_databases.json": "专利检索入口",
        "trademark_db.json": "精选商标词",
        "music_sources_db.json": "音频/音乐版权库",
        "cc_licenses.json": "CC 与开源协议",
        "privacy_patterns.json": "隐私信息正则模式库",
        "license_compatibility.json": "许可证兼容矩阵",
    }

    def __init__(self, data_dir: str):
        self.data_dir = Path(data_dir)

    def load(self, name: str) -> dict:
        """加载指定名称的数据库。"""
        p = self.data_dir / name
        if not p.exists():
            return {"_error": f"未找到 {p}"}
        with p.open(encoding="utf-8") as f:
            return json.load(f)

    def lookup_font(self, keyword: str) -> list[dict]:
        """根据关键词查找字体（名称、版权方、示例）。"""
        db = self.load("fonts_db.json")
        kw = keyword.lower()
        hits = []
        for f in db.get("fonts", []):
            searchable = " ".join([
                f.get("name", ""),
                f.get("vendor", ""),
                *f.get("examples", []),
            ]).lower()
            if kw in searchable:
                hits.append(f)
        return hits

    def lookup_image_source(self, keyword: str) -> list[dict]:
        """根据关键词查找图库。"""
        db = self.load("image_sources_db.json")
        kw = keyword.lower()
        hits = []
        for s in db.get("sources", []):
            searchable = " ".join([s.get("name", ""), s.get("vendor", "")]).lower()
            if kw in searchable:
                hits.append(s)
        return hits

    def lookup_trademark(self, keyword: str) -> list[dict]:
        """根据关键词查找商标词。"""
        db = self.load("trademark_db.json")
        kw = keyword.lower()
        hits = []
        for t in db.get("trademarks", []):
            if kw in t.get("word", "").lower() or kw in t.get("owner", "").lower():
                hits.append(t)
        return hits

    def lookup_music_source(self, keyword: str) -> list[dict]:
        """根据关键词查找音乐库。"""
        db = self.load("music_sources_db.json")
        kw = keyword.lower()
        hits = []
        for m in db.get("sources", []):
            searchable = " ".join([m.get("name", ""), m.get("vendor", "")]).lower()
            if kw in searchable:
                hits.append(m)
        return hits

    # 专利局别名 → patent_databases.json 中的 region 值
    # （JSON 实际值：CN / US / EU / JP / KR / TW / HK / MO / GLOBAL）
    PATENT_REGION_ALIASES = {
        "EP": "EU", "EPO": "EU",
        "CNIPA": "CN",
        "WO": "GLOBAL", "WIPO": "GLOBAL", "PCT": "GLOBAL",
    }

    def lookup_patent_db(self, region: str) -> list[dict]:
        """根据地区查找专利库（先归一化 EP/EPO→EU 等别名）。"""
        r = region.upper()
        r = self.PATENT_REGION_ALIASES.get(r, r)
        db = self.load("patent_databases.json")
        return [d for d in db.get("databases", []) if d.get("region") == r]

    def lookup_cc(self, code: str) -> dict | None:
        """查找 CC 协议详情。"""
        db = self.load("cc_licenses.json")
        for lic in db.get("cc_licenses", []):
            if lic.get("code", "").upper() == code.upper():
                return lic
        return None

    def update_meta(self, name: str) -> dict:
        """更新 _meta.updated。"""
        p = self.data_dir / name
        if not p.exists():
            return {"_error": f"未找到 {p}"}
        data = self.load(name)
        meta = data.setdefault("_meta", {})
        meta["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with p.open("w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return {"ok": True, "file": str(p), "updated": meta["updated"]}


def supplement_via_web(keyword: str, hint: str = "") -> dict:
    """网络补充查询（占位）：实际调用 web-data-collector skill。"""
    return {
        "available": False,
        "reason": "未启用网络补充；请安装 web-data-collector skill 并配置调用",
        "keyword": keyword,
        "hint": hint,
        "recommendation": [
            "查询字体：https://fonts.google.com/ 或厂商官网",
            "查询图库：https://tineye.com/ 或 https://lens.google/",
            "查询商标：对应国家商标局官网",
            "查询专利：https://patents.google.com/",
        ],
    }


# ===== CLI =====

def _self_test() -> dict:
    db = LocalDB(str(Path(__file__).resolve().parent.parent / "data"))
    return {
        "fonts_hits_for_方正": len(db.lookup_font("方正")),
        "image_hits_for_unsplash": len(db.lookup_image_source("unsplash")),
        "trademark_hits_for_apple": len(db.lookup_trademark("apple")),
        "music_hits_for_epidemic": len(db.lookup_music_source("epidemic")),
        "patent_db_cn": len(db.lookup_patent_db("CN")),
        "cc_by": db.lookup_cc("CC-BY") is not None,
    }


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--lookup", choices=["font", "image", "trademark", "music", "patent", "cc"])
    parser.add_argument("--keyword", help="查询关键词")
    parser.add_argument("--region", default="CN", help="地区（专利）")
    args = parser.parse_args()

    if args.self_test:
        print(json.dumps(_self_test(), ensure_ascii=False, indent=2))
    elif args.lookup:
        db = LocalDB(str(Path(__file__).resolve().parent.parent / "data"))
        if args.lookup == "font":
            print(json.dumps(db.lookup_font(args.keyword or ""), ensure_ascii=False, indent=2))
        elif args.lookup == "image":
            print(json.dumps(db.lookup_image_source(args.keyword or ""), ensure_ascii=False, indent=2))
        elif args.lookup == "trademark":
            print(json.dumps(db.lookup_trademark(args.keyword or ""), ensure_ascii=False, indent=2))
        elif args.lookup == "music":
            print(json.dumps(db.lookup_music_source(args.keyword or ""), ensure_ascii=False, indent=2))
        elif args.lookup == "patent":
            print(json.dumps(db.lookup_patent_db(args.region), ensure_ascii=False, indent=2))
        elif args.lookup == "cc":
            print(json.dumps(db.lookup_cc(args.keyword or "CC0"), ensure_ascii=False, indent=2))
    else:
        parser.print_help()