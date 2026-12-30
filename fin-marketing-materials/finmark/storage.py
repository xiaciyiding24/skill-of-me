"""存储层：SQLite 索引 + 元数据与已下载资产文件归档。

目录约定：
  materials/<机构类型>/<机构>/<YYYY-MM>/<标题>-<fp8>.json   元数据卡（local_path）
  materials/<机构类型>/<机构>/<YYYY-MM>/files/<fp8>/<文件名>  下载资产（local_files / extra.assets）
"""
from __future__ import annotations

import json
import mimetypes
import os
import re
import sqlite3
import threading
from pathlib import Path

from .models import Material, InstitutionType

SCHEMA = """
CREATE TABLE IF NOT EXISTS materials (
    fingerprint   TEXT PRIMARY KEY,
    content_hash  TEXT,
    title         TEXT NOT NULL,
    url           TEXT NOT NULL,
    institution   TEXT NOT NULL,
    institution_type TEXT NOT NULL,
    channel       TEXT NOT NULL,
    material_type TEXT NOT NULL,
    material_form TEXT NOT NULL,
    publish_date  TEXT,
    collected_at  TEXT NOT NULL,
    summary       TEXT,
    local_path    TEXT,
    tags          TEXT,
    status        TEXT DEFAULT 'ok',
    error         TEXT,
    payload       TEXT
);
CREATE INDEX IF NOT EXISTS idx_inst ON materials(institution);
CREATE INDEX IF NOT EXISTS idx_itype ON materials(institution_type);
CREATE INDEX IF NOT EXISTS idx_mtype ON materials(material_type);
CREATE INDEX IF NOT EXISTS idx_pdate ON materials(publish_date);
"""

_ILLEGAL = re.compile(r'[\\/:*?"<>|\r\n\t\x00-\x1f]+')
_WIN_RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$", re.I)
_EXT_SANITIZE = re.compile(r"[^a-zA-Z0-9]")


def safe_filename(name: str, max_len: int = 80) -> str:
    name = _ILLEGAL.sub("_", (name or "").strip()).strip(" .")
    if _WIN_RESERVED.match(name):
        name = "_" + name
    return (name[:max_len].rstrip(" .") or "untitled")


def normalize_ext(ext: str = "", mime: str = "", name_hint: str = "") -> str:
    """推导安全的文件扩展名（带点）。"""
    for candidate in (ext, Path(name_hint or "").suffix):
        c = (candidate or "").strip().lower()
        if c.startswith("."):
            c = c[1:]
        c = _EXT_SANITIZE.sub("", c)
        if c and c not in ("bin", "dat") and len(c) <= 8:
            return "." + c
    if mime:
        guess = mimetypes.guess_extension(mime.split(";")[0].strip().lower())
        if guess:
            return ".jpg" if guess == ".jpe" else guess
    return ".bin"


