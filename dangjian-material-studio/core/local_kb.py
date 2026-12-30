# -*- coding: utf-8 -*-
"""本地知识库接入：Obsidian / Dify / ima / 任意本地目录。

三条设计约束：
1. **密钥只从环境变量读，不落盘、不回显。** 配置里只有路径和开关。
2. **没配就静默降级，不报错刷屏。** status() 会如实说明每个后端是可用的、
   未配置的、还是配置了但连不通——这三种情况在生成材料时必须区分，
   "本地知识库检索不到"和"根本没接本地知识库"是两件事。
3. **只读。** 不往用户的 Dify / Obsidian / ima 里写东西，唯一例外是
   ima 导入包（写到本 skill 自己的 data/ 目录下，由用户手动拖进客户端）。

ima.copilot 没有开放的文档上传 API，不要在代码里编一个出来。
"""
import json
import os
import re
import time
import urllib.parse
import zipfile
from pathlib import Path

from .util import (CONFIG_DIR, DATA_DIR, ensure_dirs, now_cn, norm_ws,
                   parse_date, read_json, slug, truncate)

CONFIG_NAME = "local_kb.json"

_BACKENDS = ("obsidian", "dify", "ima", "folder")


def _config():
    cfg = read_json(CONFIG_DIR / CONFIG_NAME)
    if cfg is None:
        raise FileNotFoundError(f"缺少配置文件 config/{CONFIG_NAME}")
    return cfg


def _resolve_data_path(p):
    """配置里写相对路径时，一律落在 data/ 下，不要写到技能目录里去。"""
    path = Path(str(p))
    if path.is_absolute():
        return path
    return (DATA_DIR / path.name).resolve() if str(p).startswith("data") else (DATA_DIR / path).resolve()


# ------------------------------------------------------------------ 通用行结构
def make_row(title, text, backend, ref, score=0.0, meta=None):
    """所有后端统一返回这个结构，上层才能混合排序。"""
    return {
        "title": norm_ws(title) or "(无标题)",
        "text": norm_ws(text),
        "chars": len(norm_ws(text)),
        "backend": backend,
        "ref": ref,
        "score": float(score or 0.0),
        "meta": meta or {},
    }


# ------------------------------------------------------------------ frontmatter
_FM_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.S)


def parse_frontmatter(text):
    """极简 YAML frontmatter 解析：只认 key: value、key: [a, b] 和 "- item" 列表。

    不引 PyYAML——技能包要能在裸 Python 上跑，而且 Obsidian 的 frontmatter
    绝大多数就是这三种形态。解析不了的行原样留在 _raw 里，不静默丢弃。
    """
    m = _FM_RE.match(text or "")
    if not m:
        return {}, text or ""
    block, body = m.group(1), text[m.end():]
    data, key, raw_lines = {}, None, []
    for line in block.split("\n"):
        raw_lines.append(line)
        if not line.strip() or line.strip().startswith("#"):
            continue
        item = re.match(r"^\s*-\s+(.*)$", line)
        if item and key:
            if not isinstance(data.get(key), list):
                data[key] = []
            data[key].append(_scalar(item.group(1)))
            continue
        kv = re.match(r"^([A-Za-z_][\w\-]*)\s*:\s*(.*)$", line)
        if not kv:
            continue
        key, val = kv.group(1), kv.group(2).strip()
        if not val:
            data[key] = []
        elif val.startswith("[") and val.endswith("]"):
            data[key] = [_scalar(x) for x in val[1:-1].split(",") if x.strip()]
        else:
            data[key] = _scalar(val)
            key = None
    data["_raw"] = raw_lines
    return data, body


def _scalar(v):
    v = str(v).strip().strip("'\"")
    if v.lower() in ("true", "false"):
        return v.lower() == "true"
    if re.fullmatch(r"-?\d+", v):
        return int(v)
    return v


