"""P8 - Backend del Asistente: FastAPI + PostgreSQL + WebSocket + push.

Ejecutar en desarrollo:   uvicorn app.main:app --reload
Documentacion OpenAPI:    http://localhost:8000/docs
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.models import make_session_factory
from app.push import CloudPushScheduler
from app.realtime import RealtimeWebSocketGateway
from app.repository import PostgresRepository
from app.rest import RESTController

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def create_app(database_url: Optional[str] = None, start_push: bool = True) -> FastAPI:
    repo = PostgresRepository(make_session_factory(database_url or settings.database_url))
    gateway = RealtimeWebSocketGateway(repo)
    pusher = CloudPushScheduler(repo, gateway, settings.fcm_credentials, settings.push_interval_sec)
    controller = RESTController(repo, gateway)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if start_push:
            pusher.start()
        yield
        pusher.stop()

    app = FastAPI(title="Asistente Tecnológico Inteligente - API", version="1.0.0", lifespan=lifespan,
                  description="Sincronización de recordatorios, historial, ajustes y estado del dispositivo.")
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins.split(","), allow_methods=["*"],
                       allow_headers=["*"])
    app.include_router(controller.build_router())

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket) -> None:
        await gateway.endpoint(ws)

    app.state.repo = repo
    app.state.gateway = gateway
    app.state.pusher = pusher
    return app


app = create_app()
