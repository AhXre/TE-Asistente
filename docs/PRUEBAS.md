# Pruebas

## Automáticas (corren en CI)

```bash
pip install -r requirements-dev.txt
SDL_VIDEODRIVER=dummy pytest -q        # 91 pruebas: núcleo, NLU, diálogo, SQLite, cara, backend y sincronización
ruff check device backend tools
MYPYPATH=backend mypy device backend/app --explicit-package-bases
```

| Archivo | Qué demuestra | Criterios |
|---|---|---|
| `device/tests/test_core.py` | Bus tolerante a fallos, 7 estados, transiciones inválidas rechazadas, ERROR → ESPERA, watchdog | 1.2, 6.2, 6.3 |
| `device/tests/test_nlu.py` | 12 expresiones de fecha, 21 frases → intención, contexto, recurrencia | 2.2, 3.1 |
| `device/tests/test_pipeline.py` | Ciclo completo voz → acción → respuesta con módulos reales; diálogo de la sección 3.4; confirmación de borrado; ambigüedad; STT dudoso; fallo de habilidad sin cambios parciales; notificación y posponer | 2.3, 3.2, 3.4, 6.1 |
| `device/tests/test_storage_and_face.py` | Outbox en cada escritura, lápidas, recurrencia, fire_id único, 7 expresiones distintas | 3.2, 4.1 |
| `device/tests/test_sync.py` | Dispositivo ↔ nube: cambio local sube, cambio remoto baja, borrado remoto, modo sin conexión | 5.4 |
| `backend/tests/test_api.py` | Auth, CRUD, aislamiento entre usuarios, lápidas, historial CSV, WebSocket, dedupe de push | 5.2, 5.3, 5.4 |

## Manuales (las tienen que hacer ustedes con el hardware)

### WER del reconocimiento de voz (criterio 2.1)
1. Grabar 20 frases del guion (las de `test_classifier_intents` sirven) con 5 personas distintas, a 30 cm, 1 m y 2 m, voz normal y rápida.
2. Transcribir cada audio con `STTManager` y comparar con la frase real usando `jiwer.wer`.
3. Reportar el WER por hablante y distancia en una tabla.

### Sesión de robustez de 30 minutos (criterio 6.2)
Guion de 50 interacciones: 30 válidas (hora, fecha, CRUD de recordatorios, preguntas), 10 inválidas o ambiguas, 5 cancelaciones y 5 sin hablar después de la palabra de activación. A los 10 minutos desconectar el Wi-Fi 2 minutos; a los 20, desconectar el micrófono 30 segundos. Registrar de `data/logs/assistant.log` los errores, las latencias (`latencias {...} total=...ms`) y la memoria (`ps -o rss -p <pid>`).

### Galería de expresiones (criterio 4.1)
`python tools/render_face_gallery.py` → `docs/img/cara_*.png`.
