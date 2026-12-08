"""P1 - Bus de eventos asincrono (IEventBus + AsyncEventBus).

Reglas:
- publish() se puede llamar desde cualquier hilo (audio, serial, TTS). Si se
  llama fuera del hilo del event loop, se reprograma con call_soon_threadsafe.
- Los handlers reciben un objeto Event. Pueden ser funciones normales o async.
- Si un handler lanza una excepcion, el bus NO se cae: registra el error y
  publica error.module para que el Supervisor y el Orquestador reaccionen.
- subscribe("error.*") recibe todos los topics que empiezan con "error.".
  subscribe("*") recibe todo (lo usa el cliente de sincronizacion y los logs).
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import threading
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any

from device.contracts import Event, Topics

log = logging.getLogger("core.bus")

Handler = Callable[[Event], Any]


class IEventBus(ABC):
    @abstractmethod
    def publish(self, topic: str, payload: dict) -> None: ...

    @abstractmethod
    def subscribe(self, topic: str, handler: Callable) -> None: ...


class AsyncEventBus(IEventBus):
    def __init__(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        self.subscribers: dict[str, list[Handler]] = {}
        self._loop = loop
        self._loop_thread_id: int | None = None
        self._lock = threading.Lock()
        self._tasks: set[asyncio.Task] = set()

    # -- configuracion -----------------------------------------------------
    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Asocia el bus al event loop principal. Lo llama el Orquestador."""
        self._loop = loop
        self._loop_thread_id = threading.get_ident()

    # -- API publica del diagrama -----------------------------------------
    def subscribe(self, topic: str, handler: Callable) -> None:
        if not callable(handler):
            raise TypeError("handler debe ser callable")
        with self._lock:
            self.subscribers.setdefault(topic, []).append(handler)

    def publish(self, topic: str, payload: dict) -> None:
        if not isinstance(payload, dict):
            raise TypeError(f"payload de '{topic}' debe ser dict, no {type(payload).__name__}")
        event = Event(topic=topic, payload=payload)
        loop = self._loop
        if loop is not None and loop.is_running() and threading.get_ident() != self._loop_thread_id:
            loop.call_soon_threadsafe(self._dispatch, event)
        else:
            self._dispatch(event)

    # -- internos ----------------------------------------------------------
    def _handlers_for(self, topic: str) -> list[Handler]:
        with self._lock:
            handlers = list(self.subscribers.get(topic, []))
            for pattern, hs in self.subscribers.items():
                if pattern == "*" or (pattern.endswith(".*") and topic.startswith(pattern[:-1])):
                    if pattern != topic:
                        handlers.extend(hs)
        return handlers

    def _dispatch(self, event: Event) -> None:
        if event.topic != Topics.HEARTBEAT and event.topic not in (Topics.TTS_AMPLITUDE, Topics.MIC_AMPLITUDE):
            log.debug("evento %s %s", event.topic, _short(event.payload))
        for handler in self._handlers_for(event.topic):
            try:
                result = handler(event)
                if inspect.isawaitable(result):
                    self._schedule(result, handler, event)
            except Exception as exc:  # un handler roto no tumba el bus
                self._report(handler, event, exc)

    def _schedule(self, coro: Any, handler: Handler, event: Event) -> None:
        try:
            loop = self._loop or asyncio.get_running_loop()
        except RuntimeError:
            log.error("handler async %s sin event loop; evento %s descartado", _name(handler), event.topic)
            return

        async def runner() -> None:
            try:
                await coro
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._report(handler, event, exc)

        task = loop.create_task(runner())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _report(self, handler: Handler, event: Event, exc: Exception) -> None:
        log.exception("handler %s fallo procesando %s: %s", _name(handler), event.topic, exc)
        if event.topic.startswith("error."):
            return  # evita recursion infinita
        self._dispatch(Event(topic=Topics.ERROR_MODULE, payload={
            "module": _name(handler), "error": repr(exc), "topic": event.topic,
        }))


def _name(handler: Handler) -> str:
    owner = getattr(handler, "__self__", None)
    if owner is not None:
        return f"{type(owner).__name__}.{getattr(handler, '__name__', '?')}"
    return getattr(handler, "__qualname__", repr(handler))


def _short(payload: dict) -> dict:
    return {k: (f"<{len(v)} bytes>" if isinstance(v, (bytes, bytearray)) else v) for k, v in payload.items()}
