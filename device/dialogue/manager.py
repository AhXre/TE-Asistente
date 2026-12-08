"""P5 - DialogueManager: decide que hacer con una intencion segun el contexto.

Entradas no reconocidas, incompletas o ambiguas (Arquitectura, criterio 2.3):
  confianza < 0.6          -> "No se hacer eso todavia..." (no ejecuta nada)
  0.6 <= confianza < 0.8   -> pide confirmacion antes de ejecutar
  faltan parametros        -> pregunta el dato y conserva el resto
  eliminar_*               -> siempre se confirma (lo pide ReminderSkill con el nombre real)
  respuesta a una pregunta -> completa la intencion pendiente

No toca la base de datos ni el estado del asistente: solo devuelve un Action.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, time
from typing import Optional
from zoneinfo import ZoneInfo

from device.contracts import Action, IntentResult
from device.contracts import ActionType as AT
from device.contracts import Intents as I
from device.dialogue.phrasing import human_datetime
from device.dialogue.session_context import SessionContext
from device.nlu.date_normalizer import normalize_text

log = logging.getLogger("dialogue")

LOW_CONFIDENCE = 0.6
CONFIRM_CONFIDENCE = 0.8
CONTEXT_TTL_SEC = 120
DEFAULT_TZ = "America/Mexico_City"
RESERVED = ("_intent", "_awaiting", "_options", "_retries")

UNKNOWN_REPLY = ("No sé hacer eso todavía. Puedo darte la hora y la fecha, crear recordatorios "
                 "o responder preguntas.")

QUESTIONS = {
    "contenido": "¿Qué quieres que te recuerde?",
    "hora": "¿A qué hora?",
    "fecha_hora": "¿Para cuándo y a qué hora?",
    "nuevo_valor": "¿A qué día u hora lo cambio?",
}


class DialogueManager:
    def __init__(self, context: SessionContext) -> None:
        self.__context = context

    @property
    def context(self) -> SessionContext:
        return self.__context

    # -- API del diagrama ---------------------------------------------------
    def process_intent(self, intent_res: IntentResult) -> Action:
        ctx = self.__context
        if ctx.is_expired(CONTEXT_TTL_SEC):
            ctx.clear()
        ctx.touch()
        intent_res = self.resolve_anaphora(intent_res)

        if ctx.pending_slots:
            action = self._continue_pending(intent_res)
            if action is not None:
                ctx.last_intent = action.intent
                return action

        action = self.check_confidence_thresholds(intent_res)
        ctx.last_intent = action.intent
        return action

    def resolve_anaphora(self, intent_res: IntentResult) -> IntentResult:
        """Convierte "@ultimo" ("cambialo", "borra ese") en el id del ultimo recordatorio."""
        ref = intent_res.referencia
        if ref == "@ultimo" and self.__context.last_reminder_id is not None:
            ref = f"@id:{self.__context.last_reminder_id}"
            intent_res.referencia = ref
            intent_res.slots["referencia"] = ref
        return intent_res

    def check_confidence_thresholds(self, intent_res: IntentResult) -> Action:
        ctx = self.__context
        intent = intent_res.intent
        params = _public(intent_res.slots)
        if intent_res.referencia:
            params["referencia"] = intent_res.referencia

        if intent == I.CANCELAR:
            ctx.pending_slots = {}
            return Action(AT.RESPOND, intent, clarification_prompt="De acuerdo, lo cancelo.")
        if intent == I.NEGAR:
            return Action(AT.RESPOND, intent, clarification_prompt="Está bien.")
        if intent == I.CONFIRMAR:
            return Action(AT.RESPOND, intent, clarification_prompt="Perfecto. ¿Necesitas algo más?")
        if intent == I.DESCONOCIDO or intent_res.confidence < LOW_CONFIDENCE:
            return Action(AT.RESPOND, I.DESCONOCIDO, clarification_prompt=UNKNOWN_REPLY)

        if intent_res.faltantes:
            missing = intent_res.faltantes[0]
            ctx.pending_slots = {"_intent": intent, "_awaiting": missing, **params}
            return Action(AT.CLARIFY, intent, params, clarification_prompt=QUESTIONS.get(missing, "¿Me das más detalles?"))

        # eliminar_*: la confirmacion la pide ReminderSkill, que ya sabe CUAL recordatorio es
        # (asi primero resuelve la ambiguedad y luego pregunta "¿Borro el de X?")
        if intent_res.confidence < CONFIRM_CONFIDENCE and intent != I.ELIMINAR_RECORDATORIO:
            ctx.pending_slots = {"_intent": intent, "_awaiting": "confirmacion", **params}
            return Action(AT.CONFIRM, intent, params, requires_confirmation=True,
                          clarification_prompt=_confirm_question(intent, params))

        return Action(AT.EXECUTE, intent, params)

    # -- continuacion de una pregunta pendiente ------------------------------
    def _continue_pending(self, new: IntentResult) -> Optional[Action]:
        ctx = self.__context
        pending = dict(ctx.pending_slots)
        awaiting = pending.get("_awaiting")
        pending_intent = str(pending.get("_intent", ""))

        if new.intent in (I.CANCELAR, I.NEGAR):
            ctx.pending_slots = {}
            return Action(AT.RESPOND, I.CANCELAR,
                          clarification_prompt="De acuerdo, no lo hago." if awaiting == "confirmacion"
                          else "De acuerdo, lo dejo así.")

        if awaiting == "confirmacion":
            if new.intent == I.CONFIRMAR:
                ctx.pending_slots = {}
                params = _public(pending)
                params["confirmado"] = True
                return Action(AT.EXECUTE, pending_intent, params)
            if _is_new_request(new):
                ctx.pending_slots = {}
                return None
            return Action(AT.CONFIRM, pending_intent, _public(pending), requires_confirmation=True,
                          clarification_prompt="Perdona, ¿sí o no?")

        if awaiting == "eleccion":
            choice = _match_option(new, pending.get("_options") or [])
            if choice is not None:
                ctx.pending_slots = {}
                params = _public(pending)
                params["referencia"] = f"@id:{choice}"
                params.pop("confirmado", None)   # borrar: la habilidad pedira confirmacion
                return Action(AT.EXECUTE, pending_intent, params)
            if _is_new_request(new):
                ctx.pending_slots = {}
                return None
            return Action(AT.CLARIFY, pending_intent, _public(pending),
                          clarification_prompt="¿Cuál de ellos? Dime el nombre.")

        # Esperaba un dato: contenido, hora, fecha_hora o nuevo_valor
        if _is_new_request(new) and new.intent != pending_intent:
            ctx.pending_slots = {}
            return None
        merged = _merge(pending, new)
        still_missing = _still_missing(pending_intent, merged)
        if still_missing:
            retries = int(pending.get("_retries", 0)) + 1
            if retries > 2:
                ctx.pending_slots = {}
                return Action(AT.RESPOND, I.CANCELAR,
                              clarification_prompt="No logré entender el dato. Intentémoslo de nuevo más tarde.")
            ctx.pending_slots = {**merged, "_intent": pending_intent, "_awaiting": still_missing, "_retries": retries}
            return Action(AT.CLARIFY, pending_intent, _public(merged),
                          clarification_prompt=QUESTIONS.get(still_missing, "¿Me das más detalles?"))
        ctx.pending_slots = {}
        return Action(AT.EXECUTE, pending_intent, _public(merged))


# ---------------------------------------------------------------- helpers
def _public(slots: dict) -> dict:
    return {k: v for k, v in slots.items() if k not in RESERVED and k != "_texto"}


def _is_new_request(new: IntentResult) -> bool:
    return new.intent not in (I.DESCONOCIDO, I.CONFIRMAR, I.NEGAR) and new.confidence >= 0.85


def _merge(pending: dict, new: IntentResult) -> dict:
    merged = {k: v for k, v in pending.items() if k not in ("_awaiting", "_retries")}
    s = new.slots
    awaiting = pending.get("_awaiting")
    if awaiting == "contenido":
        text = normalize_text(str(s.get("contenido") or s.get("_texto") or ""))
        text = re.sub(r"^(que|de|a|para)\s+", "", text).strip()
        if text:
            merged["contenido"] = text
    for key in ("fecha_hora", "fecha", "hora", "contenido") if awaiting != "contenido" else ("fecha_hora", "fecha", "hora"):
        if s.get(key):
            merged[key] = s[key]
    # Combina el dia que ya se sabia con la hora nueva ("manana" + "a las 7")
    if merged.get("fecha") and merged.get("hora") and (not s.get("fecha") or awaiting == "hora"):
        base = datetime.fromisoformat(str(merged.get("fecha_hora"))) if merged.get("fecha_hora") else None
        tz = base.tzinfo if base and base.tzinfo else ZoneInfo(DEFAULT_TZ)
        hh, mm = (int(x) for x in str(merged["hora"]).split(":"))
        day = datetime.fromisoformat(str(merged["fecha"])).date()
        merged["fecha_hora"] = datetime.combine(day, time(hh, mm), tzinfo=tz).isoformat()
    return merged


def _still_missing(intent: str, slots: dict) -> Optional[str]:
    if intent == I.CREAR_RECORDATORIO:
        if not slots.get("contenido"):
            return "contenido"
        if not slots.get("fecha_hora"):
            return "hora" if slots.get("fecha") else "fecha_hora"
    if intent == I.MODIFICAR_RECORDATORIO and not any(slots.get(k) for k in ("fecha_hora", "fecha", "hora", "contenido")):
        return "nuevo_valor"
    return None


def _match_option(new: IntentResult, options: list) -> Optional[str]:
    text = normalize_text(str(new.slots.get("_texto", "")))
    ordinals = {"primero": 0, "primer": 0, "primera": 0, "segundo": 1, "segunda": 1, "tercero": 2, "tercera": 2,
                "ultimo": -1, "ultima": -1}
    for word, idx in ordinals.items():
        if re.search(r"\b" + word + r"\b", text) and options:
            try:
                return str(options[idx]["id"])
            except IndexError:
                return None
    for opt in options:
        content = normalize_text(str(opt.get("content", "")))
        words = [w for w in content.split() if len(w) > 3]
        if content and (content in text or any(w in text for w in words)):
            return str(opt["id"])
    return None


def _describe_ref(ref: Optional[str]) -> str:
    if not ref or ref == "@ultimo" or str(ref).startswith("@id:"):
        return "ese recordatorio"
    if str(ref).startswith("@hora:"):
        return f"el recordatorio de las {str(ref)[6:]}"
    return f"el recordatorio de {ref}"


def _confirm_question(intent: str, params: dict) -> str:
    if intent == I.CREAR_RECORDATORIO:
        when = human_datetime(params.get("fecha_hora"))
        return f"¿Quieres que te recuerde {params.get('contenido', 'eso')} {when}?".replace("  ", " ")
    if intent == I.MODIFICAR_RECORDATORIO:
        return f"¿Cambio {_describe_ref(params.get('referencia'))}?"
    if intent == I.PREGUNTA_GENERAL:
        return f"¿Me preguntas: {params.get('pregunta', '')}?"
    nice = intent.replace("_", " ")
    return f"¿Quieres que haga esto: {nice}?"
