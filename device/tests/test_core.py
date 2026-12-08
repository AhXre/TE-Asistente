"""P1 - Bus de eventos, maquina de estados y supervisor."""

from __future__ import annotations

import asyncio
import threading

import pytest

from device.contracts import AssistantState as S
from device.contracts import Topics
from device.core.state_machine import StateMachine
from device.core.supervisor import SupervisorWatchdog

from .conftest import settle


def test_publish_reaches_subscribers_and_wildcards(bus, recorder):
    got = []
    bus.subscribe("error.*", got.append)
    bus.publish("error.audio", {"x": 1})
    bus.publish("state.changed", {"new_state": "ESPERA"})
    assert [e.topic for e in got] == ["error.audio"]
    assert recorder.topics() == ["error.audio", "state.changed"]


def test_broken_handler_does_not_break_bus(bus):
    errors, ok = [], []

    def broken(_):
        raise ValueError("boom")

    bus.subscribe("x", broken)
    bus.subscribe("x", ok.append)
    bus.subscribe(Topics.ERROR_MODULE, errors.append)
    bus.publish("x", {})
    assert len(ok) == 1
    assert errors and "boom" in errors[0].payload["error"]


def test_payload_must_be_dict(bus):
    with pytest.raises(TypeError):
        bus.publish("x", "no soy dict")  # type: ignore[arg-type]


async def test_async_handlers_and_thread_safe_publish(bus):
    bus.bind_loop(asyncio.get_running_loop())
    got = []

    async def handler(event):
        got.append(event.payload["n"])

    bus.subscribe("t", handler)
    threading.Thread(target=lambda: bus.publish("t", {"n": 7})).start()
    await settle()
    assert got == [7]


def test_valid_and_invalid_transitions(bus, recorder):
    sm = StateMachine(bus)
    assert sm.get_state() == S.ESPERA
    assert sm.transition_to(S.ESCUCHA, "wake_word")
    assert not sm.transition_to(S.RESPUESTA, "invalida")      # ESCUCHA -> RESPUESTA no existe
    assert sm.get_state() == S.ESCUCHA
    assert recorder.states() == ["ESCUCHA"]
    ev = recorder.events[-1]
    assert ev.payload == {"new_state": "ESCUCHA", "previous_state": "ESPERA", "reason": "wake_word"}


def test_all_seven_states_reachable(bus):
    sm = StateMachine(bus)
    path = [S.ESCUCHA, S.PROCESAMIENTO, S.EJECUCION, S.RESPUESTA, S.ESPERA, S.NOTIFICACION, S.ESCUCHA,
            S.ERROR, S.ESPERA]
    for target in path:
        assert sm.transition_to(target, "test"), target


def test_error_recovers_to_espera_after_timeout(bus):
    sm = StateMachine(bus, timeouts={S.ERROR: (0.0, S.ESPERA, "recuperacion")})
    sm.transition_to(S.ERROR, "fallo")
    sm.handle_timeout()
    assert sm.get_state() == S.ESPERA


def test_supervisor_restarts_silent_module(bus, tmp_path):
    sup = SupervisorWatchdog(bus, tmp_path, heartbeat_timeout=0.0)
    restarted = []
    sup.watch("audio", lambda: restarted.append(True))
    sup.check_health()
    assert restarted == [True]
    assert (tmp_path / "errors.jsonl").read_text(encoding="utf-8").count("audio") >= 1


def test_supervisor_logs_error_events(bus, tmp_path):
    SupervisorWatchdog(bus, tmp_path)
    bus.publish(Topics.ERROR_MODULE, {"module": "stt", "error": "timeout"})
    assert "timeout" in (tmp_path / "errors.jsonl").read_text(encoding="utf-8")
