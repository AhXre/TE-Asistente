"""P4 - Fechas, clasificador local y motor hibrido (sin internet)."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from device.contracts import Intents as I
from device.contracts import Transcript
from device.nlu.classifier import LocalFastClassifier
from device.nlu.date_normalizer import DateNormalizer, parse_spanish_datetime
from device.nlu.engine import HybridNLUEngine
from device.nlu.llm_client import LLMClient
from device.nlu.llm_parser import StructuredLLMParser

TZ = ZoneInfo("America/Mexico_City")
NOW = datetime(2026, 11, 23, 10, 0, tzinfo=TZ)   # lunes 10:00


@pytest.mark.parametrize("text, expected", [
    ("mañana a las 5", "2026-11-24T17:00"),
    ("hoy a las 7 y media de la noche", "2026-11-23T19:30"),
    ("el viernes a las 10 de la mañana", "2026-11-27T10:00"),
    ("en media hora", "2026-11-23T10:30"),
    ("en 10 minutos", "2026-11-23T10:10"),
    ("en una hora y media", "2026-11-23T11:30"),
    ("a las 6 menos cuarto", "2026-11-23T17:45"),
    ("el 25 de diciembre al mediodía", "2026-12-25T12:00"),
    ("pasado mañana a las 17:30", "2026-11-25T17:30"),
    ("a las 9 pm", "2026-11-23T21:00"),
    ("a las cinco y cuarto", "2026-11-23T17:15"),
    ("a las 7", "2026-11-24T07:00"),          # ya pasaron las 7 de hoy -> mañana
])
def test_spanish_datetimes(text, expected):
    parsed = parse_spanish_datetime(text, NOW)
    assert parsed.value is not None, text
    assert parsed.value.strftime("%Y-%m-%dT%H:%M") == expected


def test_date_without_time():
    parsed = parse_spanish_datetime("ir al gimnasio mañana", NOW)
    assert not parsed.has_time and parsed.day.isoformat() == "2026-11-24"


@pytest.mark.parametrize("text, intent", [
    ("¿Qué hora es?", I.CONSULTAR_HORA),
    ("¿Me dices la hora?", I.CONSULTAR_HORA),
    ("¿Qué horas son?", I.CONSULTAR_HORA),
    ("¿Qué día es hoy?", I.CONSULTAR_FECHA),
    ("¿A cuánto estamos?", I.CONSULTAR_FECHA),
    ("Recuérdame llamar al dentista mañana a las 5", I.CREAR_RECORDATORIO),
    ("Avísame a las 8 que saque la ropa", I.CREAR_RECORDATORIO),
    ("No me dejes olvidar comprar leche", I.CREAR_RECORDATORIO),
    ("¿Qué tengo mañana?", I.LISTAR_RECORDATORIOS),
    ("Lee mis recordatorios", I.LISTAR_RECORDATORIOS),
    ("Cámbialo a las 6", I.MODIFICAR_RECORDATORIO),
    ("Mueve lo del dentista al viernes", I.MODIFICAR_RECORDATORIO),
    ("Borra ese", I.ELIMINAR_RECORDATORIO),
    ("Ya no me recuerdes lo del gimnasio", I.ELIMINAR_RECORDATORIO),
    ("Pospónlo 10 minutos", I.POSPONER_RECORDATORIO),
    ("¿Qué es un transistor?", I.PREGUNTA_GENERAL),
    ("¿Qué puedes hacer?", I.AYUDA),
    ("Olvídalo", I.CANCELAR),
    ("Sí", I.CONFIRMAR),
    ("No", I.NEGAR),
    ("Ponme una canción de rock", I.DESCONOCIDO),
])
def test_classifier_intents(text, intent):
    assert LocalFastClassifier().predict_basic_intent(text).intent == intent


def _engine() -> HybridNLUEngine:
    # LLM sin configurar: prueba el modo sin conexion
    return HybridNLUEngine(LocalFastClassifier(), StructuredLLMParser(LLMClient(base_url="")), DateNormalizer())


def test_engine_create_reminder_full():
    r = _engine().parse(Transcript("Oye Nova, recuérdame llamar al dentista mañana a las 5", 0.9), None)
    assert r.intent == I.CREAR_RECORDATORIO
    assert r.slots["contenido"] == "llamar al dentista"
    assert r.slots["fecha_hora"].endswith("17:00:00-06:00")
    assert r.faltantes == []


def test_engine_reports_missing_time():
    r = _engine().parse(Transcript("Recuérdame ir al gimnasio mañana", 0.9), None)
    assert r.slots["contenido"] == "ir al gimnasio"
    assert r.faltantes == ["hora"]
    assert "fecha" in r.slots


def test_engine_reference_by_name_and_by_time():
    eng = _engine()
    assert eng.parse(Transcript("ya no me recuerdes lo del gimnasio", 0.9), None).referencia == "gimnasio"
    assert eng.parse(Transcript("borra el de las 5", 0.9), None).referencia == "@hora:17:00"
    assert eng.parse(Transcript("cámbialo a las 8", 0.9), None).referencia == "@ultimo"


def test_engine_recurrence():
    r = _engine().parse(Transcript("recuérdame tomar agua todos los días a las 9", 0.9), None)
    assert r.slots["recurrencia"] == "diaria"
    assert r.slots["contenido"] == "tomar agua"


def test_llm_layer_used_when_local_unsure(monkeypatch):
    client = LLMClient(base_url="http://fake")
    monkeypatch.setattr(client, "chat_json", lambda *a, **k: {
        "intent": "crear_recordatorio", "confidence": 0.91,
        "slots": {"contenido": "sacar la basura", "fecha_texto": "hoy a las 9 de la noche"}})
    eng = HybridNLUEngine(LocalFastClassifier(), StructuredLLMParser(client), DateNormalizer())
    r = eng.parse(Transcript("oye a ver si a las nueve de la noche saco la basura", 0.9), None)
    assert r.intent == I.CREAR_RECORDATORIO and r.slots["contenido"] == "sacar la basura"
    assert "T21:00" in r.slots["fecha_hora"]
