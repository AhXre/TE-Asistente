"""P8 - API REST, WebSocket, sincronizacion y emparejamiento."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from app.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    app = create_app("sqlite:///:memory:", start_push=False)
    with TestClient(app) as c:
        yield c


def register(client, email="ana@example.com"):
    r = client.post("/auth/register", json={"email": email, "password": "secreto123"})
    assert r.status_code == 201
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def pair(client, headers):
    token = "codigo-" + uuid.uuid4().hex[:8]
    client.post("/devices/pairing/start", json={"pairing_token": token, "device_name": "Nova"})
    assert client.get(f"/devices/pairing/{token}").json()["status"] == "waiting"
    assert client.post("/devices/pair", json={"token": token}, headers=headers).json()["paired"]
    data = client.get(f"/devices/pairing/{token}").json()
    return {"Authorization": f"Bearer {data['device_token']}"}, data["device_id"]


def test_auth_flow(client):
    register(client)
    assert client.post("/auth/register", json={"email": "ana@example.com", "password": "secreto123"}).status_code == 409
    assert client.post("/auth/login", json={"email": "ana@example.com", "password": "mal123456"}).status_code == 401
    assert client.post("/auth/login", json={"email": "ana@example.com", "password": "secreto123"}).status_code == 200
    assert client.get("/reminders").status_code == 401


def test_crud_and_isolation_between_users(client):
    h = register(client)
    due = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    created = client.post("/reminders", json={"content": "dentista", "due_at": due}, headers=h).json()
    assert created["version"] == 1 and created["origin"] == "mobile"
    upd = client.put(f"/reminders/{created['id']}", json={"content": "dentista 5pm", "origin": "desktop"}, headers=h).json()
    assert upd["version"] == 2 and upd["content"] == "dentista 5pm"
    other = register(client, "beto@example.com")
    assert client.get("/reminders", headers=other).json() == []
    assert client.delete(f"/reminders/{created['id']}", headers=h).status_code == 204
    assert client.get("/reminders", headers=h).json() == []


def test_sync_push_pull_and_tombstones(client):
    user = register(client)
    dev, _ = pair(client, user)
    rid = str(uuid.uuid4())
    payload = {"id": rid, "content": "gimnasio", "due_at": datetime.now(UTC).isoformat(),
               "status": "pending", "origin": "device", "version": 0}
    res = client.post("/sync/push", json={"changes": [{"outbox_id": 1, "entity": "reminder", "op": "upsert",
                                                        "payload": payload}]}, headers=dev).json()
    assert res["applied"] == [1] and res["reminders"][0]["version"] == 1
    delta = client.get("/sync?since=0", headers=user).json()
    assert [r["id"] for r in delta["reminders"]] == [rid]
    cursor = delta["cursor"]
    client.delete(f"/reminders/{rid}", headers=user)
    # Una edicion vieja del dispositivo NO resucita la lapida
    client.post("/sync/push", json={"changes": [{"outbox_id": 2, "entity": "reminder", "op": "upsert",
                                                 "payload": {**payload, "content": "gimnasio viejo"}}]}, headers=dev)
    after = client.get(f"/sync?since={cursor}", headers=user).json()["reminders"]
    assert after[-1]["deleted_at"] is not None


def test_turns_history_and_export(client):
    user = register(client)
    dev, device_id = pair(client, user)
    turn = {"id": str(uuid.uuid4()), "device_id": device_id, "user_text": "¿qué hora es?", "intent": "consultar_hora",
            "response_text": "Son las 5", "created_at": datetime.now(UTC).isoformat()}
    client.post("/sync/push", json={"changes": [{"outbox_id": 1, "entity": "turn", "op": "create", "payload": turn}]},
                headers=dev)
    assert client.get("/history?q=hora", headers=user).json()[0]["intent"] == "consultar_hora"
    csv_text = client.get("/history/export.csv", headers=user).text
    assert "consultar_hora" in csv_text


def test_websocket_relays_state_and_text_commands(client):
    user = register(client)
    dev, device_id = pair(client, user)
    utoken = user["Authorization"].split()[1]
    dtoken = dev["Authorization"].split()[1]
    with client.websocket_connect(f"/ws?token={utoken}") as app_ws, \
            client.websocket_connect(f"/ws?token={dtoken}") as dev_ws:
        assert app_ws.receive_json()["topic"] == "device.state"          # snapshot inicial
        dev_ws.send_json({"topic": "device.state", "payload": {"state": "ESCUCHA", "reason": "wake_word"}})
        msg = app_ws.receive_json()
        assert msg["topic"] == "device.state" and msg["payload"]["state"] == "ESCUCHA"
        app_ws.send_json({"topic": "text.input", "payload": {"text": "¿qué hora es?", "source": "mobile"}})
        assert dev_ws.receive_json()["payload"]["text"] == "¿qué hora es?"
        # fire_id duplicado: solo se reenvia una vez
        for _ in range(2):
            dev_ws.send_json({"topic": "reminder.fired", "payload": {"fire_id": "abc:1", "content": "x"}})
        dev_ws.send_json({"topic": "device.error", "payload": {"module": "audio", "error": "mic"}})
        assert app_ws.receive_json()["topic"] == "reminder.fired"
        assert app_ws.receive_json()["topic"] == "device.error"
    assert client.get("/devices", headers=user).json()[0]["last_state"] == "ESCUCHA"


async def test_push_scheduler_dedupes_by_fire_id():
    app = create_app("sqlite:///:memory:", start_push=False)
    with TestClient(app) as c:
        h = register(c)
        due = (datetime.now(UTC) - timedelta(seconds=10)).isoformat()
        c.post("/reminders", json={"content": "pastilla", "due_at": due}, headers=h)
    pusher = app.state.pusher
    assert await pusher.tick() == 1
    assert await pusher.tick() == 0


def test_timezone_offsets_are_preserved(client):
    """Regresion: SQLite descartaba la zona y 17:00-06:00 regresaba como 17:00 UTC."""
    h = register(client)
    r = client.post("/reminders", json={"content": "dentista", "due_at": "2026-11-24T17:00:00-06:00"}, headers=h).json()
    assert r["due_at"].startswith("2026-11-24T23:00:00")
    got = client.get("/sync?since=0", headers=h).json()["reminders"][0]
    assert datetime.fromisoformat(got["due_at"]) == datetime.fromisoformat("2026-11-24T17:00:00-06:00")
