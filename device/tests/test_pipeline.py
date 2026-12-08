"""Integracion: ciclo completo con los modulos reales (NLU, dialogo, skills, SQLite).

Solo STT y TTS son dobles de prueba. Estas pruebas son la evidencia de los
criterios 2.3, 3.2, 3.4 y 6.1: el ciclo voz -> accion -> respuesta -> expresion.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from device.contracts import AssistantState as S
from device.contracts import ReminderDTO, Topics
from device.core.orchestrator import AssistantOrchestrator
from device.core.state_machine import StateMachine
from device.dialogue.manager import DialogueManager
from device.dialogue.session_context import SessionContext
from device.nlu.classifier import LocalFastClassifier
from device.nlu.date_normalizer import DateNormalizer
from device.nlu.engine import HybridNLUEngine
from device.nlu.llm_client import LLMClient
from device.nlu.llm_parser import StructuredLLMParser
from device.skills.base import SkillRouter
from device.skills.basic import HelpSkill, QASkill, TimeDateSkill
from device.storage.reminder_skill import ReminderSkill
from device.storage.scheduler import LocalReminderScheduler

from .conftest import FakeSTT, FakeTTS, settle

TZ = ZoneInfo("America/Mexico_City")


class Harness:
    def __init__(self, bus, repo, outbox, stt_text: str = "", tts_fail: bool = False) -> None:
        self.bus = bus
        self.repo = repo
        self.outbox = outbox
        self.sm = StateMachine(bus)
        self.ctx = SessionContext()
        offline_llm = LLMClient(base_url="")
        self.router = SkillRouter()
        for skill in (TimeDateSkill(), ReminderSkill(repo, outbox), QASkill(offline_llm), HelpSkill()):
            self.router.register(skill)
        self.stt = FakeSTT(stt_text)
        self.tts = FakeTTS(bus, fail=tts_fail)
        self.orch = AssistantOrchestrator(
            bus, self.sm, stt=self.stt,
            nlu=HybridNLUEngine(LocalFastClassifier(), StructuredLLMParser(offline_llm), DateNormalizer()),
            dialogue=DialogueManager(self.ctx), router=self.router, tts=self.tts, session_context=self.ctx)
        self.task: asyncio.Task | None = None

    async def __aenter__(self) -> Harness:
        self.task = asyncio.create_task(self.orch.start_pipeline())
        await settle(3)
        return self

    async def __aexit__(self, *exc) -> None:
        self.orch.shutdown()
        if self.task:
            await asyncio.wait_for(self.task, 2)

    async def type(self, text: str) -> str:
        self.bus.publish(Topics.TEXT_INPUT, {"text": text, "source": "test"})
        await settle(20)
        return self.tts.spoken[-1] if self.tts.spoken else ""

    async def speak(self, text: str, confidence: float = 0.9) -> str:
        """Simula el flujo real por voz: wake word -> ESCUCHA -> audio.captured."""
        self.stt.text, self.stt.confidence = text, confidence
        self.bus.publish(Topics.WAKE_DETECTED, {"source": "mic", "confidence": 0.95})
        await settle(2)
        if self.sm.get_state() != S.ESCUCHA:
            raise AssertionError(f"no paso a ESCUCHA, esta en {self.sm.get_state()}")
        self.bus.publish(Topics.AUDIO_CAPTURED, {"duration_ms": 1500, "pcm_data": b"\x01\x00" * 2400,
                                                 "sample_rate": 16000})
        await settle(20)
        return self.tts.spoken[-1] if self.tts.spoken else ""


async def test_full_voice_cycle_creates_reminder(bus, recorder, repo, outbox):
    async with Harness(bus, repo, outbox) as h:
        reply = await h.speak("Oye Nova, recuérdame llamar al dentista mañana a las 5")
    assert reply.startswith("Listo, te recuerdo llamar al dentista mañana a las 5 de la tarde")
    assert recorder.states() == ["ESPERA", "ESCUCHA", "PROCESAMIENTO", "EJECUCION", "RESPUESTA", "ESPERA"]
    saved = repo.find_by_query("dentista")
    assert len(saved) == 1 and saved[0].due_at.hour == 17
    # Regla del manual: la escritura dejo rastro en la outbox
    assert outbox.pending_count() == 1
    assert Topics.TTS_AMPLITUDE in recorder.topics() and Topics.TURN_COMPLETED in recorder.topics()


async def test_context_dialogue_from_architecture_doc(bus, recorder, repo, outbox):
    """Dialogo de la seccion 3.4: pide la hora faltante y luego 'cambialo a las 8'."""
    async with Harness(bus, repo, outbox) as h:
        assert await h.type("Recuérdame ir al gimnasio mañana") == "¿A qué hora?"
        assert h.sm.get_state() == S.ESCUCHA                     # espera la respuesta
        assert (await h.type("A las 7")).startswith("Listo, te recuerdo ir al gimnasio mañana a las 7 de la mañana")
        assert (await h.type("Mejor cámbialo a las 8")) == "Hecho, lo moví a mañana a las 8 de la mañana."
    gym = repo.find_by_query("gimnasio")[0]
    tomorrow = datetime.now(TZ).date() + timedelta(days=1)
    assert gym.due_at.date() == tomorrow and gym.due_at.hour == 8


async def test_delete_always_asks_confirmation(bus, repo, outbox):
    async with Harness(bus, repo, outbox) as h:
        await h.type("recuérdame pagar la luz el viernes a las 10")
        assert (await h.type("ya no me recuerdes lo de la luz")) == "¿Borro el recordatorio de pagar la luz?"
        assert repo.find_by_query("luz")                       # aun no se borra
        assert (await h.type("sí")).startswith("Listo, borré el recordatorio de pagar la luz")
    assert repo.find_by_query("luz") == []


async def test_ambiguous_reference_offers_options(bus, repo, outbox):
    now = datetime.now(TZ)
    for content in ("llamar a mamá", "llamar al banco"):
        repo.save(ReminderDTO.new(content, now + timedelta(days=1)))
    async with Harness(bus, repo, outbox) as h:
        reply = await h.type("borra lo de llamar")
        assert reply.startswith("Tienes dos:") and reply.endswith("¿Cuál borro?")
        assert (await h.type("el del banco")) == "¿Borro el recordatorio de llamar al banco?"
        await h.type("sí")
    assert [r.content for r in repo.find_by_query("")] == ["llamar a mamá"]


async def test_unknown_and_low_stt_confidence(bus, recorder, repo, outbox):
    async with Harness(bus, repo, outbox) as h:
        assert (await h.type("ponme una canción de rock")).startswith("No sé hacer eso todavía")
        assert (await h.speak("algo raro", confidence=0.2)) == "No te escuché bien, ¿me lo repites?"
        assert h.sm.get_state() == S.ESCUCHA                    # reintenta una vez
        h.bus.publish(Topics.AUDIO_CAPTURED, {"duration_ms": 900, "pcm_data": b"\x01\x00" * 100, "sample_rate": 16000})
        await settle(20)
        assert h.tts.spoken[-1] == "Sigo sin entenderte. Llámame cuando quieras."
        assert h.sm.get_state() == S.ESPERA


async def test_silence_returns_to_espera(bus, recorder, repo, outbox):
    async with Harness(bus, repo, outbox):
        bus.publish(Topics.BUTTON_PRESSED, {"type": "short"})
        await settle(2)
        bus.publish(Topics.AUDIO_CAPTURED, {"duration_ms": 0, "pcm_data": b"", "sample_rate": 16000})
        await settle(5)
    assert recorder.states()[-2:] == ["ESCUCHA", "ESPERA"]


async def test_past_time_asks_to_move_to_tomorrow(bus, repo, outbox):
    past = (datetime.now(TZ) - timedelta(hours=2)).replace(minute=0)
    hour12 = past.hour % 12 or 12
    period = "de la mañana" if past.hour < 12 else "de la noche" if past.hour >= 20 else "de la tarde"
    async with Harness(bus, repo, outbox) as h:
        reply = await h.type(f"recuérdame regar las plantas hoy a las {hour12} {period}")
        if past.date() != datetime.now(TZ).date():
            pytest.skip("cerca de medianoche")
        assert reply.startswith("Esa hora ya pasó.")
        await h.type("sí")
    assert repo.find_by_query("plantas")[0].due_at.date() > datetime.now(TZ).date()


async def test_skill_crash_goes_to_error_then_recovers(bus, recorder, repo, outbox, monkeypatch):
    async with Harness(bus, repo, outbox) as h:
        def boom(*_a, **_k):
            raise RuntimeError("disco lleno")
        monkeypatch.setattr(repo, "save", boom)
        reply = await h.type("recuérdame algo importante mañana a las 9")
        assert reply == "No pude completar eso."
        assert h.sm.get_state() == S.ERROR
    assert outbox.pending_count() == 0          # sin cambios parciales


async def test_tts_failure_does_not_block(bus, recorder, repo, outbox):
    async with Harness(bus, repo, outbox, tts_fail=True) as h:
        await h.type("¿qué hora es?")
        assert h.sm.get_state() == S.ESPERA
    assert any(t.startswith("Son las") or t.startswith("Es la") for t in recorder.said())


async def test_due_reminder_notifies_and_snoozes(bus, recorder, repo, outbox):
    rem = repo.save(ReminderDTO.new("tomar la pastilla", datetime.now(TZ) - timedelta(seconds=5)))
    async with Harness(bus, repo, outbox) as h:
        LocalReminderScheduler(repo, bus).fire_due()
        await settle(20)
        assert "NOTIFICACION" in recorder.states()
        assert h.tts.spoken[-1].startswith("Recordatorio: tomar la pastilla")
        assert h.sm.get_state() == S.ESCUCHA
        assert (await h.type("pospónlo 10 minutos")) == "De acuerdo, te lo recuerdo en 10 minutos."
    snoozed = repo.get(rem.id)
    assert snoozed.status == "snoozed" and snoozed.due_at > datetime.now(TZ) + timedelta(minutes=9)


async def test_time_date_help_and_offline_faq(bus, repo, outbox):
    async with Harness(bus, repo, outbox) as h:
        assert (await h.type("¿Qué día es hoy?")).startswith("Hoy es")
        assert "recordatorios" in await h.type("¿Qué puedes hacer?")
        assert "interruptor" in await h.type("¿Qué es un transistor?")


async def test_list_reminders_by_day(bus, repo, outbox):
    async with Harness(bus, repo, outbox) as h:
        await h.type("recuérdame llamar al dentista mañana a las 5")
        await h.type("recuérdame ir al súper mañana a las 7 de la noche")
        reply = await h.type("¿Qué tengo mañana?")
    assert reply.startswith("Tienes 2 recordatorios para mañana")
    assert "dentista" in reply and "super" in reply
