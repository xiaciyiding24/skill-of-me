"""HTTP 客户端：UA 池、按域配速、重试退避、错误分类、流式限大小下载、robots 校验。

兼容性说明：
- ``HttpClient.get(url)`` 与 ``FetchResult.text/.content/.status`` 保持 v1.4 行为；
- 会话替身（FakeSession）只需实现 ``get(url, **kw)``，缺少 headers/close/iter_content
  等方法时均有降级处理；
- ``respect_robots`` 默认 False（程序化调用与单测不额外请求 robots.txt），
  CLI 采集默认开启（``--no-robots`` 可关闭）。
"""
from __future__ import annotations

import re
import threading
import time
import urllib.robotparser
from dataclasses import dataclass, field
from urllib.parse import urlsplit, unquote

import requests

UA_POOL = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36 Edg/125.0.0.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:127.0) Gecko/20100101 Firefox/127.0",
]

# 错误分类口径
ERR_TIMEOUT = "timeout"
ERR_CONNECTION = "connection"
ERR_HTTP_4XX = "http_4xx"
ERR_HTTP_5XX = "http_5xx"
ERR_BLOCKED = "blocked"      # 401/403/418/461 或 robots 禁止
ERR_AUTH = "auth_required"   # 需要登录态/Cookie（业务码或页面识别）
ERR_SSL = "ssl"              # 证书校验失败
ERR_TOO_LARGE = "too_large"  # 超过单文件大小上限
ERR_REDIRECT = "redirect"    # 重定向次数过多
ERR_PARSE = "parse"

_META_CHARSET_RE = re.compile(rb'<meta[^>]+charset\s*=\s*["\']?\s*([A-Za-z0-9_\-]+)', re.I)
_BAD_CHARSETS_FOR_ASIAN = {"iso-8859-1", "latin-1", "latin1", "windows-1252", "cp1252", "ascii"}


class FetchError(Exception):
    def __init__(self, kind: str, message: str, status: int = 0):
        super().__init__(message)
        self.kind = kind
        self.status = status


@dataclass
class FetchResult:
    url: str
    status: int
    content: bytes
    text: str
    elapsed: float = 0.0
    final_url: str = ""
    headers: dict = field(default_factory=dict)
    content_type: str = ""
    filename: str = ""


def classify_http_error(status: int) -> str:
    if status in (401, 403, 418, 461):
        return ERR_BLOCKED
    if 400 <= status < 500:
        return ERR_HTTP_4XX
    return ERR_HTTP_5XX


def _header(headers, name: str) -> str:
    if not headers:
        return ""
    try:
        v = headers.get(name)
        if v is not None:
            return str(v)
    except AttributeError:
        return ""
    low = name.lower()
    for k, v in (headers.items() if hasattr(headers, "items") else []):
        if str(k).lower() == low:
            return str(v)
    return ""


def decode_text(content: bytes, headers=None, apparent_encoding: str = "") -> str:
    """按 Content-Type charset -> meta charset -> apparent -> utf-8 -> gb18030 顺序解码。"""
    if not content:
        return ""
    candidates = []
    ctype = _header(headers, "Content-Type")
    m = re.search(r"charset\s*=\s*['\"]?([A-Za-z0-9_\-]+)", ctype, re.I)
    if m:
        candidates.append(m.group(1).strip())
    mm = _META_CHARSET_RE.search(content[:8192])
    if mm:
        candidates.append(mm.group(1).decode("ascii", "ignore").strip())
    if apparent_encoding and apparent_encoding.lower() not in _BAD_CHARSETS_FOR_ASIAN:
        candidates.append(apparent_encoding)
    candidates.extend(["utf-8", "gb18030"])

    seen = set()
    for enc in candidates:
        key = (enc or "").lower().strip()
        if not key or key in seen:
            continue
        seen.add(key)
        try:
            return content.decode(enc)
        except (LookupError, UnicodeDecodeError, ValueError):
            continue
    return content.decode("utf-8", errors="replace")


