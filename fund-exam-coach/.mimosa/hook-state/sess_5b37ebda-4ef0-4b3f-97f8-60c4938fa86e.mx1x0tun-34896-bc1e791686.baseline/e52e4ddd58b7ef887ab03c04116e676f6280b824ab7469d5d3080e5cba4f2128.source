# -*- coding: utf-8 -*-
"""pytest 公共夹具：状态目录隔离 + 三科内容只装载一次。

两件事决定了这个文件的写法：

1. **状态一律写到临时目录。** core/store.py 的 data_dir() 默认落在包内 data/，
   计划/答卷/错题本/生成的材料都会往那儿写。测试里用 tempfile.mkdtemp() +
   store.set_data_dir() 把状态目录换出去，并在 teardown 还原环境变量
   FUNDEXAM_DATA_DIR；夹具本身是 autouse，所以漏写参数的用例也不会污染包内 data/。
2. **内容层只读，装载一次就够。** 三科 35 章 413 考点 1087 题，`cur` 做成
   session 级共享；strict=True 让契约问题在装载时就炸，而不是散落到每条断言里。

注意：session 级夹具不能依赖 function 级夹具（pytest 会 ScopeMismatch），所以
`cur`/`plan` 的隔离由 conftest 导入时就生效的 session 级数据目录提供，
`tmp_data` 只负责把每个用例的状态再细分到各自的目录。
"""
from __future__ import annotations

import os
import random
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

sys.dont_write_bytecode = True            # 不在源码目录里留 __pycache__/*.pyc

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import quiz, store                                   # noqa: E402
from core.model import Curriculum                              # noqa: E402

DATA_DIR_ENV = store.DATA_DIR_ENV                             # FUNDEXAM_DATA_DIR

# 导入期就接管状态目录：Curriculum.load() 会读 store.data_dir()/imported_*
_ORIG_DATA_DIR_ENV = os.environ.get(DATA_DIR_ENV)
_SESSION_DATA = Path(tempfile.mkdtemp(prefix="fundexam-session-"))
store.set_data_dir(_SESSION_DATA)


def _pkg_data_snapshot() -> set:
    d = ROOT / "data"
    if not d.is_dir():
        return set()
    return {str(p.relative_to(d)) for p in d.rglob("*") if p.is_file()}


_PKG_DATA_BEFORE = _pkg_data_snapshot()


def _restore_env(prev):
    """teardown：把 FUNDEXAM_DATA_DIR 恢复原值，没设过就删掉。"""
    if prev is None:
        os.environ.pop(DATA_DIR_ENV, None)
    else:
        os.environ[DATA_DIR_ENV] = prev


# ---------------------------------------------------------------- 状态隔离


@pytest.fixture(scope="session", autouse=True)
def _session_state_dir():
    yield _SESSION_DATA
    _restore_env(_ORIG_DATA_DIR_ENV)
    shutil.rmtree(_SESSION_DATA, ignore_errors=True)
    new = _pkg_data_snapshot() - _PKG_DATA_BEFORE
    assert not new, f"测试往包内 data/ 写了文件：{sorted(new)[:5]}"


@pytest.fixture(autouse=True)
def tmp_data():
    """每个用例一个空的状态目录；teardown 还原环境变量。"""
    prev = os.environ.get(DATA_DIR_ENV)
    d = Path(tempfile.mkdtemp(prefix="fundexam-test-"))
    store.set_data_dir(d)
    yield d
    _restore_env(prev)
    shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- 内容与计划


@pytest.fixture(scope="session")
def cur() -> Curriculum:
    """三科内容：官方考点地图 + 自撰讲解 + 自撰题库。"""
    return Curriculum.load(ROOT, strict=True)


@pytest.fixture(scope="session")
def plan(cur):
    """一份"两个科目 + 90 分钟/天 + 每周 6 天"的可行计划，够全部用例复用。"""
    from core import planner, roles
    profile = roles.make_profile("sales_public", ["S1", "S2"], "2026-10-14", "2026-12-25", 90,
                                 facts={"passed_S1": False}, notes="工作日 90 分钟，周末 120")
    return planner.build_plan(cur, profile, {"study_days_per_week": 6})


@pytest.fixture(scope="session")
def daily_minutes(plan) -> int:
    return int(plan["capacity"]["daily_minutes"])


# ---------------------------------------------------------------- 作答工具
# 卷面选项是乱序呈现的，所以"正确答案"必须先经 key_map 反查回显示键。
# 下面的函数就是为这一步服务的，用法见 scripts/smoke.py。


def fill_answers(paper: dict, ratio: float = 1.0, seed: int = 7) -> dict:
    """按目标正确率造一份作答；ratio<1 时留出空答，用来验空白统计。"""
    rng = random.Random(seed)
    out = {}
    for q in paper["questions"]:
        km = q.get("key_map") or {k: k for k in q["options"]}
        correct_orig = set(paper["answer_key"][q["id"]])
        correct_disp = sorted(d for d, o in km.items() if o in correct_orig)
        wrong_disp = sorted(d for d in km if d not in correct_disp)
        if rng.random() < ratio or not wrong_disp:
            out[q["id"]] = "".join(correct_disp)
        else:
            take = 1 if q["type"] != "multiple" else max(1, len(correct_disp) - 1)
            picks = rng.sample(wrong_disp, min(take, len(wrong_disp)))
            out[q["id"]] = "".join(sorted(picks))
    if ratio < 1.0:
        for b in rng.sample(list(out), min(2, len(out))):
            out[b] = ""
    return out


def all_correct_answers(paper: dict) -> dict:
    """全对作答：把 answer_key 里的原始键翻回卷面显示键。"""
    out = {}
    for q in paper["questions"]:
        km = q.get("key_map") or {k: k for k in q["options"]}
        wanted = set(paper["answer_key"][q["id"]])
        out[q["id"]] = "".join(sorted(d for d, o in km.items() if o in wanted))
    return out


def submit_paper(paper: dict, ratio: float = 1.0, seed: int = 7, seconds: int = None) -> dict:
    """开考 → 作答 → 交卷，返回已判分的答卷。`seconds` 是自报用时，同 CLI 的 --seconds。"""
    quiz.start(paper)
    return quiz.submit(paper, fill_answers(paper, ratio, seed), seconds)


@pytest.fixture(scope="session")
def fill():
    return fill_answers


@pytest.fixture(scope="session")
def all_correct():
    return all_correct_answers


@pytest.fixture(scope="session")
def submit():
    return submit_paper
