"""多源导入收集器（collector: import）与单 URL 平台路由。

支持的输入形态（start_urls、options.items、--url、--url-file 均可混合传入）：
1. 标准 http(s) 链接：按域名自动识别平台并调用对应专属收集器富化（公众号/B站/抖音/微博/雪球），
   其余链接走通用页面提取与统一下载流程；
2. 分享口令/混合文本：自动抽取其中 http(s) 链接（如抖音口令、微信分享文案）；
3. 本地文件路径或 file:// URI（海报图片、PDF、HTML、docx、txt 等）：复制归档为素材文件；
4. 清单文件路径：.csv / .tsv / .json / .jsonl / .xlsx / .txt —— 自动读取多条记录（支持中文列名）。
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from urllib.parse import urlsplit

from finmark.models import Material, InstitutionType, Channel
from finmark.sources import ChannelSource, Institution
from finmark.collectors_base import (
    BaseCollector, CollectResult, SourceError, extract_urls, platform_from_url,
)
from finmark.collectors_platform import (
    WechatCollector, WeiboCollector, BilibiliCollector, DouyinCollector, XueqiuCollector,
)
from finmark.extract import parse_any_date

_LIST_FILE_EXTS = {".csv", ".tsv", ".json", ".jsonl", ".xlsx"}
_TEXT_LIST_EXTS = {".txt", ".md", ".list"}

_KEY_ALIASES = {
    "title": ("title", "标题", "名称", "name", "headline"),
    "url": ("url", "link", "链接", "网址", "href"),
    "publish_date": ("publish_date", "date", "日期", "发布时间", "pubDate", "publishTime"),
    "summary": ("summary", "摘要", "简介", "desc", "description"),
    "local_file": ("local_file", "file", "filepath", "本地文件", "文件路径", "图片路径", "海报路径"),
    "image": ("image", "cover", "海报", "封面", "图片"),
    "institution": ("institution", "机构", "机构名称"),
    "institution_type": ("institution_type", "机构类型"),
    "channel": ("channel", "渠道"),
}

_VALID_INST_TYPES = {t.value for t in InstitutionType}
_VALID_CHANNELS = {c.value for c in Channel}


def _first_key(d: dict, names: tuple):
    lower_map = {str(k).strip().lower(): v for k, v in d.items()}
    for n in names:
        if n in d and d[n] not in (None, ""):
            return d[n]
        ln = n.lower()
        if ln in lower_map and lower_map[ln] not in (None, ""):
            return lower_map[ln]
    return None


def _looks_like_local_path(s: str) -> bool:
    t = (s or "").strip().strip('"')
    if not t or t.startswith(("http://", "https://")):
        return False
    if t.startswith("file://"):
        return True
    # Windows 盘符或显式路径分隔符（避免把普通中文句子当路径）
    if (len(t) >= 3 and t[1:3] == ":\\") or t.startswith(("./", "../", "/", "\\\\")):
        return True
    return False


def _existing_local_file(s: str) -> Path | None:
    t = (s or "").strip().strip('"')
    if t.startswith("file://"):
        from urllib.parse import unquote
        t = unquote(t[7:])
        if len(t) >= 3 and t[0] == "/" and t[2] == ":":  # file:///D:/...
            t = t[1:]
    if not t or t.startswith("http"):
        return None
    try:
        p = Path(t).expanduser()
        return p if p.is_file() else None
    except OSError:
        return None


def normalize_dict_entry(d: dict) -> dict:
    out = {"title": "", "url": "", "publish_date": "", "summary": "",
           "local_inputs": [], "image_urls": [], "institution": "",
           "institution_type": "", "channel": ""}
    title = _first_key(d, _KEY_ALIASES["title"])
    if title is not None:
        out["title"] = str(title).strip()
    url = _first_key(d, _KEY_ALIASES["url"])
    if url is not None:
        out["url"] = str(url).strip()
    pd = _first_key(d, _KEY_ALIASES["publish_date"])
    if pd is not None:
        out["publish_date"] = parse_any_date(str(pd)) or ""
    sm = _first_key(d, _KEY_ALIASES["summary"])
    if sm is not None:
        out["summary"] = str(sm).strip()
    inst = _first_key(d, _KEY_ALIASES["institution"])
    if inst is not None:
        out["institution"] = str(inst).strip()
    itype = _first_key(d, _KEY_ALIASES["institution_type"])
    if itype is not None and str(itype) in _VALID_INST_TYPES:
        out["institution_type"] = str(itype)
    ch = _first_key(d, _KEY_ALIASES["channel"])
    if ch is not None and str(ch) in _VALID_CHANNELS:
        out["channel"] = str(ch)

    lf = _first_key(d, _KEY_ALIASES["local_file"])
    for cand in (lf, out["url"] if not out["url"].startswith("http") else None):
        p = _existing_local_file(str(cand)) if cand else None
        if p:
            out["local_inputs"].append(str(p.resolve()))
            if not out["url"]:
                out["url"] = p.resolve().as_uri()

    im = _first_key(d, _KEY_ALIASES["image"])
    if im is not None:
        s_im = str(im).strip()
        p = _existing_local_file(s_im)
        if p:
            out["local_inputs"].append(str(p.resolve()))
        elif s_im.startswith(("http://", "https://", "//")):
            if s_im.startswith("//"):
                s_im = "https:" + s_im
            out["image_urls"].append(s_im)
    if out["title"]:
        out["title_explicit"] = True
    return out


def expand_raw_input(raw, extra_inputs: list = None, force_list: bool = False) -> list:
    """把任意原始输入（字符串/字典/文件路径/分享文案）展开为标准化 entry 列表。

    .txt/.md 既可能是“每行一个链接的清单”，也可能是“本地文本素材本身”：
    显式通过 options.file / --url-file 指定时按清单读取（force_list=True）；
    直接作为路径传入时，仅当内容含 http(s) 链接才按清单解析，否则作为本地文本素材归档。
    """
    if isinstance(raw, dict):
        e = normalize_dict_entry(raw)
        return [e] if (e["url"] or e["local_inputs"] or e["title"]) else []
    s = str(raw or "").strip()
    if not s:
        return []
    p = _existing_local_file(s)
    if p and (force_list or p.suffix.lower() in _LIST_FILE_EXTS):
        try:
            entries = load_input_file(p)
            return expand_raw_input_list(entries)
        except Exception as e:  # noqa: BLE001 - 清单解析失败包装为可读错误
            return [{"_error": f"清单文件解析失败 ({p.name}): {e}", "url": ""}]
    if p and p.suffix.lower() in _TEXT_LIST_EXTS:
        try:
            lines = load_input_file(p)
            if force_list or extract_urls("\n".join(lines)):
                return expand_raw_input_list(lines)
        except Exception as e:  # noqa: BLE001
            return [{"_error": f"清单文件解析失败 ({p.name}): {e}", "url": ""}]
    if p:
        return [{"title": p.stem, "title_explicit": False, "url": p.resolve().as_uri(),
                 "publish_date": "", "summary": "", "local_inputs": [str(p.resolve())],
                 "image_urls": [], "institution": "", "institution_type": "", "channel": ""}]

    urls = extract_urls(s)
    if not urls:
        # 用户可能粘贴了不带 scheme 的本地文件名/裸域路径，若不是已知路径则给明确错误
        return [{"_error": f"未识别到链接或存在的本地文件: {s[:80]}", "url": ""}]
    out = []
    for u in urls:
        out.append({"title": "", "title_explicit": False, "url": u, "publish_date": "",
                    "summary": "", "local_inputs": [], "image_urls": [],
                    "institution": "", "institution_type": "", "channel": ""})
    return out


def expand_raw_input_list(items: list) -> list:
    out = []
    for it in items:
        out.extend(expand_raw_input(it))
    return out


def load_input_file(path, delimiter: str = "") -> list:
    """读取 CSV/TSV/JSON/JSONL/XLSX/TXT 清单为原始 entry 列表。"""
    p = Path(path)
    ext = p.suffix.lower()
    if ext in (".txt", ".md", ".list"):
        lines = [ln.strip() for ln in p.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
        return lines
    if ext in (".csv", ".tsv"):
        raw_bytes = p.read_bytes()
        for enc in ("utf-8-sig", "gb18030"):
            try:
                text = raw_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = raw_bytes.decode("utf-8", errors="replace")
        if not delimiter:
            delimiter = "\t" if ext == ".tsv" else ","
            first = text.splitlines()[0] if text.splitlines() else ""
            if delimiter not in first and ";" in first:
                delimiter = ";"
        reader = csv.DictReader(text.splitlines(), delimiter=delimiter)
        return [dict(r) for r in reader if r]
    if ext == ".json":
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            for k in ("items", "data", "list", "urls", "materials"):
                if isinstance(data.get(k), list):
                    return data[k]
            return [data]
        if isinstance(data, list):
            return data
        return [str(data)]
    if ext == ".jsonl":
        out = []
        for ln in p.read_text(encoding="utf-8-sig").splitlines():
            ln = ln.strip()
            if not ln:
                continue
            try:
                out.append(json.loads(ln))
            except ValueError:
                out.append(ln)
        return out
    if ext == ".xlsx":
        try:
            import openpyxl
        except ImportError as e:
            raise RuntimeError("读取 .xlsx 需要 openpyxl：pip install openpyxl（或将文件另存为 CSV 后导入）") from e
        wb = openpyxl.load_workbook(str(p), read_only=True, data_only=True)
        try:
            ws = wb.worksheets[0]
            rows = list(ws.iter_rows(values_only=True))
        finally:
            wb.close()
        if not rows:
            return []
        headers = [str(h).strip() if h is not None else f"col_{i}" for i, h in enumerate(rows[0])]
        out = []
        for r in rows[1:]:
            if not r or all(v is None for v in r):
                continue
            out.append({headers[i]: r[i] for i in range(min(len(headers), len(r)))})
        return out
    raise ValueError(f"不支持的清单文件类型 {ext}（支持 txt/csv/tsv/json/jsonl/xlsx）")


class ImportCollector(BaseCollector):
    name = "import"

    def __init__(self, http, enrich: bool = True):
        self.http = http
        self.enrich = enrich
        self._specialized = None

    def _get_specialized(self) -> dict:
        if self._specialized is None:
            self._specialized = {
                "wechat": WechatCollector(self.http),
                "weibo": WeiboCollector(self.http),
                "bilibili": BilibiliCollector(self.http),
                "douyin": DouyinCollector(self.http),
                "xueqiu": XueqiuCollector(self.http),
            }
        return self._specialized

    def _route_enrich(self, entry: dict, institution, ch) -> Material | None:
        url = entry["url"]
        _plat, auto_channel, rec_collector = platform_from_url(url)
        specs = self._get_specialized()
        if rec_collector not in specs:
            return None
        # 只为对应平台的 URL 调用专属收集器（避免 wechat 渠道传入微博链接时误抓）
        specialized = specs[rec_collector]
        syn_ch = ChannelSource(
            channel=auto_channel if auto_channel in _VALID_CHANNELS else ch.channel,
            collector=rec_collector, enabled=True, start_urls=[url],
            include_keywords=list(ch.include_keywords or []),
            exclude_keywords=list(getattr(ch, "exclude_keywords", None) or []),
            headers=dict(ch.headers or {}), options=dict(ch.options or {}),
        )
        sub_res = specialized.fetch(institution, syn_ch)
        if sub_res.materials:
            m = sub_res.materials[0]
            # 清单显式字段优先于自动富化结果
            if entry.get("title_explicit") and entry["title"]:
                m.title = entry["title"]
                m.extra["title_explicit"] = True
            if entry["publish_date"]:
                m.publish_date = entry["publish_date"]
            if entry["summary"]:
                m.summary = entry["summary"]
            if entry["institution"]:
                m.institution = entry["institution"]
            if entry["institution_type"]:
                m.institution_type = entry["institution_type"]
            if entry.get("local_inputs"):
                m.extra["local_inputs"] = list(m.extra.get("local_inputs") or []) + entry["local_inputs"]
            if entry.get("image_urls"):
                imgs = list(m.extra.get("images") or [])
                m.extra["images"] = entry["image_urls"] + [u for u in imgs if u not in entry["image_urls"]]
            m.extra["import_routed"] = rec_collector
            return m
        # 富化失败：保留用户导入链接，把错误信息附在 extra 供追踪，不丢弃链接
        stub = self._make_stub(entry, institution, ch, auto_channel)
        if sub_res.errors:
            err0 = sub_res.errors[0]
            stub.extra["import_enrich_error"] = f"{err0.kind}: {err0.message}"[:240]
            stub.extra["_pending_source_error"] = (err0.kind, err0.message, err0.url)
        return stub

    def _make_stub(self, entry: dict, institution, ch, auto_channel: str) -> Material:
        inst_name = entry.get("institution") or institution.name
        inst_type = entry.get("institution_type") or institution.type
        u = entry.get("url") or ""
        if not u and entry.get("local_inputs"):
            u = Path(entry["local_inputs"][0]).resolve().as_uri()
        ch_val = entry.get("channel") or (auto_channel if auto_channel and auto_channel != "other" else ch.channel)
        if ch_val not in _VALID_CHANNELS:
            ch_val = "other"
        domain = urlsplit(u).netloc or "local"
        import hashlib
        fallback_key = hashlib.sha1((entry.get("title", "") + "|" + repr(entry.get("local_inputs"))).encode("utf-8")).hexdigest()[:16]
        m = Material(
            title=entry["title"] or f"{domain} 素材（待提取标题）",
            url=u or f"local://imported/{fallback_key}",
            institution=inst_name, institution_type=inst_type,
            channel=ch_val, publish_date=entry["publish_date"] or "",
            summary=entry["summary"] or "",
        )
        m.collector = self.name
        if entry.get("title_explicit"):
            m.extra["title_explicit"] = True
        else:
            m.extra["import_pending_title"] = True
        if entry.get("local_inputs"):
            m.extra["local_inputs"] = list(entry["local_inputs"])
        if entry.get("image_urls"):
            m.extra["images"] = list(entry["image_urls"])
            m.extra["cover"] = entry["image_urls"][0]
        if not u.startswith("http"):
            m.extra["skip_detail_fetch"] = True
        return m

    def fetch(self, institution, channel_source) -> CollectResult:
        result = CollectResult()
        opts = getattr(channel_source, "options", None) or {}
        raw_items = []
        # start_urls 与 options.urls / items 合并（普通路径按内容区分清单与本地文本素材）
        raw_items.extend(channel_source.start_urls or [])
        raw_items.extend(opts.get("urls") or [])
        raw_items.extend(opts.get("items") or [])
        entries = expand_raw_input_list(raw_items)
        # options.file / urls_file / csv_path 与 CLI --url-file 明确是清单文件，强制按清单读取
        for fkey in ("file", "urls_file", "csv_path"):
            if opts.get(fkey):
                entries.extend(expand_raw_input(opts[fkey], force_list=True))
        enrich = bool(opts.get("enrich", self.enrich))
        max_items = int(opts.get("max_items", 500) or 500)
        count = 0
        seen_url = set()

        for e in entries:
            if count >= max_items:
                break
            if e.get("_error"):
                result.errors.append(SourceError(institution.name, channel_source.channel,
                                                 "config", e["_error"]))
                continue
            u = e.get("url") or ""
            if u.startswith(("http://", "https://")) and u in seen_url:
                continue
            if u:
                seen_url.add(u)

            _plat, auto_channel, _rc = platform_from_url(u) if u.startswith("http") else ("local_file", "other", "import")
            if u.startswith("http") and enrich:
                m = self._route_enrich(e, institution, channel_source)
                if m is None:
                    # 非专属平台链接（普通官网/资讯页等）不丢弃，作为通用网页素材交给下载器回抓富化
                    m = self._make_stub(e, institution, channel_source, auto_channel)
            else:
                m = self._make_stub(e, institution, channel_source, auto_channel)

            if not m:
                continue
            pending_err = m.extra.pop("_pending_source_error", None)
            if pending_err and not m.extra.get("title_explicit") and not m.extra.get("local_inputs"):
                # 纯链接富化失败也保留 stub，但把原因作为 SourceError 一并返回便于用户知情
                result.errors.append(SourceError(institution.name, channel_source.channel,
                                                 pending_err[0], pending_err[1], url=pending_err[2]))
            elif pending_err:
                result.errors.append(SourceError(institution.name, channel_source.channel,
                                                 pending_err[0], "链接富化失败但已保留导入记录: " + pending_err[1][:120],
                                                 url=pending_err[2]))
            result.materials.append(m)
            count += 1
        return result
