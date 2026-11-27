"""Local SQLite cache (TTL + ETag) that also hosts the cross-process rate-limit schedule.

It lives in the user's cache directory, never in the repository. Several server processes (e.g. Claude Desktop
and Claude Code) may share the file: WAL mode plus a busy timeout handle concurrent access, and any cache error is
treated as a cache miss instead of failing the query.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, NamedTuple

log = logging.getLogger(__name__)

_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS entries (key TEXT PRIMARY KEY, value TEXT NOT NULL, etag TEXT, saved_at REAL NOT NULL)",
    "CREATE TABLE IF NOT EXISTS rate_slots (name TEXT PRIMARY KEY, next_slot REAL NOT NULL)",
)


class CacheEntry(NamedTuple):
    value: Any
    etag: str | None
    saved_at: float


class Cache:
    def __init__(self, directory: Path | str | None):
        """`directory=None` uses an in-memory database (tests)."""
        if directory is None:
            target = ":memory:"
        else:
            path = Path(directory)
            path.mkdir(parents=True, exist_ok=True)
            target = str(path / "cache.sqlite")
        # isolation_level=None: autocommit; multi-statement transactions are explicit (see reserve_slot).
        self._db = sqlite3.connect(target, check_same_thread=False, timeout=10, isolation_level=None)
        self._lock = threading.Lock()
        with self._lock:
            if target != ":memory:":
                self._db.execute("PRAGMA journal_mode=WAL")
            for statement in _SCHEMA:
                self._db.execute(statement)

    def _execute(self, sql: str, args: tuple[Any, ...] = ()) -> list[tuple[Any, ...]] | None:
        try:
            with self._lock:
                return self._db.execute(sql, args).fetchall()
        except sqlite3.Error as exc:  # busy or corrupt cache: carry on without it
            log.warning("cache unavailable: %s", exc)
            return None

    def get(self, key: str) -> CacheEntry | None:
        rows = self._execute("SELECT value, etag, saved_at FROM entries WHERE key = ?", (key,))
        if not rows:
            return None
        value, etag, saved_at = rows[0]
        try:
            return CacheEntry(json.loads(value), etag, saved_at)
        except json.JSONDecodeError:
            return None

    def set(self, key: str, value: Any, etag: str | None = None) -> None:
        self._execute(
            "INSERT OR REPLACE INTO entries (key, value, etag, saved_at) VALUES (?, ?, ?, ?)",
            (key, json.dumps(value, ensure_ascii=False), etag, time.time()),
        )

    def touch(self, key: str) -> None:
        self._execute("UPDATE entries SET saved_at = ? WHERE key = ?", (time.time(), key))

    def delete(self, key: str) -> None:
        self._execute("DELETE FROM entries WHERE key = ?", (key,))

    def clear(self) -> None:
        self._execute("DELETE FROM entries")

    def reserve_slot(self, name: str, now: float, interval: float, max_ahead: float = 60.0) -> float | None:
        """Atomically reserves the next send slot of the `name` schedule, shared by every process.

        Returns the wall-clock time at which the caller may send, or None if the cache is unavailable (the caller
        then falls back to a per-process schedule). A stored slot further than `max_ahead` seconds in the future is
        considered stale (e.g. the system clock moved) and is reset.
        """
        try:
            with self._lock:
                self._db.execute("BEGIN IMMEDIATE")
                try:
                    row = self._db.execute("SELECT next_slot FROM rate_slots WHERE name = ?", (name,)).fetchone()
                    stored = row[0] if row else now
                    slot = max(now, stored) if stored <= now + max_ahead else now
                    self._db.execute(
                        "INSERT OR REPLACE INTO rate_slots (name, next_slot) VALUES (?, ?)",
                        (name, slot + interval),
                    )
                    self._db.execute("COMMIT")
                except BaseException:
                    self._db.execute("ROLLBACK")
                    raise
                return slot
        except sqlite3.Error as exc:
            log.warning("shared rate schedule unavailable: %s", exc)
            return None
