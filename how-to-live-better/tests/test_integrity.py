"""完整性测试：知识库与索引不漂移、字段齐全、标签合法、统计对得上上游。

运行：python -m pytest tests/test_integrity.py  或  python tests/test_integrity.py
"""
import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kb_search as kb  # noqa: E402

BOOK_DIR = os.path.join(ROOT, "book")
DOCS_DIR = os.path.join(ROOT, "docs")

EXPECTED_TOTAL = 675
EXPECTED_CHAPTERS = 34
EXPECTED_DOCS = 9
EXPECTED_EVIDENCE = {"A": 438, "B": 182, "C": 55}  # 上游 README 口径（含争议后缀合并）
EXPECTED_RATIO = {"极高": 114, "高": 303, "一般": 258}
VALID_LENS = {"死亡率", "金钱", "时间", "自由"}
VALID_MONEY = {"0", "少", "多"}
VALID_TIME = {"少", "中", "多"}
VALID_WILL = {"否", "些", "是"}
VALID_LEVEL = {"大", "中", "小"}


def test_total_and_chapters():
    items = kb.load_items()
    assert len(items) == EXPECTED_TOTAL, "条目总数漂移：%d" % len(items)
    assert len({i["chapter"] for i in items}) == EXPECTED_CHAPTERS


def test_six_fields_present():
    for it in kb.load_items():
        for f in ("cost", "plain", "benefit", "evidence", "source"):
            assert it[f].strip(), "第 %s 条缺字段 %s" % (it["ref"], f)


def test_labels_valid():
    for it in kb.load_items():
        lb = it["label"]
        assert lb.get("口径") in VALID_LENS, "第 %s 条口径非法：%s" % (it["ref"], lb)
        assert lb.get("钱") in VALID_MONEY
        assert lb.get("时间") in VALID_TIME
        assert lb.get("毅力") in VALID_WILL
        assert lb.get("收益") in VALID_LEVEL


def test_evidence_distribution():
    from collections import Counter
    c = Counter(it["evidence"] for it in kb.load_items())
    assert dict(c) == EXPECTED_EVIDENCE, "证据等级分布漂移：%s" % dict(c)


def test_ratio_distribution():
    from collections import Counter
    c = Counter(it["ratio"] for it in kb.load_items())
    assert dict(c) == EXPECTED_RATIO, "性价比档分布漂移：%s" % dict(c)


def test_refs_unique_and_sequential():
    items = kb.load_items()
    refs = [it["ref"] for it in items]
    assert len(refs) == len(set(refs)), "ref 有重复"
    by_ch = {}
    for it in items:
        by_ch.setdefault(it["chapter"], []).append(it["item"])
    for ch, nums in by_ch.items():
        assert nums == list(range(1, len(nums) + 1)), "第 %d 节条号不连续：%s" % (ch, nums)


def test_book_files_count():
    assert len(glob.glob(os.path.join(BOOK_DIR, "*.md"))) == EXPECTED_CHAPTERS
    assert len(glob.glob(os.path.join(DOCS_DIR, "*.md"))) == EXPECTED_DOCS


def test_docs_parse_clean():
    docs = kb.load_docs()
    assert len(docs) == EXPECTED_DOCS
    for d in docs:
        assert d["title"], "长文 %s 缺标题" % d["key"]
        assert len(d["sections"]) >= 3, "长文 %s 分节过少" % d["key"]
        assert sum(len(s["body"]) for s in d["sections"]) > 300, \
            "长文 %s 正文过薄" % d["key"]


def test_no_binary_or_cache():
    for dirpath, _dirs, files in os.walk(ROOT):
        if os.sep + ".git" in dirpath or "__pycache__" in dirpath:
            continue
        for fn in files:
            assert not fn.endswith((".pyc", ".db")), "二进制/缓存混入：%s" % fn


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("PASS", fn.__name__)
    print("共 %d 项完整性测试全部通过" % len(fns))
