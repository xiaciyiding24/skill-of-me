# -*- coding: utf-8 -*-
"""腾讯会议接入：拉会议详情/参会人/录制文件，供会议纪要生成器使用。

三种模式，按可用性自动降级：
1. **api** —— 配了 TENCENT_MEETING_* 环境变量，走 REST 接口取真实数据；
2. **record** —— 没配或接口不通，把用户在客户端看到的会议信息登记下来，照样能出纪要；
3. **paste** —— 直接把转写文本粘进来。

纪要里必须写明用的是哪种模式："从腾讯会议自动同步"和"人工登记"是两件事，
混着说等于让使用者以为纪要经过了系统核对。

一个必须说清的边界：腾讯会议开放接口给的是**录制文件下载地址**，
不是现成的转写文本。转写要在客户端另开智能录制/纪要功能，或下载音频后自行转写。
本模块不去"解析"出根本不存在的转写字段。
"""
import hashlib
import hmac
import json
import os
import time
from datetime import datetime, timedelta, timezone

_TZ_CN = timezone(timedelta(hours=8))

from .util import now_cn, truncate

DEFAULT_BASE_URL = "https://api.meeting.qq.com"
ENV_KEYS = {
    "secret_id": "TENCENT_MEETING_SECRET_ID",
    "secret_key": "TENCENT_MEETING_SECRET_KEY",
    "app_id": "TENCENT_MEETING_APP_ID",
    "sdk_id": "TENCENT_MEETING_SDK_ID",
    "userid": "TENCENT_MEETING_USER_ID",
    "base_url": "TENCENT_MEETING_BASE_URL",
}
REQUIRED = ("secret_id", "secret_key", "userid")


def _env_config():
    """凭证只从环境变量读，不落盘、不回显、不写进任何输出文件。"""
    cfg = {}
    for k, env in ENV_KEYS.items():
        v = os.environ.get(env, "")
        cfg[k] = v.strip() if v else (DEFAULT_BASE_URL if k == "base_url" else "")
    return cfg


def configured():
    cfg = _env_config()
    present = [ENV_KEYS[k] for k in ENV_KEYS if cfg.get(k) and k != "base_url"]
    missing = [ENV_KEYS[k] for k in REQUIRED if not cfg.get(k)]
    return {"mode": "api" if not missing else "record",
            "present_keys": present, "missing_keys": missing,
            "base_url": cfg.get("base_url") or DEFAULT_BASE_URL}


def status():
    c = configured()
    note = ("已配置，可直接调用腾讯会议接口" if c["mode"] == "api"
            else "未配置腾讯会议凭证，将走人工登记模式（record）。"
                 f"需要设置：{', '.join(c['missing_keys'])}")
    return dict(c, note=note,
                hint="凭证仅从环境变量读取，不写入配置文件；接口不可用时纪要会标注数据来源为人工登记")


def _ts(sec):
    if not sec:
        return ""
    try:
        return datetime.fromtimestamp(int(sec), _TZ_CN).strftime("%Y-%m-%d %H:%M")
    except (ValueError, OSError, OverflowError):
        return str(sec)


