"""Fixtures y dobles de prueba (mocks) compartidos.

Los dobles implementan los mismos puertos que los modulos reales, como pide el
manual (paso 4: "prueba local con datos falsos antes de integrar").
"""

from __future__ import annotations

import asyncio
from typing import Optional

import pytest

from device.contracts import AudioSegment, Topics, Transcript
from device.core.event_bus import AsyncEventBus
from device.storage.database import SQLiteDatabase
from device.storage.outbox import OutboxQueueRepository
from device.storage.reminder_repository import LocalReminderRepository


class Recorder:
    """Guarda todos los eventos publicados en el bus."""

    def __init__(self, bus: AsyncEventBus) -> None:
        self.events: list = []
        bus.subscribe("*", self.events.append)

    def topics(self) -> list[str]:
        return [e.topic for e in self.events]

    def states(self) -> list[str]:
        return [e.payload["new_state"] for e in self.events if e.topic == Topics.STATE_CHANGED]

    def said(self) -> list[str]:
        return [e.payload["text"] for e in self.events if e.topic == Topics.RESPONSE_TEXT]


class FakeSTT:
    def __init__(self, text: str = "", confidence: float = 0.9) -> None:
        self.text, self.confidence = text, confidence

    def transcribe_with_fallback(self, audio: AudioSegment) -> Transcript:
        return Transcript(self.text, self.confidence, "es")


class FakeTTS:
    def __init__(self, bus: Optional[AsyncEventBus] = None, fail: bool = False) -> None:
        self.spoken: list[str] = []
        self.fail = fail
        self.bus = bus

    def synthesize(self, text: str) -> AudioSegment:
        if self.fail:
            raise RuntimeError("sin bocina")
        self.spoken.append(text)
        return AudioSegment(b"\x00\x00" * 160, 16000, 10.0)

    def play_with_amplitude_events(self, audio: AudioSegment) -> None:
        if self.bus:
            self.bus.publish(Topics.TTS_AMPLITUDE, {"level": 0.5})
            self.bus.publish(Topics.TTS_AMPLITUDE, {"level": 0.0})


@pytest.fixture
def bus() -> AsyncEventBus:
    return AsyncEventBus()


@pytest.fixture
def recorder(bus: AsyncEventBus) -> Recorder:
    return Recorder(bus)


@pytest.fixture
def db() -> SQLiteDatabase:
    database = SQLiteDatabase(":memory:")
    database.init_schema()
    return database


@pytest.fixture
def repo(db: SQLiteDatabase) -> LocalReminderRepository:
    return LocalReminderRepository(db)


@pytest.fixture
def outbox(db: SQLiteDatabase) -> OutboxQueueRepository:
    return OutboxQueueRepository(db)


async def settle(cycles: int = 30) -> None:
    """Deja correr las tareas pendientes del event loop."""
    for _ in range(cycles):
        await asyncio.sleep(0.01)
