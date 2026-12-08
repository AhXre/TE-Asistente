"""P5 - Habilidades basicas sin base de datos: TimeDateSkill, QASkill, HelpSkill."""

from __future__ import annotations

import difflib
import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

from device.contracts import Action, SkillResult
from device.contracts import Intents as I
from device.dialogue.phrasing import full_date
from device.dialogue.session_context import SessionContext
from device.nlu.date_normalizer import normalize_text
from device.nlu.llm_client import LLMClient, LLMUnavailable
from device.skills.base import ISkill

log = logging.getLogger("skills.basic")


class TimeDateSkill(ISkill):
    """Hora y fecha con el reloj local (NTP) y la zona del usuario. Funciona sin internet."""

    def __init__(self, timezone: str = "America/Mexico_City") -> None:
        self._tz = ZoneInfo(timezone)

    def can_handle(self, intent: str) -> bool:
        return intent in (I.CONSULTAR_HORA, I.CONSULTAR_FECHA)

    def handle(self, action: Action, ctx: SessionContext) -> SkillResult:
        now = datetime.now(self._tz)
        if action.intent == I.CONSULTAR_HORA:
            h12 = now.hour % 12 or 12
            verb = "Es la" if h12 == 1 else "Son las"
            period = ("de la madrugada" if now.hour < 6 else "de la mañana" if now.hour < 12
                      else "de la tarde" if now.hour < 20 else "de la noche")
            minutes = "en punto" if now.minute == 0 else f"con {now.minute} minuto{'s' if now.minute != 1 else ''}"
            return SkillResult(True, f"{verb} {h12} {minutes} {period}.", {"time": now.strftime("%H:%M")})

        dia = action.params.get("dia")
        target = now.date()
        if isinstance(dia, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", dia):
            target = datetime.fromisoformat(dia).date()
        delta = (target - now.date()).days
        label = {0: "Hoy es", 1: "Mañana será", -1: "Ayer fue", 2: "Pasado mañana será"}.get(delta, "Ese día es")
        return SkillResult(True, f"{label} {full_date(target)}.", {"date": target.isoformat()})


class QASkill(ISkill):
    """Preguntas basicas con alcance limitado. Sin red, responde desde un FAQ local."""

    SYSTEM = ("Eres Nova, un asistente de voz en español de México. Responde en 2 o 3 oraciones "
              "breves, claras y aptas para ser leídas en voz alta (sin listas, sin markdown, sin emojis). "
              "Tu alcance: tecnología, ciencia, cultura general y uso del asistente. Si la pregunta es "
              "médica, legal, financiera personal, peligrosa o fuera de ese alcance, responde exactamente: "
              "FUERA_DE_ALCANCE")

    def __init__(self, llm: Optional[LLMClient] = None, faq_path: Optional[Path] = None) -> None:
        self._llm = llm or LLMClient()
        self.__offline_faq_db: dict[str, str] = {}
        path = faq_path or Path(__file__).with_name("faq_es.json")
        try:
            self.__offline_faq_db = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            log.warning("FAQ offline no cargado: %s", exc)

    def can_handle(self, intent: str) -> bool:
        return intent == I.PREGUNTA_GENERAL

    def handle(self, action: Action, ctx: SessionContext) -> SkillResult:
        question = str(action.params.get("pregunta", "")).strip()
        if not question:
            return SkillResult(True, "¿Qué me quieres preguntar?", expect_reply=True)
        try:
            answer = self._llm.chat(self.SYSTEM, question, max_tokens=160, temperature=0.3).strip()
            if "FUERA_DE_ALCANCE" in answer:
                return SkillResult(True, "Esa pregunta está fuera de lo que puedo responder. Puedo ayudarte "
                                         "con tecnología, cultura general o con tus recordatorios.",
                                   {"scope": "out"})
            return SkillResult(True, _voice_clean(answer), {"source": "llm"})
        except LLMUnavailable:
            faq = self._faq_lookup(question)
            if faq:
                return SkillResult(True, faq, {"source": "faq"})
            return SkillResult(True, "Ahora no tengo conexión y no conozco esa respuesta. Pregúntame de nuevo "
                                     "cuando vuelva el internet.", {"source": "offline"})

    def _faq_lookup(self, question: str) -> Optional[str]:
        q = normalize_text(question)
        keys = list(self.__offline_faq_db)
        match = difflib.get_close_matches(q, keys, n=1, cutoff=0.6)
        if match:
            return self.__offline_faq_db[match[0]]
        for key in keys:  # coincidencia por palabras clave
            words = [w for w in key.split() if len(w) > 4]
            if words and all(w in q for w in words):
                return self.__offline_faq_db[key]
        return None


class HelpSkill(ISkill):
    def can_handle(self, intent: str) -> bool:
        return intent == I.AYUDA

    def handle(self, action: Action, ctx: SessionContext) -> SkillResult:
        return SkillResult(True, "Puedo decirte la hora y la fecha, crear, consultar, cambiar y borrar "
                                 "recordatorios, y responder preguntas de cultura general. Por ejemplo, "
                                 "di: recuérdame llamar al dentista mañana a las cinco.")


def _voice_clean(text: str) -> str:
    text = re.sub(r"[*_#`>\[\]]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    sentences = re.split(r"(?<=[.!?])\s+", text)
    return " ".join(sentences[:3])

