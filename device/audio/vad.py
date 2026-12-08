"""P3 - SileroVADProcessor: graba la instruccion hasta detectar silencio.

- Si no empieza a hablar en silence_timeout_sec (6 s), devuelve audio vacio.
- Termina cuando hay 0.8 s seguidos sin voz despues de haber hablado.
- Limite duro de 15 s por instruccion.
- Usa Silero VAD si esta instalado (pip install silero-vad); si no, un VAD
  por energia con piso de ruido adaptativo (suficiente para pruebas).
"""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Callable
from typing import Any, Optional

import numpy as np

from device.audio.processing import pcm_to_float, rms
from device.contracts import AudioSegment

log = logging.getLogger("audio.vad")

FrameSource = Callable[[], bytes]


class SileroVADProcessor:
    def __init__(self, frame_source: Optional[FrameSource] = None, sample_rate: int = 16000,
                 frame_ms: int = 80, silence_timeout_sec: int = 6,
                 end_silence_ms: int = 800, max_utterance_sec: int = 15,
                 threshold: float = 0.5) -> None:
        self.__silence_timeout_sec = silence_timeout_sec
        self._frame_source = frame_source
        self._sr = sample_rate
        self._frame_ms = frame_ms
        self._end_frames = max(1, end_silence_ms // frame_ms)
        self._max_frames = max_utterance_sec * 1000 // frame_ms
        self._threshold = threshold
        self._model: Optional[Any] = None
        self._torch: Optional[Any] = None
        self._noise = 0.01
        self._load()

    def set_frame_source(self, source: FrameSource) -> None:
        self._frame_source = source

    def _load(self) -> None:
        try:
            import torch  # type: ignore
            from silero_vad import load_silero_vad  # type: ignore
            self._model = load_silero_vad()
            self._torch = torch
            log.info("Silero VAD cargado")
        except Exception:
            log.warning("silero-vad no disponible; usando VAD por energia")

    # -- API del diagrama ---------------------------------------------------
    def record_until_silence(self) -> AudioSegment:
        if self._frame_source is None:
            raise RuntimeError("SileroVADProcessor sin fuente de audio")
        pre_roll: deque[bytes] = deque(maxlen=4)       # ~320 ms antes de la voz
        collected: list[bytes] = []
        wait_frames = self.__silence_timeout_sec * 1000 // self._frame_ms
        speaking = False
        voiced_streak = 0
        silent_streak = 0
        waited = 0

        while True:
            frame = self._frame_source()
            is_speech = self.is_speech(frame)
            if not speaking:
                pre_roll.append(frame)
                voiced_streak = voiced_streak + 1 if is_speech else 0
                waited += 1
                if voiced_streak >= 2:
                    speaking = True
                    collected.extend(pre_roll)
                elif waited >= wait_frames:
                    log.info("sin voz en %s s", self.__silence_timeout_sec)
                    return AudioSegment.empty(self._sr)
            else:
                collected.append(frame)
                silent_streak = 0 if is_speech else silent_streak + 1
                if silent_streak >= self._end_frames or len(collected) >= self._max_frames:
                    break

        pcm = b"".join(collected)
        duration = len(pcm) / 2 / self._sr * 1000
        return AudioSegment(pcm_data=pcm, sample_rate=self._sr, duration_ms=duration)

    # -- deteccion ----------------------------------------------------------
    def is_speech(self, frame: bytes) -> bool:
        if self._model is not None and self._torch is not None:
            x = pcm_to_float(frame)
            best = 0.0
            for start in range(0, len(x) - 511, 512):     # Silero v5: bloques de 512 a 16 kHz
                chunk = self._torch.from_numpy(np.ascontiguousarray(x[start:start + 512]))
                best = max(best, float(self._model(chunk, self._sr).item()))
            return best >= self._threshold
        level = rms(frame)
        if level < self._noise * 2.5:
            self._noise = 0.95 * self._noise + 0.05 * level
            self._noise = max(self._noise, 0.002)
            return False
        return level > 0.015
