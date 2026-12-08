"""DTOs del backend (espejo de device/contracts.py y shared/contracts/)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class ReminderDTO(BaseModel):
    id: str
    user_id: Optional[str] = None
    content: str = Field(min_length=1, max_length=500)
    due_at: datetime
    recurrence: Optional[str] = None
    status: Literal["pending", "fired", "snoozed", "done"] = "pending"
    origin: Literal["device", "mobile", "desktop"] = "device"
    version: int = 0
    updated_at: Optional[datetime] = None
    deleted_at: Optional[datetime] = None


class ReminderCreate(BaseModel):
    content: str = Field(min_length=1, max_length=500)
    due_at: datetime
    recurrence: Optional[str] = None
    origin: Literal["mobile", "desktop", "device"] = "mobile"


class ReminderPatch(BaseModel):
    content: Optional[str] = Field(default=None, min_length=1, max_length=500)
    due_at: Optional[datetime] = None
    recurrence: Optional[str] = None
    status: Optional[Literal["pending", "fired", "snoozed", "done"]] = None
    origin: Literal["mobile", "desktop", "device"] = "mobile"


class TurnDTO(BaseModel):
    id: str
    user_id: Optional[str] = None
    device_id: Optional[str] = None
    user_text: str
    intent: str
    response_text: str
    created_at: datetime


class SettingsDTO(BaseModel):
    user_id: Optional[str] = None
    assistant_name: str = "Nova"
    voice: str = "es_MX-claude-high"
    quiet_hours: str = "22:00-07:00"
    timezone: str = "America/Mexico_City"


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=6, max_length=200)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str


class PairingStart(BaseModel):
    pairing_token: str = Field(min_length=8, max_length=64)
    device_name: str = "Asistente"
    app_version: str = "1.0.0"


class PairRequest(BaseModel):
    token: str


class SyncChange(BaseModel):
    outbox_id: int
    entity: Literal["reminder", "turn"]
    op: str
    payload: dict[str, Any]


class SyncPush(BaseModel):
    changes: list[SyncChange]


class DeviceStateIn(BaseModel):
    state: str
    reason: Optional[str] = None


class PushRegister(BaseModel):
    token: str
    platform: str = "android"
