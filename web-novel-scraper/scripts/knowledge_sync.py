#!/usr/bin/env python3
"""
知识库同步模块 - 支持将小说信息同步到国内主流知识库

支持的适配器：
- ImaAdapter：腾讯 ima 知识库（笔记创建 → 知识库关联）
- DifyAdapter：Dify Knowledge API（文档创建/更新 → 语义检索）
- LocalKnowledgeAdapter：本地知识库（Markdown + JSON 索引）

零 pip 依赖：使用 urllib 实现 HTTP 请求。

v2.2.0 新增：知识库同步功能
"""
import sys
sys.dont_write_bytecode = True  # 禁止生成 .pyc/__pycache__（交付防护）

import hashlib
import json
import os
import re
import time
import urllib.request
import urllib.error
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol

# ── 路径配置 ──
BASE_DIR = Path(__file__).resolve().parent.parent
KB_INDEX_PATH = BASE_DIR / "knowledge_base" / "_index.json"  # v2.2.0: 避免三级嵌套
KB_SYNC_LOG_PATH = BASE_DIR / "data" / "knowledge_sync_log.json"
KB_CONFIG_PATH = BASE_DIR / "data" / "kb_config.json"


# ── 数据结构 ──
@dataclass
class KnowledgeNote:
    """知识库笔记"""
    title: str
    content: str
    source: str = "web-novel-scraper"
    tags: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    created_at: str = ""

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class KnowledgeBaseError(Exception):
    """知识库操作错误"""
    pass


# ── HTTP 工具（零依赖）──
def http_post(url: str, json_body: Dict = None, headers: Dict = None,
              timeout: int = 30, retries: int = 2) -> Optional[Any]:
    """发送 POST 请求，返回响应对象"""
    headers = headers or {}
    headers.setdefault("Content-Type", "application/json")
    data = json.dumps(json_body or {}).encode("utf-8") if json_body else None

    for attempt in range(retries + 1):
        if attempt > 0:
            time.sleep(1.5 * attempt)
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            ctx = urllib.request.HTTPSHandler()
            opener = urllib.request.build_opener(ctx)
            resp = opener.open(req, timeout=timeout)
            return resp
        except urllib.error.HTTPError as e:
            if attempt == retries:
                raise KnowledgeBaseError(f"HTTP {e.code}: {e.reason} ({url[:80]})")
        except urllib.error.URLError as e:
            if attempt == retries:
                raise KnowledgeBaseError(f"连接失败: {e.reason} ({url[:80]})")
        except Exception as e:
            if attempt == retries:
                raise KnowledgeBaseError(f"请求异常: {str(e)[:60]} ({url[:80]})")
    return None


def http_get(url: str, headers: Dict = None, timeout: int = 30) -> Optional[Any]:
    """发送 GET 请求"""
    headers = headers or {}
    try:
        req = urllib.request.Request(url, headers=headers)
        ctx = urllib.request.HTTPSHandler()
        opener = urllib.request.build_opener(ctx)
        return opener.open(req, timeout=timeout)
    except Exception as e:
        raise KnowledgeBaseError(f"GET 失败: {str(e)[:60]} ({url[:80]})")


def parse_json_response(resp) -> Dict:
    """解析 JSON 响应"""
    if resp is None:
        return {}
    try:
        raw = resp.read()
        return json.loads(raw.decode("utf-8"))
    except Exception as e:
        raise KnowledgeBaseError(f"JSON 解析失败: {str(e)[:60]}")


