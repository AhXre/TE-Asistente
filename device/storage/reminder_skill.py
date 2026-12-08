"""P6 - ReminderSkill: crear, consultar, modificar, borrar, posponer y completar.

Implementa ISkill. Toda la persistencia pasa por LocalReminderRepository,
que registra cada cambio en la outbox (criterio 3.2, funciona sin internet).
"""

from __future__ import annotations

import logging
from datetime import datetime, time, timedelta
from typing import Optional, Union
from uuid import UUID
from zoneinfo import ZoneInfo

from device.contracts import Action, ReminderDTO, SkillResult, utcnow
from device.contracts import Intents as I
from device.dialogue.phrasing import human_date, human_datetime, human_time
from device.dialogue.session_context import SessionContext
from device.skills.base import ISkill
from device.storage.outbox import OutboxQueueRepository
from device.storage.reminder_repository import LocalReminderRepository

log = logging.getLogger("skills.reminder")

HANDLED = (I.CREAR_RECORDATORIO, I.LISTAR_RECORDATORIOS, I.MODIFICAR_RECORDATORIO, I.ELIMINAR_RECORDATORIO,
           I.POSPONER_RECORDATORIO, I.COMPLETAR_RECORDATORIO)


class ReminderSkill(ISkill):
    def __init__(self, repo: LocalReminderRepository, outbox: OutboxQueueRepository,
                 timezone: str = "America/Mexico_City", user_id: Optional[UUID] = None) -> None:
        self.__repo = repo
        self.__outbox = outbox
        self._tz = ZoneInfo(timezone)
        self._user_id = user_id

    def can_handle(self, intent: str) -> bool:
        return intent in HANDLED

    def handle(self, action: Action, ctx: SessionContext) -> SkillResult:
        handler = {
            I.CREAR_RECORDATORIO: self._create,
            I.LISTAR_RECORDATORIOS: self._list,
            I.MODIFICAR_RECORDATORIO: self._modify,
            I.ELIMINAR_RECORDATORIO: self._delete,
            I.POSPONER_RECORDATORIO: self._snooze,
            I.COMPLETAR_RECORDATORIO: self._complete,
        }[action.intent]
        result = handler(action.params, ctx, action.intent)
        result.data.setdefault("pending_sync", self.__outbox.pending_count())
        return result

    # ------------------------------------------------------------ crear
    def _create(self, p: dict, ctx: SessionContext, intent: str) -> SkillResult:
        content = str(p.get("contenido", "")).strip()
        due = self._dt(p.get("fecha_hora"))
        if not content or due is None:
            return SkillResult(False, "Me faltan datos para crear el recordatorio.", {"missing": True})
        now = datetime.now(self._tz)
        if due < now - timedelta(minutes=1) and not p.get("confirmado"):
            tomorrow = due + timedelta(days=1)
            while tomorrow < now:
                tomorrow += timedelta(days=1)
            ctx.pending_slots = {"_intent": I.CREAR_RECORDATORIO, "_awaiting": "confirmacion",
                                 "contenido": content, "fecha_hora": tomorrow.isoformat(),
                                 "recurrencia": p.get("recurrencia")}
            return SkillResult(True, f"Esa hora ya pasó. ¿Lo pongo para {human_datetime(tomorrow, now)}?",
                               {"past": True}, expect_reply=True)
        reminder = ReminderDTO.new(content=content, due_at=due, recurrence=p.get("recurrencia") or None,
                                   user_id=self._user_id, origin="device")
        self.__repo.save(reminder)
        ctx.last_reminder_id = reminder.id
        extra = {"diaria": " todos los días", "semanal": " cada semana", "mensual": " cada mes"}.get(
            str(reminder.recurrence), "")
        return SkillResult(True, f"Listo, te recuerdo {content} {human_datetime(due, now)}{extra}.",
                           {"reminder": reminder.to_dict()})

    # ----------------------------------------------------------- listar
    def _list(self, p: dict, ctx: SessionContext, intent: str) -> SkillResult:
        now = datetime.now(self._tz)
        label = ""
        if p.get("consulta"):
            items = self.__repo.find_by_query(str(p["consulta"]))
            label = f" sobre {p['consulta']}"
        elif p.get("fecha") or p.get("fecha_hora"):
            day = str(p.get("fecha") or self._dt(p["fecha_hora"]).date().isoformat())  # type: ignore[union-attr]
            items = self.__repo.find_by_query(day)
            label = " para " + human_date(datetime.fromisoformat(day).date(), now.date())
        else:
            items = [r for r in self.__repo.find_by_query("") if r.status != "fired" or r.due_at > now - timedelta(hours=12)]
        if not items:
            return SkillResult(True, f"No tienes recordatorios{label}.", {"items": []})
        if len(items) == 1:
            ctx.last_reminder_id = items[0].id
        parts = [f"{r.content} {human_datetime(r.due_at, now)}" for r in items[:5]]
        more = f" y {len(items) - 5} más" if len(items) > 5 else ""
        n = len(items)
        head = f"Tienes {n} recordatorio{'s' if n != 1 else ''}{label}: "
        return SkillResult(True, head + "; ".join(parts) + more + ".", {"items": [r.to_dict() for r in items]})

    # --------------------------------------------------------- modificar
    def _modify(self, p: dict, ctx: SessionContext, intent: str) -> SkillResult:
        target = self._resolve(p.get("referencia"), ctx, intent, p)
        if isinstance(target, SkillResult):
            return target
        now = datetime.now(self._tz)
        local_due = target.due_at.astimezone(self._tz)
        new_due = local_due
        if p.get("hora") and not p.get("fecha"):
            hh, mm = (int(x) for x in str(p["hora"]).split(":"))
            new_due = datetime.combine(local_due.date(), time(hh, mm), tzinfo=self._tz)
        elif p.get("fecha_hora"):
            new_due = self._dt(p["fecha_hora"]) or local_due
        elif p.get("fecha"):
            new_due = datetime.combine(datetime.fromisoformat(str(p["fecha"])).date(), local_due.timetz())
        if p.get("contenido"):
            target.content = str(p["contenido"])
        target.due_at = new_due
        if target.status in ("fired", "snoozed") and new_due > now:
            target.status = "pending"
        self.__repo.update(target)
        ctx.last_reminder_id = target.id
        return SkillResult(True, f"Hecho, lo moví a {human_datetime(new_due, now)}.", {"reminder": target.to_dict()})

    # ----------------------------------------------------------- borrar
    def _delete(self, p: dict, ctx: SessionContext, intent: str) -> SkillResult:
        target = self._resolve(p.get("referencia"), ctx, intent, p)
        if isinstance(target, SkillResult):
            return target
        if not p.get("confirmado"):
            ctx.pending_slots = {"_intent": intent, "_awaiting": "confirmacion", "referencia": f"@id:{target.id}"}
            return SkillResult(True, f"¿Borro el recordatorio de {target.content}?", expect_reply=True)
        self.__repo.soft_delete(target.id)
        if ctx.last_reminder_id == target.id:
            ctx.last_reminder_id = None
        return SkillResult(True, f"Listo, borré el recordatorio de {target.content}.", {"deleted": str(target.id)})

    # --------------------------------------------------------- posponer
    def _snooze(self, p: dict, ctx: SessionContext, intent: str) -> SkillResult:
        target = self._resolve(p.get("referencia"), ctx, intent, p)
        if isinstance(target, SkillResult):
            return target
        minutes = int(p.get("minutos") or 10)
        target.due_at = (utcnow() + timedelta(minutes=minutes)).astimezone(self._tz)
        target.status = "snoozed"
        self.__repo.update(target)
        ctx.last_reminder_id = target.id
        unit = "minuto" if minutes == 1 else "minutos"
        return SkillResult(True, f"De acuerdo, te lo recuerdo en {minutes} {unit}.", {"reminder": target.to_dict()})

    # -------------------------------------------------------- completar
    def _complete(self, p: dict, ctx: SessionContext, intent: str) -> SkillResult:
        target = self._resolve(p.get("referencia"), ctx, intent, p)
        if isinstance(target, SkillResult):
            return target
        target.status = "done"
        self.__repo.update(target)
        return SkillResult(True, "Muy bien, lo marqué como hecho.", {"reminder": target.to_dict()})

    # ----------------------------------------------------------- comunes
    def _resolve(self, ref: Optional[str], ctx: SessionContext, intent: str, p: dict) -> Union[ReminderDTO, SkillResult]:
        ref = (ref or "@ultimo").strip()
        if ref.startswith("@id:"):
            found = self.__repo.find_by_query(ref)
            if found:
                return found[0]
            return SkillResult(True, "Ese recordatorio ya no existe.", {"not_found": True})
        if ref == "@ultimo":
            if ctx.last_reminder_id is not None:
                found = self.__repo.find_by_query(f"@id:{ctx.last_reminder_id}")
                if found:
                    return found[0]
            candidates = self.__repo.find_by_query("")
            what = "ningún recordatorio"
        elif ref.startswith("@hora:"):
            candidates = self.__repo.find_by_query(ref)
            what = "un recordatorio a esa hora"
        else:
            candidates = self.__repo.find_by_query(ref)
            what = f"un recordatorio de {ref}"
        if not candidates:
            return SkillResult(True, f"No encontré {what}.", {"not_found": True})
        if len(candidates) == 1:
            return candidates[0]
        options = candidates[:3]
        ctx.pending_slots = {"_intent": intent, "_awaiting": "eleccion",
                             "_options": [{"id": str(r.id), "content": r.content} for r in options],
                             **{k: v for k, v in p.items() if k not in ("referencia",)}}
        names = [f"{r.content} {human_time(r.due_at.astimezone(self._tz))}" for r in options]
        listed = ", ".join(names[:-1]) + f" y {names[-1]}"
        count = {2: "dos", 3: "tres"}.get(len(options), str(len(options)))
        verb = {I.ELIMINAR_RECORDATORIO: "borro", I.MODIFICAR_RECORDATORIO: "cambio",
                I.POSPONER_RECORDATORIO: "pospongo"}.get(intent, "elijo")
        return SkillResult(True, f"Tienes {count}: {listed}. ¿Cuál {verb}?",
                           {"ambiguous": [str(r.id) for r in options]}, expect_reply=True)

    def _dt(self, value: object) -> Optional[datetime]:
        if not value:
            return None
        dt = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
        return dt if dt.tzinfo else dt.replace(tzinfo=self._tz)
