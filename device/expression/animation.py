"""P7 - FaceInterpolator y AudioReactiveAnimator (matematica pura, sin dibujo).

Separados del renderer para poder probarlos sin pantalla.
"""

from __future__ import annotations

import math
from collections import deque

from device.contracts import AssistantState
from device.expression.tokens import DesignTokens


def ease_in_out(p: float) -> float:
    p = max(0.0, min(1.0, p))
    return p * p * (3 - 2 * p)  # smoothstep


class FaceInterpolator:
    def __init__(self, tokens: DesignTokens) -> None:
        self._tokens = tokens

    def interpolate_pose(self, from_s: AssistantState, to_s: AssistantState, p: float) -> dict:
        """Pose intermedia entre dos estados. p en [0, 1]. Incluye el color 'color'."""
        a = self._tokens.eye_shapes[AssistantState(from_s).value]
        b = self._tokens.eye_shapes[AssistantState(to_s).value]
        k = ease_in_out(p)
        pose = {key: a[key] + (b[key] - a[key]) * k for key in b}
        ca = self._tokens.state_colors[AssistantState(from_s).value]
        cb = self._tokens.state_colors[AssistantState(to_s).value]
        pose["color"] = tuple(int(ca[i] + (cb[i] - ca[i]) * k) for i in range(3))
        return pose


class AudioReactiveAnimator:
    """Convierte amplitudes reales (TTS y microfono) en movimiento de boca y onda."""

    def __init__(self, bars: int = 15) -> None:
        self._mouth = 0.0
        self._bars = bars
        self._history: deque[float] = deque([0.0] * bars, maxlen=bars)
        self._phase = 0.0

    def compute_mouth_openness(self, tts_amp: float) -> float:
        target = max(0.0, min(1.0, tts_amp * 1.6))
        # ataque rapido, liberacion lenta: se ve natural a 30 fps
        rate = 0.6 if target > self._mouth else 0.25
        self._mouth += (target - self._mouth) * rate
        return self._mouth

    def compute_voice_wave(self, mic_rms: float) -> list:
        self._history.append(max(0.0, min(1.0, mic_rms)))
        self._phase += 0.35
        out = []
        n = self._bars
        for i, level in enumerate(self._history):
            center = 1.0 - abs(i - (n - 1) / 2) / ((n - 1) / 2)       # mas alto al centro
            wobble = 0.5 + 0.5 * math.sin(self._phase + i * 0.8)
            out.append(0.08 + 0.92 * level * (0.45 + 0.55 * center) * (0.6 + 0.4 * wobble))
        return out
