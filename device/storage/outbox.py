"""P6 - OutboxQueueRepository: cola de cambios pendientes de subir a la nube.

Cada creacion, edicion o borrado local deja un registro aqui. El
DeviceSyncClient (P8) la vacia cuando hay red. Mientras no haya red, los
cambios se acumulan y nada se pierde (offline primero).
"""

from __future__ import annotations

import json
from typing import Any

from device.contracts import utcnow
from device.storage.database import SQLiteDatabase


class OutboxQueueRepository:
    def __init__(self, db: SQLiteDatabase) -> None:
        self.__db = db

    def enqueue_change(self, entity: str, op: str, payload: dict) -> None:
        entity_id = payload.get("id")
        self.__db.execute(
            "INSERT INTO outbox_queue(entity, op, entity_id, payload, created_at) VALUES (?,?,?,?,?)",
            (entity, op, str(entity_id) if entity_id else None,
             json.dumps(payload, ensure_ascii=False, default=str), utcnow().isoformat()),
        )

    def get_pending_batch(self, limit: int = 50) -> list:
        rows = self.__db.execute(
            "SELECT id, entity, op, entity_id, payload, created_at, attempts FROM outbox_queue ORDER BY id LIMIT ?",
            (limit,),
        )
        for row in rows:
            row["payload"] = json.loads(row["payload"])
        return rows

    def mark_synced(self, outbox_ids: list, new_cursor: int) -> None:
        with self.__db.transaction():
            if outbox_ids:
                marks = ",".join("?" for _ in outbox_ids)
                self.__db.execute(f"DELETE FROM outbox_queue WHERE id IN ({marks})", list(outbox_ids))
            if new_cursor is not None and new_cursor >= self.get_cursor():
                self.__db.execute("INSERT OR REPLACE INTO sync_state(key, value) VALUES ('cursor', ?)",
                                  (str(int(new_cursor)),))

    # -- extensiones documentadas (docs/CONTRATOS.md) -----------------------
    def get_cursor(self) -> int:
        rows: Any = self.__db.execute("SELECT value FROM sync_state WHERE key='cursor'")
        return int(rows[0]["value"]) if rows else 0

    def pending_count(self) -> int:
        rows: Any = self.__db.execute("SELECT COUNT(*) AS n FROM outbox_queue")
        return int(rows[0]["n"])

    def bump_attempts(self, outbox_ids: list) -> None:
        if outbox_ids:
            marks = ",".join("?" for _ in outbox_ids)
            self.__db.execute(f"UPDATE outbox_queue SET attempts = attempts + 1 WHERE id IN ({marks})",
                              list(outbox_ids))
