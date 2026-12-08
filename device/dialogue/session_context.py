"""P5 - SessionContext: memoria corta de la conversacion (TTL 2 minutos).

Guarda los ultimos 6 turnos, la ultima intencion, los parametros pendientes
(cuando el asistente pregunto algo) y el ultimo recordatorio mencionado, para
resolver "cambialo", "borra ese", "el de las 5" (criterio 3.4).

pending_slots usa estas llaves reservadas:
  _intent   : intencion que se esta completando o confirmando
  _awaiting : "confirmacion" | "contenido" | "hora" | "fecha_hora" | "nuevo_valor" | "eleccion"
  _options  : lista de candidatos cuando hubo ambiguedad
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from uuid import UUID

from device.contracts import utcnow


@dataclass
class SessionContext:
    recent_turns: list = field(default_factory=list)
    last_intent: Optional[str] = None
    pending_slots: dict = field(default_factory=dict)
    last_reminder_id: Optional[UUID] = None
    updated_at: datetime = field(default_factory=utcnow)

    def is_expired(self, ttl_sec: int = 120) -> bool:
        return (utcnow() - self.updated_at).total_seconds() > ttl_sec

    def clear(self) -> None:
        self.recent_turns = []
        self.last_intent = None
        self.pending_slots = {}
        self.last_reminder_id = None
        self.updated_at = utcnow()

    def touch(self) -> None:
        self.updated_at = utcnow()
