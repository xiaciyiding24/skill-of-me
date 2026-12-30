"""机构名单维护：用户自定义名单（config/user_sources.yaml）的增删启停。

内置 sources.yaml 不直接改，用户维护写入 user_sources.yaml：
  disable: [机构名...]                      # 停用（内置或用户机构均可）
  institutions: [{name, type, channels}]    # 新增机构；同名覆盖内置

写入采用“临时文件 + 原子替换”，避免中途异常损坏用户 YAML。
"""
from __future__ import annotations

import os
from pathlib import Path

import yaml

from .models import InstitutionType, Channel
from .sources import DEFAULT_CONFIG, SourceRegistry
from .collectors_base import available_collector_names

DEFAULT_USER_CONFIG = Path(DEFAULT_CONFIG).parent / "user_sources.yaml"

_VALID_TYPES = {t.value for t in InstitutionType}
_VALID_CHANNELS = {c.value for c in Channel}


def load_user(path=None) -> dict:
    p = Path(path or DEFAULT_USER_CONFIG)
    if not p.exists():
        return {"disable": [], "institutions": []}
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise ValueError(f"用户名单 YAML 语法错误 ({p}): {e}") from e
    if not isinstance(data, dict):
        raise ValueError(f"用户名单格式错误（应为字典）: {p}")
    data.setdefault("disable", [])
    data.setdefault("institutions", [])
    data["disable"] = list(data["disable"] or [])
    data["institutions"] = list(data["institutions"] or [])
    return data


def save_user(data: dict, path=None) -> str:
    p = Path(path or DEFAULT_USER_CONFIG)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                   encoding="utf-8")
    os.replace(str(tmp), str(p))
    return str(p)


def _validate_entry(name: str, type_: str, channels: list) -> str:
    if not name or not name.strip():
        return "机构名称不能为空"
    if type_ not in _VALID_TYPES:
        return f"未知机构类型 {type_}，支持：{'/'.join(sorted(_VALID_TYPES))}"
    valid_collectors = set(available_collector_names())
    for ch in channels:
        if ch.get("channel") not in _VALID_CHANNELS:
            return f"未知渠道 {ch.get('channel')}（支持：{'/'.join(sorted(_VALID_CHANNELS))}）"
        coll = ch.get("collector", "web")
        if coll not in valid_collectors:
            return f"未知收集器 {coll}（支持：{'/'.join(sorted(valid_collectors))}）"
        if not ch.get("start_urls") and coll not in ("search",):
            # search 可无 start_urls（用机构名拼查询）；browser 建议给 start_urls 但允许后补
            if coll != "browser":
                return f"{coll} 收集器需要提供 start_urls（或 --url）"
    return ""


def add_institution(name: str, type_: str, url, channel: str = "official_site",
                    keywords=None, collector: str = "web", path=None,
                    exclude_keywords=None, headers=None, options=None,
                    enabled: bool = True, note: str = "") -> dict:
    """新增（或同名覆盖）一家机构。url 可为单个字符串或 URL 列表。

    可选 headers 支持 ``{"Cookie": "${MY_COOKIE}"}`` 形式（值留占位符即可）。
    """
    urls = [u.strip() for u in ([url] if isinstance(url, str) else list(url or [])) if u and u.strip()]
    ch = {"channel": channel, "collector": collector, "enabled": bool(enabled),
          "start_urls": urls, "include_keywords": list(keywords or [])}
    if exclude_keywords:
        ch["exclude_keywords"] = list(exclude_keywords)
    if headers:
        ch["headers"] = dict(headers)
    if options:
        ch["options"] = dict(options)
    if note:
        ch["note"] = note
    err = _validate_entry(name, type_, [ch])
    if err:
        return {"success": False, "error": err}
    try:
        data = load_user(path)
    except ValueError as e:
        return {"success": False, "error": str(e)}
    entry = {"name": name.strip(), "type": type_, "channels": [ch]}
    replaced = False
    for i, item in enumerate(data["institutions"]):
        if item.get("name") == entry["name"]:
            data["institutions"][i] = entry
            replaced = True
            break
    if not replaced:
        data["institutions"].append(entry)
    # 若在停用名单里，新增视为重新启用
    if entry["name"] in data["disable"]:
        data["disable"].remove(entry["name"])
    save_user(data, path)
    return {"success": True, "name": entry["name"], "action": "replaced" if replaced else "added",
            "user_config": str(path or DEFAULT_USER_CONFIG)}


def remove_institution(name: str, path=None) -> dict:
    """移除机构：用户机构直接删条目；内置机构加入 disable（等效停用）。"""
    data = load_user(path)
    for i, item in enumerate(data["institutions"]):
        if item.get("name") == name:
            data["institutions"].pop(i)
            save_user(data, path)
            return {"success": True, "name": name, "action": "removed_user_entry"}
    if name not in data["disable"]:
        data["disable"].append(name)
        save_user(data, path)
    return {"success": True, "name": name, "action": "disabled_builtin"}


def set_enabled(name: str, enabled: bool, path=None) -> dict:
    data = load_user(path)
    if enabled:
        if name in data["disable"]:
            data["disable"].remove(name)
            save_user(data, path)
        return {"success": True, "name": name, "enabled": True}
    if name not in data["disable"]:
        data["disable"].append(name)
        save_user(data, path)
    return {"success": True, "name": name, "enabled": False}


def list_status(path=None, user_path=None) -> list:
    """返回 [(name, type, origin, enabled)]：origin ∈ builtin/user/override/disabled。"""
    reg = SourceRegistry.load(path)
    builtin_names = set(reg.names())
    data = load_user(user_path)
    user_names = {i["name"] for i in data["institutions"]}
    disabled = set(data["disable"])
    merged = SourceRegistry.load_merged(path, user_path or DEFAULT_USER_CONFIG)
    out = []
    for inst in merged.institutions():
        origin = "user" if inst.name in user_names and inst.name not in builtin_names else \
                 ("override" if inst.name in user_names else "builtin")
        out.append((inst.name, inst.type, origin, True))
    for name in sorted(disabled):
        if name in {i.name for i in merged.institutions()}:
            continue
        t = next((i["type"] for i in data["institutions"] if i["name"] == name), None) or \
            next((i.type for i in reg.institutions() if i.name == name), "?")
        out.append((name, t, "disabled", False))
    return out
