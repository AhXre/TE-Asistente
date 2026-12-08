"""P6 - LocalReminderRepository: CRUD tipado de recordatorios en SQLite.

REGLA DEL MANUAL: toda creacion, edicion o borrado escribe tambien en la
outbox, en la misma transaccion. Por eso el repositorio lo hace solo, y nadie
puede olvidarlo. La unica excepcion es track=False, que usa exclusivamente el
DeviceSyncClient al aplicar cambios que ya vienen de la nube (si no, cada
cambio rebotaria entre dispositivo y servidor para siempre).

find_by_query(text_or_date) acepta:
  ""                      -> recordatorios activos (no hechos ni borrados), por fecha
  "@id:<uuid>"            -> uno por id (incluye hechos, excluye borrados)
  "@due"                  -> vencidos y pendientes de disparar (lo usa el scheduler)
  "@hora:HH:MM"           -> activos a esa hora local
  "YYYY-MM-DD"            -> activos de ese dia (hora local)
  "YYYY-MM-DD..YYYY-MM-DD"-> activos en ese rango de dias
  cualquier otro texto    -> busqueda por palabras en el contenido (sin acentos)
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, time, timedelta
from typing import Optional
from uuid import UUID
from zoneinfo import ZoneInfo

from device.contracts import ReminderDTO, utcnow
from device.nlu.date_normalizer import normalize_text
from device.storage.database import SQLiteDatabase
from device.storage.outbox import OutboxQueueRepository

ACTIVE = "status IN ('pending','snoozed','fired') AND deleted_at IS NULL"
STOPWORDS = {"el", "la", "los", "las", "de", "del", "al", "a", "que", "mi", "mis", "un", "una", "por", "para", "y", "lo"}


def _utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        raise ValueError("due_at debe tener zona horaria")
    return dt.astimezone(UTC).replace(microsecond=0).isoformat()


class LocalReminderRepository:
    def __init__(self, db: SQLiteDatabase, timezone_name: str = "America/Mexico_City") -> None:
        self.__db = db
        self._outbox = OutboxQueueRepository(db)
        self._tz = ZoneInfo(timezone_name)

    # -- API del diagrama ---------------------------------------------------
    def save(self, reminder: ReminderDTO, *, track: bool = True) -> ReminderDTO:
        if not reminder.content.strip():
            raise ValueError("el recordatorio necesita contenido")
        if track:
            reminder.updated_at = utcnow()
        with self.__db.transaction():
            self.__db.execute(
                """INSERT INTO reminders(id, user_id, content, content_norm, due_at, recurrence, status,
                                         origin, version, updated_at, deleted_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET user_id=excluded.user_id, content=excluded.content,
                     content_norm=excluded.content_norm, due_at=excluded.due_at, recurrence=excluded.recurrence,
                     status=excluded.status, origin=excluded.origin, version=excluded.version,
                     updated_at=excluded.updated_at, deleted_at=excluded.deleted_at""",
                self._row(reminder),
            )
            if track:
                self._outbox.enqueue_change("reminder", "upsert", reminder.to_dict())
        return reminder

    def find_by_query(self, text_or_date: str) -> list:
        q = (text_or_date or "").strip()
        if q.startswith("@id:"):
            return self._select("id = ? AND deleted_at IS NULL", [q[4:]])
        if q == "@due":
            return self._select("status IN ('pending','snoozed') AND deleted_at IS NULL AND due_at <= ?",
                                [_utc(utcnow())])
        if q.startswith("@hora:"):
            hh, mm = q[6:].split(":")
            return [r for r in self._select(ACTIVE, [])
                    if r.due_at.astimezone(self._tz).strftime("%H:%M") == f"{int(hh):02d}:{int(mm):02d}"]
        m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:\.\.(\d{4}-\d{2}-\d{2}))?", q)
        if m:
            start = datetime.combine(datetime.fromisoformat(m.group(1)).date(), time(0), tzinfo=self._tz)
            last = datetime.fromisoformat(m.group(2) or m.group(1)).date()
            end = datetime.combine(last, time(0), tzinfo=self._tz) + timedelta(days=1)
            return self._select(f"{ACTIVE} AND due_at >= ? AND due_at < ?", [_utc(start), _utc(end)])
        if not q:
            return self._select(ACTIVE, [])
        words = [w for w in normalize_text(q).split() if w not in STOPWORDS and len(w) > 2]
        if not words:
            return self._select(ACTIVE, [])
        clause = " AND ".join("content_norm LIKE ?" for _ in words)
        results = self._select(f"{ACTIVE} AND {clause}", [f"%{w}%" for w in words])
        if not results and len(words) > 1:   # tolerante: basta con una palabra
            clause = " OR ".join("content_norm LIKE ?" for _ in words)
            results = self._select(f"{ACTIVE} AND ({clause})", [f"%{w}%" for w in words])
        return results

    def update(self, reminder: ReminderDTO, *, track: bool = True) -> ReminderDTO:
        if not self.find_by_query(f"@id:{reminder.id}"):
            raise KeyError(f"recordatorio {reminder.id} no existe")
        return self.save(reminder, track=track)

    def soft_delete(self, id: UUID, *, track: bool = True) -> bool:
        found = self.find_by_query(f"@id:{id}")
        if not found:
            return False
        reminder: ReminderDTO = found[0]
        reminder.deleted_at = utcnow()
        self.save(reminder, track=track)
        return True

    # -- internos -----------------------------------------------------------
    def _select(self, where: str, params: list) -> list:
        rows = self.__db.execute(f"SELECT * FROM reminders WHERE {where} ORDER BY due_at", params)
        return [self._dto(r) for r in rows]

    @staticmethod
    def _row(r: ReminderDTO) -> tuple:
        return (str(r.id), str(r.user_id) if r.user_id else None, r.content, normalize_text(r.content),
                _utc(r.due_at), r.recurrence, r.status, r.origin, int(r.version),
                r.updated_at.astimezone(UTC).isoformat(),
                r.deleted_at.astimezone(UTC).isoformat() if r.deleted_at else None)

    def _dto(self, row: dict) -> ReminderDTO:
        dto = ReminderDTO.from_dict(row)
        dto.due_at = dto.due_at.astimezone(self._tz)
        return dto

    def get(self, id: UUID) -> Optional[ReminderDTO]:
        found = self.find_by_query(f"@id:{id}")
        return found[0] if found else None
