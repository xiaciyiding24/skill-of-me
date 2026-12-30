# -*- coding: utf-8 -*-
"""腾讯会议接入层 core/tencent_meet.py + 会议纪要生成器还没被锁住的那半张网。

为什么这些用例必须存在（都是已经踩到或随时会踩的坑）：

1. **status() 的键名就是接口契约。** cmd_meetings 曾经判 `st.get("configured")`，
   而 status() 返回的键是 `mode` —— 读一个根本不存在的键永远得到 None，结果是
   **用户把凭证配齐了也照样只回 "configured": False**，接口分支一次都进不去，
   而且看起来像"你没配"。本文件既锁 status() 的键集合，也锁"注入假凭证后
   cmd_meetings 真的去打接口"。
2. **签名一错就是 401，而且报不出原因。** X-TC-Signature = HMAC-SHA256(secret_key,
   secret_id + ts + body_str)：nonce 不参与签名、X-TC-Ts 与 X-TC-Timestamp 两套头
   都要发（官方文档与本项目其它包用词不一致）、空值头必须剔除。这里用本地手算的
   十六进制金标把公式钉死，改公式的人当天就会看到红。
3. **接口不可用是常态，不是崩溃。** 未配置 / 没装 requests / 连接被重置 / HTTP 500 /
   返回 HTML 错误页，五种降级路径必须都返回带 error+mode 的 dict 而不是抛异常——
   纪要生成器接不住异常，用户看到的就是一整片堆栈。
4. **产品红线：接口给的是录制文件地址，不是转写文本。** normalize 出来的 transcript
   永远为空、transcript_note 永远写明"接口不提供转写文本"，否则使用者会以为纪要
   自动带了文字记录。
5. **机器只整理、不代写。** 自动抽出的决议/待办全部标 needs_confirmation，渲染时
   必须带"待人工确认"字样；人工填写的条目不带 ⚠。缺转写、缺责任人、缺主持人记录人
   这类空洞必须落到 gaps 里，而不是编一句话填上。

零网络：conftest 的 session 级 socket 守卫把真 connect 直接打成 AssertionError。
`_request` 里是函数级 `import requests`，所以桩法是 monkeypatch.setitem(sys.modules,
"requests", 假模块)；缺库那条用 sys.modules["requests"] = None 触发 ImportError。
时间戳桩在 core.tencent_meet.time 上；时区相关的 _ts 用假 datetime 固定成 UTC+8，
不赌本机时区。落盘只进 tmp_path。
"""
import hashlib
import hmac
import json
import sys
import types
from pathlib import Path

import cli
from core import tencent_meet as TM
from core.util import today_cn
from generators import minutes

# ------------------------------------------------------------------ 测试替身

SID = "AKID-TEST-PLACEHOLDER-NOT-REAL"
SKEY = "MySecretKeyForTest0000000000000000"
#: _headers 里 ts 取 int(time.time())，冻结在这个值上，签名与头都可预测
FIXED_NOW = 1700000000.123
FIXED_TS = "1700000000"


def _cfg(**kw):
    base = {"secret_id": SID, "secret_key": SKEY, "app_id": "1600000000",
            "sdk_id": "sdk-1", "userid": "u-001",
            "base_url": "https://api.meeting.qq.com"}
    base.update(kw)
    return base


class _Clock:
    """顶掉 core.tencent_meet.time：只留 time()，睡与不睡都由用例决定。"""

    def __init__(self, now=FIXED_NOW):
        self.now = now

    def time(self):
        return self.now


class _RequestException(Exception):
    pass


class _FakeConnectionError(_RequestException):
    pass


#: type(e).__name__ 会原样进 last_error 和 error 文案，所以假异常必须用真名
_FakeConnectionError.__name__ = "ConnectionError"


class _Resp:
    """假 requests 响应：payload=None 表示 .json() 会抛 ValueError（非 JSON 页）。"""

    def __init__(self, payload=None, status=200, text=""):
        self.payload = payload
        self.status_code = status
        self.text = text if text != "" else json.dumps(payload or "", ensure_ascii=False)

    def json(self):
        if self.payload is None:
            raise ValueError("响应不是 JSON")
        return self.payload


class _FakeRequests(types.ModuleType):
    """假 requests 模块：有 request() 与 RequestException，并把每次调用记下来。"""

    def __init__(self, *script):
        super().__init__("requests")
        self.RequestException = _RequestException
        self.ConnectionError = _FakeConnectionError
        self.script = list(script)
        self.calls = []

    def request(self, method, url, data=None, params=None, headers=None, timeout=None):
        self.calls.append({"method": method, "url": url, "data": data,
                           "params": params, "headers": dict(headers or {}),
                           "timeout": timeout})
        item = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(item, Exception):
            raise item
        return item


def _stub_requests(monkeypatch, *script):
    mod = _FakeRequests(*script)
    monkeypatch.setitem(sys.modules, "requests", mod)
    return mod


def _sent_body(call):
    return json.loads(call["data"].decode("utf-8")) if call["data"] else None


def _creds(monkeypatch, **overrides):
    """把六个环境变量显式设成给定值或清空，别依赖调用机器上残留的凭证。"""
    for key in ("secret_id", "secret_key", "app_id", "sdk_id", "userid", "base_url"):
        v = overrides.get(key, "")
        env = TM.ENV_KEYS[key]
        if v:
            monkeypatch.setenv(env, v)
        else:
            monkeypatch.delenv(env, raising=False)


class _CnDateTimeStub:
    """固定按 UTC+8 解释秒级时间戳：本机时区不该决定纪要上的开会时间。

    源码必须显式把北京时区传进 fromtimestamp；退回本机时区（tz=None）就在这里红。"""

    @staticmethod
    def fromtimestamp(sec, tz=None):
        import datetime as _dt
        assert tz is not None and tz.utcoffset(None) == _dt.timedelta(hours=8), \
            "开会时间必须按北京时区解释，不能用本机时区"
        return _dt.datetime.fromtimestamp(int(sec), tz)


