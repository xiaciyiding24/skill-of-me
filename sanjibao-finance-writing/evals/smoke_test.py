#!/usr/bin/env python3
"""No-dependency smoke checks for sanjibao-finance-writing. Run from any directory."""
from __future__ import annotations

import csv
import json
import os
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "scripts" / "check_draft.py"


def run(*args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, str(CHECKER), *args],
        cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
    )


def data(proc: subprocess.CompletedProcess[str]) -> dict:
    try:
        return json.loads(proc.stdout)
    except Exception as exc:
        raise AssertionError(f"expected JSON, rc={proc.returncode}, stderr={proc.stderr!r}") from exc


def codes(payload: dict, level: str) -> list[str]:
    return [item["code"] for item in payload["issues"] if item["level"] == level]


def check_cli() -> None:
    good = "evals/fixtures/good_cn.md"
    bad = "evals/fixtures/bad_clickbait.md"

    p = run(good, "--outlet", "cn", "--type", "b", "--strict", "--json")
    d = data(p)
    assert p.returncode == 0 and d["errors"] == 0 and d["warnings"] == 0, (p.returncode, d)
    assert d["stats"]["cjk_chars"] == 849 and d["stats"]["paragraphs"] == 11
    assert d["infos"] >= 1 and "I_LONG60" in codes(d, "INFO")
    print("PASS good_cn: strict exit 0; 0 ERROR, 0 WARN; stats 849 CJK / 11 paragraphs")

    p = run(bad, "--outlet", "fund", "--type", "c", "--strict", "--json")
    d = data(p)
    assert d["checker_version"] == "2.0.1"
    assert p.returncode == 1 and d["errors"] == 6 and d["warnings"] == 8, (p.returncode, d)
    # JSON 的三个计数必须等于 issues 的分级条数（文本/JSON 同源，旧版漏计数会在这里失败）
    assert d["errors"] == len(codes(d, "ERROR"))
    assert d["warnings"] == len(codes(d, "WARN"))
    assert d["infos"] == len(codes(d, "INFO"))
    ec = codes(d, "ERROR")
    assert ec.count("E_INVEST_PROMISE") == 3 and ec.count("E_TITLE_PROMISE") == 1, ec
    assert "E_PLACEHOLDER" in ec and "E_TITLE_NUM" in ec
    assert any("保本保收益" in i["message"] for i in d["issues"] if i["code"] == "E_INVEST_PROMISE")
    assert any("稳赚" in i["message"] for i in d["issues"] if i["code"] == "E_TITLE_PROMISE")
    print("PASS bad_clickbait: strict exit 1; 6 ERROR, 8 WARN; title promise caught, counts consistent")

    # Add one vague source to a passing draft: WARN-only must pass normal mode, fail strict.
    source = (ROOT / "evals" / "fixtures" / "good_cn.md").read_text(encoding="utf-8")
    altered = source.replace("公告显示，", "据悉，", 1)
    assert altered != source
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "warn_only.md"
        tmp.write_text(altered, encoding="utf-8")
        p = run(str(tmp), "--outlet", "cn", "--type", "b", "--json")
        d = data(p)
        assert p.returncode == 0 and d["errors"] == 0 and d["warnings"] >= 1, (p.returncode, d)
        assert "W_SOURCE" in codes(d, "WARN")
        p = run(str(tmp), "--outlet", "cn", "--type", "b", "--strict", "--json")
        d = data(p)
        assert p.returncode == 1 and d["errors"] == 0 and d["warnings"] >= 1
        print("PASS warn-only: normal exit 0; --strict exit 1")

    p = run(good, "--json")
    d = data(p)
    assert p.returncode == 0 and d["errors"] == 0 and d["warnings"] == 0, (p.returncode, d)
    assert d["stats"]["outlet"] == "未指定" and d["stats"]["type"] == "未指定"
    assert d["stats"]["sample_reference"] is None and d["stats"]["target_length"] is None
    ic = codes(d, "INFO")
    assert ic.count("I_NOOUTLET") == 1 and ic.count("I_NOTYPE") == 1, ic
    assert d["infos"] == len(ic) == len(d["issues"]) - d["errors"] - d["warnings"]
    print("PASS outlet/type omitted: exit 0; both marked 未指定, both INFOs counted exactly once")

    p = run("evals/fixtures/does_not_exist.md", "--json")
    assert p.returncode == 2, p.returncode
    bad_args = (["--type", "z"], ["--outlet", "zz"], ["--length", "1300-900"], ["--length", "abc"])
    for extra in bad_args:
        p = run(good, *extra, "--json")
        assert p.returncode == 2, (extra, p.returncode, p.stderr)
    print("PASS missing file and invalid --type/--outlet/--length: exit 2")

    p = run("--version")
    assert p.returncode == 0 and "2.0.1" in p.stdout, (p.returncode, p.stdout, p.stderr)
    with tempfile.TemporaryDirectory() as td:
        empty = Path(td) / "empty.md"
        empty.write_text("", encoding="utf-8")
        p = run(str(empty), "--json")
        d = data(p)
        assert p.returncode == 1 and d["stats"]["cjk_chars"] == 0, (p.returncode, d)
        ec = codes(d, "ERROR")
        assert "E_EMPTY" in ec and "E_NOTITLE" in ec, ec
        bad_enc = Path(td) / "bad_encoding.bin"
        bad_enc.write_bytes(b"\xff\xfe\x81\xff")
        p = run(str(bad_enc), "--json")
        assert p.returncode == 2 and "无法解码稿件" in p.stderr and "Traceback" not in p.stderr, (p.returncode, p.stderr)
        # Absolute paths work from an unrelated working directory.
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        outside = subprocess.run(
            [sys.executable, str(CHECKER), str(ROOT / "evals" / "fixtures" / "good_cn.md"),
             "--outlet", "cn", "--type", "b", "--strict", "--json"],
            cwd=td, env=env, capture_output=True, text=True, encoding="utf-8",
        )
        assert outside.returncode == 0 and data(outside)["stats"]["cjk_chars"] == 849, outside.stderr
    print("PASS --version, empty file (exit 1), bad encoding (exit 2), and unrelated cwd execution")


