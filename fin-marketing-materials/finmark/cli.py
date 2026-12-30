"""命令行入口：collect / download / analyze / report / package / all / sources / kb / doctor / platforms。

字节码守卫：入口模块显式声明 sys.dont_write_bytecode = True。
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import importlib.metadata
import json
import os
import shutil
import sqlite3
from pathlib import Path

import yaml

from . import __version__, registry_admin
from .analyze import full_analysis
from finmark.collectors___init__ import build_collectors
from .collectors_base import available_collector_names as _avail_names
from .downloader import AssetDownloader, DownloadPolicy, DEFAULT_DOWNLOAD_KINDS, ALL_DOWNLOAD_KINDS
from .http import HttpClient
from .models import InstitutionType, Channel
from .sources import SourceRegistry, ChannelSource, Institution
from .package import build_deliverable, export_csv
from .pipeline import Pipeline
from .report import build_report
from .storage import Storage
from finmark import kb_sync as kb_sync

# 各收集器对应的默认渠道值（sources add 未显式 --channel 时使用）
COLLECTOR_DEFAULT_CHANNEL = {
    "web": "official_site", "rss": "rss", "search": "search",
    "wechat": "wechat", "weibo": "weibo", "bilibili": "bilibili",
    "douyin": "douyin", "xueqiu": "xueqiu", "api": "official_site",
    "browser": "official_site", "import": "other",
}

PLATFORM_MATRIX = [
    {"platform": "通用网页/官网", "collector": "web", "channels": ["official_site", "tt_fund", "ant_fortune", "tx_licai"],
     "examples": ["https://www.example.com/news"], "auth": "无需登录（自定义 Cookie 可选）",
     "downloads": ["HTML", "正文 txt", "封面/正文图", "PDF/Office 附件（可选视频音频）"],
     "notes": "同域链接扫描 + 详情页富化；JS 重页面可切 collector: browser"},
    {"platform": "RSS / Atom", "collector": "rss", "channels": ["rss"],
     "examples": ["https://example.com/feed.xml"], "auth": "无需登录",
     "downloads": ["正文 txt/HTML", "缩略图/封面", "enclosure 附件（音频/文档）"],
     "notes": "兼容 RSS2 与 Atom，优先 rel=alternate 链接，自动解析相对路径"},
    {"platform": "搜索引擎发现", "collector": "search", "channels": ["search"],
     "examples": ["query_template: site:example.com {name} 投教"], "auth": "无需登录（易触发风控）",
     "downloads": ["元数据 + 链接，后续走统一下载"],
     "notes": "支持 bing/baidu/sogou/so360，自动解码必应跳转链接，默认 enabled=false"},
    {"platform": "微信公众号", "collector": "wechat", "channels": ["wechat"],
     "examples": ["https://mp.weixin.qq.com/s/xxxxx", "直接粘贴带链接的分享文案"],
     "auth": "公开文章直链通常可读；触发环境异常验证时需等待或配置 Cookie",
     "downloads": ["原始 HTML", "正文 txt", "封面与正文图片（mmbiz 防盗链 Referer 已处理）"],
     "notes": "绝不绕过微信安全验证；图片数据已预提取不重复请求文章页"},
    {"platform": "微博", "collector": "weibo", "channels": ["weibo"],
     "examples": ["https://weibo.com/123456/AbCdEf", "https://weibo.com/u/123456", "m.weibo.cn/status/..."],
     "auth": "公开移动接口部分可匿名；用户时间线/受限微博通常需 Cookie (${WEIBO_COOKIE})",
     "downloads": ["微博正文 txt", "原图（pics.large）", "公开视频（可选开启 video 类型）"],
     "notes": "支持单条微博、用户时间线（container_id/user_ids）、长微博展开"},
    {"platform": "哔哩哔哩 (B站)", "collector": "bilibili", "channels": ["bilibili"],
     "examples": ["https://www.bilibili.com/video/BVxxxxxxxx", "https://b23.tv/xxxx", "https://space.bilibili.com/12345"],
     "auth": "视频信息与封面通常公开可读；UP主空间需 WBI 签名（已内置），-412 风控需 Cookie",
     "downloads": ["封面海报", "标题/简介/发布时间元数据", "低清预览流（需 download_video + --download-kinds 含 video）"],
     "notes": "默认不下载完整版权视频流，只落封面与元数据/文本"},
    {"platform": "抖音", "collector": "douyin", "channels": ["douyin"],
     "examples": ["7.94 复制打开抖音... https://v.douyin.com/xxxx/", "https://www.douyin.com/video/7xxxxxxxxxxxx"],
     "auth": "网页端常遇登录墙/滑块（不绕过）；可配置 ${DOUYIN_COOKIE} 或改用 browser",
     "downloads": ["公开可解析时的封面与文案 txt", "公开视频地址（可选）"],
     "notes": "无法匿名解析时如实报 auth_required/blocked，可改用 import 导入截图+文案 CSV"},
    {"platform": "雪球", "collector": "xueqiu", "channels": ["xueqiu"],
     "examples": ["https://xueqiu.com/123456/12345678", "https://xueqiu.com/u/123456"],
     "auth": "先访问首页预热 xq_a_token 并自动重试一次；失败时建议 ${XUEQIU_COOKIE}",
     "downloads": ["正文文本 txt", "配图", "元数据 JSON"],
     "notes": "支持单条动态与用户时间线"},
    {"platform": "小红书/视频号/快手/知乎等 JS 或登录态平台", "collector": "browser", "channels": ["xiaohongshu", "video_account", "kuaishou", "zhihu", "other"],
     "examples": ["collector: browser + start_urls + headers.Cookie: ${PLATFORM_COOKIE}"],
     "auth": "按平台要求提供用户自有 Cookie；不绕过验证码",
     "downloads": ["页面链接 / 详情图文图片与正文文本（依 mode=detail 或 links）"],
     "notes": "可选依赖 Playwright，优先调用系统 Edge/Chrome，无需下载 Chromium"},
    {"platform": "通用 JSON API", "collector": "api", "channels": ["official_site", "news_app", "other"],
     "examples": ["options: {list_path: data.list, title_key: title, url_template: 'https://x.com/a/{id}.html'}"],
     "auth": "支持自定义 headers / Cookie / POST json_body",
     "downloads": ["列表元数据 + 封面图（可选开启详情回抓）"],
     "notes": "点分路径映射 list/title/url/date/summary，支持模板拼 URL"},
    {"platform": "URL/分享文案/清单/本地文件导入", "collector": "import", "channels": ["other", "official_site", "wechat", "douyin"],
     "examples": ["--url https://...", "--url-file links.csv", "本地海报.jpg", "CSV 含 title,url,image 列"],
     "auth": "继承被路由平台的要求；本地文件无需网络",
     "downloads": ["本地文件复制归档", "CSV/JSON/XLSX 中的图片/附件 URL 下载", "链接平台路由富化"],
     "notes": "支持 csv/tsv/json/jsonl/xlsx/txt 清单与中文列名；本地图片/PDF/docx 直接归档并提取文本"},
]


# ---------------------------------------------------------------- 解析器
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="finmark",
        description="金融营销素材收集整理与全平台下载：网页/RSS/公众号/微博/B站/抖音/雪球/API/浏览器/多源导入")
    p.add_argument("--config", default=None, help="sources.yaml 路径（默认包内 config）")
    p.add_argument("--out", default="output", help="输出根目录（默认 ./output）")
    p.add_argument("--user-config", default=None, help="自定义用户名单 user_sources.yaml 路径")
    p.add_argument("--settings", default=None, help="全局参数配置文件 settings.yaml 路径")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--types", nargs="*", default=None,
                        help="机构类型过滤: fund wmc bank insurance broker_am edu_platform "
                             "media regulator platform other")
        sp.add_argument("--names", nargs="*", default=None, help="机构名过滤")
        sp.add_argument("--limit-sources", type=int, default=None, help="限制来源数（试运行）")
        sp.add_argument("--workers", type=int, default=4,
                        help="来源并行采集线程数（默认 4，1=串行）")

    def net_and_download(sp):
        sp.add_argument("--min-interval", type=float, default=None, help="单域最小请求间隔秒数（默认 2.0）")
        sp.add_argument("--timeout", type=float, default=None, help="HTTP 超时秒数（默认 15）")
        sp.add_argument("--retries", type=int, default=None, help="失败重试次数（默认 2）")
        sp.add_argument("--proxy", default=None, help="HTTP 代理（如 http://127.0.0.1:7890，或用 HTTPS_PROXY 环境变量）")
        sp.add_argument("--no-verify-ssl", action="store_true", help="关闭 SSL 证书校验（仅排查内网自签证书时使用）")
        sp.add_argument("--no-robots", action="store_true", help="关闭 robots.txt 协议校验（CLI 采集默认开启）")
        sp.add_argument("--download", dest="download", action="store_const", const=True, default=None,
                        help="开启资产下载与正文富化（collect/all 默认开启）")
        sp.add_argument("--no-download", dest="download", action="store_const", const=False,
                        help="只采集元数据，不下载正文与文件")
        sp.add_argument("--download-kinds", nargs="*", default=None,
                        help="要下载的文件类别（默认 html text image document；可指定 video audio 或 all）")
        sp.add_argument("--max-file-mb", type=float, default=None, help="单文件大小上限 MB（默认 50）")
        sp.add_argument("--max-files-per-item", type=int, default=None, help="单素材二进制文件数上限（默认 8）")
        sp.add_argument("--max-images-per-item", type=int, default=None, help="单素材图片数上限（默认 6）")
        sp.add_argument("--no-detail-fetch", action="store_true", help="不回抓详情页（仅落收集器候选与预提取资产）")

    def adhoc_input(sp):
        sp.add_argument("--url", action="append", dest="urls", default=None,
                        help="直接指定要采集的 URL / 分享文案 / 本地文件路径（可重复传入）")
        sp.add_argument("--url-file", default=None,
                        help="导入清单文件路径（支持 txt/csv/tsv/json/jsonl/xlsx）")
        sp.add_argument("--institution", default="手工导入", help="--url/--url-file 导入时归属的机构名")
        sp.add_argument("--institution-type", default="other", help="导入机构类型（默认 other，可选 fund/bank 等）")
        sp.add_argument("--with-sources", action="store_true",
                        help="与 --url/--url-file 同时使用时，仍采集 config 中的机构来源（默认只采集传入链接）")

    sp_col = sub.add_parser("collect", help="采集素材、下载文件并归档")
    common(sp_col)
    net_and_download(sp_col)
    adhoc_input(sp_col)
    sp_col.add_argument("--cookie", default=None, help="默认请求 Cookie（建议填 ${MY_COOKIE} 环境变量引用）")

    sp_dl = sub.add_parser("download", help="为已入库但缺少本地文件的素材补下/重试资产")
    net_and_download(sp_dl)
    sp_dl.add_argument("--limit", type=int, default=100, help="本次最多补下的素材条数（默认 100）")
    sp_dl.add_argument("--all", action="store_true", help="包括已有本地文件的素材（已落盘同 URL 文件仍会幂等跳过）")
    sp_dl.add_argument("--retry-failed", action="store_true", help="同时重试 download_status 为 failed/partial 的素材")
    sp_dl.add_argument("--names", nargs="*", default=None, help="只补指定机构名的素材")

    sub.add_parser("analyze", help="输出分析 JSON")
    sub.add_parser("report", help="生成 Word 分析报告")
    sub.choices["report"].add_argument("--max-rows", type=int, default=50)

    sub.add_parser("package", help="导出 CSV 并打 zip 交付包（含已下载素材文件）")
    sub.choices["package"].add_argument("--zip", default=None, help="zip 输出路径")
    sub.choices["package"].add_argument("--no-materials", action="store_true", help="zip 中不打包 materials 目录")

    sp_all = sub.add_parser("all", help="采集→下载→分析→报告→打包 一键完成")
    common(sp_all)
    net_and_download(sp_all)
    adhoc_input(sp_all)
    sp_all.add_argument("--max-rows", type=int, default=50)
    sp_all.add_argument("--cookie", default=None, help="默认请求 Cookie（建议填 ${MY_COOKIE} 环境变量引用）")

    sp_src = sub.add_parser("sources", help="机构名单维护：list/add/remove/enable/disable")
    sp_src.add_argument("action", choices=["list", "add", "remove", "enable", "disable"])
    sp_src.add_argument("--name", default=None, help="机构名（add/remove/enable/disable 必填）")
    sp_src.add_argument("--type", default=None,
                        help="机构类型: fund wmc bank insurance broker_am edu_platform "
                             "media regulator platform other（add 必填）")
    sp_src.add_argument("--url", nargs="+", default=None, help="起始 URL（可多个；add 时 web/import 等必填）")
    sp_src.add_argument("--channel", default=None, help="渠道（默认按 collector 自动匹配，如 wechat 渠道）")
    sp_src.add_argument("--keywords", nargs="*", default=None, help="纳入关键词")
    sp_src.add_argument("--exclude-keywords", nargs="*", default=None, help="排除关键词")
    sp_src.add_argument("--collector", default="web", choices=_avail_names(), help="收集器名称（默认 web）")
    sp_src.add_argument("--header", action="append", default=None,
                        help="请求头 key=value（如 Cookie=${WEIBO_COOKIE}，可重复）")
    sp_src.add_argument("--option", action="append", default=None,
                        help="收集器 option（key=value，可重复，数字/布尔值自动解析）")
    sp_src.add_argument("--disabled", action="store_true", help="添加后立即设为停用状态")

    sp_kb = sub.add_parser("kb", help="知识库维护：push/add-target/remove-target/list-targets/status")
    sp_kb.add_argument("action", choices=["push", "add-target", "remove-target",
                                          "list-targets", "status"])
    sp_kb.add_argument("--target", default="", help="只同步指定目标（push 可选）")
    sp_kb.add_argument("--name", default=None, help="目标名（add-target/remove-target 必填）")
    sp_kb.add_argument("--type", default=None,
                       help="目标类型: " + "/".join(kb_sync.adapters.TARGET_TYPES))
    sp_kb.add_argument("--path", default="", help="本地目标目录（markdown/obsidian/json/csv）")
    sp_kb.add_argument("--option", action="append", default=None,
                       help="目标选项 key=value（可重复，如 dataset_id=xxx notebook_id=yyy）")
    sp_kb.add_argument("--max-cards", type=int, default=300, help="单轮素材卡写入上限")

    sp_doc = sub.add_parser("doctor", help="环境与依赖自检：核心包/可选包/浏览器/环境变量配置/目录可写")
    sp_doc.add_argument("--json", action="store_true", help="以 JSON 输出自检结果")
    sp_doc.add_argument("--network", action="store_true", help="额外做一次外网连通性探测（默认纯本地检查）")
    sp_doc.add_argument("--strict", action="store_true", help="存在非关键项（如可选依赖）缺失时也返回非零退出码")

    sp_plat = sub.add_parser("platforms", help="列出各平台/收集器输入方式、鉴权要求与可下载内容矩阵")
    sp_plat.add_argument("--json", action="store_true", help="以 JSON 输出能力矩阵")

    # v1.4.0 起：全局参数允许写在子命令之后；用 SUPPRESS 避免覆盖子命令之前已解析的值
    for sp in sub.choices.values():
        sp.add_argument("--config", default=argparse.SUPPRESS, help="sources.yaml 路径")
        sp.add_argument("--out", default=argparse.SUPPRESS, help="输出根目录（默认 ./output）")
        sp.add_argument("--user-config", default=argparse.SUPPRESS, help="自定义 user_sources.yaml 路径")
        sp.add_argument("--settings", default=argparse.SUPPRESS, help="settings.yaml 全局参数配置")
    return p


# ---------------------------------------------------------------- 通用辅助
def _load_settings(args) -> dict:
    path = getattr(args, "settings", None)
    if not path:
        return {}
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"settings 配置文件不存在: {p}")
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"settings 配置应为键值字典: {p}")
    return data


def _setting(args, settings: dict, attr: str, key: str = "", default=None):
    val = getattr(args, attr, None)
    if val is not None:
        return val
    k = key or attr
    if k in settings and settings[k] is not None:
        return settings[k]
    return default


def _resolve_user_config(args) -> str | None:
    uc = getattr(args, "user_config", None)
    if uc:
        return uc
    if getattr(args, "config", None):
        sib = Path(args.config).resolve().parent / "user_sources.yaml"
        return str(sib)
    return None


def _open(args):
    reg = SourceRegistry.load_merged(getattr(args, "config", None),
                                    user_path=_resolve_user_config(args))
    storage = Storage(getattr(args, "out", "output"))
    return reg, storage


def _build_http(args, settings: dict, default_robots: bool = False) -> HttpClient:
    min_interval = float(_setting(args, settings, "min_interval", default=2.0))
    timeout = float(_setting(args, settings, "timeout", default=15.0))
    retries = int(_setting(args, settings, "retries", default=2))
    proxy = _setting(args, settings, "proxy", default="") or ""
    verify_ssl = not bool(getattr(args, "no_verify_ssl", False))
    if "verify_ssl" in settings and not getattr(args, "no_verify_ssl", False):
        verify_ssl = bool(settings["verify_ssl"])
    respect_robots = bool(_setting(args, settings, "respect_robots", default=default_robots))
    if getattr(args, "no_robots", False):
        respect_robots = False
    extra_headers = {}
    if getattr(args, "cookie", None):
        from .collectors_base import expand_env
        extra_headers["Cookie"] = str(expand_env(args.cookie))
    return HttpClient(min_interval=min_interval, retries=retries, timeout=timeout,
                      verify_ssl=verify_ssl, proxy=proxy, respect_robots=respect_robots,
                      extra_headers=extra_headers)


def _build_download_policy(args, settings: dict) -> DownloadPolicy:
    kinds = _setting(args, settings, "download_kinds", default=None) or list(DEFAULT_DOWNLOAD_KINDS)
    if isinstance(kinds, str):
        kinds = [k.strip() for k in kinds.split(",") if k.strip()]
    if "all" in kinds:
        kinds = list(ALL_DOWNLOAD_KINDS)
    valid = [k for k in kinds if k in ALL_DOWNLOAD_KINDS]
    return DownloadPolicy(
        enabled=True, kinds=tuple(valid or DEFAULT_DOWNLOAD_KINDS),
        max_file_mb=float(_setting(args, settings, "max_file_mb", default=50.0)),
        max_files_per_item=int(_setting(args, settings, "max_files_per_item", default=8)),
        max_images_per_item=int(_setting(args, settings, "max_images_per_item", default=6)),
        fetch_detail=not bool(getattr(args, "no_detail_fetch", False)),
    )


def _resolve_download_enabled(args, settings: dict) -> bool:
    if getattr(args, "download", None) is not None:
        return bool(args.download)
    if "download" in settings:
        return bool(settings["download"])
    return True


def _parse_kv_pairs(pairs, parse_values: bool = False) -> dict:
    out = {}
    for item in pairs or []:
        if "=" in item:
            k, v = item.split("=", 1)
        elif ":" in item and not parse_values:
            # HTTP 请求头习惯写法：--header "Cookie: xxx" 或 --header "Cookie=xxx" 均支持
            k, v = item.split(":", 1)
        else:
            raise ValueError(f"需要 key=value 格式（--header 也支持 'Key: Value'）：{item}")
        k, v = k.strip(), v.strip()
        if parse_values:
            try:
                v_parsed = json.loads(v)
                if isinstance(v_parsed, (int, float, bool, list, dict)) or v_parsed is None:
                    v = v_parsed
            except ValueError:
                pass
        out[k] = v
    return out


def _build_adhoc_institution(args) -> Institution | None:
    urls = list(getattr(args, "urls", None) or [])
    uf = getattr(args, "url_file", None)
    options = {}
    if uf:
        p = Path(uf)
        if not p.exists():
            raise FileNotFoundError(f"--url-file 清单文件不存在: {p}")
        options["file"] = str(p)
    if not urls and not uf:
        return None
    itype = getattr(args, "institution_type", None) or "other"
    if itype not in {t.value for t in InstitutionType}:
        raise ValueError(f"未知 --institution-type {itype}")
    # import 收集器接收 start_urls（支持 URL/分享文案/本地文件）+ options.file
    ch = ChannelSource(channel="other", collector="import", enabled=True,
                       start_urls=urls, options=options)
    return Institution(name=getattr(args, "institution", "手工导入") or "手工导入",
                       type=itype, channels=[ch])


# ---------------------------------------------------------------- 命令实现
def _run_collect_pipeline(args, storage, reg, settings: dict):
    http = _build_http(args, settings, default_robots=True)
    policy = _build_download_policy(args, settings)
    do_download = _resolve_download_enabled(args, settings)
    downloader = AssetDownloader(http, storage, policy) if do_download else None
    pipe = Pipeline(reg, build_collectors(http), storage, downloader=downloader, http=http)

    extra_inst = _build_adhoc_institution(args)
    extra_list = [extra_inst] if extra_inst is not None else []
    has_adhoc = bool(extra_list)
    if has_adhoc and not getattr(args, "with_sources", False):
        # 仅采集 --url/--url-file 指定内容（不隐式启动 95 家机构来源）
        run_reg = SourceRegistry(extra_list)
        adhoc_pipe = Pipeline(run_reg, pipe.collectors, storage,
                              state_path=pipe.state_path, downloader=downloader, http=http)
        return adhoc_pipe.run(types=None, names=None,
                              limit_sources=getattr(args, "limit_sources", None),
                              workers=getattr(args, "workers", 4), download=do_download)
    return pipe.run(types=getattr(args, "types", None), names=getattr(args, "names", None),
                    limit_sources=getattr(args, "limit_sources", None),
                    workers=getattr(args, "workers", 4), download=do_download,
                    extra_institutions=extra_list)


def cmd_collect(args) -> int:
    settings = _load_settings(args)
    reg, storage = _open(args)
    try:
        stats = _run_collect_pipeline(args, storage, reg, settings)
        print(json.dumps(stats.to_dict(), ensure_ascii=False, indent=2))
        return 0
    finally:
        storage.close()


def cmd_download(args) -> int:
    """为存量 index.db 素材补下本地文件（断点续传，不重复下载已存在同 URL 文件）。"""
    settings = _load_settings(args)
    _, storage = _open(args)
    try:
        http = _build_http(args, settings, default_robots=True)
        policy = _build_download_policy(args, settings)
        dl = AssetDownloader(http, storage, policy)
        limit = int(getattr(args, "limit", 100) or 100)
        names = set(getattr(args, "names", None) or [])
        candidates = []
        for m in storage.iter_all(status="ok"):
            if names and m.institution not in names:
                continue
            has_files_on_disk = any((storage.root / lp).is_file()
                                    for lp in (m.local_files or []))
            need_retry = getattr(args, "retry_failed", False) and m.download_status in ("failed", "partial")
            if has_files_on_disk and not getattr(args, "all", False) and not need_retry:
                continue
            candidates.append(m)
            if len(candidates) >= limit:
                break

        processed, added_files, failed_items = 0, 0, 0
        for m in candidates:
            before = set(m.local_files or [])
            ch = ChannelSource(channel=m.channel if m.channel else "other",
                               collector=m.collector or "web", enabled=True, start_urls=[m.url])
            m.extra.pop("detail_fetched", None)
            # 页面类重抓时允许重新获取 HTML 正文，但二进制同 URL 幂等复用
            dl.process(m, ch)
            storage.save_meta(m)
            new_files = set(m.local_files or []) - before
            added_files += len(new_files)
            if m.download_status in ("failed", "partial"):
                failed_items += 1
            processed += 1
        print(json.dumps({"processed": processed, "new_local_files": added_files,
                          "items_partial_or_failed": failed_items, "limit": limit},
                         ensure_ascii=False, indent=2))
        return 0
    finally:
        storage.close()


def cmd_analyze(args) -> int:
    _, storage = _open(args)
    try:
        result = full_analysis(storage)
        text = json.dumps(result, ensure_ascii=False, indent=2, default=list)
        Path(args.out).mkdir(parents=True, exist_ok=True)
        out = Path(args.out) / "analysis.json"
        tmp = out.with_name(out.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(out)
        print(text)
        return 0
    finally:
        storage.close()


def cmd_report(args) -> int:
    _, storage = _open(args)
    try:
        out = Path(args.out) / "金融营销素材分析报告.docx"
        path = build_report(storage, out, charts_dir=Path(args.out) / "charts",
                            max_detail_rows=getattr(args, "max_rows", 50))
        print(f"报告已生成: {path}")
        return 0
    finally:
        storage.close()


def cmd_package(args) -> int:
    _, storage = _open(args)
    try:
        out_zip = args.zip or str(Path(args.out) / "金融营销素材交付包.zip")
        report = Path(args.out) / "金融营销素材分析报告.docx"
        res = build_deliverable(storage, out_zip,
                                report_path=report if report.exists() else None,
                                include_materials=not getattr(args, "no_materials", False))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    finally:
        storage.close()


def cmd_all(args) -> int:
    settings = _load_settings(args)
    reg, storage = _open(args)
    try:
        stats = _run_collect_pipeline(args, storage, reg, settings)
        print(f"采集完成: 来源 {stats.sources_ok}/{stats.sources_total} 成功, "
              f"新入库 {stats.new} 条, 重复 {stats.dup} 条, 下载文件 {stats.downloaded_files} 个, "
              f"下载异常 {stats.download_errors} 个, 来源错误 {len(stats.errors)} 个")
        analysis = full_analysis(storage)
        analysis["run_stats"] = stats.to_dict()
        (Path(args.out) / "analysis.json").write_text(
            json.dumps(analysis, ensure_ascii=False, indent=2, default=list), encoding="utf-8")
        report = build_report(storage, Path(args.out) / "金融营销素材分析报告.docx",
                              charts_dir=Path(args.out) / "charts",
                              max_detail_rows=getattr(args, "max_rows", 50))
        print(f"报告已生成: {report}")
        res = build_deliverable(storage, Path(args.out) / "金融营销素材交付包.zip",
                                report_path=report)
        print(f"交付包已生成: {res['zip']}（本地文件 {res.get('local_files_total', 0)} 个）")
        return 0
    finally:
        storage.close()


def cmd_sources(args) -> int:
    user_cfg = _resolve_user_config(args)
    if args.action == "list":
        rows = registry_admin.list_status(args.config, user_path=user_cfg)
        enabled = sum(1 for r in rows if r[3])
        print(f"机构名单：共 {len(rows)} 家（启用 {enabled} / 停用 {len(rows) - enabled}）")
        for name, type_, origin, on in rows:
            mark = "✅" if on else "⛔"
            print(f"  {mark} {name}  [{type_}]  ({origin})")
        return 0
    if not args.name:
        print("❌ 需要 --name", file=sys.stderr)
        return 2
    if args.action == "add":
        collector = args.collector or "web"
        channel = args.channel or COLLECTOR_DEFAULT_CHANNEL.get(collector, "official_site")
        urls = args.url or []
        if not args.type or (not urls and collector not in ("search",)):
            print("❌ add 需要 --type 以及 --url（search 收集器可不传 --url）", file=sys.stderr)
            return 2
        headers = _parse_kv_pairs(getattr(args, "header", None), parse_values=False)
        options = _parse_kv_pairs(getattr(args, "option", None), parse_values=True)
        res = registry_admin.add_institution(
            args.name, args.type, urls, channel=channel, keywords=args.keywords,
            collector=collector, path=user_cfg, exclude_keywords=args.exclude_keywords,
            headers=headers, options=options, enabled=not bool(args.disabled))
    elif args.action == "remove":
        res = registry_admin.remove_institution(args.name, path=user_cfg)
    else:
        res = registry_admin.set_enabled(args.name, args.action == "enable", path=user_cfg)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("success") else 1


def _parse_options(pairs) -> dict:
    opts = {}
    for item in pairs or []:
        if "=" not in item:
            raise ValueError(f"--option 需要 key=value 格式：{item}")
        k, v = item.split("=", 1)
        opts[k.strip()] = v.strip()
    return opts


def cmd_kb(args) -> int:
    storage = Storage(Path(args.out))
    try:
        if args.action == "add-target":
            if not args.name or not args.type:
                print("❌ add-target 需要 --name 和 --type", file=sys.stderr)
                return 2
            try:
                opts = _parse_options(args.option)
            except ValueError as e:
                print(f"❌ {e}", file=sys.stderr)
                return 2
            res = kb_sync.add_target(storage, args.name, args.type,
                                     path=args.path, options=opts)
            print(json.dumps(res, ensure_ascii=False))
            return 0 if res.get("success") else 1
        if args.action == "remove-target":
            if not args.name:
                print("❌ remove-target 需要 --name", file=sys.stderr)
                return 2
            res = kb_sync.remove_target(storage, args.name)
            print(json.dumps(res, ensure_ascii=False))
            return 0 if res.get("success") else 1
        if args.action == "list-targets":
            print(json.dumps(kb_sync.list_targets(storage), ensure_ascii=False, indent=2))
            return 0
        if args.action == "status":
            print(json.dumps(kb_sync.status(storage), ensure_ascii=False, indent=2))
            return 0
        res = kb_sync.sync(storage, target=args.target, max_cards=args.max_cards)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("success") else 1
    finally:
        storage.close()


# ---------------------------------------------------------------- 自检与能力矩阵
def _find_system_browsers() -> list:
    candidates = []
    if os.name == "nt":
        candidates += [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        ]
        names = ("msedge", "chrome")
    elif sys.platform == "darwin":
        candidates += [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ]
        names = ("google-chrome", "chromium")
    else:
        names = ("google-chrome", "chromium", "chromium-browser", "microsoft-edge")
    found = []
    for c in candidates:
        if Path(c).is_file() and c not in found:
            found.append(c)
    for n in names:
        w = shutil.which(n)
        if w and w not in found:
            found.append(w)
    return found


def run_doctor(args) -> dict:
    core_pkgs = [("requests", "requests"), ("PyYAML", "yaml"), ("matplotlib", "matplotlib"),
                 ("python-docx", "docx"), ("Pillow", "PIL")]
    optional_pkgs = [
        ("playwright", "collector: browser 浏览器渲染收集器（JS/登录态 Cookie 页面）"),
        ("openpyxl", "导入 .xlsx 格式素材清单（CSV 不需要）"),
        ("beautifulsoup4", "可选：用户自行扩展 HTML 解析（内置 extract.py 仅用标准库）"),
        ("pypdf", "可选：后续自行扩展 PDF 内文解析"),
    ]
    core_status = {}
    for dist, mod in core_pkgs:
        try:
            import importlib
            importlib.import_module(mod)
            core_status[dist] = {"ok": True, "version": importlib.metadata.version(dist)}
        except Exception as e:  # noqa: BLE001
            core_status[dist] = {"ok": False, "error": str(e)[:120]}
    opt_status = {}
    for dist, why in optional_pkgs:
        mod = {"beautifulsoup4": "bs4"}.get(dist, dist)
        try:
            import importlib
            importlib.import_module(mod)
            ver = ""
            try:
                ver = importlib.metadata.version(dist)
            except importlib.metadata.PackageNotFoundError:
                pass
            opt_status[dist] = {"ok": True, "version": ver, "purpose": why}
        except ImportError:
            opt_status[dist] = {"ok": False, "purpose": why}

    env_keys = ["IMA_OPENAPI_CLIENTID", "IMA_OPENAPI_APIKEY", "DIFY_API_KEY", "NOTION_TOKEN",
                "YUQUE_TOKEN", "SIYUAN_TOKEN", "FLOMO_WEBHOOK",
                "WEIBO_COOKIE", "XUEQIU_COOKIE", "DOUYIN_COOKIE", "BILIBILI_COOKIE", "FINMARK_PROXY"]
    env_status = {k: bool(os.environ.get(k)) for k in env_keys}  # 只报告是否设置，绝不打印值

    config_info = {}
    try:
        reg = SourceRegistry.load_merged(getattr(args, "config", None), user_path=_resolve_user_config(args))
        config_info = {"ok": True, "institutions": reg.count(), "enabled_channels": reg.enabled_source_count()}
    except Exception as e:  # noqa: BLE001
        config_info = {"ok": False, "error": str(e)[:200]}

    out_dir = Path(getattr(args, "out", "output")).resolve()
    out_ok, out_err = True, ""
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        probe = out_dir / "finmark_write_test.tmp"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as e:
        out_ok, out_err = False, str(e)[:160]

    report = {
        "version": __version__, "python": sys.version.split()[0],
        "python_ok": sys.version_info >= (3, 10),
        "core_packages": core_status, "optional_packages": opt_status,
        "system_browsers": _find_system_browsers(),
        "env_credentials_set": env_status,  # true/false 仅表示是否配置
        "config": config_info,
        "out_dir": {"path": str(out_dir), "writable": out_ok, "error": out_err},
    }
    if getattr(args, "network", False):
        try:
            http = HttpClient(min_interval=0, retries=0, timeout=8.0)
            r = http.get("https://www.baidu.com")
            report["network"] = {"reachable": True, "status": r.status}
        except Exception as e:  # noqa: BLE001
            kind = getattr(e, "kind", type(e).__name__)
            report["network"] = {"reachable": False, "kind": kind, "error": str(e)[:160]}
    report["core_ok"] = report["python_ok"] and all(v["ok"] for v in core_status.values()) \
        and config_info.get("ok", False) and out_ok
    return report


def cmd_doctor(args) -> int:
    rep = run_doctor(args)
    if getattr(args, "json", False):
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(f"fin-marketing-materials v{rep['version']} 环境自检 | Python {rep['python']}"
              f" | 核心检查 {'通过' if rep['core_ok'] else '未通过'}")
        print("\n[核心依赖]")
        for k, v in rep["core_packages"].items():
            print(f"  {'✅' if v['ok'] else '❌'} {k} {v.get('version') or v.get('error')}")
        print("\n[可选依赖]（缺失不影响核心流程，仅限制对应扩展能力）")
        for k, v in rep["optional_packages"].items():
            print(f"  {'✅' if v['ok'] else '—'} {k} {v.get('version') or ''}  → {v['purpose']}")
        print(f"\n[系统浏览器]（供 browser 收集器免下载 Chromium 调用）: "
              f"{', '.join(rep['system_browsers']) or '未检测到（可执行 playwright install chromium）'}")
        print("\n[环境变量配置状态]（仅显示 已设置/未设置，不显示具体值）")
        for k, on in rep["env_credentials_set"].items():
            if on:
                print(f"  ✅ {k}: 已设置")
        unset = [k for k, on in rep["env_credentials_set"].items() if not on]
        if unset:
            print(f"  未设置: {', '.join(unset)}")
        print(f"\n[来源配置] {rep['config']}")
        print(f"[输出目录] {rep['out_dir']['path']} 可写={rep['out_dir']['writable']}")
        if "network" in rep:
            print(f"[网络探测] {rep['network']}")
    if not rep["core_ok"]:
        return 1
    if getattr(args, "strict", False):
        if any(not v["ok"] for v in rep["optional_packages"].values()):
            return 1
    return 0


def cmd_platforms(args) -> int:
    data = {"version": __version__, "collectors": list(_avail_names()), "matrix": PLATFORM_MATRIX}
    if getattr(args, "json", False):
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    print(f"fin-marketing-materials v{__version__} 支持收集器: {', '.join(data['collectors'])}\n")
    for row in PLATFORM_MATRIX:
        print(f"■ {row['platform']}  [collector: {row['collector']}]  渠道: {', '.join(row['channels'])}")
        print(f"  输入示例: {' | '.join(row['examples'])}")
        print(f"  鉴权差异: {row['auth']}")
        print(f"  可下载物: {'、'.join(row['downloads'])}")
        print(f"  说明: {row['notes']}\n")
    return 0


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    handlers = {"collect": cmd_collect, "download": cmd_download, "analyze": cmd_analyze,
                "report": cmd_report, "package": cmd_package, "all": cmd_all,
                "sources": cmd_sources, "kb": cmd_kb,
                "doctor": cmd_doctor, "platforms": cmd_platforms}
    try:
        return handlers[args.cmd](args)
    except KeyboardInterrupt:
        print("已手动中断（已完成部分的状态与数据已落盘，可重复执行断点续传）。", file=sys.stderr)
        return 130
    except FileNotFoundError as e:
        print(f"❌ 文件不存在: {e}", file=sys.stderr)
        return 2
    except PermissionError as e:
        print(f"❌ 权限不足（输出目录或配置文件不可写）: {e}", file=sys.stderr)
        return 2
    except (ValueError, yaml.YAMLError) as e:
        print(f"❌ 配置或参数错误: {e}", file=sys.stderr)
        return 2
    except (sqlite3.OperationalError, OSError) as e:
        print(f"❌ 存储或系统 IO 错误: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
