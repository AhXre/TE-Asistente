"""Genera docs/img/cara_<ESTADO>.png con las 7 expresiones (evidencia criterio 4.1).

Uso:  python tools/render_face_gallery.py
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from device.contracts import AssistantState  # noqa: E402
from device.core.event_bus import AsyncEventBus  # noqa: E402
from device.expression.animation import AudioReactiveAnimator, FaceInterpolator  # noqa: E402
from device.expression.renderer import ExpressiveFaceRenderer  # noqa: E402
from device.expression.tokens import DesignTokens  # noqa: E402


def main() -> None:
    out = ROOT / "docs" / "img"
    out.mkdir(parents=True, exist_ok=True)
    tokens = DesignTokens()
    renderer = ExpressiveFaceRenderer(AsyncEventBus(), FaceInterpolator(tokens), AudioReactiveAnimator(),
                                      tokens, headless=True)
    pygame.display.init()
    pygame.font.init()
    surface = pygame.Surface((800, 480))
    texts = {"RESPUESTA": "Listo, te recuerdo llamar al dentista mañana a las 5 de la tarde.",
             "NOTIFICACION": "Recordatorio: llamar al dentista.",
             "ERROR": "Lo siento, algo salió mal."}
    for state in AssistantState:
        renderer.force_state(state)
        renderer._subtitle = texts.get(state.value, "")
        renderer._mic_level = 0.7
        renderer._tts_level = 0.6
        renderer._next_blink = time.monotonic() + 100
        for _ in range(8):  # deja que el animador de audio se estabilice
            renderer.draw(surface, time.monotonic() + 0.35)
        path = out / f"cara_{state.value}.png"
        pygame.image.save(surface, str(path))
        print("guardado", path)


if __name__ == "__main__":
    main()
