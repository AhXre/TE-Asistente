"""P8 - RealtimeWebSocketGateway: eventos en vivo entre dispositivo y apps.

Conexion: wss://<host>/ws?token=<JWT>. Mensajes JSON {"topic": ..., "payload": {...}}.

Del servidor a todos los clientes del usuario:
  reminder.created | reminder.updated | reminder.deleted | reminder.fired
  device.state | device.error | turn.created
Del dispositivo:      device.state, device.error, reminder.fired (se reenvian a las apps)
De las apps:          text.input, button.pressed (se reenvian al dispositivo)
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Optional

from fastapi import WebSocket, WebSocketDisconnect

from app.auth import Principal, decode_token
from app.repository import PostgresRepository

log = logging.getLogger("backend.ws")

DEVICE_TOPICS = {"device.state", "device.error", "reminder.fired", "device.heartbeat"}
APP_TOPICS = {"text.input", "button.pressed"}


@dataclass(eq=False)
class _Conn:
    ws: WebSocket
    principal: Principal


class RealtimeWebSocketGateway:
    def __init__(self, repo: PostgresRepository) -> None:
        self.active_connections: dict[str, list[_Conn]] = {}
        self._repo = repo
        self._lock = asyncio.Lock()

    # -- API del diagrama ---------------------------------------------------
    async def broadcast_to_user(self, user_id: str, event: dict, only: Optional[str] = None,
                                exclude: Optional[WebSocket] = None) -> None:
        """event = {"topic": ..., "payload": ...}. only="device"|"user" filtra por tipo."""
        message = json.dumps(event, default=str, ensure_ascii=False)
        dead: list[_Conn] = []
        for conn in list(self.active_connections.get(user_id, [])):
            if conn.ws is exclude or (only and conn.principal.kind != only):
                continue
            try:
                await conn.ws.send_text(message)
            except Exception:
                dead.append(conn)
        for conn in dead:
            await self._remove(user_id, conn)

    async def handle_device_state(self, device_id: str, state: str, user_id: Optional[str] = None,
                                  reason: Optional[str] = None) -> None:
        self._repo.set_device_state(device_id, state)
        if user_id:
            await self.broadcast_to_user(user_id, {"topic": "device.state", "payload": {
                "device_id": device_id, "state": state, "reason": reason}}, only="user")

    # -- endpoint -------------------------------------------------------------
    async def endpoint(self, ws: WebSocket) -> None:
        token = ws.query_params.get("token", "")
        try:
            principal = decode_token(token)
        except Exception:
            await ws.close(code=4401)
            return
        await ws.accept()
        conn = _Conn(ws=ws, principal=principal)
        async with self._lock:
            self.active_connections.setdefault(principal.user_id, []).append(conn)
        log.info("WS conectado %s (%s)", principal.user_id, principal.kind)
        if principal.kind == "user" and principal.user_id:
            # Envia el ultimo estado conocido de los dispositivos al abrir la app
            for dev in self._repo.list_devices(principal.user_id):
                await ws.send_text(json.dumps({"topic": "device.state", "payload": {
                    "device_id": dev["id"], "state": dev["last_state"], "reason": "snapshot"}}))
        try:
            while True:
                raw = await ws.receive_text()
                await self._on_message(conn, raw)
        except WebSocketDisconnect:
            pass
        finally:
            await self._remove(principal.user_id, conn)

    async def _on_message(self, conn: _Conn, raw: str) -> None:
        try:
            msg = json.loads(raw)
            topic, payload = str(msg["topic"]), dict(msg.get("payload") or {})
        except Exception:
            return
        p = conn.principal
        if p.kind == "device" and topic in DEVICE_TOPICS:
            if topic == "device.state" and p.device_id:
                await self.handle_device_state(p.device_id, str(payload.get("state", "ESPERA")), p.user_id,
                                               payload.get("reason"))
                return
            if topic == "reminder.fired":
                fire_id = str(payload.get("fire_id", ""))
                if not fire_id or not self._repo.claim_fire(fire_id, p.user_id):
                    return
            payload.setdefault("device_id", p.device_id)
            await self.broadcast_to_user(p.user_id, {"topic": topic, "payload": payload}, only="user")
        elif p.kind == "user" and topic in APP_TOPICS:
            await self.broadcast_to_user(p.user_id, {"topic": topic, "payload": payload}, only="device")

    async def _remove(self, user_id: str, conn: _Conn) -> None:
        async with self._lock:
            conns = self.active_connections.get(user_id, [])
            if conn in conns:
                conns.remove(conn)
            if not conns:
                self.active_connections.pop(user_id, None)
