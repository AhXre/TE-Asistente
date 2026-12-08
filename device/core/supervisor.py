"""P1 - SupervisorWatchdog: latidos, registro de errores y reinicio de modulos.

Cada modulo de larga duracion publica system.heartbeat {"module": nombre}
al menos cada 3 s. Si un modulo pasa 10 s sin latir, el supervisor lo
registra y llama a su callback de reinicio (criterios 6.2 y 6.3).

Los errores se escriben en logs rotativos (data/logs/assistant.log) y en
data/logs/errors.jsonl para el panel de diagnostico de la app de escritorio.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from device.contracts import Event, Topics, utcnow
from device.core.event_bus import IEventBus

log = logging.getLogger("core.supervisor")

HEARTBEAT_TIMEOUT_SEC = 10.0


def setup_logging(log_dir: Path, level: int = logging.INFO, console_level: int = logging.INFO) -> None:
    """Configura logging estructurado con rotacion (5 archivos de 2 MB)."""
    log_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)-18s %(message)s")
    root = logging.getLogger()
    root.setLevel(level)
    if not any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        fh = RotatingFileHandler(log_dir / "assistant.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8")
        fh.setFormatter(fmt)
        root.addHandler(fh)
    if not any(type(h) is logging.StreamHandler for h in root.handlers):
        sh = logging.StreamHandler()
        sh.setLevel(console_level)
        sh.setFormatter(fmt)
        root.addHandler(sh)


class SupervisorWatchdog:
    def __init__(self, bus: IEventBus, log_dir: Optional[Path] = None,
                 heartbeat_timeout: float = HEARTBEAT_TIMEOUT_SEC) -> None:
        self.__bus = bus
        self.__module_heartbeats: dict[str, float] = {}
        self.__restarters: dict[str, Callable[[], None]] = {}
        self.__timeout = heartbeat_timeout
        self.__error_file = (log_dir / "errors.jsonl") if log_dir else None
        self.__last_restart: dict[str, float] = {}
        bus.subscribe(Topics.HEARTBEAT, self._on_heartbeat)
        bus.subscribe("error.*", self._on_error)

    # -- registro (lo usa el arranque en main.py) ---------------------------
    def watch(self, module_name: str, restart: Callable[[], None]) -> None:
        """Registra un modulo vigilado y como reiniciarlo."""
        self.__restarters[module_name] = restart
        self.__module_heartbeats[module_name] = time.monotonic()

    # -- API publica del diagrama -----------------------------------------
    def check_health(self) -> None:
        now = time.monotonic()
        for module, last in list(self.__module_heartbeats.items()):
            if now - last > self.__timeout:
                self.log_error(module, f"sin latido por {now - last:.1f} s")
                self.restart_module(module)

    def restart_module(self, module_name: str) -> None:
        restarter = self.__restarters.get(module_name)
        if restarter is None:
            log.warning("no hay reinicio registrado para %s", module_name)
            return
        # Evita bucles de reinicio: maximo uno cada 15 s por modulo
        if time.monotonic() - self.__last_restart.get(module_name, 0.0) < 15.0:
            return
        self.__last_restart[module_name] = time.monotonic()
        log.warning("reiniciando modulo %s", module_name)
        try:
            restarter()
            self.__module_heartbeats[module_name] = time.monotonic()
        except Exception as exc:
            self.log_error(module_name, f"reinicio fallido: {exc!r}")

    def log_error(self, module: str, err: str) -> None:
        log.error("[%s] %s", module, err)
        if self.__error_file is not None:
            try:
                with self.__error_file.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps({"ts": utcnow().isoformat(), "module": module, "error": err},
                                        ensure_ascii=False) + "\n")
            except OSError:
                pass

    # -- handlers -----------------------------------------------------------
    def _on_heartbeat(self, event: Event) -> None:
        module = str(event.payload.get("module", "?"))
        self.__module_heartbeats[module] = time.monotonic()

    def _on_error(self, event: Event) -> None:
        self.log_error(str(event.payload.get("module", "?")), str(event.payload.get("error", "")))

    def snapshot(self) -> dict[str, float]:
        """Segundos desde el ultimo latido de cada modulo (para diagnostico)."""
        now = time.monotonic()
        return {m: round(now - t, 1) for m, t in self.__module_heartbeats.items()}
