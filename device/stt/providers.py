"""P4 - ISTTProvider y adaptadores: FasterWhisperSTT (principal) y VoskFallbackSTT.

Cambiar de motor = escribir otro adaptador que implemente ISTTProvider.
Los modelos se cargan una sola vez (perezosamente, en la primera llamada) para
que el arranque del asistente sea rapido.
"""

from __future__ import annotations

import json
import logging
import math
import threading
from abc import ABC, abstractmethod
from typing import Any, Optional

import numpy as np

from device.contracts import AudioSegment, Transcript

log = logging.getLogger("stt")

# Vocabulario del dominio: ayuda a Whisper con nombres y verbos frecuentes
DOMAIN_PROMPT = ("Recuérdame, recordatorio, avísame, pospón, cámbialo, bórralo, "
                 "mañana, pasado mañana, a las cinco de la tarde, ¿qué hora es?, Nova.")


class ISTTProvider(ABC):
    @abstractmethod
    def transcribe(self, audio: AudioSegment) -> Transcript: ...


class FasterWhisperSTT(ISTTProvider):
    """Whisper local optimizado (CTranslate2). En una Mini PC Ryzen, 'small' int8
    transcribe 3-4 s de voz en menos de 1 s."""

    def __init__(self, model_size: str = "small", device: str = "cpu",
                 compute_type: str = "int8", language: str = "es") -> None:
        self._model_size = model_size
        self._device = device
        self._compute_type = compute_type
        self._language = language
        self._model: Optional[Any] = None
        self._lock = threading.Lock()

    def _ensure_model(self) -> Any:
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel  # type: ignore
                log.info("cargando faster-whisper %s (%s)", self._model_size, self._compute_type)
                self._model = WhisperModel(self._model_size, device=self._device, compute_type=self._compute_type)
        return self._model

    def transcribe(self, audio: AudioSegment) -> Transcript:
        if audio.is_empty:
            return Transcript(text="", confidence=0.0, lang=self._language)
        model = self._ensure_model()
        samples = np.frombuffer(audio.pcm_data, dtype=np.int16).astype(np.float32) / 32768.0
        if audio.sample_rate != 16000:
            samples = _resample(samples, audio.sample_rate, 16000)
        segments, info = model.transcribe(samples, language=self._language, beam_size=1,
                                          vad_filter=False, initial_prompt=DOMAIN_PROMPT,
                                          condition_on_previous_text=False)
        texts: list[str] = []
        probs: list[float] = []
        for seg in segments:
            texts.append(seg.text.strip())
            probs.append(math.exp(seg.avg_logprob) * (1.0 - float(seg.no_speech_prob)))
        text = " ".join(t for t in texts if t).strip()
        confidence = float(np.mean(probs)) if probs else 0.0
        return Transcript(text=text, confidence=round(min(1.0, confidence * 1.15), 3),
                          lang=getattr(info, "language", self._language) or self._language)


class VoskFallbackSTT(ISTTProvider):
    """Respaldo 100 % offline y ligero. Modelo: vosk-model-small-es-0.42."""

    def __init__(self, model_path: str = "models/vosk-model-small-es-0.42") -> None:
        self._model_path = model_path
        self._model: Optional[Any] = None
        self._lock = threading.Lock()

    def _ensure_model(self) -> Any:
        with self._lock:
            if self._model is None:
                from vosk import Model, SetLogLevel  # type: ignore
                SetLogLevel(-1)
                self._model = Model(self._model_path)
        return self._model

    def transcribe(self, audio: AudioSegment) -> Transcript:
        if audio.is_empty:
            return Transcript(text="", confidence=0.0, lang="es")
        from vosk import KaldiRecognizer  # type: ignore
        rec = KaldiRecognizer(self._ensure_model(), audio.sample_rate)
        rec.SetWords(True)
        rec.AcceptWaveform(audio.pcm_data)
        result = json.loads(rec.FinalResult())
        words = result.get("result", [])
        conf = float(np.mean([w.get("conf", 0.0) for w in words])) if words else 0.0
        return Transcript(text=result.get("text", "").strip(), confidence=round(conf, 3), lang="es")


def _resample(x: np.ndarray, src: int, dst: int) -> np.ndarray:
    if src == dst or x.size == 0:
        return x
    n = int(round(x.size * dst / src))
    return np.interp(np.linspace(0, x.size - 1, n), np.arange(x.size), x).astype(np.float32)
