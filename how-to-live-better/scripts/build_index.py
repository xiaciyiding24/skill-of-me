"""预生成条目索引缓存（可选）。

知识库加载本身是纯解析、毫秒级，通常无需缓存。此脚本用于：
  1. 校验全部条目的六字段与成本标签可被稳定解析；
  2. 生成 references/_index.json 供外部工具直接消费（不进技能运行路径）。

运行：python scripts/build_index.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import kb_search as kb  # noqa: E402

OUT = os.path.join(ROOT, "references", "_index.json")


def main():
    items = kb.load_items()
    payload = {
        "source": "https://github.com/eternity4719/HowToLiveBetter",
        "license": "CC BY 4.0（正文）",
        "total": len(items),
        "stats": kb.stats(items),
        "items": [
            {
                "ref": it["ref"], "chapter": it["chapter"],
                "chapter_title": it["chapter_title"], "item": it["item"],
                "title": it["title"], "evidence": it["evidence"],
                "ratio": it["ratio"], "label": it["label"],
                "cost": it["cost"], "plain": it["plain"],
                "benefit": it["benefit"], "source": it["source"],
                "note": it["note"], "file": it["file"],
            } for it in items
        ],
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print("写出 %s：%d 条，%d 字节" % (OUT, len(items), os.path.getsize(OUT)))


if __name__ == "__main__":
    main()
