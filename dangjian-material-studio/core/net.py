# -*- coding: utf-8 -*-
"""抓取传输层：优先用 requests，缺失时退回 stdlib urllib，两条路径共用同一套
编码嗅探 / 封禁识别 / 限速退避逻辑。

设计要点全部来自实机探针结论：
- 党媒站的编码在同一个人民网家族内部都不统一（cpc 是 UTF-8，dangshi 是 GB2312），
  且响应头常常不带 charset，requests 会猜成 ISO-8859-1 直接乱码。必须以页面
  <meta charset> 为准，再回落配置值。
- 12371 站点会返回 200 + 3.4KB 的 error.html 拦截页。只看 status 判断
  成功是不够的，必须同时看字节数和 final_url，然后对同一 URL 退避重试。
- www.dangjian.cn 的 HTTPS 证书 hostname 不匹配，走 http:// 而不是关校验。
"""
import gzip
import json
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

from .util import load_config, truncate

try:
    import requests  # type: ignore
    HAS_REQUESTS = True
except ImportError:
    requests = None
    HAS_REQUESTS = False

DEFAULT_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
BASE_HEADERS = {
    "User-Agent": DEFAULT_UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
}

_META_CHARSET = re.compile(rb"""<meta[^>]+?charset=["']?\s*([\w\-]+)""", re.I)
_XML_DECL = re.compile(rb"""<\?xml[^>]+?encoding=["']?([\w\-]+)""", re.I)
_HDR_CHARSET = re.compile(r"charset\s*=\s*([\w\-]+)", re.I)

# 站方拦截页特征（实测）：这些串出现在正文里说明拿到的是错误页而不是文章
BLOCK_MARKERS = ("您访问的页面已过期", "页面已过期", "滑动验证", "人机验证",
                 "请输入验证码", "Forbidden", "Access Denied", "访问过于频繁")

_HOST_ALIASES = {"gb2312": "gbk", "gb_2312": "gbk", "gb-2312": "gbk", "ks_c_5601-1987": "cp949",
                 "x-utf-8": "utf-8", "utf8": "utf-8", "iso-8859-1": "utf-8"}


def _norm_charset(name):
    if not name:
        return ""
    name = name.strip().strip('"\'').lower().replace(" ", "")
    return _HOST_ALIASES.get(name, name)


class FetchError(Exception):
    """抓取失败（网络错误、被封禁、编码解不出）。带上可读原因。"""


class Response:
    __slots__ = ("url", "status", "headers", "raw", "encoding", "elapsed_ms")

    def __init__(self, url, status, headers, raw, encoding, elapsed_ms=0):
        self.url = url
        self.status = status
        self.headers = headers or {}
        self.raw = raw
        self.encoding = encoding
        self.elapsed_ms = elapsed_ms

    @property
    def bytes_len(self):
        return len(self.raw or b"")

    def text(self):
        raw = self.raw or b""     # 空响应体很常见（304、拦截页），不能在这里就抛 AttributeError
        for enc in [self.encoding, "utf-8", "gbk", "big5"]:
            enc = _norm_charset(enc)
            if not enc:
                continue
            try:
                return raw.decode(enc)
            except (UnicodeDecodeError, LookupError):
                continue
        return raw.decode("utf-8", errors="replace")

    def json(self):
        txt = self.text().strip()
        # 部分接口用 document.write / var x = {...} 包壳，抠出第一个平衡的 {...} 或 [...]
        if not txt.startswith(("{", "[")):
            m = re.search(r"[\[{].*[\]}]", txt, re.S)
            if not m:
                raise FetchError(f"响应不是 JSON（前 60 字：{txt[:60]!r}）")
            txt = m.group(0)
        try:
            return json.loads(txt)
        except json.JSONDecodeError as e:
            raise FetchError(f"JSON 解析失败：{e}") from e


