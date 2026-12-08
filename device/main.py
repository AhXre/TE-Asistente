"""Punto de arranque del dispositivo (raiz de composicion).

Aqui, y solo aqui, se construyen todos los modulos y se conectan por el bus.
Ningun paquete importa la implementacion de otro: esta es la unica pieza que
conoce a todos (Arquitectura hexagonal: puertos y adaptadores).

Uso:
  python -m device.main                 # modo completo (microfono, ESP32, cara, nube)
  python -m device.main --text          # escribe en la terminal en lugar de hablar
  python -m device.main --text --no-face --no-esp32 --no-sync   # prueba minima
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sys
import threading
import uuid
from typing import Any, Optional
from uuid import UUID

from device.config import DeviceConfig, load_dotenv
from device.contracts import Event, Topics
from device.core.event_bus import AsyncEventBus
from device.core.orchestrator import AssistantOrchestrator
from device.core.state_machine import StateMachine
from device.core.supervisor import SupervisorWatchdog, setup_logging
from device.dialogue.manager import DialogueManager
from device.dialogue.session_context import SessionContext
from device.nlu.classifier import LocalFastClassifier
from device.nlu.date_normalizer import DateNormalizer
from device.nlu.engine import HybridNLUEngine
from device.nlu.llm_client import LLMClient
from device.nlu.llm_parser import StructuredLLMParser
from device.skills.base import SkillRouter
from device.skills.basic import HelpSkill, QASkill, TimeDateSkill
from device.storage.database import SQLiteDatabase
from device.storage.outbox import OutboxQueueRepository
from device.storage.reminder_repository import LocalReminderRepository
from device.storage.reminder_skill import ReminderSkill
from device.storage.scheduler import LocalReminderScheduler
from device.stt.manager import STTManager
from device.stt.providers import FasterWhisperSTT, VoskFallbackSTT
from device.tts.piper_adapter import PiperTTSAdapter

log = logging.getLogger("main")


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Asistente Tecnológico Inteligente - dispositivo")
    ap.add_argument("--text", action="store_true", help="entrada por teclado en lugar de micrófono")
    ap.add_argument("--no-face", action="store_true", help="no abrir la pantalla de la cara")
    ap.add_argument("--no-esp32", action="store_true", help="no usar el periférico ESP32")
    ap.add_argument("--no-sync", action="store_true", help="no conectarse al backend")
    ap.add_argument("--fullscreen", action="store_true", help="cara en pantalla completa (modo kiosco)")
    ap.add_argument("--debug", action="store_true")
    return ap.parse_args(argv)


async def amain(args: argparse.Namespace) -> None:
    load_dotenv()
    cfg = DeviceConfig()
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    setup_logging(cfg.data_dir / "logs", logging.DEBUG if args.debug else logging.INFO,
                  console_level=logging.WARNING if args.text and not args.debug else logging.INFO)

    # ---- P1 nucleo
    bus = AsyncEventBus()
    bus.bind_loop(asyncio.get_running_loop())
    state_machine = StateMachine(bus)
    supervisor = SupervisorWatchdog(bus, cfg.data_dir / "logs")

    # ---- P6 datos locales
    db = SQLiteDatabase(cfg.data_dir / "assistant.db")
    db.init_schema()
    outbox = OutboxQueueRepository(db)
    reminders = LocalReminderRepository(db, cfg.timezone)
    scheduler = LocalReminderScheduler(reminders, bus)

    # ---- credenciales de nube (si el dispositivo ya esta emparejado)
    from device.sync.pairing import load_credentials
    cred_path = cfg.data_dir / "device.json"
    creds = None if args.no_sync else load_credentials(cred_path)
    user_id = _uuid(creds.get("user_id")) if creds else None
    device_id = _uuid(creds.get("device_id")) if creds else None

    # ---- P4 STT + NLU
    llm = LLMClient()
    nlu = HybridNLUEngine(LocalFastClassifier(cfg.timezone), StructuredLLMParser(llm), DateNormalizer(cfg.timezone))
    stt = STTManager(FasterWhisperSTT(cfg.whisper_model, compute_type=cfg.whisper_compute),
                     VoskFallbackSTT(cfg.vosk_model_path))

    # ---- P5 dialogo y habilidades (+ ReminderSkill de P6)
    ctx = SessionContext()
    dialogue = DialogueManager(ctx)
    router = SkillRouter()
    router.register(TimeDateSkill(cfg.timezone))
    router.register(ReminderSkill(reminders, outbox, cfg.timezone, user_id))
    router.register(QASkill(llm))
    router.register(HelpSkill())

    # ---- P3 voz
    tts = PiperTTSAdapter(bus, cfg.piper_model, cfg.piper_bin, cfg.output_device or None)
    threading.Thread(target=tts.warm_cache, name="tts-warmup", daemon=True).start()

    orchestrator = AssistantOrchestrator(bus, state_machine, stt=stt, nlu=nlu, dialogue=dialogue, router=router,
                                         tts=tts, session_context=ctx, device_id=device_id, user_id=user_id)
    tasks: list[asyncio.Task] = []
    stoppers: list[Any] = []

    if not args.text:
        from device.audio.input_manager import AudioInputManager
        from device.audio.vad import SileroVADProcessor
        from device.audio.wake_word import WakeWordDetector
        audio = AudioInputManager(bus, WakeWordDetector(cfg.wake_word_model, cfg.wake_word_threshold),
                                  SileroVADProcessor(), input_device=cfg.input_device or None)
        audio.start()
        supervisor.watch("audio", audio.restart)
        stoppers.append(audio.stop)
    else:
        _start_console(bus)

    # ---- P2 periferico ESP32
    if not args.no_esp32:
        from device.hardware.serial_bridge import SerialHardwareBridge
        bridge = SerialHardwareBridge(bus, cfg.serial_port, cfg.serial_baudrate)
        bridge.start()
        supervisor.watch("hardware", bridge.restart)
        stoppers.append(bridge.stop)

    # ---- P7 cara
    if not args.no_face:
        from device.expression.animation import AudioReactiveAnimator, FaceInterpolator
        from device.expression.renderer import ExpressiveFaceRenderer
        from device.expression.tokens import DesignTokens
        tokens = DesignTokens()
        face = ExpressiveFaceRenderer(bus, FaceInterpolator(tokens), AudioReactiveAnimator(), tokens,
                                      (cfg.screen_width, cfg.screen_height), args.fullscreen or cfg.fullscreen)
        tasks.append(asyncio.create_task(face.run()))
        stoppers.append(face.stop)

    # ---- P8 sincronizacion
    if not args.no_sync:
        tasks.append(asyncio.create_task(_run_sync(bus, outbox, reminders, cfg, cred_path, creds)))

    tasks.append(asyncio.create_task(scheduler.check_due_loop()))
    tasks.append(asyncio.create_task(_supervise(supervisor)))
    stoppers.append(scheduler.stop)

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, orchestrator.shutdown)
        except (NotImplementedError, RuntimeError):
            pass  # Windows

    print(f"{cfg.assistant_name} listo.", end=" ")
    log.info("%s listo. %s", cfg.assistant_name,
             "Escribe una instrucción y pulsa Enter." if args.text else "Di la palabra de activación o pulsa el botón.")
    try:
        await orchestrator.start_pipeline()
    finally:
        for stop in stoppers:
            try:
                stop()
            except Exception:
                pass
        for task in tasks:
            task.cancel()
        db.close()


async def _run_sync(bus: AsyncEventBus, outbox: OutboxQueueRepository, repo: LocalReminderRepository,
                    cfg: DeviceConfig, cred_path: Any, creds: Optional[dict]) -> None:
    from device.sync.client import DeviceSyncClient
    from device.sync.pairing import pair_device, save_credentials
    if creds is None:
        creds = await pair_device(cfg.backend_url, cred_path, cfg.assistant_name)
        if creds is None:
            log.warning("sin emparejar: el asistente funciona solo en modo local")
            return

    def persist(token: str) -> None:
        creds["device_token"] = token  # type: ignore[index]
        save_credentials(cred_path, creds)  # type: ignore[arg-type]

    client = DeviceSyncClient(outbox, repo, bus, creds.get("base_url", cfg.backend_url), creds["device_token"],
                              on_token_refreshed=persist)
    await client.run()


async def _supervise(supervisor: SupervisorWatchdog) -> None:
    while True:
        await asyncio.sleep(2.0)
        supervisor.check_health()


def _start_console(bus: AsyncEventBus) -> None:
    def show(event: Event) -> None:
        print(f"\n  {event.payload.get('text', '')}\n> ", end="", flush=True)

    def state(event: Event) -> None:
        print(f"  [{event.payload.get('new_state')}]", flush=True)

    bus.subscribe(Topics.RESPONSE_TEXT, show)
    bus.subscribe(Topics.STATE_CHANGED, state)

    def reader() -> None:
        print("> ", end="", flush=True)
        for line in sys.stdin:
            text = line.strip()
            if text:
                bus.publish(Topics.TEXT_INPUT, {"text": text, "source": "consola"})

    threading.Thread(target=reader, name="console", daemon=True).start()


def _uuid(value: Any) -> Optional[UUID]:
    try:
        return uuid.UUID(str(value)) if value else None
    except ValueError:
        return None


def main() -> None:
    args = parse_args()
    try:
        asyncio.run(amain(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
