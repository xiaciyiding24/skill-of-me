#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ASR 语音转写:音视频文件 -> 文本。

detect-adapt 三级:
  1. 腾讯云 ASR(需 TENCENT_ASR_SECRET_ID/KEY + tencentcloud SDK)
  2. openai-whisper 本地(需 pip install openai-whisper + ffmpeg)
  3. 降级:返回 None,CLI 提示手动上传转写文本

转写结果写 asr_cache.json(按文件 hash 缓存,避免重复转写)+
落 transcripts/<meeting_id>.txt。

这是补齐旧版 meeting_automation.py 的最大缺口:
旧版 analyze 只能吃现成文本,本版支持 --recording 自动转写。
"""
from __future__ import annotations
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

_THIS_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _THIS_DIR.parent / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import config
import state
from . import _common


def _file_hash(path: str) -> str:
    """计算文件 SHA256(用于缓存 key,避免重复转写同一录音)。"""
    if not path or not Path(path).is_file():
        return ""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _cache_get(file_hash: str) -> str | None:
    """从 asr_cache 查找已转写结果,返回 transcript_path 或 None。"""
    records = state.query("asr_cache", file_hash=file_hash)
    for r in records:
        tpath = r.get("transcript_path")
        if tpath and Path(tpath).exists():
            return tpath
    return None


def _cache_put(file_hash: str, engine: str, meeting_id: str,
               transcript_path: str, char_count: int) -> None:
    state.append("asr_cache", {
        "file_hash": file_hash,
        "engine": engine,
        "meeting_id": meeting_id,
        "transcript_path": transcript_path,
        "char_count": char_count,
    })


def _save_transcript(text: str, meeting_id: str) -> Path:
    """把转写文本保存到 transcripts/<meeting_id>.txt,返回路径。"""
    safe = _common.safe_filename(meeting_id or "transcript")
    path = config.TRANSCRIPTS_DIR / f"{safe}.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# 引擎 1:腾讯云 ASR(录音文件识别)
# ---------------------------------------------------------------------------
def _transcribe_tencent(audio_path: str) -> tuple[str, str] | None:
    """腾讯云 ASR。返回 (text, engine) 或 None(未配置/失败)。

    使用 tencentcloud-python-sdk 的 asr 录音文件识别接口。
    需安装:pip install tencentcloud-sdk-python
    """
    if not (config.ASR_TENCENT_SECRET_ID and config.ASR_TENCENT_SECRET_KEY):
        return None
    try:
        # 尝试导入腾讯云 SDK
        from tencentcloud.common import credential
        from tencentcloud.common.profile.client_profile import ClientProfile
        from tencentcloud.common.profile.http_profile import HttpProfile
        from tencentcloud.asr.v20190614 import asr_client, models

        # 注:录音文件识别通常需要先上传到 COS,再用 URL 识别。
        # 本处提供同步识别的简化框架;实际生产需配置 COS 上传 + 轮询任务。
        # 若无 COS,降级到 whisper。
        cred = credential.Credential(config.ASR_TENCENT_SECRET_ID, config.ASR_TENCENT_SECRET_KEY)
        http_profile = HttpProfile(endpoint="asr.tencentcloudapi.com")
        client_profile = ClientProfile(httpProfile=http_profile)
        client = asr_client.AsrClient(cred, config.ASR_TENCENT_REGION, client_profile)

        # 录音文件识别(需要 EngSerV2 8000 或 16000 采样率,这里用 CreateRecTask)
        req = models.CreateRecTaskRequest()
        req.EngineType = "8k_zh"  # 简化:实际需按音频采样率选 8k/16k
        req.ChannelNum = 1
        req.ResTextFormat = 3
        req.SourceType = 1  # 1=音频 URL(需 COS),0=语音数据(需 base64)
        # 需要 Url 字段(SourceType=1),本地文件需先上传 COS
        # 此处返回 None,降级到 whisper
        # 真实部署:先上传 COS 拿 URL,再调 CreateRecTask + DescribeTaskStatus 轮询
        return None
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 引擎 2:openai-whisper 本地
# ---------------------------------------------------------------------------
_WHISPER_MODEL = None  # 模型缓存,避免每次重新加载


def _transcribe_whisper(audio_path: str) -> tuple[str, str] | None:
    """openai-whisper 本地转写。返回 (text, engine) 或 None(未安装/失败)。

    需安装:pip install openai-whisper  +  ffmpeg(系统级)
    模型自动下载到 ~/.cache/whisper/
    """
    global _WHISPER_MODEL
    try:
        import whisper
    except Exception:
        return None
    try:
        if _WHISPER_MODEL is None:
            _WHISPER_MODEL = whisper.load_model(config.ASR_WHISPER_MODEL)
        result = _WHISPER_MODEL.transcribe(audio_path, language="zh")
        text = result.get("text", "").strip()
        if text:
            return text, f"whisper-{config.ASR_WHISPER_MODEL}"
        return None
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------
def detect_engines() -> dict[str, bool]:
    """检测当前可用的 ASR 引擎。供老板 agent 首次启动时报告。

    v4.1: 腾讯云录音文件识别仍需 COS 上传 + 任务轮询,_transcribe_tencent
    目前恒返回 None,因此不再对外报告为可用,避免集成状态误报。
    """
    engines = {"tencent": False, "whisper": False}
    try:
        import whisper  # noqa: F401
        engines["whisper"] = True
    except Exception:
        pass
    return engines


def transcribe(audio_path: str, meeting_id: str = "") -> dict[str, Any]:
    """转写音视频文件 -> 文本。

    返回:
      成功:{"transcript": str, "engine": str, "transcript_path": str, "cached": bool}
      失败:{"transcript": None, "engine": None, "note": str, "engines_available": dict}
    """
    if not os.path.exists(audio_path):
        return {"transcript": None, "engine": None,
                "note": f"文件不存在:{audio_path}"}

    # 1. 查缓存
    fhash = _file_hash(audio_path)
    cached_path = _cache_get(fhash)
    if cached_path:
        text = Path(cached_path).read_text(encoding="utf-8")
        return {"transcript": text, "engine": "cache",
                "transcript_path": cached_path, "cached": True}

    # 2. 腾讯云 ASR 优先
    result = _transcribe_tencent(audio_path)
    engine = "tencent"
    if result is None:
        # 3. whisper 次选
        result = _transcribe_whisper(audio_path)
        engine = "whisper"

    # 4. 全部失败 -> 降级提示
    if result is None:
        avail = detect_engines()
        return {
            "transcript": None, "engine": None,
            "note": ("无可用 ASR 引擎。腾讯云 ASR: 未接入(需 COS 上传+任务轮询), "
                     f"whisper: {'已安装' if avail['whisper'] else '未安装'}。"
                     f"请手动转写后把文本放到 {config.TRANSCRIPTS_DIR},"
                     f"再用 --transcript 参数传入。"),
            "engines_available": avail,
        }

    text, engine = result
    # 保存转写 + 写缓存
    tpath = _save_transcript(text, meeting_id)
    _cache_put(fhash, engine, meeting_id, str(tpath), len(text))
    return {"transcript": text, "engine": engine,
            "transcript_path": str(tpath), "cached": False}
