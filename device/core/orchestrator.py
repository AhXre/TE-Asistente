"""P1 - AssistantOrchestrator: conecta el pipeline de voz por eventos.

Ciclo (Arquitectura, Figura 3):
  wake.detected / button.pressed -> ESCUCHA
  (P3 graba al ver state.changed=ESCUCHA) audio.captured -> PROCESAMIENTO
  STT -> NLU -> Dialogo -> EJECUCION -> SkillRouter -> RESPUESTA -> TTS -> ESPERA

El orquestador NO implementa STT, NLU, skills ni TTS: recibe esos modulos ya
construidos (inyeccion de dependencias) y solo decide el orden y el estado.
Las llamadas bloqueantes (modelos, audio) se ejecutan con asyncio.to_thread
para que la cara y el bus sigan respondiendo.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections import deque
from typing import Any, Optional, Protocol
from uuid import UUID

from device.contracts import (
    Action,
    ActionType,
    AudioSegment,
    Event,
    IntentResult,
    SkillResult,
    Topics,
    Transcript,
    TurnDTO,
)
from device.contracts import AssistantState as S
from device.core.event_bus import AsyncEventBus, IEventBus
from device.core.state_machine import StateMachine

log = logging.getLogger("core.orchestrator")

STT_MIN_CONFIDENCE = 0.5


# -- Puertos que el orquestador espera (los implementan P3, P4, P5) -----------
class _STT(Protocol):
    def transcribe_with_fallback(self, audio: AudioSegment) -> Transcript: ...


class _NLU(Protocol):
    def parse(self, transcript: Transcript, ctx: Any) -> IntentResult: ...


class _Dialogue(Protocol):
    def process_intent(self, intent_res: IntentResult) -> Action: ...


class _Router(Protocol):
    def route(self, action: Action, ctx: Any) -> SkillResult: ...


class _Speaker(Protocol):
    def synthesize(self, text: str) -> AudioSegment: ...
    def play_with_amplitude_events(self, audio: AudioSegment) -> None: ...


class AssistantOrchestrator:
    def __init__(self, bus: IEventBus, state_machine: StateMachine, *,
                 stt: _STT, nlu: _NLU, dialogue: _Dialogue, router: _Router,
                 tts: _Speaker, session_context: Any,
                 device_id: Optional[UUID] = None, user_id: Optional[UUID] = None) -> None:
        self.__bus = bus
        self.__state_machine = state_machine
        self._stt = stt
        self._nlu = nlu
        self._dialogue = dialogue
        self._router = router
        self._tts = tts
        self._ctx = session_context
        self._device_id = device_id
        self._user_id = user_id
        self._lock = asyncio.Lock()
        self._stop = asyncio.Event()
        self._ticker: Optional[asyncio.Task] = None
        self._stt_retries = 0
        self._pending_notifications: deque[dict] = deque()
        self._timings: dict[str, float] = {}

    # ------------------------------------------------------------------ API
    async def start_pipeline(self) -> None:
        """Suscribe los handlers y corre hasta que se llame shutdown()."""
        loop = asyncio.get_running_loop()
        if isinstance(self.__bus, AsyncEventBus):
            self.__bus.bind_loop(loop)
        bus = self.__bus
        bus.subscribe(Topics.WAKE_DETECTED, self._on_wake)
        bus.subscribe(Topics.BUTTON_PRESSED, self._on_button)
        bus.subscribe(Topics.AUDIO_CAPTURED, self._on_audio_captured)
        bus.subscribe(Topics.TEXT_INPUT, self._on_text_input)
        bus.subscribe(Topics.REMINDER_DUE, self._on_reminder_due)
        bus.subscribe(Topics.STATE_CHANGED, self._on_state_changed)
        bus.subscribe(Topics.ERROR_MODULE, self._on_module_error)
        self._ticker = loop.create_task(self._tick())
        # Anuncia el estado inicial para que la cara, el LED y las apps se sincronicen
        bus.publish(Topics.STATE_CHANGED, {"new_state": S.ESPERA.value, "previous_state": None,
                                           "reason": "arranque"})
        log.info("pipeline iniciado")
        await self._stop.wait()

    def shutdown(self) -> None:
        self._stop.set()
        if self._ticker is not None:
            self._ticker.cancel()
        log.info("pipeline detenido")

    # ------------------------------------------------------------ disparadores
    def _on_wake(self, event: Event) -> None:
        self._start_listening("wake_word")

    def _on_button(self, event: Event) -> None:
        kind = event.payload.get("type", "short")
        state = self.__state_machine.get_state()
        if kind == "long":
            # Pulsacion larga = cancelar y volver a reposo
            if state in (S.ESCUCHA, S.NOTIFICACION):
                self._ctx.clear()
                self.__state_machine.transition_to(S.ESPERA, "boton_cancelar")
            return
        self._start_listening("boton")

    def _start_listening(self, reason: str) -> None:
        state = self.__state_machine.get_state()
        if state in (S.ESPERA, S.NOTIFICACION):
            self._stt_retries = 0
            self._timings = {"listen_start": time.monotonic()}
            self.__state_machine.transition_to(S.ESCUCHA, reason)
        else:
            log.debug("activacion ignorada en estado %s", state.value)

    async def _on_audio_captured(self, event: Event) -> None:
        if self.__state_machine.get_state() != S.ESCUCHA:
            return
        p = event.payload
        audio = AudioSegment(pcm_data=p.get("pcm_data", b""), sample_rate=int(p.get("sample_rate", 16000)),
                             duration_ms=float(p.get("duration_ms", 0.0)))
        if audio.is_empty:
            self.__state_machine.transition_to(S.ESPERA, "silencio")
            return
        async with self._lock:
            await self._run_from_audio(audio)

    async def _on_text_input(self, event: Event) -> None:
        text = str(event.payload.get("text", "")).strip()
        if not text:
            return
        async with self._lock:  # si esta ocupado, el mensaje espera su turno (no se pierde)
            if self.__state_machine.get_state() not in (S.ESPERA, S.ESCUCHA, S.NOTIFICACION):
                log.info("text.input ignorado en estado %s", self.__state_machine.get_state().value)
                return
            if self.__state_machine.get_state() == S.NOTIFICACION:
                self.__state_machine.transition_to(S.ESCUCHA, "texto")
            self._timings = {"listen_start": time.monotonic()}
            self.__state_machine.transition_to(S.PROCESAMIENTO, "texto_" + str(event.payload.get("source", "app")))
            await self._run_from_text(Transcript(text=text, confidence=1.0, lang="es"))

    def _on_reminder_due(self, event: Event) -> None:
        self._pending_notifications.append(dict(event.payload))
        if self.__state_machine.get_state() == S.ESPERA:
            asyncio.get_running_loop().create_task(self._deliver_notification())

    def _on_state_changed(self, event: Event) -> None:
        if event.payload.get("new_state") == S.ESPERA.value and self._pending_notifications:
            try:
                asyncio.get_running_loop().create_task(self._deliver_notification())
            except RuntimeError:
                pass

    def _on_module_error(self, event: Event) -> None:
        if event.payload.get("critical"):
            self.__state_machine.transition_to(S.ERROR, f"error_{event.payload.get('module', 'modulo')}")

    # ------------------------------------------------------------- pipeline
    async def _run_from_audio(self, audio: AudioSegment) -> None:
        self.__state_machine.transition_to(S.PROCESAMIENTO, "fin_de_voz")
        try:
            t0 = time.monotonic()
            transcript = await asyncio.to_thread(self._stt.transcribe_with_fallback, audio)
            self._timings["stt_ms"] = (time.monotonic() - t0) * 1000
        except Exception as exc:
            await self._fail("stt", exc)
            return
        if not transcript.text.strip() or transcript.confidence < STT_MIN_CONFIDENCE:
            self._stt_retries += 1
            if self._stt_retries <= 1:
                await self._say("No te escuché bien, ¿me lo repites?", then=S.ESCUCHA)
            else:
                await self._say("Sigo sin entenderte. Llámame cuando quieras.", then=S.ESPERA)
            return
        self._stt_retries = 0
        await self._run_from_text(transcript)

    async def _run_from_text(self, transcript: Transcript) -> None:
        try:
            t0 = time.monotonic()
            intent = await asyncio.to_thread(self._nlu.parse, transcript, self._ctx)
            self._timings["nlu_ms"] = (time.monotonic() - t0) * 1000
            self.__bus.publish(Topics.INTENT_RESOLVED, {"text": transcript.text, "intent": intent.intent,
                                                        "confidence": intent.confidence, "slots": intent.slots})
            action = self._dialogue.process_intent(intent)
        except Exception as exc:
            await self._fail("nlu", exc)
            return

        if action.action_type != ActionType.EXECUTE:
            then = S.ESCUCHA if action.action_type in (ActionType.CLARIFY, ActionType.CONFIRM) else S.ESPERA
            self._remember_turn(transcript.text, action.intent, action.clarification_prompt)
            await self._say(action.clarification_prompt, then=then)
            return

        self.__state_machine.transition_to(S.EJECUCION, action.intent)
        try:
            t0 = time.monotonic()
            result = await asyncio.to_thread(self._router.route, action, self._ctx)
            self._timings["skill_ms"] = (time.monotonic() - t0) * 1000
        except Exception as exc:
            await self._fail("skill", exc)
            return

        self._remember_turn(transcript.text, action.intent, result.speech)
        if not result.success and result.data.get("error"):
            self.__state_machine.transition_to(S.ERROR, "fallo_habilidad")
            await self._speak(result.speech or "No pude completar eso.")
            return
        await self._say(result.speech, then=S.ESCUCHA if result.expect_reply else S.ESPERA)

    async def _deliver_notification(self) -> None:
        if not self._pending_notifications:
            return
        async with self._lock:  # espera a que termine la interaccion en curso
            if self.__state_machine.get_state() != S.ESPERA or not self._pending_notifications:
                return
            payload = self._pending_notifications.popleft()
            self.__state_machine.transition_to(S.NOTIFICACION, "reminder.due")
            rid = payload.get("reminder_id")
            if rid:
                try:
                    self._ctx.last_reminder_id = UUID(str(rid))
                except ValueError:
                    pass
            self._ctx.last_intent = "notificacion"
            content = payload.get("content") or "tienes un recordatorio"
            await self._speak(f"Recordatorio: {content}. ¿Lo pospongo o lo doy por hecho?")
            # El usuario puede responder de inmediato ("pospónlo diez minutos")
            if self.__state_machine.get_state() == S.NOTIFICACION:
                self.__state_machine.transition_to(S.ESCUCHA, "respuesta_notificacion")

    # ---------------------------------------------------------------- salida
    async def _say(self, text: str, then: S) -> None:
        """Pasa a RESPUESTA, habla y deja el estado en `then`."""
        self.__state_machine.transition_to(S.RESPUESTA, "respuesta")
        await self._speak(text)
        if "listen_start" in self._timings:
            total = (time.monotonic() - self._timings.pop("listen_start")) * 1000
            log.info("latencias %s total=%.0fms", {k: round(v) for k, v in self._timings.items()}, total)
        if self.__state_machine.get_state() == S.RESPUESTA:
            self.__state_machine.transition_to(then, "fin_respuesta")

    async def _speak(self, text: str) -> None:
        if not text:
            return
        self.__bus.publish(Topics.RESPONSE_TEXT, {"text": text})
        try:
            t0 = time.monotonic()
            audio = await asyncio.to_thread(self._tts.synthesize, text)
            self._timings["tts_ms"] = (time.monotonic() - t0) * 1000
            await asyncio.to_thread(self._tts.play_with_amplitude_events, audio)
        except Exception as exc:
            # Sin voz el asistente sigue funcionando: el subtitulo ya se publico
            log.error("TTS fallo: %r", exc)
            self.__bus.publish(Topics.ERROR_MODULE, {"module": "tts", "error": repr(exc)})

    async def _fail(self, stage: str, exc: Exception) -> None:
        log.exception("fallo en etapa %s: %r", stage, exc)
        self.__bus.publish(Topics.ERROR_MODULE, {"module": stage, "error": repr(exc)})
        self.__state_machine.transition_to(S.ERROR, f"fallo_{stage}")
        await self._speak("Lo siento, algo salió mal. Inténtalo de nuevo.")

    def _remember_turn(self, user_text: str, intent: str, response: str) -> None:
        turns = getattr(self._ctx, "recent_turns", None)
        if isinstance(turns, list):
            turns.append({"user": user_text, "intent": intent, "assistant": response})
            del turns[:-6]
        turn = TurnDTO(id=uuid.uuid4(), user_id=self._user_id, device_id=self._device_id,
                       user_text=user_text, intent=intent, response_text=response)
        self.__bus.publish(Topics.TURN_COMPLETED, turn.to_dict())

    async def _tick(self) -> None:
        last_beat = 0.0
        while not self._stop.is_set():
            try:
                self.__state_machine.handle_timeout()
                if time.monotonic() - last_beat >= 1.0:
                    last_beat = time.monotonic()
                    self.__bus.publish(Topics.HEARTBEAT, {"module": "core"})
            except Exception:
                log.exception("error en ticker")
            await asyncio.sleep(0.25)
