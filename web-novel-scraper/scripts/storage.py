#!/usr/bin/env python3
"""
存储层 - 数据库与正文文件管理

负责 novels / chapters / settings 三张表的 CRUD，以及章节正文的文件落盘。
所有章节正文以独立 .txt 文件存储于 output_dir/<书名>/chapters/ 下，
数据库只记录相对路径（相对 output_dir），避免 DB 膨胀并支持断点续传。
"""
import sys
sys.dont_write_bytecode = True  # 禁止生成 .pyc/__pycache__（交付防护）

import sqlite3
import re
from pathlib import Path
from datetime import datetime

# ── 路径配置 ──
BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "data" / "novel_center.db"
DEFAULT_OUTPUT_DIR = Path.home() / "Novels"


# ── 工具：安全文件名 ──
def safe_filename(name: str, max_len: int = 50) -> str:
    """清理文件名中的非法字符，保留可读性"""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(name))
    name = re.sub(r'\s+', ' ', name).strip().strip('.')
    return (name or "untitled")[:max_len]


# ── 数据库连接与迁移 ──
_CONN: sqlite3.Connection | None = None


def get_db() -> sqlite3.Connection:
    """获取数据库连接，首次运行自动建表，旧库自动迁移。

    v2.1.0 性能优化：进程内复用单一连接（WAL 模式安全），避免每次操作都重开连接、
    重跑 PRAGMA/建表检查。爬 100 章时连接开销从 ~500 次降到 1 次。
    """
    global _CONN
    if _CONN is not None:
        try:
            _CONN.execute("SELECT 1")
            return _CONN
        except sqlite3.Error:
            _CONN = None
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    is_new = not DB_PATH.exists()
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    _init_tables(conn)
    _migrate_schema(conn)
    _CONN = conn
    if is_new:
        print(f"📦 首次运行，已创建数据库: {DB_PATH}")
    return conn


def reset_connection():
    """关闭缓存连接并重置（供测试/路径切换使用）"""
    global _CONN
    if _CONN is not None:
        try:
            _CONN.close()
        except Exception:
            pass
        _CONN = None


