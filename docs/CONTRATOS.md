# Contratos del sistema

Este archivo es la referencia de cómo se comunican los paquetes. Si tu código respeta esto, se conecta con el de los demás sin cambios.

## 1. Bus de eventos

Todos los topics están como constantes en `device/contracts.py` (`Topics`). Úsalas siempre en lugar de escribir el texto.

### Topics oficiales (Manual de Desarrollo, sección 3)

| Topic | Publica | Escucha | Payload |
|---|---|---|---|
| `wake.detected` | P3 AudioInputManager | P1 Orquestador | `{"source": "mic", "confidence": 0.95}` |
| `button.pressed` | P2 SerialHardwareBridge, apps | P1 Orquestador | `{"type": "short" \| "long"}` |
| `state.changed` | P1 StateMachine (único) | P7 cara, P2 LED, P3 audio, P8 sync | `{"new_state", "previous_state", "reason"}` |
| `audio.captured` | P3 AudioInputManager | P1 Orquestador | `{"duration_ms", "pcm_data": bytes, "sample_rate"}` (vacío = silencio) |
| `tts.amplitude` | P3 PiperTTSAdapter | P7 cara (boca) | `{"level": 0.0-1.0}` |
| `reminder.due` | P6 LocalReminderScheduler | P1 Orquestador, P8 sync | `{"reminder_id", "content", "fire_id", "late_minutes"}` |

### Topics agregados (extensiones necesarias)

| Topic | Publica | Escucha | Para qué |
|---|---|---|---|
| `mic.amplitude` | P3 | P7 | La onda de ESCUCHA sigue el volumen real del micrófono (criterio 4.2). |
| `intent.resolved` | P1 | P7, logs | Icono de EJECUCIÓN y trazas de NLU. |
| `response.text` | P1 | P7, consola | Subtítulo en pantalla durante RESPUESTA. |
| `text.input` | Apps (vía WS), consola | P1 | Chat de texto desde móvil y escritorio. |
| `turn.completed` | P1 | P8 | Historial de conversación (TurnDTO). |
| `system.heartbeat` | Módulos de larga duración | P1 Supervisor | `{"module": "audio"}` cada 1-3 s. |
| `error.module` | Cualquiera, el bus | P1 Supervisor y Orquestador | `{"module", "error", "critical"?}`. Con `critical: true` el asistente pasa a ERROR. |
| `sync.status` | P8 | logs | `{"online": bool, "pending": int}` |

## 2. Extensiones al diagrama de clases v1.0

El manual dice "no agregues métodos públicos". Las siguientes extensiones fueron **necesarias** para que el sistema funcione; cada una tiene una razón concreta. Están marcadas con `<<ext>>` en `docs/diagrama_clases.puml`. El equipo debe aprobarlas y usar ese archivo como el nuevo contrato.

| Clase | Extensión | Por qué no se podía evitar |
|---|---|---|
| `LocalReminderRepository` | parámetro `track=True` en `save/update/soft_delete` | Cuando el SyncClient aplica cambios que vienen de la nube, NO deben volver a la outbox; si no, cada cambio rebota entre dispositivo y servidor para siempre. Solo `DeviceSyncClient` usa `track=False`. |
| `LocalReminderRepository` | `get(id)` | Atajo de `find_by_query("@id:...")`. |
| `LocalReminderRepository.find_by_query` | mini-lenguaje `@id:`, `@due`, `@hora:HH:MM`, `YYYY-MM-DD`, rango `a..b` | El scheduler necesita "los vencidos" y el diálogo "el de las 5" sin agregar más métodos. |
| `OutboxQueueRepository` | `get_cursor()`, `pending_count()`, `bump_attempts()` | `mark_synced` guarda el cursor, pero nadie podía leerlo. |
| `SQLiteDatabase` | `transaction()` | El recordatorio y su registro de outbox se escriben juntos o ninguno (regla del manual para P6). |
| `AsyncEventBus` | `bind_loop(loop)` | Los hilos de audio y serial publican desde fuera del event loop; sin esto, los handlers async no corren. |
| `SupervisorWatchdog` | `watch(name, restart)` | `restart_module` necesita saber cómo reiniciar cada módulo. |
| `LocalReminderScheduler` | `fire_due()` | Una pasada de revisión, separada del bucle infinito para poder probarla. |
| `AssistantOrchestrator.__init__` | recibe stt, nlu, dialogue, router, tts y contexto | Inyección de dependencias: el orquestador conecta el pipeline pero no crea los módulos de otros. |
| `LLMClient` (nuevo, P4) | cliente OpenAI-compatible | Lo comparten `StructuredLLMParser` (P4) y `QASkill` (P5) para no tener dos clientes distintos. |

También hay métodos de ciclo de vida que no están en el diagrama porque no son lógica de negocio: `start()`, `stop()`, `restart()` y `run()` en los módulos que corren en hilo o tarea propia (audio, ESP32, cara, scheduler, sync), `warm_cache()` del TTS, y `draw()`/`force_state()` del renderer (los usa `tools/render_face_gallery.py`).

Además se cambió una decisión de diseño: **la confirmación de borrado la pide `ReminderSkill`, no `DialogueManager`.** Si la pedía el diálogo, con dos recordatorios parecidos preguntaba "¿Borro ese recordatorio?" sin saber cuál era. Ahora primero se resuelve la ambigüedad ("Tienes dos: X y Y. ¿Cuál borro?") y luego se confirma con el nombre real.

## 3. Slots que produce el NLU

| Llave | Ejemplo | Notas |
|---|---|---|
| `contenido` | `"llamar al dentista"` | Sin la fecha. |
| `fecha_hora` | `"2026-11-24T17:00:00-06:00"` | ISO con zona. Solo si se conoce la hora. |
| `fecha` | `"2026-11-24"` | Se dijo el día pero no la hora → `faltantes=["hora"]`. |
| `hora` | `"08:00"` | Se dijo la hora sin día ("cámbialo a las 8"). |
| `recurrencia` | `"diaria"`, `"semanal"`, `"mensual"` o RRULE | |
| `referencia` | `"gimnasio"`, `"@ultimo"`, `"@id:<uuid>"`, `"@hora:17:00"` | `@ultimo` lo resuelve el diálogo con el contexto. |
| `minutos` | `10` | Para posponer. |
| `dia` | `"2026-11-24"` | Para consultar_fecha. |
| `pregunta` | texto | Para pregunta_general. |

## 4. API REST y WebSocket (P8)

Documentación interactiva generada por FastAPI en `http://<servidor>:8000/docs`.

- `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`
- `GET|POST /reminders`, `PUT|DELETE /reminders/{id}`
- `GET /sync?since=<cursor>` → `{"cursor", "reminders": [...], "settings"}`
- `POST /sync/push` → `{"changes": [{"outbox_id", "entity": "reminder"|"turn", "op", "payload"}]}`
- `GET /history?q=`, `GET /history/export.csv`
- `GET|PUT /settings`
- `GET /devices`, `POST /devices/pairing/start`, `GET /devices/pairing/{token}`, `POST /devices/pair`, `POST /devices/state`
- `POST /push/register`
- `WS /ws?token=<JWT>`: mensajes `{"topic", "payload"}` (ver `backend/app/realtime.py`).

Reglas de sincronización: el servidor es la fuente de verdad, cada escritura aceptada sube `version` y recibe un `seq` global (el cursor). Gana la última versión aceptada. Los borrados son lápidas (`deleted_at`) y una edición vieja nunca las resucita. `fire_id = "<id>:<due_at UTC>"` evita avisar dos veces el mismo disparo.
