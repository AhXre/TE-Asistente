"""Configuracion del dispositivo: variables de entorno o archivo .env en la raiz."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Carga KEY=VALUE de .env sin pisar variables ya definidas (sin dependencias)."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _env(key: str, default: str = "") -> str:
    return os.getenv(key, default)


@dataclass
class DeviceConfig:
    data_dir: Path = field(default_factory=lambda: Path(_env("DATA_DIR", str(ROOT / "data"))))
    timezone: str = field(default_factory=lambda: _env("TIMEZONE", "America/Mexico_City"))
    assistant_name: str = field(default_factory=lambda: _env("ASSISTANT_NAME", "Nova"))
    # Audio
    input_device: str = field(default_factory=lambda: _env("AUDIO_INPUT_DEVICE"))
    output_device: str = field(default_factory=lambda: _env("AUDIO_OUTPUT_DEVICE"))
    wake_word_model: str = field(default_factory=lambda: _env("WAKE_WORD_MODEL"))
    wake_word_threshold: float = field(default_factory=lambda: float(_env("WAKE_WORD_THRESHOLD", "0.5")))
    # STT
    whisper_model: str = field(default_factory=lambda: _env("WHISPER_MODEL", "small"))
    whisper_compute: str = field(default_factory=lambda: _env("WHISPER_COMPUTE_TYPE", "int8"))
    vosk_model_path: str = field(default_factory=lambda: _env("VOSK_MODEL_PATH", str(ROOT / "models" / "vosk-model-small-es-0.42")))
    # TTS
    piper_bin: str = field(default_factory=lambda: _env("PIPER_BIN", "piper"))
    piper_model: str = field(default_factory=lambda: _env("PIPER_MODEL", str(ROOT / "models" / "es_MX-claude-high.onnx")))
    # Hardware
    serial_port: str = field(default_factory=lambda: _env("ESP32_SERIAL_PORT", "/dev/ttyUSB0"))
    serial_baudrate: int = field(default_factory=lambda: int(_env("ESP32_BAUDRATE", "115200")))
    # Nube
    backend_url: str = field(default_factory=lambda: _env("BACKEND_URL", "http://localhost:8000"))
    # Pantalla
    screen_width: int = field(default_factory=lambda: int(_env("SCREEN_WIDTH", "800")))
    screen_height: int = field(default_factory=lambda: int(_env("SCREEN_HEIGHT", "480")))
    fullscreen: bool = field(default_factory=lambda: _env("FULLSCREEN", "0") == "1")
