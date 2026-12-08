"""P8 - RESTController: API REST documentada con OpenAPI (/docs).

Recursos: /auth, /reminders, /history, /settings, /devices, /sync, /push.
Cada cambio de recordatorio por REST (apps) se difunde por WebSocket para que
el dispositivo y la otra app lo vean al instante (criterio 5.4).
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse

from app.auth import Principal, create_token, current_device, current_principal, hash_password, verify_password
from app.models import now_utc
from app.realtime import RealtimeWebSocketGateway
from app.repository import PostgresRepository
from app.schemas import (
    Credentials,
    DeviceStateIn,
    PairingStart,
    PairRequest,
    PushRegister,
    ReminderCreate,
    ReminderDTO,
    ReminderPatch,
    SettingsDTO,
    SyncPush,
    TokenOut,
    TurnDTO,
)


class RESTController:
    def __init__(self, repo: PostgresRepository, gateway: RealtimeWebSocketGateway) -> None:
        self._repo = repo
        self._gw = gateway

    def build_router(self) -> APIRouter:
        router = APIRouter()
        router.include_router(self._auth_router())
        router.include_router(self.crud_reminders())
        router.include_router(self._sync_router())
        router.include_router(self._misc_router())
        return router

    # -- API del diagrama ---------------------------------------------------
    def crud_reminders(self) -> APIRouter:
        r = APIRouter(prefix="/reminders", tags=["reminders"])
        repo, gw = self._repo, self._gw

        @r.get("", response_model=list[ReminderDTO])
        def list_reminders(start: Optional[datetime] = None, end: Optional[datetime] = None,
                           q: Optional[str] = None, include_done: bool = True,
                           p: Principal = Depends(current_principal)) -> list[ReminderDTO]:
            return repo.list_reminders(p.user_id, start, end, q, include_done)

        @r.post("", response_model=ReminderDTO, status_code=201)
        async def create(body: ReminderCreate, p: Principal = Depends(current_principal)) -> ReminderDTO:
            dto = ReminderDTO(id=str(uuid.uuid4()), user_id=p.user_id, content=body.content, due_at=body.due_at,
                              recurrence=body.recurrence, origin=body.origin)
            saved = repo.upsert_reminder(dto, p.user_id)
            await gw.broadcast_to_user(p.user_id, {"topic": "reminder.created", "payload": saved.model_dump(mode="json")})
            return saved

        @r.put("/{reminder_id}", response_model=ReminderDTO)
        async def modify(reminder_id: str, body: ReminderPatch, p: Principal = Depends(current_principal)) -> ReminderDTO:
            current = repo.get_reminder(p.user_id, reminder_id)
            if current is None or current.deleted_at is not None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "no existe")
            data = current.model_dump()
            data.update({k: v for k, v in body.model_dump().items() if v is not None})
            if body.due_at is not None and current.status in ("fired", "snoozed") and body.status is None:
                data["status"] = "pending"
            saved = repo.upsert_reminder(ReminderDTO(**data), p.user_id)
            await gw.broadcast_to_user(p.user_id, {"topic": "reminder.updated", "payload": saved.model_dump(mode="json")})
            return saved

        @r.delete("/{reminder_id}", status_code=204)
        async def delete(reminder_id: str, p: Principal = Depends(current_principal)) -> None:
            current = repo.get_reminder(p.user_id, reminder_id)
            if current is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "no existe")
            current.deleted_at = now_utc()
            saved = repo.upsert_reminder(current, p.user_id)
            await gw.broadcast_to_user(p.user_id, {"topic": "reminder.deleted", "payload": saved.model_dump(mode="json")})

        return r

    def get_sync_delta(self, user_id: str, since: int) -> dict:
        changes = self._repo.get_changes_since(user_id, since)
        cursor = max([seq for seq, _ in changes], default=since)
        return {"cursor": cursor, "reminders": [dto.model_dump(mode="json") for _, dto in changes],
                "settings": self._repo.get_settings(user_id).model_dump(mode="json")}

    def pair_device_qr(self, token: str, user_id: str) -> dict:
        dev = self._repo.complete_pairing(token, user_id)
        if dev is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "codigo de emparejamiento invalido")
        return {"device_id": dev.id, "name": dev.name, "paired": True}

    # -- routers ---------------------------------------------------------------
    def _auth_router(self) -> APIRouter:
        r = APIRouter(prefix="/auth", tags=["auth"])
        repo = self._repo

        @r.post("/register", response_model=TokenOut, status_code=201)
        def register(body: Credentials) -> TokenOut:
            try:
                user_id = repo.create_user(body.email.lower().strip(), hash_password(body.password))
            except ValueError as exc:
                raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
            return TokenOut(access_token=create_token(user_id), user_id=user_id)

        @r.post("/login", response_model=TokenOut)
        def login(body: Credentials) -> TokenOut:
            user = repo.find_user(body.email.lower().strip())
            if user is None or not verify_password(body.password, user.password_hash):
                raise HTTPException(status.HTTP_401_UNAUTHORIZED, "credenciales invalidas")
            return TokenOut(access_token=create_token(user.id), user_id=user.id)

        @r.post("/refresh", response_model=TokenOut)
        def refresh(p: Principal = Depends(current_principal)) -> TokenOut:
            return TokenOut(access_token=create_token(p.user_id, p.kind, p.device_id), user_id=p.user_id)

        return r

    def _sync_router(self) -> APIRouter:
        r = APIRouter(prefix="/sync", tags=["sync"])
        repo, gw = self._repo, self._gw

        @r.get("")
        def pull(since: int = Query(0, ge=0), p: Principal = Depends(current_principal)) -> dict:
            return self.get_sync_delta(p.user_id, since)

        @r.post("/push")
        async def push(body: SyncPush, p: Principal = Depends(current_principal)) -> dict:
            applied: list[int] = []
            stored: list[dict] = []
            for change in body.changes:
                try:
                    if change.entity == "reminder":
                        payload = dict(change.payload)
                        payload["user_id"] = p.user_id
                        saved = repo.upsert_reminder(ReminderDTO(**payload), p.user_id)
                        topic = "reminder.deleted" if saved.deleted_at else "reminder.updated"
                        stored.append(saved.model_dump(mode="json"))
                        await gw.broadcast_to_user(p.user_id, {"topic": topic, "payload": stored[-1]}, only="user")
                    elif change.entity == "turn":
                        payload = dict(change.payload)
                        payload["user_id"] = p.user_id
                        turn = TurnDTO(**payload)
                        repo.save_turn(turn)
                        await gw.broadcast_to_user(p.user_id, {"topic": "turn.created",
                                                               "payload": turn.model_dump(mode="json")}, only="user")
                    applied.append(change.outbox_id)
                except PermissionError:
                    applied.append(change.outbox_id)      # se descarta: no es suyo
                except Exception as exc:
                    raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                        f"cambio {change.outbox_id} invalido: {exc}") from exc
            return {"applied": applied, "reminders": stored, "cursor": repo.current_cursor()}

        return r

    def _misc_router(self) -> APIRouter:
        r = APIRouter()
        repo, gw = self._repo, self._gw

        @r.get("/health", tags=["system"])
        def health() -> dict:
            return {"status": "ok", "time": now_utc().isoformat()}

        @r.get("/history", response_model=list[TurnDTO], tags=["history"])
        def history(q: Optional[str] = None, limit: int = Query(200, le=1000),
                    p: Principal = Depends(current_principal)) -> list[TurnDTO]:
            return repo.list_turns(p.user_id, q, limit)

        @r.get("/history/export.csv", tags=["history"])
        def export(q: Optional[str] = None, p: Principal = Depends(current_principal)) -> StreamingResponse:
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(["fecha", "usuario", "intencion", "asistente"])
            for t in repo.list_turns(p.user_id, q, 5000):
                writer.writerow([t.created_at.isoformat(), t.user_text, t.intent, t.response_text])
            return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                                     headers={"Content-Disposition": "attachment; filename=historial.csv"})

        @r.get("/settings", response_model=SettingsDTO, tags=["settings"])
        def get_settings(p: Principal = Depends(current_principal)) -> SettingsDTO:
            return repo.get_settings(p.user_id)

        @r.put("/settings", response_model=SettingsDTO, tags=["settings"])
        async def put_settings(body: SettingsDTO, p: Principal = Depends(current_principal)) -> SettingsDTO:
            saved = repo.put_settings(p.user_id, body)
            await gw.broadcast_to_user(p.user_id, {"topic": "settings.updated", "payload": saved.model_dump()})
            return saved

        @r.get("/devices", tags=["devices"])
        def devices(p: Principal = Depends(current_principal)) -> list[dict]:
            return repo.list_devices(p.user_id)

        @r.post("/devices/pairing/start", tags=["devices"])
        def pairing_start(body: PairingStart) -> dict:
            device_id = repo.start_pairing(body.pairing_token, body.device_name, body.app_version)
            return {"device_id": device_id, "status": "waiting"}

        @r.get("/devices/pairing/{token}", tags=["devices"])
        def pairing_status(token: str) -> dict:
            dev = repo.pairing_status(token)
            if dev is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "codigo desconocido")
            if not dev.paired or not dev.user_id:
                return {"status": "waiting"}
            return {"status": "paired", "device_id": dev.id, "user_id": dev.user_id,
                    "device_token": create_token(dev.user_id, "device", dev.id)}

        @r.post("/devices/pair", tags=["devices"])
        def pair(body: PairRequest, p: Principal = Depends(current_principal)) -> dict:
            if p.kind != "user":
                raise HTTPException(status.HTTP_403_FORBIDDEN, "solo usuarios")
            return self.pair_device_qr(body.token, p.user_id)

        @r.post("/devices/state", tags=["devices"])
        async def device_state(body: DeviceStateIn, p: Principal = Depends(current_device)) -> dict:
            await gw.handle_device_state(p.device_id or "", body.state, p.user_id, body.reason)
            return {"ok": True}

        @r.post("/push/register", tags=["push"])
        def push_register(body: PushRegister, p: Principal = Depends(current_principal)) -> dict:
            repo.add_push_token(p.user_id, body.token, body.platform)
            return {"ok": True}

        return r
