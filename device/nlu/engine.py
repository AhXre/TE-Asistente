"""P4 - HybridNLUEngine: clasificador local + LLM + validacion de fechas.

1. LocalFastClassifier (ms, offline). Si su confianza >= 0.85 se usa directo.
2. Si no, StructuredLLMParser (entiende parafrasis). Si falla o no hay red,
   se queda el resultado local: el asistente nunca se bloquea por el LLM.
3. DateNormalizer convierte fechas a ISO con la zona del usuario.
4. Se calculan los parametros faltantes por intencion (los usa el dialogo).

NO decide que hacer con la intencion: eso es del DialogueManager (P5).
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from device.contracts import IntentResult, Transcript
from device.contracts import Intents as I
from device.nlu.classifier import REF_LAST, LocalFastClassifier
from device.nlu.date_normalizer import DateNormalizer
from device.nlu.llm_client import LLMUnavailable
from device.nlu.llm_parser import StructuredLLMParser

log = logging.getLogger("nlu.engine")

FAST_PATH_CONFIDENCE = 0.85


class HybridNLUEngine:
    def __init__(self, fast_clf: LocalFastClassifier, llm_parser: Optional[StructuredLLMParser],
                 date_norm: DateNormalizer) -> None:
        self.__fast_clf = fast_clf
        self.__llm_parser = llm_parser
        self.__date_norm = date_norm

    def parse(self, transcript: Transcript, ctx: Any) -> IntentResult:
        text = (transcript.text or "").strip()
        if not text:
            return IntentResult.unknown()

        result = self.__fast_clf.predict_basic_intent(text)
        if result.confidence < FAST_PATH_CONFIDENCE and self.__llm_parser is not None and self.__llm_parser.available:
            try:
                llm = self.__llm_parser.extract_intent_and_slots(text, _summarize(ctx))
                if llm.confidence >= result.confidence:
                    # conserva fecha detectada localmente si el LLM no la dio
                    if "fecha_texto" in result.slots and "fecha_texto" not in llm.slots:
                        llm.slots["fecha_texto"] = result.slots["fecha_texto"]
                    result = llm
            except LLMUnavailable as exc:
                log.info("LLM no disponible, uso clasificador local: %s", exc)

        result.slots = self.__date_norm.normalize_slots(result.slots)
        if result.intent in (I.MODIFICAR_RECORDATORIO, I.ELIMINAR_RECORDATORIO,
                             I.COMPLETAR_RECORDATORIO, I.POSPONER_RECORDATORIO):
            result.referencia = result.referencia or str(result.slots.get("referencia") or REF_LAST)
            result.slots["referencia"] = result.referencia
        if result.intent == I.PREGUNTA_GENERAL and not result.slots.get("pregunta"):
            result.slots["pregunta"] = text
        result.faltantes = _missing(result)
        log.info("NLU %r -> %s (%.2f) %s faltan=%s", text, result.intent, result.confidence,
                 {k: v for k, v in result.slots.items() if k != "_texto"}, result.faltantes)
        return result


def _missing(r: IntentResult) -> list[str]:
    s = r.slots
    missing: list[str] = []
    if r.intent == I.CREAR_RECORDATORIO:
        if not s.get("contenido"):
            missing.append("contenido")
        if not s.get("fecha_hora"):
            missing.append("hora" if s.get("fecha") else "fecha_hora")
    elif r.intent == I.MODIFICAR_RECORDATORIO:
        if not any(s.get(k) for k in ("fecha_hora", "fecha", "hora", "contenido")):
            missing.append("nuevo_valor")
    return missing


def _summarize(ctx: Any) -> str:
    turns = getattr(ctx, "recent_turns", None) or []
    lines = [f"U: {t.get('user', '')} | A: {t.get('assistant', '')}" for t in turns[-3:]]
    last = getattr(ctx, "last_intent", None)
    if last:
        lines.append(f"ultima intencion: {last}")
    return "\n".join(lines)