class Fetcher:
    """按域名维护 session、限速、封禁退避。

    同一个 session 复用 cookie 是 12371 实测有效的降封手段（探针里 warm session
    + 正确 Referer 做到 10/10 成功，而裸 session 连打全被弹 error.html）。
    """

    def __init__(self, config=None, timeout=20, verbose=False, force_transport=None):
        cfg = config or load_config()
        self.cfg = cfg
        self.sites = cfg.get("sites", {})
        self.timeout = timeout
        self.verbose = verbose
        self._pace = {}
        self._sessions = {}
        self.transport = force_transport or ("requests" if HAS_REQUESTS else "urllib")
        if self.transport == "requests" and not HAS_REQUESTS:
            self.transport = "urllib"

    # ---------------- 日志 ----------------
    def _log(self, msg):
        if self.verbose:
            print(f"[net] {msg}", file=sys.stderr)

    # ---------------- 站点档案 ----------------
    def site_for_url(self, url):
        """按域名找站点档案。取"最长的那个匹配"，不能取第一个。

        站点档案的 host 都带 www.，而文章页/检索页常落在别的子域上
        （search.12371.cn、app.xuexi.cn）。只比 host==www.x 或末缀，
        这些页面就会拿到空档案 —— 12371 的 block_detect 一丢，
        200+error.html 的拦截页会被当成正常文章入库。
        ccidi.gov.cn 同时是 gov.cn 的子域，取最长匹配才认得出它的档案。
        """
        host = self._host_key(urllib.parse.urlparse(url).hostname or "")
        if not host:
            return "", {}
        best_sid, best_len = "", 0
        for sid, site in self.sites.items():
            sh = self._host_key((site.get("host") or "").lower())
            if not sh:
                continue
            if (host == sh or host.endswith("." + sh)) and len(sh) > best_len:
                best_sid, best_len = sid, len(sh)
        if not best_sid:
            return "", {}
        return best_sid, self.sites[best_sid]

    @staticmethod
    def _host_key(host):
        """比域名时忽略 www. 前缀：档案里写 www.12371.cn，页面可能在 search.12371.cn。"""
        host = (host or "").lower()
        return host[4:] if host.startswith("www.") else host

    @staticmethod
    def _scheme_fix(url, site):
        """dangjian.cn 强制降级到 http（HTTPS 证书 hostname 不匹配）。"""
        if site.get("force_scheme") == "http" and url.startswith("https://"):
            return "http://" + url[len("https://"):]
        return url

    def _encoding_hint(self, url, site):
        return _norm_charset(site.get("encoding") or "utf-8")

    # ---------------- 封禁识别 ----------------
    def _blocked(self, resp, site):
        rule = site.get("block_detect") or {}
        final = (resp.url or "").lower()
        for suffix in rule.get("redirect_bad_suffixes", ["/error.html", "/notfound.html"]):
            if final.endswith(suffix):
                return f"被重定向到拦截页 {suffix}"
        if resp.status in (403, 429, 503):
            return f"HTTP {resp.status}"
        if resp.status == 404:
            return "HTTP 404（页面已过期或不存在）"
        preview = resp.text()[:1200]
        for marker in BLOCK_MARKERS:
            if marker in preview:
                return f"命中拦截特征 {marker!r}"
        min_bytes = rule.get("min_bytes_valid")
        if min_bytes and resp.bytes_len < min_bytes:
            return f"响应仅 {resp.bytes_len}B < 正常页 {min_bytes}B，判定为拦截"
        return ""

    # ---------------- pacing ----------------
    def _wait(self, url, site):
        host = urllib.parse.urlparse(url).hostname or ""
        pace = float(site.get("pace_seconds") or 0.3)
        last = self._pace.get(host, 0.0)
        delta = time.time() - last
        if delta < pace:
            time.sleep(pace - delta)
        self._pace[host] = time.time()

    # ---------------- 主入口 ----------------
    def get(self, url, referer=None, site=None, timeout=None, retries=None, headers=None):
        site = site if isinstance(site, dict) else {}
        url = self._scheme_fix(url, site)
        tries = 1 + (retries if retries is not None else (2 if site.get("block_detect") else 1))
        backoff = 3.0
        last_reason = ""
        for attempt in range(tries):
            self._wait(url, site)
            try:
                resp = self._raw_get(url, referer, site, timeout, headers)
            except FetchError as e:
                last_reason = str(e)
                self._log(f"{url} transport error ({attempt + 1}/{tries}): {e}")
                if attempt < tries - 1:
                    time.sleep(min(backoff, 30))
                    backoff *= 2
                continue
            reason = self._blocked(resp, site)
            if not reason:
                return resp
            last_reason = reason
            self._log(f"{url} blocked ({attempt + 1}/{tries}): {reason}")
            if attempt < tries - 1:
                time.sleep(min(backoff, 30))
                backoff *= 2
        raise FetchError(f"抓取失败 {url}：{last_reason}")

    def post_json(self, url, payload, referer=None, site=None, timeout=None, headers=None):
        site = site if isinstance(site, dict) else {}
        url = self._scheme_fix(url, site)
        self._wait(url, site)
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        hdr = dict(BASE_HEADERS)
        hdr["Content-Type"] = "application/json;charset=UTF-8"
        if referer:
            hdr["Referer"] = referer
        if headers:
            hdr.update(headers)
        if self.transport == "requests":
            try:
                resp = requests.post(url, data=body, headers=hdr, timeout=timeout or self.timeout)
            except requests.RequestException as e:
                raise FetchError(f"{type(e).__name__}: {truncate(str(e), 120)}")
            return self._wrap_requests(resp, url, site, timeout)
        return self._urllib_call(url, body, hdr, site, timeout)

    # ---------------- 传输实现 ----------------
    def _session(self, host):
        sess = self._sessions.get(host)
        if sess is None:
            if self.transport == "requests":
                sess = requests.Session()
                sess.headers.update(BASE_HEADERS)
            else:
                ctx = ssl.create_default_context()
                ctx.check_hostname = False   # 仅用于 dangjian.cn，且已降级 http
                ctx.verify_mode = ssl.CERT_NONE
                # 用默认重定向处理器：geturl() 会给出最终地址，_blocked 靠它识别 error.html 跳转
                opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx))
                opener.addheaders = [(k, v) for k, v in BASE_HEADERS.items()]
                sess = opener
            self._sessions[host] = sess
        return sess

    def _raw_get(self, url, referer, site, timeout, extra):
        if self.transport == "requests":
            sess = self._session(urllib.parse.urlparse(url).hostname or "")
            hdr = {"Referer": referer} if referer else {}
            if extra:
                hdr.update(extra)
            # requests 抛的是 ConnectionError/Timeout，不是 FetchError，
            # get() 的 except FetchError 接不住 —— 结果最常见的失败（超时、DNS、
            # 连接被重置）一次都不重试，直接冒到采集层变成整批失败。
            # urllib 那条路是转成 FetchError 的，两条传输必须同一套语义。
            try:
                r = sess.get(url, headers=hdr, timeout=timeout or self.timeout, allow_redirects=True)
            except requests.RequestException as e:
                raise FetchError(f"{type(e).__name__}: {truncate(str(e), 120)}")
            return self._wrap_requests(r, url, site, timeout)
        hdr = dict(BASE_HEADERS)
        if referer:
            hdr["Referer"] = referer
        if extra:
            hdr.update(extra)
        return self._urllib_call(url, None, hdr, site, timeout)

    def _wrap_requests(self, r, url, site, timeout):
        enc = _norm_charset(site.get("encoding") or "utf-8")
        # 头一律转成小写，跟 urllib 那条路对齐：requests 会把服务器原样的
        # "Content-Type" 带过来，而下游（download_bytes）按小写查，
        # 查不到就当成 octet-stream，图片说明里只剩一句"不是图片(application/octet-stream)"。
        headers = {k.lower(): v for k, v in (dict(r.headers) if r.headers else {}).items()}
        return Response(r.url, r.status_code, headers, r.content, enc)

    def _urllib_call(self, url, data, hdr, site, timeout):
        req = urllib.request.Request(url, data=data, headers=hdr, method="POST" if data else "GET")
        opener = self._session(urllib.parse.urlparse(url).hostname or "")
        try:
            with opener.open(req, timeout=timeout or self.timeout) as resp:
                raw = _decompress(resp.read(), resp.headers.get("Content-Encoding", ""))
                final = resp.geturl()
                status = resp.status
                headers = {k.lower(): v for k, v in resp.headers.items()}
        except urllib.error.HTTPError as e:
            raw = _decompress(e.read() or b"", e.headers.get("Content-Encoding", ""))
            final, status, headers = e.geturl(), e.code, {k.lower(): v for k, v in (e.headers or {}).items()}
        except (urllib.error.URLError, socket.timeout, ssl.SSLError, OSError) as e:
            raise FetchError(f"{type(e).__name__}: {e}")
        enc = _norm_charset(site.get("encoding") or "utf-8")
        return Response(final, status, headers, raw, enc)

    # ---------------- 解码（编码嗅探主路径） ----------------
    def fetch_html(self, url, referer=None, site_id="", timeout=None):
        site = self.sites.get(site_id, {})
        resp = self.get(url, referer=referer or _origin(url), site=site, timeout=timeout)
        resp.encoding = sniff_encoding(resp, site) or resp.encoding
        return resp


