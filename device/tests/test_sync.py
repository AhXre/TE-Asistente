"""P8 - DeviceSyncClient contra el backend real (en memoria, sin red).

Evidencia del criterio 5.4: un cambio en una plataforma llega a las otras.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from device.contracts import ReminderDTO, Topics, TurnDTO
from device.sync.client import DeviceSyncClient

app_main = pytest.importorskip("app.main")
TZ = ZoneInfo("America/Mexico_City")


@pytest.fixture
def cloud():
    app = app_main.create_app("sqlite:///:memory:", start_push=False)
    with TestClient(app) as c:
        user = c.post("/auth/register", json={"email": "u@example.com", "password": "secreto123"}).json()
        code = "pair-" + uuid.uuid4().hex[:6]
        c.post("/devices/pairing/start", json={"pairing_token": code})
        c.post("/devices/pair", json={"token": code}, headers={"Authorization": f"Bearer {user['access_token']}"})
        dev = c.get(f"/devices/pairing/{code}").json()
        yield app, c, {"Authorization": f"Bearer {user['access_token']}"}, dev["device_token"]


def make_client(app, token, outbox, repo, bus) -> DeviceSyncClient:
    return DeviceSyncClient(outbox, repo, bus, "http://cloud", token, transport=httpx.ASGITransport(app=app))


async def test_device_change_reaches_cloud_and_cloud_change_reaches_device(cloud, repo, outbox, bus):
    app, http, user_h, dev_token = cloud
    sync = make_client(app, dev_token, outbox, repo, bus)

    local = repo.save(ReminderDTO.new("llamar al dentista", datetime.now(TZ) + timedelta(days=1)))
    assert await sync.flush_outbox_to_cloud() == 1
    assert outbox.pending_count() == 0
    in_cloud = http.get("/reminders", headers=user_h).json()
    assert in_cloud[0]["id"] == str(local.id) and in_cloud[0]["origin"] == "device"
    assert repo.get(local.id).version == 1                            # version asignada por el servidor

    # La app de escritorio lo mueve; el dispositivo lo recibe sin generar eco en la outbox
    new_due = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    http.put(f"/reminders/{local.id}", json={"due_at": new_due, "origin": "desktop"}, headers=user_h)
    assert await sync.pull_delta_from_cloud() >= 1
    assert repo.get(local.id).due_at.date() == datetime.fromisoformat(new_due).astimezone(TZ).date()
    assert outbox.pending_count() == 0

    # Borrado en el movil -> lapida en el dispositivo
    http.delete(f"/reminders/{local.id}", headers=user_h)
    await sync.pull_delta_from_cloud()
    assert repo.find_by_query("") == []


async def test_offline_changes_queue_and_flush_later(cloud, repo, outbox, bus):
    app, http, user_h, dev_token = cloud
    offline = DeviceSyncClient(outbox, repo, bus, "http://127.0.0.1:9", dev_token)   # puerto cerrado
    repo.save(ReminderDTO.new("sin internet", datetime.now(TZ) + timedelta(hours=3)))
    with pytest.raises(httpx.HTTPError):
        await offline.flush_outbox_to_cloud()
    assert outbox.pending_count() == 1                                 # nada se pierde
    online = make_client(app, dev_token, outbox, repo, bus)
    await online.flush_outbox_to_cloud()
    assert http.get("/reminders", headers=user_h).json()[0]["content"] == "sin internet"


async def test_turns_are_uploaded_as_history(cloud, repo, outbox, bus):
    app, http, user_h, dev_token = cloud
    sync = make_client(app, dev_token, outbox, repo, bus)
    turn = TurnDTO(id=uuid.uuid4(), user_id=None, device_id=None, user_text="hola", intent="ayuda",
                   response_text="Puedo ayudarte")
    bus.publish(Topics.TURN_COMPLETED, turn.to_dict())
    await sync.flush_outbox_to_cloud()
    assert http.get("/history", headers=user_h).json()[0]["user_text"] == "hola"


async def test_local_pending_change_wins_over_remote(cloud, repo, outbox, bus):
    app, http, user_h, dev_token = cloud
    sync = make_client(app, dev_token, outbox, repo, bus)
    r = repo.save(ReminderDTO.new("original", datetime.now(TZ) + timedelta(days=1)))
    await sync.flush_outbox_to_cloud()
    http.put(f"/reminders/{r.id}", json={"content": "cambio remoto", "origin": "mobile"}, headers=user_h)
    r = repo.get(r.id)
    r.content = "cambio local sin subir"
    repo.update(r)
    await sync.pull_delta_from_cloud()
    assert repo.get(r.id).content == "cambio local sin subir"
    await sync.flush_outbox_to_cloud()
    assert http.get("/reminders", headers=user_h).json()[0]["content"] == "cambio local sin subir"