def _patch_beijing_time(monkeypatch):
    monkeypatch.setattr(TM, "datetime", _CnDateTimeStub())
    return _CnDateTimeStub


def _client(monkeypatch, cfg=None):
    monkeypatch.setattr(TM, "time", _Clock())
    return TM.TencentMeetingClient(config=cfg or _cfg())


# ================================================================== 1. 配置判定

def test_no_credentials_reports_record_mode_and_lists_every_missing_env_key(monkeypatch):
    """"没配腾讯会议"要说清缺哪三个，否则用户只会去翻一个根本不存在的配置文件。"""
    _creds(monkeypatch)
    st = TM.status()
    assert st["mode"] == "record", f"三件必配的都没给时必须是 record：{st['mode']}"
    assert set(st["missing_keys"]) == {"TENCENT_MEETING_SECRET_ID",
                                       "TENCENT_MEETING_SECRET_KEY",
                                       "TENCENT_MEETING_USER_ID"}, \
        f"missing_keys 要齐全且用环境变量名，方便照着设：{st['missing_keys']}"
    assert st["present_keys"] == []
    assert "人工登记" in st["note"] and "record" in st["note"], \
        f"note 必须说明走人工登记模式：{st['note']}"
    for env in st["missing_keys"]:
        assert env in st["note"], f"note 里要逐个点名缺哪个变量：{st['note']}"


def test_app_id_and_sdk_id_alone_stay_in_record_mode(monkeypatch):
    """REQUIRED 是三件缺一不可：只给 AppId/SdkId 时走接口必然 401，宁可不走。"""
    _creds(monkeypatch, app_id="1600000000", sdk_id="sdk-1")
    c = TM.configured()
    assert c["mode"] == "record", f"缺 secret_id/secret_key/userid 不能进 api：{c}"
    assert set(c["missing_keys"]) == {"TENCENT_MEETING_SECRET_ID",
                                      "TENCENT_MEETING_SECRET_KEY",
                                      "TENCENT_MEETING_USER_ID"}
    assert set(c["present_keys"]) == {"TENCENT_MEETING_APP_ID", "TENCENT_MEETING_SDK_ID"}


def test_three_required_env_keys_switch_to_api_mode(monkeypatch):
    _creds(monkeypatch, secret_id=SID, secret_key=SKEY, userid="u-001")
    c = TM.configured()
    assert c["mode"] == "api", f"三件齐了就该是 api：{c['mode']}"
    assert c["missing_keys"] == []
    assert c["base_url"] == "https://api.meeting.qq.com", "没给 BASE_URL 时用默认站点"
    assert TM.status()["note"].startswith("已配置")
    # 自建 BASE_URL 也必须生效，私有化部署的会就在那儿
    _creds(monkeypatch, secret_id=SID, secret_key=SKEY, userid="u-001",
           base_url="https://meeting.example.internal/")
    assert TM.configured()["base_url"] == "https://meeting.example.internal/"


def test_status_exposes_mode_and_not_configured(monkeypatch):
    """锁死 status() 的键集合。

    真实事故：cmd_meetings 判的是 `st.get("configured")`，而本函数从来不返回
    configured 这个键（键名是 mode）。凭证配好了也永远进不了 api 分支，
    用户得到的是"configured: False"，并被引导去设一遍其实早就设好的变量。
    """
    _creds(monkeypatch, secret_id=SID, secret_key=SKEY, userid="u-001")
    st = TM.status()
    assert set(st) == {"mode", "present_keys", "missing_keys", "base_url", "note", "hint"}, \
        f"status() 的对外键集变了就要同步所有读它的调用点：{sorted(st)}"
    assert "mode" in st and "configured" not in st, \
        "读 configured 这个不存在的键就是 cmd_meetings 的老 bug"
    assert st["mode"] == "api"
    assert TM.TencentMeetingClient().is_configured() is True, \
        "同一个判定在 status() 与 client 两侧必须一致"


# ================================================================== 2. 签名与请求头

def test_signature_matches_a_hand_computed_hmac_vector():
    """金标：固定 secret_id/secret_key/ts/body，把期望 hex 写死。

    期望值来源：本用例外面用同一条公式手算
    HMAC_SHA256(key=SKEY, msg=SID + "1700000000" + body_str) 的 hexdigest，
    body_str 是 json.dumps(body, ensure_ascii=False) 的结果（本地计算，零网络）。
    签名算错的线上表现是 HTTP 401 且响应体不给原因，只能靠这种钉死的向量发现。
    """
    body = {"userid": "u-001", "instanceid": 1, "page": 1}
    body_str = json.dumps(body, ensure_ascii=False)
    expected = hmac.new(SKEY.encode("utf-8"), (SID + FIXED_TS + body_str).encode("utf-8"),
                        hashlib.sha256).hexdigest()
    assert expected == "80b68cd346fc787ec0912a89453fd878026e0dc6958edf3243130eaec6927974", \
        "本地参照实现和写死的金标必须先对上，否则金标本身是错的"
    client = TM.TencentMeetingClient(config=_cfg())
    assert client._sign(FIXED_TS, body_str, nonce="22") == expected, \
        "签名必须是 HMAC-SHA256(secret_key, secret_id+ts+body_str) 的 hexdigest"
    # 换 body 就必须换签名：把签名写死成常量的人这条会红
    assert client._sign(FIXED_TS, '{"page": 2}', "22") != expected
    assert client._sign("1700000001", body_str, "22") != expected, "ts 也在校验范围内"