class Storage:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "materials").mkdir(exist_ok=True)
        self.db_path = self.root / "index.db"
        self.conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        self.conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self.conn.executescript(SCHEMA)
            try:
                self.conn.execute("PRAGMA journal_mode=WAL")
            except sqlite3.Error:
                pass
            self.conn.commit()

    def close(self):
        with self._lock:
            self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    # ---------------- 写入 ----------------
    def add(self, m: Material) -> bool:
        """入库；URL 指纹重复返回 False。"""
        with self._lock:
            try:
                self.conn.execute(
                    """INSERT INTO materials
                       (fingerprint, content_hash, title, url, institution, institution_type,
                        channel, material_type, material_form, publish_date, collected_at,
                        summary, local_path, tags, status, error, payload)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (m.fingerprint, m.content_hash, m.title, m.url, m.institution,
                     m.institution_type, m.channel, m.material_type, m.material_form,
                     m.publish_date, m.collected_at, m.summary, m.local_path,
                     json.dumps(m.tags, ensure_ascii=False), m.status, m.error,
                     json.dumps(m.to_dict(), ensure_ascii=False)),
                )
                self.conn.commit()
                return True
            except sqlite3.IntegrityError:
                return False

    def update(self, m: Material) -> bool:
        """按 fingerprint 原地更新已有记录；不存在时返回 False。"""
        with self._lock:
            cur = self.conn.execute(
                """UPDATE materials SET content_hash=?, title=?, url=?, institution=?,
                   institution_type=?, channel=?, material_type=?, material_form=?,
                   publish_date=?, summary=?, local_path=?, tags=?, status=?, error=?, payload=?
                   WHERE fingerprint=?""",
                (m.content_hash, m.title, m.url, m.institution, m.institution_type,
                 m.channel, m.material_type, m.material_form, m.publish_date, m.summary,
                 m.local_path, json.dumps(m.tags, ensure_ascii=False), m.status, m.error,
                 json.dumps(m.to_dict(), ensure_ascii=False), m.fingerprint))
            self.conn.commit()
            return cur.rowcount > 0

    def exists(self, fingerprint: str) -> bool:
        row = self.conn.execute("SELECT 1 FROM materials WHERE fingerprint=?",
                                (fingerprint,)).fetchone()
        return row is not None

    def exists_content(self, content_hash: str) -> bool:
        row = self.conn.execute("SELECT 1 FROM materials WHERE content_hash=? LIMIT 1",
                                (content_hash,)).fetchone()
        return row is not None

    def get(self, fingerprint: str) -> Material | None:
        row = self.conn.execute("SELECT payload FROM materials WHERE fingerprint=?",
                                (fingerprint,)).fetchone()
        return Material.from_dict(json.loads(row["payload"])) if row else None

    # ---------------- 归档 ----------------
    def archive_dir(self, m: Material) -> Path:
        month = (m.publish_date or m.collected_at or "0000")[:7].replace("/", "-")
        safe_month = month if re.match(r"^\d{4}-\d{2}$", month) else "unknown"
        return (Path("materials") / m.institution_type / safe_filename(m.institution, 40)
                / safe_month)

    def archive_path(self, m: Material, ext: str = ".json") -> Path:
        """归档路径：materials/<机构类型>/<机构>/<YYYY-MM>/<标题>-<指纹前8位>.<ext>

        追加指纹短码避免同月同名素材互相覆盖；目录层级保持向后兼容。
        """
        ext_n = normalize_ext(ext)
        fname = f"{safe_filename(m.title)}-{m.fingerprint[:8]}{ext_n}"
        return self.archive_dir(m) / fname

    def asset_dir(self, m: Material) -> Path:
        """单条素材下载资产的归档目录（相对 storage.root）。"""
        return self.archive_dir(m) / "files" / m.fingerprint[:8]

    def save_asset(self, m: Material, content: bytes, ext: str = "",
                   kind: str = "file", source_url: str = "", mime: str = "",
                   name_hint: str = "") -> str:
        """写入下载/导入的文件资产并回写索引（不改 local_path，避免覆盖元数据卡路径）。

        Returns: 相对 storage.root 的 posix 路径。
        """
        ext_n = normalize_ext(ext, mime=mime, name_hint=name_hint)
        stem_src = Path(name_hint).stem if name_hint else kind
        stem = safe_filename(stem_src or kind, 60)
        rel_dir = self.asset_dir(m)
        fname = stem + ext_n
        rel = rel_dir / fname
        abs_p = self.root / rel

        # 同名但来源 URL 不同：追加序号避免覆盖同素材的不同图片
        existing_urls = {a.get("local_path"): a.get("url")
                         for a in (m.extra.get("assets") or []) if a.get("local_path")}
        idx = 2
        while (str(rel).replace("\\", "/") in existing_urls
               and existing_urls[str(rel).replace("\\", "/")] != source_url):
            fname = f"{stem}_{idx}{ext_n}"
            rel = rel_dir / fname
            abs_p = self.root / rel
            idx += 1

        abs_p.parent.mkdir(parents=True, exist_ok=True)
        abs_p.write_bytes(content or b"")
        posix = rel.as_posix()
        if posix not in m.local_files:
            m.local_files.append(posix)
        assets = m.extra.setdefault("assets", [])
        assets.append({
            "url": source_url or "", "local_path": posix, "kind": kind,
            "bytes": len(content or b""), "mime": mime or "", "status": "ok", "error": "",
        })
        self.update(m)
        return posix

    def record_asset_error(self, m: Material, source_url: str, kind: str,
                           message: str, asset_kind: str = "file") -> None:
        """记录单个资产下载失败（不改变素材本身 status，保留元数据参与统计）。"""
        m.extra.setdefault("assets", []).append({
            "url": source_url or "", "local_path": "", "kind": asset_kind,
            "bytes": 0, "mime": "", "status": "error",
            "error": f"{kind}: {str(message)[:200]}",
        })
        self.update(m)

    def save_meta(self, m: Material) -> str:
        rel = self.archive_path(m, ".json")
        m.local_path = rel.as_posix()
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(m.to_dict(), ensure_ascii=False, indent=2),
                     encoding="utf-8")
        self.update(m)
        return m.local_path

    def save_body(self, m: Material, content: bytes, ext: str = ".html") -> str:
        """兼容旧接口：保存正文文件并更新 local_path；同时登记到 local_files。"""
        rel = self.archive_path(m, ext)
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
        m.local_path = str(rel).replace("\\", "/")
        if m.local_path not in m.local_files:
            m.local_files.append(m.local_path)
        self.update(m)
        return m.local_path

    # ---------------- 查询 ----------------
    def query(self, institution_type=None, institution=None, material_type=None,
              channel=None, since=None, until=None, status="ok", limit=1000) -> list:
        sql = "SELECT payload FROM materials WHERE 1=1"
        args = []
        if status:
            sql += " AND status=?"; args.append(status)
        if institution_type:
            sql += " AND institution_type=?"; args.append(institution_type)
        if institution:
            sql += " AND institution=?"; args.append(institution)
        if material_type:
            sql += " AND material_type=?"; args.append(material_type)
        if channel:
            sql += " AND channel=?"; args.append(channel)
        if since:
            sql += " AND publish_date>=?"; args.append(since)
        if until:
            sql += " AND publish_date<=?"; args.append(until)
        sql += " ORDER BY publish_date DESC, collected_at DESC LIMIT ?"
        args.append(limit)
        return [Material.from_dict(json.loads(r["payload"]))
                for r in self.conn.execute(sql, args)]

    def iter_all(self, status=None):
        sql = "SELECT payload FROM materials"
        args = []
        if status:
            sql += " WHERE status=?"; args.append(status)
        rows = self.conn.execute(sql, args).fetchall()
        for r in rows:
            yield Material.from_dict(json.loads(r["payload"]))

    def count(self, status="ok") -> int:
        if status:
            return self.conn.execute(
                "SELECT COUNT(*) c FROM materials WHERE status=?", (status,)).fetchone()["c"]
        return self.conn.execute("SELECT COUNT(*) c FROM materials").fetchone()["c"]

    def distinct(self, field_name: str) -> list:
        allowed = {"institution", "institution_type", "channel", "material_type",
                   "material_form", "publish_date"}
        if field_name not in allowed:
            raise ValueError(f"不允许的字段: {field_name}")
        rows = self.conn.execute(
            f"SELECT DISTINCT {field_name} v FROM materials WHERE status='ok'").fetchall()
        return sorted(r["v"] for r in rows if r["v"])

    def type_label(self, type_value: str) -> str:
        return InstitutionType(type_value).label
