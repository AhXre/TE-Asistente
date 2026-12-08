"""P4 - LocalFastClassifier: primera capa del NLU, local y en milisegundos.

Reconoce por reglas las intenciones frecuentes y extrae parametros basicos.
Garantiza que hora, fecha y recordatorios funcionen sin internet. Lo que no
reconozca con seguridad lo resuelve el StructuredLLMParser (segunda capa).

Llaves de slots que produce:
  contenido, fecha_texto, recurrencia, referencia, pregunta, minutos, dia, _texto
"""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from device.contracts import IntentResult
from device.contracts import Intents as I
from device.nlu.date_normalizer import normalize_text, parse_spanish_datetime, strip_datetime_expressions

REF_LAST = "@ultimo"   # referencia al ultimo recordatorio mencionado

_FILLER = r"^(oye|oiga|hey|nova|por favor|porfa|me puedes|puedes|podrias|quiero que|necesito que)\s+"


def _clean(text: str) -> str:
    t = normalize_text(text)
    prev = None
    while prev != t:
        prev = t
        t = re.sub(_FILLER, "", t)
    return t


RULES: list[tuple[str, str, float]] = [
    # (intencion, regex sobre texto normalizado, confianza)
    (I.CANCELAR, r"^(olvidalo|cancela|cancelalo|dejalo|ya no|no importa|nada|olvida eso|para|detente|alto)( ya| gracias| asi)?$", 0.95),
    (I.CONFIRMAR, r"^(si|sip|claro|correcto|afirmativo|dale|ok|okay|de acuerdo|hazlo|esta bien|adelante|exacto|asi es|por supuesto|si por favor|si claro|si hazlo|si borralo|confirmo)( por favor| gracias)?$", 0.95),
    (I.NEGAR, r"^(no|nop|nel|negativo|para nada|no gracias|mejor no|no lo hagas)$", 0.95),
    (I.AYUDA, r"\b(que puedes hacer|que sabes hacer|ayuda|ayudame|como funcionas|como te uso|que haces|para que sirves)\b", 0.92),
    (I.COMPLETAR_RECORDATORIO, r"^(ya lo hice|ya quedo|hecho|listo|ya|descartalo|marcalo como hecho|ya esta|completado|terminado)$", 0.9),
    (I.POSPONER_RECORDATORIO, r"\b(pospon|posponlo|posponer|pospone|aplaza|aplazalo|recuerdamelo (otra vez )?(en|mas tarde)|mas tarde|dame (\w+ )?minutos)\b", 0.9),
    (I.CONSULTAR_HORA, r"\b(que horas? (es|son)|me (dices|das|puedes decir) la hora|dime la hora|la hora por favor|tienes hora|que hora tienes)\b", 0.95),
    (I.CONSULTAR_FECHA, r"\b(que (dia|fecha) (es|sera|fue|cae)|a (cuanto|que) estamos|que dia es hoy|que fecha|en que dia estamos|dime la fecha)\b", 0.95),
    (I.ELIMINAR_RECORDATORIO, r"\b(borra|borralo|borrala|elimina|eliminalo|quita|quitalo|ya no me recuerdes|cancela el recordatorio|cancela lo de|cancela la|borrar)\b", 0.9),
    (I.MODIFICAR_RECORDATORIO, r"\b(cambia|cambialo|cambiala|mueve|muevelo|muevela|reprograma|reprogramalo|recorre|recorrelo|mejor (a las|el|para)|pasalo)\b", 0.88),
    (I.LISTAR_RECORDATORIOS, r"\b(que tengo|lee mis|dime mis|muestrame mis|cuales son mis|mis recordatorios|mis pendientes|tengo algo|que recordatorios|tengo recordatorios|que hay (para|en))\b", 0.92),
    (I.CREAR_RECORDATORIO, r"\b(recuerdame|recordarme|recordar|avisame|no me dejes olvidar|pon(me)? un recordatorio|crea(r)? un recordatorio|agenda(me)?|anota que|apunta que)\b", 0.92),
    (I.PREGUNTA_GENERAL, r"^(que es|que son|quien (es|fue|invento|descubrio)|cuantos|cuantas|como (funciona|se hace|se dice)|por que|cual es|cuales son|explicame|que significa|donde (esta|queda)|cuando (fue|es|se))\b", 0.85),
]

_RECURRENCE = [
    (r"\b(todos los dias|cada dia|diario|diariamente)\b", "diaria"),
    (r"\b(cada semana|semanal|semanalmente|todas las semanas)\b", "semanal"),
    (r"\b(todos los|cada) (lunes|martes|miercoles|jueves|viernes|sabados?|domingos?)\b", "semanal"),
    (r"\b(cada mes|mensual|mensualmente|todos los meses)\b", "mensual"),
]


