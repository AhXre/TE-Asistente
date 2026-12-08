# Asistente Tecnológico Inteligente

Asistente de voz en un dispositivo físico (Mini PC o Raspberry Pi + ESP32) con cara expresiva, que comparte recordatorios, historial y estado con una app móvil y una de escritorio.

Implementa el documento *Arquitectura concepto v0.1*, el diagrama de clases del equipo y el *Manual de Desarrollo Asistido por IA*: arquitectura hexagonal, bus de eventos, una sola máquina de estados y funcionamiento offline primero.

```mermaid
flowchart LR
  subgraph Dispositivo
    A[P3 Audio + wake word] -->|audio.captured| O[P1 Orquestador]
    E[P2 ESP32] -->|button.pressed| O
    O --> S[P4 STT] --> N[P4 NLU] --> D[P5 Diálogo] --> R[P5/P6 Skills]
    R --> DB[(P6 SQLite + outbox)]
    O --> T[P3 TTS]
    SM[P1 Máquina de estados] -->|state.changed| F[P7 Cara]
    SM -->|state.changed| E
    DB --> SC[P6 Scheduler] -->|reminder.due| O
    DB <--> SY[P8 SyncClient]
  end
  SY <-->|REST + WSS| API[P8 FastAPI + PostgreSQL]
  API <--> M[P9 App móvil]
  API <--> W[P10 App escritorio]
```

## Estado del proyecto

| Parte | Estado |
|---|---|
| Núcleo del dispositivo (P1-P7) en Python | Completo. 91 pruebas automáticas pasan; ruff y mypy sin errores. Probado en modo texto de punta a punta. |
| Backend (P8) | Completo y probado (REST, WebSocket, sincronización, push con deduplicación). |
| Firmware ESP32 (P2) | Escrito, **no compilado** aquí. Cargar con Arduino IDE. |
| Apps Flutter (P9, P10) | Escritas, **no compiladas** aquí (no había SDK de Flutter). Seguir `apps/assistant_app/README.md`. |
| Audio real (micrófono, wake word, Whisper, Piper) | Código listo; **falta probarlo con el hardware**. Las pruebas usan audio sintético. |

## Inicio rápido

### Probar sin hardware en Linux (un comando)

```bash
tar -xzf asistente.tar.gz && cd asistente
bash iniciar_linux.sh
```

Crea el entorno virtual, instala dependencias y arranca en modo texto. Requiere Python 3.11-3.13 y `python3-venv`.

### Probar sin hardware (manual, cualquier sistema)

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python -m device.main --text --no-esp32 --no-sync
```

Escribe por ejemplo: `recuérdame ir al gimnasio mañana`, luego `a las 7`, luego `mejor cámbialo a las 8`, `¿qué tengo mañana?`, `borra el del gimnasio`, `sí`. Sin `--no-face` se abre la ventana con la cara.

### Pruebas

```bash
SDL_VIDEODRIVER=dummy pytest -q
```

### Backend

```bash
cp .env.example .env
cd deploy && docker compose --env-file ../.env up -d --build
# Documentación OpenAPI: http://localhost:8000/docs
```

Para desarrollo sin Docker: `cd backend && uvicorn app.main:app --reload` (usa SQLite).

### Dispositivo completo

```bash
bash deploy/install_device.sh      # Debian/Ubuntu/Raspberry Pi OS: dependencias, Piper, Vosk, servicio systemd
sudo systemctl start asistente
```

La primera vez muestra un QR en la terminal; escanéalo desde la app móvil para emparejar.

## Estructura

```
device/            Núcleo del asistente (Python 3.11+)
  contracts.py     P0  DTOs y topics del bus
  core/            P1  bus, máquina de estados, supervisor, orquestador
  hardware/        P2  puente serie + firmware ESP32
  audio/ tts/      P3  captura, wake word, VAD, AGC, Piper
  stt/ nlu/        P4  Whisper + Vosk, clasificador, LLM, fechas en español
  dialogue/ skills/P5  contexto, aclaraciones, hora/fecha, preguntas, ayuda
  storage/         P6  SQLite, outbox, scheduler, ReminderSkill
  expression/      P7  cara a 30 fps
  sync/            P8  cliente de sincronización y emparejamiento QR
  main.py              raíz de composición (único lugar que conoce a todos)
backend/           P8  FastAPI + PostgreSQL + WebSocket + FCM
apps/assistant_app P9/P10 Flutter móvil y escritorio
shared/            Design tokens y JSON Schema de eventos e intenciones
deploy/            docker-compose, systemd, instalador del dispositivo
docs/              Contratos, reparto por integrante, pruebas, diagrama PlantUML, galería de la cara
tools/             Galería de expresiones, sincronización de tokens
```

## Documentos

- `docs/REPARTO.md`: qué archivos le tocan a cada integrante, cómo probarlos y qué falta hacer con el hardware.
- `docs/CONTRATOS.md`: topics del bus, slots del NLU, API y **extensiones al diagrama de clases que el equipo debe aprobar**.
- `docs/PRUEBAS.md`: pruebas automáticas y protocolos manuales (WER, sesión de 30 minutos).
- `docs/diagrama_clases.puml`: diagrama de clases actualizado al código.

## Decisiones abiertas que siguen siendo del equipo

- **Proveedor del LLM** (`LLM_BASE_URL`). Sin LLM, el NLU usa solo reglas locales: cubren las frases de la rúbrica pero no paráfrasis libres, y las preguntas generales salen de un FAQ local pequeño.
- **Palabra de activación.** Por defecto se usa "hey jarvis" (preentrenada). "Nova" requiere entrenar un modelo con openWakeWord.
- **Dónde corre el backend** durante la demo (red local o nube).
