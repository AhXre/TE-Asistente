"""P4 - STTManager: principal con tiempo limite y respaldo local.

Regla (Arquitectura, seccion de robustez): si el STT principal no responde en
4 s o falla, se usa el respaldo. Si el principal responde con confianza baja,
tambien se prueba el respaldo y se queda el de mayor confianza.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Optional

from device.contracts import AudioSegment, Transcript
from device.stt.providers import ISTTProvider

log = logging.getLogger("stt.manager")


class STTManager:
    def __init__(self, primary: ISTTProvider, fallback: Optional[ISTTProvider] = None,
                 timeout_sec: float = 4.0, low_confidence: float = 0.5) -> None:
        self.__primary = primary
        self.__fallback = fallback
        self._timeout = timeout_sec
        self._low = low_confidence
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="stt")

    def transcribe_with_fallback(self, audio: AudioSegment) -> Transcript:
        if audio.is_empty:
            return Transcript(text="", confidence=0.0, lang="es")
        primary_result: Optional[Transcript] = None
        try:
            future = self._pool.submit(self.__primary.transcribe, audio)
            primary_result = future.result(timeout=self._timeout)
            log.info("STT principal: %r (%.2f)", primary_result.text, primary_result.confidence)
            if primary_result.confidence >= self._low and primary_result.text:
                return primary_result
        except FutureTimeout:
            log.warning("STT principal excedio %.1f s; usando respaldo", self._timeout)
        except Exception as exc:
            log.warning("STT principal fallo (%r); usando respaldo", exc)

        if self.__fallback is not None:
            try:
                fb = self.__fallback.transcribe(audio)
                log.info("STT respaldo: %r (%.2f)", fb.text, fb.confidence)
                if primary_result is None or fb.confidence > primary_result.confidence:
                    return fb
            except Exception as exc:
                log.error("STT respaldo fallo: %r", exc)
        return primary_result or Transcript(text="", confidence=0.0, lang="es")
