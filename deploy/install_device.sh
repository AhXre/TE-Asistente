#!/usr/bin/env bash
# Instala el asistente en la Mini PC / Raspberry Pi (Debian, Ubuntu o Raspberry Pi OS).
# Uso:  bash deploy/install_device.sh
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$DIR"

echo "==> Paquetes del sistema"
sudo apt-get update
sudo apt-get install -y python3-venv python3-dev portaudio19-dev libsdl2-dev espeak-ng wget unzip

echo "==> Entorno de Python"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements-device.txt

mkdir -p models data
ARCH="$(uname -m)"
if [ ! -x models/piper/piper ]; then
  echo "==> Piper TTS ($ARCH)"
  case "$ARCH" in
    x86_64)  PIPER_PKG=piper_linux_x86_64.tar.gz ;;
    aarch64) PIPER_PKG=piper_linux_aarch64.tar.gz ;;
    *) echo "Arquitectura $ARCH no soportada por Piper"; exit 1 ;;
  esac
  wget -q "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/$PIPER_PKG" -O /tmp/piper.tgz
  tar -xzf /tmp/piper.tgz -C models
fi
if [ ! -f models/es_MX-claude-high.onnx ]; then
  echo "==> Voz en espanol de Mexico"
  BASE=https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/es/es_MX/claude/high
  wget -q "$BASE/es_MX-claude-high.onnx" -O models/es_MX-claude-high.onnx
  wget -q "$BASE/es_MX-claude-high.onnx.json" -O models/es_MX-claude-high.onnx.json
fi
if [ ! -d models/vosk-model-small-es-0.42 ]; then
  echo "==> Modelo Vosk (respaldo sin internet)"
  wget -q https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip -O /tmp/vosk.zip
  unzip -q /tmp/vosk.zip -d models
fi
echo "==> Modelos de openWakeWord"
.venv/bin/python -c "import openwakeword.utils as u; u.download_models(['hey_jarvis'])" || true

[ -f .env ] || cp .env.example .env
grep -q '^PIPER_BIN=' .env || echo "PIPER_BIN=$DIR/models/piper/piper" >> .env

echo "==> Servicio systemd"
sed -e "s|__DIR__|$DIR|g" -e "s|__USER__|$USER|g" deploy/asistente.service | sudo tee /etc/systemd/system/asistente.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable asistente.service
echo
echo "Listo. Edita .env (BACKEND_URL, LLM_*) y arranca con: sudo systemctl start asistente"
echo "Logs: journalctl -u asistente -f   |   data/logs/assistant.log"
