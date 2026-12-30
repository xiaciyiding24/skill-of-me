"""收集流水线：来源遍历 → 分类 → 去重 → 统一资产下载 → 入库归档，失败隔离 + 断点状态。

并行模型：
- workers>1 时来源并行 fetch（线程内只做网络请求，不触碰 storage/stats/state）；
- 去重、下载落盘与 SQLite 写入统一在主线程合并执行（保证线程安全、按域配速与文件落盘顺序）；
- download 默认 False（程序化调用与旧测试不额外发起详情页/二进制网络请求）；
  CLI `collect` / `all` 默认开启下载（--no-download 可关闭）。
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path

from .classify import classify_material
from .dedup import filter_new
from .models import Material, InstitutionType
from .sources import SourceRegistry
from finmark.collectors___init__ import build_collectors


@dataclass
class RunStats:
    started_at: str = ""
    finished_at: str = ""
    sources_total: int = 0
    sources_ok: int = 0
    sources_failed: int = 0
    found: int = 0          # 采集到的候选条数
    new: int = 0            # 去重后新入库条数
    dup: int = 0            # 重复条数
    downloaded_files: int = 0  # 本次新下载/导入落盘的资产文件数
    download_errors: int = 0   # 本次资产下载失败个数（详情见 assets 清单）
    errors: list = field(default_factory=list)  # [{institution, channel, kind, message}]

    def to_dict(self):
        return asdict(self)


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


class Pipeline:
    def __init__(self, registry: SourceRegistry, collectors: dict, storage,
                 state_path=None, downloader=None, http=None):
        self.registry = registry
        self.collectors = collectors
        self.storage = storage
        self.downloader = downloader
        self.state_path = Path(state_path) if state_path else Path(storage.root) / "state.json"
        self.http = http or getattr(downloader, "http", None) or self._infer_http(collectors)

    @staticmethod
    def _infer_http(collectors):
        for c in (collectors or {}).values():
            h = getattr(c, "http", None)
            if h is not None:
                return h
        return None

    # ---------------- 状态 ----------------
    def load_state(self) -> dict:
        if self.state_path.exists():
            try:
                return json.loads(self.state_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                return {}
        return {}

    def save_state(self, state: dict):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_name(self.state_path.name + ".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.state_path)

    @staticmethod
    def source_key(institution, channel_source) -> str:
        return f"{institution.name}|{channel_source.channel}"

    # ---------------- 主流程 ----------------
    def _fetch_source(self, inst, ch):
        """采集单个来源（线程安全：只做网络 fetch，不触碰共享状态）。

        Returns: (key, inst, ch, result_or_None, error_list)
          error_list 为本源新增的统计错误条目（no_collector / exception）。
        """
        key = self.source_key(inst, ch)
        collector = self.collectors.get(ch.collector)
        if collector is None:
            return (key, inst, ch, None,
                    [{"institution": inst.name, "channel": ch.channel,
                      "kind": "no_collector",
                      "message": f"未注册的收集器: {ch.collector}"}])
        try:
            result = collector.fetch(inst, ch)
        except Exception as e:  # 失败隔离：单个来源异常不影响整体
            return (key, inst, ch, None,
                    [{"institution": inst.name, "channel": ch.channel,
                      "kind": "exception", "message": str(e)[:200]}])
        return (key, inst, ch, result, [])

    def _ensure_downloader(self, download_policy=None):
        if self.downloader is not None:
            return self.downloader
        http = self.http
        if http is None:
            from .http import HttpClient
            http = self.http = HttpClient(min_interval=2.0)
        from .downloader import AssetDownloader, DownloadPolicy
        policy = download_policy or DownloadPolicy()
        self.downloader = AssetDownloader(http, self.storage, policy)
        return self.downloader

    def run(self, types=None, names=None, limit_sources=None,
            classify: bool = True, save_meta: bool = True,
            workers: int = 4, download=None, download_policy=None,
            extra_institutions: list = None, channel_source_override=None) -> RunStats:
        """执行采集流水线。

        download: None 时若注入了 downloader 则执行下载，否则不执行（兼容旧行为）。
        extra_institutions: 追加临时机构列表（如 CLI --url/--url-file 构建的导入机构）。
        channel_source_override: 仅采集指定 channel/collector 的渠道（预留过滤扩展）。
        """
        should_download = (self.downloader is not None) if download is None else bool(download)
        downloader = self._ensure_downloader(download_policy) if (should_download and save_meta) else None

        stats = RunStats(started_at=_now())
        state = self.load_state()
        per_source = state.setdefault("per_source", {})

        # 先构建任务清单（尊重 limit_sources 上限）
        tasks = []
        institutions = list(self.registry.institutions(types=types, names=names))
        if extra_institutions:
            institutions.extend(extra_institutions)
        for inst in institutions:
            ch_list = inst.enabled_channels()
            if types and inst not in self.registry.institutions(types=types) and inst in (extra_institutions or []):
                # 追加的导入机构若类型不匹配 --types 过滤则跳过
                if inst.type not in set(types):
                    continue
            for ch in ch_list:
                if limit_sources is not None and len(tasks) >= limit_sources:
                    break
                if channel_source_override is not None and ch.collector not in channel_source_override:
                    continue
                tasks.append((inst, ch))
        stats.sources_total = len(tasks)

        def _merge(key, inst, ch, result, extra_errors):
            """主线程合并单源结果（storage 写入/下载/统计/状态，保证线程安全）"""
            if extra_errors:
                for e in extra_errors:
                    stats.errors.append(e)
                stats.sources_failed += 1
                rec = per_source.setdefault(key, {})
                rec["fail_count"] = rec.get("fail_count", 0) + 1
                rec["last_error"] = str(extra_errors[0].get("message", ""))[:200]
            if result is None:
                return
            candidates = result.materials
            stats.found += len(candidates)
            if classify:
                for m in candidates:
                    mtype, form, tags = classify_material(m.title, m.summary, m.url)
                    m.material_type = mtype.value
                    # 平台收集器已明确指定视频形式时保留（避免弱信号覆盖）
                    if m.material_form == "article" or ch.collector not in ("bilibili", "douyin"):
                        m.material_form = form.value
                    m.tags = tags
            new, dup = filter_new(candidates, self.storage)
            stats.dup += dup
            for m in new:
                if self.storage.add(m):
                    stats.new += 1
                    if downloader is not None:
                        before = len(m.local_files or [])
                        try:
                            downloader.process(m, ch)
                        except Exception as e:  # noqa: BLE001 - 下载异常绝不拖垮采集入库
                            m.download_status = "failed"
                            m.extra["download_fatal"] = str(e)[:200]
                        stats.downloaded_files += max(0, len(m.local_files or []) - before)
                        stats.download_errors += sum(
                            1 for a in (m.extra.get("assets") or []) if a.get("status") == "error")
                        if classify and not m.extra.get("platform"):
                            mtype, form, tags = classify_material(m.title, m.summary, m.url)
                            m.material_type = mtype.value
                            m.material_form = form.value
                            m.tags = tags
                    if save_meta:
                        self.storage.save_meta(m)
            for e in result.errors:
                stats.errors.append({"institution": e.institution, "channel": e.channel,
                                     "kind": e.kind, "message": e.message, "url": getattr(e, "url", "")})
            if result.errors:
                stats.sources_failed += 1
                rec = per_source.setdefault(key, {})
                rec["fail_count"] = rec.get("fail_count", 0) + 1
                rec["last_error"] = result.errors[0].message[:200]
            else:
                stats.sources_ok += 1
                rec = per_source.setdefault(key, {})
                rec.update({"last_success": _now(), "fail_count": 0, "last_error": ""})
            # 单源完成后即落盘 state（中途 Ctrl+C 也保留断点与进度统计）
            self.save_state(state)

        workers = max(1, min(int(workers or 1), 8))
        try:
            if workers == 1 or len(tasks) <= 1:
                for inst, ch in tasks:
                    key, inst2, ch2, result, errs = self._fetch_source(inst, ch)
                    _merge(key, inst2, ch2, result, errs)
            else:
                with ThreadPoolExecutor(max_workers=workers) as ex:
                    futures = {ex.submit(self._fetch_source, inst, ch): (inst, ch)
                               for inst, ch in tasks}
                    for fut in as_completed(futures):
                        inst, ch = futures[fut]
                        try:
                            key, inst2, ch2, result, errs = fut.result()
                        except Exception as e:  # 兜底：线程内未捕获异常
                            key = self.source_key(inst, ch)
                            result, errs = None, [
                                {"institution": inst.name, "channel": ch.channel,
                                 "kind": "exception", "message": str(e)[:200]}]
                        _merge(key, inst, ch, result, errs)
        finally:
            # 即使 KeyboardInterrupt 中断，也把已完成的合并统计落盘后再向上抛出
            stats.finished_at = _now()
            state["last_run"] = stats.to_dict()
            self.save_state(state)
        return stats
