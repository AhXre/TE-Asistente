#!/usr/bin/env bash
# Prueba rapida del asistente en Linux (sin microfono, sin ESP32, sin nube).
# Uso:  bash iniciar_linux.sh            # con la ventana de la cara
#       bash iniciar_linux.sh --no-face  # solo consola (por ejemplo por SSH)
set -euo pipefail
cd "$(dirname "$0")"

if ! python3.11 -c 'import sys; sys.exit(0 if (3, 11) <= sys.version_info[:2] < (3, 14) else 1)'; then
  echo "Se necesita Python 3.11, 3.12 o 3.13. Tienes: $(python3 --version)"
  exit 1
fi

if [ ! -d .venv ]; then
  echo "==> Creando entorno virtual (.venv)"
  python3.11 -m venv .venv || { echo "Falta python3-venv: sudo apt install python3-venv"; exit 1; }
  .venv/bin/pip install --upgrade pip -q
  echo "==> Instalando dependencias (tarda 1-3 minutos la primera vez)"
  .venv/bin/pip install -r requirements-dev.txt -q
fi

FACE_FLAG=""
if [ -z "${DISPLAY:-}" ] && [ -z "${WAYLAND_DISPLAY:-}" ]; then
  FACE_FLAG="--no-face"
  echo "(sin escritorio grafico: se omite la ventana de la cara)"
fi

echo "==> Arrancando. Escribe instrucciones y pulsa Enter. Ctrl+C para salir."
exec .venv/bin/python -m device.main --text --no-esp32 --no-sync $FACE_FLAG "$@"
