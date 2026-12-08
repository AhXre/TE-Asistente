"""P8 - DeviceSyncClient: lado del dispositivo del protocolo de sincronizacion.

- flush_outbox_to_cloud(): sube la outbox en lotes (POST /sync/push).
- pull_delta_from_cloud(): baja lo que cambio desde el cursor (GET /sync?since=).
- maintain_ws_connection(): WebSocket con reconexion; recibe avisos de cambios
  y comandos de las apps (text.input), y publica el estado del dispositivo.

Offline primero: si no hay red, nada falla; la outbox se acumula y se vacia al
reconectar. Un cambio local pendiente siempre gana sobre uno remoto que llegue
antes de haberlo subido (se resolvera en el servidor al subirlo).
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from typing import Any, Optional

import httpx

from device.contracts import Event, ReminderDTO, Topics
from device.core.event_bus import IEventBus
from device.storage.outbox import OutboxQueueRepository
from device.storage.reminder_repository import LocalReminderRepository

log = logging.getLogger("sync.client")


class DeviceSyncClient:
    def __init__(self, outbox: OutboxQueueRepository, local_repo: LocalReminderRepository, bus: IEventBus,
                 base_url: str, token: str, transport: Optional[httpx.AsyncBaseTransport] = None,
                 on_token_refreshed: Optional[Callable[[str], None]] = None) -> None:
        self.__outbox = outbox
        self.__local_repo = local_repo
        self.__bus = bus
        self._base = base_url.rstrip("/")
        self._token = token
        self._transport = transport
        self._on_token = on_token_refreshed
        self._ws: Any = None
        self._ws_queue: asyncio.Queue[dict] = asyncio.Queue(maxsize=200)
        self._online = False
        self._running = False
        self._lock = asyncio.Lock()
        self._last_state = "ESPERA"
        bus.subscribe(Topics.STATE_CHANGED, self._on_state)
        bus.subscribe(Topics.TURN_COMPLETED, self._on_turn)
        bus.subscribe(Topics.REMINDER_DUE, self._on_fired)
        bus.subscribe(Topics.ERROR_MODULE, self._on_error)

    # -- API del diagrama ---------------------------------------------------
    async def flush_outbox_to_cloud(self) -> int:
        async with self._lock:
            total = 0
            while True:
                batch = self.__outbox.get_pending_batch(50)
                if not batch:
                    break
                changes = [{"outbox_id": row["id"], "entity": row["entity"], "op": row["op"],
                            "payload": row["payload"]} for row in batch]
                try:
                    data = await self._request("POST", "/sync/push", json={"changes": changes})
                except Exception:
                    self.__outbox.bump_attempts([row["id"] for row in batch])
                    raise
                applied = list(data.get("applied", []))
                # El cursor NO avanza aqui: solo pull_delta lo mueve, para no saltar cambios ajenos
                self.__outbox.mark_synced(applied, self.__outbox.get_cursor())
                self._apply_remote(data.get("reminders", []))
                total += len(applied)
                if len(applied) < len(batch):
                    break
            if total:
                log.info("subidos %d cambios", total)
            return total

    async def pull_delta_from_cloud(self) -> int:
        async with self._lock:
            cursor = self.__outbox.get_cursor()
            data = await self._request("GET", "/sync", params={"since": cursor})
            applied = self._apply_remote(data.get("reminders", []))
            self.__outbox.mark_synced([], int(data.get("cursor", cursor)))
            if applied:
                log.info("bajados %d cambios (cursor %s)", applied, data.get("cursor"))
            return applied

    async def maintain_ws_connection(self) -> None:
        import websockets  # type: ignore
        url = self._base.replace("https://", "wss://").replace("http://", "ws://") + f"/ws?token={self._token}"
        backoff = 1.0
        while self._running:
            try:
                async with websockets.connect(url, ping_interval=20, ping_timeout=20) as ws:
                    self._ws = ws
                    self._set_online(True)
                    backoff = 1.0
                    await ws.send(json.dumps({"topic": "device.state",
                                              "payload": {"state": self._last_state, "reason": "conexion"}}))
                    await self._safe_sync()
                    sender = asyncio.create_task(self._ws_sender(ws))
                    try:
                        async for raw in ws:
                            await self._on_ws_message(raw)
                    finally:
                        sender.cancel()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.debug("WS desconectado: %s", exc)
            self._ws = None
            self._set_online(False)
            await asyncio.sleep(backoff)
            backoff = min(30.0, backoff * 2)

    # -- ciclo de vida -------------------------------------------------------
    async def run(self) -> None:
        self._running = True
        await asyncio.gather(self.maintain_ws_connection(), self._periodic())

    def stop(self) -> None:
        self._running = False

    # -- internos -----------------------------------------------------------
    async def _periodic(self) -> None:
        ticks = 0
        while self._running:
            await asyncio.sleep(5)
            ticks += 1
            try:
                if self.__outbox.pending_count():
                    await self.flush_outbox_to_cloud()
                if ticks % 12 == 0 or not self._online:      # cada minuto, o mientras no haya WS
                    await self.pull_delta_from_cloud()
                if ticks % (12 * 60 * 24) == 0:              # renueva el token una vez al dia
                    await self._refresh_token()
            except Exception as exc:
                log.debug("sincronizacion pendiente (sin red?): %s", exc)
            self.__bus.publish(Topics.SYNC_STATUS, {"online": self._online,
                                                    "pending": self.__outbox.pending_count()})
            self.__bus.publish(Topics.HEARTBEAT, {"module": "sync"})

    async def _safe_sync(self) -> None:
        try:
            await self.flush_outbox_to_cloud()
            await self.pull_delta_from_cloud()
        except Exception as exc:
            log.warning("sincronizacion fallida: %s", exc)

    async def _request(self, method: str, path: str, **kwargs: Any) -> dict:
        async with httpx.AsyncClient(base_url=self._base, transport=self._transport, timeout=8.0) as client:
            resp = await client.request(method, path, headers={"Authorization": f"Bearer {self._token}"}, **kwargs)
            if resp.status_code == 401:
                await self._refresh_token()
                resp = await client.request(method, path, headers={"Authorization": f"Bearer {self._token}"}, **kwargs)
            resp.raise_for_status()
            return resp.json()

    async def _refresh_token(self) -> None:
        async with httpx.AsyncClient(base_url=self._base, transport=self._transport, timeout=8.0) as client:
            resp = await client.post("/auth/refresh", headers={"Authorization": f"Bearer {self._token}"})
            if resp.status_code == 200:
                self._token = resp.json()["access_token"]
                if self._on_token:
                    self._on_token(self._token)
                log.info("token renovado")

    def _apply_remote(self, reminders: list) -> int:
        pending_ids = {str(row.get("entity_id")) for row in self.__outbox.get_pending_batch(1000)}
        count = 0
        for data in reminders:
            dto = ReminderDTO.from_dict(data)
            if str(dto.id) in pending_ids:
                continue                       # hay un cambio local sin subir: gana el local
            local = self.__local_repo.get(dto.id) if dto.deleted_at is None else None
            if local is not None and local.version > dto.version:
                continue
            self.__local_repo.save(dto, track=False)
            count += 1
        return count

    async def _on_ws_message(self, raw: Any) -> None:
        try:
            msg = json.loads(raw)
            topic, payload = msg.get("topic"), msg.get("payload") or {}
        except Exception:
            return
        if topic in ("reminder.created", "reminder.updated", "reminder.deleted"):
            await self._safe_pull()
        elif topic == "text.input":
            self.__bus.publish(Topics.TEXT_INPUT, {"text": str(payload.get("text", "")),
                                                   "source": str(payload.get("source", "app"))})
        elif topic == "button.pressed":
            self.__bus.publish(Topics.BUTTON_PRESSED, {"type": "short" if payload.get("type") != "long" else "long"})

    async def _safe_pull(self) -> None:
        try:
            await self.pull_delta_from_cloud()
        except Exception as exc:
            log.warning("no se pudo bajar cambios: %s", exc)

    async def _ws_sender(self, ws: Any) -> None:
        while True:
            msg = await self._ws_queue.get()
            await ws.send(json.dumps(msg, default=str))

    def _send(self, topic: str, payload: dict) -> None:
        if self._ws is None:
            return                              # al reconectar se envia el estado actual
        try:
            self._ws_queue.put_nowait({"topic": topic, "payload": payload})
        except asyncio.QueueFull:
            pass

    def _set_online(self, online: bool) -> None:
        if online != self._online:
            self._online = online
            log.info("nube %s", "conectada" if online else "desconectada (modo sin conexion)")
            self.__bus.publish(Topics.SYNC_STATUS, {"online": online, "pending": self.__outbox.pending_count()})

    # -- handlers del bus -----------------------------------------------------
    def _on_state(self, event: Event) -> None:
        self._last_state = str(event.payload.get("new_state", "ESPERA"))
        if self._ws is not None:
            self._send("device.state", {"state": self._last_state, "reason": event.payload.get("reason")})

    def _on_turn(self, event: Event) -> None:
        self.__outbox.enqueue_change("turn", "create", dict(event.payload))

    def _on_fired(self, event: Event) -> None:
        self._send("reminder.fired", {k: v for k, v in event.payload.items() if k != "late_minutes"})

    def _on_error(self, event: Event) -> None:
        self._send("device.error", {"module": event.payload.get("module"), "error": event.payload.get("error")})