def test_headers_carry_both_timestamp_spellings_and_drop_empty_values(monkeypatch):
    """少发一套时间头、或者把空的 AppId 发出去，都会让请求在网关那边变样。"""
    client = _client(monkeypatch, _cfg(app_id="", sdk_id=""))
    body_str = json.dumps({"a": 1}, ensure_ascii=False)
    h = client._headers(body_str)
    assert h["X-TC-Key"] == SID, f"X-TC-Key 就是 secret_id：{h.get('X-TC-Key')}"
    assert h["X-TC-Ts"] == FIXED_TS and h["X-TC-Timestamp"] == FIXED_TS, \
        f"官方文档用 X-TC-Timestamp，本项目其它包用 X-TC-Ts，两套都得在：{sorted(h)}"
    assert h["X-TC-Ts"] == h["X-TC-Timestamp"], "两个头必须同源，否则服务端按哪个校验都会错"
    assert "AppId" not in h and "SdkId" not in h, \
        f"空值头必须剔除，带着空 AppId 上去会被当成参数错误：{sorted(h)}"
    assert h["X-TC-Registered"] == "1" and h["Content-Type"] == "application/json"
    assert h["X-TC-Signature"] == client._sign(FIXED_TS, body_str, h["X-TC-Nonce"])
    full = _client(monkeypatch, _cfg())._headers(body_str)
    assert full["AppId"] == "1600000000" and full["SdkId"] == "sdk-1"


def test_nonce_is_not_part_of_the_signature(monkeypatch):
    """腾讯会议这套签名不签 nonce：nonce 变、签名必须不变。

    反过来也要成立才算锁住：把 nonce 误加进签名原文的话，服务端 401。
    """
    body_str = json.dumps({"userid": "u-001"}, ensure_ascii=False)
    client = _client(monkeypatch, _cfg())
    n1 = client._headers(body_str)["X-TC-Nonce"]
    monkeypatch.setattr(TM, "time", _Clock(FIXED_NOW + 0.333))
    h2 = client._headers(body_str)
    assert h2["X-TC-Nonce"] != n1, f"同一秒外的时间该换个 nonce：{n1} vs {h2['X-TC-Nonce']}"
    assert h2["X-TC-Ts"] == FIXED_TS, "ts 取整秒，微小时间差不能改 ts"
    assert h2["X-TC-Signature"] == client._headers(body_str)["X-TC-Signature"], \
        "nonce 不参与签名：换 nonce 而签名原文没变时，签名必须一模一样"


# ================================================================== 3. _request 降级矩阵

def test_unconfigured_request_degrades_to_record_instead_of_raising(monkeypatch):
    """没配凭证时纪要照样要能出：这里返回状态而不是抛异常。"""
    api = _stub_requests(monkeypatch, _Resp(payload={}))
    client = _client(monkeypatch, _cfg(secret_id="", secret_key=""))
    got = client.meeting_info("M1")
    assert got == {"error": "未配置凭证", "mode": "record"}, f"降级形状固定：{got}"
    assert client.last_error == "未配置凭证"
    assert api.calls == [], "没配凭证绝不能真的发请求（也过不了 conftest 的联网守卫）"


def test_missing_requests_library_says_pip_install(monkeypatch):
    """技能包只承诺标准库可跑：requests 不在时得给安装指引，不能 ImportError 掀桌。"""
    monkeypatch.setattr(TM, "time", _Clock())
    monkeypatch.setitem(sys.modules, "requests", None)
    client = TM.TencentMeetingClient(config=_cfg())
    got = client.meeting_info("M1")
    assert got["mode"] == "record"
    assert "pip install requests" in got["error"], f"要给出可执行的修法：{got['error']}"
    assert client.last_error == "缺少 requests", f"last_error 要留内部标记：{client.last_error}"


def test_transport_failure_reports_the_exception_type(monkeypatch):
    """连接被重置这类故障要把类型带出来，否则查不出是网络还是签名问题。"""
    api = _stub_requests(monkeypatch, _FakeConnectionError("Connection reset by peer"))
    client = _client(monkeypatch)
    got = client.meeting_info("M1")
    assert "ConnectionError" in got["error"], f"异常类型必须出现在 error 里：{got}"
    assert "请求失败" in got["error"] and got["mode"] == "record"
    assert client.last_error.startswith("ConnectionError"), \
        f"last_error 要留原始类型，供上层复述：{client.last_error}"
    assert api.calls[0]["method"] == "GET" and api.calls[0]["timeout"] == 20


def test_http_500_keeps_the_response_detail(monkeypatch):
    _stub_requests(monkeypatch, _Resp(payload={"code": 12000, "message": "内部错误"}, status=500))
    client = _client(monkeypatch)
    got = client.meeting_info("M1")
    assert got["error"] == "腾讯会议接口返回 500", f"错误要说清状态码：{got}"
    assert got["detail"] == {"code": 12000, "message": "内部错误"}, \
        "接口给的业务码是排障唯一线索，不能被丢掉"
    assert got["mode"] == "record" and client.last_error == "HTTP 500"


def test_non_json_body_is_kept_as_raw_text(monkeypatch):
    """网关/私有化代理常回 HTML 错误页：.json() 崩了也不能把整段答复丢掉。"""
    _stub_requests(monkeypatch, _Resp(payload=None, status=200, text="E" * 500))
    got = _client(monkeypatch).meeting_info("M1")
    assert set(got) == {"raw"}, f"非 JSON 时落成 raw 壳：{sorted(got)}"
    assert got["raw"] == "E" * 400 + "…", f"raw 要截断到 400 字：{len(got['raw'])}"


def test_json_payload_is_handed_back_untouched(monkeypatch):
    payload = {"meetings": [{"meeting_id": "M1", "subject": "党委会"}], "total": 1}
    _stub_requests(monkeypatch, _Resp(payload=payload))
    got = _client(monkeypatch).user_meetings()
    assert got == payload, "正常返回不许被二次加工：cmd_meetings 就是把这份原样交给用户的"


