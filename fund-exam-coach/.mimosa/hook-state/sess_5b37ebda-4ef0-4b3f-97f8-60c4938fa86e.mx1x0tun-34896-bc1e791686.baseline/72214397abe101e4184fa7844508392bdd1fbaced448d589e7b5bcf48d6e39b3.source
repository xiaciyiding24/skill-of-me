# -*- coding: utf-8 -*-
"""把某一章的官方考点清单打到 stdout，供撰写讲解与命题时对照。

    py -3.14 scripts/kp_dump.py S1 1          # 科目一第 1 章
    py -3.14 scripts/kp_dump.py S1 1 --json   # 机读格式

输出只有大纲原文（编号 / 能力等级 / 考点表述 / 节名），不含任何自撰内容——
写作者看到的"题目要求"必须来自官方口径，而不是上一轮自己编的东西。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import outline as outline_mod          # noqa: E402
from core import store                            # noqa: E402


def chapter_kps(subject: str, number: int) -> tuple:
    data = store.read_json(ROOT / "config" / f"outline_{subject}.json")
    if not data:
        raise SystemExit(f"缺 config/outline_{subject}.json，先跑 scripts/fetch_outline.py")
    for ch in data["chapters"]:
        if int(ch["number"]) == int(number):
            return ch, outline_mod.flatten_kps(ch)
    raise SystemExit(f"{subject} 没有第 {number} 章，可用章号：" +
                     ",".join(str(c["number"]) for c in data["chapters"]))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("subject")
    ap.add_argument("chapter", type=int)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    ch, kps = chapter_kps(a.subject, a.chapter)
    if a.json:
        print(json.dumps({"chapter": ch["uid"], "title": ch["title"],
                          "kps": [{"uid": k["uid"], "level": k["level"],
                                   "section": k["section_title"], "statement": k["statement"]}
                                  for k in kps]}, ensure_ascii=False, indent=2))
        return 0
    print(f"# {ch['uid']} {ch['title']}（{len(kps)} 条考点）")
    last = None
    for k in kps:
        if k["section_title"] != last:
            print(f"\n[{k['section_title']}]")
            last = k["section_title"]
        print(f"  {k['uid']}  《{k['level']}》  {k['statement']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
