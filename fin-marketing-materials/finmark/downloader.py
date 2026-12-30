"""统一资产下载与详情页富化：把“只抓到链接”的素材升级为“元数据 + 本地文件”。

统一流程：
  1. 本地导入文件复制（受单文件大小上限约束）
  2. 收集器预提取资产下载（封面/正文图/正文文本/视频附件，带平台 Referer）
  3. 详情页回抓与正文提取（HTML / 纯文本 txt / 正文图片 / PDF 附件）
  4. 资产清单写入 m.extra["assets"] 与 m.local_files，落盘由 storage 完成

设计约束：
- 不绕过登录墙/验证码：遇到 HTML 伪装图片、403/418/风控页面时如实记入 error；
- 单素材下载异常不外抛，逐文件隔离并汇总 download_status（ok/partial/failed/skipped）；
- 二进制文件数受 max_files_per_item 约束（正文 txt 与 HTML 不占二进制额度），
  单文件大小受 max_file_mb 约束，图片数量额外受 max_images_per_item 约束。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit, unquote

from .collectors_base import headers_for, is_direct_asset_url
from .extract import extract_page_detail
from .http import FetchError, ERR_TOO_LARGE, ERR_PARSE, ERR_BLOCKED

DEFAULT_DOWNLOAD_KINDS = ("html", "text", "image", "document")
ALL_DOWNLOAD_KINDS = ("html", "text", "image", "document", "video", "audio")

_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
_DOC_EXTS = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".zip"}
_VIDEO_EXTS = {".mp4", ".mov", ".m3u8", ".webm"}
_AUDIO_EXTS = {".mp3", ".m4a", ".wav", ".ogg"}

_PLATFORM_REFERERS = (
    ("mmbiz.qpic.cn", "https://mp.weixin.qq.com/"),
    ("qpic.cn", "https://mp.weixin.qq.com/"),
    ("weixin.qq.com", "https://mp.weixin.qq.com/"),
    ("hdslb.com", "https://www.bilibili.com/"),
    ("bilibili.com", "https://www.bilibili.com/"),
    ("sinaimg.cn", "https://weibo.com/"),
    ("weibo.com", "https://weibo.com/"),
    ("imeda.com", "https://xueqiu.com/"),
    ("xueqiu.com", "https://xueqiu.com/"),
    ("douyinpic.com", "https://www.douyin.com/"),
    ("douyinvod.com", "https://www.douyin.com/"),
)


@dataclass
class DownloadPolicy:
    enabled: bool = True
    kinds: tuple = DEFAULT_DOWNLOAD_KINDS
    max_file_mb: float = 50.0
    max_files_per_item: int = 8
    max_images_per_item: int = 6
    fetch_detail: bool = True
    headers: dict = field(default_factory=dict)

    @property
    def max_bytes(self) -> int:
        return max(1, int(float(self.max_file_mb) * 1024 * 1024))


def kind_of_ext(ext: str) -> str:
    e = (ext or "").lower()
    if e in (".html", ".htm"):
        return "html"
    if e in (".txt", ".md"):
        return "text"
    if e in _IMAGE_EXTS:
        return "image"
    if e in _DOC_EXTS:
        return "document"
    if e in _VIDEO_EXTS:
        return "video"
    if e in _AUDIO_EXTS:
        return "audio"
    return "other"


def kind_of_url(url: str, default: str = "") -> str:
    path = urlsplit(url or "").path
    return kind_of_ext(Path(path).suffix) or default


def kind_of_mime(mime: str) -> str:
    m = (mime or "").split(";")[0].strip().lower()
    if m.startswith("text/html"):
        return "html"
    if m.startswith("image/"):
        return "image"
    if m.startswith("video/"):
        return "video"
    if m.startswith("audio/"):
        return "audio"
    if m in ("application/pdf", "application/msword", "application/zip") or "officedocument" in m:
        return "document"
    if m.startswith("text/"):
        return "text"
    return ""


def referer_for(url: str) -> str:
    u = (url or "").lower()
    for needle, ref in _PLATFORM_REFERERS:
        if needle in u:
            return ref
    parts = urlsplit(url or "")
    if parts.scheme in ("http", "https") and parts.netloc:
        return f"{parts.scheme}://{parts.netloc}/"
    return ""


class AssetDownloader:
    """统一资产下载器（在 Pipeline 主线程调用，保证 SQLite 写入线程安全）。"""

    def __init__(self, http, storage, policy: DownloadPolicy | None = None):
        self.http = http
        self.storage = storage
        self.policy = policy or DownloadPolicy()

    def process(self, m, channel_source=None) -> object:
        """对单条 Material 执行下载与富化，返回更新后的 Material。"""
        if not self.policy.enabled:
            m.download_status = "skipped"
            return m

        seen_urls: set = set()
        stats = {"bin_saved": 0, "img_saved": 0}

        # 1) 本地文件导入（start_urls 本地路径或 CSV 的 file/image 字段）
        for local_path in list(m.extra.get("local_inputs") or []):
            self._copy_local(m, local_path, stats)

        # 收集器已抓取的原始 HTML（如公众号文章）：直接落盘，不再二次请求
        raw_html = getattr(m, "_raw_html", None)
        if raw_html and "html" in self.policy.kinds:
            self.storage.save_asset(m, raw_html, ext=".html", kind="html",
                                    source_url=m.url or "", mime="text/html; charset=utf-8",
                                    name_hint="page.html")

        # 2) 收集器预提取的正文与媒体地址
        text = (m.extra.get("content_text") or "").strip()
        if text:
            m.content_text = text[:4000]
            if not m.summary:
                m.summary = text[:200]
            if "text" in self.policy.kinds:
                self.storage.save_asset(m, text.encode("utf-8"), ext=".txt",
                                        kind="text", source_url=m.url or "inline:text",
                                        mime="text/plain", name_hint="body.txt")

        cover = m.extra.get("cover") or ""
        if cover and "image" in self.policy.kinds:
            self._download_binary(m, cover, "image", stats, seen_urls,
                                  channel_source, name_hint="cover.jpg")

        for u in list(m.extra.get("images") or []):
            if stats["img_saved"] >= self.policy.max_images_per_item:
                break
            if "image" not in self.policy.kinds:
                break
            self._download_binary(m, u, "image", stats, seen_urls, channel_source)

        if stats["bin_saved"] < self.policy.max_files_per_item:
            for u in list(m.extra.get("attachments") or []):
                if stats["bin_saved"] >= self.policy.max_files_per_item:
                    break
                k = kind_of_url(u, "document")
                if k in self.policy.kinds:
                    self._download_binary(m, u, k, stats, seen_urls, channel_source)
        if "video" in self.policy.kinds or "audio" in self.policy.kinds:
            for key, kind in (("video_urls", "video"), ("audio_urls", "audio")):
                if kind not in self.policy.kinds:
                    continue
                for u in list(m.extra.get(key) or []):
                    if stats["bin_saved"] >= self.policy.max_files_per_item:
                        break
                    self._download_binary(m, u, kind, stats, seen_urls, channel_source)

        # 3) m.url 本身是直接文件（PDF/海报/视频直链/音频）
        is_http_url = (m.url or "").startswith(("http://", "https://"))
        if is_http_url and is_direct_asset_url(m.url):
            k = kind_of_url(m.url)
            if k in self.policy.kinds:
                self._download_binary(m, m.url, k, stats, seen_urls, channel_source)

        # 4) 详情页回抓与富化（非直接二进制地址）
        skip_detail = (m.extra.get("skip_detail_fetch") or not self.policy.fetch_detail
                       or not is_http_url or is_direct_asset_url(m.url))
        if not skip_detail and not m.extra.get("detail_fetched"):
            self._fetch_detail_page(m, stats, seen_urls, channel_source)
            m.extra["detail_fetched"] = True
        elif not is_http_url and m.url.startswith("file://") and not m.extra.get("local_inputs"):
            from urllib.parse import urlsplit
            from urllib.request import url2pathname
            self._copy_local(m, url2pathname(urlsplit(m.url).path), stats)

        self._finalize_status_and_form(m, stats)
        # 收尾状态（download_status 汇总与扩展名修正 form）落库，保证立即查询一致
        if hasattr(self.storage, "update"):
            self.storage.update(m)
        return m

    # ---------------- 内部步骤 ----------------
    def _headers_for_url(self, url: str, channel_source=None) -> dict:
        ch_headers = headers_for(channel_source)
        merged = dict(self.policy.headers or {})
        merged.update(ch_headers)
        # 用户显式配置的 Referer 最优先，其次渠道配置，再次平台默认防盗链 Referer
        ref = (ch_headers.get("Referer") or merged.get("Referer") or referer_for(url))
        if ref:
            merged["Referer"] = ref
        return merged

    def _download_binary(self, m, url: str, expected_kind: str, stats: dict,
                         seen_urls: set, channel_source=None,
                         name_hint: str = "") -> bool:
        if not url or not url.startswith(("http://", "https://")) or url in seen_urls:
            return False
        if expected_kind not in self.policy.kinds:
            return False
        # 资产级断点续传：同 URL 已下载且文件仍在磁盘上则直接复用，不重复下载
        for prev in (m.extra.get("assets") or []):
            if (prev.get("url") == url and prev.get("status") == "ok" and prev.get("local_path")):
                from pathlib import Path as _P
                lp = prev["local_path"]
                if (_P(self.storage.root) / lp).is_file():
                    if lp not in m.local_files:
                        m.local_files.append(lp)
                    if expected_kind == "image":
                        stats["img_saved"] += 1
                    if expected_kind in ("image", "document", "video", "audio"):
                        stats["bin_saved"] += 1
                    return True

        if expected_kind in ("image", "document", "video", "audio"):
            if stats["bin_saved"] >= self.policy.max_files_per_item:
                return False
            if expected_kind == "image" and stats["img_saved"] >= self.policy.max_images_per_item:
                return False
        seen_urls.add(url)
        try:
            res = self.http.download(url, max_bytes=self.policy.max_bytes,
                                     headers=self._headers_for_url(url, channel_source))
        except FetchError as e:
            self.storage.record_asset_error(m, url, e.kind, str(e), asset_kind=expected_kind)
            return False
        except Exception as e:  # noqa: BLE001 - 单文件异常隔离
            self.storage.record_asset_error(m, url, "exception", str(e), asset_kind=expected_kind)
            return False

        data = res.content or b""
        ctype = (res.content_type or "").lower()
        # 防盗链/风控识别：图片或附件地址返回 HTML 页面时按错误记录，不写假图
        if expected_kind in ("image", "video", "audio", "document"):
            head = data[:256].lstrip().lower()
            if ctype.startswith("text/html") or head.startswith(b"<!doctype html") or head.startswith(b"<html"):
                self.storage.record_asset_error(
                    m, url, ERR_BLOCKED, "下载地址返回了 HTML 页面（可能为防盗链或风控页），已跳过保存",
                    asset_kind=expected_kind)
                return False

        ext = kind_to_ext_preference(expected_kind, ctype, name_hint or res.filename, url)
        if not name_hint:
            name_hint = f"{expected_kind}_{stats['bin_saved'] + 1}{ext}"
        self.storage.save_asset(m, data, ext=ext, kind=expected_kind, source_url=url,
                                mime=ctype, name_hint=name_hint)
        if expected_kind in ("image", "document", "video", "audio"):
            stats["bin_saved"] += 1
        if expected_kind == "image":
            stats["img_saved"] += 1
        return True

    def _copy_local(self, m, path_str, stats: dict) -> bool:
        if not path_str:
            return False
        p = Path(str(path_str).replace("file://", "")).expanduser()
        try:
            if not p.exists() or not p.is_file():
                self.storage.record_asset_error(m, str(path_str), "file_not_found",
                                               "本地文件不存在", asset_kind="file")
                return False
            size = p.stat().st_size
            if size > self.policy.max_bytes:
                raise FetchError(ERR_TOO_LARGE,
                                 f"本地文件 {size / 1048576:.1f}MB 超过上限 {self.policy.max_file_mb}MB")
            data = p.read_bytes()
        except FetchError as e:
            self.storage.record_asset_error(m, str(path_str), e.kind, str(e), asset_kind="file")
            return False
        except OSError as e:
            self.storage.record_asset_error(m, str(path_str), "io", str(e), asset_kind="file")
            return False

        src_key = f"file://{p.as_posix()}"
        for prev in (m.extra.get("assets") or []):
            if (prev.get("url") == src_key and prev.get("status") == "ok"
                    and prev.get("local_path")
                    and (Path(self.storage.root) / prev["local_path"]).is_file()):
                if prev["local_path"] not in m.local_files:
                    m.local_files.append(prev["local_path"])
                return True

        ext = p.suffix or ".bin"
        kind = kind_of_ext(ext)
        if kind not in self.policy.kinds and kind not in ("other",):
            return False
        # 文本类本地文件顺带填充正文摘要
        if ext.lower() in (".txt", ".md") and not m.content_text:
            text = self._decode_plain(data)
            m.content_text = text[:4000]
            if not m.summary:
                m.summary = text[:200]
        elif ext.lower() == ".docx" and not m.content_text:
            try:
                import io
                import docx
                doc = docx.Document(io.BytesIO(data))
                text = "\n".join(par.text for par in doc.paragraphs if par.text).strip()
                if text:
                    m.content_text = text[:4000]
                    if not m.summary:
                        m.summary = text[:200]
            except Exception:  # noqa: BLE001 - docx 解析失败仍保留原文件
                pass

        if kind in ("image", "document", "video", "audio"):
            if stats["bin_saved"] >= self.policy.max_files_per_item:
                return False
            if kind == "image" and stats["img_saved"] >= self.policy.max_images_per_item:
                return False
        self.storage.save_asset(m, data, ext=ext, kind=kind or "file",
                                source_url=f"file://{p.as_posix()}", name_hint=p.name)
        if kind in ("image", "document", "video", "audio"):
            stats["bin_saved"] += 1
        if kind == "image":
            stats["img_saved"] += 1
        return True

    def _fetch_detail_page(self, m, stats: dict, seen_urls: set, channel_source):
        url = m.url
        try:
            res = self.http.get(url, headers=self._headers_for_url(url, channel_source))
        except FetchError as e:
            self.storage.record_asset_error(m, url, e.kind, str(e), asset_kind="page")
            return
        except Exception as e:  # noqa: BLE001
            self.storage.record_asset_error(m, url, "exception", str(e), asset_kind="page")
            return

        ctype = (res.content_type or "").lower()
        data = res.content or b""
        # 页面 URL 302 跳转到了直接文件（如 PDF/海报直链）
        mk = kind_of_mime(ctype)
        if mk in ("image", "document", "video", "audio") and not ctype.startswith("text/html"):
            if mk in self.policy.kinds and stats["bin_saved"] < self.policy.max_files_per_item:
                ext = kind_to_ext_preference(mk, ctype, res.filename, res.final_url or url)
                self.storage.save_asset(m, data, ext=ext, kind=mk,
                                        source_url=res.final_url or url, mime=ctype,
                                        name_hint=f"main{ext}")
                stats["bin_saved"] += 1
                if mk == "image":
                    stats["img_saved"] += 1
            return

        html = res.text or ""
        # 常见风控验证页识别（不绕过，如实记录到 extra 供用户排查）
        head_check = html[:3000]
        for marker in ("环境异常", "访问过于频繁", "完成验证", "安全验证", "验证一下"):
            if marker in head_check:
                m.extra["risk_control_hint"] = f"页面疑似风控验证（命中「{marker}」），正文未提取"

        detail = extract_page_detail(html, base_url=res.final_url or url,
                                     content_id=m.extra.get("content_id", ""))
        title = detail["title"]
        if title and not m.extra.get("title_explicit") and (
                m.extra.get("import_pending_title") or m.title in ("", "(无标题)")
                or len(m.title.strip()) < 6):
            m.title = title
            m.extra.pop("import_pending_title", None)
        if not m.publish_date and detail["date"]:
            m.publish_date = detail["date"]
        if not m.summary and detail["summary"]:
            m.summary = detail["summary"][:300]

        text = (detail["text"] or "").strip()
        if text:
            if not m.content_text:
                m.content_text = text[:4000]
            if "text" in self.policy.kinds:
                self.storage.save_asset(m, text.encode("utf-8"), ext=".txt", kind="text",
                                        source_url=url, mime="text/plain", name_hint="body.txt")
        if "html" in self.policy.kinds and data:
            self.storage.save_asset(m, data, ext=".html", kind="html", source_url=url,
                                    mime=ctype or "text/html", name_hint="page.html")

        for u in detail["images"]:
            if stats["img_saved"] >= self.policy.max_images_per_item:
                break
            self._download_binary(m, u, "image", stats, seen_urls, channel_source)

        if "document" in self.policy.kinds:
            for _t, u in detail["attachments"][:4]:
                if stats["bin_saved"] >= self.policy.max_files_per_item:
                    break
                self._download_binary(m, u, "document", stats, seen_urls, channel_source)

        if "video" in self.policy.kinds:
            for u in detail["videos"][:1]:
                if stats["bin_saved"] >= self.policy.max_files_per_item:
                    break
                self._download_binary(m, u, "video", stats, seen_urls, channel_source)
        if "audio" in self.policy.kinds:
            for u in detail["audios"][:1]:
                if stats["bin_saved"] >= self.policy.max_files_per_item:
                    break
                self._download_binary(m, u, "audio", stats, seen_urls, channel_source)

    def _finalize_status_and_form(self, m, stats: dict):
        m.local_files = list(dict.fromkeys(m.local_files or []))
        raw_assets = m.extra.get("assets") or []
        # 按 URL 去重保留最后一次尝试结果（重试成功后旧 error 记录不再把状态拖成 partial）
        latest = {}
        for a in raw_assets:
            latest[a.get("url") or f"_idx_{len(latest)}"] = a
        m.extra["assets"] = list(latest.values())
        ok_cnt = sum(1 for a in m.extra["assets"] if a.get("status") == "ok")
        err_cnt = sum(1 for a in m.extra["assets"] if a.get("status") == "error")
        if err_cnt and ok_cnt:
            m.download_status = "partial"
        elif err_cnt and not ok_cnt:
            m.download_status = "failed"
        else:
            m.download_status = "ok"

        # 主文件扩展名反哺 material_form（仅在默认 article 时修正为更精确形式）
        if m.material_form == "article":
            for p in m.local_files:
                ext = Path(p).suffix.lower()
                if ext in (".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx"):
                    m.material_form = "document"
                    break
                if ext == ".mp4":
                    m.material_form = "video"
                    break
                if ext == ".mp3":
                    m.material_form = "audio"
                    break

    @staticmethod
    def _decode_plain(data: bytes) -> str:
        for enc in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="replace")


def kind_to_ext_preference(expected_kind: str, ctype: str, fname: str, url: str) -> str:
    from .storage import normalize_ext
    suffix = Path(unquote(urlsplit(url or "").path)).suffix
    cname = Path(fname or "").suffix
    if expected_kind == "image":
        for s in (cname, suffix):
            if s.lower() in _IMAGE_EXTS:
                return s.lower()
        if "png" in ctype:
            return ".png"
        if "webp" in ctype:
            return ".webp"
        return ".jpg"
    if expected_kind == "document":
        for s in (suffix, cname):
            if s.lower() in _DOC_EXTS:
                return s.lower()
        if "pdf" in ctype:
            return ".pdf"
        return normalize_ext("", ctype)
    if expected_kind == "video":
        return ".mp4" if ".mp4" not in (suffix, cname) else ".mp4"
    if expected_kind == "audio":
        for s in (suffix, cname):
            if s.lower() in _AUDIO_EXTS:
                return s.lower()
        return ".mp3"
    return normalize_ext("", ctype, cname)
