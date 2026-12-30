#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""腾讯会议 REST API 客户端。

修复点(相对旧版):
  1. 签名改用 HMAC-SHA256(旧版用裸 SHA256,与官方文档不符)
  2. 新增 query_recordings / download_recording,支持会后录制管理

detect-adapt:无 TENCENT_MEETING_APP_ID/SECRET/USER_ID 时返回 mock,三级回退。
"""
from __future__ import annotations
import hashlib
import hmac
import json
import sys
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

_THIS_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _THIS_DIR.parent / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import config
from . import _common


def _mock_meeting_id() -> str:
    return "-".join(["".join(str(uuid.uuid4().int)[:3]) for _ in range(3)])[:11]


def _has_credentials() -> bool:
    return all([config.TENCENT_APP_ID, config.TENCENT_SECRET, config.TENCENT_USER_ID])


def _signature(timestamp: str, nonce: str) -> str:
    """腾讯会议签名:HMAC-SHA256(key=SECRET, msg=AppId+Timestamp+Nonce)。

    旧版错误:hashlib.sha256(f"{AppId}{ts}{nonce}{Secret}").hexdigest()
    正确做法:hmac.new(Secret, f"{AppId}{ts}{nonce}", sha256)
    """
    msg = f"{config.TENCENT_APP_ID}{timestamp}{nonce}"
    return hmac.new(
        config.TENCENT_SECRET.encode("utf-8"),
        msg.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest().upper()


def _headers() -> dict[str, str]:
    timestamp = str(int(time.time()))
    nonce = str(uuid.uuid4())
    return {
        "Content-Type": "application/json",
        "AppId": config.TENCENT_APP_ID,
        "SdkId": config.TENCENT_SDK_ID,
        "AccessToken": "",
        "OpenId": config.TENCENT_USER_ID,
        "Timestamp": timestamp,
        "Nonce": nonce,
        "Signature": _signature(timestamp, nonce),
    }


def _mock_result(title: str, start_time: datetime, duration_minutes: int,
                 meeting_type: str, note: str) -> dict[str, Any]:
    return {
        "mock": True,
        "meeting_id": _mock_meeting_id(),
        "join_url": f"https://meeting.tencent.com/dm/mock-{uuid.uuid4().hex[:8]}",
        "password": "000000",
        "start_time": start_time.isoformat(),
        "duration_minutes": duration_minutes,
        "title": title,
        "type": meeting_type,
        "note": note,
    }


def create_tencent_meeting(
    title: str,
    start_time: datetime,
    duration_minutes: int = 60,
    attendees: list[str] | None = None,
    meeting_type: str = "interview",
) -> dict[str, Any]:
    """创建腾讯会议。无凭证/无 requests/调用异常 三级 mock 回退。"""
    if not _has_credentials():
        return _mock_result(
            title, start_time, duration_minutes, meeting_type,
            "未配置 TENCENT_MEETING_APP_ID/SECRET/USER_ID,当前为模拟会议。")

    try:
        import requests
    except Exception:
        return _mock_result(
            title, start_time, duration_minutes, meeting_type,
            "requests 库未安装,无法调用腾讯会议 API。")

    url = f"{config.TENCENT_API_BASE}/v1/meetings"
    body = {
        "userid": config.TENCENT_USER_ID,
        "instanceid": 1,
        "subject": title,
        "type": 0,
        "start_time": str(int(start_time.timestamp())),
        "end_time": str(int((start_time + timedelta(minutes=duration_minutes)).timestamp())),
        "settings": {"mute_enable_join": True},
    }
    if attendees:
        body["attendees"] = [{"userid": a} for a in attendees]

    try:
        resp = requests.post(url, headers=_headers(), json=body, timeout=30)
        data = resp.json()
        meeting = data.get("meeting_info_list", [{}])[0]
        return {
            "mock": False,
            "meeting_id": meeting.get("meeting_id", ""),
            "join_url": meeting.get("join_url", ""),
            "password": meeting.get("password", ""),
            "start_time": start_time.isoformat(),
            "duration_minutes": duration_minutes,
            "title": title,
            "type": meeting_type,
            "raw": data,
        }
    except Exception as exc:
        return _mock_result(
            title, start_time, duration_minutes, meeting_type,
            f"腾讯会议 API 调用失败({exc}),已回退到模拟会议。")


def query_recordings(meeting_id: str) -> dict[str, Any]:
    """查询会议录制列表。无凭证返回 mock。"""
    if not _has_credentials():
        return {"mock": True, "record_files": [],
                "note": "未配置腾讯会议凭证,无法查询真实录制。"}
    try:
        import requests
        url = f"{config.TENCENT_API_BASE}/v1/recordings"
        params = {"meeting_id": meeting_id, "userid": config.TENCENT_USER_ID}
        resp = requests.get(url, headers=_headers(), params=params, timeout=30)
        data = resp.json()
        return {"mock": False, "record_files": data.get("record_files", []), "raw": data}
    except Exception as exc:
        return {"mock": True, "record_files": [],
                "note": f"查询录制失败({exc})。"}


def download_recording(download_url: str, save_path: Path | None = None,
                       meeting_id: str = "") -> dict[str, Any]:
    """下载录制文件到 assets/meetings/recordings/。无凭证/无 requests 返回 None。"""
    if not _has_credentials():
        return {"mock": True, "path": None,
                "note": "未配置腾讯会议凭证。请手动从腾讯会议后台下载录制并放到 "
                        f"{config.RECORDINGS_DIR}"}
    try:
        import requests
        if save_path is None:
            stem = _common.safe_filename(meeting_id or uuid.uuid4().hex[:8])
            save_path = config.RECORDINGS_DIR / f"{stem}.mp4"
        save_path.parent.mkdir(parents=True, exist_ok=True)
        with requests.get(download_url, timeout=300, stream=True) as resp:
            if resp.status_code != 200:
                return {"mock": True, "path": None,
                        "note": f"下载录制失败:HTTP {resp.status_code}。"
                                f"请手动下载放到 {config.RECORDINGS_DIR}"}
            with open(save_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    f.write(chunk)
        return {"mock": False, "path": str(save_path), "size_bytes": save_path.stat().st_size}
    except Exception as exc:
        return {"mock": True, "path": None,
                "note": f"下载录制失败({exc})。请手动下载放到 {config.RECORDINGS_DIR}"}
