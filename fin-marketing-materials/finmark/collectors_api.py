"""通用 JSON API 收集器（collector: api）：适配机构开放接口、营销中台列表接口。

配置示例（ChannelSource.options）：
  method: GET                # 或 POST
  params: {page: 1, size: 20} # GET query（或 POST form）
  json_body: {pageNo: 1}     # POST JSON 请求体
  headers: {Accept: application/json}  # 也可写在 channel.headers
  list_path: data.list       # 列表所在路径（支持 a.b.0.c 与逗号分隔候选键）
  title_key: title           # 支持 title,name 候选或嵌套路径
  url_key: url               # 或配合 url_template: "https://x.com/a/{id}.html"
  date_key: publishTime
  summary_key: summary
  image_key: coverUrl
"""
from __future__ import annotations

import json
from urllib.parse import urlencode, urljoin

from finmark.http import FetchError, ERR_PARSE
from finmark.collectors_base import BaseCollector, CollectResult, SourceError, headers_for, http_get
from finmark.extract import parse_any_date, strip_html


def dig_path(obj, path: str):
    """按点分路径取值（支持字典键、数组下标），找不到返回 None。"""
    cur = obj
    if not path:
        return cur
    for part in str(path).split("."):
        if cur is None:
            return None
        part = part.strip()
        if not part:
            continue
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit():
            idx = int(part)
            cur = cur[idx] if 0 <= idx < len(cur) else None
        else:
            return None
    return cur


def pick_value(item, spec: str):
    """支持候选键 'title,name' 与嵌套路径 'detail.title'。"""
    if not spec:
        return None
    for key in str(spec).split(","):
        val = dig_path(item, key.strip())
        if val is not None and val != "":
            return val
    return None


class _SafeMap(dict):
    def __missing__(self, key):
        return ""


def render_url_template(template: str, item: dict, base_url: str = "") -> str:
    class _Map(dict):
        def __getitem__(self, k):
            v = dig_path(item, k)
            return "" if v is None else str(v)

    try:
        u = template.format_map(_Map())
    except Exception:  # noqa: BLE001
        u = template
    if u.startswith("//"):
        u = "https:" + u
    return urljoin(base_url, u) if base_url and not u.startswith(("http://", "https://")) else u


class JsonApiCollector(BaseCollector):
    name = "api"

    def __init__(self, http, max_items: int = 50):
        self.http = http
        self.max_items = max_items

    def fetch(self, institution, channel_source) -> CollectResult:
        result = CollectResult()
        opts = getattr(channel_source, "options", None) or {}
        endpoints = list(channel_source.start_urls or []) + list(opts.get("endpoints") or [])
        if not endpoints:
            result.errors.append(SourceError(institution.name, channel_source.channel,
                                             "config", "api 收集器需要 start_urls（接口地址）"))
            return result

        method = str(opts.get("method", "GET")).upper()
        max_items = int(opts.get("max_items", self.max_items) or self.max_items)
        list_path = opts.get("list_path", "")
        title_key = opts.get("title_key", "title,name")
        url_key = opts.get("url_key", "url,link,href")
        date_key = opts.get("date_key", "publish_date,publishTime,publish_time,pubDate,date,created_at,createTime")
        summary_key = opts.get("summary_key", "summary,description,desc,abstract,content")
        image_key = opts.get("image_key", "cover,coverUrl,image,img,pic,thumbnail")
        url_template = opts.get("url_template", "")
        total = 0

        for ep in endpoints:
            if total >= max_items:
                break
            params = opts.get("params") or None
            headers = dict(headers_for(channel_source))
            headers.setdefault("Accept", "application/json, text/plain, */*")
            try:
                if method == "POST" and hasattr(self.http, "post"):
                    resp = self.http.post(ep, json_body=opts.get("json_body"),
                                          data=params if opts.get("json_body") is None else None,
                                          headers=headers)
                else:
                    req_url = ep
                    if method == "GET" and params:
                        sep = "&" if "?" in ep else "?"
                        req_url = ep + sep + urlencode(params)
                    resp = http_get(self.http, req_url, headers=headers)
                data = json.loads(resp.text or "")
            except FetchError as e:
                result.errors.append(SourceError(institution.name, channel_source.channel,
                                                 e.kind, str(e)[:200], url=ep))
                continue
            except ValueError as e:
                result.errors.append(SourceError(
                    institution.name, channel_source.channel, ERR_PARSE,
                    f"接口返回非有效 JSON: {str(e)[:120]}（前 80 字符: {(resp.text or '')[:80]!r}）",
                    url=ep))
                continue

            raw_list = dig_path(data, list_path) if list_path else data
            if raw_list is None:
                top_keys = list(data.keys()) if isinstance(data, dict) else type(data).__name__
                result.errors.append(SourceError(
                    institution.name, channel_source.channel, "config",
                    f"list_path={list_path!r} 未匹配到数据（接口顶层结构: {top_keys}），请核对 JSON 字段路径",
                    url=ep))
                continue
            if isinstance(raw_list, dict):
                # 兼容 {data: {list: [...]}} 未指定完整路径时，自动下钻一层找第一个列表
                for v in raw_list.values():
                    if isinstance(v, list):
                        raw_list = v
                        break
            if not isinstance(raw_list, list):
                result.errors.append(SourceError(
                    institution.name, channel_source.channel, ERR_PARSE,
                    f"list_path={list_path!r} 指向的不是数组而是 {type(raw_list).__name__}", url=ep))
                continue

            for item in raw_list:
                if total >= max_items:
                    break
                if not isinstance(item, dict):
                    continue
                title = str(pick_value(item, title_key) or "").strip()
                raw_u = str(pick_value(item, url_key) or "").strip()
                url = render_url_template(url_template, item, base_url=ep) if url_template else (
                    urljoin(ep, raw_u) if raw_u and not raw_u.startswith("http") else raw_u)
                date = parse_any_date(str(pick_value(item, date_key) or ""))
                summary_raw = str(pick_value(item, summary_key) or "")
                summary = strip_html(summary_raw)[:300]
                if not title and not url:
                    continue
                m = self.make_material(institution, channel_source,
                                       title=title or url, url=url or ep,
                                       publish_date=date, summary=summary)
                img = pick_value(item, image_key)
                if isinstance(img, str) and img:
                    if img.startswith("//"):
                        img = "https:" + img
                    m.extra["cover"] = img
                    m.extra["images"] = [img]
                # 接口列表页若只有元数据，URL 非空则允许详情回抓富化（api 详情回抓可选）
                if not opts.get("fetch_detail", False):
                    m.extra["skip_detail_fetch"] = True
                m.extra["api_raw_id"] = str(item.get("id") or item.get("articleId") or "")
                result.materials.append(m)
                total += 1
        return result