class LocalFastClassifier:
    def __init__(self, timezone: str = "America/Mexico_City") -> None:
        self._tz = ZoneInfo(timezone)

    def predict_basic_intent(self, text: str) -> IntentResult:
        t = _clean(text)
        if not t:
            return IntentResult.unknown()
        now = datetime.now(self._tz)
        for intent, pattern, conf in RULES:
            if re.search(pattern, t):
                result = IntentResult(intent=intent, confidence=conf, slots={"_texto": text})
                self._extract_slots(result, t, now)
                return result
        # Desconocido, pero conserva fecha/hora por si responde a una aclaracion ("a las 7")
        result = IntentResult(intent=I.DESCONOCIDO, confidence=0.0, slots={"_texto": text})
        parsed = parse_spanish_datetime(t, now)
        if parsed.has_time or parsed.has_date:
            result.slots["fecha_texto"] = t
        return result

    # -- extraccion de parametros -------------------------------------------
    def _extract_slots(self, r: IntentResult, t: str, now: datetime) -> None:
        parsed = parse_spanish_datetime(t, now)
        if parsed.has_time or parsed.has_date:
            r.slots["fecha_texto"] = t

        if r.intent == I.CREAR_RECORDATORIO:
            for pattern, value in _RECURRENCE:
                if re.search(pattern, t):
                    r.slots["recurrencia"] = value
                    t = re.sub(pattern, " ", t)
                    break
            content = strip_datetime_expressions(t, now)
            content = re.sub(r"^.*?\b(recuerdame|recordarme|recordar|avisame|no me dejes olvidar|"
                             r"pon(me)? un recordatorio|crea(r)? un recordatorio|agenda(me)?|anota que|apunta que)\b",
                             "", content).strip()
            content = re.sub(r"^(que|de|para|a|el|la)\s+", "", content).strip()
            content = re.sub(r"^(que|de|para)\s+", "", content).strip()
            content = re.sub(r"\s+(para|a|el|de)$", "", content).strip()
            if content:
                r.slots["contenido"] = content

        elif r.intent in (I.MODIFICAR_RECORDATORIO, I.ELIMINAR_RECORDATORIO, I.COMPLETAR_RECORDATORIO,
                          I.POSPONER_RECORDATORIO):
            ref = _extract_reference(t, now)
            r.referencia = ref
            if ref:
                r.slots["referencia"] = ref
            if r.intent == I.POSPONER_RECORDATORIO:
                m = re.search(r"\b(\d{1,3}|cinco|diez|quince|veinte|treinta|media hora|una hora)\s*(minutos?|hora)?", t)
                if m:
                    word = m.group(1)
                    minutes = {"cinco": 5, "diez": 10, "quince": 15, "veinte": 20, "treinta": 30,
                               "media hora": 30, "una hora": 60}.get(word)
                    if minutes is None and word.isdigit():
                        minutes = int(word) * (60 if (m.group(2) or "").startswith("hora") else 1)
                    r.slots["minutos"] = minutes or 10
                else:
                    r.slots["minutos"] = 10
                r.slots.pop("fecha_texto", None)

        elif r.intent == I.LISTAR_RECORDATORIOS:
            m = re.search(r"\b(?:del?|sobre|de la)\s+([a-z ]{3,40})$", t)
            if m and not parse_spanish_datetime(m.group(1), now).has_date:
                r.slots["consulta"] = m.group(1).strip()

        elif r.intent == I.CONSULTAR_FECHA:
            for word in ("pasado manana", "manana", "ayer", "hoy"):
                if re.search(r"\b" + word + r"\b", t):
                    r.slots["dia"] = word
                    break
            r.slots.pop("fecha_texto", None)

        elif r.intent == I.PREGUNTA_GENERAL:
            r.slots["pregunta"] = r.slots["_texto"]
            r.slots.pop("fecha_texto", None)


def _extract_reference(t: str, now: datetime) -> str:
    m = re.search(r"\b(?:lo|la|el|el recordatorio|recordatorio)\s+(?:de|del|de la|de los|de las)\s+(.+)$", t)
    if m:
        target = m.group(1)
        if re.match(r"^(?:las?\s+)?\d", target) or re.match(r"^las?\s", target):
            parsed = parse_spanish_datetime("a " + target if not target.startswith("a ") else target, now)
            if parsed.has_time and parsed.value is not None:
                return "@hora:" + parsed.value.strftime("%H:%M")
        ref = strip_datetime_expressions(target, now)
        ref = re.sub(r"\s+(al|a|para|el|del)$", "", ref).strip()
        if ref:
            return ref
    m = re.search(r"\bya no me recuerdes\s+(?:lo\s+)?(?:de|del|de la)?\s*(.+)$", t)
    if m:
        ref = strip_datetime_expressions(m.group(1), now).strip()
        if ref:
            return ref
    m = re.search(r"\b(?:borra|elimina|quita|cancela|mueve|cambia)\s+(?:el|la)\s+(?!recordatorio\b)([a-z]{4,}(?: [a-z]+){0,3})$", t)
    if m:
        ref = strip_datetime_expressions(m.group(1), now).strip()
        if ref and ref not in ("ultimo", "anterior"):
            return ref
    return REF_LAST
