"""Persistencia ligera en SQLite: biblioteca, progreso y ajustes."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from typing import Any

from .config import data_dir

_SCHEMA = """
CREATE TABLE IF NOT EXISTS books (
    id TEXT PRIMARY KEY, title TEXT, author TEXT, format TEXT, cover TEXT, language TEXT,
    chapters INTEGER, source_name TEXT, added_at REAL, last_opened REAL
);
CREATE TABLE IF NOT EXISTS progress (
    book_id TEXT PRIMARY KEY, block_id TEXT, position REAL, pct REAL, updated_at REAL
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
"""


class Database:
    def __init__(self, path=None):
        self.path = path or (data_dir() / "audiolibro.sqlite3")
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def _exec(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            cur = self._conn.execute(sql, args)
            rows = cur.fetchall()
            self._conn.commit()
            return rows

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ---------------------------------------------------------------- libros
    def upsert_book(self, book, source_name: str) -> None:
        now = time.time()
        self._exec(
            """INSERT INTO books (id, title, author, format, cover, language, chapters, source_name, added_at, last_opened)
               VALUES (?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET title=excluded.title, author=excluded.author, cover=excluded.cover,
               language=excluded.language, chapters=excluded.chapters""",
            (book.id, book.title, book.author, book.format, book.cover, book.language,
             len(book.chapters), source_name, now, now),
        )

    def list_books(self) -> list[dict]:
        rows = self._exec(
            """SELECT b.*, COALESCE(p.pct, 0) AS pct FROM books b LEFT JOIN progress p ON p.book_id = b.id
               ORDER BY COALESCE(b.last_opened, b.added_at) DESC"""
        )
        return [dict(r) for r in rows]

    def touch_book(self, book_id: str) -> None:
        self._exec("UPDATE books SET last_opened=? WHERE id=?", (time.time(), book_id))

    def delete_book(self, book_id: str) -> None:
        self._exec("DELETE FROM books WHERE id=?", (book_id,))
        self._exec("DELETE FROM progress WHERE book_id=?", (book_id,))
        self._exec("DELETE FROM settings WHERE key LIKE ?", (f"book:{book_id}:%",))

    def book_exists(self, book_id: str) -> bool:
        return bool(self._exec("SELECT 1 FROM books WHERE id=?", (book_id,)))

    # ---------------------------------------------------------------- progreso
    def get_progress(self, book_id: str) -> dict | None:
        rows = self._exec("SELECT * FROM progress WHERE book_id=?", (book_id,))
        return dict(rows[0]) if rows else None

    def set_progress(self, book_id: str, block_id: str, position: float, pct: float) -> None:
        self._exec(
            """INSERT INTO progress (book_id, block_id, position, pct, updated_at) VALUES (?,?,?,?,?)
               ON CONFLICT(book_id) DO UPDATE SET block_id=excluded.block_id, position=excluded.position,
               pct=excluded.pct, updated_at=excluded.updated_at""",
            (book_id, block_id, position, pct, time.time()),
        )

    # ---------------------------------------------------------------- ajustes
    def get_setting(self, key: str, default: Any = None) -> Any:
        rows = self._exec("SELECT value FROM settings WHERE key=?", (key,))
        return json.loads(rows[0]["value"]) if rows else default

    def set_setting(self, key: str, value: Any) -> None:
        self._exec(
            "INSERT INTO settings (key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )


_db: Database | None = None


def get_db() -> Database:
    global _db
    path = data_dir() / "audiolibro.sqlite3"
    if _db is None or str(_db.path) != str(path):
        _db = Database(path)
    return _db