# ================================================================== 4. 五个查询方法的请求形状

def test_meeting_info_sends_userid_and_instanceid_as_query_params(monkeypatch):
    api = _stub_requests(monkeypatch, _Resp(payload={"meeting_info_list": []}))
    _client(monkeypatch).meeting_info("MTG123456")
    call = api.calls[0]
    assert call["method"] == "GET"
    assert call["url"] == "https://api.meeting.qq.com/v1/meetings/MTG123456", call["url"]
    assert call["params"] == {"userid": "u-001", "instanceid": "1"}, \
        f"userid 从配置取、instanceid 必须带上：{call['params']}"
    assert call["data"] is None, "GET 不该带 body（带了签名原文就不一致了）"
    assert call["headers"]["X-TC-Signature"], "签名头必须存在"


def test_meeting_by_code_posts_the_nine_digit_code(monkeypatch):
    """用户手里通常只有 9 位会议号，这个方法的 body 形状错了就是查无此会。"""
    api = _stub_requests(monkeypatch, _Resp(payload={"meeting_info_list": []}))
    _client(monkeypatch).meeting_by_code("123-456-789")
    call = api.calls[0]
    assert call["method"] == "POST" and call["url"].endswith("/v1/meetings/query"), call["url"]
    assert _sent_body(call) == {"userid": "u-001", "instanceid": 1,
                                "meeting_code": "123-456-789"}, f"{_sent_body(call)}"
    assert call["params"] is None
    _client(monkeypatch).meeting_by_code("123-456-789", start_time="1700000000",
                                         end_time="1700864000")
    body = _sent_body(api.calls[1])
    assert body["start_time"] == "1700000000" and body["end_time"] == "1700864000", \
        "给了窗口就得传，接口默认只回最近一小段"


def test_user_meetings_carries_page_and_time_window(monkeypatch):
    api = _stub_requests(monkeypatch, _Resp(payload={"meetings": []}))
    client = _client(monkeypatch)
    client.user_meetings(start_time="1", end_time="2", page=3)
    call = api.calls[0]
    assert call["method"] == "POST" and call["url"].endswith("/v1/meetings/list"), call["url"]
    assert _sent_body(call) == {"userid": "u-001", "instanceid": 1, "page": 3,
                                "start_time": "1", "end_time": "2"}, _sent_body(call)
    client.user_meetings(userid="another-user")
    assert _sent_body(api.calls[1]) == {"userid": "another-user", "instanceid": 1, "page": 1}, \
        "显式 userid 要能盖掉配置里的"


def test_participants_hits_the_meeting_scoped_path(monkeypatch):
    api = _stub_requests(monkeypatch, _Resp(payload={"participants": []}))
    _client(monkeypatch).participants("MTG123456")
    call = api.calls[0]
    assert call["method"] == "GET"
    assert call["url"] == "https://api.meeting.qq.com/v1/meetings/MTG123456/participants"
    assert call["params"] == {"userid": "u-001"}


def test_recordings_returns_addresses_for_the_requested_meeting(monkeypatch):
    """现状锁定：路径是 /v1/addresses/{id}/recordings（官方文档里云录制文件是
    /v1/records/{id}/record_files，此处疑为笔误，改动时同步本用例并在汇报里留痕）。"""
    api = _stub_requests(monkeypatch, _Resp(payload={"record_files": []}))
    _client(monkeypatch).recordings("MTG123456")
    call = api.calls[0]
    assert call["method"] == "GET"
    assert "MTG123456" in call["url"], f"会议 ID 必须拼进路径：{call['url']}"
    assert call["url"] == "https://api.meeting.qq.com/v1/addresses/MTG123456/recordings"
    assert call["params"] == {"userid": "u-001"}


# ================================================================== 5. normalize_meeting

def test_normalize_peels_either_api_list_shell_or_a_bare_meeting():
    meeting = {"meeting_id": "M1", "subject": "第三季度党委会"}
    for shell in ({"meeting_info_list": [meeting, {"subject": "第二场"}]},
                  {"meetings": [meeting, {"subject": "第二场"}]}):
        got = TM.normalize_meeting(shell)
        assert got["ok"] and got["meeting_id"] == "M1", f"两种壳都要取到第一条：{shell}"
        assert got["subject"] == "第三季度党委会", "取错条就会把别的会写进纪要"
    assert TM.normalize_meeting(meeting)["meeting_id"] == "M1", "裸 dict 也是合法壳"
    assert TM.normalize_meeting(None)["ok"] is True, "空输入不能抛，退化成空纪要底座"


def test_normalize_turns_an_api_error_into_an_unusable_but_explained_record():
    got = TM.normalize_meeting({"error": "腾讯会议接口返回 500",
                                "detail": {"code": 12000}, "mode": "record"}, source="api")
    assert got["ok"] is False
    assert got["error"] == "腾讯会议接口返回 500" and got["detail"] == {"code": 12000}, \
        f"接口原因与原始 detail 都得留着才能排障：{got}"
    assert got["source"] == "api" and got["at"], "失败也要标数据来源和时间，避免被当成人工登记"


def test_normalize_accepts_dict_and_bare_string_attendees():
    raw = {"subject": "支委会", "participants": [
        {"nick_name": "张三", "userid": "u1", "first_join_time": 1700000100, "duration": 90},
        {"name": "李四", "userid": "u2"},
        {"userid": "u3"},
        "王五"]}
    got = TM.normalize_meeting(raw)
    names = [a["name"] for a in got["attendees"]]
    assert names == ["张三", "李四", "u3", "王五"], f"昵称/姓名/userid/裸字符串都要认：{names}"
    assert got["attendees"][3] == {"name": "王五", "userid": "", "join": "",
                                   "duration_min": None}, "裸字符串只能给名字"
    assert got["attendee_count"] == 4, "接口没给 current_size 时用列表长度，别写 0"


