"""P8 - Emparejamiento del dispositivo por codigo QR.

1. El dispositivo genera un codigo aleatorio y lo registra (POST /devices/pairing/start).
2. Muestra el QR en la terminal y lo guarda en data/pairing_qr.png.
3. El usuario lo escanea con la app movil (POST /devices/pair con su sesion).
4. El dispositivo consulta GET /devices/pairing/{codigo} hasta recibir su token.
El token se guarda en data/device.json y no se vuelve a pedir.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
from pathlib import Path
from typing import Optional

import httpx

log = logging.getLogger("sync.pairing")


def load_credentials(path: Path) -> Optional[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if data.get("device_token") else None
    except (OSError, json.JSONDecodeError):
        return None


def save_credentials(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def show_qr(code: str, png_path: Path) -> None:
    payload = json.dumps({"type": "assistant-pairing", "token": code})
    try:
        import qrcode  # type: ignore
        qr = qrcode.QRCode(border=1)
        qr.add_data(payload)
        qr.make(fit=True)
        qr.print_ascii(invert=True)
        qr.make_image().save(str(png_path))
    except Exception:
        log.info("instala 'qrcode[pil]' para ver el QR; codigo manual: %s", code)
    print(f"\nCodigo de emparejamiento: {code}\nEscanéalo desde la app móvil (Ajustes > Emparejar dispositivo).\n")


async def pair_device(base_url: str, cred_path: Path, device_name: str = "Asistente",
                      timeout_min: int = 30) -> Optional[dict]:
    existing = load_credentials(cred_path)
    if existing:
        return existing
    code = secrets.token_urlsafe(9)
    async with httpx.AsyncClient(base_url=base_url, timeout=8.0) as client:
        try:
            await client.post("/devices/pairing/start", json={"pairing_token": code, "device_name": device_name})
        except Exception as exc:
            log.warning("sin conexion con el backend, el asistente funcionara solo local: %s", exc)
            return None
        show_qr(code, cred_path.parent / "pairing_qr.png")
        for _ in range(timeout_min * 20):
            await asyncio.sleep(3)
            try:
                resp = await client.get(f"/devices/pairing/{code}")
                data = resp.json()
            except Exception:
                continue
            if data.get("status") == "paired":
                creds = {"device_token": data["device_token"], "device_id": data["device_id"],
                         "user_id": data["user_id"], "base_url": base_url}
                save_credentials(cred_path, creds)
                log.info("dispositivo emparejado")
                return creds
    return None
