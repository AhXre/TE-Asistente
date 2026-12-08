"""P7 - DesignTokens: colores de estado, formas de la cara y tiempos de animacion.

Se cargan de shared/design-tokens/tokens.json, el mismo archivo que usa la app
Flutter: asi la cara del dispositivo, del movil y del escritorio es identica.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "shared" / "design-tokens" / "tokens.json"

RGB = tuple[int, int, int]


def hex_to_rgb(value: str) -> RGB:
    v = value.lstrip("#")
    return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)


class DesignTokens:
    def __init__(self, path: Optional[Path] = None) -> None:
        data = json.loads((path or DEFAULT_PATH).read_text(encoding="utf-8"))
        self.state_colors: dict = {k: hex_to_rgb(v) for k, v in data["state_colors"].items()}
        self.eye_shapes: dict = data["eye_shapes"]
        self.animation_timings: dict = data["animation_timings"]
        self.state_labels: dict = data.get("state_labels", {})
        self.background: RGB = hex_to_rgb(data["background"])
        self.face: RGB = hex_to_rgb(data["face"])
        self.pupil: RGB = hex_to_rgb(data["pupil"])
        self.subtitle: RGB = hex_to_rgb(data["subtitle"])
        self.typography: dict = data.get("typography", {})