# ------------------------------------------------------------------ Obsidian
_WIKILINK = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")
_HEADING = re.compile(r"^(#{1,6})\s+(.+)$", re.M)


class ObsidianBackend:
    """读 Obsidian 仓库：frontmatter、双链、标题层级、正文。"""

    name = "obsidian"

    def __init__(self, cfg=None):
        self.cfg = cfg or _config()
        spec = self.cfg.get("obsidian") or {}
        self.spec = spec
        self.exclude = set(spec.get("exclude_folders") or [])
        self.max_kb = int(spec.get("max_file_kb") or 2048)
        self.max_files = int(spec.get("max_files") or 5000)
        self.vaults = self._resolve_vaults(spec)

    def _resolve_vaults(self, spec):
        out = []
        for p in list(spec.get("vaults") or []) + ([os.environ.get("OBSIDIAN_VAULT")] if os.environ.get("OBSIDIAN_VAULT") else []):
            if not p:
                continue
            path = Path(os.path.expanduser(str(p))).expanduser()
            if not path.is_absolute():
                path = (CONFIG_DIR / path).resolve()
            if path.is_dir():
                out.append(path)
        return out

    def available(self):
        return bool(self.spec.get("enabled", True)) and bool(self.vaults)

    def status(self):
        if not self.spec.get("enabled", True):
            return {"backend": self.name, "ok": False, "reason": "已在配置里禁用"}
        if not self.vaults:
            return {"backend": self.name, "ok": False,
                    "reason": "未配置仓库路径（config/local_kb.json 的 obsidian.vaults 或环境变量 OBSIDIAN_VAULT）"}
        notes = self.list_notes()
        return {"backend": self.name, "ok": True,
                "vaults": [str(v) for v in self.vaults], "notes": len(notes),
                "tags": len({t for n in notes for t in n["tags"]})}

    def list_notes(self, limit=None):
        out = []
        for vault in self.vaults:
            for path in self._walk(vault):
                try:
                    raw = path.read_text(encoding="utf-8", errors="replace")
                except OSError as e:
                    out.append({"path": str(path), "title": path.stem, "error": f"{type(e).__name__}"})
                    continue
                fm, body = parse_frontmatter(raw)
                out.append({
                    "path": str(path),
                    "vault": vault.name,
                    "rel": str(path.relative_to(vault)),
                    "title": str(fm.get("title") or path.stem),
                    "tags": _as_list(fm.get("tags")) + _inline_tags(body),
                    "aliases": _as_list(fm.get("aliases") or fm.get("alias")),
                    "created": str(fm.get("created") or fm.get("date") or ""),
                    "links": sorted({m.group(1).strip() for m in _WIKILINK.finditer(body)}),
                    "headings": [h.group(2).strip() for h in _HEADING.finditer(body)],
                    "chars": len(body),
                    "frontmatter": {k: v for k, v in fm.items() if k != "_raw"},
                })
                if limit and len(out) >= limit:
                    return out
        return out

    def _walk(self, vault):
        include = self.spec.get("include_folders") or []
        n = 0
        for path in sorted(vault.rglob("*.md")):
            if n >= self.max_files:
                break
            rel_parts = set(path.relative_to(vault).parts[:-1])
            if rel_parts & self.exclude:
                continue
            if include and not any(str(path.relative_to(vault)).replace("\\", "/").startswith(i.strip("/").replace("\\", "/")) for i in include):
                continue
            try:
                if path.stat().st_size > self.max_kb * 1024:
                    continue
            except OSError:
                continue
            n += 1
            yield path

    def read(self, ref):
        """按 path 或 rel 读全文，返回 (frontmatter, body)。"""
        p = Path(ref)
        if not p.is_file():
            for vault in self.vaults:
                cand = vault / ref
                if cand.is_file():
                    p = cand
                    break
        if not p.is_file():
            raise FileNotFoundError(f"Obsidian 里找不到 {ref}")
        fm, body = parse_frontmatter(p.read_text(encoding="utf-8", errors="replace"))
        return fm, body, str(p)

    def full_text(self, ref, row=None):
        return self.read(ref)[1]

    def search(self, query, limit=8, tag=None):
        rows = []
        qs = [t for t in re.split(r"[\s,，、]+", str(query or "")) if t]
        for note in self.list_notes():
            if tag and tag not in note["tags"]:
                continue
            try:
                _fm, body, path = self.read(note["rel"])
            except (FileNotFoundError, OSError):
                continue
            blob = note["title"] + " " + " ".join(note["tags"]) + " " + body
            hits = sum(blob.lower().count(q.lower()) for q in qs)
            if qs and not hits:
                continue
            rows.append(make_row(note["title"], _excerpt(body, qs), self.name, note["rel"],
                                 score=hits + (2 if any(q in note["title"] for q in qs) else 0),
                                 meta={"tags": note["tags"], "chars": note["chars"],
                                       "links": note["links"][:10], "path": path,
                                       "date": note["created"]}))
        rows.sort(key=lambda r: -r["score"])
        return rows[:limit]

    def moc(self, tag=None, title="党建资料索引"):
        """生成 Map of Content：按标签分组，每条带相对路径，可直接存回仓库。"""
        notes = self.list_notes()
        groups = {}
        for n in notes:
            keys = [t for t in n["tags"] if not tag or tag in t] or ["未分类"]
            if tag and not any(tag in t for t in n["tags"]):
                continue
            for k in keys:
                groups.setdefault(k, []).append(n)
        lines = [f"# {title}", "", f"> 由 dangjian-material-studio 生成于 {now_cn()}", ""]
        for k in sorted(groups, key=lambda x: (-len(groups[x]), x)):
            lines.append(f"## {k}（{len(groups[k])} 篇）")
            for n in sorted(groups[k], key=lambda x: x["rel"]):
                alias = n["aliases"][0] if n["aliases"] else n["title"]
                lines.append(f"- [[{Path(n['rel']).stem}|{alias}]] — {truncate(n['title'], 40)}")
            lines.append("")
        return "\n".join(lines)


