# -*- coding: utf-8 -*-
"""通用工具：路径、时间、 slug、原子写、JSON 读写。零第三方依赖。"""
import datetime as _dt
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
KNOWLEDGE_DIR = ROOT / "knowledge"
DATA_DIR = Path(os.environ.get("DANGJIAN_DATA_DIR", str(ROOT / "data")))
OUTPUT_DIR = DATA_DIR / "outputs"

_CN_TZ_OFFSET = 8


_CN_TZ = _dt.timezone(_dt.timedelta(hours=_CN_TZ_OFFSET))


def _now_cn_dt():
    return _dt.datetime.now(_CN_TZ).replace(tzinfo=None)


def now_cn():
    """北京时间 ISO 字符串（不依赖系统时区）。"""
    return _now_cn_dt().replace(microsecond=0).isoformat() + "+08:00"


def today_cn():
    return _now_cn_dt().date().isoformat()


# 月/日两段必须"吃满整串数字"，段间必须真隔点东西：允许 \D{0,2} 允许把 "12"
# 切成 1 和 2，实测 "2024年12月"（只有年月）被解析成 2024-01-02，"2024年度12篇"
# 也一样。材料写作里年月串到处都是，凭空造出来的日期会直接进 published 和引注。
_DATE_SPACED = re.compile(
    r"((?:19|20)\d{2})\D{1,2}(1[0-2]|0[1-9]|[1-9])\D{1,2}(3[01]|[12]\d|0[1-9]|[1-9])(?!\d)")
# 连写形式（URL 里的 /20240414/、/t20200426_）单独认：正好 8 位，多一位都不算。
_DATE_COMPACT = re.compile(r"((?:19|20)\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)")


def parse_date(text):
    """从任意字符串里抠出 YYYY-MM-DD。抠不到返回 None。

    年份放开到 19xx/20xx——党史材料里 1921、1949 这类日期是主体，只认 20xx 会漏掉大半。
    宁缺勿造：年月缺"日"就返回 None，让调用方回落到页面日期栏或人工核实。
    """
    if not text:
        return None
    text = str(text)
    for m in (_DATE_SPACED.search(text), _DATE_COMPACT.search(text)):
        if not m:
            continue
        y, mo, d = m.groups()
        try:
            return _dt.date(int(y), int(mo), int(d)).isoformat()
        except ValueError:
            continue
    return None


def ensure_dirs():
    for p in (DATA_DIR, OUTPUT_DIR, DATA_DIR / "library", DATA_DIR / "cache", DATA_DIR / "records"):
        p.mkdir(parents=True, exist_ok=True)
    return DATA_DIR


def atomic_write(path, text):
    """先写临时文件再 rename，避免半截文件毁掉素材库。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".tmp_", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, str(p))
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_json(path, obj):
    atomic_write(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def read_json(path, default=None):
    p = Path(path)
    if not p.is_file():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return default


_CONFIG_MISSING = []


def load_config(name="sites.json"):
    """读 config/<name>。文件缺失不抛错，返回 {} 并记入 missing_config()——
    站点注册表随领域数据包下发，没导入时引擎要能用（采集类功能如实报不可用），
    不能 import 期就炸。"""
    cfg = read_json(CONFIG_DIR / name)
    if cfg is None:
        if name not in _CONFIG_MISSING:
            _CONFIG_MISSING.append(name)
        return {}
    return cfg


def missing_config():
    return sorted(_CONFIG_MISSING)


# Windows 下 CON/PRN/AUX/NUL/COM1/LPT1 这些名字就算带扩展名也不能建文件，
# 用户把课件命名成"CON"时会得到一句写盘失败。加个尾巴就绕开了。
_WIN_RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM\d|LPT\d)$", re.I)


def slug(text, maxlen=40):
    """把标题变成可用作文件名的串。保留中文，去掉标点/空白。"""
    text = re.sub(r"[^\w\u4e00-\u9fff]+", "-", str(text or "")).strip("-")
    text = text[:maxlen] or "untitled"
    if _WIN_RESERVED.match(text):
        return text + "-"
    return text


def item_id(url):
    """URL 的 sha1 前 12 位，作为素材唯一键（同一篇文章重复抓不会产生两条）。"""
    return hashlib.sha1(str(url or "").strip().encode("utf-8")).hexdigest()[:12]


def truncate(text, n=120, tail="…"):
    text = str(text or "").strip().replace("\n", " ")
    return text if len(text) <= n else text[:n].rstrip() + tail


def norm_ws(text):
    """归一空白：全角空格、\xa0、连续空行。"""
    if not text:
        return ""
    text = str(text).replace("\u3000", " ").replace("\xa0", " ").replace("\r\n", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def strip_em(text):
    """去掉搜索接口标题里的高亮标签。"""
    return re.sub(r"</?em>", "", str(text or "")).strip()


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if abs(n) < 1024 or unit == "GB":
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024.0
    return f"{n}B"


def walk_json(obj, path, default=None):
    """按 'a.b.0.c' 形式取嵌套值，取不到返回 default。"""
    cur = obj
    for key in str(path).split("."):
        if isinstance(cur, dict):
            cur = cur.get(key)
        elif isinstance(cur, list) and key.isdigit():
            cur = cur[int(key)] if int(key) < len(cur) else None
        else:
            return default
        if cur is None:
            return default
    return cur


def chunked(seq, size):
    for i in range(0, len(seq), size):
        yield seq[i:i + size]
