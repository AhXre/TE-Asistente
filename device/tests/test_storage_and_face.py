"""P6 (SQLite, outbox, scheduler) y P7 (cara) por separado."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from device.contracts import AssistantState as S
from device.contracts import ReminderDTO, Topics
from device.expression.animation import AudioReactiveAnimator, FaceInterpolator
from device.expression.tokens import DesignTokens
from device.storage.scheduler import LocalReminderScheduler, next_occurrence

TZ = ZoneInfo("America/Mexico_City")


def test_every_write_leaves_outbox_record(repo, outbox):
    r = repo.save(ReminderDTO.new("comprar pan", datetime.now(TZ) + timedelta(hours=1)))
    r.content = "comprar pan dulce"
    repo.update(r)
    repo.soft_delete(r.id)
    ops = [row["payload"]["content"] for row in outbox.get_pending_batch()]
    assert len(ops) == 3 and outbox.pending_count() == 3


def test_sync_writes_do_not_echo_to_outbox(repo, outbox):
    repo.save(ReminderDTO.new("desde la nube", datetime.now(TZ)), track=False)
    assert outbox.pending_count() == 0


def test_soft_deleted_is_hidden_but_kept(repo, db):
    r = repo.save(ReminderDTO.new("x algo", datetime.now(TZ) + timedelta(hours=1)))
    repo.soft_delete(r.id)
    assert repo.find_by_query("") == []
    assert db.execute("SELECT deleted_at FROM reminders")[0]["deleted_at"] is not None


def test_query_dsl(repo):
    base = datetime.now(TZ).replace(hour=17, minute=0, second=0, microsecond=0) + timedelta(days=1)
    a = repo.save(ReminderDTO.new("Llamar al dentista", base))
    repo.save(ReminderDTO.new("gimnasio", base + timedelta(days=2)))
    assert repo.find_by_query("dentista")[0].id == a.id
    assert repo.find_by_query("DÉNTISTA")[0].id == a.id                # sin acentos ni mayusculas
    assert [r.id for r in repo.find_by_query(base.date().isoformat())] == [a.id]
    assert [r.id for r in repo.find_by_query("@hora:17:00")] != []
    assert repo.find_by_query(f"@id:{a.id}")[0].content == "Llamar al dentista"


def test_outbox_mark_synced_and_cursor(repo, outbox):
    repo.save(ReminderDTO.new("a", datetime.now(TZ)))
    ids = [row["id"] for row in outbox.get_pending_batch()]
    outbox.mark_synced(ids, 42)
    assert outbox.pending_count() == 0 and outbox.get_cursor() == 42
    outbox.mark_synced([], 10)               # el cursor nunca retrocede
    assert outbox.get_cursor() == 42


def test_scheduler_fires_once_with_fire_id(bus, recorder, repo):
    repo.save(ReminderDTO.new("sacar la basura", datetime.now(TZ) - timedelta(seconds=1)))
    sched = LocalReminderScheduler(repo, bus)
    assert sched.fire_due() == 1
    assert sched.fire_due() == 0                   # no se dispara dos veces
    due = [e for e in recorder.events if e.topic == Topics.REMINDER_DUE][0]
    assert due.payload["content"] == "sacar la basura" and ":" in due.payload["fire_id"]


def test_recurring_reminder_moves_forward(bus, repo):
    r = repo.save(ReminderDTO.new("tomar agua", datetime.now(TZ) - timedelta(minutes=1), recurrence="diaria"))
    LocalReminderScheduler(repo, bus).fire_due()
    updated = repo.get(r.id)
    assert updated.status == "pending" and updated.due_at > datetime.now(TZ) + timedelta(hours=23)


@pytest.mark.parametrize("rule, days", [("diaria", 1), ("semanal", 7)])
def test_next_occurrence(rule, days):
    due = datetime(2026, 1, 1, 9, tzinfo=TZ)
    r = ReminderDTO.new("x", due, recurrence=rule)
    assert next_occurrence(r, due) == due + timedelta(days=days)


def test_snooze(bus, repo):
    r = repo.save(ReminderDTO.new("estirar", datetime.now(TZ)))
    LocalReminderScheduler(repo, bus).snooze_reminder(r.id, 15)
    got = repo.get(r.id)
    assert got.status == "snoozed" and got.due_at > datetime.now(TZ) + timedelta(minutes=14)


# ---------------------------------------------------------------- P7 cara
def test_seven_expressions_are_distinct():
    tokens = DesignTokens()
    poses = [tuple(sorted(tokens.eye_shapes[s.value].items())) for s in S]
    colors = [tokens.state_colors[s.value] for s in S]
    assert len(set(poses)) == 7 and len(set(colors)) == 7


def test_interpolation_endpoints_and_midpoint():
    interp = FaceInterpolator(DesignTokens())
    start = interp.interpolate_pose(S.ESPERA, S.ESCUCHA, 0.0)
    end = interp.interpolate_pose(S.ESPERA, S.ESCUCHA, 1.0)
    mid = interp.interpolate_pose(S.ESPERA, S.ESCUCHA, 0.5)
    assert start["eye_open"] == pytest.approx(0.40) and end["eye_open"] == pytest.approx(1.0)
    assert 0.4 < mid["eye_open"] < 1.0


def test_mouth_follows_tts_amplitude():
    anim = AudioReactiveAnimator()
    opened = [anim.compute_mouth_openness(0.8) for _ in range(5)][-1]
    closed = [anim.compute_mouth_openness(0.0) for _ in range(20)][-1]
    assert opened > 0.6 and closed < 0.05


def test_long_subtitle_starts_at_the_beginning(bus):
    from device.expression.renderer import ExpressiveFaceRenderer

    tokens = DesignTokens()
    renderer = ExpressiveFaceRenderer(bus, FaceInterpolator(tokens), AudioReactiveAnimator(), tokens, headless=True)
    renderer.force_state(S.RESPUESTA)
    renderer._subtitle = " ".join(f"palabra{i}" for i in range(120))
    renderer._subtitle_t0 = 0.0

    class FakeImage:
        def __init__(self, text: str, width: int) -> None:
            self.text = text
            self._width = width

        def get_width(self) -> int:
            return self._width

    class FakeFont:
        def __init__(self, size: int) -> None:
            self.char_w = max(1, size // 2)

        def size(self, text: str) -> tuple[int, int]:
            return len(text) * self.char_w, 20

        def get_height(self) -> int:
            return 20

        def render(self, text: str, antialias: bool, color: tuple) -> FakeImage:
            return FakeImage(text, len(text) * self.char_w)

    class FakeSurface:
        def __init__(self) -> None:
            self.texts: list[str] = []

        def blit(self, image: FakeImage, pos: tuple) -> None:
            self.texts.append(image.text)

    renderer._font = lambda size: FakeFont(size)  # type: ignore[method-assign]
    surface = FakeSurface()
    renderer._draw_subtitle(surface, 800, 480, now=0.0)  # type: ignore[arg-type]

    assert surface.texts and surface.texts[0].startswith("palabra0")


def test_renderer_draws_every_state_headless(bus):
    pygame = pytest.importorskip("pygame")
    from device.expression.renderer import ExpressiveFaceRenderer
    tokens = DesignTokens()
    renderer = ExpressiveFaceRenderer(bus, FaceInterpolator(tokens), AudioReactiveAnimator(), tokens, headless=True)
    renderer._ensure_pygame()
    surface = pygame.Surface((800, 480))
    import time
    for state in S:
        bus.publish(Topics.STATE_CHANGED, {"new_state": state.value, "reason": "test"})
        renderer.draw(surface, time.monotonic())
    assert renderer._to == S.ERROR
