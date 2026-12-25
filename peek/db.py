"""SQLite 数据层：本机唯一持久化存储。

只用标准库 sqlite3，不引入 ORM；所有查询参数化，写入使用事务。
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import timedelta
from pathlib import Path
from typing import Any

from .catalog import SOURCES
from .config import CATEGORY_ORDER, DEFAULT_SETTINGS, SEED_PATH
from .textutil import canonicalize_url, escape_like, fingerprint_for, to_iso, utc_now

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fingerprint TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    title_key TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    source_id TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_kind TEXT NOT NULL,
    url TEXT NOT NULL,
    canonical_url TEXT NOT NULL UNIQUE,
    author TEXT NOT NULL DEFAULT '',
    published_at TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    category TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '[]',
    heat REAL NOT NULL DEFAULT 50,
    base_heat REAL NOT NULL DEFAULT 50,
    heat_measured INTEGER NOT NULL DEFAULT 0,
    heat_detail TEXT NOT NULL DEFAULT '{}',
    refs TEXT NOT NULL DEFAULT '[]',
    ref_count INTEGER NOT NULL DEFAULT 1,
    starred INTEGER NOT NULL DEFAULT 0,
    starred_at TEXT,
    is_snapshot INTEGER NOT NULL DEFAULT 0,
    language TEXT NOT NULL DEFAULT 'en',
    title_zh TEXT,
    summary_zh TEXT,
    translation_status TEXT NOT NULL DEFAULT 'pending',
    translation_error TEXT NOT NULL DEFAULT '',
    translated_at TEXT,
    translation_provider TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_items_published ON items(published_at DESC);
CREATE INDEX IF NOT EXISTS idx_items_heat ON items(heat DESC, published_at DESC);
CREATE INDEX IF NOT EXISTS idx_items_category ON items(category, published_at DESC);
CREATE INDEX IF NOT EXISTS idx_items_starred ON items(starred, starred_at DESC);
CREATE INDEX IF NOT EXISTS idx_items_title_key ON items(title_key);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL DEFAULT 'running',
    new_count INTEGER NOT NULL DEFAULT 0,
    updated_count INTEGER NOT NULL DEFAULT 0,
    total_seen INTEGER NOT NULL DEFAULT 0,
    trigger TEXT NOT NULL DEFAULT 'manual',
    errors TEXT NOT NULL DEFAULT '[]',
    duration_ms INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS source_status (
    source_id TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    last_attempt_at TEXT,
    last_success_at TEXT,
    last_error TEXT NOT NULL DEFAULT '',
    item_count INTEGER NOT NULL DEFAULT 0,
    latency_ms INTEGER NOT NULL DEFAULT 0
);
"""

SORT_SQL = {
    "heat": "heat DESC, published_at DESC, id DESC",
    "latest": "published_at DESC, heat DESC, id DESC",
    "added": "fetched_at DESC, id DESC",
    "starred": "(starred_at IS NULL) ASC, starred_at DESC, heat DESC, id DESC",
}


def _json_loads(value: str | None, fallback: Any) -> Any:
    try:
        return json.loads(value) if value else fallback
    except (TypeError, ValueError):
        return fallback


def _merge_refs(existing: list[dict], incoming: list[dict]) -> list[dict]:
    """按 (source_id, 规范化 URL) 合并佐证链接，保留首次出现的顺序。

    规范化后比较可以避免同一篇文章带上不同 utm 参数时被误算成两条佐证。
    """
    merged: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for ref in [*(existing or []), *(incoming or [])]:
        if not isinstance(ref, dict):
            continue
        source_id = str(ref.get("source_id") or "")
        url = str(ref.get("url") or "")
        if not url:
            continue
        normalized = canonicalize_url(url) or url.strip()
        key = (source_id, normalized)
        if key in seen:
            continue
        seen.add(key)
        merged.append(ref)
    return merged


