"""Lightweight SQLite TTL cache for spatial discovery responses and static datasets."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any


class SQLiteCache:
    """Thread-safe SQLite key-value cache with per-entry expiration."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._lock = threading.Lock()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=10.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA cache_size=-2000;")
        conn.execute("PRAGMA temp_store=FILE;")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cache_entries (
                    cache_key TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    expires_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_cache_expires ON cache_entries(expires_at)"
            )

    def get(self, key: str) -> Any | None:
        """Return cached JSON-deserialized value if present and unexpired."""
        now = time.time()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT payload, expires_at FROM cache_entries WHERE cache_key = ?",
                (key,),
            ).fetchone()
            if not row:
                return None
            payload, expires_at = row
            if expires_at < now:
                conn.execute("DELETE FROM cache_entries WHERE cache_key = ?", (key,))
                return None
            return json.loads(payload)

    def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        """Store a JSON-serializable value with a TTL in seconds."""
        expires_at = time.time() + ttl_seconds
        encoded = json.dumps(value, ensure_ascii=False)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO cache_entries (cache_key, payload, expires_at)
                VALUES (?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    payload = excluded.payload,
                    expires_at = excluded.expires_at
                """,
                (key, encoded, expires_at),
            )
            conn.execute("DELETE FROM cache_entries WHERE expires_at < ?", (time.time(),))
            conn.execute(
                """
                DELETE FROM cache_entries
                WHERE cache_key NOT LIKE 'static:%'
                  AND rowid NOT IN (
                      SELECT rowid FROM cache_entries
                      WHERE cache_key NOT LIKE 'static:%'
                      ORDER BY expires_at DESC
                      LIMIT 500
                  )
                """
            )

    def purge_expired(self) -> int:
        """Delete expired cache entries and return removed count."""
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM cache_entries WHERE expires_at < ?",
                (time.time(),),
            )
            return cur.rowcount
