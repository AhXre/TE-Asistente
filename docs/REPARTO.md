# Reparto por integrante

El código ya está escrito y probado en conjunto, pero **cada integrante es dueño de su paquete**: debe entenderlo, probarlo con el hardware real, defenderlo en la demo y subirlo en su propio PR. La rúbrica (7.2) revisa el historial de PR por integrante, así que no suban todo en un solo commit.

## Cómo integrarlo en el repositorio

1. El dueño de P1 crea el repo con `main` y `develop`, y sube solo: `README.md`, `pyproject.toml`, `.gitignore`, `.env.example`, `device/__init__.py`, `device/contracts.py`, `device/config.py` y `docs/`.
2. Cada integrante crea `feature/<paquete>-<tarea>` desde `develop`, copia **solo sus archivos** (tabla de abajo), corre sus pruebas y abre un PR que revisa otro integrante.
3. Commits con Conventional Commits: `feat(nlu): normalizador de fechas en español`, `test(storage): outbox en cada escritura`, etc.
4. El orden de merge sigue las dependencias: P1 → P6 → P4 → P5 → P3 → P2 → P7 → P8 → P9 → P10. Al final, P1 sube `device/main.py` (une todo).

Mejor aún: cada quien hace commits a lo largo de varios días mientras prueba y ajusta su parte con el hardware real. Eso es desarrollo continuo de verdad, y es lo que van a preguntar en la demo.

## Paquetes

### Persona 1 · P1 Core + Contratos
- **Archivos:** `device/contracts.py`, `device/core/*`, `device/main.py`, `device/config.py`, `device/tests/test_core.py`, `device/tests/test_pipeline.py`, `docs/CONTRATOS.md`, `docs/diagrama_clases.puml`
- **Probar:** `pytest device/tests/test_core.py device/tests/test_pipeline.py`
- **Pendiente real:** aprobar con el equipo las extensiones de `docs/CONTRATOS.md`; medir en la Mini PC el tiempo total por etapa (los logs ya imprimen `latencias {...} total=...ms`).

### Persona 2 · P2 Hardware ESP32
- **Archivos:** `device/hardware/*` (incluye `firmware/esp32_assistant/esp32_assistant.ino`), `device/tests/test_hardware_audio.py` (parte del puente)
- **Probar:** cargar el `.ino` con Arduino IDE (placa ESP32, core 2.x o 3.x), abrir el monitor serie a 115200 y ver `{"event":"hello"...}`; al presionar el botón debe salir `{"event":"button","type":"short"}`.
- **Pendiente real:** el firmware no se compiló en este entorno. Ajustar pines (`PIN_BUTTON`, `PIN_LED_*`) y `LED_COMMON_ANODE` a su circuito. Si usan un ESP32-S3 con LED WS2812 integrado, hay que cambiar `setRgb()` por la librería Adafruit NeoPixel.

### Persona 3 · P3 Audio y TTS
- **Archivos:** `device/audio/*`, `device/tts/*`
- **Probar:** `python -m sounddevice` para ver dispositivos; `pytest device/tests/test_hardware_audio.py`; luego `python -m device.main --no-esp32 --no-sync` y decir "hey jarvis".
- **Pendiente real:** el audio con micrófono real NO se probó aquí. Calibrar `WAKE_WORD_THRESHOLD`; decidir si entrenan su propia palabra de activación (openWakeWord tiene un notebook de entrenamiento) porque "Nova" no viene preentrenada; probar la cancelación de eco si la bocina está cerca del micrófono.

### Persona 4 · P4 STT + NLU
- **Archivos:** `device/stt/*`, `device/nlu/*`, `device/tests/test_nlu.py`
- **Probar:** `pytest device/tests/test_nlu.py` (no necesita internet).
- **Pendiente real:** el protocolo de WER del criterio 2.1 (5 hablantes, 3 distancias, voz rápida y lenta) es trabajo de ustedes; grabar los audios y medir con `jiwer`. Elegir el proveedor del LLM (`LLM_BASE_URL`): sin él, el NLU funciona solo con reglas locales, que cubren las frases de la rúbrica pero no paráfrasis libres.

### Persona 5 · P5 Diálogo y Skills básicas
- **Archivos:** `device/dialogue/*`, `device/skills/*` (incluye `faq_es.json`)
- **Probar:** `pytest device/tests/test_pipeline.py -k "context or unknown or delete or ambiguous"`
- **Pendiente real:** ampliar `faq_es.json` (hoy tiene 15 preguntas) para la demo sin internet.

### Persona 6 · P6 Persistencia y Recordatorios
- **Archivos:** `device/storage/*`, `device/tests/test_storage_and_face.py` (parte de storage)
- **Probar:** `pytest device/tests/test_storage_and_face.py -k "not face and not render and not expressions and not interpolation and not mouth"`
- **Regla del manual ya garantizada:** toda escritura deja registro en la outbox dentro de la misma transacción (`test_every_write_leaves_outbox_record`).

### Persona 7 · P7 Cara
- **Archivos:** `device/expression/*`, `shared/design-tokens/tokens.json`, `tools/render_face_gallery.py`, `docs/img/`
- **Probar:** `python tools/render_face_gallery.py` genera las 7 expresiones en `docs/img/` (evidencia del criterio 4.1).
- **Pendiente real:** medir los fps reales en la pantalla de la Mini PC; ajustar tamaños si la pantalla no es de 800x480.

### Persona 8 · P8 Backend + Sync
- **Archivos:** `backend/*`, `device/sync/*`, `deploy/docker-compose.yml`, `device/tests/test_sync.py`
- **Probar:** `pytest backend/tests device/tests/test_sync.py`; luego `cd deploy && docker compose --env-file ../.env up -d --build` y abrir `http://localhost:8000/docs`.
- **Pendiente real:** desplegar en un servidor accesible desde la Mini PC y los teléfonos (o en la misma red local); configurar Firebase si quieren push real.

### Persona 9 · P9 App móvil + paquete compartido
- **Archivos:** `apps/assistant_app/lib/shared/*`, `apps/assistant_app/lib/mobile/*`, `lib/main.dart`, `pubspec.yaml`
- **Pendiente real:** **la app no se compiló en este entorno** (no había SDK de Flutter). Seguir `apps/assistant_app/README.md`: `flutter create`, permisos de cámara e internet, `flutter analyze` y corregir lo que marque.

### Persona 10 · P10 App de escritorio
- **Archivos:** `apps/assistant_app/lib/desktop/*`
- **Pendiente real:** igual que P9: compilar con `flutter run -d windows` o `-d linux` y probar calendario, exportación y diagnóstico contra el backend.