def _file_date(fm, path):
    """本地文档的日期：先看 frontmatter，再退到文件修改时间。

    素材入库必须带日期——材料里的"出处 + 日期 + URL"是三件套，
    缺了日期就没法判断这条材料是不是已经过期。
    """
    for k in ("date", "published", "created", "updated", "modified"):
        v = str((fm or {}).get(k) or "").strip()
        if v:
            got = parse_date(v)
            if got:
                return got
    try:
        return parse_date(time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(str(path)))))
    except (OSError, ValueError):
        return ""


def _as_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    return [x.strip() for x in re.split(r"[,，;；\s]+", str(v)) if x.strip()]


_INLINE_TAG = re.compile(r"(?<![\w`])#([\w\u4e00-\u9fff/-]{2,30})")


def _inline_tags(body):
    out = set()
    for line in (body or "").split("\n"):
        if line.lstrip().startswith("```") or line.lstrip().startswith(">"):
            continue
        for m in _INLINE_TAG.finditer(line):
            t = m.group(1)
            if not re.fullmatch(r"\d+", t):
                out.add(t)
    return sorted(out)


def _excerpt(body, qs, window=300):
    """围绕命中词截取片段，而不是砍前 300 字——党媒长文的前 300 字往往是导语套话。"""
    body = norm_ws(body)
    if not qs:
        return body[:window]
    low = body.lower()
    for q in qs:
        i = low.find(q.lower())
        if i >= 0:
            start = max(0, i - window // 3)
            return ("…" if start else "") + body[start:start + window]
    return body[:window]


# ------------------------------------------------------------------ Dify
class DifyBackend:
    """Dify 知识库检索（Dataset API，只读）。"""

    name = "dify"

    def __init__(self, cfg=None, fetcher=None):
        self.cfg = cfg or _config()
        self.spec = self.cfg.get("dify") or {}
        self.base_url = (os.environ.get("DIFY_BASE_URL") or "").rstrip("/")
        self.api_key = os.environ.get("DIFY_API_KEY") or ""
        self._fetcher = fetcher
        self._datasets = None

    @property
    def fetcher(self):
        if self._fetcher is None:
            from . import net
            self._fetcher = net.Fetcher(timeout=int(self.spec.get("timeout_seconds") or 20))
        return self._fetcher

    def available(self):
        return bool(self.spec.get("enabled", True)) and bool(self.base_url and self.api_key)

    def status(self):
        if not self.spec.get("enabled", True):
            return {"backend": self.name, "ok": False, "reason": "已在配置里禁用"}
        missing = [k for k, v in (("DIFY_BASE_URL", self.base_url), ("DIFY_API_KEY", self.api_key)) if not v]
        if missing:
            return {"backend": self.name, "ok": False,
                    "reason": f"未配置环境变量 {'、'.join(missing)}（密钥只从环境变量读，不写进配置文件）"}
        try:
            ds = self.datasets()
            return {"backend": self.name, "ok": True, "base_url": self.base_url,
                    "datasets": len(ds), "names": [d.get("name") for d in ds[:10]]}
        except Exception as e:
            return {"backend": self.name, "ok": False,
                    "reason": f"配置了但连不通：{type(e).__name__} {truncate(str(e), 80)}"}

    def _headers(self):
        return {"Authorization": f"Bearer {self.api_key}"}

    def datasets(self, force=False):
        if self._datasets is not None and not force:
            return self._datasets
        ids = [x.strip() for x in (os.environ.get("DIFY_DATASET_IDS") or "").split(",") if x.strip()]
        if ids:
            self._datasets = [{"id": i, "name": i} for i in ids]
            return self._datasets
        out = []
        page = 1
        while page <= 10:
            url = f"{self.base_url}/datasets?page={page}&limit=100"
            resp = self.fetcher.get(url, headers=self._headers(), site={}, timeout=20)
            if resp.status >= 400:
                raise RuntimeError(f"HTTP {resp.status} {truncate(resp.text(), 80)}")
            data = resp.json()
            rows = data.get("data") or []
            out.extend(rows)
            if not data.get("has_more"):
                break
            page += 1
        self._datasets = out
        return out

    def search(self, query, limit=None, dataset_ids=None):
        if not self.available():
            # 没配密钥时 base_url 是空的，拼出来的 URL 连 scheme 都没有，
            # 敲下去只会得到一条看不懂的网络错误——直接空手回来。
            return []
        top_k = int(limit or self.spec.get("top_k") or 4)
        ids = dataset_ids or [d["id"] for d in self.datasets()]
        payload = {
            "query": str(query),
            "retrieval_model": {
                "search_method": self.spec.get("search_method") or "semantic_search",
                "reranking_enable": False,
                "top_k": top_k,
                "score_threshold_enabled": bool(self.spec.get("score_threshold")),
                "score_threshold": float(self.spec.get("score_threshold") or 0.0),
            },
        }
        rows = []
        for did in ids:
            url = f"{self.base_url}/datasets/{urllib.parse.quote(did)}/retrieve"
            try:
                resp = self.fetcher.post_json(url, payload, headers=self._headers(), site={}, timeout=25)
            except Exception as e:
                rows.append(make_row(f"[Dify 检索失败 {did}]", f"{type(e).__name__}: {truncate(str(e), 120)}",
                                     self.name, did, score=-1))
                continue
            if resp.status >= 400:
                rows.append(make_row(f"[Dify 检索失败 {did}]", f"HTTP {resp.status} {truncate(resp.text(), 120)}",
                                     self.name, did, score=-1))
                continue
            data = resp.json()
            for rec in (data.get("records") or [])[:top_k]:
                seg = rec.get("segment") or {}
                doc = seg.get("document") or {}
                rows.append(make_row(
                    doc.get("name") or did,
                    seg.get("content") or seg.get("answer") or "",
                    self.name, f"{did}:{doc.get('id', '')}",
                    score=float(rec.get("score") or 0.0),
                    # retrieve 接口里 segment.document.name 是**文档**名，不是库名，
                    # 叫 dataset_name 会让人以为这条出自哪个知识库，其实要看 dataset_id。
                    meta={"dataset_id": did, "document_name": doc.get("name", ""),
                          "document_id": doc.get("id", ""), "position": seg.get("position"),
                          "word_count": seg.get("word_count")},
                ))
        rows = [r for r in rows if r["score"] >= 0]
        rows.sort(key=lambda r: -r["score"])
        return rows[:top_k * max(1, len(ids))]

    def full_text(self, ref, row=None):
        """Dify 返回的就是分段片段，没有"更完整"的版本可取——如实返回片段本身。"""
        return (row or {}).get("text", "")


# ------------------------------------------------------------------ ima
class ImaBackend:
    """ima.copilot：**没有**文档上传 API，只有客户端手动导入。

    所以这个后端做两件事，且只做这两件：
    1. read_dir —— 如果用户把 ima 里的资料导出到本地目录，读进来一起检索；
    2. build_import_package —— 生成一个可以直接拖进 ima 客户端的文件夹/压缩包。
    """

    name = "ima"

    def __init__(self, cfg=None):
        self.cfg = cfg or _config()
        self.spec = self.cfg.get("ima") or {}
        self.import_dir = _resolve_data_path(self.spec.get("import_dir") or "data/ima_import")
        # 环境变量优先，其次配置文件——导出目录是个路径不是密钥，写进配置没问题。
        env_dir = os.environ.get("IMA_EXPORT_DIR") or self.spec.get("read_dir")
        self.read_dir = Path(os.path.expanduser(str(env_dir))) if env_dir else None

    def available(self):
        return bool(self.spec.get("enabled", True))

    def status(self):
        if not self.spec.get("enabled", True):
            return {"backend": self.name, "ok": False, "reason": "已在配置里禁用"}
        return {
            "backend": self.name, "ok": True, "mode": "manual-import-only",
            "import_dir": str(self.import_dir),
            "read_dir": str(self.read_dir) if self.read_dir else None,
            "note": "ima.copilot 未开放上传 API，只能生成导入包由用户在客户端手动导入",
        }

    def search(self, query, limit=8):
        if not (self.read_dir and self.read_dir.is_dir()):
            return []
        rows = []
        qs = [t for t in re.split(r"[\s,，、]+", str(query or "")) if t]
        for path in sorted(self.read_dir.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in (".md", ".txt", ".markdown"):
                continue
            try:
                body = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            fm, body = parse_frontmatter(body)
            title = str(fm.get("title") or path.stem)
            blob = title + " " + body
            hits = sum(blob.lower().count(q.lower()) for q in qs)
            if qs and not hits:
                continue
            rows.append(make_row(title, _excerpt(body, qs), self.name, str(path), score=hits,
                                 meta={"source": "ima-export", "chars": len(body)}))
        rows.sort(key=lambda r: -r["score"])
        return rows[:limit]

    def full_text(self, ref, row=None):
        p = Path(ref)
        if not p.is_file():
            return (row or {}).get("text", "")
        fm, body = parse_frontmatter(p.read_text(encoding="utf-8", errors="replace"))
        return body

    def build_import_package(self, docs, name="党建资料", as_zip=True, note=""):
        """把 docs 落成 ima 客户端能直接导入的 Markdown 文件集。

        docs: [{title, content, source?, url?, date?}]
        返回 {dir, files, zip, count, how_to_import}。
        """
        ensure_dirs()
        safe = slug(name, 30)
        target = self.import_dir / safe
        target.mkdir(parents=True, exist_ok=True)
        files = []
        index = ["# 导入清单", "", f"生成时间：{now_cn()}", f"共 {len(docs)} 篇。", ""]
        for i, d in enumerate(docs, 1):
            title = norm_ws(d.get("title") or f"未命名-{i}")
            fname = f"{i:03d}-{slug(title, 40)}.md"
            head = ["---", f"title: {json.dumps(title, ensure_ascii=False)}",
                    f"source: {json.dumps(d.get('source', ''), ensure_ascii=False)}",
                    f"url: {json.dumps(d.get('url', ''), ensure_ascii=False)}",
                    f"date: {json.dumps(d.get('date', ''), ensure_ascii=False)}",
                    "tags: [党建, 导入]", "---", "", f"# {title}", ""]
            if d.get("url"):
                head += [f"> 来源：{d.get('source', '')}　{d.get('date', '')}", f"> 原文：{d['url']}", ""]
            body = norm_ws(d.get("content") or "")
            (target / fname).write_text("\n".join(head) + body + "\n", encoding="utf-8")
            files.append(str(target / fname))
            index.append(f"- {fname}：{truncate(title, 50)}")
        if note:
            index += ["", f"说明：{note}"]
        (target / "_导入清单.md").write_text("\n".join(index) + "\n", encoding="utf-8")
        files.append(str(target / "_导入清单.md"))
        zip_path = ""
        if as_zip:
            zip_path = str(target.parent / f"{safe}.zip")
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for f in files:
                    zf.write(f, Path(f).name)
        return {
            "dir": str(target), "files": files, "zip": zip_path, "count": len(docs),
            "how_to_import": [
                f"打开 ima.copilot 客户端 → 知识库 → 导入",
                f"选择目录 {target}（或压缩包 {zip_path}）里的 .md 文件",
                "ima 没有开放上传 API，这一步必须手动完成，本 skill 无法代劳",
            ],
        }


# ------------------------------------------------------------------ 任意本地目录
class FolderBackend:
    """普通本地目录（网盘同步夹、桌面资料夹）。md/txt 直接读，docx/pdf 需要依赖。"""

    name = "folder"

    def __init__(self, cfg=None):
        self.cfg = cfg or _config()
        self.spec = self.cfg.get("local_folders") or {}
        self.exts = set(self.spec.get("extensions") or [".md", ".txt"])
        self.folders = [Path(os.path.expanduser(str(p))) for p in (self.spec.get("folders") or [])
                        if Path(os.path.expanduser(str(p))).is_dir()]

    def available(self):
        return bool(self.spec.get("enabled", True)) and bool(self.folders)

    def status(self):
        if not self.spec.get("enabled", True):
            return {"backend": self.name, "ok": False, "reason": "已在配置里禁用"}
        if not self.folders:
            return {"backend": self.name, "ok": False,
                    "reason": "未配置目录（config/local_kb.json 的 local_folders.folders）"}
        files, unreadable = self._scan()
        return {"backend": self.name, "ok": True, "folders": [str(f) for f in self.folders],
                "files": len(files), "unreadable": unreadable}

    def _scan(self):
        files, skipped = [], {}
        for root in self.folders:
            for p in sorted(root.rglob("*")):
                if not p.is_file() or p.suffix.lower() not in self.exts:
                    continue
                if p.suffix.lower() in (".docx", ".pdf") and not _has_reader(p.suffix.lower()):
                    skipped[p.suffix.lower()] = skipped.get(p.suffix.lower(), 0) + 1
                    continue
                files.append(p)
        return files, skipped

    def read_file(self, path):
        suf = Path(path).suffix.lower()
        if suf in (".md", ".markdown", ".txt"):
            raw = Path(path).read_text(encoding="utf-8", errors="replace")
            fm, body = parse_frontmatter(raw)
            return fm, body
        if suf == ".docx":
            return {}, _read_docx(path)
        if suf == ".pdf":
            return {}, _read_pdf(path)
        raise ValueError(f"不支持的文件类型：{suf}")

    def full_text(self, ref, row=None):
        try:
            return self.read_file(Path(ref))[1]
        except Exception:
            return (row or {}).get("text", "")

    def search(self, query, limit=8):
        qs = [t for t in re.split(r"[\s,，、]+", str(query or "")) if t]
        rows = []
        files, _skipped = self._scan()
        for p in files:
            try:
                fm, body = self.read_file(p)
            except Exception:
                continue
            title = str(fm.get("title") or p.stem)
            blob = title + " " + body
            hits = sum(blob.lower().count(q.lower()) for q in qs)
            if qs and not hits:
                continue
            rows.append(make_row(title, _excerpt(body, qs), self.name, str(p), score=hits,
                                 meta={"chars": len(body), "suffix": p.suffix.lower(),
                                       "date": _file_date(fm, p),
                                       "tags": _as_list(fm.get("tags"))}))
        rows.sort(key=lambda r: -r["score"])
        return rows[:limit]


def _has_reader(ext):
    if ext == ".docx":
        try:
            import zipfile as _z  # noqa: F401
            return True
        except ImportError:
            return False
    if ext == ".pdf":
        try:
            import pypdf  # noqa: F401
            return True
        except ImportError:
            try:
                import PyPDF2  # noqa: F401
                return True
            except ImportError:
                return False
    return False


def _read_docx(path):
    """docx 就是个 zip，正文在 word/document.xml。不依赖 python-docx。"""
    with zipfile.ZipFile(path) as zf:
        xml = zf.read("word/document.xml").decode("utf-8", "replace")
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab[^>]*/>", "\t", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    import html as _html
    return norm_ws(_html.unescape(text))


def _read_pdf(path):
    try:
        import pypdf
        reader = pypdf.PdfReader(str(path))
    except ImportError:
        import PyPDF2
        reader = PyPDF2.PdfReader(str(path))
    return norm_ws("\n".join((pg.extract_text() or "") for pg in reader.pages))


# ------------------------------------------------------------------ 统一入口
class Hub:
    """把所有可用后端串起来，一次检索跨库混排。"""

    def __init__(self, cfg=None, fetcher=None):
        self.cfg = cfg or _config()
        self.backends = {}
        obs = ObsidianBackend(self.cfg)
        dif = DifyBackend(self.cfg, fetcher)
        ima = ImaBackend(self.cfg)
        fol = FolderBackend(self.cfg)
        for b in (obs, dif, ima, fol):
            self.backends[b.name] = b

    def get(self, name):
        b = self.backends.get(name)
        if b is None:
            raise ValueError(f"未知本地知识库后端 {name}；可用：{', '.join(_BACKENDS)}")
        return b

    def status(self):
        return [self.backends[n].status() for n in _BACKENDS if n in self.backends]

    def ready(self):
        return [s["backend"] for s in self.status() if s.get("ok")]

    def moc(self, tag=None, title="党建资料索引"):
        """仓库索引（Map of Content）只有 Obsidian 谈得上，其它后端没有"仓库"概念。

        没配 Obsidian 时要抛错而不是返回一份空索引——空索引看起来像"仓库里真的没东西"。
        """
        obs = self.backends.get("obsidian")
        if obs is None or not obs.available():
            raise ValueError("Obsidian 未配置：请在 config/local_kb.json 的 obsidian.vaults "
                             "或环境变量 OBSIDIAN_VAULT 里指明仓库路径")
        return obs.moc(tag=tag, title=title)

    def search(self, query, limit=8, backends=None, tag=None):
        """跨库检索。Dify 用向量分数，本地用命中次数，量纲不同，
        所以按后端分组返回而不是硬排序——把两种分数混在一起排是自欺欺人。"""
        out, errors = {}, []
        names = backends or _BACKENDS
        for n in names:
            b = self.backends.get(n)
            if b is None or not b.available():
                continue
            try:
                out[n] = b.search(query, limit=limit, tag=tag) if n == "obsidian" else b.search(query, limit=limit)
            except Exception as e:
                errors.append({"backend": n, "error": f"{type(e).__name__}: {truncate(str(e), 100)}"})
                out[n] = []
        return {"query": query, "by_backend": out, "errors": errors,
                "total": sum(len(v) for v in out.values()),
                "ready": self.ready(), "at": now_cn()}

    def collect_for_topic(self, query, limit=5, backends=None):
        """把跨库结果拍平成一个列表，供生成器当'本地素材'用。"""
        res = self.search(query, limit=limit, backends=backends)
        flat = []
        for n, rows in res["by_backend"].items():
            for r in rows:
                flat.append(dict(r, _backend=n))
        return flat

    def ingest_into_library(self, query=None, limit=20, backends=None, tag=None, min_chars=40):
        """把本地知识库命中的内容作为 source_id='local' 的素材入库。

        入库后就能和党媒抓来的材料一起被 store.search 检索、一起进课件，
        这是"结合本地文档和网站文档制作学习资料"的落点。

        注意入的是**全文**而不是检索摘要——把 300 字的片段当整篇笔记存进素材库，
        后面生成课件就会拿半截话当依据。
        """
        from . import store
        from .models import make_item
        rows = self.collect_for_topic(query or tag, limit=limit, backends=backends)
        saved, skipped = [], []
        seen_fp = {}
        for r in rows:
            backend = self.backends.get(r["_backend"])
            try:
                full = backend.full_text(r["ref"], r) if backend else r["text"]
            except Exception:
                full = r["text"]
            full = norm_ws(full)
            if len(full) < min_chars:
                skipped.append({"title": r["title"], "reason": f"内容仅 {len(full)} 字"})
                continue
            meta = r.get("meta") or {}
            item = make_item(
                url=r["ref"] if r["ref"].startswith("http") else f"local://{r['backend']}/{r['ref']}",
                title=r["title"], content=full,
                source_id="local", source_name=f"本地·{r['backend']}",
                column=r["backend"], origin=r["backend"],
                published=meta.get("date") or "",
                summary=truncate(full, 160), kind="local",
                extra={"backend": r["backend"], "score": r["score"],
                       "ref": r["ref"], "tags": meta.get("tags") or [],
                       "fragment": r["_backend"] == "dify"},
            )
            # 同一个文件常被多个后端各命中一次（Obsidian 仓库同时也在某个本地目录里）。
            # 按 url 去重挡不住这种情况，必须按正文指纹，否则素材库里一份材料存两遍，
            # 生成课件时同一条出处会出现两次，看起来像我们在凑数。
            fp = item["fingerprint"]
            if fp in seen_fp:
                skipped.append({"title": r["title"],
                                "reason": f"内容与已入库的 {seen_fp[fp]} 相同（按正文指纹去重）",
                                "kept": seen_fp[fp]})
                continue
            seen_fp[fp] = item["id"]
            saved.append(store.save_item(item)[0])
        return {"ingested": len(saved), "ids": saved, "skipped": skipped, "query": query or tag}


# ------------------------------------------------------------------ 模块级入口
def hub(cfg=None):
    """新建一次 Hub。不做进程级缓存：配置和环境变量可能在同一会话里被改过，
    缓存会让'刚配好 Obsidian 却仍说没配'这种问题很难查。"""
    return Hub(cfg=cfg)


def status():
    return hub().status()


def ready():
    return hub().ready()


def search(query, limit=8, backends=None, tag=None):
    return hub().search(query, limit=limit, backends=backends, tag=tag)


def ingest(query=None, limit=20, backends=None, tag=None):
    """检索本地知识库并把命中的全文落进素材库。

    返回里带 `ids`，可以直接喂给 outline.build_outline(item_ids=...)，
    这样"本地文档 + 党媒文档"就在同一份材料里合流了。
    """
    return hub().ingest_into_library(query=query, limit=limit, backends=backends, tag=tag)
