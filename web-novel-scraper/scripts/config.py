#!/usr/bin/env python3
"""
配置层 - 基于 settings 表的配置管理

所有配置持久化到数据库，跨会话生效。提供高层 API 供 CLI 与爬虫调用。
"""
import sys
sys.dont_write_bytecode = True  # 禁止生成 .pyc/__pycache__（交付防护）

from storage import get_setting, set_setting, get_output_dir, DEFAULT_OUTPUT_DIR

# ── 配置项及默认值 ──
DEFAULTS = {
    "output_dir": str(DEFAULT_OUTPUT_DIR),   # 小说/音频输出根目录
    "tts_voice": "zh-CN-XiaoxiaoNeural",     # 默认 TTS 语音
    "proxy": "",                             # 代理地址，如 http://127.0.0.1:7890
    "enable_browser": "false",               # 是否启用 Playwright（处理 JS 渲染页）
    "mirror_index": "0",                     # 当前笔趣阁镜像索引
    "crawl_delay": "1.5",                    # 爬取章节间隔秒数（礼貌爬取）
    "max_chapters_per_run": "0",             # 单次 crawl 最大章节数（0=不限）
    "concurrency": "3",                      # 章节正文并发爬取数（1=串行，建议≤5）
    # ── v2.3.0 新增：并发与重试 ──
    "chapter_retries": "1",                  # 单章失败重试次数（正文为空/过短）
    "tts_concurrency": "2",                  # TTS 章节并发数（1=串行，建议≤3）
    "search_concurrency": "3",               # 搜索平台并发数（1=串行）
    # ── v2.2.0 新增：知识库配置 ──
    "kb_adapter": "local",                    # 知识库适配器（local/ima/dify/all）
    "kb_auto_sync": "false",                  # 爬取后自动同步到知识库
    "kb_novel_tags": "网文,小说",              # 同步时自动添加的标签
}

# ── 可用 TTS 语音（edge-tts 中文神经语音）──
TTS_VOICES = {
    "晓晓(女声,推荐)": "zh-CN-XiaoxiaoNeural",
    "云希(男声)": "zh-CN-YunxiNeural",
    "晓伊(女声,情感丰富)": "zh-CN-XiaoyiNeural",
    "云扬(男声,新闻腔)": "zh-CN-YunyangNeural",
    "晓辰(女声,轻快)": "zh-CN-XiaochenNeural",
}

# 配置项说明（用于 config list 展示）
DESCRIPTIONS = {
    "output_dir": "小说/音频输出根目录（默认 ~/Novels）",
    "tts_voice": "edge-tts 默认语音",
    "proxy": "代理地址（影响 TTS 与可选 Playwright），留空则不使用",
    "enable_browser": "是否启用 Playwright 浏览器爬取（true/false）",
    "mirror_index": "当前笔趣阁镜像索引（见 mirrors 命令）",
    "crawl_delay": "爬取章节间隔秒数（避免触发反爬）",
    "max_chapters_per_run": "单次 crawl 最大章节数，0 表示不限",
    "concurrency": "章节正文并发爬取数（1=串行，建议不超过 5，过高易触发反爬）",
    "chapter_retries": "单章正文失败（为空/过短）时的重试次数，0=不重试",
    "tts_concurrency": "TTS 章节并发合成数（1=串行，建议不超过 3）",
    "search_concurrency": "跨平台搜索并发数（1=串行，平台多时收益明显）",
    "kb_adapter": "知识库适配器（local=本地/ima=腾讯IMA/dify=Dify/all=全部）",
    "kb_auto_sync": "爬取后自动同步到知识库（true/false）",
    "kb_novel_tags": "同步到知识库时自动添加的标签（逗号分隔）",
}


def get(key: str):
    """读取配置，未设置则返回默认值"""
    if key not in DEFAULTS:
        return None
    return get_setting(key, DEFAULTS[key])


def set(key: str, value: str):
    """设置配置项"""
    if key not in DEFAULTS:
        raise KeyError(f"未知配置项: {key}（可用: {', '.join(DEFAULTS.keys())}）")
    set_setting(key, str(value))


def list_all() -> dict:
    """返回所有配置的当前值"""
    return {k: get(k) for k in DEFAULTS}


def get_proxy():
    """返回代理 dict（供 requests/urllib 使用）或 None"""
    p = get("proxy")
    if not p:
        return None
    return {"http": p, "https": p}


def is_browser_enabled() -> bool:
    return str(get("enable_browser")).lower() in ("true", "1", "yes", "on")


def get_crawl_delay() -> float:
    try:
        return float(get("crawl_delay"))
    except (TypeError, ValueError):
        return 1.5


def get_mirror_index() -> int:
    try:
        return int(get("mirror_index"))
    except (TypeError, ValueError):
        return 0


def get_max_chapters() -> int:
    try:
        v = int(get("max_chapters_per_run"))
        return max(0, v)
    except (TypeError, ValueError):
        return 0


def get_concurrency() -> int:
    """并发爬取线程数（钳制在 1-8，非法值回退 3）"""
    try:
        return max(1, min(8, int(get("concurrency"))))
    except (TypeError, ValueError):
        return 3


def _clamped_int(key: str, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(get(key))))
    except (TypeError, ValueError):
        return default


def get_chapter_retries() -> int:
    """单章失败重试次数（0-5，默认 1）"""
    return _clamped_int("chapter_retries", 1, 0, 5)


def get_tts_concurrency() -> int:
    """TTS 章节并发数（1-4，默认 2）；edge-tts 走 WebSocket，过高易被限频"""
    return _clamped_int("tts_concurrency", 2, 1, 4)


def get_search_concurrency() -> int:
    """搜索平台并发数（1-5，默认 3）"""
    return _clamped_int("search_concurrency", 3, 1, 5)
