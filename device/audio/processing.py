"""P3 - Utilidades de senal compartidas por los modulos de audio (sin estado global)."""

from __future__ import annotations

import numpy as np


def pcm_to_float(frame: bytes) -> np.ndarray:
    """PCM int16 -> float32 en [-1, 1]."""
    if not frame:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(frame, dtype=np.int16).astype(np.float32) / 32768.0


def float_to_pcm(samples: np.ndarray) -> bytes:
    clipped = np.clip(samples, -1.0, 1.0)
    return (clipped * 32767.0).astype(np.int16).tobytes()


def rms(frame: bytes) -> float:
    x = pcm_to_float(frame)
    if x.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(x * x)))


class AutomaticGainControl:
    """AGC + compuerta de ruido sencilla y estable para voz a 16 kHz.

    - Estima el piso de ruido con un minimo que sube lentamente.
    - Atenua lo que este por debajo de 1.8x el piso (supresion de ruido basica).
    - Lleva el nivel de voz hacia target_rms con ganancia suavizada (max 8x).
    """

    def __init__(self, target_rms: float = 0.08, max_gain: float = 8.0) -> None:
        self.target_rms = target_rms
        self.max_gain = max_gain
        self.noise_floor = 0.002
        self.gain = 1.0

    def process(self, frame: bytes) -> bytes:
        x = pcm_to_float(frame)
        if x.size == 0:
            return frame
        x = x - float(np.mean(x))                       # quita DC
        level = float(np.sqrt(np.mean(x * x))) + 1e-9
        # piso de ruido: baja rapido, sube lento
        if level < self.noise_floor:
            self.noise_floor = 0.7 * self.noise_floor + 0.3 * level
        else:
            self.noise_floor = 0.999 * self.noise_floor + 0.001 * level
        if level < self.noise_floor * 1.8:
            x = x * 0.2                                 # compuerta de ruido
        else:
            desired = min(self.max_gain, self.target_rms / level)
            self.gain = 0.9 * self.gain + 0.1 * desired
            x = x * self.gain
        return float_to_pcm(x)