def test_normalize_formats_epoch_seconds_as_beijing_wall_clock(monkeypatch):
    """接口发的是秒级时间戳；纪要上写 "1700000000" 或者写成本机时区都是错的。"""
    _patch_beijing_time(monkeypatch)
    got = TM.normalize_meeting({"subject": "党委会", "start_time": 1700000000,
                                "end_time": 1700003600})
    assert got["start"] == "2023-11-15 06:13", f"UTC+8 下的开会时间：{got['start']}"
    assert got["end"] == "2023-11-15 07:13"
    assert TM._ts(0) == "" and TM._ts(None) == "", "没有该字段时给空串而不是 1970"
    assert TM._ts("not-a-number") == "not-a-number", "解不出来时原样回显，不许编一个时间"


def test_duration_heuristic_says_seconds_above_600_and_minutes_below(monkeypatch):
    """启发式（现状照实锁住）：接口有的字段回秒、有的回分钟，没有单位说明。

    >600 当作秒折算，≤600 原样当分钟。代价是"620 分钟"（十小时以上的会）会被
    算成 10.3 分钟——真开到那种会的人得自己核对 duration_min。
    """
    assert TM._minutes(601) == 10.0, "601 秒 → 10.0 分钟"
    assert TM._minutes(599) == 599, "599 视为分钟原样返回"
    assert TM._minutes(600) == 600, "600 在阈值内，仍按分钟处理"
    assert TM._minutes(3600) == 60.0 and TM._minutes("5400") == 90.0
    assert TM._minutes(None) is None and TM._minutes("") is None
    assert TM._minutes("待定") is None, "解不出来给 None，让 gaps 去说缺时长"
    assert TM.normalize_meeting({"meeting_duration": 601})["duration_min"] == 10.0


def test_normalize_converts_record_file_bytes_to_megabytes(monkeypatch):
    _patch_beijing_time(monkeypatch)
    raw = {"subject": "党委会", "record_files": [
        {"download_url": "https://dl/a.mp4", "record_start_time": 1700000000,
         "record_stop_time": 1700001000, "record_size": 52428800},
        {"record_file_url": "https://dl/b.mp4"},
        "不该被当成录制文件"]}
    recs = TM.normalize_meeting(raw)["recordings"]
    assert len(recs) == 2, f"裸字符串不能冒充录制文件：{recs}"
    assert recs[0]["url"] == "https://dl/a.mp4" and recs[0]["size_mb"] == 50.0, \
        f"字节要按 1048576 折算成 MB：{recs[0]}"
    assert recs[0]["start"] == "2023-11-15 06:13" and recs[0]["end"] == "2023-11-15 06:30"
    assert recs[1]["url"] == "https://dl/b.mp4" and recs[1]["size_mb"] == 0.0, \
        "没给 size 时给 0.0，别把 None 混进数值列"


def test_api_meeting_never_claims_to_carry_a_transcript():
    """产品红线：接口只给录制文件地址，绝没有转写文本。

    如果 transcript 被填成空以外任何东西、或者这段说明丢了，用户会以为
    纪要自动带上了逐字记录，直接照着下发。
    """
    got = TM.normalize_meeting({"subject": "党委会",
                                "recordings": [{"download_url": "https://dl/a.mp4"}]})
    assert got["transcript"] == ""
    assert "接口不提供转写文本" in got["transcript_note"], got["transcript_note"]
    assert "客户端" in got["transcript_note"] and "转写" in got["transcript_note"], \
        "要给出拿到文字记录的正当途径，而不是只说没有"
    assert got["recordings"][0]["url"] == "https://dl/a.mp4", "录制地址仍然照给，这是接口能给的全部"
    assert got["source"] == "api" and got["raw_keys"], "raw_keys 便于核对接口哪天改了字段"


# ================================================================== 6. 人工登记

def test_manual_meeting_declares_itself_as_unverified_human_input():
    got = TM.manual_meeting("主题党日", date="2026-10-11", host="张三",
                            attendees=["张三", "李四", "王五"],
                            transcript="张三：本周把学习安排发下去。",
                            location="党员活动室")
    assert got["ok"] and got["source"] == "manual", "人工登记必须自报家门"
    assert got["attendee_count"] == 3 == len(got["attendees"]), "人数要和列表条数一致"
    assert [a["name"] for a in got["attendees"]] == ["张三", "李四", "王五"]
    assert got["transcript"] == "张三：本周把学习安排发下去。", "人工给的转写必须原样带上"
    assert "未经腾讯会议接口核对" in got["transcript_note"], got["transcript_note"]
    assert got["organizer"] == got["host"] and got["location"] == "党员活动室"
    assert got["decisions"] == [] and got["actions"] == [], "默认空列表，留给 minutes 去标 gap"
    assert not got["notes"], f"notes 默认给空（现状是空字符串而非空列表）：{got['notes']!r}"
    assert got["meeting_id"] == "" and got["recordings"] == []


# ================================================================== 7. cli.cmd_meetings

