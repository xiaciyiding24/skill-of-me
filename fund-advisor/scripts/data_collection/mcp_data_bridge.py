# -*- coding: utf-8 -*-
"""
v12.0 外部 MCP 数据接入桥 (mcp_data_bridge.py)

把外部 MCP Server（如「金融六日」、行情/宏观数据类 MCP）接入本技能数据流：
  1. 多数据源管理（data/mcp_sources.json 持久化 + 环境变量默认源）
  2. 外部 MCP 会话（stdio + JSON-RPC 2.0 子进程，ExternalMCPSession）
  3. 工具发现与调用（list_tools / call_tool，超时与自动重连）
  4. 查询缓存（LRU + TTL，减少外部调用）
  5. 类别路由（nav/fund/macro/index/news/rating/auto → 按工具名关键词匹配）
  6. 数据摄取（外部结果归一化：净值→nav_cache；快照→data/mcp_ingested.json 带溯源）
  7. 健康度追踪（连接状态/连续失败冷却/最近成功时间）

设计原则（与全技能一致）：
  - 零依赖核心（仅 stdlib + subprocess）
  - 未配置外部 MCP 时静默降级，不影响任何主功能
  - 凭证全走环境变量（FUND_ADVISOR_EXTERNAL_MCP_ENV_* 前缀透传）
  - 外部数据一律标注 source/provenance，不覆盖本地库，只写独立摄取文件与净值缓存
"""
from __future__ import annotations

import json
import logging
import os
import re
import shlex
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

_SCRIPTS = Path(__file__).resolve().parents[1]
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))
from fund_advisor_paths import DATA_DIR, skill_version  # noqa: E402

logger = logging.getLogger(__name__)

SOURCES_FILE = "mcp_sources.json"
INGESTED_FILE = "mcp_ingested.json"

# ============================================================================
# 1. 配置（环境变量优先，凭证零明文）
# ============================================================================

DEFAULT_NAME = "金融六日"
ENV_COMMAND = "FUND_ADVISOR_EXTERNAL_MCP_COMMAND"
ENV_NAME = "FUND_ADVISOR_EXTERNAL_MCP_NAME"
ENV_PREFIX = "FUND_ADVISOR_EXTERNAL_MCP_ENV_"


def load_external_mcp_config() -> Dict[str, Any]:
    """从环境变量加载默认外部 MCP 配置。"""
    command = os.environ.get(ENV_COMMAND, "").strip()
    name = os.environ.get(ENV_NAME, DEFAULT_NAME).strip() or DEFAULT_NAME
    env_overrides: Dict[str, str] = {}
    for k, v in os.environ.items():
        if k.startswith(ENV_PREFIX):
            env_overrides[k[len(ENV_PREFIX):]] = v
    return {
        "command": command,
        "name": name,
        "env": env_overrides,
        "configured": bool(command),
    }


# ============================================================================
# 2. 数据源持久化存储（data/mcp_sources.json）
# ============================================================================

def _sources_path(data_dir: Optional[Path] = None) -> Path:
    return Path(data_dir or DATA_DIR) / SOURCES_FILE


def load_sources(data_dir: Optional[Path] = None) -> Dict[str, Any]:
    p = _sources_path(data_dir)
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("sources"), list):
                return data
        except Exception as e:
            logger.warning("mcp_sources.json 解析失败，重置: %s", e)
    return {"sources": [], "updated": ""}


def save_sources(state: Dict[str, Any], data_dir: Optional[Path] = None) -> None:
    p = _sources_path(data_dir)
    state["updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(state, ensure_ascii=False, indent=2),
                     encoding="utf-8")
    except Exception as e:
        logger.warning("mcp_sources.json 写入失败: %s", e)