# ── 配置加载 ──
def load_kb_config() -> Dict:
    """加载知识库配置"""
    if KB_CONFIG_PATH.exists():
        try:
            return json.loads(KB_CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_kb_config(config: Dict):
    """保存知识库配置"""
    KB_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    KB_CONFIG_PATH.write_text(json.dumps(config, ensure_ascii=False, indent=2),
                              encoding="utf-8")


# ── 检索辅助（v2.3.0：全文检索片段） ──
_EXCERPT_LEN = 600


def _excerpt(content: str, limit: int = _EXCERPT_LEN) -> str:
    """压缩正文为检索用摘要（去多余空白，保留前 limit 字）"""
    text = re.sub(r"\s+", " ", content or "").strip()
    return text[:limit]


def _snippet(excerpt: str, excerpt_lower: str, query_lower: str, radius: int = 40) -> str:
    """在摘要中截取命中片段（query 前后各 radius 字），未命中返回摘要开头"""
    if not excerpt:
        return ""
    pos = excerpt_lower.find(query_lower) if query_lower else -1
    if pos < 0:
        return excerpt[:radius * 2]
    start = max(0, pos - radius)
    end = min(len(excerpt), pos + len(query_lower) + radius)
    return ("…" if start > 0 else "") + excerpt[start:end] + ("…" if end < len(excerpt) else "")


def _resolve_tags(novel_info: Dict) -> List[str]:
    """笔记标签（v2.3.0：真正读取 kb_novel_tags 配置，此前该配置项从未生效）"""
    raw = "网文,小说"
    try:
        import config as _cfg
        raw = _cfg.get("kb_novel_tags") or raw
    except Exception:
        pass
    tags = [t.strip() for t in str(raw).split(",") if t.strip()]
    for extra in (novel_info.get("platform", ""), novel_info.get("author", "")):
        if extra and extra not in tags:
            tags.append(extra)
    return tags


# ── 适配器基类 ──
class KnowledgeAdapter(Protocol):
    """知识库适配器接口"""
    name: str

    def available(self) -> bool:
        """检查适配器是否可用（凭证已配置）"""
        ...

    def push(self, note: KnowledgeNote) -> Dict[str, Any]:
        """推送笔记到知识库"""
        ...

    def search(self, query: str, limit: int = 10) -> List[Dict]:
        """搜索知识库内容"""
        ...


# ── IMA 适配器 ──
class ImaAdapter:
    """腾讯 ima 知识库 OpenAPI 适配器

    端点（POST，Header: ima-openapi-clientid / ima-openapi-apikey）：
      /openapi/note/v1/import_doc        创建笔记（Markdown）
      /openapi/wiki/v1/add_knowledge     关联笔记到知识库（media_type=11）
      /openapi/wiki/v1/search_knowledge  知识库检索
    """

    name = "ima"

    def __init__(self, client_id: str = "", api_key: str = "",
                 base_url: str = "", kb_id: str = "", pace: float = 0.35):
        cfg = load_kb_config().get("ima") or {}
        self.client_id = (client_id or os.environ.get("IMA_CLIENT_ID")
                          or os.environ.get("IMA_OPENAPI_CLIENTID")
                          or cfg.get("client_id", ""))
        self.api_key = (api_key or os.environ.get("IMA_API_KEY")
                        or os.environ.get("IMA_OPENAPI_APIKEY")
                        or cfg.get("api_key", ""))
        self.base_url = (base_url or os.environ.get("IMA_BASE_URL")
                         or cfg.get("base_url") or "https://ima.qq.com").rstrip("/")
        self.kb_id = kb_id or cfg.get("kb_id", "")
        self.kb_name = cfg.get("kb_name", "网文收藏")
        self.pace = pace
        self._last_request = 0.0

        # 凭证文件路径
        cred_dir = Path.home() / ".config" / "ima"
        if not self.client_id:
            cid_file = cred_dir / "client_id"
            if cid_file.exists():
                self.client_id = cid_file.read_text().strip()
        if not self.api_key:
            ak_file = cred_dir / "api_key"
            if ak_file.exists():
                self.api_key = ak_file.read_text().strip()

    def available(self) -> bool:
        return bool(self.client_id and self.api_key)

    def _throttle(self):
        """限频控制"""
        elapsed = time.time() - self._last_request
        if elapsed < self.pace:
            time.sleep(self.pace - elapsed)
        self._last_request = time.time()

    def _post(self, api_path: str, body: Dict) -> Dict:
        """发送请求到 ima API"""
        self._throttle()
        headers = {
            "ima-openapi-clientid": self.client_id,
            "ima-openapi-apikey": self.api_key,
            "ima-openapi-ctx": "skill_version=web-novel-scraper",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        url = f"{self.base_url}/{api_path.lstrip('/')}"
        resp = http_post(url, body, headers, timeout=30, retries=2)
        result = parse_json_response(resp)

        if result.get("code") == 0:
            return result.get("data") or {}
        code = result.get("code", "unknown")
        msg = result.get("msg", "未知错误")

        # 特殊错误码处理
        if code == 20002:
            raise KnowledgeBaseError(f"限频（请稍后重试）: {msg}")
        if code == 20004:
            raise KnowledgeBaseError(f"鉴权失败（检查凭证）: {msg}")
        if code == 100009:
            raise KnowledgeBaseError(f"内容超限（需分块）: {msg}")
        raise KnowledgeBaseError(f"IMA 错误 [{code}]: {msg}")

    def import_doc(self, title: str, content: str, folder_id: str = "") -> str:
        """创建笔记，返回 note_id"""
        body = {"content_format": 1, "title": title, "content": content}
        if folder_id:
            body["folder_id"] = folder_id
        data = self._post("openapi/note/v1/import_doc", body)
        note_id = data.get("note_id", "")
        if not note_id:
            raise KnowledgeBaseError("创建笔记失败：未返回 note_id")
        return note_id

    def append_doc(self, note_id: str, content: str):
        """追加内容到已有笔记"""
        self._post("openapi/note/v1/append_doc", {
            "note_id": note_id, "content": content
        })

    def add_knowledge(self, note_id: str, kb_id: str):
        """关联笔记到知识库"""
        self._post("openapi/wiki/v1/add_knowledge", {
            "kb_id": kb_id, "media_id": note_id, "media_type": 11
        })

    def search_knowledge_base(self, query: str = "") -> List[Dict]:
        """搜索知识库列表"""
        data = self._post("openapi/wiki/v1/search_knowledge_base", {
            "query": query, "cursor": "", "limit": 50
        })
        return data.get("knowledge_base_list") or []

    def search_knowledge(self, kb_id: str, query: str) -> List[Dict]:
        """在指定知识库中搜索"""
        data = self._post("openapi/wiki/v1/search_knowledge", {
            "kb_id": kb_id, "query": query, "cursor": "", "limit": 20
        })
        return data.get("items") or []

    def search_note(self, query: str) -> List[Dict]:
        """搜索笔记"""
        data = self._post("openapi/note/v1/search_note", {
            "query": query, "cursor": "", "limit": 20
        })
        return data.get("notes") or []

    def addable_knowledge_bases(self) -> List[Dict]:
        """获取可添加内容的知识库"""
        kbs = self.search_knowledge_base()
        return [kb for kb in kbs if kb.get("base_type") in ("user", "team")]

    def _resolve_kb_id(self) -> str:
        """解析知识库 ID（支持名称查找）"""
        if self.kb_id:
            return self.kb_id
        kbs = self.search_knowledge_base(self.kb_name)
        for kb in kbs:
            if kb.get("kb_name") == self.kb_name:
                self.kb_id = kb["kb_id"]
                return self.kb_id
        # 找不到用第一个可写的
        addable = self.addable_knowledge_bases()
        if addable:
            self.kb_id = addable[0]["kb_id"]
            return self.kb_id
        return ""  # 无可用知识库，走笔记

    def push(self, note: KnowledgeNote) -> Dict[str, Any]:
        """推送笔记到 IMA"""
        if not self.available():
            raise KnowledgeBaseError(
                "IMA 凭证缺失：请设置 IMA_CLIENT_ID/IMA_API_KEY 环境变量，"
                "或配置 ~/.config/ima/{client_id,api_key}")

        # 内容超长分块
        CHUNK_SIZE = 30000
        content = note.content
        chunks = [content[i:i+CHUNK_SIZE] for i in range(0, len(content), CHUNK_SIZE)]
        if not chunks:
            chunks = [""]

        # 创建笔记
        note_id = self.import_doc(note.title, chunks[0])

        # 追加剩余块
        for chunk in chunks[1:]:
            self.append_doc(note_id, chunk)

        # 关联到知识库
        kb_id = self._resolve_kb_id()
        if kb_id:
            self.add_knowledge(note_id, kb_id)

        return {"note_id": note_id, "kb_id": kb_id, "chunks": len(chunks)}

    def search(self, query: str, limit: int = 10) -> List[Dict]:
        """搜索 IMA 知识库"""
        if not self.available():
            return []
        kb_id = self._resolve_kb_id()
        if not kb_id:
            return self.search_note(query)[:limit]
        return self.search_knowledge(kb_id, query)[:limit]


# ── Dify 适配器 ──
class DifyAdapter:
    """Dify Knowledge API 适配器

    端点（Bearer Token）：
      GET  /v1/datasets                                      知识库列表
      POST /v1/datasets/{id}/document/create-by-text         新增文档
      POST /v1/datasets/{id}/retrieve                        语义检索
    """

    name = "dify"

    def __init__(self, api_key: str = "", base_url: str = "",
                 dataset_id: str = "", dataset_name: str = "网文收藏"):
        cfg = load_kb_config().get("dify") or {}
        self.api_key = api_key or os.environ.get("DIFY_API_KEY") or cfg.get("api_key", "")
        self.base_url = (base_url or os.environ.get("DIFY_BASE_URL")
                         or cfg.get("base_url") or "https://api.dify.ai").rstrip("/")
        self.dataset_id = dataset_id or cfg.get("dataset_id", "")
        self.dataset_name = dataset_name or cfg.get("dataset_name", "网文收藏")

    def available(self) -> bool:
        return bool(self.api_key)

    def _headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"}

    def _resolve_dataset(self) -> str:
        """查找或创建 dataset"""
        if self.dataset_id:
            return self.dataset_id

        # 列出所有 dataset
        resp = http_get(f"{self.base_url}/v1/datasets?limit=100", self._headers())
        data = parse_json_response(resp)
        for ds in (data.get("data") or []):
            if ds.get("name") == self.dataset_name:
                self.dataset_id = ds["id"]
                return self.dataset_id

        # 创建新 dataset
        resp = http_post(f"{self.base_url}/v1/datasets",
                         {"name": self.dataset_name, "indexing_technique": "high_quality"},
                         self._headers())
        result = parse_json_response(resp)
        self.dataset_id = result.get("id", "")
        if not self.dataset_id:
            raise KnowledgeBaseError(f"创建 Dify 知识库失败: {result}")
        return self.dataset_id

    def _find_document(self, dataset_id: str, name: str) -> str:
        """查找同名文档"""
        resp = http_get(
            f"{self.base_url}/v1/datasets/{dataset_id}/documents?keyword={name}&limit=20",
            self._headers())
        data = parse_json_response(resp)
        for d in (data.get("data") or []):
            if d.get("name") == name:
                return d.get("id", "")
        return ""

    def push(self, note: KnowledgeNote) -> Dict[str, Any]:
        """推送文档到 Dify"""
        if not self.available():
            raise KnowledgeBaseError("Dify API Key 缺失：请设置 DIFY_API_KEY 环境变量")

        ds = self._resolve_dataset()
        name = note.title[:80]
        doc_id = self._find_document(ds, name)

        body = {
            "name": name,
            "text": note.content,
            "indexing_technique": "high_quality",
            "process_rule": {"mode": "automatic"}
        }

        if doc_id:
            # 更新已有文档
            resp = http_post(
                f"{self.base_url}/v1/datasets/{ds}/documents/{doc_id}/update-by-text",
                body, self._headers())
        else:
            # 创建新文档
            resp = http_post(
                f"{self.base_url}/v1/datasets/{ds}/document/create-by-text",
                body, self._headers())

        result = parse_json_response(resp)
        return {"dataset_id": ds, "document_id": doc_id or result.get("document", {}).get("id", "")}

    def search(self, query: str, limit: int = 10) -> List[Dict]:
        """语义检索"""
        if not self.available():
            return []
        ds = self._resolve_dataset()
        resp = http_post(f"{self.base_url}/v1/datasets/{ds}/retrieve",
                         {"query": query, "top_k": limit}, self._headers())
        data = parse_json_response(resp)
        return data.get("records") or []


# ── 本地知识库适配器 ──
class LocalKnowledgeAdapter:
    """本地文件知识库（Markdown + JSON 索引）"""

    name = "local"

    def __init__(self, base_dir: str = ""):
        cfg = load_kb_config().get("local") or {}
        self.base_dir = Path(base_dir or cfg.get("base_dir", "")
                             or str(BASE_DIR / "knowledge_base"))  # v2.2.0: 避免三级嵌套
        self.index_path = self.base_dir / "_index.json"
        self._index = None

    def available(self) -> bool:
        return True  # 本地总是可用

    def _load_index(self) -> Dict:
        """加载索引"""
        if self._index is not None:
            return self._index
        if self.index_path.exists():
            try:
                self._index = json.loads(self.index_path.read_text(encoding="utf-8"))
            except Exception:
                self._index = {"notes": {}, "version": 1}
        else:
            self._index = {"notes": {}, "version": 1}
        return self._index

    def _save_index(self):
        """保存索引"""
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.index_path.write_text(
            json.dumps(self._index, ensure_ascii=False, indent=2), encoding="utf-8")

    def push(self, note: KnowledgeNote) -> Dict[str, Any]:
        """保存笔记到本地（同一标题幂等覆盖，v2.3.0 改为标题哈希归档）"""
        self.base_dir.mkdir(parents=True, exist_ok=True)

        # 生成安全文件名
        safe_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', note.title)
        safe_name = re.sub(r'\s+', ' ', safe_name).strip()[:50] or "untitled"

        # v2.3.0：归档键用「标题哈希」，同一笔记反复同步只覆盖同一份文件；
        # 旧实现用内容哈希，正文一更新就多一份重复笔记，追更后博客迅速膨胀。
        title_hash = hashlib.md5(note.title.encode("utf-8")).hexdigest()[:12]
        content_hash = hashlib.md5(note.content.encode("utf-8")).hexdigest()[:12]
        file_name = f"{safe_name}_{title_hash}.md"
        file_path = self.base_dir / file_name

        # 生成 Markdown
        md_content = f"""---
title: {note.title}
source: {note.source}
tags: {', '.join(note.tags)}
created_at: {note.created_at}
content_hash: {content_hash}
---

# {note.title}

{note.content}
"""
        file_path.write_text(md_content, encoding="utf-8")

        # 更新索引（v2.3.0：额外存 excerpt 支持正文全文检索）
        index = self._load_index()
        note_key = f"{safe_name}_{title_hash}"
        index["notes"][note_key] = {
            "title": note.title,
            "file": file_name,
            "tags": note.tags,
            "source": note.source,
            "created_at": note.created_at,
            "content_hash": content_hash,
            "excerpt": _excerpt(note.content),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        self._save_index()

        return {"file": str(file_path), "key": note_key}

    def _read_file_text(self, file_name: str) -> str:
        try:
            return (self.base_dir / file_name).read_text(encoding="utf-8")
        except OSError:
            return ""

    def search(self, query: str, limit: int = 10) -> List[Dict]:
        """本地搜索（v2.3.0：标题 + 正文全文，按相关度排序并返回命中片段）

        旧版只匹配标题/文件名，找"某个情节出自哪章"完全搜不到；现在索引里存
        excerpt，且缺失时回读 .md 原文，命中正文也能返回。
        """
        index = self._load_index()
        q = (query or "").strip().lower()
        if not q:
            return []

        scored = []
        for key, info in index.get("notes", {}).items():
            title = (info.get("title") or "").lower()
            excerpt = info.get("excerpt")
            if excerpt is None:
                excerpt = _excerpt(self._read_file_text(info.get("file", "")))
                info["excerpt"] = excerpt
            excerpt_l = (excerpt or "").lower()

            if q in title:
                score = 1.0
            elif q in key.lower():
                score = 0.90
            elif q in excerpt_l:
                score = 0.60
            else:
                # 兜底：索引里没有正文（老数据），回读文件全文
                full = self._read_file_text(info.get("file", "")).lower()
                if q and q in full:
                    score = 0.50
                    excerpt_l = full
                else:
                    continue
            scored.append((score, info.get("updated_at", ""), key, info, excerpt, excerpt_l))

        if not scored and self.base_dir.exists():
            for md_file in self.base_dir.glob("*.md"):
                if q in md_file.stem.lower():
                    scored.append((0.40, "", md_file.stem, {
                        "title": md_file.stem, "file": md_file.name, "source": "local",
                    }, "", ""))

        scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
        results = []
        for score, _upd, key, info, excerpt, excerpt_l in scored[:limit]:
            results.append({
                **info,
                "key": key,
                "score": round(score, 2),
                "snippet": _snippet(excerpt, excerpt_l, q),
            })
        return results

    def list_all(self) -> List[Dict]:
        """列出所有笔记"""
        index = self._load_index()
        return [{"key": k, **v} for k, v in index.get("notes", {}).items()]


# ── 同步日志 ──
def log_sync(action: str, adapter: str, title: str, result: Dict, error: str = ""):
    """记录同步日志"""
    log_entry = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "action": action,
        "adapter": adapter,
        "title": title,
        "result": result,
        "error": error,
    }

    logs = []
    if KB_SYNC_LOG_PATH.exists():
        try:
            logs = json.loads(KB_SYNC_LOG_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass

    logs.append(log_entry)
    # 保留最近 200 条
    logs = logs[-200:]

    KB_SYNC_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    KB_SYNC_LOG_PATH.write_text(json.dumps(logs, ensure_ascii=False, indent=2),
                                encoding="utf-8")


# ── 同步管理器 ──
class KnowledgeSyncManager:
    """知识库同步管理器"""

    def __init__(self, adapters: List[str] = None):
        self._adapters = {}
        self._init_adapters(adapters)

    def _init_adapters(self, adapter_names: List[str] = None):
        """初始化适配器"""
        all_adapters = {
            "ima": ImaAdapter,
            "dify": DifyAdapter,
            "local": LocalKnowledgeAdapter,
        }

        if adapter_names is None:
            adapter_names = list(all_adapters.keys())

        for name in adapter_names:
            cls = all_adapters.get(name)
            if cls:
                try:
                    adapter = cls()
                    self._adapters[name] = adapter
                except Exception as e:
                    print(f"⚠️ 初始化 {name} 适配器失败: {e}")

    def get_adapter(self, name: str) -> Optional[KnowledgeAdapter]:
        """获取指定适配器"""
        return self._adapters.get(name)

    def list_adapters(self) -> Dict[str, bool]:
        """列出所有适配器及其可用状态"""
        return {name: adapter.available() for name, adapter in self._adapters.items()}

    def sync_novel(self, novel_info: Dict, chapters: List[Dict] = None,
                   target: str = "all") -> Dict[str, Any]:
        """同步小说信息到知识库

        Args:
            novel_info: 小说元信息（title, author, description 等）
            chapters: 章节列表（可选）
            target: 目标适配器（all/ima/dify/local）

        Returns:
            同步结果字典
        """
        # 构建笔记内容
        content = self._build_novel_content(novel_info, chapters)
        note = KnowledgeNote(
            title=f"《{novel_info.get('title', '未知')}》- {novel_info.get('author', '未知')}",
            content=content,
            tags=_resolve_tags(novel_info),
            metadata={
                "novel_id": novel_info.get("id"),
                "platform": novel_info.get("platform"),
                "total_chapters": novel_info.get("total_chapters", 0),
                "total_words": novel_info.get("total_words", 0),
            }
        )

        results = {}
        adapters = self._get_target_adapters(target)

        for name, adapter in adapters.items():
            try:
                result = adapter.push(note)
                results[name] = {"success": True, "result": result}
                log_sync("push", name, note.title, result)
                print(f"✅ {name}: 同步成功")
            except Exception as e:
                results[name] = {"success": False, "error": str(e)}
                log_sync("push", name, note.title, {}, str(e))
                print(f"❌ {name}: {e}")

        return results

    def sync_chapter(self, novel_title: str, chapter: Dict,
                     target: str = "all") -> Dict[str, Any]:
        """同步单个章节到知识库"""
        note = KnowledgeNote(
            title=f"《{novel_title}》第{chapter.get('chapter_num', '?')}章 {chapter.get('title', '')}",
            content=chapter.get("content", ""),
            tags=["小说章节", novel_title],
            metadata={
                "chapter_num": chapter.get("chapter_num"),
                "word_count": chapter.get("word_count", 0),
            }
        )

        results = {}
        adapters = self._get_target_adapters(target)

        for name, adapter in adapters.items():
            try:
                result = adapter.push(note)
                results[name] = {"success": True, "result": result}
                log_sync("push_chapter", name, note.title, result)
            except Exception as e:
                results[name] = {"success": False, "error": str(e)}
                log_sync("push_chapter", name, note.title, {}, str(e))

        return results

    def search(self, query: str, target: str = "all", limit: int = 10) -> Dict[str, List]:
        """搜索知识库"""
        results = {}
        adapters = self._get_target_adapters(target)

        for name, adapter in adapters.items():
            try:
                items = adapter.search(query, limit)
                results[name] = items
            except Exception as e:
                results[name] = []
                print(f"⚠️ {name} 搜索失败: {e}")

        return results

    def _build_novel_content(self, novel_info: Dict, chapters: List[Dict] = None) -> str:
        """构建小说 Markdown 内容（v2.3.0：章节带 content 时同步正文）"""
        lines = [
            f"## 基本信息",
            f"- **书名**: {novel_info.get('title', '未知')}",
            f"- **作者**: {novel_info.get('author', '未知')}",
            f"- **平台**: {novel_info.get('platform', '未知')}",
            f"- **状态**: {novel_info.get('status', '连载中')}",
            f"- **总章数**: {novel_info.get('total_chapters', 0)}",
            f"- **总字数**: {novel_info.get('total_words', 0):,}",
            f"- **更新时间**: {novel_info.get('updated_at', '')}",
            "",
        ]

        if novel_info.get("description"):
            lines.extend([
                "## 简介",
                novel_info["description"],
                "",
            ])

        if chapters:
            lines.extend([
                f"## 章节列表（前 {min(len(chapters), 50)} 章）",
                "",
            ])
            for ch in chapters[:50]:
                lines.append(f"- 第{ch.get('chapter_num', '?')}章 {ch.get('title', '')}")
            lines.append("")

            # 带正文的章节（--with-content）：让知识库可检索剧情，而非只有目录
            with_content = [ch for ch in chapters if ch.get("content")]
            if with_content:
                lines.append(f"## 章节正文（{len(with_content)} 章）")
                lines.append("")
                for ch in with_content:
                    lines.append(f"### 第{ch.get('chapter_num', '?')}章 {ch.get('title', '')}")
                    lines.append("")
                    lines.append((ch.get("content") or "").strip())
                    lines.append("")

        return "\n".join(lines)

    def _get_target_adapters(self, target: str) -> Dict[str, KnowledgeAdapter]:
        """获取目标适配器"""
        if target == "all":
            return {n: a for n, a in self._adapters.items() if a.available()}
        adapter = self._adapters.get(target)
        if adapter and adapter.available():
            return {target: adapter}
        return {}


# ── CLI 探针 ──
def probe_adapters():
    """测试所有适配器可用性"""
    manager = KnowledgeSyncManager()
    print("🔍 知识库适配器状态：\n")

    for name, available in manager.list_adapters().items():
        status = "✅ 可用" if available else "❌ 未配置"
        print(f"  {name:12} {status}")

    # 显示配置提示
    print("\n💡 配置方法：")
    print("  IMA:   设置环境变量 IMA_CLIENT_ID/IMA_API_KEY 或 ~/.config/ima/{client_id,api_key}")
    print("  Dify:  设置环境变量 DIFY_API_KEY")
    print("  Local: 默认可用，数据存储在 knowledge_base/（支持正文全文检索）")


if __name__ == "__main__":
    probe_adapters()