def test_unconfigured_meetings_tells_the_user_how_to_configure_or_skip(monkeypatch):
    """未配置是一种状态而不是这次调用失败：ok 必须是 True，还要给两条出路。"""
    _creds(monkeypatch)
    got = cli.run("meetings", {})
    assert got["ok"] and got["configured"] is False and got["meetings"] == []
    assert got["status"]["mode"] == "record", "status 原样带出去，前端据此显示降级"
    assert "TENCENT_MEETING_SECRET_ID" in got["how"], got["how"]
    # 现状：how 只把第一个变量写全，后四个用简称，照着抄会设错变量名
    for short in ("SECRET_KEY", "APP_ID", "SDK_ID", "USER_ID", "BASE_URL"):
        assert short in got["how"], f"how 要列出全部六个变量：{short} 不在 {got['how']}"
    assert "环境变量" in got["how"] and "不要写进任何文件" in got["how"], \
        f"凭证只能来自环境变量这条纪律要写在指引里：{got['how']}"
    assert "手工录入" in got["hint"] and "minutes" in got["hint"], \
        f"hint 要给不配也能干的路：{got['hint']}"


def test_configured_credentials_make_cmd_meetings_actually_hit_the_api(monkeypatch):
    """锁死修掉的那个 bug：凭证配齐后 cmd_meetings 必须真去调接口。

    原来判 `st.get("configured")`（status() 根本没有这个键），配好凭证也永远返回
    "configured": False，用户被反复引导重设环境变量。
    """
    _creds(monkeypatch, secret_id=SID, secret_key=SKEY, userid="u-001",
           app_id="1600000000", sdk_id="sdk-1")
    payload = {"meetings": [{"meeting_id": "M1", "subject": "第三季度党委会"}], "total": 1}
    api = _FakeRequests(_Resp(payload=payload))
    monkeypatch.setitem(sys.modules, "requests", api)
    monkeypatch.setattr(TM, "time", _Clock())
    got = cli.run("meetings", {"days": 7, "page": 2})
    assert got["ok"] and got["configured"] is True, f"配了凭证绝不能还说没配：{got}"
    assert got["status"]["mode"] == "api"
    assert got["meetings"] == payload, "接口返回原样交给用户，别在 CLI 层加工"
    assert len(api.calls) == 1, f"必须真的发了一次请求（老 bug 在这里是 0 次）：{api.calls}"
    body = _sent_body(api.calls[0])
    assert api.calls[0]["url"].endswith("/v1/meetings/list")
    assert body["userid"] == "u-001" and body["page"] == 2, f"--page 要传到接口：{body}"
    start, end = got["window"]["start"], got["window"]["end"]
    assert isinstance(start, str) and isinstance(end, str), f"窗口是秒级字符串：{got['window']}"
    assert start.isdigit() and end.isdigit(), f"必须是纯数字秒级时间戳：{start}, {end}"
    assert int(end) - int(start) == 8 * 86400, \
        f"days=7 时窗口是 [now-7d, now+1d]：{int(end) - int(start)} 秒"
    assert body["start_time"] == start and body["end_time"] == end, \
        "CLI 给的窗口和实际请求的窗口必须一致"
    assert "meeting_id" in got["note"], "要告诉用户下一步拿 meeting_id 去喂 minutes"


# ================================================================== 8. minutes 生成器

T_STAMPED = (
    "[00:01:02]\n"
    "张三：本次会议决定开展党纪学习教育专题读书班。\n"
    "00:15\n"
    "这项安排要报上级备案，请宣传委员牵头落实，下周三前把课件发给全体党员。\n"
    "[00:20]\n"
    "李四：同意，由组织委员负责登记学习时长，本月底前报送台账。")


def test_split_turns_drops_timestamp_lines_and_merges_continuous_speech():
    """转写文件里到处是 [00:01:02] 这种独立时间行：留着它们议题就碎成一片。"""
    turns = minutes.split_turns(T_STAMPED)
    assert [t["speaker"] for t in turns] == ["张三", "李四"], \
        f"两条时间戳行既不能割裂发言、也不能凭空多出一个发言人：{turns}"
    for t in turns:
        assert "00:01:02" not in t["text"] and "00:15" not in t["text"], \
            f"时间戳行必须被剔干净：{t['text']}"
        assert t["text"], "不能留下空文本的发言"
    assert "这项安排要报上级备案" in turns[0]["text"], \
        f"夹在中间、没有冒号前缀的行要归到上一位发言人：{turns[0]['text']}"
    joined = minutes.split_turns("张三：第一句。\n第二句还是张三。\n\n第三句。\n")
    assert len(joined) == 1, f"同一人的连续多行应合并成一条发言：{joined}"
    assert joined[0]["text"] == "第一句。 第二句还是张三。 第三句。", joined[0]["text"]


def test_split_turns_refuses_to_read_a_name_from_lines_ending_in_de_or_le():
    """"到场的：各位都要来" 里的"到场的"不是人名。

    人名正则很宽（1~12 个汉字后跟冒号），不排掉"的/了/和/在/是"结尾的行，
    纪要里就会出现"到场的主席""安排好了"这类发言人，参会名单也跟着脏。
    """
    turns = minutes.split_turns(
        "张三：先说个事。\n到场的：各位同志都要来。\n安排好了：会后要报送材料。"
        "知情的：这件事不用扩散。")
    assert [t["speaker"] for t in turns] == ["张三"], \
        f'"的/了"结尾的行不能被当成人名：{[t["speaker"] for t in turns]}'
    assert "到场的：各位同志都要来。" in turns[0]["text"] and \
        "知情的：这件事不用扩散。" in turns[0]["text"], \
        f"被误认的整行要留在上一段发言里，一个字都不能丢：{turns[0]['text']}"
    head = minutes.split_turns("到场的：各位同志都要来。\n散了的：会后留下。")
    assert [t["speaker"] for t in head] == ["未标注发言人"], \
        f"开头就没有真人发言时只能归为未标注：{head}"
    assert "散了的：会后留下。" in head[0]["text"], "整段内容仍要保留"


