"""P1 - Maquina de estados: unica fuente de verdad del estado del asistente.

Ningun otro modulo cambia el estado. Todos escuchan state.changed.
Toda transicion que no este en valid_transitions se rechaza y se registra
(Arquitectura, Figura 2).
"""

from __future__ import annotations

import logging
import time
from typing import Optional

from device.contracts import AssistantState as S
from device.contracts import Topics
from device.core.event_bus import IEventBus

log = logging.getLogger("core.state")

# Transiciones validas (Figura 2 del documento de arquitectura)
DEFAULT_TRANSITIONS: dict[S, set[S]] = {
    S.ESPERA: {S.ESCUCHA, S.NOTIFICACION, S.PROCESAMIENTO, S.ERROR},
    S.ESCUCHA: {S.PROCESAMIENTO, S.ESPERA, S.ERROR},
    S.PROCESAMIENTO: {S.EJECUCION, S.RESPUESTA, S.ESCUCHA, S.ESPERA, S.ERROR},
    S.EJECUCION: {S.RESPUESTA, S.ERROR},
    S.RESPUESTA: {S.ESPERA, S.ESCUCHA, S.ERROR},
    S.NOTIFICACION: {S.ESCUCHA, S.ESPERA, S.ERROR},
    S.ERROR: {S.ESPERA},
}

# Tiempos limite por estado en segundos. Al vencerse, handle_timeout() aplica
# la transicion indicada. Son redes de seguridad: el flujo normal sale antes.
DEFAULT_TIMEOUTS: dict[S, tuple[float, S, str]] = {
    S.ESCUCHA: (12.0, S.ESPERA, "timeout_escucha"),
    S.PROCESAMIENTO: (15.0, S.ERROR, "timeout_procesamiento"),
    S.EJECUCION: (15.0, S.ERROR, "timeout_ejecucion"),
    S.RESPUESTA: (45.0, S.ESPERA, "timeout_respuesta"),
    S.NOTIFICACION: (60.0, S.ESPERA, "notificacion_sin_respuesta"),
    S.ERROR: (3.0, S.ESPERA, "recuperacion_automatica"),
}


class StateMachine:
    def __init__(self, bus: IEventBus,
                 valid_transitions: Optional[dict[S, set[S]]] = None,
                 timeouts: Optional[dict[S, tuple[float, S, str]]] = None) -> None:
        self.__bus = bus
        self.__current_state: S = S.ESPERA
        self.__valid_transitions = valid_transitions or DEFAULT_TRANSITIONS
        self.__timeouts = timeouts if timeouts is not None else DEFAULT_TIMEOUTS
        self.__entered_at = time.monotonic()

    def transition_to(self, target: S, trigger: str) -> bool:
        target = S(target)
        current = self.__current_state
        if target == current:
            # Re-entrar al mismo estado reinicia su temporizador (ej. ESCUCHA tras aclaracion)
            self.__entered_at = time.monotonic()
            return True
        if target not in self.__valid_transitions.get(current, set()):
            log.warning("transicion rechazada %s -> %s (trigger=%s)", current.value, target.value, trigger)
            return False
        self.__current_state = target
        self.__entered_at = time.monotonic()
        log.info("estado %s -> %s (%s)", current.value, target.value, trigger)
        self.__bus.publish(Topics.STATE_CHANGED, {
            "new_state": target.value,
            "previous_state": current.value,
            "reason": trigger,
        })
        return True

    def handle_timeout(self) -> None:
        rule = self.__timeouts.get(self.__current_state)
        if rule is None:
            return
        limit, target, reason = rule
        if time.monotonic() - self.__entered_at >= limit:
            if not self.transition_to(target, reason):
                # Si el destino no es valido, al menos volver a ESPERA via ERROR
                self.transition_to(S.ERROR, reason)

    def get_state(self) -> S:
        return self.__current_state
