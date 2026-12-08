"""Autenticacion: JWT por usuario y por dispositivo.

Token de usuario   : {"sub": user_id, "kind": "user"}
Token de dispositivo: {"sub": user_id, "kind": "device", "device_id": ...}
"""

from __future__ import annotations

import hashlib
import hmac
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Optional

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings

_bearer = HTTPBearer(auto_error=False)


@dataclass
class Principal:
    user_id: str
    kind: str                  # "user" | "device"
    device_id: Optional[str] = None


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return f"pbkdf2${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_hex, digest_hex = stored.split("$")
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), 200_000)
    return hmac.compare_digest(digest.hex(), digest_hex)


def create_token(user_id: str, kind: str = "user", device_id: Optional[str] = None) -> str:
    payload = {"sub": user_id, "kind": kind, "exp": datetime.now(UTC) + timedelta(hours=settings.jwt_hours)}
    if device_id:
        payload["device_id"] = device_id
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_token(token: str) -> Principal:
    try:
        data = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "token expirado") from exc
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "token invalido") from exc
    return Principal(user_id=data["sub"], kind=data.get("kind", "user"), device_id=data.get("device_id"))


def current_principal(cred: Optional[HTTPAuthorizationCredentials] = Depends(_bearer)) -> Principal:
    if cred is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "falta el token")
    return decode_token(cred.credentials)


def current_device(p: Principal = Depends(current_principal)) -> Principal:
    if p.kind != "device" or not p.device_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "solo dispositivos")
    return p
