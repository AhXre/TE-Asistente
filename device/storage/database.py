"""P6 - SQLiteDatabase: unica puerta a la base local del dispositivo.

- Modo WAL para que el scheduler lea mientras una habilidad escribe.
- Un candado por conexion: seguro desde varios hilos (asyncio.to_thread).
- transaction() agrupa varias sentencias en una sola transaccion atomica
  (se usa para escribir el recordatorio y su registro de outbox juntos).
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS reminders (
    id           TEXT PRIMARY KEY,
    user_id      TEXT,
    content      TEXT NOT NULL,
    content_norm TEXT NOT NULL DEFAULT '',
    due_at       TEXT NOT NULL,            -- ISO 8601 en UTC (ordenable)
    recurrence   TEXT,
    status       TEXT NOT NULL DEFAULT 'pending',
    origin       TEXT NOT NULL DEFAULT 'device',
    version      INTEGER NOT NULL DEFAULT 0,
    updated_at   TEXT NOT NULL,
    deleted_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders(status, due_at);

CREATE TABLE IF NOT EXISTS outbox_queue (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    entity      TEXT NOT NULL,             -- reminder | turn | device_state
    op          TEXT NOT NULL,             -- upsert | delete | create
    entity_id   TEXT,
    payload     TEXT NOT NULL,             -- JSON
    created_at  TEXT NOT NULL,
    attempts    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sync_state (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class SQLiteDatabase:
    def __init__(self, path: str | Path = "data/assistant.db") -> None:
        self._path = str(path)
        if self._path != ":memory:":
            Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self._path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._in_tx = False
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys=ON")
            if self._path != ":memory:":
                self._conn.execute("PRAGMA journal_mode=WAL")

    # -- API del diagrama ---------------------------------------------------
    def execute(self, query: str, params: list | tuple = ()) -> Any:
        """SELECT -> lista de dicts. Otras -> {"lastrowid", "rowcount"}."""
        with self._lock:
            cur = self._conn.execute(query, tuple(params))
            if cur.description is not None:
                return [dict(row) for row in cur.fetchall()]
            return {"lastrowid": cur.lastrowid, "rowcount": cur.rowcount}

    def init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(SCHEMA)

    # -- extension documentada ----------------------------------------------
    @contextmanager
    def transaction(self) -> Iterator[SQLiteDatabase]:
        with self._lock:
            if self._in_tx:            # transacciones anidadas = la exterior
                yield self
                return
            self._conn.execute("BEGIN IMMEDIATE")
            self._in_tx = True
            try:
                yield self
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise
            finally:
                self._in_tx = False

    def close(self) -> None:
        with self._lock:
            self._conn.close()
