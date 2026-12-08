"""P2 - SerialHardwareBridge: traduce el ESP32 por USB a eventos del bus.

Protocolo (JSON por linea, 115200 baudios):
  ESP32 -> PC : {"event": "button", "type": "short"}   -> publica button.pressed
                {"event": "hello", "fw": "1.0.0"}       -> solo log
  PC -> ESP32 : {"cmd": "led", "state": "ESCUCHA"}

Este modulo es 100 % pasivo respecto al estado: solo reenvia lo que dice
state.changed. Nunca decide cuando escuchar ni tiene temporizadores de estado.
Si el ESP32 se desconecta, reintenta abrir el puerto cada 3 s.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from abc import ABC, abstractmethod
from typing import Any, Optional

from device.contracts import AssistantState, Event, Topics
from device.core.event_bus import IEventBus

log = logging.getLogger("hardware.serial")


class IHardwareBridge(ABC):
    @abstractmethod
    def connect(self, port: str, baudrate: int) -> bool: ...

    @abstractmethod
    def send_led_state(self, state: AssistantState) -> None: ...

    @abstractmethod
    def listen_serial_loop(self) -> None: ...


class SerialHardwareBridge(IHardwareBridge):
    def __init__(self, bus: IEventBus, port_name: str = "/dev/ttyUSB0", baudrate: int = 115200) -> None:
        self.__port_name = port_name
        self.__baudrate = baudrate
        self.__bus = bus
        self._serial: Any = None
        self._write_lock = threading.Lock()
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._last_state: AssistantState = AssistantState.ESPERA
        bus.subscribe(Topics.STATE_CHANGED, self.on_state_changed)

    # -- API del diagrama ---------------------------------------------------
    def connect(self, port: str, baudrate: int) -> bool:
        self.__port_name, self.__baudrate = port, baudrate
        try:
            import serial  # pyserial
        except ImportError:
            log.error("pyserial no instalado: pip install pyserial")
            return False
        try:
            if self._serial is not None:
                self._serial.close()
            self._serial = serial.Serial(port, baudrate, timeout=0.5)
            log.info("ESP32 conectado en %s", port)
            self.send_led_state(self._last_state)  # resincroniza el LED tras reconectar
            return True
        except Exception as exc:
            self._serial = None
            log.warning("no se pudo abrir %s: %s", port, exc)
            return False

    def listen_serial_loop(self) -> None:
        """Bucle bloqueante; se ejecuta en un hilo propio (ver start())."""
        while self._running:
            self.__bus.publish(Topics.HEARTBEAT, {"module": "hardware"})
            if self._serial is None:
                if not self.connect(self.__port_name, self.__baudrate):
                    time.sleep(3.0)
                    continue
            try:
                raw = self._serial.readline()
            except Exception as exc:
                log.warning("ESP32 desconectado: %s", exc)
                self.__bus.publish(Topics.ERROR_MODULE, {"module": "hardware", "error": str(exc)})
                self._serial = None
                continue
            if raw:
                self._handle_line(raw)

    def on_state_changed(self, event: Event) -> None:
        try:
            state = AssistantState(event.payload["new_state"])
        except (KeyError, ValueError):
            return
        self.send_led_state(state)

    def send_led_state(self, state: AssistantState) -> None:
        self._last_state = state
        if self._serial is None:
            return
        line = json.dumps({"cmd": "led", "state": state.value}) + "\n"
        try:
            with self._write_lock:
                self._serial.write(line.encode("utf-8"))
        except Exception as exc:
            log.warning("no se pudo enviar LED: %s", exc)
            self._serial = None

    # -- ciclo de vida -------------------------------------------------------
    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self.listen_serial_loop, name="serial-bridge", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._serial is not None:
            try:
                self._serial.close()
            except Exception:
                pass
            self._serial = None

    def restart(self) -> None:
        self.stop()
        time.sleep(0.2)
        self.start()

    # -- internos -----------------------------------------------------------
    def _handle_line(self, raw: bytes) -> None:
        try:
            msg = json.loads(raw.decode("utf-8", errors="ignore").strip())
        except json.JSONDecodeError:
            log.debug("linea serial ignorada: %r", raw[:80])
            return
        if msg.get("event") == "button":
            kind = "long" if msg.get("type") == "long" else "short"
            self.__bus.publish(Topics.BUTTON_PRESSED, {"type": kind})
        elif msg.get("event") == "hello":
            log.info("firmware ESP32 version %s", msg.get("fw"))
