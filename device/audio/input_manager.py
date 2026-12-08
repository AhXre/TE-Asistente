"""P3 - AudioInputManager: captura continua, wake word y grabacion de instrucciones.

Comportamiento (solo reacciona al estado, nunca lo cambia):
- En ESPERA: pasa cada frame por el WakeWordDetector -> publica wake.detected.
- Al ver state.changed = ESCUCHA: graba con el VAD hasta silencio y publica
  audio.captured (vacio si no hubo voz en 6 s). Mientras graba publica
  mic.amplitude para que la cara dibuje la onda de voz.
- Si el microfono falla: publica error.module (critical) y reintenta cada 5 s.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Optional

from device.audio.processing import AutomaticGainControl, rms
from device.audio.vad import SileroVADProcessor
from device.audio.wake_word import WakeWordDetector
from device.contracts import AssistantState, Event, Topics
from device.core.event_bus import IEventBus

log = logging.getLogger("audio.input")


class AudioInputManager:
    def __init__(self, bus: IEventBus, wake_detector: WakeWordDetector, vad_processor: SileroVADProcessor,
                 sample_rate: int = 16000, frame_ms: int = 80, input_device: Optional[str] = None) -> None:
        self.__bus = bus
        self.__wake_detector = wake_detector
        self.__vad_processor = vad_processor
        self._sr = sample_rate
        self._frame_samples = sample_rate * frame_ms // 1000
        self._device = input_device or None
        self._agc = AutomaticGainControl()
        self._stream: Any = None
        self._state = AssistantState.ESPERA
        self._listen_request = threading.Event()
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._recording = False
        self.__vad_processor.set_frame_source(self._recording_frame)
        bus.subscribe(Topics.STATE_CHANGED, self._on_state_changed)

    # -- API del diagrama ---------------------------------------------------
    def capture_stream(self) -> bytes:
        """Lee un frame (80 ms) del microfono como PCM int16 mono."""
        if self._stream is None:
            self._open_stream()
        data, _overflow = self._stream.read(self._frame_samples)
        return bytes(data)

    def apply_agc_and_denoise(self, frame: bytes) -> bytes:
        return self._agc.process(frame)

    def calculate_rms_volume(self, frame: bytes) -> float:
        return rms(frame)

    # -- ciclo de vida -------------------------------------------------------
    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="audio-input", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        self._close_stream()

    def restart(self) -> None:
        self.stop()
        time.sleep(0.3)
        self.start()

    # -- internos -----------------------------------------------------------
    def _open_stream(self) -> None:
        import sounddevice as sd  # type: ignore
        self._stream = sd.RawInputStream(samplerate=self._sr, channels=1, dtype="int16",
                                         blocksize=self._frame_samples, device=self._device)
        self._stream.start()
        log.info("microfono abierto (%s Hz)", self._sr)

    def _close_stream(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def _on_state_changed(self, event: Event) -> None:
        try:
            self._state = AssistantState(event.payload.get("new_state"))
        except ValueError:
            return
        if self._state == AssistantState.ESCUCHA:
            self._listen_request.set()

    def _recording_frame(self) -> bytes:
        frame = self.apply_agc_and_denoise(self.capture_stream())
        level = self.calculate_rms_volume(frame)
        self.__bus.publish(Topics.MIC_AMPLITUDE, {"level": min(1.0, level * 6.0)})
        return frame

    def _loop(self) -> None:
        last_beat = 0.0
        mic_error_reported = False
        while self._running:
            if time.monotonic() - last_beat > 2.0:
                last_beat = time.monotonic()
                self.__bus.publish(Topics.HEARTBEAT, {"module": "audio"})
            try:
                if self._listen_request.is_set():
                    self._listen_request.clear()
                    self._record_instruction()
                    continue
                frame = self.capture_stream()
                if mic_error_reported:
                    mic_error_reported = False
                    log.info("microfono recuperado")
                if self._state == AssistantState.ESPERA and self.__wake_detector.detect(frame):
                    self.__bus.publish(Topics.WAKE_DETECTED, {
                        "source": "mic", "confidence": round(self.__wake_detector.last_score, 2)})
            except Exception as exc:
                self._close_stream()
                if not mic_error_reported:
                    mic_error_reported = True
                    self.__bus.publish(Topics.ERROR_MODULE, {"module": "audio", "critical": True,
                                                             "error": f"microfono no disponible: {exc}"})
                time.sleep(5.0)

    def _record_instruction(self) -> None:
        self._recording = True
        try:
            segment = self.__vad_processor.record_until_silence()
        finally:
            self._recording = False
            self.__bus.publish(Topics.MIC_AMPLITUDE, {"level": 0.0})
        self.__bus.publish(Topics.AUDIO_CAPTURED, {
            "duration_ms": round(segment.duration_ms),
            "pcm_data": segment.pcm_data,
            "sample_rate": segment.sample_rate,
        })
