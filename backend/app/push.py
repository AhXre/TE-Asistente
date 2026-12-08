"""P8 - CloudPushScheduler: notificaciones push (FCM) cuando vence un recordatorio.

Revisa cada PUSH_INTERVAL_SEC los recordatorios vencidos en los ultimos 2
minutos. Usa el mismo fire_id que el dispositivo (id + hora programada en UTC),
y FiredEvent garantiza que el movil no reciba dos avisos del mismo disparo.

Si FCM_CREDENTIALS no esta configurado, solo registra en el log (modo demo) y
de todos modos avisa a las apps abiertas por WebSocket.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC
from typing import Any, Optional

from app.models import now_utc
from app.realtime import RealtimeWebSocketGateway
from app.repository import PostgresRepository
from app.schemas import ReminderDTO

log = logging.getLogger("backend.push")


def fire_id_for(rem: ReminderDTO) -> str:
    return f"{rem.id}:{rem.due_at.astimezone(UTC).replace(microsecond=0).isoformat()}"


class CloudPushScheduler:
    def __init__(self, repo: PostgresRepository, gateway: RealtimeWebSocketGateway,
                 credentials_path: str = "", interval_sec: int = 20) -> None:
        self._repo = repo
        self._gateway = gateway
        self._interval = interval_sec
        self._messaging: Optional[Any] = None
        self._task: Optional[asyncio.Task] = None
        if credentials_path:
            try:
                import firebase_admin  # type: ignore
                from firebase_admin import credentials, messaging  # type: ignore
                if not firebase_admin._apps:
                    firebase_admin.initialize_app(credentials.Certificate(credentials_path))
                self._messaging = messaging
                log.info("FCM habilitado")
            except Exception as exc:
                log.warning("FCM no disponible: %s", exc)

    def send_fcm_push(self, user_id: str, rem: ReminderDTO, fire_id: str) -> None:
        tokens = self._repo.push_tokens(user_id)
        if not tokens:
            return
        if self._messaging is None:
            log.info("[push demo] %s -> %s (%d tokens)", fire_id, rem.content, len(tokens))
            return
        msg = self._messaging.MulticastMessage(
            tokens=tokens,
            notification=self._messaging.Notification(title="Recordatorio", body=rem.content),
            data={"reminder_id": rem.id, "fire_id": fire_id, "type": "reminder.fired"},
            android=self._messaging.AndroidConfig(priority="high"),
        )
        self._messaging.send_each_for_multicast(msg)

    async def tick(self) -> int:
        sent = 0
        for rem in self._repo.due_for_push(now_utc()):
            fire_id = fire_id_for(rem)
            if not rem.user_id or not self._repo.claim_fire(fire_id, rem.user_id):
                continue
            try:
                await asyncio.to_thread(self.send_fcm_push, rem.user_id, rem, fire_id)
            except Exception as exc:
                log.error("push fallo: %s", exc)
            await self._gateway.broadcast_to_user(rem.user_id, {"topic": "reminder.fired", "payload": {
                "reminder_id": rem.id, "content": rem.content, "fire_id": fire_id}}, only="user")
            sent += 1
        return sent

    async def run(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("error en el scheduler de push")
            await asyncio.sleep(self._interval)

    def start(self) -> None:
        self._task = asyncio.get_running_loop().create_task(self.run())

    def stop(self) -> None:
        if self._task:
            self._task.cancel()