def filename_from_headers(headers) -> str:
    cd = _header(headers, "Content-Disposition")
    if not cd:
        return ""
    m = re.search(r"filename\*\s*=\s*UTF-8''([^;]+)", cd, re.I)
    if m:
        return unquote(m.group(1).strip().strip('"'))
    m = re.search(r'filename\s*=\s*"?([^";]+)"?', cd, re.I)
    if m:
        raw = m.group(1).strip()
        try:
            return raw.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return unquote(raw)
    return ""


class HttpClient:
    """带 UA 轮换、按域配速与有限重试的 requests 封装。

    sleeper 可注入（测试用 time.sleep 替身），retries=0 表示不重试。
    新增可选参数：verify_ssl / proxy / extra_headers / cookies / respect_robots。
    """

    RETRYABLE = {ERR_TIMEOUT, ERR_CONNECTION, ERR_HTTP_5XX, ERR_BLOCKED}

    def __init__(self, session=None, min_interval: float = 2.0, retries: int = 2,
                 timeout: float = 15.0, ua_pool=None, sleeper=time.sleep,
                 backoff: float = 1.5, verify_ssl: bool = True, proxy: str = "",
                 extra_headers: dict = None, cookies: dict = None,
                 respect_robots: bool = False):
        self.session = session or requests.Session()
        self.min_interval = max(0.0, float(min_interval))
        self.retries = max(0, int(retries))
        self.timeout = float(timeout)
        self.ua_pool = list(ua_pool or UA_POOL)
        self.sleep = sleeper
        self.backoff = float(backoff)
        self.verify_ssl = bool(verify_ssl)
        self.respect_robots = bool(respect_robots)
        self.extra_headers = dict(extra_headers or {})
        self._last_hit: dict = {}
        self._ua_idx = 0
        # 来源并行采集时，HttpClient 被多线程共享；按域加锁保证
        # 同一域的配速在并发下依然生效，不同域互不阻塞。
        self._host_locks: dict = {}
        self._host_locks_guard = threading.Lock()
        self._ua_lock = threading.Lock()
        self._robots_lock = threading.Lock()
        self._robots_cache: dict = {}

        if not self.verify_ssl:
            try:
                import urllib3
                urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
            except Exception:  # noqa: BLE001 - 警告抑制失败不影响请求
                pass
        if proxy:
            try:
                proxies = getattr(self.session, "proxies", None)
                if isinstance(proxies, dict):
                    proxies.update({"http": proxy, "https": proxy})
                else:
                    self.session.proxies = {"http": proxy, "https": proxy}
            except Exception:  # noqa: BLE001
                pass
        if cookies and hasattr(self.session, "cookies") and hasattr(self.session.cookies, "update"):
            self.session.cookies.update(cookies)
        if extra_headers and hasattr(self.session, "headers"):
            try:
                self.session.headers.update(extra_headers)
            except AttributeError:
                pass

    def _host_lock(self, host: str) -> threading.Lock:
        with self._host_locks_guard:
            lock = self._host_locks.get(host)
            if lock is None:
                lock = threading.Lock()
                self._host_locks[host] = lock
            return lock

    def _next_ua(self) -> str:
        with self._ua_lock:
            ua = self.ua_pool[self._ua_idx % len(self.ua_pool)]
            self._ua_idx += 1
        return ua

    def _pace(self, host: str):
        with self._host_lock(host):
            last = self._last_hit.get(host)
            if last is not None:
                wait = self.min_interval - (time.monotonic() - last)
                if wait > 0:
                    self.sleep(wait)
            self._last_hit[host] = time.monotonic()

    # ---------------- robots ----------------
    def _robots_allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        parts = urlsplit(url)
        origin = f"{parts.scheme or 'https'}://{parts.netloc}"
        with self._robots_lock:
            if origin in self._robots_cache:
                rp = self._robots_cache[origin]
                return True if rp is None else rp.can_fetch(self.ua_pool[0], url)
            robots_url = origin + "/robots.txt"
            rp = None
            try:
                r = self.session.get(robots_url,
                                     headers={"User-Agent": self._next_ua()},
                                     timeout=min(self.timeout, 6.0),
                                     verify=self.verify_ssl)
                if getattr(r, "status_code", 0) == 200:
                    parser = urllib.robotparser.RobotFileParser()
                    parser.parse((getattr(r, "text", "") or "").splitlines())
                    rp = parser
            except Exception:  # noqa: BLE001 - robots 获取失败按不限制处理（保守可用）
                rp = None
            self._robots_cache[origin] = rp
            return True if rp is None else rp.can_fetch(self.ua_pool[0], url)

    # ---------------- 请求与下载 ----------------
    def get(self, url: str, headers: dict = None, timeout: float = None,
            params: dict = None) -> FetchResult:
        """获取页面/文本（非流式），返回解码后的 text 与原始 content。"""
        return self._request(url, headers=headers, timeout=timeout, params=params,
                             stream=False, max_bytes=None)

    def post(self, url: str, json_body=None, data=None, headers: dict = None,
             timeout: float = None) -> FetchResult:
        """POST 请求（供 JSON API 收集器等使用，同样受按域配速/重试/robots 约束）。"""
        return self._request(url, headers=headers, timeout=timeout, params=None,
                             stream=False, max_bytes=None, method="POST",
                             json_body=json_body, data=data)

    def download(self, url: str, max_bytes: int = 50 * 1024 * 1024,
                 headers: dict = None, timeout: float = None) -> FetchResult:
        """流式下载二进制文件（受 max_bytes 硬上限保护，超限抛 FetchError('too_large')）。

        内存保护：先校验 Content-Length，再按块累计读取，超限立即停止并关闭响应。
        """
        return self._request(url, headers=headers, timeout=timeout, params=None,
                             stream=True, max_bytes=max_bytes)

    def _request(self, url: str, headers: dict, timeout: float, params: dict,
                 stream: bool, max_bytes: int | None, method: str = "GET",
                 json_body=None, data=None) -> FetchResult:
        host = urlsplit(url).netloc
        eff_timeout = self.timeout if timeout is None else timeout
        base_headers = {
            "User-Agent": None,  # 每次尝试轮换
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        base_headers.update(self.extra_headers)
        if headers:
            base_headers.update(headers)

        last_err: FetchError | None = None
        for attempt in range(self.retries + 1):
            if not self._robots_allowed(url):
                raise FetchError(ERR_BLOCKED, f"robots.txt 不允许抓取该路径: {url}")
            self._pace(host)
            t0 = time.monotonic()
            req_headers = dict(base_headers)
            req_headers["User-Agent"] = self._next_ua()
            resp = None
            try:
                sender = getattr(self.session, method.lower(), self.session.get)
                kw = dict(headers=req_headers, timeout=eff_timeout,
                          verify=self.verify_ssl, stream=stream, params=params)
                if method == "POST":
                    if json_body is not None:
                        kw["json"] = json_body
                    if data is not None:
                        kw["data"] = data
                resp = sender(url, **kw)
            except requests.exceptions.SSLError as e:
                last_err = FetchError(ERR_SSL, f"SSL 证书校验失败（可用 verify_ssl=False 排查）: {e}"[:240])
            except requests.exceptions.Timeout as e:
                last_err = FetchError(ERR_TIMEOUT, str(e) or "请求超时")
            except requests.exceptions.TooManyRedirects as e:
                raise FetchError(ERR_REDIRECT, f"重定向次数过多: {e}"[:240]) from e
            except requests.exceptions.ConnectionError as e:
                last_err = FetchError(ERR_CONNECTION, str(e))
            except requests.RequestException as e:
                raise FetchError(ERR_CONNECTION, str(e)) from e
            else:
                status = getattr(resp, "status_code", getattr(resp, "status", 200))
                rheaders = getattr(resp, "headers", {}) or {}
                if 200 <= status < 300:
                    ctype = _header(rheaders, "Content-Type")
                    try:
                        content = self._read_body(resp, max_bytes)
                    except FetchError as fe:
                        self._close_resp(resp)
                        raise
                    except requests.RequestException as e:
                        last_err = FetchError(ERR_CONNECTION, f"读取响应体中断: {e}"[:240])
                    else:
                        self._close_resp(resp)
                        is_textual = (not ctype or ctype.lower().startswith(("text/", "application/json",
                                                                          "application/xml", "application/javascript"))
                                      or "xml" in ctype.lower() or "json" in ctype.lower()
                                      or max_bytes is None)
                        if max_bytes is None:
                            is_textual = True
                        apparent = getattr(resp, "apparent_encoding", "") or ""
                        text = decode_text(content, rheaders, apparent) if is_textual else ""
                        fname = filename_from_headers(rheaders)
                        if not fname:
                            fname = unquote(urlsplit(getattr(resp, "url", "") or url).path.rsplit("/", 1)[-1])
                        return FetchResult(
                            url=url, status=status, content=content, text=text,
                            elapsed=time.monotonic() - t0,
                            final_url=getattr(resp, "url", "") or url,
                            headers=dict(rheaders.items()) if hasattr(rheaders, "items") else {},
                            content_type=ctype, filename=fname,
                        )
                else:
                    kind = classify_http_error(status)
                    msg = f"HTTP {status}"
                    if status == 429:
                        ra = _header(rheaders, "Retry-After")
                        msg = f"HTTP 429 触发限流（Retry-After={ra or '未提供'}）"
                        last_err = FetchError(kind, msg, status)
                        # 429 限流按可重试处理，但不改变 classify_http_error 的公开口径
                        if attempt < self.retries:
                            wait = self.backoff * (attempt + 1)
                            try:
                                wait = max(wait, min(float(ra), 60.0))
                            except (TypeError, ValueError):
                                pass
                            self.sleep(wait)
                            self._close_resp(resp)
                            continue
                    last_err = FetchError(kind, msg, status)

            self._close_resp(resp)
            if last_err is None:
                break
            if last_err.kind not in self.RETRYABLE or attempt >= self.retries:
                break
            self.sleep(self.backoff * (attempt + 1))
        raise last_err

    @staticmethod
    def _read_body(resp, max_bytes: int | None) -> bytes:
        if max_bytes is not None:
            headers = getattr(resp, "headers", {}) or {}
            cl = _header(headers, "Content-Length")
            if cl:
                try:
                    if int(cl) > max_bytes:
                        raise FetchError(
                            ERR_TOO_LARGE,
                            f"文件大小 {int(cl) / 1048576:.1f}MB 超过上限 {max_bytes / 1048576:.1f}MB")
                except ValueError:
                    pass
        if streamable(resp):
            buf = bytearray()
            for chunk in resp.iter_content(chunk_size=65536):
                if not chunk:
                    continue
                buf.extend(chunk)
                if max_bytes is not None and len(buf) > max_bytes:
                    raise FetchError(
                        ERR_TOO_LARGE,
                        f"文件超过大小上限 {max_bytes / 1048576:.1f}MB，已中止下载")
            return bytes(buf)
        data = bytes(resp.content or b"")
        if max_bytes is not None and len(data) > max_bytes:
            raise FetchError(ERR_TOO_LARGE, f"文件超过大小上限 {max_bytes / 1048576:.1f}MB")
        return data

    @staticmethod
    def _close_resp(resp):
        close = getattr(resp, "close", None)
        if callable(close):
            try:
                close()
            except Exception:  # noqa: BLE001
                pass


def streamable(resp) -> bool:
    return callable(getattr(resp, "iter_content", None))
