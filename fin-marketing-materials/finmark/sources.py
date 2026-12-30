"""来源注册表：加载/校验 config/sources.yaml，支持多平台收集器与渠道扩展参数。"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .models import InstitutionType, Channel
from .collectors_base import available_collector_names

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "sources.yaml"

_KNOWN_CH_KEYS = {
    "channel", "collector", "enabled", "start_urls", "include_keywords", "note",
    "headers", "options", "exclude_keywords",
}


def _as_list(v) -> list:
    if v is None:
        return []
    if isinstance(v, str):
        return [v]
    return list(v)


@dataclass
class ChannelSource:
    channel: str                 # Channel.value
    collector: str = "web"       # web / rss / search / wechat / weibo / bilibili / douyin / xueqiu / api / browser / import ...
    enabled: bool = True
    start_urls: list = field(default_factory=list)
    include_keywords: list = field(default_factory=list)
    note: str = ""
    headers: dict = field(default_factory=dict)         # 自定义请求头/Cookie（值支持 ${ENV_VAR}）
    options: dict = field(default_factory=dict)         # 收集器专属参数（max_items/query/...）
    exclude_keywords: list = field(default_factory=list)

    def __post_init__(self):
        self.start_urls = _as_list(self.start_urls)
        self.include_keywords = _as_list(self.include_keywords)
        self.exclude_keywords = _as_list(self.exclude_keywords)
        self.headers = dict(self.headers or {})
        self.options = dict(self.options or {})


@dataclass
class Institution:
    name: str
    type: str                    # InstitutionType.value
    channels: list = field(default_factory=list)  # list[ChannelSource]

    def enabled_channels(self):
        return [c for c in self.channels if c.enabled]


def _parse_channel(raw: dict) -> ChannelSource:
    if not isinstance(raw, dict):
        raise ValueError(f"渠道配置必须为字典，收到: {type(raw).__name__}")
    known = {k: v for k, v in raw.items() if k in _KNOWN_CH_KEYS}
    # 兼容把收集器参数直接平铺在渠道下（如 max_links: 20）：归入 options
    extra = {k: v for k, v in raw.items() if k not in _KNOWN_CH_KEYS}
    if extra:
        opts = dict(known.get("options") or {})
        for k, v in extra.items():
            opts.setdefault(k, v)
        known["options"] = opts
    return ChannelSource(**known)


class SourceRegistry:
    def __init__(self, institutions: list):
        self._institutions = institutions

    @classmethod
    def from_dict(cls, data: dict) -> "SourceRegistry":
        raw = (data or {}).get("institutions") or []
        institutions = []
        for item in raw:
            if not isinstance(item, dict) or "name" not in item or "type" not in item:
                raise ValueError(f"机构条目缺少 name/type 字段: {item}")
            channels = [_parse_channel(c) for c in (item.get("channels") or [])]
            institutions.append(Institution(name=item["name"], type=item["type"], channels=channels))
        reg = cls(institutions)
        reg.validate()
        return reg

    @classmethod
    def load(cls, path=None) -> "SourceRegistry":
        path = Path(path or DEFAULT_CONFIG)
        if not path.exists():
            raise FileNotFoundError(f"来源注册表不存在: {path}")
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as e:
            raise ValueError(f"来源注册表 YAML 语法错误 ({path}): {e}") from e
        return cls.from_dict(data)

    @classmethod
    def load_merged(cls, path=None, user_path=None) -> "SourceRegistry":
        """内置注册表 + 用户维护名单合并。

        用户文件（user_sources.yaml）结构：
          disable: [机构名...]          # 停用内置或用户机构
          institutions: [{name,type,channels...}]  # 新增；同名覆盖内置
        user_path 为 "__skip__" 时跳过用户名单（测试用）。
        """
        base_path = Path(path or DEFAULT_CONFIG)
        if not base_path.exists():
            raise FileNotFoundError(f"来源注册表不存在: {base_path}")
        try:
            base = yaml.safe_load(base_path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as e:
            raise ValueError(f"来源注册表 YAML 语法错误 ({base_path}): {e}") from e
        base_insts = {i["name"]: i for i in base.get("institutions") or []}
        disabled = set()
        if user_path != "__skip__":
            if user_path:
                user_file = Path(user_path)
            else:
                sibling = base_path.parent / "user_sources.yaml"
                default_u = Path(DEFAULT_CONFIG).parent / "user_sources.yaml"
                user_file = sibling if sibling.exists() else default_u
            if user_file.exists():
                try:
                    user = yaml.safe_load(user_file.read_text(encoding="utf-8")) or {}
                except yaml.YAMLError as e:
                    raise ValueError(f"用户名单 YAML 语法错误 ({user_file}): {e}") from e
                if not isinstance(user, dict):
                    raise ValueError(f"用户名单格式错误（应为字典）: {user_file}")
                disabled = set(_as_list(user.get("disable")))
                for item in user.get("institutions") or []:
                    base_insts[item["name"]] = item  # 同名覆盖内置
        merged = [i for name, i in base_insts.items() if name not in disabled]
        return cls.from_dict({"institutions": merged})

    def validate(self):
        names = set()
        valid_types = {t.value for t in InstitutionType}
        valid_channels = {c.value for c in Channel}
        valid_collectors = set(available_collector_names())
        for inst in self._institutions:
            if not inst.name:
                raise ValueError("机构名称不能为空")
            if inst.name in names:
                raise ValueError(f"机构名称重复: {inst.name}")
            names.add(inst.name)
            if inst.type not in valid_types:
                raise ValueError(f"{inst.name}: 未知机构类型 {inst.type}")
            for ch in inst.channels:
                if ch.channel not in valid_channels:
                    raise ValueError(f"{inst.name}: 未知渠道 {ch.channel}")
                if ch.collector not in valid_collectors:
                    raise ValueError(f"{inst.name}: 未知收集器 {ch.collector}")

    def institutions(self, types=None, names=None) -> list:
        out = self._institutions
        if types:
            out = [i for i in out if i.type in set(types)]
        if names:
            out = [i for i in out if i.name in set(names)]
        return list(out)

    def by_type(self) -> dict:
        d = {}
        for i in self._institutions:
            d.setdefault(i.type, []).append(i)
        return d

    def count(self, type: str = None) -> int:
        if type is None:
            return len(self._institutions)
        return sum(1 for i in self._institutions if i.type == type)

    def enabled_source_count(self) -> int:
        return sum(len(i.enabled_channels()) for i in self._institutions)

    def names(self, type: str = None) -> list:
        return [i.name for i in self.institutions(types=[type] if type else None)]