def sniff_encoding(resp, site=None):
    """优先级：页面 <meta charset> > 响应头 charset > 配置 encoding。"""
    site = site or {}
    head = (resp.raw or b"")[:2000]
    m = _META_CHARSET.search(head) or _XML_DECL.search(head)
    if m:
        got = _norm_charset(m.group(1).decode("ascii", "ignore"))
        if got:
            return got
    ct = (resp.headers.get("content-type") or resp.headers.get("Content-Type") or "")
    m = _HDR_CHARSET.search(ct)
    if m:
        got = _norm_charset(m.group(1))
        if got:
            return got
    return _norm_charset(site.get("encoding") or "utf-8")


def _decompress(data, encoding):
    encoding = (encoding or "").lower()
    try:
        if "gzip" in encoding:
            return gzip.decompress(data)
        if "deflate" in encoding:
            return zlib.decompress(data)
    except (OSError, zlib.error, EOFError):
        # EOFError 是"gzip 魔数对但被截断"——连接被中途掐断时最常见。
        # 不接住它就一路冒出 get()，采集层拿到的不是 FetchError 而是裸异常。
        return data
    return data


def _origin(url):
    p = urllib.parse.urlparse(url)
    return f"{p.scheme}://{p.netloc}/" if p.netloc else ""


def build_params(template, values):
    """把 sites.json 里的参数模板填成真实 query 字典，丢弃未填充的占位。"""
    out = {}
    for key, val in (template or {}).items():
        if isinstance(val, str) and "{" in val:
            filled = val
            for vk, vv in values.items():
                filled = filled.replace("{" + vk + "}", str(vv))
            if "{" in filled:
                continue  # 没给值的可选参数直接不传
            out[key] = filled
        else:
            out[key] = val
    return out


def build_json(template, values):
    return build_params(template, values)


def to_query(params):
    return urllib.parse.urlencode(params, encoding="utf-8")


def download_bytes(fetcher, url, referer="", max_bytes=6 * 1024 * 1024, site=None):
    """抓图片等二进制，限制大小，返回 (bytes, content_type)。"""
    resp = fetcher.get(url, referer=referer, site=site or {}, retries=0)
    if resp.bytes_len > max_bytes:
        raise FetchError(f"文件过大 {resp.bytes_len}B")
    return resp.raw, (resp.headers.get("content-type") or "application/octet-stream")


def is_reachable(url, timeout=8):
    """只做可达性判断，用于校验视频链接是否还活着。不抛异常。"""
    try:
        f = Fetcher(timeout=timeout)
        f.get(url, retries=0, site={})
        return True
    except Exception:
        return False
