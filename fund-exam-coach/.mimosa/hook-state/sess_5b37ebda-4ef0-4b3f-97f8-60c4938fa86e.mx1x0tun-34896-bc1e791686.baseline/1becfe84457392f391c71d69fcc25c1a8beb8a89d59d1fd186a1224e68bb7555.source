# -*- coding: utf-8 -*-
"""Minify all content JSON (config/ + questions/ + knowledge/) to compact form.

Why: the upload platform caps extracted package size at 3MB; pretty-printed
JSON whitespace alone was ~355KB. Semantics unchanged: json round-trip,
key order preserved, no ASCII escaping. Outlines stay regenerable via
fetch_outline.py and auditable via check_content.py / kp_dump.py.

Also strips the per-file "source_note" field from questions/ and knowledge/:
no code reads it (grep-verified), the honesty disclaimer ships centrally in
SKILL.md 铁律 and is stamped into exports by core code, and 70 copies of the
same statement cost ~16KB of the size budget.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
saved = 0
for d in ("config", "questions", "knowledge"):
    for p in sorted((ROOT / d).glob("*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        if d in ("questions", "knowledge"):
            data.pop("source_note", None)
        compact = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        raw = (compact + "\n").encode("utf-8")
        before = p.stat().st_size
        p.write_bytes(raw)
        saved += before - len(raw)
        print(f"{p.name}: {before} -> {len(raw)}")
print(f"total saved: {saved}")