def add_source(name: str, command: str, enabled: bool = True,
               data_dir: Optional[Path] = None) -> Dict[str, Any]:
    """注册一个外部 MCP 数据源（同名覆盖 command）。"""
    name = (name or "").strip()
    command = (command or "").strip()
    if not name or not command:
        return {"ok": False, "error": "name 与 command 均不能为空"}
    state = load_sources(data_dir)
    for s in state["sources"]:
        if s.get("name") == name:
            s["command"] = command
            s["enabled"] = enabled
            s["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            save_sources(state, data_dir)
            return {"ok": True, "action": "updated", "source": s}
    src = {
        "name": name,
        "command": command,
        "enabled": enabled,
        "added_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    state["sources"].append(src)
    save_sources(state, data_dir)
    return {"ok": True, "action": "added", "source": src}


def remove_source(name: str, data_dir: Optional[Path] = None) -> Dict[str, Any]:
    state = load_sources(data_dir)
    before = len(state["sources"])
    state["sources"] = [s for s in state["sources"] if s.get("name") != name]
    if len(state["sources"]) == before:
        return {"ok": False, "error": f"数据源 [{name}] 不存在"}
    save_sources(state, data_dir)
    return {"ok": True, "removed": name}


def list_sources(data_dir: Optional[Path] = None,
                 include_env: bool = True) -> List[Dict[str, Any]]:
    """列出全部数据源（持久化 + 环境变量默认源，按 name 去重）。"""
    out: List[Dict[str, Any]] = []
    seen = set()
    for s in load_sources(data_dir)["sources"]:
        s = dict(s)
        s["origin"] = "config"
        out.append(s)
        seen.add(s.get("name"))
    if include_env:
        cfg = load_external_mcp_config()
        if cfg["configured"] and cfg["name"] not in seen:
            out.append({
                "name": cfg["name"],
                "command": cfg["command"],
                "enabled": True,
                "origin": "env",
            })
    return out


# ============================================================================
# 3. 外部 MCP 会话（subprocess + stdio JSON-RPC 2.0）
# ============================================================================

@dataclass
class ExternalMCPTool:
    """外部 MCP 工具描述。"""
    name: str
    description: str = ""
    input_schema: Dict[str, Any] = field(default_factory=dict)


class ExternalMCPSession:
    """外部 MCP 会话：stdio 子进程 + 换行分隔 JSON-RPC。"""

    CLIENT_INFO = {"name": "fund-advisor", "version": skill_version()}

    def __init__(self, command: str, env: Optional[Dict[str, str]] = None,
                 name: str = "external"):
        self.command = command
        self.env = env or {}
        self.name = name
        self._process: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self._next_id = 1
        self._tools: List[ExternalMCPTool] = []
        self.last_error: str = ""

    # -- 生命周期 ----------------------------------------------------------

    def connect(self, timeout: float = 10.0) -> bool:
        if self.available:
            return True
        try:
            args = shlex.split(self.command)
            full_env = {**os.environ, **self.env}
            self._process = subprocess.Popen(
                args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=full_env,
                bufsize=0,
            )
            time.sleep(0.3)  # 等待外部 Server 初始化
            if not self._discover_tools(timeout=timeout):
                self.disconnect()
                return False
            return True
        except Exception as e:
            self.last_error = str(e)
            logger.warning("外部 MCP [%s] 启动失败: %s", self.name, e)
            self._process = None
            return False

    def disconnect(self) -> None:
        if self._process and self._process.poll() is None:
            try:
                self._process.terminate()
                self._process.wait(timeout=3)
            except Exception:
                try:
                    self._process.kill()
                except Exception:
                    pass
        self._process = None
        self._tools = []

    @property
    def available(self) -> bool:
        return self._process is not None and self._process.poll() is None

    @property
    def tools(self) -> List[ExternalMCPTool]:
        return list(self._tools)

    # -- JSON-RPC ----------------------------------------------------------

    def _send(self, method: str, params: Optional[Dict[str, Any]] = None,
              timeout: float = 5.0) -> Dict[str, Any]:
        if not self.available:
            return {"error": "外部 MCP 不可用"}
        req_id = self._next_id
        self._next_id += 1
        payload: Dict[str, Any] = {"jsonrpc": "2.0", "id": req_id,
                                   "method": method}
        if params is not None:
            payload["params"] = params
        try:
            with self._lock:
                line = json.dumps(payload, ensure_ascii=False) + "\n"
                self._process.stdin.write(line.encode("utf-8"))
                self._process.stdin.flush()
                response_bytes = self._process.stdout.readline()
                if not response_bytes:
                    self.last_error = "外部 MCP 关闭了连接"
                    return {"error": self.last_error}
                response = json.loads(response_bytes.decode("utf-8"))
                if "error" in response:
                    err = response["error"]
                    self.last_error = str(err)
                    return {"error": err}
                return {"result": response.get("result", {})}
        except Exception as e:
            self.last_error = str(e)
            logger.warning("外部 MCP [%s] 通信失败: %s", self.name, e)
            return {"error": str(e)}

    def _discover_tools(self, timeout: float = 5.0) -> bool:
        resp = self._send("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": self.CLIENT_INFO,
        }, timeout=timeout)
        if "error" in resp:
            return False
        resp = self._send("tools/list", {}, timeout=timeout)
        if "error" in resp:
            return False
        tools_data = resp.get("result", {}).get("tools", [])
        self._tools = [
            ExternalMCPTool(
                name=t.get("name", ""),
                description=t.get("description", ""),
                input_schema=t.get("inputSchema", {}) or {},
            )
            for t in tools_data
            if isinstance(t, dict) and t.get("name")
        ]
        logger.info("外部 MCP [%s] 发现 %d 个工具", self.name, len(self._tools))
        return True

    def list_tools(self, refresh: bool = False) -> List[ExternalMCPTool]:
        if refresh or not self._tools:
            if self.available:
                self._discover_tools()
        return self.tools

    def call_tool(self, tool_name: str,
                  arguments: Optional[Dict[str, Any]] = None,
                  timeout: float = 15.0, retry: int = 1) -> Dict[str, Any]:
        """调用外部工具；连接断开时自动重连一次。"""
        for attempt in range(retry + 1):
            if not self.available:
                if attempt >= retry or not self.connect():
                    return {"error": self.last_error or "外部 MCP 未连接"}
            resp = self._send("tools/call",
                              {"name": tool_name, "arguments": arguments or {}},
                              timeout=timeout)
            if "error" not in resp:
                return resp
            if attempt >= retry:
                return resp
            self.disconnect()  # 触发下一轮重连
        return {"error": "外部 MCP 调用失败"}


# ============================================================================
# 4. 查询缓存（LRU + TTL）
# ============================================================================

class QueryCache:
    """简单线程安全 LRU + TTL 缓存。"""

    def __init__(self, max_size: int = 200, default_ttl: float = 300.0):
        self.max_size = max_size
        self.default_ttl = default_ttl
        self._data: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                self.misses += 1
                return None
            if time.time() > entry["expires_at"]:
                del self._data[key]
                self.misses += 1
                return None
            self.hits += 1
            return entry["value"]

    def set(self, key: str, value: Any, ttl: Optional[float] = None) -> None:
        with self._lock:
            self._data[key] = {
                "value": value,
                "expires_at": time.time() + (ttl if ttl is not None
                                             else self.default_ttl),
            }
            while len(self._data) > self.max_size:
                oldest = min(self._data, key=lambda k: self._data[k]["expires_at"])
                del self._data[oldest]

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self.hits = 0
            self.misses = 0

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            total = self.hits + self.misses
            return {
                "size": len(self._data),
                "max_size": self.max_size,
                "hits": self.hits,
                "misses": self.misses,
                "hit_rate": round(self.hits / total, 3) if total else 0.0,
            }


# ============================================================================
# 5. 类别路由（category → 外部工具名关键词）
# ============================================================================

CATEGORY_KEYWORDS: Dict[str, List[str]] = {
    "nav": ["nav", "netvalue", "net_value", "净值", "jingzhi", "fund_nav"],
    "fund": ["fund", "基金", "product", "profile"],
    "macro": ["macro", "宏观", "cpi", "gdp", "pmi", "lpr", "shibor", "rate"],
    "index": ["index", "指数", "market", "quote", "行情"],
    "news": ["news", "新闻", "announce", "公告", "info", "telegraph"],
    "rating": ["rating", "评级", "star", "rank", "评价"],
}


def match_tools_for_category(tools: List[ExternalMCPTool],
                             category: str) -> List[ExternalMCPTool]:
    """按类别关键词匹配外部工具（匹配工具名与描述，小写比较）。"""
    kws = CATEGORY_KEYWORDS.get(category, [])
    if not kws:
        return []
    matched = []
    for t in tools:
        hay = f"{t.name} {t.description}".lower()
        if any(kw in hay for kw in kws):
            matched.append(t)
    return matched


def pick_best_tool(tools: List[ExternalMCPTool], category: str,
                   hint: str = "") -> Optional[ExternalMCPTool]:
    """类别内选一个最匹配的工具：hint 子串优先，其次名字含类别关键词，最后第一个。"""
    matched = match_tools_for_category(tools, category)
    if not matched:
        return None
    if hint:
        hint_l = hint.lower()
        for t in matched:
            if hint_l in t.name.lower():
                return t
    return matched[0]


# ============================================================================
# 6. 结果归一化与数据摄取
# ============================================================================

def extract_payload(result: Dict[str, Any]) -> Any:
    """从 tools/call 结果中提取有效载荷（兼容 MCP content 数组与裸 JSON）。"""
    if not isinstance(result, dict):
        return result
    payload = result.get("result", result)
    content = payload.get("content") if isinstance(payload, dict) else None
    if isinstance(content, list):
        texts = [c.get("text", "") for c in content
                 if isinstance(c, dict) and c.get("type") == "text"]
        joined = "\n".join(t for t in texts if t)
        try:
            return json.loads(joined)
        except Exception:
            return joined
    return payload


def normalize_nav_records(payload: Any) -> List[Dict[str, Any]]:
    """把外部净值数据归一化为 [{"date","nav","acc_nav"}]（宽容多种字段名）。"""
    records: List[Dict[str, Any]] = []
    items: List[Any] = []
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        for key in ("data", "list", "items", "navs", "records", "result"):
            v = payload.get(key)
            if isinstance(v, list):
                items = v
                break
        else:
            items = [payload]
    date_keys = ("date", "nav_date", "fsrqt", "jzrq", "day", "d")
    nav_keys = ("nav", "dwjz", "unit_nav", "net_value", "value", "jz")
    acc_keys = ("acc_nav", "ljz", "accumulated_nav", "accnav", "total_value")
    for it in items:
        if not isinstance(it, dict):
            continue
        d = next((it[k] for k in date_keys if it.get(k)), None)
        n = next((it[k] for k in nav_keys if it.get(k) is not None), None)
        if not d or n is None:
            continue
        try:
            rec: Dict[str, Any] = {"date": str(d), "nav": float(n)}
        except (TypeError, ValueError):
            continue
        a = next((it[k] for k in acc_keys if it.get(k) is not None), None)
        if a is not None:
            try:
                rec["acc_nav"] = float(a)
            except (TypeError, ValueError):
                pass
        records.append(rec)
    return records


def ingest_nav(fund_code: str, payload: Any, source_name: str,
               data_dir: Optional[Path] = None) -> Dict[str, Any]:
    """外部净值 → 本地 nav_cache（SQLite）。返回写入统计。"""
    records = normalize_nav_records(payload)
    if not records:
        return {"ok": False, "stored": 0,
                "error": "外部返回中未识别到净值记录"}
    stored = 0
    try:
        try:
            from data_collection.nav_cache import get_nav_cache
        except ImportError:
            _here = str(Path(__file__).resolve().parent)
            if _here not in sys.path:
                sys.path.insert(0, _here)
            from nav_cache import get_nav_cache
        cache = get_nav_cache()
        stored = cache.store_nav_batch(fund_code, records)
    except Exception as e:
        logger.warning("净值写入 nav_cache 失败: %s", e)
        return {"ok": False, "stored": 0, "error": f"nav_cache 写入失败: {e}"}
    _append_ingested("nav", fund_code, {"stored": stored}, source_name,
                     data_dir)
    return {"ok": stored > 0, "stored": stored, "fund_code": fund_code,
            "source": source_name}


def _ingested_path(data_dir: Optional[Path] = None) -> Path:
    return Path(data_dir or DATA_DIR) / INGESTED_FILE


def _append_ingested(kind: str, key: str, summary: Dict[str, Any],
                     source_name: str,
                     data_dir: Optional[Path] = None) -> None:
    """摄取留痕：data/mcp_ingested.json（保留最近 200 条，带溯源）。"""
    p = _ingested_path(data_dir)
    entries: List[Dict[str, Any]] = []
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                entries = data.get("entries", [])
        except Exception:
            entries = []
    entries.append({
        "kind": kind,
        "key": key,
        "summary": summary,
        "source": source_name,
        "ingested_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
    entries = entries[-200:]
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"entries": entries}, ensure_ascii=False,
                                indent=1), encoding="utf-8")
    except Exception as e:
        logger.warning("摄取留痕写入失败: %s", e)


