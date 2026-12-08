"""P2 (puente serie) y P3 (VAD, AGC, TTS) con datos sinteticos, sin hardware."""

from __future__ import annotations

import json

import numpy as np

from device.audio.processing import AutomaticGainControl, rms
from device.audio.vad import SileroVADProcessor
from device.contracts import AssistantState, AudioSegment, Topics
from device.hardware.serial_bridge import SerialHardwareBridge
from device.tts.piper_adapter import PiperTTSAdapter

SR = 16000
FRAME = 1280


class FakeSerial:
    def __init__(self) -> None:
        self.written: list[bytes] = []

    def write(self, data: bytes) -> None:
        self.written.append(data)

    def close(self) -> None:
        pass


def test_bridge_translates_button_and_mirrors_state(bus, recorder):
    bridge = SerialHardwareBridge(bus)
    bridge._serial = FakeSerial()
    bridge._handle_line(b'{"event":"button","type":"long"}\n')
    bridge._handle_line(b"basura no json\n")
    assert [e.payload for e in recorder.events if e.topic == Topics.BUTTON_PRESSED] == [{"type": "long"}]
    bus.publish(Topics.STATE_CHANGED, {"new_state": "NOTIFICACION", "reason": "t"})
    assert json.loads(bridge._serial.written[-1]) == {"cmd": "led", "state": "NOTIFICACION"}


def test_bridge_without_port_does_not_crash(bus):
    bridge = SerialHardwareBridge(bus)
    bridge.send_led_state(AssistantState.ERROR)          # sin puerto abierto: no lanza
    assert bridge._last_state == AssistantState.ERROR


def _tone(seconds: float, amp: float) -> list[bytes]:
    t = np.arange(int(SR * seconds)) / SR
    pcm = (np.sin(2 * np.pi * 220 * t) * amp * 32767).astype(np.int16).tobytes()
    return [pcm[i:i + FRAME * 2] for i in range(0, len(pcm), FRAME * 2)]


def _silence(seconds: float) -> list[bytes]:
    noise = (np.random.default_rng(0).normal(0, 0.001, int(SR * seconds)) * 32767).astype(np.int16).tobytes()
    return [noise[i:i + FRAME * 2] for i in range(0, len(noise), FRAME * 2)]


def test_vad_cuts_at_end_of_speech():
    frames = iter(_silence(0.5) + _tone(1.2, 0.3) + _silence(2.0))
    vad = SileroVADProcessor(lambda: next(frames))
    vad._model = None                                   # fuerza el VAD por energia
    seg = vad.record_until_silence()
    assert 1200 <= seg.duration_ms <= 2600


def test_vad_returns_empty_after_silence_timeout():
    frames = iter(_silence(7.0))
    vad = SileroVADProcessor(lambda: next(frames), silence_timeout_sec=6)
    vad._model = None
    assert vad.record_until_silence().is_empty


def test_agc_raises_quiet_voice():
    agc = AutomaticGainControl()
    quiet = _tone(1.0, 0.01)
    out = [agc.process(f) for f in quiet][-1]
    assert rms(out) > rms(quiet[-1]) * 2


def test_tts_publishes_real_amplitude(bus, recorder):
    tts = PiperTTSAdapter(bus, model_path="", piper_bin="/no/existe")
    pcm = b"".join(_tone(0.2, 0.5))
    tts.play_with_amplitude_events(AudioSegment(pcm, SR, 200))
    levels = [e.payload["level"] for e in recorder.events if e.topic == Topics.TTS_AMPLITUDE]
    assert max(levels) > 0.5 and levels[-1] == 0.0
