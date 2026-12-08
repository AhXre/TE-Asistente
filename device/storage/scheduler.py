"""P6 - LocalReminderScheduler: dispara recordatorios a la hora, aun sin internet.

Cada segundo busca recordatorios vencidos ("@due"). Por cada uno:
  - publica reminder.due con un fire_id unico (id + hora programada), para que
    ninguna plataforma notifique dos veces el mismo disparo;
  - si es recurrente, lo reprograma a la siguiente ocurrencia;
  - si no, lo marca como "fired" (queda activo hasta que el usuario lo marque
    como hecho o lo posponga).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Optional
from uuid import UUID

from device.contracts import ReminderDTO, Topics, utcnow
from device.core.event_bus import IEventBus
from device.storage.reminder_repository import LocalReminderRepository

log = logging.getLogger("storage.scheduler")


def next_occurrence(reminder: ReminderDTO, after: datetime) -> Optional[datetime]:
    rule = (reminder.recurrence or "").strip()
    if not rule:
        return None
    due = reminder.due_at
    if rule == "diaria":
        step = timedelta(days=1)
    elif rule == "semanal":
        step = timedelta(weeks=1)
    elif rule == "mensual":
        from dateutil.relativedelta import relativedelta
        nxt = due
        while nxt <= after:
            nxt = nxt + relativedelta(months=1)
        return nxt
    else:
        try:
            from dateutil.rrule import rrulestr
            return rrulestr(rule, dtstart=due).after(after)
        except Exception:
            log.warning("recurrencia invalida %r; se trata como unica", rule)
            return None
    nxt = due
    while nxt <= after:
        nxt += step
    return nxt


class LocalReminderScheduler:
    def __init__(self, repo: LocalReminderRepository, bus: IEventBus, interval_sec: float = 1.0) -> None:
        self.__repo = repo
        self.__bus = bus
        self._interval = interval_sec
        self._running = False

    async def check_due_loop(self) -> None:
        self._running = True
        last_beat = 0.0
        loop = asyncio.get_running_loop()
        while self._running:
            try:
                self.fire_due()
            except Exception as exc:
                log.exception("error revisando recordatorios")
                self.__bus.publish(Topics.ERROR_MODULE, {"module": "scheduler", "error": repr(exc)})
            if loop.time() - last_beat > 2.0:
                last_beat = loop.time()
                self.__bus.publish(Topics.HEARTBEAT, {"module": "scheduler"})
            await asyncio.sleep(self._interval)

    def stop(self) -> None:
        self._running = False

    def fire_due(self) -> int:
        """Una pasada de revision (separada para poder probarla sin bucle)."""
        fired = 0
        now = utcnow()
        for reminder in self.__repo.find_by_query("@due"):
            fire_id = f"{reminder.id}:{reminder.due_at.astimezone(UTC).replace(microsecond=0).isoformat()}"
            late_min = (now - reminder.due_at).total_seconds() / 60
            nxt = next_occurrence(reminder, now)
            if nxt is not None:
                reminder.due_at = nxt
                reminder.status = "pending"
            else:
                reminder.status = "fired"
            self.__repo.update(reminder)
            self.__bus.publish(Topics.REMINDER_DUE, {
                "reminder_id": str(reminder.id), "content": reminder.content,
                "fire_id": fire_id, "late_minutes": round(max(0.0, late_min), 1),
            })
            fired += 1
            log.info("recordatorio disparado: %s", reminder.content)
        return fired

    def snooze_reminder(self, id: UUID, minutes: int) -> None:
        reminder = self.__repo.get(id)
        if reminder is None:
            raise KeyError(f"recordatorio {id} no existe")
        reminder.due_at = (utcnow() + timedelta(minutes=max(1, int(minutes)))).astimezone(reminder.due_at.tzinfo)
        reminder.status = "snoozed"
        self.__repo.update(reminder)