def test_extract_candidates_grabs_owner_and_due_from_the_sentence():
    """"由组织委员负责…本月底前…" 这类话里的责任人和时限必须抠出来，
    否则待办表全是"待定"，会后没人认领。"""
    dec, act = minutes.extract_candidates(T_STAMPED)
    assert dec and all(d["needs_confirmation"] and d["verbatim"] for d in dec)
    assert all(d["speaker"] for d in dec), "候选决议要带发言人，人工核对时问得到人"
    owners = {a["owner"] for a in act}
    dues = {a["due"] for a in act}
    assert "组织委员" in owners, f'"由X负责"要认出责任人：{act}'
    assert "宣传委员" in owners, f'"请X牵头落实"也要认出来：{act}'
    assert "本月底前" in dues, f"时限要抠到字面：{dues}"
    assert any(d == "下周三" for d in dues), \
        "现状：正则把「下周三前」抠成「下周三」，尾随的『前』不在匹配里：" + str(dues)
    assert all(a["needs_confirmation"] for a in act), "待办同样是候选，不许直接下发"


def test_extract_candidates_merges_near_duplicate_entries():
    """同一件事被两个人各说一句（只差"全体党员"/"所有党员"），纪要里只该有一条。"""
    text = ("张三：请宣传委员下周三前把专题党课的课件发给全体党员。\n"
            "李四：这件事还是要请宣传委员下周三前把专题党课的课件发给所有党员。\n"
            "王五：另外请纪检委员本月底前完成整改台账报送。")
    _dec, act = minutes.extract_candidates(text)
    assert len(act) == 2, f"近重复应被合并成一条：{[a['text'] for a in act]}"
    assert not any("这件事还是要" in a["text"] for a in act), "被合并掉的只能是重复那条"
    assert any("纪检委员" in a["text"] or "整改台账" in a["text"] for a in act), \
        "另一件不同的待办不能被误合并掉"


def test_split_topics_cuts_at_spoken_markers_and_truncates_titles():
    """议题靠"第一项/接下来"这类口播标记切；标题太长就得截，否则目录挤爆。"""
    text = ("张三：第一项，学习中央纪委通报的三起违反中央八项规定精神典型案例，"
            "这个通报点名道姓，反映了对享乐主义奢靡之风露头就严处严办的坚定决心。\n"
            "李四：接下来研究发展党员的问题，张三同志预备期满，支部大会讨论其转正事宜。\n"
            "张三：这一项大家没有意见的话，就按程序报批。")
    topics = minutes.split_topics(minutes.split_turns(text))
    assert len(topics) == 2, f"两个标记切出两个议题：{[t['title'] for t in topics]}"
    assert topics[0]["title"].startswith("第一项")
    assert topics[1]["title"].startswith("接下来")
    for t in topics:
        assert len(t["title"]) <= 30, f"标题必须截到 30 字内：{len(t['title'])}"
        assert "…" not in t["title"], "议题标题用无省略号的截断，截多少字都行"
        assert t["turns"], "空议题不进目录"
    assert len(topics[0]["turns"]) == 1 and len(topics[1]["turns"]) == 2, \
        f"后续发言归到当前议题：{[len(t['turns']) for t in topics]}"
    one = minutes.split_topics([{"speaker": "张三", "text": "随便说点什么"}])
    assert len(one) == 1 and one[0]["title"] == "", "没有标记时整体当一个议题，不能凭空起标题"


def test_build_minutes_admits_when_it_has_nothing_to_write_from():
    """没转写也没人工决议时，只能给一副会议信息骨架：必须明说不能直接下发。"""
    m = minutes.build_minutes(_mt())
    assert m["decisions"] == [] and m["actions"] == [] and m["topics"] == []
    gap = " ".join(m["gaps"])
    assert "没有转写文本也没有人工填写的决议事项" in gap, f"要如实说明骨架状态：{m['gaps']}"
    assert "不能直接下发" in gap and "接口不提供转写文本" in gap, \
        f"要说清下一步（客户端导出或人工补录）：{gap}"


def test_build_minutes_gaps_when_no_action_has_an_owner():
    """待办认得出事项却认不出责任人时，等于没有闭环：这必须落进 gaps。

    刻意用不含"负责/牵头/落实/组织"这类词的措辞：_OWNER 的 (?:由|请|由?) 允许
    空匹配，凡是"…组织/…推进…"的短语都会被抠出一个假责任人（如"送上级党"），
    那种句子在本用例里会把前提直接打乱（假责任人这个源码问题见汇报）。
    """
    text = ("张三：上周查摆出来的问题要限期整改，月底前完成销号并报送上级党委。\n"
            "李四：干部轮岗的方案下周提交支部大会表决，会后一周内反馈结果。")
    m = minutes.build_minutes(_mt(), transcript=text, recorder="李四")
    assert m["actions"], f"样例话术必须命中待办关键词：{text}"
    assert not any(a["owner"] for a in m["actions"]), \
        f"前提：这些句子确实没有责任人可抠：{[a['owner'] for a in m['actions']]}"
    assert any("责任人" in g and "闭环" in g for g in m["gaps"]), \
        f"待办无责任人必须成一条 gap：{m['gaps']}"
    assert all(a["status"] == "待落实" for a in m["actions"]), "待办默认状态是待落实"
    assert all(a["needs_confirmation"] for a in m["actions"])


def test_build_minutes_records_missing_host_and_recorder():
    m = minutes.build_minutes({"subject": "支委会", "attendees": ["张三"], "source": "manual"})
    gap = " ".join(m["gaps"])
    assert "缺主持人" in gap and "缺记录人" in gap, f"主持人/记录人缺一都不能下发：{m['gaps']}"
    m2 = minutes.build_minutes(_mt(), recorder="李四")
    assert not any("缺主持人" in g or "缺记录人" in g for g in m2["gaps"]), \
        f"补齐后这两条 gap 要消失：{m2['gaps']}"


