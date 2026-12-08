"""P3 - WakeWordDetector con openWakeWord (local, gratuito, entrenable).

Por defecto usa el modelo preentrenado "hey_jarvis" mientras el equipo entrena
su propia palabra (ver docs/AUDIO.md). Para un modelo propio, pasar la ruta
al .onnx/.tflite en WAKE_WORD_MODEL.

Si openWakeWord no esta instalado, detect() siempre devuelve False y el
asistente se sigue activando con el boton fisico.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Optional

import numpy as np

log = logging.getLogger("audio.wake")


class WakeWordDetector:
    def __init__(self, model_path: str = "", threshold: float = 0.5, cooldown_sec: float = 1.5) -> None:
        self.__model_path = model_path
        self._threshold = threshold
        self._cooldown = cooldown_sec
        self._last_hit = 0.0
        self.last_score = 0.0
        self._model: Optional[Any] = None
        self._load()

    def _load(self) -> None:
        try:
            from openwakeword.model import Model  # type: ignore
        except ImportError:
            log.warning("openwakeword no instalado; solo se podra activar con el boton")
            return
        try:
            if self.__model_path:
                self._model = Model(wakeword_models=[self.__model_path], inference_framework="onnx")
            else:
                try:
                    import openwakeword.utils  # type: ignore
                    openwakeword.utils.download_models(["hey_jarvis"])
                except Exception:
                    pass
                self._model = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
            log.info("wake word cargado (%s)", self.__model_path or "hey_jarvis")
        except Exception as exc:
            log.error("no se pudo cargar el wake word: %s", exc)
            self._model = None

    @property
    def available(self) -> bool:
        return self._model is not None

    def detect(self, frame: bytes) -> bool:
        """frame: PCM int16 mono 16 kHz; openWakeWord rinde mejor con 1280 muestras (80 ms)."""
        if self._model is None or not frame:
            return False
        if time.monotonic() - self._last_hit < self._cooldown:
            return False
        samples = np.frombuffer(frame, dtype=np.int16)
        scores: dict = self._model.predict(samples)
        best = max(scores.values()) if scores else 0.0
        if best >= self._threshold:
            self.last_score = float(best)
            self._last_hit = time.monotonic()
            self._model.reset()
            return True
        return False
