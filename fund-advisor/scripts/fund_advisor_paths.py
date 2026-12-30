"""
fund_advisor_paths.py — 全局路径、基础配置与 JSON 数据加载

所有脚本应从此模块导入路径常量，禁止散落硬编码。
支持标准 JSON 和列式压缩 JSON（透明解码）。
v8.0: 增加 LazyDataCache（LRU 缓存）+ sys.dont_write_bytecode 防 .pyc 再生。
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import threading
from pathlib import Path
from typing import Optional, Any, Dict, List

# 禁止生成 .pyc 缓存文件（所有脚本通过此模块导入，生效范围最广）
sys.dont_write_bytecode = True


def _find_base_dir() -> Path:
    """推断 skill 根目录"""
    env = os.environ.get("FUND_ADVISOR_BASE_DIR")
    if env:
        return Path(env).resolve()

    here = Path(__file__).resolve().parent
    if (here.parent / "SKILL.md").exists():
        return here.parent

    try:
        from importlib.resources import files
        candidate = files("fund_advisor")
        if candidate is not None:
            return Path(str(candidate)).parent
    except (ImportError, ModuleNotFoundError):
        pass

    return Path.cwd()


BASE_DIR: Path = _find_base_dir()
"""skill 根目录（fund-advisor/）"""

DATA_DIR: Path = BASE_DIR / "data"
"""本地 JSON 数据库目录"""

PACK_ENCODING: str = "zlib+base64"
"""分发态大表的文本信封编码（见 pack_text）"""

SCRIPTS_DIR: Path = BASE_DIR / "scripts"
"""scripts 目录"""

ASSETS_DIR: Path = BASE_DIR / "assets"
"""图标等资源目录"""

REFERENCES_DIR: Path = BASE_DIR / "references"
"""API 文档目录"""

CLIENTS_DIR: Path = DATA_DIR / "clients"
"""客户持仓仓库目录"""


# ── LRU 缓存（减少重复 JSON 磁盘 I/O） ──────────────────────────────
class LazyDataCache:
    """线程安全 LRU 内存缓存，减少大型 JSON 文件的重复磁盘读取。

    用法:
        cache = LazyDataCache(max_size=5, ttl_seconds=3600)
        data = cache.get('fund_products.json')  # 首次读盘，后续走缓存
        cache.invalidate('fund_products.json')  # 强制下次重新读盘
    """

    def __init__(self, max_size: int = 5, ttl_seconds: int = 3600):
        self._max_size = max_size
        self._ttl = ttl_seconds
        self._cache: Dict[str, tuple] = {}  # key -> (timestamp, mtime, data)
        self._access_order: List[str] = []   # LRU 顺序（最近使用在末尾）
        self._lock = threading.Lock()

    @staticmethod
    def _file_mtime(filename: str) -> Optional[float]:
        """读取文件修改时间；文件不存在时返回 None。"""
        try:
            return os.path.getmtime(filename)
        except OSError:
            return None

    def get(self, filename: str) -> Optional[Dict[str, Any]]:
        """获取缓存数据，若过期或不存在返回 None。"""
        with self._lock:
            if filename in self._cache:
                ts, mtime, data = self._cache[filename]
                current_mtime = self._file_mtime(filename)
                if current_mtime is not None and mtime is not None and current_mtime != mtime:
                    # 文件已被更新，旧缓存立即失效，避免数据刷新后仍返回旧数据
                    del self._cache[filename]
                    self._access_order.remove(filename)
                    return None
                if time.time() - ts < self._ttl:
                    # 更新 LRU 顺序
                    self._access_order.remove(filename)
                    self._access_order.append(filename)
                    return data
                # 过期，移除
                del self._cache[filename]
                self._access_order.remove(filename)
        return None

    def set(self, filename: str, data: Dict[str, Any]) -> None:
        """写入缓存，超过 max_size 时淘汰最久未使用条目。"""
        with self._lock:
            if filename in self._cache:
                self._access_order.remove(filename)
            elif len(self._cache) >= self._max_size:
                oldest = self._access_order.pop(0)
                del self._cache[oldest]
            self._cache[filename] = (time.time(), self._file_mtime(filename), data)
            self._access_order.append(filename)

    def invalidate(self, filename: str) -> None:
        """强制失效指定缓存条目。"""
        with self._lock:
            if filename in self._cache:
                del self._cache[filename]
                self._access_order.remove(filename)

    def clear(self) -> None:
        """清空全部缓存。"""
        with self._lock:
            self._cache.clear()
            self._access_order.clear()

    @property
    def size(self) -> int:
        return len(self._cache)


# 模块级全局缓存实例
# v12.9: 5→8 —— hub full / data status 一轮流程要触产品/经理/持仓/观点/新闻等多张表，
# 容量 5 会在流程中途把最热的产品表挤出缓存、触发重复全量解码；8 覆盖全部常用表。
_data_cache = LazyDataCache(max_size=8, ttl_seconds=3600)


def ensure_dirs() -> None:
    """确保关键目录存在"""
    for d in (DATA_DIR, CLIENTS_DIR, DATA_DIR / "uploads"):
        d.mkdir(parents=True, exist_ok=True)


def relative_to_skill(path: Path) -> Optional[Path]:
    """把绝对路径转成相对 skill 根目录的路径"""
    try:
        return path.relative_to(BASE_DIR)
    except ValueError:
        return None


def is_columnar(data: Any) -> bool:
    """判断是否为列式压缩格式（新旧两种变体）"""
    if not isinstance(data, dict):
        return False
    f = data.get("_f")
    if f == "c":  # 旧版: {"_f":"c","c":[列名],"d":[行...],"m":{}}
        return True
    # 新版: {"_f":[列名...],"c":[列数组...],"m":{}}
    return isinstance(f, list) and isinstance(data.get("c"), list)


def _decode_columnar(data: dict, known_list_key: str = "items") -> dict:
    """解码列式压缩格式，兼容两种变体：

    旧版: {"_f":"c","c":[列名...],"d":[[行]...],"m":{...}}
    新版: {"_f":[列名...],"c":[[列数组]...],"m":{...}}（真列存，v6.1 起 fund_managers/fund_products 使用）
    """
    f = data.get("_f")
    meta = data.get("m", {})

    if isinstance(f, list):  # 新版列存
        columns = f
        col_arrays = data.get("c", [])
        n = len(col_arrays[0]) if col_arrays else 0
        if col_arrays and all(len(c) == n for c in col_arrays):
            # v12.9 等长列快路径：dict(zip) 在 C 层建行，实测 28k 行产品表
            # 0.10s→0.03s；缺列/ragged 数据退回下方逐格路径，语义一字不变。
            items = [dict(zip(columns, vals)) for vals in zip(*col_arrays)]
        else:
            items = [
                {columns[j]: col_arrays[j][i] for j in range(len(columns)) if j < len(col_arrays) and i < len(col_arrays[j])}
                for i in range(n)
            ]
        return {known_list_key: items, "meta": meta}

    # 旧版行式
    columns = data.get("c", [])
    rows = data.get("d", [])
    items = []
    for row in rows:
        item = {}
        for i, col_name in enumerate(columns):
            if i < len(row):
                item[col_name] = row[i]
        items.append(item)

    return {known_list_key: items, "meta": meta}


def normalize_holdings(data: Any) -> List[Dict[str, Any]]:
    """把 holdings_database.json 的各种历史格式统一为股票级明细行。

    返回: [{fund_code, fund_name, manager_name, company_name,
            stock_code, stock_name, weight}, ...]

    支持的输入格式:
      - v7.2+ 紧凑格式: {"h":[{"fc","fn","mg","co","ss":[[code,name,weight],...]}],"m":{}}
      - f/m 数组并行格式: {"f":[[code,name,manager,company,[codes],[weights]],...],"m":{}}
      - 全量刷新格式: {"holdings":[股票级dict...]} 或 {"by_manager":[基金级dict...]}
      - 股票级 dict 组成的裸列表
    """
    rows: List[Dict[str, Any]] = []
    if isinstance(data, list):
        entries = data
        for e in entries:
            if isinstance(e, dict) and ('stock_code' in e or 'fund_code' in e):
                rows.append(e)
        return rows

    if not isinstance(data, dict):
        return rows

    # v7.2+ 紧凑格式
    if isinstance(data.get('h'), list):
        meta_q = str((data.get('m') or {}).get('quarter', '') or '')
        for entry in data['h']:
            if not isinstance(entry, dict):
                continue
            fc, fn = entry.get('fc', ''), entry.get('fn', '')
            mg, co = entry.get('mg', ''), entry.get('co', '')
            # v12.2: 逐基金报告期（'q'/'d'）优先于文件级标签；老快照无该键时回落元数据
            eq, ed = str(entry.get('q', '') or ''), str(entry.get('d', '') or '')
            for s in entry.get('ss', []):
                if isinstance(s, dict):  # 兼容 v5.5 的 dict 形式 {c,n,w}
                    rows.append({'fund_code': fc, 'fund_name': fn, 'manager_name': mg,
                                 'company_name': co, 'stock_code': s.get('c', ''),
                                 'stock_name': s.get('n', ''), 'weight': s.get('w', 0.0),
                                 'quarter': eq or meta_q, 'asof': ed})
                elif isinstance(s, (list, tuple)) and len(s) >= 2:
                    rows.append({'fund_code': fc, 'fund_name': fn, 'manager_name': mg,
                                 'company_name': co, 'stock_code': s[0], 'stock_name': s[1],
                                 'weight': s[2] if len(s) > 2 else 0.0,
                                 'quarter': eq or meta_q, 'asof': ed})
        return rows

    # f/m 数组并行格式
    if isinstance(data.get('f'), list):
        for item in data['f']:
            if not isinstance(item, (list, tuple)) or len(item) < 5:
                continue
            fc, fn, mg, co = item[0], item[1], item[2], item[3]
            codes = item[4] or []
            weights = item[5] if len(item) > 5 and item[5] else []
            for i, sc in enumerate(codes):
                w = weights[i] if i < len(weights) else 0.0
                rows.append({'fund_code': str(fc).zfill(6), 'fund_name': fn,
                             'manager_name': mg, 'company_name': co,
                             'stock_code': sc, 'stock_name': '', 'weight': w})
        return rows

    # 全量刷新格式：股票级
    if isinstance(data.get('holdings'), list):
        return [e for e in data['holdings'] if isinstance(e, dict)]

    # 全量刷新格式：基金级（stocks 为 dict 列表）
    if isinstance(data.get('by_manager'), list):
        for entry in data['by_manager']:
            if not isinstance(entry, dict):
                continue
            for s in entry.get('stocks', []):
                if isinstance(s, dict):
                    rows.append({'fund_code': entry.get('fund_code', ''),
                                 'fund_name': entry.get('fund_name', ''),
                                 'manager_name': entry.get('manager_name', ''),
                                 'company_name': entry.get('company_name', ''),
                                 'stock_code': s.get('stock_code', ''),
                                 'stock_name': s.get('stock_name', ''),
                                 'weight': s.get('weight', 0.0)})
        return rows

    return rows


def load_holdings(filename: str = 'holdings_database.json') -> List[Dict[str, Any]]:
    """加载持仓数据库并统一为股票级明细行（见 normalize_holdings）。"""
    base = Path(filename)
    path = base if base.parent.parts else DATA_DIR / base
    if not path.exists():
        return []
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError, ValueError):
        return []
    return normalize_holdings(data)


# ── v10.0: 持仓历史（跟仓/持仓变动对比） ──────────────────────────
def list_holdings_history_quarters(data_dir: Optional[Path] = None) -> List[str]:
    """列出已归档的持仓季度快照（升序），如 ['2026Q1','2026Q2']。"""
    hdir = (Path(data_dir) if data_dir else DATA_DIR) / 'holdings_history'
    if not hdir.exists():
        return []
    return sorted(p.stem for p in hdir.glob('*.json') if p.stem)


def load_holdings_history(quarter: Optional[str] = None,
                          data_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    """加载持仓历史并统一为股票级明细行。

    quarter 指定时只返回该季度；否则返回全部季度（每行带 quarter 字段）。
    """
    hdir = (Path(data_dir) if data_dir else DATA_DIR) / 'holdings_history'
    quarters = [quarter] if quarter else list_holdings_history_quarters(data_dir)
    rows: List[Dict[str, Any]] = []
    for q in quarters:
        path = hdir / f'{q}.json'
        if not path.exists():
            continue
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError, ValueError):
            continue
        for r in normalize_holdings(data):
            r = dict(r)
            r['quarter'] = r.get('quarter') or q
            rows.append(r)
    return rows


def _report_period():
    """惰性引入报告期推算层（data_collection.report_period，纯 stdlib 叶子模块）。

    放在函数里而不是模块顶部：analysis / knowledge_base 这类只读数据的调用方
    不该被迫把采集包拖进导入链，report_period 缺失时也能退回文件 meta 里的报告期。
    """
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    from data_collection import report_period  # noqa: E402
    return report_period


def data_quarter(data_dir: Optional[Path] = None) -> str:
    """持仓库/观点库当前锚定的报告期标签（如 '2026Q3'）。

    读真实数据 meta，读不到才按披露法规推算「最新已完成季度」，
    这样文案里的报告期永远跟着数据走，不会停留在某次采集的日期上。
    """
    base = Path(data_dir) if data_dir else DATA_DIR
    for name, keys in (('holdings_database.json', ('quarter',)),
                       ('manager_views.json', ('quarter', 'target_quarter'))):
        try:
            # 走 load_json_data：观点库分发态是文本信封，裸 open 拿到的是 base64 串
            # v12.9 走 LRU：本函数只取 meta，却被欢迎语/状态/报告文案反复调用，
            # 每次全量解码观点大表纯属浪费；缓存按 mtime 失效，刷新后不会读到旧值。
            raw = load_json_data(str(base / name), use_cache=True)
        except (FileNotFoundError, json.JSONDecodeError, OSError, ValueError):
            continue
        meta = raw.get('m') or raw.get('meta') or raw
        for k in keys:
            v = str(meta.get(k) or '').strip()
            if v:
                return v
    return _report_period().latest_completed_quarter()


def data_asof(data_dir: Optional[Path] = None) -> str:
    """数据锚定的报告期截止日（如 '2026-09-30'）；推算不出时返回空串。"""
    q = data_quarter(data_dir)
    return _report_period().asof_of(q) or q


def data_quarter_display(data_dir: Optional[Path] = None) -> str:
    """报告期人读标签：2026Q3 → '2026 三季报'（Q2 沿用行业习惯叫'半年报'）。"""
    q = data_quarter(data_dir)
    m = re.match(r'^(20\d{2})Q([1-4])$', q)
    if not m:
        return q
    names = {'1': '一季报', '2': '半年报', '3': '三季报', '4': '年报'}
    return f"{m.group(1)} {names[m.group(2)]}"


_VERSION_CACHE: Dict[str, str] = {}


def skill_version() -> str:
    """技能版本号，读自 `_meta.json`（运行期唯一可读源）。

    版本链同时存在于 SKILL.md / _meta.json / .skillhub.json / 两份 plugin.json /
    pyproject.toml；代码里再写死一份必然漂移，故对外声明（MCP clientInfo、自检输出）
    统一走这里，漂移由 tests/test_v122_docs.py 拦住。
    """
    if "v" in _VERSION_CACHE:
        return _VERSION_CACHE["v"]
    v = "0.0.0"
    try:
        with open(BASE_DIR / "_meta.json", "r", encoding="utf-8") as f:
            v = str(json.load(f).get("version") or v)
    except Exception:
        pass
    _VERSION_CACHE["v"] = v
    return v


def load_json_from(data_dir: Optional[Path], filename: str) -> Dict[str, Any]:
    """从指定数据目录读 JSON；`data_dir` 为空时走默认库（带缓存）。

    显式传目录时必须绕过 LRU：测试/多实例会写同名文件，缓存会返回上一个目录的内容。
    """
    if not data_dir:
        return load_json_data(filename)
    return load_json_data(str(Path(data_dir) / filename), use_cache=False)


def resolve_data_file(path: Path) -> Optional[Path]:
    """存在则返回原路径，否则 None。

    v12.3 版这里还要回退找 ``xxx.json.gz``，v12.5 取消：上传通道按扩展名把 .gz
    判成二进制直接拒收，压缩形态改成写在同名 .json 里的文本信封（见 pack_text），
    磁盘上只剩一种形态，不需要再猜。
    """
    path = Path(path)
    return path if path.exists() else None


def pack_text(raw: bytes) -> str:
    """把明文 JSON 字节包成纯 ASCII 文本信封（v12.5）。

    SkillHub 上传通道按扩展名一票否决二进制，``.json.gz`` 被判"不支持的文件类型"，
    而三张大表明文 minify 后 12 MB、整包 17 MB 又越过 10 MB 单包上限。信封是
    ``{"_enc": "zlib+base64", "d": "<ascii>"}``——文件本身仍是合法 JSON 纯文本，
    数据一条不砍，汉字三字一节压回三字以内再由 base64 摊回 4/3，净体积约为明文的 1/5。
    """
    import base64
    import zlib
    return json.dumps({'_enc': PACK_ENCODING,
                       'd': base64.b64encode(zlib.compress(raw, 9)).decode('ascii')},
                      ensure_ascii=False)


def unpack_envelope(data: Any) -> Any:
    """是信封就还原成明文 JSON 对象，不是就原样返回。"""
    if not is_envelope(data):
        return data
    import base64
    import zlib
    return json.loads(zlib.decompress(base64.b64decode(data['d'])).decode('utf-8'))


def is_envelope(data: Any) -> bool:
    return isinstance(data, dict) and data.get('_enc') == PACK_ENCODING


def write_json_data(path, payload: Dict[str, Any], pack: Optional[bool] = None,
                    indent: int = 2) -> Path:
    """写 JSON 数据文件，保持磁盘上原有的明文/信封形态，原子替换。

    ``pack=None`` 跟随现状：文件已是信封就继续写信封，明文就写明文。分发版把三张
    大表存成信封压上传体积（观点正文 3.4 MB → 1.4 MB），写入侧不跟着转就会在下次
    刷新时把 8 MB 明文落回去，整包直接越过上限传不上去。
    """
    path = Path(path)
    if pack is None:
        pack = _disk_form_is_packed(path)
    if pack:
        blob = pack_text(json.dumps(payload, ensure_ascii=False,
                                    separators=(',', ':')).encode('utf-8')).encode('utf-8')
    else:
        # v12.9: indent=None 时真正 minify——json.dumps 默认 separators 留 ", " / ": "
        # 空格，列式经理表 4423 行×31 列会白胖 ~140KB；带缩进时保持默认分隔符。
        separators = (',', ':') if indent is None else None
        blob = json.dumps(payload, ensure_ascii=False, indent=indent,
                          separators=separators).encode('utf-8')
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_bytes(blob)
    os.replace(tmp, path)
    # 历史遗留的 .gz 副本一并清掉：读取侧已不认它，留着只会占上传配额并被拒收
    path.with_name(path.name + '.gz').unlink(missing_ok=True)
    return path


def _disk_form_is_packed(path: Path) -> bool:
    """只嗅文件头判定形态，不为看一眼格式就把 8 MB 读进内存。"""
    if not path.is_file():
        return False
    with open(path, 'rb') as f:
        head = f.read(64)
    return b'"_enc"' in head


def load_json_data(filename: str, use_cache: bool = True) -> Dict[str, Any]:
    """
    加载 JSON 数据文件，透明支持标准格式、文本信封压缩和列式压缩格式。
    v8.0: 增加 LRU 缓存（use_cache=False 可跳过缓存强制重新读盘）。
    v12.5: ``.json.gz`` 换成同名 .json 里的 zlib+base64 文本信封（上传通道禁二进制）。

    用法: load_json_data('fund_managers_distilled.json')
    """
    base = Path(filename)
    if base.parent == Path('.') or not base.parent.parts:
        path = DATA_DIR / base
    else:
        path = base

    resolved = resolve_data_file(path)
    if resolved is None:
        raise FileNotFoundError(f"数据文件不存在: {path}")
    path = resolved

    # 尝试从缓存读取
    cache_key = str(path)
    if use_cache:
        cached = _data_cache.get(cache_key)
        if cached is not None:
            return cached

    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    data = unpack_envelope(data)

    # 检测并解码列式格式（新旧两种变体）
    if is_columnar(data):
        data = _decode_columnar(data)

    # 写入缓存
    if use_cache:
        _data_cache.set(cache_key, data)

    return data


# LOGGING_AND_COMMENTS_DECISIONS
# - 日志：本模块是被上百个脚本共享的最底层导入，任何 print/logging.basicConfig
#   都会污染 MCP stdio 帧通道与 CLI 输出，故保持完全静默，异常一律吞成空值。
# - 注释：保留"为什么"类注释（列式两种变体的由来、r['quarter'] 行级真值优先于
#   文件名标签、_report_period 为何惰性导入）；删掉复述代码行为的 WHAT 注释。
# - v12.2 新增 data_quarter/data_asof/data_quarter_display：报告期文案改从数据
#   meta 反查 + 披露法规推算，不再散写 '2026Q2'，下季度刷新后无需改代码。