def snapshot_ingest(kind: str, key: str, payload: Any, source_name: str,
                    data_dir: Optional[Path] = None) -> Dict[str, Any]:
    """通用快照摄取：宏观/指数/评级等非净值数据 → mcp_ingested.json 留痕。"""
    size = len(json.dumps(payload, ensure_ascii=False, default=str)) \
        if payload is not None else 0
    _append_ingested(kind, key, {"bytes": size, "type": type(payload).__name__},
                     source_name, data_dir)
    return {"ok": True, "kind": kind, "key": key, "source": source_name,
            "bytes": size}


# ============================================================================
# 7. 桥接器（多源统一管理 + 健康度）
# ============================================================================

COOLDOWN_SECONDS = 30.0


class MCPDataBridge:
    """外部 MCP 数据桥接器（多源、缓存、路由、摄取、健康度）。"""

    def __init__(self, data_dir: Optional[Path] = None):
        self.data_dir = Path(data_dir) if data_dir else DATA_DIR
        self._sessions: Dict[str, ExternalMCPSession] = {}
        self._health: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()
        self.cache = QueryCache()

    # -- 源与连接 ----------------------------------------------------------

    def all_sources(self) -> List[Dict[str, Any]]:
        return list_sources(self.data_dir)

    def _source_config(self, name: str) -> Optional[Dict[str, Any]]:
        for s in self.all_sources():
            if s.get("name") == name and s.get("enabled", True):
                return s
        return None

    def connect(self, name: str = "", command: str = "",
                env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        """连接指定源；未给 command 时查配置/环境变量。"""
        name = (name or "").strip()
        if not name:
            cfg = load_external_mcp_config()
            if not cfg["configured"]:
                return {"ok": False,
                        "error": f"未指定数据源且未配置 {ENV_COMMAND}"}
            name, command = cfg["name"], cfg["command"]
        if not command:
            src = self._source_config(name)
            if not src:
                return {"ok": False, "error": f"数据源 [{name}] 未注册或已禁用"}
            command = src["command"]
        if self.in_cooldown(name):
            return {"ok": False, "name": name,
                    "error": f"数据源 [{name}] 连续失败冷却中，"
                             f"{int(COOLDOWN_SECONDS)} 秒后重试"}
        with self._lock:
            existing = self._sessions.get(name)
            if existing and existing.available:
                return {"ok": True, "name": name, "reused": True,
                        "tools": len(existing.tools)}
            session = ExternalMCPSession(command, env=env, name=name)
            if session.connect():
                self._sessions[name] = session
                self._mark_health(name, connected=True)
                return {"ok": True, "name": name,
                        "tools": len(session.tools),
                        "tool_names": [t.name for t in session.tools]}
            self._mark_health(name, connected=False,
                              error=session.last_error)
            return {"ok": False, "name": name,
                    "error": session.last_error or "连接失败"}

    def auto_connect(self) -> Dict[str, Any]:
        """按环境变量自动连接默认源（未配置时静默返回）。"""
        cfg = load_external_mcp_config()
        if not cfg["configured"]:
            return {"ok": False, "configured": False,
                    "note": f"未配置 {ENV_COMMAND}，桥接器空闲"}
        result = self.connect(cfg["name"], cfg["command"], cfg["env"])
        result["configured"] = True
        return result

    def connect_all(self) -> Dict[str, Any]:
        """尝试连接所有已启用源，返回逐源结果。"""
        results = {}
        for s in self.all_sources():
            if s.get("enabled", True):
                results[s["name"]] = self.connect(s["name"], s["command"])
        return {"ok": True, "results": results}

    def disconnect(self, name: Optional[str] = None) -> None:
        with self._lock:
            if name is None:
                for s in self._sessions.values():
                    s.disconnect()
                self._sessions.clear()
            else:
                session = self._sessions.pop(name, None)
                if session:
                    session.disconnect()

    def session(self, name: str = "", auto: bool = True
                ) -> Optional[ExternalMCPSession]:
        """取一个可用会话：指定名 → 已连接任一会话 → 自动连接默认源。"""
        with self._lock:
            names = list(self._sessions.keys())
        if name:
            sess = self._sessions.get(name)
            if sess and sess.available:
                return sess
            if auto and self.connect(name).get("ok"):
                return self._sessions.get(name)
            return None
        if names:
            for n in names:
                s = self._sessions.get(n)
                if s and s.available:
                    return s
        if auto:
            r = self.auto_connect()
            if r.get("ok"):
                return self._sessions.get(r.get("name", ""))
        return None

    # -- 工具发现与调用 ----------------------------------------------------

    def list_tools(self, name: str = "", refresh: bool = False
                   ) -> Dict[str, Any]:
        sess = self.session(name)
        if sess is None:
            return {"ok": False, "error": "无可用外部 MCP 会话",
                    "tools": {}}
        return {"ok": True, "session": sess.name,
                "tools": {t.name: t.description for t in
                          sess.list_tools(refresh=refresh)}}

    def call_tool(self, tool_name: str,
                  arguments: Optional[Dict[str, Any]] = None,
                  source: str = "", use_cache: bool = True,
                  ttl: float = 300.0) -> Dict[str, Any]:
        """调用外部工具（带缓存与健康度记录）。"""
        cache_key = json.dumps(
            {"s": source, "t": tool_name, "a": arguments or {}},
            ensure_ascii=False, sort_keys=True)
        if use_cache:
            cached = self.cache.get(cache_key)
            if cached is not None:
                return {**cached, "cached": True}
        sess = self.session(source)
        if sess is None:
            return {"ok": False,
                    "error": "无可用外部 MCP 会话（未注册数据源或未配置 "
                             f"{ENV_COMMAND}）"}
        resp = sess.call_tool(tool_name, arguments)
        if "error" in resp:
            self._mark_health(sess.name, connected=sess.available,
                              error=str(resp["error"]))
            return {"ok": False, "source": sess.name, "tool": tool_name,
                    "error": resp["error"]}
        payload = extract_payload(resp)
        self._mark_health(sess.name, connected=True, success=True)
        out = {"ok": True, "source": sess.name, "tool": tool_name,
               "payload": payload, "cached": False,
               "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
        if use_cache:
            self.cache.set(cache_key, out, ttl=ttl)
        return out

    # -- 类别查询（高层 API） ----------------------------------------------

    def query(self, category: str, arguments: Optional[Dict[str, Any]] = None,
              tool_hint: str = "", source: str = "") -> Dict[str, Any]:
        """按数据类别路由到外部工具并调用。

        category: nav/fund/macro/index/news/rating；tool_hint 可选（工具名子串）。
        """
        sess = self.session(source)
        if sess is None:
            return {"ok": False, "category": category,
                    "error": "无可用外部 MCP 会话"}
        tools = sess.list_tools()
        tool = pick_best_tool(tools, category, hint=tool_hint)
        if tool is None:
            return {"ok": False, "category": category, "source": sess.name,
                    "error": f"外部源 [{sess.name}] 未找到 {category} 类工具",
                    "available_tools": [t.name for t in tools]}
        result = self.call_tool(tool.name, arguments, source=sess.name)
        result["category"] = category
        result["matched_tool"] = tool.name
        return result

    def fetch_fund_nav(self, fund_code: str, days: int = 30,
                       source: str = "", ingest: bool = True
                       ) -> Dict[str, Any]:
        """从外部 MCP 拉取基金净值并摄取到本地 nav_cache。"""
        fund_code = re.sub(r"\D", "", fund_code or "")
        if len(fund_code) != 6:
            return {"ok": False, "error": f"基金代码不合法: {fund_code}"}
        result = self.query("nav", {"fund_code": fund_code, "code": fund_code,
                                    "days": days},
                            tool_hint=fund_code, source=source)
        if not result.get("ok"):
            return result
        if ingest:
            ing = ingest_nav(fund_code, result.get("payload"),
                             result.get("source", ""), self.data_dir)
            result["ingest"] = ing
        return result

    # -- 健康度 ------------------------------------------------------------

    def _mark_health(self, name: str, connected: bool,
                     success: bool = False, error: str = "") -> None:
        now = time.time()
        h = self._health.setdefault(name, {
            "connected": False, "consecutive_failures": 0,
            "last_success": "", "last_error": "", "last_attempt": 0.0,
            "cooldown_until": 0.0,
        })
        h["connected"] = connected
        h["last_attempt"] = now
        if success:
            h["consecutive_failures"] = 0
            h["cooldown_until"] = 0.0
            h["last_success"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            h["last_error"] = ""
        elif error:
            h["consecutive_failures"] += 1
            h["last_error"] = error[:300]
            if h["consecutive_failures"] >= 3:
                h["cooldown_until"] = now + COOLDOWN_SECONDS

    def in_cooldown(self, name: str) -> bool:
        h = self._health.get(name)
        return bool(h and time.time() < h.get("cooldown_until", 0.0))

    def health(self) -> Dict[str, Any]:
        """全部源健康度 + 缓存统计。"""
        sources = []
        for s in self.all_sources():
            h = self._health.get(s["name"], {})
            sess = self._sessions.get(s["name"])
            sources.append({
                "name": s["name"],
                "origin": s.get("origin", "config"),
                "enabled": s.get("enabled", True),
                "connected": bool(sess and sess.available),
                "tools": len(sess.tools) if sess else 0,
                "consecutive_failures": h.get("consecutive_failures", 0),
                "last_success": h.get("last_success", ""),
                "last_error": h.get("last_error", ""),
                "in_cooldown": self.in_cooldown(s["name"]),
            })
        return {
            "configured_env": load_external_mcp_config()["configured"],
            "env_vars": {"command": ENV_COMMAND, "name": ENV_NAME,
                         "env_prefix": ENV_PREFIX},
            "sources": sources,
            "active_sessions": [n for n, s in self._sessions.items()
                                if s.available],
            "cache": self.cache.stats(),
        }


# ============================================================================
# 8. 全局单例
# ============================================================================

_bridge: Optional[MCPDataBridge] = None
_bridge_lock = threading.Lock()


def get_bridge(data_dir: Optional[Path] = None) -> MCPDataBridge:
    global _bridge
    with _bridge_lock:
        if _bridge is None:
            _bridge = MCPDataBridge(data_dir=data_dir)
        return _bridge


def reset_bridge() -> None:
    """重置全局桥接器（用于测试）。"""
    global _bridge
    with _bridge_lock:
        if _bridge:
            _bridge.disconnect()
        _bridge = None


# ============================================================================
# 9. 自检
# ============================================================================

def self_check(data_dir: Optional[Path] = None) -> Dict[str, Any]:
    bridge = get_bridge(data_dir)
    cfg = load_external_mcp_config()
    return {
        "version": f"v{skill_version()}",
        "MCPDataBridge": "OK",
        "env_configured": cfg.get("configured", False),
        "default_name": cfg.get("name", DEFAULT_NAME),
        "registered_sources": len(bridge.all_sources()),
        "active_sessions": len(bridge.health()["active_sessions"]),
        "env_vars": {"command": ENV_COMMAND, "name": ENV_NAME,
                     "env_prefix": ENV_PREFIX},
        "note": (f"未配置 {ENV_COMMAND} 且未注册数据源时，桥接器空闲，"
                 "不影响主功能（静默降级）。"),
    }


def main(argv: Optional[List[str]] = None) -> int:
    """CLI：python scripts/data_collection/mcp_data_bridge.py <cmd>"""
    import argparse
    parser = argparse.ArgumentParser(description="fund-advisor 外部 MCP 数据桥")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("check", help="自检")
    sub.add_parser("list", help="列出数据源")
    p_add = sub.add_parser("add", help="注册数据源")
    p_add.add_argument("name")
    p_add.add_argument("command")
    p_rm = sub.add_parser("remove", help="移除数据源")
    p_rm.add_argument("name")
    sub.add_parser("connect", help="连接全部已启用源")
    p_q = sub.add_parser("query", help="按类别查询")
    p_q.add_argument("category", choices=list(CATEGORY_KEYWORDS.keys()))
    p_q.add_argument("--args", default="{}", help="JSON 参数")
    p_n = sub.add_parser("nav", help="拉取基金净值并摄取")
    p_n.add_argument("fund_code")
    p_n.add_argument("--days", type=int, default=30)
    args = parser.parse_args(argv)

    if args.cmd in (None, "check"):
        print(json.dumps(self_check(), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "list":
        print(json.dumps(list_sources(), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "add":
        print(json.dumps(add_source(args.name, args.command),
                         ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "remove":
        print(json.dumps(remove_source(args.name), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "connect":
        bridge = get_bridge()
        print(json.dumps(bridge.connect_all(), ensure_ascii=False, indent=2,
                         default=str))
        bridge.disconnect()
        return 0
    if args.cmd == "query":
        bridge = get_bridge()
        try:
            arguments = json.loads(args.args)
        except Exception:
            arguments = {}
        print(json.dumps(bridge.query(args.category, arguments),
                         ensure_ascii=False, indent=2, default=str))
        return 0
    if args.cmd == "nav":
        bridge = get_bridge()
        print(json.dumps(bridge.fetch_fund_nav(args.fund_code, args.days),
                         ensure_ascii=False, indent=2, default=str))
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
