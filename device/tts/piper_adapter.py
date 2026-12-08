"""P3 - ITTSProvider + PiperTTSAdapter (voz en espanol, local y rapida).

synthesize(text) llama al ejecutable `piper` con --output_raw (estable entre
versiones). Si piper no esta, intenta espeak-ng. Las frases frecuentes se
guardan en cache ("Listo", "A que hora?") para responder en milisegundos.

play_with_amplitude_events() reproduce el audio en bloques de 40 ms y publica
tts.amplitude con el nivel real de cada bloque: asi la boca de la cara sigue
la voz (criterio 4.2). Sin tarjeta de sonido, simula el tiempo de reproduccion
y publica igual las amplitudes (util en pruebas y en la PC de desarrollo).
"""

from __future__ import annotations

import io
import json
import logging
import shutil
import subprocess
import time
import wave
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

import numpy as np

from device.contracts import AudioSegment, Topics
from device.core.event_bus import IEventBus

log = logging.getLogger("tts.piper")

FREQUENT_PHRASES = ("Listo.", "¿A qué hora?", "No te escuché bien, ¿me lo repites?",
                    "De acuerdo, lo cancelo.", "Hecho.")


class ITTSProvider(ABC):
    @abstractmethod
    def synthesize(self, text: str) -> AudioSegment: ...


class PiperTTSAdapter(ITTSProvider):
    def __init__(self, bus: IEventBus, model_path: str = "", piper_bin: str = "piper",
                 output_device: Optional[str] = None, max_cache: int = 64) -> None:
        self.__frequent_phrases_cache: dict[str, AudioSegment] = {}
        self.__bus = bus
        self._model_path = model_path
        self._piper = shutil.which(piper_bin) or (piper_bin if Path(piper_bin).exists() else None)
        self._espeak = shutil.which("espeak-ng") or shutil.which("espeak")
        self._device = output_device or None
        self._max_cache = max_cache
        self._sr = self._read_model_rate(model_path)
        if not self._piper:
            log.warning("piper no encontrado; se usara %s", self._espeak or "modo silencioso")

    # -- API del diagrama ---------------------------------------------------
    def synthesize(self, text: str) -> AudioSegment:
        key = text.strip()
        cached = self.__frequent_phrases_cache.get(key)
        if cached is not None:
            return cached
        if self._piper and self._model_path:
            segment = self._synth_piper(key)
        elif self._espeak:
            segment = self._synth_espeak(key)
        else:
            segment = self._silent_estimate(key)
        if len(key) <= 60 and len(self.__frequent_phrases_cache) < self._max_cache:
            self.__frequent_phrases_cache[key] = segment
        return segment

    def play_with_amplitude_events(self, audio: AudioSegment) -> None:
        if audio.is_empty:
            # Sin audio real: anima la boca el tiempo estimado
            self._fake_playback(audio.duration_ms)
            return
        samples = np.frombuffer(audio.pcm_data, dtype=np.int16)
        block = max(1, audio.sample_rate * 40 // 1000)
        stream = None
        try:
            import sounddevice as sd  # type: ignore
            stream = sd.RawOutputStream(samplerate=audio.sample_rate, channels=1, dtype="int16",
                                        device=self._device)
            stream.start()
        except Exception as exc:
            log.debug("sin salida de audio (%s); reproduccion simulada", exc)
        try:
            for start in range(0, len(samples), block):
                chunk = samples[start:start + block]
                level = float(np.sqrt(np.mean((chunk.astype(np.float32) / 32768.0) ** 2))) if chunk.size else 0.0
                self.__bus.publish(Topics.TTS_AMPLITUDE, {"level": round(min(1.0, level * 4.0), 3)})
                if stream is not None:
                    stream.write(chunk.tobytes())
                else:
                    time.sleep(chunk.size / audio.sample_rate)
        finally:
            self.__bus.publish(Topics.TTS_AMPLITUDE, {"level": 0.0})
            if stream is not None:
                stream.stop()
                stream.close()

    # -- extras --------------------------------------------------------------
    def warm_cache(self) -> None:
        """Pre-sintetiza las frases frecuentes (llamar en un hilo al arrancar)."""
        for phrase in FREQUENT_PHRASES:
            try:
                self.synthesize(phrase)
            except Exception:
                pass

    # -- motores -------------------------------------------------------------
    def _synth_piper(self, text: str) -> AudioSegment:
        assert self._piper
        proc = subprocess.run([self._piper, "--model", self._model_path, "--output_raw"],
                              input=text.encode("utf-8"), capture_output=True, timeout=20)
        if proc.returncode != 0:
            raise RuntimeError(f"piper fallo: {proc.stderr.decode(errors='ignore')[:200]}")
        pcm = proc.stdout
        return AudioSegment(pcm_data=pcm, sample_rate=self._sr, duration_ms=len(pcm) / 2 / self._sr * 1000)

    def _synth_espeak(self, text: str) -> AudioSegment:
        assert self._espeak
        proc = subprocess.run([self._espeak, "-v", "es-419", "-s", "165", "--stdout", text],
                              capture_output=True, timeout=20)
        if proc.returncode != 0:
            raise RuntimeError("espeak fallo")
        with wave.open(io.BytesIO(proc.stdout), "rb") as wav:
            sr = wav.getframerate()
            pcm = wav.readframes(wav.getnframes())
        return AudioSegment(pcm_data=pcm, sample_rate=sr, duration_ms=len(pcm) / 2 / sr * 1000)

    @staticmethod
    def _silent_estimate(text: str) -> AudioSegment:
        # ~14 caracteres por segundo de habla
        return AudioSegment(pcm_data=b"", sample_rate=16000, duration_ms=min(8000.0, len(text) / 14 * 1000))

    def _fake_playback(self, duration_ms: float) -> None:
        steps = int(duration_ms / 40)
        for i in range(steps):
            level = 0.25 + 0.35 * abs(np.sin(i * 0.9))   # boca en movimiento verosimil
            self.__bus.publish(Topics.TTS_AMPLITUDE, {"level": round(level, 3)})
            time.sleep(0.04)
        self.__bus.publish(Topics.TTS_AMPLITUDE, {"level": 0.0})

    @staticmethod
    def _read_model_rate(model_path: str) -> int:
        cfg = Path(model_path + ".json") if model_path else None
        if cfg and cfg.exists():
            try:
                return int(json.loads(cfg.read_text(encoding="utf-8"))["audio"]["sample_rate"])
            except Exception:
                pass
        return 22050