def _init_tables(conn):
    """建表（首次创建使用完整 schema，含 v2.0 新字段）"""
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS novels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL, author TEXT, platform TEXT,
            url TEXT UNIQUE, status TEXT DEFAULT '连载中',
            total_chapters INTEGER DEFAULT 0, total_words INTEGER DEFAULT 0,
            description TEXT, is_tracking INTEGER DEFAULT 1,
            source_site TEXT,
            catalog_url TEXT,
            last_crawled_chapter REAL DEFAULT 0,
            last_read_chapter REAL DEFAULT 0,
            cover_url TEXT,
            created_at TEXT DEFAULT (datetime('now','localtime')),
            updated_at TEXT DEFAULT (datetime('now','localtime'))
        );
        CREATE TABLE IF NOT EXISTS chapters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            novel_id INTEGER REFERENCES novels(id) ON DELETE CASCADE,
            title TEXT, chapter_num REAL, url TEXT UNIQUE,
            is_downloaded INTEGER DEFAULT 0,
            is_read INTEGER DEFAULT 0,
            is_listened INTEGER DEFAULT 0,
            file_path TEXT,
            content_path TEXT,
            word_count INTEGER DEFAULT 0,
            crawled_at TEXT,
            audio_path TEXT,
            created_at TEXT DEFAULT (datetime('now','localtime'))
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY, value TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_chapters_novel ON chapters(novel_id, chapter_num);
    """)
    conn.commit()


def _column_exists(conn, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(r["name"] == column for r in rows)


def _migrate_schema(conn):
    """旧库迁移：补齐 v2.0 新字段，幂等可重入"""
    # novels 表新字段
    for col, ddl in [
        ("source_site", "TEXT"),
        ("catalog_url", "TEXT"),
        ("last_crawled_chapter", "REAL DEFAULT 0"),
        ("last_read_chapter", "REAL DEFAULT 0"),
        ("cover_url", "TEXT"),
    ]:
        if not _column_exists(conn, "novels", col):
            try:
                conn.execute(f"ALTER TABLE novels ADD COLUMN {col} {ddl}")
            except sqlite3.OperationalError:
                pass
    # chapters 表新字段
    for col, ddl in [
        ("content_path", "TEXT"),
        ("word_count", "INTEGER DEFAULT 0"),
        ("crawled_at", "TEXT"),
        ("audio_path", "TEXT"),
    ]:
        if not _column_exists(conn, "chapters", col):
            try:
                conn.execute(f"ALTER TABLE chapters ADD COLUMN {col} {ddl}")
            except sqlite3.OperationalError:
                pass
    # 旧 file_path 列迁移到 content_path
    if _column_exists(conn, "chapters", "file_path"):
        conn.execute(
            "UPDATE chapters SET content_path = file_path "
            "WHERE content_path IS NULL AND file_path IS NOT NULL"
        )
    conn.commit()


# ── settings 表底层读写 ──
def get_setting(key: str, default=None):
    conn = get_db()
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: str):
    conn = get_db()
    conn.execute(
        "INSERT OR REPLACE INTO settings(key, value) VALUES(?, ?)",
        (key, str(value))
    )
    conn.commit()


def get_output_dir() -> Path:
    """获取输出目录（从配置读取，默认 ~/Novels）"""
    val = get_setting("output_dir")
    return Path(val) if val else DEFAULT_OUTPUT_DIR


# ── 小说 CRUD ──
def get_novel(book_kw):
    """按书名关键词模糊查找小说（取最近更新的一个）"""
    conn = get_db()
    return conn.execute(
        "SELECT * FROM novels WHERE title LIKE ? ORDER BY updated_at DESC",
        (f"%{book_kw}%",)
    ).fetchone()


def get_novel_by_id(novel_id):
    conn = get_db()
    return conn.execute("SELECT * FROM novels WHERE id=?", (novel_id,)).fetchone()


def get_novel_by_url(url):
    """按 URL 查找小说（v2.3.0：修复 listen 用书名片段反查失败/关掉共享连接的问题）。

    依次尝试：精确匹配 → 忽略结尾斜杠 → 前缀包含（阅读页 /xxx/1.html 也能命中
    书目 /xxx/）→ URL 末段模糊匹配（域名改写场景兜底）。
    """
    if not url:
        return None
    conn = get_db()
    url = url.strip()
    row = conn.execute("SELECT * FROM novels WHERE url=?", (url,)).fetchone()
    if row:
        return row

    bare = url.rstrip("/")
    row = conn.execute("SELECT * FROM novels WHERE rtrim(url,'/')=?", (bare,)).fetchone()
    if row:
        return row

    # 前缀包含：书目 URL 是当前 URL 的前缀（或其反向），表很小，Python 侧比较最稳
    for r in conn.execute("SELECT * FROM novels WHERE url IS NOT NULL").fetchall():
        u = (r["url"] or "").rstrip("/")
        if not u:
            continue
        if bare.startswith(u + "/") or u.startswith(bare + "/"):
            return r

    tail = bare.split("/")[-1]
    if tail and "." not in tail:
        row = conn.execute(
            "SELECT * FROM novels WHERE url LIKE ? ORDER BY updated_at DESC",
            (f"%/{tail}%",)
        ).fetchone()
    return row


def upsert_novel(info: dict):
    """新增或更新小说（按 url 去重），返回 novel_id"""
    conn = get_db()
    cur = conn.execute(
            """INSERT INTO novels(title, author, platform, url, status, total_chapters,
                                  total_words, description, source_site, catalog_url, cover_url)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(url) DO UPDATE SET
                 title=excluded.title, author=excluded.author,
                 platform=excluded.platform, description=excluded.description,
                 source_site=excluded.source_site, catalog_url=excluded.catalog_url,
                 cover_url=excluded.cover_url,
                 updated_at=datetime('now','localtime')""",
            (info.get("title", "?"), info.get("author", ""), info.get("platform", ""),
             info.get("url", ""), info.get("status", "连载中"),
             info.get("total_chapters", 0), info.get("total_words", 0),
             info.get("description", ""), info.get("source_site", ""),
             info.get("catalog_url"), info.get("cover_url", ""))
    )
    conn.commit()
    # ON CONFLICT 时 lastrowid 不可靠，按 url 回查
    row = conn.execute("SELECT id FROM novels WHERE url=?", (info.get("url", ""),)).fetchone()
    return row["id"] if row else cur.lastrowid


def update_novel_progress(novel_id, last_chapter_num, total_chapters=None):
    """更新小说爬取进度"""
    conn = get_db()
    if total_chapters is not None:
        conn.execute(
            "UPDATE novels SET last_crawled_chapter=?, total_chapters=?, "
            "updated_at=datetime('now','localtime') WHERE id=?",
            (last_chapter_num, total_chapters, novel_id)
        )
    else:
        conn.execute(
            "UPDATE novels SET last_crawled_chapter=?, "
            "updated_at=datetime('now','localtime') WHERE id=?",
            (last_chapter_num, novel_id)
        )
    conn.commit()


def list_novels(only_tracking=True):
    conn = get_db()
    if only_tracking:
        return conn.execute(
            "SELECT * FROM novels WHERE is_tracking=1 ORDER BY updated_at DESC"
        ).fetchall()
    return conn.execute("SELECT * FROM novels ORDER BY updated_at DESC").fetchall()


def list_novels_with_progress(only_tracking=True):
    """列表 + 爬取进度聚合（v2.3.0）。

    修复 cmd_list 的 N+1 查询：原先每本小说单独 SELECT 一次 chapters，
    书架有 N 本就读 N 次；这里用两条聚合子查询一次拿全。
    """
    conn = get_db()
    where = "WHERE n.is_tracking=1" if only_tracking else ""
    return conn.execute(f"""
        SELECT n.*,
               (SELECT COUNT(*) FROM chapters c
                 WHERE c.novel_id=n.id AND c.is_downloaded=1) AS crawled_count,
               (SELECT COUNT(*) FROM chapters c
                 WHERE c.novel_id=n.id) AS catalog_count
          FROM novels n {where}
         ORDER BY n.updated_at DESC
    """).fetchall()


def set_last_read(novel_id, chapter_num):
    """记录阅读位置（v2.3.0：支持 continue 续读）"""
    conn = get_db()
    conn.execute(
        "UPDATE novels SET last_read_chapter=?, updated_at=datetime('now','localtime') "
        "WHERE id=?",
        (chapter_num, novel_id)
    )
    conn.commit()


def remove_novel(book_kw):
    """删除小说及其章节记录，返回被删的小说 row"""
    conn = get_db()
    novel = conn.execute(
        "SELECT * FROM novels WHERE title LIKE ?", (f"%{book_kw}%",)
    ).fetchone()
    if not novel:
        return None
    conn.execute("DELETE FROM chapters WHERE novel_id=?", (novel["id"],))
    conn.execute("DELETE FROM novels WHERE id=?", (novel["id"],))
    conn.commit()
    return novel


# ── 章节 CRUD ──
def save_chapter_meta(novel_id, chapter_num, title, url):
    """记录章节元信息（爬目录时调用），已存在则跳过"""
    conn = get_db()
    conn.execute(
        "INSERT OR IGNORE INTO chapters(novel_id, title, chapter_num, url) VALUES(?,?,?,?)",
        (novel_id, title, chapter_num, url)
    )
    conn.commit()


def save_chapter_content(novel_id, chapter_num, title, content, url=""):
    """保存章节正文：写文件 + 更新 DB，返回 content_path（相对 output_dir）"""
    novel = get_novel_by_id(novel_id)
    if not novel:
        raise ValueError(f"novel_id={novel_id} 不存在")

    output_dir = get_output_dir()
    book_dir = output_dir / safe_filename(novel["title"]) / "chapters"
    book_dir.mkdir(parents=True, exist_ok=True)

    fname = f"{int(chapter_num):04d}_{safe_filename(title)}.txt"
    abs_path = book_dir / fname
    abs_path.write_text(content, encoding="utf-8")

    rel_path = abs_path.relative_to(output_dir).as_posix()
    word_count = len(re.sub(r'\s+', '', content))

    conn = get_db()
    # url 可能为空（本地生成），用占位避免 UNIQUE 冲突
    chapter_url = url or f"local://novel{novel_id}/ch{chapter_num}"
    conn.execute(
        """INSERT INTO chapters(novel_id, title, chapter_num, url, content_path,
                                word_count, is_downloaded, crawled_at)
           VALUES(?,?,?,?,?,?,1,?)
           ON CONFLICT(url) DO UPDATE SET
             content_path=excluded.content_path, word_count=excluded.word_count,
             is_downloaded=1, crawled_at=excluded.crawled_at""",
        (novel_id, title, chapter_num, chapter_url, rel_path, word_count,
         datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    )
    conn.commit()
    return rel_path


def bulk_save_chapter_metas(novel_id, chapters):
    """批量插入章节元信息[(num, title, url), ...]，跳过已存在"""
    conn = get_db()
    conn.executemany(
        "INSERT OR IGNORE INTO chapters(novel_id, title, chapter_num, url) VALUES(?,?,?,?)",
        [(novel_id, t, n, u) for (n, t, u) in chapters]
    )
    conn.commit()


def list_chapters(novel_id, only_downloaded=False):
    conn = get_db()
    if only_downloaded:
        return conn.execute(
            "SELECT * FROM chapters WHERE novel_id=? AND is_downloaded=1 "
            "ORDER BY chapter_num",
            (novel_id,)
        ).fetchall()
    return conn.execute(
        "SELECT * FROM chapters WHERE novel_id=? ORDER BY chapter_num",
        (novel_id,)
    ).fetchall()


def get_chapter_by_num(novel_id, chapter_num):
    conn = get_db()
    return conn.execute(
        "SELECT * FROM chapters WHERE novel_id=? AND chapter_num=?",
        (novel_id, chapter_num)
    ).fetchone()


def get_next_chapter(novel_id, after_num=0):
    """取 after_num 之后的下一章（v2.3.0：continue 续读）"""
    conn = get_db()
    return conn.execute(
        "SELECT * FROM chapters WHERE novel_id=? AND chapter_num>? "
        "ORDER BY chapter_num LIMIT 1",
        (novel_id, after_num)
    ).fetchone()


def read_chapter_content(chapter) -> str:
    """读取章节正文文件内容；无文件返回空串"""
    if not chapter or not chapter["content_path"]:
        return ""
    path = get_output_dir() / chapter["content_path"]
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def get_uncrawled_chapters(novel_id, after_num=0, limit=None):
    """获取未爬取正文的章节（用于断点续传/增量）"""
    conn = get_db()
    sql = ("SELECT * FROM chapters WHERE novel_id=? AND is_downloaded=0 "
           "AND chapter_num>? ORDER BY chapter_num")
    params = [novel_id, after_num]
    if limit:
        sql += " LIMIT ?"
        params.append(limit)
    return conn.execute(sql, params).fetchall()


def mark_chapter_listened(chapter_id, audio_path=None):
    conn = get_db()
    if audio_path:
        conn.execute(
            "UPDATE chapters SET is_listened=1, audio_path=? WHERE id=?",
            (audio_path, chapter_id)
        )
    else:
        conn.execute("UPDATE chapters SET is_listened=1 WHERE id=?", (chapter_id,))
    conn.commit()


def mark_chapter_read(chapter_id):
    conn = get_db()
    conn.execute("UPDATE chapters SET is_read=1 WHERE id=?", (chapter_id,))
    conn.commit()


# ── 统计 ──
def get_stats():
    """聚合统计信息"""
    conn = get_db()
    total = conn.execute("SELECT COUNT(*) FROM novels").fetchone()[0]
    tracking = conn.execute(
        "SELECT COUNT(*) FROM novels WHERE is_tracking=1"
    ).fetchone()[0]
    chapters = conn.execute("SELECT COUNT(*) FROM chapters").fetchone()[0]
    downloaded = conn.execute(
        "SELECT COUNT(*) FROM chapters WHERE is_downloaded=1"
    ).fetchone()[0]
    read_c = conn.execute(
        "SELECT COUNT(*) FROM chapters WHERE is_read=1"
    ).fetchone()[0]
    listened_c = conn.execute(
        "SELECT COUNT(*) FROM chapters WHERE is_listened=1"
    ).fetchone()[0]
    total_words = conn.execute(
        "SELECT COALESCE(SUM(word_count),0) FROM chapters WHERE is_downloaded=1"
    ).fetchone()[0]
    return {
        "total_novels": total,
        "tracking": tracking,
        "total_chapters": chapters,
        "downloaded": downloaded,
        "read": read_c,
        "listened": listened_c,
        "total_words": total_words,
        "db_path": str(DB_PATH),
    }
