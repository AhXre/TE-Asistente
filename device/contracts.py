"""P0 - Contratos globales (DTOs) del Asistente Tecnologico Inteligente.

Dueno: Persona 1 (Arquitecto Core).

Este archivo es el "idioma comun" de todos los paquetes. Ningun modulo debe
definir sus propias versiones de estas clases: todos importan desde aqui.
Cambiar un campo de este archivo es un cambio de contrato y requiere acuerdo
del equipo (y actualizar el diagrama PlantUML y shared/contracts/).
"""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any, Optional
from uuid import UUID


def utcnow() -> datetime:
    """Hora actual con zona horaria UTC (nunca usar datetime.now() sin tz)."""
    return datetime.now(UTC)


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value is not None else None


def _parse_dt(value: Any) -> Optional[datetime]:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _parse_uuid(value: Any) -> Optional[UUID]:
    if value is None or value == "":
        return None
    if isinstance(value, UUID):
        return value
    return UUID(str(value))


# ---------------------------------------------------------------------------
# Topics oficiales del Bus de Eventos (Manual de Desarrollo, seccion 3)
# ---------------------------------------------------------------------------
class Topics:
    """Nombres exactos de los eventos. Usar siempre estas constantes."""

    # Diccionario oficial del manual
    WAKE_DETECTED = "wake.detected"          # P3 -> P1  {"source": "mic", "confidence": 0.95}
    BUTTON_PRESSED = "button.pressed"        # P2 -> P1  {"type": "short" | "long"}
    STATE_CHANGED = "state.changed"          # P1 -> P7, P2, apps {"new_state", "previous_state", "reason"}
    AUDIO_CAPTURED = "audio.captured"        # P3 -> P1  {"duration_ms", "pcm_data", "sample_rate"}
    TTS_AMPLITUDE = "tts.amplitude"          # P3 -> P7  {"level": 0.85}
    REMINDER_DUE = "reminder.due"            # P6 -> P1  {"reminder_id", "content", "fire_id"}

    # Extensiones documentadas en docs/CONTRATOS.md
    MIC_AMPLITUDE = "mic.amplitude"          # P3 -> P7  {"level": 0.4}
    INTENT_RESOLVED = "intent.resolved"      # P1 -> logs/apps {"intent", "confidence", "slots"}
    RESPONSE_TEXT = "response.text"          # P1 -> P7, apps {"text": "..."} (subtitulo)
    TEXT_INPUT = "text.input"                # apps/CLI -> P1 {"text": "...", "source": "mobile"}
    TURN_COMPLETED = "turn.completed"        # P1 -> P8 TurnDTO serializado
    REMINDER_CHANGED = "reminder.changed"    # P6 -> P8/apps {"reminder_id", "op"}
    HEARTBEAT = "system.heartbeat"           # todos -> P1 Supervisor {"module": "audio"}
    ERROR_MODULE = "error.module"            # cualquiera -> P1 {"module", "error"}
    SYNC_STATUS = "sync.status"              # P8 -> logs/cara {"online": bool, "pending": int}


# ---------------------------------------------------------------------------
# Enumeraciones
# ---------------------------------------------------------------------------
class AssistantState(str, Enum):
    """Los 7 estados de interaccion que pide la rubrica (criterio 1.2)."""

    ESPERA = "ESPERA"
    ESCUCHA = "ESCUCHA"
    PROCESAMIENTO = "PROCESAMIENTO"
    EJECUCION = "EJECUCION"
    RESPUESTA = "RESPUESTA"
    NOTIFICACION = "NOTIFICACION"
    ERROR = "ERROR"


class Intents:
    """Intenciones soportadas por el NLU (Arquitectura, seccion 2.2)."""

    CONSULTAR_HORA = "consultar_hora"
    CONSULTAR_FECHA = "consultar_fecha"
    CREAR_RECORDATORIO = "crear_recordatorio"
    LISTAR_RECORDATORIOS = "listar_recordatorios"
    MODIFICAR_RECORDATORIO = "modificar_recordatorio"
    ELIMINAR_RECORDATORIO = "eliminar_recordatorio"
    POSPONER_RECORDATORIO = "posponer_recordatorio"
    COMPLETAR_RECORDATORIO = "completar_recordatorio"
    PREGUNTA_GENERAL = "pregunta_general"
    AYUDA = "ayuda"
    CANCELAR = "cancelar"
    CONFIRMAR = "confirmar"
    NEGAR = "negar"
    DESCONOCIDO = "desconocido"

    ALL = (
        CONSULTAR_HORA, CONSULTAR_FECHA, CREAR_RECORDATORIO, LISTAR_RECORDATORIOS,
        MODIFICAR_RECORDATORIO, ELIMINAR_RECORDATORIO, POSPONER_RECORDATORIO,
        COMPLETAR_RECORDATORIO, PREGUNTA_GENERAL, AYUDA, CANCELAR, CONFIRMAR, NEGAR,
        DESCONOCIDO,
    )