def _mt(**kw):
    base = {"subject": "2026年第四季度支委会", "date": "2026-10-12",
            "start": "2026-10-12 14:00", "end": "2026-10-12 15:00", "host": "张三",
            "attendees": ["张三", "李四"], "source": "manual"}
    base.update(kw)
    return base


def test_human_decisions_merge_with_candidates_without_the_warning_flag():
    """人工确认过的决议不该被标 ⚠；自动候选不能把人工条目顶掉，也不能重复列。"""
    text = ("张三：本次会议决定开展党纪学习教育专题读书班，下周三前完成方案起草。\n"
            "李四：同意，由组织委员负责登记学习时长。")
    human = [{"text": "党费收缴标准按上级文件执行"},
             {"text": "本次会议决定开展党纪学习教育专题读书班，下周三前完成方案起草"}]
    m = minutes.build_minutes(_mt(), transcript=text, recorder="李四", decisions=human)
    texts = [d["text"] for d in m["decisions"]]
    assert texts[0] == "党费收缴标准按上级文件执行", "人工条目排在前面，顺序就是人写的顺序"
    assert sum(1 for t in texts if "读书班" in t) == 1, \
        f"自动候选不能把人工已确认的那条重复列出来：{texts}"
    assert len(m["decisions"]) == 3, f"人工 2 条 + 另一条自动候选：{texts}"
    assert not any(d.get("needs_confirmation") for d in m["decisions"][:2]), \
        "人工给的决议不该带待确认标记"
    assert m["decisions"][2]["needs_confirmation"] and m["decisions"][2]["speaker"] == "李四", \
        f"自动补进来的候选仍要标待确认并留发言人：{m['decisions'][2]}"
    md = minutes.to_markdown(m)
    line = [x for x in md.split("\n") if "党费收缴标准" in x][0]
    assert "⚠" not in line and "待人工确认" not in line, f"人工条目不能带 ⚠：{line}"
    assert not any("均为关键词自动抽取" in g for g in m["gaps"]), \
        f"既然有人工决议，'全部候选'那条 gap 不该再出现：{m['gaps']}"


def test_date_falls_back_from_date_to_start_to_today():
    """日期回退链：人工 date → 接口 start 的日期部分 → 今天。写错顺序就把会记到错误日子。"""
    assert minutes.build_minutes(_mt())["date"] == "2026-10-12"
    assert minutes.build_minutes(_mt(date="", start="2026-09-30 09:00"))["date"] == "2026-09-30"
    assert minutes.build_minutes(_mt(date="", start=""))["date"] == today_cn(), \
        "两头都没有时只能用生成当天，且必须留 gap 提示核对"
    assert minutes.build_minutes(_mt(date="2026-01-01", start="2026-09-30 09:00"))["date"] \
        == "2026-01-01", "人工给定的 date 优先级最高"


def test_references_only_appear_when_the_user_asks_for_them(seeded):
    """item_ids/keywords 决定要不要附相关学习材料：不给就不引，免得凭空造引注。"""
    assert minutes.build_minutes(_mt())["references"] == []
    ids = [r["id"] for r in seeded]
    m = minutes.build_minutes(_mt(), item_ids=[ids[2]], keywords="党纪学习教育")
    refs = m["references"]
    assert refs and len(refs) <= 4, f"引用条数受 max_items 约束：{len(refs)}"
    assert "中国共产党历史" in refs[0], f"人工点名的 item_ids 必须排第一：{refs[0]}"
    assert all("http" in r for r in refs), f"引注要带可核验 URL：{refs}"
    assert any("党纪学习教育" in r for r in refs), f"keywords 检索到的条目也要进来：{refs}"


def test_markdown_marks_every_auto_candidate_as_pending_confirmation():
    """"不代写决议"的最后一道防线：渲染出来的候选必须带"待人工确认"字样。

    这条一旦掉，纪要看起来就像已经定过的决议，经办人可能直接下发。
    """
    m = minutes.build_minutes(_mt(), transcript=T_STAMPED, recorder="李四")
    assert m["decisions"], "样例必须真的抽出候选决议，否则这条用例是空的"
    md = minutes.to_markdown(m)
    assert "待人工确认" in md and "关键词自动抽取" in md, f"候选必须带醒目提示：md 里没有"
    assert any("提出：张三" in x for x in md.split("\n")), f"要能追回发言人：{md[:200]}"
    assert "（本次会议未记录决议事项）" not in md
    empty = minutes.to_markdown(minutes.build_minutes(_mt(), recorder="李四"))
    assert "（本次会议未记录决议事项）" in empty, "真的没有决议时得写明白，不留空白"
    assert "| — | 未识别到待办 | — | — | — |" in empty
    assert "待人工确认" not in empty


def test_docx_render_falls_back_to_markdown_when_python_docx_is_absent(monkeypatch, tmp_path):
    """没装 python-docx 时不能整个命令崩掉：退成 .md 并且说清退成了、为什么。"""
    from core import util as U
    out = tmp_path / "outputs"
    monkeypatch.setattr(U, "OUTPUT_DIR", out)
    monkeypatch.setitem(sys.modules, "docx", None)
    m = minutes.build_minutes(_mt(), transcript=T_STAMPED, recorder="李四")
    got = minutes.render(m, fmt="docx", name="pytest-minutes")
    assert got["engine"] == "markdown", f"缺库必须退回 markdown：{got}"
    path = Path(got["path"])
    assert path.is_file() and path.suffix == ".md" and path.parent == out, \
        f"落盘只能进给定输出目录：{path}"
    assert "python-docx" in got["note"], (
        f"退成了 md 却不说明原因，调用方只能以为功能坏了：{got}")
    text = path.read_text(encoding="utf-8")
    assert "会议纪要" in text and "待人工确认" in text
    assert got["gaps"] == m["gaps"], "gaps 要随渲染结果回传，别让调用方重新算"
