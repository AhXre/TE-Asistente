"""P8 - PostgresRepository: acceso a datos del backend (fuente de verdad).

Reglas de sincronizacion (Arquitectura, 5.4):
- Cada escritura aceptada incrementa `version` y recibe un `seq` global nuevo.
- Conflictos: gana la ultima version aceptada por el servidor.
- Borrados = lapidas (deleted_at). Una lapida nunca se "resucita" con una
  edicion vieja que llegue despues.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Optional

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.models import Counter, Device, FiredEvent, PushToken, Reminder, Turn, User, UserSettings, now_utc
from app.schemas import ReminderDTO, SettingsDTO, TurnDTO


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    """Al leer: SQLite devuelve fechas sin zona; siempre se guardaron en UTC."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Al escribir: todo se guarda en UTC. SQLite descarta la zona horaria, y
    sin esta conversion las 17:00-06:00 se guardarian como 17:00 UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def reminder_to_dto(r: Reminder) -> ReminderDTO:
    return ReminderDTO(id=r.id, user_id=r.user_id, content=r.content, due_at=_aware(r.due_at),  # type: ignore[arg-type]
                       recurrence=r.recurrence, status=r.status, origin=r.origin,  # type: ignore[arg-type]
                       version=r.version, updated_at=_aware(r.updated_at), deleted_at=_aware(r.deleted_at))


