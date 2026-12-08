"""Configuracion del backend por variables de entorno (ver .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./data/backend.db")
    jwt_secret: str = os.getenv("JWT_SECRET", "cambia-este-secreto-en-produccion")
    jwt_hours: int = int(os.getenv("JWT_HOURS", "720"))
    fcm_credentials: str = os.getenv("FCM_CREDENTIALS", "")      # ruta al JSON de cuenta de servicio
    push_interval_sec: int = int(os.getenv("PUSH_INTERVAL_SEC", "20"))
    cors_origins: str = os.getenv("CORS_ORIGINS", "*")


settings = Settings()
