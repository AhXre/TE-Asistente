"""P4 - StructuredLLMParser: segunda capa del NLU (parafrasis y extraccion).

Pide al LLM un JSON con forma fija y lo valida. La fecha se pide como texto
("manana a las 5") y la convierte DateNormalizer de forma determinista: asi
un LLM nunca inventa una fecha mal calculada.
"""

from __future__ import annotations

import logging
from typing import Optional

from device.contracts import IntentResult, Intents
from device.nlu.llm_client import LLMClient, LLMUnavailable

log = logging.getLogger("nlu.llm_parser")

SYSTEM_PROMPT = """Eres el modulo NLU de un asistente de voz en espanol de Mexico.
Clasifica la frase del usuario en UNA intencion y extrae parametros.
Intenciones validas:
- consultar_hora
- consultar_fecha            slots: dia ("hoy", "manana", "ayer", "el viernes"...)
- crear_recordatorio         slots: contenido (que recordar, sin la fecha), fecha_texto (fecha/hora tal como la dijo), recurrencia (null|"diaria"|"semanal"|"mensual")
- listar_recordatorios       slots: fecha_texto (opcional), consulta (palabra a buscar, opcional)
- modificar_recordatorio     slots: referencia (de que recordatorio habla, o "@ultimo" si dice "ese", "lo", "cambialo"), fecha_texto (nueva fecha/hora), contenido (nuevo texto, opcional)
- eliminar_recordatorio      slots: referencia
- posponer_recordatorio      slots: minutos (entero)
- completar_recordatorio     (el usuario dice que ya lo hizo)
- pregunta_general           slots: pregunta
- ayuda, cancelar, confirmar, negar
- desconocido                (si no es ninguna)
Responde SOLO con JSON con esta forma exacta:
{"intent": "...", "confidence": 0.0-1.0, "slots": {...}}
No inventes datos que el usuario no dijo. Si falta la fecha u hora, no la pongas."""

ALLOWED_SLOTS = {"contenido", "fecha_texto", "recurrencia", "referencia", "pregunta", "minutos", "dia", "consulta"}


class StructuredLLMParser:
    def __init__(self, client: Optional[LLMClient] = None) -> None:
        self._client = client or LLMClient()

    @property
    def available(self) -> bool:
        return self._client.configured

    def extract_intent_and_slots(self, text: str, ctx: str) -> IntentResult:
        """ctx: resumen breve del contexto de la sesion (ultimos turnos)."""
        user = f"Contexto reciente:\n{ctx or '(sin contexto)'}\n\nFrase del usuario: {text}"
        data = self._client.chat_json(SYSTEM_PROMPT, user, max_tokens=250)
        intent = str(data.get("intent", Intents.DESCONOCIDO))
        if intent not in Intents.ALL:
            raise LLMUnavailable(f"intencion invalida del LLM: {intent}")
        try:
            confidence = max(0.0, min(1.0, float(data.get("confidence", 0.7))))
        except (TypeError, ValueError):
            confidence = 0.7
        raw_slots = data.get("slots") or {}
        slots = {k: v for k, v in raw_slots.items() if k in ALLOWED_SLOTS and v not in (None, "", [])} \
            if isinstance(raw_slots, dict) else {}
        slots["_texto"] = text
        referencia = slots.get("referencia")
        return IntentResult(intent=intent, confidence=confidence, slots=slots,
                            referencia=str(referencia) if referencia else None)