class TencentMeetingClient:
    def __init__(self, config=None, timeout=20):
        self.cfg = config or _env_config()
        self.timeout = timeout
        self.last_error = ""

    def is_configured(self):
        return all(self.cfg.get(k) for k in REQUIRED)

    def _sign(self, ts, body_str, nonce):
        raw = f"{self.cfg.get('secret_id','')}{ts}{body_str}"
        return hmac.new(self.cfg.get("secret_key", "").encode("utf-8"),
                        raw.encode("utf-8"), hashlib.sha256).hexdigest()

    def _headers(self, body_str):
        ts = str(int(time.time()))
        nonce = str(int(time.time() * 1000) % 100000)
        h = {
            "X-TC-Key": self.cfg.get("secret_id", ""),
            "X-TC-Signature": self._sign(ts, body_str, nonce),
            "X-TC-Ts": ts,
            # 官方文档用 X-TC-Timestamp / X-TC-Nonce，本项目其它包用 X-TC-Ts；两套都发，
            # 多余的头服务端会忽略，少发则会直接 401。
            "X-TC-Timestamp": ts,
            "X-TC-Nonce": nonce,
            "X-TC-Registered": "1",
            "AppId": self.cfg.get("app_id", ""),
            "SdkId": self.cfg.get("sdk_id", ""),
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        return {k: v for k, v in h.items() if v}

    def _request(self, method, path, body=None, params=None):
        if not self.is_configured():
            self.last_error = "未配置凭证"
            return {"error": self.last_error, "mode": "record"}
        try:
            import requests
        except ImportError:
            self.last_error = "缺少 requests"
            return {"error": "需要安装 requests：pip install requests", "mode": "record"}
        body_str = json.dumps(body, ensure_ascii=False) if body else ""
        url = (self.cfg.get("base_url") or DEFAULT_BASE_URL).rstrip("/") + path
        try:
            resp = requests.request(method, url,
                                    data=body_str.encode("utf-8") if body_str else None,
                                    params=params, headers=self._headers(body_str),
                                    timeout=self.timeout)
        except requests.RequestException as e:
            self.last_error = f"{type(e).__name__}: {truncate(str(e), 100)}"
            return {"error": f"腾讯会议接口请求失败：{self.last_error}", "mode": "record"}
        try:
            data = resp.json()
        except ValueError:
            data = {"raw": truncate(resp.text, 400)}
        if resp.status_code >= 400:
            self.last_error = f"HTTP {resp.status_code}"
            return {"error": f"腾讯会议接口返回 {resp.status_code}",
                    "detail": data, "mode": "record"}
        return data

    # ---------------------------------------------------------- 查询
    def meeting_info(self, meeting_id):
        """按会议 ID 取详情。meeting_id 是接口内部 ID，不是 9 位会议号。"""
        params = {"userid": self.cfg.get("userid", ""), "instanceid": "1"}
        return self._request("GET", f"/v1/meetings/{meeting_id}", params=params)

    def meeting_by_code(self, meeting_code, start_time="", end_time=""):
        """按 9 位会议号查——用户手里通常只有这个。"""
        body = {"userid": self.cfg.get("userid", ""), "instanceid": 1,
                "meeting_code": meeting_code}
        if start_time:
            body["start_time"] = start_time
        if end_time:
            body["end_time"] = end_time
        return self._request("POST", "/v1/meetings/query", body=body)

    def user_meetings(self, userid=None, start_time="", end_time="", page=1):
        body = {"userid": userid or self.cfg.get("userid", ""), "instanceid": 1, "page": page}
        if start_time:
            body["start_time"] = start_time
        if end_time:
            body["end_time"] = end_time
        return self._request("POST", "/v1/meetings/list", body=body)

    def participants(self, meeting_id):
        params = {"userid": self.cfg.get("userid", "")}
        return self._request("GET", f"/v1/meetings/{meeting_id}/participants", params=params)

    def recordings(self, meeting_id):
        """返回录制文件地址。**不是转写文本**——要文字得下载音频另行转写。"""
        params = {"userid": self.cfg.get("userid", "")}
        return self._request("GET", f"/v1/addresses/{meeting_id}/recordings", params=params)


def normalize_meeting(raw, source="api"):
    """把接口返回或人工登记的信息统一成一个形状，纪要生成器只认这个形状。"""
    raw = raw or {}
    if "error" in raw:
        return {"ok": False, "error": raw["error"], "detail": raw.get("detail"),
                "source": source, "at": now_cn()}
    first = (raw.get("meeting_info_list") or raw.get("meetings") or [raw])
    m = first[0] if isinstance(first, list) and first else raw
    attendees = []
    for a in (m.get("participants") or m.get("attendee_list") or []):
        if isinstance(a, dict):
            attendees.append({"name": a.get("nick_name") or a.get("name") or a.get("userid") or "",
                              "userid": a.get("userid", ""),
                              "join": _ts(a.get("first_join_time") or a.get("join_time")),
                              "duration_min": _minutes(a.get("duration") or a.get("stay_time"))})
        elif isinstance(a, str):
            attendees.append({"name": a, "userid": "", "join": "", "duration_min": None})
    recs = []
    for r in (m.get("record_files") or m.get("recordings") or []):
        if isinstance(r, dict):
            recs.append({"url": r.get("download_url") or r.get("record_file_url") or "",
                         "start": _ts(r.get("record_start_time")),
                         "end": _ts(r.get("record_stop_time")),
                         "size_mb": round((r.get("record_size") or 0) / 1048576, 1)})
    return {
        "ok": True, "source": source, "at": now_cn(),
        "meeting_id": m.get("meeting_id") or m.get("id") or "",
        "meeting_code": m.get("meeting_code") or "",
        "subject": m.get("subject") or m.get("title") or "",
        "start": _ts(m.get("start_time")), "end": _ts(m.get("end_time")),
        "duration_min": _minutes(m.get("meeting_duration") or m.get("duration")),
        "host": m.get("host_name") or m.get("host") or "",
        "organizer": m.get("creator_name") or m.get("creator") or "",
        "attendee_count": m.get("current_size") or m.get("participant_count") or len(attendees),
        "attendees": attendees, "recordings": recs,
        "transcript": "",
        "transcript_note": "接口不提供转写文本。要文字记录请在腾讯会议客户端开启智能录制/会议纪要，"
                           "或下载录音后自行转写，再把文本粘给 minutes 生成器。",
        "raw_keys": sorted(k for k in m.keys())[:24],
    }


def _minutes(v):
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return round(n / 60, 1) if n > 600 else n


def manual_meeting(subject, date="", start="", end="", duration_min=None, host="",
                   attendees=None, location="腾讯会议", meeting_code="", notes="",
                   transcript="", decisions=None, actions=None):
    """人工登记模式。没配接口凭证时用这个，照样能出规范纪要。"""
    return {
        "ok": True, "source": "manual", "at": now_cn(),
        "meeting_id": "", "meeting_code": meeting_code, "subject": subject,
        "date": date, "start": start, "end": end,
        "duration_min": duration_min, "host": host, "organizer": host,
        "location": location,
        "attendee_count": len(attendees or []),
        "attendees": [{"name": a, "userid": "", "join": "", "duration_min": None}
                      for a in (attendees or [])],
        "recordings": [], "transcript": transcript,
        "transcript_note": "内容由人工提供，未经腾讯会议接口核对。",
        "notes": notes, "decisions": decisions or [], "actions": actions or [],
    }
