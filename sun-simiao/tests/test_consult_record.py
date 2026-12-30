# -*- coding: utf-8 -*-
"""consult_record.py 端到端测试（tmp_path 隔离数据）。"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import consult_record as cr


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(cr, "DB_DIR", tmp_path / "records")


def run(argv):
    code = cr.main(argv)
    return code or 0


def test_new_and_list(capfd):
    assert run(["new", "--who", "母亲", "--sex", "F", "--birth", "1958", "--note", "高血压"]) == 0
    run(["new", "--who", "父亲"])
    run(["list"])
    out = capfd.readouterr().out
    assert "母亲" in out and "父亲" in out


def test_new_duplicate_no_overwrite(capfd):
    run(["new", "--who", "小王", "--sex", "M"])
    run(["new", "--who", "小王", "--note", "试图覆盖"])
    d = json.loads((cr.DB_DIR / "小王.json").read_text(encoding="utf-8"))
    assert d["note"] == ""  # 重复建档不覆盖原档


def test_log_review_and_show():
    run(["new", "--who", "小李", "--sex", "O"])
    assert run(["log", "--who", "小李", "--symptoms", "胃脘隐痛3月",
                "--tongue", "舌淡苔白", "--pattern", "脾胃虚寒（参考）",
                "--plan", "香砂六君子思路", "--review", "5d"]) == 0
    d = json.loads((cr.DB_DIR / "小李.json").read_text(encoding="utf-8"))
    v = d["visits"][0]
    assert v["symptoms"] == "胃脘隐痛3月"
    assert v["review_due"] is not None and len(v["review_due"]) == 16


def test_review_missing_record(capfd):
    run(["new", "--who", "无人"])
    assert run(["review", "--who", "无人"]) == 0
    assert "暂无接诊记录" in capfd.readouterr().out


def test_review_unknown_person_fails():
    assert cr.main(["review", "--who", "查无此人"]) == 2


def test_bad_review_format_rejected():
    run(["new", "--who", "小张"])
    assert cr.main(["log", "--who", "小张", "--symptoms", "x", "--review", "5x"]) == 2


def test_path_traversal_blocked(tmp_path):
    for bad in ["../evil", "..", "/", "a\\b", "a:b/*"]:
        if bad == "..":
            with pytest.raises(ValueError):
                cr._path(bad)
        else:
            p = cr._path(bad)
            assert p.resolve().parent == (tmp_path / "records").resolve(), f"{bad} 逃逸出记录目录"
    assert cr.main(["new", "--who", "a/b"]) == 0  # 斜杠被清洗为安全文件名
    assert (cr.DB_DIR / "a_b.json").exists()


def test_export_and_outcome(capfd, tmp_path):
    run(["new", "--who", "王姨", "--sex", "F", "--birth", "1962"])
    run(["log", "--who", "王姨", "--symptoms", "眩晕2周", "--pattern", "肝阳上亢（参考）",
         "--plan", "天麻钩藤思路", "--review", "3d"])
    dest = tmp_path / "out" / "摘要.md"
    assert run(["export", "--who", "王姨", "--out", str(dest)]) == 0
    text = dest.read_text(encoding="utf-8")
    assert "就诊准备摘要" in text and "眩晕2周" in text and "不构成诊断" in text
    assert run(["outcome", "--who", "王姨", "--outcome", "NRS 6→2"]) == 0
    d = json.loads((cr.DB_DIR / "王姨.json").read_text(encoding="utf-8"))
    assert d["visits"][0]["outcome"] == "NRS 6→2"
    run(["remind"])
    assert "无到期" in capfd.readouterr().out  # 已记录复评结果后不再提醒


def test_remind_lists_due(capfd):
    run(["new", "--who", "老陈"])
    p = cr.DB_DIR / "老陈.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["visits"].append({"time": "2026-01-01 09:00", "symptoms": "眩晕复评",
                        "review_due": "2020-01-01 00:00", "outcome": ""})
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    run(["remind"])
    out = capfd.readouterr().out
    assert "老陈" in out and "眩晕复评" in out