class PostgresRepository:
    def __init__(self, session_factory: sessionmaker) -> None:
        self._sf = session_factory

    # -- API del diagrama ---------------------------------------------------
    def upsert_reminder(self, dto: ReminderDTO, user_id: Optional[str] = None) -> ReminderDTO:
        owner = user_id or dto.user_id
        if not owner:
            raise ValueError("user_id requerido")
        with self._sf.begin() as s:
            row = s.get(Reminder, dto.id)
            seq = self._next_seq(s)
            if row is None:
                row = Reminder(id=dto.id, user_id=owner)
                s.add(row)
                row.version = 0
            elif row.user_id != owner:
                raise PermissionError("el recordatorio pertenece a otro usuario")
            elif row.deleted_at is not None and dto.deleted_at is None:
                # Lapida: se ignora la edicion, pero se reenvia el estado real al cliente
                row.seq = seq
                return reminder_to_dto(row)
            row.content = dto.content
            row.due_at = _utc(dto.due_at)  # type: ignore[assignment]
            row.recurrence = dto.recurrence
            row.status = dto.status
            row.origin = dto.origin
            row.deleted_at = _utc(dto.deleted_at)
            row.version = (row.version or 0) + 1
            row.seq = seq
            row.updated_at = now_utc()
            s.flush()
            return reminder_to_dto(row)

    def get_changes_since(self, user_id: str, cursor: int) -> list:
        with self._sf() as s:
            rows = s.scalars(select(Reminder).where(Reminder.user_id == user_id, Reminder.seq > cursor)
                             .order_by(Reminder.seq)).all()
            return [(r.seq, reminder_to_dto(r)) for r in rows]

    def save_turn(self, turn: TurnDTO) -> None:
        with self._sf.begin() as s:
            if s.get(Turn, turn.id) is None:
                s.add(Turn(id=turn.id, user_id=turn.user_id, device_id=turn.device_id, user_text=turn.user_text,
                           intent=turn.intent, response_text=turn.response_text, created_at=_utc(turn.created_at)))

    # -- consultas para la API ------------------------------------------------
    def current_cursor(self) -> int:
        with self._sf() as s:
            c = s.get(Counter, "reminders")
            return c.value if c else 0

    def list_reminders(self, user_id: str, start: Optional[datetime] = None, end: Optional[datetime] = None,
                       q: Optional[str] = None, include_done: bool = True) -> list[ReminderDTO]:
        with self._sf() as s:
            stmt = select(Reminder).where(Reminder.user_id == user_id, Reminder.deleted_at.is_(None))
            if start:
                stmt = stmt.where(Reminder.due_at >= _utc(start))
            if end:
                stmt = stmt.where(Reminder.due_at < _utc(end))
            if q:
                stmt = stmt.where(Reminder.content.ilike(f"%{q}%"))
            if not include_done:
                stmt = stmt.where(Reminder.status != "done")
            return [reminder_to_dto(r) for r in s.scalars(stmt.order_by(Reminder.due_at)).all()]

    def get_reminder(self, user_id: str, reminder_id: str) -> Optional[ReminderDTO]:
        with self._sf() as s:
            r = s.get(Reminder, reminder_id)
            return reminder_to_dto(r) if r and r.user_id == user_id else None

    def due_for_push(self, now: datetime, window_sec: int = 120) -> list[ReminderDTO]:
        from datetime import timedelta
        with self._sf() as s:
            stmt = select(Reminder).where(Reminder.deleted_at.is_(None),
                                          Reminder.status.in_(("pending", "snoozed")),
                                          Reminder.due_at <= now,
                                          Reminder.due_at > now - timedelta(seconds=window_sec))
            return [reminder_to_dto(r) for r in s.scalars(stmt).all()]

    def list_turns(self, user_id: str, q: Optional[str] = None, limit: int = 200) -> list[TurnDTO]:
        with self._sf() as s:
            stmt = select(Turn).where(Turn.user_id == user_id)
            if q:
                stmt = stmt.where(or_(Turn.user_text.ilike(f"%{q}%"), Turn.response_text.ilike(f"%{q}%")))
            rows = s.scalars(stmt.order_by(Turn.created_at.desc()).limit(limit)).all()
            return [TurnDTO(id=t.id, user_id=t.user_id, device_id=t.device_id, user_text=t.user_text,
                            intent=t.intent, response_text=t.response_text, created_at=_aware(t.created_at))  # type: ignore[arg-type]
                    for t in rows]

    # -- usuarios, ajustes, dispositivos, push -------------------------------
    def create_user(self, email: str, password_hash: str) -> str:
        with self._sf.begin() as s:
            if s.scalar(select(User).where(User.email == email)) is not None:
                raise ValueError("ese correo ya esta registrado")
            user = User(email=email, password_hash=password_hash)
            s.add(user)
            s.flush()
            s.add(UserSettings(user_id=user.id))
            return user.id

    def find_user(self, email: str) -> Optional[User]:
        with self._sf() as s:
            return s.scalar(select(User).where(User.email == email))

    def get_settings(self, user_id: str) -> SettingsDTO:
        with self._sf() as s:
            row = s.get(UserSettings, user_id)
            if row is None:
                return SettingsDTO(user_id=user_id)
            return SettingsDTO(user_id=user_id, assistant_name=row.assistant_name, voice=row.voice,
                               quiet_hours=row.quiet_hours, timezone=row.timezone)

    def put_settings(self, user_id: str, dto: SettingsDTO) -> SettingsDTO:
        with self._sf.begin() as s:
            row = s.get(UserSettings, user_id) or UserSettings(user_id=user_id)
            row.assistant_name, row.voice = dto.assistant_name, dto.voice
            row.quiet_hours, row.timezone = dto.quiet_hours, dto.timezone
            s.add(row)
        return self.get_settings(user_id)

    def start_pairing(self, token: str, name: str, app_version: str) -> str:
        with self._sf.begin() as s:
            dev = s.scalar(select(Device).where(Device.pairing_token == token))
            if dev is None:
                dev = Device(id=str(uuid.uuid4()), pairing_token=token, name=name, app_version=app_version)
                s.add(dev)
            return dev.id

    def complete_pairing(self, token: str, user_id: str) -> Optional[Device]:
        with self._sf.begin() as s:
            dev = s.scalar(select(Device).where(Device.pairing_token == token))
            if dev is None:
                return None
            dev.user_id, dev.paired = user_id, True
            return dev

    def pairing_status(self, token: str) -> Optional[Device]:
        with self._sf() as s:
            return s.scalar(select(Device).where(Device.pairing_token == token))

    def get_device(self, device_id: str) -> Optional[Device]:
        with self._sf() as s:
            return s.get(Device, device_id)

    def list_devices(self, user_id: str) -> list[dict]:
        with self._sf() as s:
            rows = s.scalars(select(Device).where(Device.user_id == user_id)).all()
            return [{"id": d.id, "name": d.name, "last_state": d.last_state,
                     "last_seen_at": _aware(d.last_seen_at).isoformat() if d.last_seen_at else None,  # type: ignore[union-attr]
                     "app_version": d.app_version} for d in rows]

    def set_device_state(self, device_id: str, state: str) -> None:
        with self._sf.begin() as s:
            s.execute(update(Device).where(Device.id == device_id).values(last_state=state, last_seen_at=now_utc()))

    def add_push_token(self, user_id: str, token: str, platform: str) -> None:
        with self._sf.begin() as s:
            row = s.get(PushToken, token) or PushToken(token=token, user_id=user_id)
            row.user_id, row.platform = user_id, platform
            s.add(row)

    def push_tokens(self, user_id: str) -> list[str]:
        with self._sf() as s:
            return list(s.scalars(select(PushToken.token).where(PushToken.user_id == user_id)).all())

    def claim_fire(self, fire_id: str, user_id: str) -> bool:
        """True si este fire_id no se habia notificado antes (y lo registra)."""
        with self._sf.begin() as s:
            if s.get(FiredEvent, fire_id) is not None:
                return False
            s.add(FiredEvent(fire_id=fire_id, user_id=user_id))
            return True

    # -- internos -----------------------------------------------------------
    @staticmethod
    def _next_seq(s: Session) -> int:
        counter = s.get(Counter, "reminders", with_for_update=True)
        if counter is None:
            counter = Counter(name="reminders", value=0)
            s.add(counter)
        counter.value += 1
        s.flush()
        return counter.value