class ActionType:
    """Valores validos de Action.action_type."""

    EXECUTE = "execute"      # mandar al SkillRouter
    CLARIFY = "clarify"      # falta un dato: decir clarification_prompt y escuchar
    CONFIRM = "confirm"      # pedir si/no antes de ejecutar
    RESPOND = "respond"      # solo decir clarification_prompt y terminar


# ---------------------------------------------------------------------------
# DTOs del diagrama de clases (P0: Contratos Globales)
# ---------------------------------------------------------------------------
@dataclass
class Event:
    topic: str
    payload: dict
    timestamp: datetime = field(default_factory=utcnow)


@dataclass
class Transcript:
    text: str
    confidence: float
    lang: str = "es"


@dataclass
class AudioSegment:
    pcm_data: bytes                 # PCM int16 little-endian mono
    sample_rate: int = 16000
    duration_ms: float = 0.0

    @staticmethod
    def empty(sample_rate: int = 16000) -> AudioSegment:
        return AudioSegment(pcm_data=b"", sample_rate=sample_rate, duration_ms=0.0)

    @property
    def is_empty(self) -> bool:
        return len(self.pcm_data) == 0


@dataclass
class Action:
    action_type: str
    intent: str
    params: dict = field(default_factory=dict)
    requires_confirmation: bool = False
    clarification_prompt: str = ""


@dataclass
class IntentResult:
    intent: str
    confidence: float
    slots: dict = field(default_factory=dict)
    faltantes: list = field(default_factory=list)
    referencia: Optional[str] = None

    @staticmethod
    def unknown() -> IntentResult:
        return IntentResult(intent=Intents.DESCONOCIDO, confidence=0.0)


@dataclass
class ReminderDTO:
    id: UUID
    user_id: Optional[UUID]
    content: str
    due_at: datetime
    recurrence: Optional[str] = None           # None | "diaria" | "semanal" | RRULE
    status: str = "pending"                    # pending | fired | snoozed | done
    origin: str = "device"                     # device | mobile | desktop
    version: int = 0
    updated_at: datetime = field(default_factory=utcnow)
    deleted_at: Optional[datetime] = None

    @staticmethod
    def new(content: str, due_at: datetime, recurrence: Optional[str] = None,
            user_id: Optional[UUID] = None, origin: str = "device") -> ReminderDTO:
        return ReminderDTO(id=uuid.uuid4(), user_id=user_id, content=content,
                           due_at=due_at, recurrence=recurrence, origin=origin)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "user_id": str(self.user_id) if self.user_id else None,
            "content": self.content,
            "due_at": _iso(self.due_at),
            "recurrence": self.recurrence,
            "status": self.status,
            "origin": self.origin,
            "version": self.version,
            "updated_at": _iso(self.updated_at),
            "deleted_at": _iso(self.deleted_at),
        }

    @staticmethod
    def from_dict(data: dict) -> ReminderDTO:
        due = _parse_dt(data["due_at"])
        assert due is not None
        return ReminderDTO(
            id=_parse_uuid(data["id"]) or uuid.uuid4(),
            user_id=_parse_uuid(data.get("user_id")),
            content=str(data["content"]),
            due_at=due,
            recurrence=data.get("recurrence"),
            status=data.get("status", "pending"),
            origin=data.get("origin", "device"),
            version=int(data.get("version", 0)),
            updated_at=_parse_dt(data.get("updated_at")) or utcnow(),
            deleted_at=_parse_dt(data.get("deleted_at")),
        )


@dataclass
class SkillResult:
    success: bool
    speech: str
    data: dict = field(default_factory=dict)
    expect_reply: bool = False


@dataclass
class SettingsDTO:
    user_id: Optional[UUID]
    assistant_name: str = "Nova"
    voice: str = "es_MX-claude-high"
    quiet_hours: str = "22:00-07:00"
    timezone: str = "America/Mexico_City"


@dataclass
class TurnDTO:
    id: UUID
    user_id: Optional[UUID]
    device_id: Optional[UUID]
    user_text: str
    intent: str
    response_text: str
    created_at: datetime = field(default_factory=utcnow)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["id"] = str(self.id)
        data["user_id"] = str(self.user_id) if self.user_id else None
        data["device_id"] = str(self.device_id) if self.device_id else None
        data["created_at"] = self.created_at.isoformat()
        return data