def check_evidence() -> None:
    base = json.loads((ROOT / "evidence" / "style_baselines.json").read_text(encoding="utf-8"))
    with (ROOT / "evidence" / "article_index.csv").open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 305 and len({r["id"] for r in rows}) == 305
    assert len({r["url"] for r in rows}) == 305
    assert all("0000" not in r["id"] and r["url"].startswith("http") for r in rows)
    assert "2023-12-23" <= min(r["date"] for r in rows) <= max(r["date"] for r in rows) <= "2026-12-23"
    for outlet, expected_n in (("中国证券报", 114), ("上海证券报", 74), ("中国基金报", 117)):
        rs = [r for r in rows if r["outlet"] == outlet]
        b = base["by"][outlet]
        assert len(rs) == expected_n == b["n"]
        vals = [int(r["cjk_chars"]) for r in rs]
        assert statistics.median(vals) == b["median"]
        for key in ("title_question_mark", "title_exclamation_mark", "title_has_number", "subhead_signal"):
            assert all(r[key] in ("0", "1") for r in rs)
        for key, bkey in (("title_question_mark", "questionTitle"), ("title_exclamation_mark", "exclaimTitle"),
                          ("title_has_number", "numberTitle"), ("subhead_signal", "subhead")):
            assert sum(int(r[key]) for r in rs) == b[bkey], (outlet, key)
    print("PASS evidence: 305 unique ids/urls; outlet n=114/74/117; medians and title/subhead counts match baseline")


if __name__ == "__main__":
    check_cli()
    check_evidence()
    print("ALL SMOKE CHECKS PASSED")