def _count_ref_sources(refs: list[dict] | None) -> int:
    """统计独立信源数量：同一信源的多条链接只算 1 个佐证来源。"""
    sources: set[str] = set()
    for ref in refs or []:
        if not isinstance(ref, dict):
            continue
        source = str(ref.get("source_id") or ref.get("source_name") or ref.get("url") or "").strip()
        if source:
            sources.add(source)
    return max(1, len(sources))


class Database:
    def __init__(self, path: Path, seed_path: Path = SEED_PATH):
        self.path = Path(path)
        self.seed_path = Path(seed_path)
        self._local = threading.local()

    # ------------------------------------------------------------------ 连接与初始化
    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self.path), timeout=15.0, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA busy_timeout=8000")
            self._local.conn = conn
        return conn

    def close(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None

    def init(self) -> None:
        conn = self._conn()
        conn.executescript(SCHEMA)
        self._migrate(conn)
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (key, value))
        conn.commit()
        if self._count_items() == 0:
            self._load_seed()

    def _migrate(self, conn: sqlite3.Connection) -> None:
        """老版本数据库增量迁移：只补缺失列，不重建表、不丢已有归档与收藏。"""
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(items)")}
        new_columns = {
            "title_zh": "TEXT",
            "summary_zh": "TEXT",
            "translation_status": "TEXT NOT NULL DEFAULT 'pending'",
            "translation_error": "TEXT NOT NULL DEFAULT ''",
            "translated_at": "TEXT",
            "translation_provider": "TEXT NOT NULL DEFAULT ''",
        }
        for name, ddl in new_columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE items ADD COLUMN {name} {ddl}")
        # 索引放在补列之后创建，兼容没有新列的老库
        conn.execute("CREATE INDEX IF NOT EXISTS idx_items_translation ON items(translation_status)")
        conn.commit()

    def _count_items(self) -> int:
        return int(self._conn().execute("SELECT COUNT(*) FROM items").fetchone()[0])

    def _load_seed(self) -> None:
        """首次启动时把随包附带的本机快照导入；在线同步成功后会替换成实时内容。"""
        if not self.seed_path.exists():
            return
        try:
            payload = json.loads(self.seed_path.read_text(encoding="utf-8"))
            items = payload.get("items", []) if isinstance(payload, dict) else []
        except (OSError, ValueError):
            return
        inserted = 0
        for raw in items:
            try:
                canonical_url = str(raw["canonical_url"])
                refs = raw.get("refs") or []
                if not refs:
                    refs = [
                        {
                            "source_id": raw["source_id"],
                            "source_name": raw["source_name"],
                            "url": raw["url"],
                            "role": "primary",
                        }
                    ]
                tags = raw.get("tags") or []
                heat_detail = raw.get("heat_detail") or {}
                cur = self._conn().execute(
                    """
                    INSERT OR IGNORE INTO items(
                        fingerprint, title, title_key, summary, source_id, source_name, source_kind,
                        url, canonical_url, author, published_at, fetched_at, category, tags, heat,
                        base_heat, heat_measured, heat_detail, refs, ref_count, starred, starred_at,
                        is_snapshot, language
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, 1, ?)
                    """,
                    (
                        str(raw.get("fingerprint") or fingerprint_for(canonical_url)),
                        str(raw["title"]),
                        str(raw.get("title_key") or ""),
                        str(raw.get("summary") or ""),
                        str(raw["source_id"]),
                        str(raw["source_name"]),
                        str(raw["source_kind"]),
                        str(raw["url"]),
                        canonical_url,
                        str(raw.get("author") or ""),
                        str(raw["published_at"]),
                        str(raw.get("fetched_at") or raw["published_at"]),
                        str(raw["category"]),
                        json.dumps(tags, ensure_ascii=False),
                        float(raw.get("heat") or 50),
                        float(raw.get("base_heat") or raw.get("heat") or 50),
                        1 if raw.get("heat_measured") else 0,
                        json.dumps(heat_detail, ensure_ascii=False),
                        json.dumps(refs, ensure_ascii=False),
                        _count_ref_sources(refs),
                        str(raw.get("language") or "en"),
                    ),
                )
                if cur.rowcount > 0:
                    inserted += 1
            except (KeyError, TypeError, ValueError, sqlite3.Error):
                continue
        self._conn().commit()
        if inserted:
            print(f"[Peek] 已从内置快照导入 {inserted} 条资讯；启动后会尝试在线同步。")

    # ------------------------------------------------------------------ 设置
    def get_settings(self) -> dict[str, Any]:
        rows = self._conn().execute("SELECT key, value FROM settings").fetchall()
        raw = {row["key"]: row["value"] for row in rows}
        return {
            "fetch_window_days": int(raw.get("fetch_window_days", DEFAULT_SETTINGS["fetch_window_days"])),
            "default_window": raw.get("default_window", DEFAULT_SETTINGS["default_window"]),
            "auto_refresh_minutes": int(raw.get("auto_refresh_minutes", DEFAULT_SETTINGS["auto_refresh_minutes"])),
        }

    def save_settings(self, settings: dict[str, Any]) -> dict[str, Any]:
        conn = self._conn()
        updates = {
            "fetch_window_days": str(int(settings["fetch_window_days"])),
            "default_window": str(settings["default_window"]),
            "auto_refresh_minutes": str(int(settings["auto_refresh_minutes"])),
        }
        for key, value in updates.items():
            conn.execute(
                "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
        conn.commit()
        return self.get_settings()

    # ------------------------------------------------------------------ 归档写入
    def _find_existing(self, conn: sqlite3.Connection, item: dict[str, Any]) -> sqlite3.Row | None:
        row = conn.execute("SELECT * FROM items WHERE canonical_url = ?", (item["canonical_url"],)).fetchone()
        if row is not None:
            return row
        tkey = item.get("title_key") or ""
        if len(tkey) >= 12:
            return conn.execute(
                "SELECT * FROM items WHERE title_key = ? AND length(title_key) >= 12 ORDER BY id LIMIT 1",
                (tkey,),
            ).fetchone()
        return None

    def upsert_items(self, items: list[dict[str, Any]], now_iso: str) -> tuple[int, int]:
        """批量归档：URL 规范化 + 标题指纹双重去重，合并同一事件的多源佐证与最高热度。"""
        conn = self._conn()
        new_count = 0
        updated_count = 0
        try:
            for item in items:
                existing_row = self._find_existing(conn, item)
                if existing_row is None:
                    conn.execute(
                        """
                        INSERT INTO items(
                            fingerprint, title, title_key, summary, source_id, source_name, source_kind,
                            url, canonical_url, author, published_at, fetched_at, category, tags, heat,
                            base_heat, heat_measured, heat_detail, refs, ref_count, starred, starred_at,
                            is_snapshot, language
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, 0, ?)
                        """,
                        (
                            fingerprint_for(item["canonical_url"]),
                            item["title"],
                            item["title_key"],
                            item.get("summary") or "",
                            item["source_id"],
                            item["source_name"],
                            item["source_kind"],
                            item["url"],
                            item["canonical_url"],
                            item.get("author") or "",
                            item["published_at"],
                            now_iso,
                            item["category"],
                            json.dumps(item.get("tags") or [], ensure_ascii=False),
                            float(item["heat"]),
                            float(item["heat"]),
                            1 if item.get("heat_measured") else 0,
                            json.dumps(item.get("heat_detail") or {}, ensure_ascii=False),
                            json.dumps(item.get("refs") or [], ensure_ascii=False),
                            _count_ref_sources(item.get("refs")),
                            item.get("language") or "en",
                        ),
                    )
                    new_count += 1
                    continue

                self._merge_existing(conn, existing_row, item, now_iso)
                updated_count += 1
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return new_count, updated_count

    def _merge_existing(self, conn: sqlite3.Connection, row: sqlite3.Row, item: dict[str, Any], now_iso: str) -> None:
        existing = dict(row)
        existing_refs = _json_loads(existing["refs"], [])
        merged_refs = _merge_refs(existing_refs, item.get("refs") or [])
        ref_count = _count_ref_sources(merged_refs)

        was_snapshot = bool(existing["is_snapshot"])
        # 若 HN 讨论先入库、随后遇到原始媒体报道，把主信源切回媒体原文，HN 仍作为讨论佐证保留。
        primary_swap = existing["source_kind"] == "hackernews" and item["source_kind"] != "hackernews"

        title = existing["title"]
        title_key_value = existing["title_key"]
        summary = existing["summary"]
        source_id = existing["source_id"]
        source_name = existing["source_name"]
        source_kind = existing["source_kind"]
        url = existing["url"]
        canonical_url = existing["canonical_url"]
        author = existing["author"]
        category = existing["category"]
        language = existing["language"]

        if was_snapshot or primary_swap:
            title = item["title"]
            title_key_value = item["title_key"]
            source_id = item["source_id"]
            source_name = item["source_name"]
            source_kind = item["source_kind"]
            url = item["url"]
            canonical_url = item["canonical_url"]
            author = item.get("author") or ""
            category = item["category"]
            language = item.get("language") or "en"
        if item.get("summary") and (was_snapshot or primary_swap or len(item["summary"]) > len(summary)):
            summary = item["summary"]

        # 标题或摘要发生变化时，旧译文失效，重新进入待翻译队列；未变化则保留已有译文。
        text_changed = (
            title != existing["title"]
            or title_key_value != existing["title_key"]
            or summary != existing["summary"]
        )
        translation_reset_sql = ""
        if text_changed:
            translation_reset_sql = (
                ", title_zh = NULL, summary_zh = NULL, translation_status = 'pending',"
                " translation_error = '', translated_at = NULL, translation_provider = ''"
            )

        tags: list[str] = []
        for tag in [*_json_loads(existing["tags"], []), *(item.get("tags") or [])]:
            if tag and tag not in tags:
                tags.append(tag)

        published_at = min(existing["published_at"], item["published_at"])

        # 热度：实测值优先；估算值叠加多源佐证加成（每多一源 +5，封顶 +12）。
        heat = float(existing["heat"])
        base_heat = float(existing["base_heat"])
        heat_measured = bool(existing["heat_measured"])
        heat_detail = _json_loads(existing["heat_detail"], {})
        new_heat = float(item["heat"])
        new_measured = bool(item.get("heat_measured"))
        new_detail = item.get("heat_detail") or {}

        if was_snapshot:
            base_heat, heat, heat_measured, heat_detail = new_heat, new_heat, new_measured, new_detail
        elif new_measured:
            if not heat_measured or new_heat > heat:
                base_heat, heat, heat_measured, heat_detail = new_heat, new_heat, True, new_detail
        elif not heat_measured:
            if new_heat > base_heat:
                base_heat, heat_detail = new_heat, new_detail
            bonus = min(12.0, 5.0 * (ref_count - 1))
            heat = round(min(100.0, base_heat + bonus), 1)
            heat_detail = {**heat_detail, "corroboration_bonus": bonus, "ref_count": ref_count}

        conn.execute(
            f"""
            UPDATE items SET
                title = ?, title_key = ?, summary = ?, source_id = ?, source_name = ?, source_kind = ?,
                url = ?, canonical_url = ?, author = ?, published_at = ?, fetched_at = ?, category = ?,
                tags = ?, heat = ?, base_heat = ?, heat_measured = ?, heat_detail = ?, refs = ?,
                ref_count = ?, is_snapshot = 0, language = ?{translation_reset_sql}
            WHERE id = ?
            """,
            (
                title,
                title_key_value,
                summary,
                source_id,
                source_name,
                source_kind,
                url,
                canonical_url,
                author,
                published_at,
                now_iso,
                category,
                json.dumps(tags[:6], ensure_ascii=False),
                heat,
                base_heat,
                1 if heat_measured else 0,
                json.dumps(heat_detail, ensure_ascii=False),
                json.dumps(merged_refs, ensure_ascii=False),
                ref_count,
                language,
                existing["id"],
            ),
        )

    def remove_unstarred_snapshots(self) -> int:
        conn = self._conn()
        cur = conn.execute("DELETE FROM items WHERE is_snapshot = 1 AND starred = 0")
        conn.commit()
        return cur.rowcount or 0

    # ------------------------------------------------------------------ 查询与收藏
    def _row_to_item(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "title": row["title"],
            "summary": row["summary"],
            "source": {
                "id": row["source_id"],
                "name": row["source_name"],
                "kind": row["source_kind"],
            },
            "url": row["url"],
            "canonical_url": row["canonical_url"],
            "author": row["author"],
            "published_at": row["published_at"],
            "fetched_at": row["fetched_at"],
            "category": row["category"],
            "tags": _json_loads(row["tags"], []),
            "heat": row["heat"],
            "base_heat": row["base_heat"],
            "heat_measured": bool(row["heat_measured"]),
            "heat_detail": _json_loads(row["heat_detail"], {}),
            "refs": _json_loads(row["refs"], []),
            "ref_count": row["ref_count"],
            "starred": bool(row["starred"]),
            "starred_at": row["starred_at"],
            "is_snapshot": bool(row["is_snapshot"]),
            "language": row["language"],
            "title_zh": row["title_zh"] or "",
            "summary_zh": row["summary_zh"] or "",
            "translation_status": row["translation_status"] or "pending",
            "translation_error": row["translation_error"] or "",
            "translated_at": row["translated_at"],
            "translation_provider": row["translation_provider"] or "",
        }

    def _window_where(self, window_hours: int | None, starred_only: bool = False) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if window_hours is not None:
            cutoff = to_iso(utc_now() - timedelta(hours=window_hours))
            clauses.append("published_at >= ?")
            params.append(cutoff)
        if starred_only:
            clauses.append("starred = 1")
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", params

    def list_items(
        self,
        *,
        window_hours: int | None = None,
        category: str | None = None,
        sort: str = "heat",
        q: str = "",
        starred_only: bool = False,
        limit: int = 120,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        where, params = self._window_where(window_hours, starred_only)
        extra: list[str] = []
        if category and category != "all":
            extra.append("category = ?")
            params.append(category)
        if q.strip():
            like = f"%{escape_like(q.strip()[:80])}%"
            extra.append(
                "(title LIKE ? ESCAPE '\\' OR title_zh LIKE ? ESCAPE '\\' OR summary LIKE ? ESCAPE '\\'"
                " OR summary_zh LIKE ? ESCAPE '\\' OR source_name LIKE ? ESCAPE '\\' OR tags LIKE ? ESCAPE '\\')"
            )
            params.extend([like, like, like, like, like, like])
        if extra:
            where += (" AND " if where else " WHERE ") + " AND ".join(extra)
        order = SORT_SQL.get(sort, SORT_SQL["heat"])
        conn = self._conn()
        total = int(conn.execute(f"SELECT COUNT(*) FROM items{where}", params).fetchone()[0])
        rows = conn.execute(
            f"SELECT * FROM items{where} ORDER BY {order} LIMIT ? OFFSET ?",
            [*params, int(limit), int(offset)],
        ).fetchall()
        return [self._row_to_item(row) for row in rows], total

    def get_item(self, item_id: int) -> dict[str, Any] | None:
        row = self._conn().execute("SELECT * FROM items WHERE id = ?", (int(item_id),)).fetchone()
        return self._row_to_item(row) if row is not None else None

    def set_star(self, item_id: int, starred: bool) -> dict[str, Any] | None:
        conn = self._conn()
        now_iso = to_iso(utc_now()) if starred else None
        cur = conn.execute(
            "UPDATE items SET starred = ?, starred_at = ? WHERE id = ?",
            (1 if starred else 0, now_iso, int(item_id)),
        )
        conn.commit()
        if cur.rowcount == 0:
            return None
        return self.get_item(item_id)

    # ------------------------------------------------------------------ 中文翻译与概述
    def translation_stats(self) -> dict[str, int]:
        row = self._conn().execute(
            """
            SELECT COUNT(*) AS total,
                   COALESCE(SUM(CASE WHEN translation_status = 'done' THEN 1 ELSE 0 END), 0) AS done,
                   COALESCE(SUM(CASE WHEN translation_status = 'pending' THEN 1 ELSE 0 END), 0) AS pending,
                   COALESCE(SUM(CASE WHEN translation_status = 'failed' THEN 1 ELSE 0 END), 0) AS failed
            FROM items
            """
        ).fetchone()
        return {
            "total": int(row["total"]),
            "done": int(row["done"]),
            "pending": int(row["pending"]),
            "failed": int(row["failed"]),
        }

    def pending_translation_items(self, limit: int = 500) -> list[dict[str, Any]]:
        """按热度优先取出待译条目，只带翻译需要的字段，不把整库读进内存。"""
        rows = self._conn().execute(
            """
            SELECT id, title, summary, source_id, source_name, source_kind, category, language
            FROM items
            WHERE translation_status = 'pending'
            ORDER BY heat DESC, published_at DESC, id DESC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
        return [dict(row) for row in rows]

    def save_translation(
        self,
        item_id: int,
        *,
        title_snapshot: str,
        summary_snapshot: str,
        title_zh: str,
        summary_zh: str,
        provider: str,
        now_iso: str,
    ) -> bool:
        """写回译文；若翻译期间标题/摘要被同步更新，则放弃写入，避免把旧译文贴到新内容上。"""
        conn = self._conn()
        cur = conn.execute(
            """
            UPDATE items SET
                title_zh = ?, summary_zh = ?, translation_status = 'done',
                translation_error = '', translated_at = ?, translation_provider = ?
            WHERE id = ? AND title = ? AND summary = ?
            """,
            (
                title_zh,
                summary_zh,
                now_iso,
                (provider or "")[:32],
                int(item_id),
                title_snapshot,
                summary_snapshot,
            ),
        )
        conn.commit()
        return cur.rowcount > 0

    def fail_translation(self, item_id: int, error: str) -> bool:
        conn = self._conn()
        cur = conn.execute(
            "UPDATE items SET translation_status = 'failed', translation_error = ? WHERE id = ? AND translation_status = 'pending'",
            ((error or "翻译失败")[:300], int(item_id)),
        )
        conn.commit()
        return cur.rowcount > 0

    def reset_failed_translations(self) -> int:
        conn = self._conn()
        cur = conn.execute(
            "UPDATE items SET translation_status = 'pending', translation_error = '' WHERE translation_status = 'failed'"
        )
        conn.commit()
        return cur.rowcount or 0

    def get_facets(self, window_hours: int | None, starred_only: bool = False) -> dict[str, Any]:
        where, params = self._window_where(window_hours, starred_only)
        conn = self._conn()
        by_category = {category: 0 for category in CATEGORY_ORDER}
        for row in conn.execute(f"SELECT category, COUNT(*) AS n FROM items{where} GROUP BY category", params):
            if row["category"] in by_category:
                by_category[row["category"]] = int(row["n"])
        row = conn.execute(
            f"""
            SELECT COUNT(*) AS total,
                   COALESCE(SUM(CASE WHEN heat >= 75 THEN 1 ELSE 0 END), 0) AS high_heat,
                   COALESCE(SUM(CASE WHEN ref_count >= 2 THEN 1 ELSE 0 END), 0) AS multi_source,
                   COALESCE(SUM(CASE WHEN heat_measured = 1 THEN 1 ELSE 0 END), 0) AS measured,
                   COALESCE(SUM(CASE WHEN is_snapshot = 1 THEN 1 ELSE 0 END), 0) AS snapshot
            FROM items{where}
            """,
            params,
        ).fetchone()
        return {
            "total": int(row["total"]),
            "by_category": by_category,
            "high_heat": int(row["high_heat"]),
            "multi_source": int(row["multi_source"]),
            "measured": int(row["measured"]),
            "snapshot": int(row["snapshot"]),
        }

    def all_items_for_export(self) -> list[dict[str, Any]]:
        rows = self._conn().execute("SELECT * FROM items ORDER BY published_at DESC, id DESC").fetchall()
        return [self._row_to_item(row) for row in rows]

    def dump_for_seed(self) -> list[dict[str, Any]]:
        """导出为 seed.json 的列式结构，保留评分与佐证信息。"""
        rows = self._conn().execute(
            "SELECT * FROM items WHERE is_snapshot = 0 ORDER BY heat DESC, published_at DESC"
        ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            result.append(
                {
                    "fingerprint": row["fingerprint"],
                    "title": row["title"],
                    "title_key": row["title_key"],
                    "summary": row["summary"],
                    "source_id": row["source_id"],
                    "source_name": row["source_name"],
                    "source_kind": row["source_kind"],
                    "url": row["url"],
                    "canonical_url": row["canonical_url"],
                    "author": row["author"],
                    "published_at": row["published_at"],
                    "fetched_at": row["fetched_at"],
                    "category": row["category"],
                    "tags": _json_loads(row["tags"], []),
                    "heat": row["heat"],
                    "base_heat": row["base_heat"],
                    "heat_measured": bool(row["heat_measured"]),
                    "heat_detail": _json_loads(row["heat_detail"], {}),
                    "refs": _json_loads(row["refs"], []),
                    "language": row["language"],
                }
            )
        return result

    # ------------------------------------------------------------------ 运行记录与信源状态
    def start_run(self, trigger: str, started_at: str) -> int:
        conn = self._conn()
        cur = conn.execute(
            "INSERT INTO runs(started_at, status, trigger) VALUES (?, 'running', ?)",
            (started_at, trigger),
        )
        conn.commit()
        return int(cur.lastrowid)

    def finish_run(
        self,
        run_id: int,
        *,
        finished_at: str,
        status: str,
        new_count: int,
        updated_count: int,
        total_seen: int,
        errors: list[dict[str, Any]],
        duration_ms: int,
    ) -> None:
        conn = self._conn()
        conn.execute(
            """
            UPDATE runs SET finished_at = ?, status = ?, new_count = ?, updated_count = ?,
                            total_seen = ?, errors = ?, duration_ms = ?
            WHERE id = ?
            """,
            (
                finished_at,
                status,
                int(new_count),
                int(updated_count),
                int(total_seen),
                json.dumps(errors, ensure_ascii=False),
                int(duration_ms),
                int(run_id),
            ),
        )
        conn.commit()

    def _row_to_run(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        return {
            "id": row["id"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "status": row["status"],
            "new_count": row["new_count"],
            "updated_count": row["updated_count"],
            "total_seen": row["total_seen"],
            "trigger": row["trigger"],
            "errors": _json_loads(row["errors"], []),
            "duration_ms": row["duration_ms"],
        }

    def last_run(self) -> dict[str, Any] | None:
        row = self._conn().execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
        return self._row_to_run(row)

    def last_success_run(self) -> dict[str, Any] | None:
        row = self._conn().execute(
            "SELECT * FROM runs WHERE status IN ('ok', 'partial') AND finished_at IS NOT NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return self._row_to_run(row)

    def record_source_result(
        self,
        source_id: str,
        name: str,
        *,
        ok: bool,
        error: str,
        item_count: int,
        latency_ms: int,
        now_iso: str,
    ) -> None:
        conn = self._conn()
        if ok:
            conn.execute(
                """
                INSERT INTO source_status(source_id, name, last_attempt_at, last_success_at, last_error, item_count, latency_ms)
                VALUES (?, ?, ?, ?, '', ?, ?)
                ON CONFLICT(source_id) DO UPDATE SET
                    name = excluded.name,
                    last_attempt_at = excluded.last_attempt_at,
                    last_success_at = excluded.last_success_at,
                    last_error = '',
                    item_count = excluded.item_count,
                    latency_ms = excluded.latency_ms
                """,
                (source_id, name, now_iso, now_iso, int(item_count), int(latency_ms)),
            )
        else:
            conn.execute(
                """
                INSERT INTO source_status(source_id, name, last_attempt_at, last_success_at, last_error, item_count, latency_ms)
                VALUES (?, ?, ?, NULL, ?, 0, ?)
                ON CONFLICT(source_id) DO UPDATE SET
                    name = excluded.name,
                    last_attempt_at = excluded.last_attempt_at,
                    last_error = excluded.last_error,
                    latency_ms = excluded.latency_ms
                """,
                (source_id, name, now_iso, (error or "未知错误")[:300], int(latency_ms)),
            )
        conn.commit()

    def source_statuses(self) -> dict[str, dict[str, Any]]:
        rows = self._conn().execute("SELECT * FROM source_status").fetchall()
        return {row["source_id"]: dict(row) for row in rows}

    def sources_payload(self) -> list[dict[str, Any]]:
        statuses = self.source_statuses()
        payload: list[dict[str, Any]] = []
        for source in SOURCES:
            status = statuses.get(source.id, {})
            last_error = status.get("last_error") or ""
            last_success = status.get("last_success_at")
            last_attempt = status.get("last_attempt_at")
            if not last_attempt:
                state = "idle"
            elif last_error and last_success:
                state = "warn"
            elif last_error:
                state = "error"
            else:
                state = "ok"
            payload.append(
                {
                    "id": source.id,
                    "name": source.name,
                    "kind": source.kind,
                    "homepage": source.homepage,
                    "description": source.description,
                    "url": source.url,
                    "default_category": source.default_category,
                    "last_attempt_at": last_attempt,
                    "last_success_at": last_success,
                    "last_error": last_error,
                    "item_count": int(status.get("item_count") or 0),
                    "latency_ms": int(status.get("latency_ms") or 0),
                    "status": state,
                }
            )
        return payload

    def stats(self) -> dict[str, Any]:
        conn = self._conn()
        row = conn.execute(
            """
            SELECT COUNT(*) AS total,
                   COALESCE(SUM(CASE WHEN is_snapshot = 1 THEN 1 ELSE 0 END), 0) AS snapshot_items,
                   COALESCE(SUM(CASE WHEN starred = 1 THEN 1 ELSE 0 END), 0) AS starred_items,
                   COALESCE(SUM(CASE WHEN is_snapshot = 0 THEN 1 ELSE 0 END), 0) AS live_items
            FROM items
            """
        ).fetchone()
        size = 0
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(str(self.path) + suffix)
            if candidate.exists():
                try:
                    size += candidate.stat().st_size
                except OSError:
                    pass
        last_run = self.last_run()
        last_success = self.last_success_run()
        return {
            "total_items": int(row["total"]),
            "snapshot_items": int(row["snapshot_items"]),
            "starred_items": int(row["starred_items"]),
            "live_items": int(row["live_items"]),
            "db_bytes": size,
            "last_success_at": last_success["finished_at"] if last_success else None,
            "last_run": last_run,
            "translation": self.translation_stats(),
        }