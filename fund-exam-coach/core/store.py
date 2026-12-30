# -*- coding: utf-8 -*-
"""路径解析与原子 JSON 存储。

两件事决定本模块的写法：
1. 随包分发的**内容**（考纲/知识点/题库）是只读的，装在谁机器上都在包内；
   用户**状态**（画像/计划/答题记录/错题本）必须落在可写目录，且多人多机可隔离。
2. 学习计划、错题本这类文件被反复改写，进程中途挂掉不能留下半截 JSON。
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import date, datetime
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parent.parent
CONTENT_DIRS = ("config", "knowledge", "questions", "references")

DATA_DIR_ENV = "FUNDEXAM_DATA_DIR"


def data_dir() -> Path:
    """用户状态目录。环境变量优先，默认落包内 data/。"""
    env = os.environ.get(DATA_DIR_ENV, "").strip()
    base = Path(env).expanduser().resolve() if env else PKG_ROOT / "data"
    base.mkdir(parents=True, exist_ok=True)
    return base


def set_data_dir(path) -> None:
    """测试隔离用：把状态目录指到临时位置。"""
    os.environ[DATA_DIR_ENV] = str(Path(path).resolve())


def state_path(*parts) -> Path:
    p = data_dir() / "state"
    for x in parts:
        p = p / x
    return p


def output_dir() -> Path:
    p = data_dir() / "outputs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def read_json(path: Path, default=None):
    path = Path(path)
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise ValueError(f"读取 JSON 失败 {path}: {exc}") from exc


def write_json(path, payload) -> Path:
    """原子写：先写同目录临时文件再 replace，避免半截文件。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2, sort_keys=False)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path


def content_path(rel: str) -> Path:
    """只读内容路径，拒绝越出白名单目录。"""
    parts = Path(rel).parts
    if not parts or parts[0] not in CONTENT_DIRS:
        raise ValueError(f"内容路径必须位于 {CONTENT_DIRS} 之一：{rel}")
    return PKG_ROOT.joinpath(*parts)


def today() -> date:
    return datetime.now().date()


def iso(d) -> str:
    if isinstance(d, (date, datetime)):
        return d.strftime("%Y-%m-%d") if isinstance(d, date) and not isinstance(d, datetime) \
            else d.strftime("%Y-%m-%d")
    return str(d)


def parse_date(text, default=None):
    """接受 2026-11-08 / 2026/11/8 / 1108(当年) 三种写法。

    考生手写计划时几乎不会严格遵守 ISO，解析层宽容比报错有用；
    但宽容不等于静默——解析不出来仍返回 default，由调用方决定是否告警。
    """
    if text is None:
        return default
    if isinstance(text, (date, datetime)):
        return text.date() if isinstance(text, datetime) else text
    s = str(text).strip()
    if not s:
        return default
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y年%m月%d日"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    if len(s) == 8 and s.isdigit():
        try:
            return datetime.strptime(s, "%Y%m%d").date()
        except ValueError:
            return default
    return default


def days_between(a, b) -> int:
    return (b - a).days
