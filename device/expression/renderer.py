"""P7 - ExpressiveFaceRenderer: dibuja la cara a 30 fps con pygame.

Regla 4.2: este modulo NO tiene logica de estado. Solo reacciona a eventos:
  state.changed   -> cambia de expresion (transicion interpolada de 200 ms)
  tts.amplitude   -> la boca sigue la voz real del TTS
  mic.amplitude   -> onda de escucha con el volumen real del microfono
  response.text   -> subtitulo en pantalla
  intent.resolved -> elige el icono de EJECUCION (campana, reloj o libro)
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import time
from typing import Any, Optional

from device.contracts import AssistantState as S
from device.contracts import Event, Intents, Topics
from device.core.event_bus import IEventBus
from device.expression.animation import AudioReactiveAnimator, FaceInterpolator
from device.expression.tokens import DesignTokens

log = logging.getLogger("expression")


class ExpressiveFaceRenderer:
    def __init__(self, bus: IEventBus, interpolator: FaceInterpolator, audio_anim: AudioReactiveAnimator,
                 tokens: DesignTokens, size: tuple[int, int] = (800, 480), fullscreen: bool = False,
                 headless: bool = False) -> None:
        self.__bus = bus
        self.__interpolator = interpolator
        self.__audio_anim = audio_anim
        self._tokens = tokens
        self._size = size
        self._fullscreen = fullscreen
        self._headless = headless
        self._from = S.ESPERA
        self._to = S.ESPERA
        self._t0 = time.monotonic()
        self._tts_level = 0.0
        self._mic_level = 0.0
        self._subtitle = ""
        self._subtitle_t0 = time.monotonic()
        self._icon = "clock"
        self._pg: Any = None
        self._screen: Any = None
        self._fonts: dict = {}
        self._running = False
        self._next_blink = time.monotonic() + 3.0
        bus.subscribe(Topics.STATE_CHANGED, self.on_state_changed)
        bus.subscribe(Topics.TTS_AMPLITUDE, lambda e: self._set("_tts_level", e))
        bus.subscribe(Topics.MIC_AMPLITUDE, lambda e: self._set("_mic_level", e))
        bus.subscribe(Topics.RESPONSE_TEXT, self._on_text)
        bus.subscribe(Topics.INTENT_RESOLVED, self._on_intent)

    # -- API del diagrama ---------------------------------------------------
    def on_state_changed(self, event: Event) -> None:
        try:
            new_state = S(event.payload["new_state"])
        except (KeyError, ValueError):
            return
        # La transicion parte de la expresion objetivo anterior
        self._from = self._to
        self._to = new_state
        self._t0 = time.monotonic()
        if new_state in (S.ESPERA, S.ESCUCHA):
            self._subtitle = ""

    def render_frame_30fps(self) -> None:
        if self._screen is None:
            self._init_display()
        pg = self._pg
        for ev in pg.event.get():
            if ev.type == pg.QUIT or (ev.type == pg.KEYDOWN and ev.key == pg.K_ESCAPE):
                self._running = False
        self.draw(self._screen, time.monotonic())
        pg.display.flip()

    # -- ciclo ---------------------------------------------------------------
    async def run(self) -> None:
        fps = int(self._tokens.animation_timings.get("fps", 30))
        self._running = True
        frame = 1.0 / fps
        while self._running:
            start = time.monotonic()
            try:
                self.render_frame_30fps()
            except Exception as exc:
                log.exception("fallo al dibujar")
                self.__bus.publish(Topics.ERROR_MODULE, {"module": "expression", "error": repr(exc)})
                await asyncio.sleep(1.0)
            self.__bus.publish(Topics.HEARTBEAT, {"module": "expression"})
            await asyncio.sleep(max(0.0, frame - (time.monotonic() - start)))

    def stop(self) -> None:
        self._running = False

    # -- dibujo (publico para poder generar la galeria de expresiones) -------
    def draw(self, surface: Any, now: float) -> None:
        pg = self._ensure_pygame()
        w, h = surface.get_size()
        tokens = self._tokens
        pose = self.__interpolator.interpolate_pose(self._from, self._to, self._progress())
        color = pose["color"]
        surface.fill(tokens.background)

        # Halo de estado (se distingue de reojo)
        halo = pg.Surface((w, h), pg.SRCALPHA)
        pulse = 1.0
        if self._to == S.NOTIFICACION:
            period = tokens.animation_timings["notification_pulse_ms"] / 1000
            pulse = 0.6 + 0.4 * abs(math.sin(now * math.pi / period))
        pg.draw.circle(halo, (*color, int(40 * pulse)), (w // 2, int(h * 0.44)), int(min(w, h) * 0.46))
        surface.blit(halo, (0, 0))
        pg.draw.rect(surface, color, (0, h - 8, w, 8))

        cx, cy = w // 2, int(h * 0.37)
        unit = min(w, h) / 480.0
        self._draw_eyes(surface, cx, cy, unit, pose, now)
        self._draw_brows(surface, cx, cy, unit, pose, color)
        self._draw_mouth(surface, cx, int(cy + 120 * unit), unit, pose)
        self._draw_overlay(surface, w, h, cx, cy, unit, color, now)
        self._draw_texts(surface, w, h, color, now)

    # -- partes de la cara -----------------------------------------------------
    def _draw_eyes(self, surf: Any, cx: int, cy: int, u: float, pose: dict, now: float) -> None:
        pg = self._pg
        blink = self._blink_factor(now)
        ew, eh_max = 70 * u * pose["eye_scale"], 92 * u * pose["eye_scale"]
        eh = max(6 * u, eh_max * pose["eye_open"] * blink)
        for side in (-1, 1):
            ex = cx + side * 105 * u
            rect = pg.Rect(0, 0, ew, eh)
            rect.center = (int(ex), int(cy))
            pg.draw.rect(surf, self._tokens.face, rect, border_radius=int(min(ew, eh) / 2))
            if eh > 18 * u:
                pr = 17 * u * pose["eye_scale"]
                px = ex + pose["pupil_dx"] * (ew / 2 - pr - 4 * u)
                py = cy + pose["pupil_dy"] * max(0.0, eh / 2 - pr - 4 * u)
                pg.draw.circle(surf, self._tokens.pupil, (int(px), int(py)), int(pr))
                pg.draw.circle(surf, self._tokens.face, (int(px + pr * 0.35), int(py - pr * 0.35)), max(2, int(pr * 0.28)))

    def _draw_brows(self, surf: Any, cx: int, cy: int, u: float, pose: dict, color: tuple) -> None:
        pg = self._pg
        eh = 92 * u * pose["eye_scale"] * max(0.4, pose["eye_open"])
        for side in (-1, 1):
            ex = cx + side * 105 * u
            base_y = cy - eh / 2 - 22 * u - pose["brow_raise"] * 24 * u
            angle = pose["brow_angle"] * side + (pose["brow_asym"] * (1 if side > 0 else -0.6))
            dx, dy = 34 * u, angle * 20 * u
            y_extra = -pose["brow_asym"] * 14 * u if side > 0 else 0
            pg.draw.line(surf, self._tokens.face, (ex - dx, base_y + dy + y_extra), (ex + dx, base_y - dy + y_extra),
                         max(3, int(9 * u)))

    def _draw_mouth(self, surf: Any, cx: int, my: int, u: float, pose: dict) -> None:
        pg = self._pg
        width = 300 * u * pose["mouth_width"]
        curve = pose["mouth_curve"] * 38 * u
        talk = self.__audio_anim.compute_mouth_openness(self._tts_level) if self._to == S.RESPUESTA else 0.0
        opening = (pose["mouth_open"] + talk * 0.9) * 46 * u
        steps = 24
        top = []
        bottom = []
        for i in range(steps + 1):
            x = -width / 2 + width * i / steps
            k = 1 - (2 * x / width) ** 2 if width else 0
            y = my + curve * k
            if pose["brow_asym"] > 0.2:      # boca ondulada de confusion
                y += math.sin(i / steps * math.pi * 3) * 5 * u * pose["brow_asym"]
            top.append((cx + x, y - opening * k * 0.35))
            bottom.append((cx + x, y + opening * k))
        if opening > 3 * u:
            pg.draw.polygon(surf, self._tokens.face, top + bottom[::-1])
            inner = [(x, y + 2 * u) for x, y in top] + [(x, y - 2 * u) for x, y in bottom[::-1]]
            if opening > 10 * u:
                pg.draw.polygon(surf, (60, 20, 40), inner)
        else:
            pg.draw.lines(surf, self._tokens.face, False, top, max(3, int(8 * u)))

    def _draw_overlay(self, surf: Any, w: int, h: int, cx: int, cy: int, u: float, color: tuple, now: float) -> None:
        pg = self._pg
        state = self._to
        if state == S.ESCUCHA:
            bars = self.__audio_anim.compute_voice_wave(self._mic_level)
            bw = 10 * u
            total = len(bars) * bw * 1.8
            for i, level in enumerate(bars):
                bh = 6 * u + level * 70 * u
                x = cx - total / 2 + i * bw * 1.8
                rect = pg.Rect(int(x), int(h * 0.86 - bh / 2), int(bw), int(bh))
                pg.draw.rect(surf, color, rect, border_radius=int(bw / 2))
        elif state == S.PROCESAMIENTO:
            period = self._tokens.animation_timings["processing_spin_ms"] / 1000
            for i in range(3):
                a = (now / period) * 2 * math.pi + i * 2 * math.pi / 3
                x = cx + math.cos(a) * 40 * u
                y = cy - 150 * u + math.sin(a) * 14 * u
                pg.draw.circle(surf, color, (int(x), int(y)), int((7 + 3 * i) * u))
        elif state == S.EJECUCION:
            progress = min(1.0, (now - self._t0) / 1.2)
            pg.draw.rect(surf, (40, 48, 70), (cx - 120 * u, h * 0.86, 240 * u, 10 * u), border_radius=int(5 * u))
            pg.draw.rect(surf, color, (cx - 120 * u, h * 0.86, 240 * u * progress, 10 * u), border_radius=int(5 * u))
            self._draw_icon(surf, self._icon, int(w - 70 * u), int(70 * u), u, color)
        elif state == S.NOTIFICACION:
            swing = math.sin(now * 9) * 0.25
            self._draw_icon(surf, "bell", int(w - 70 * u), int(70 * u), u, color, swing)
        elif state == S.ERROR:
            font = self._font(int(64 * u))
            mark = font.render("?", True, color)
            surf.blit(mark, (int(cx + 170 * u), int(cy - 150 * u)))

    def _draw_icon(self, surf: Any, icon: str, x: int, y: int, u: float, color: tuple, swing: float = 0.0) -> None:
        pg = self._pg
        r = 30 * u
        if icon == "bell":
            shape = [(-r * 0.8, r * 0.6), (-r * 0.6, -r * 0.4), (0, -r * 0.95), (r * 0.6, -r * 0.4), (r * 0.8, r * 0.6)]
            rot = [(x + px * math.cos(swing) - py * math.sin(swing), y + px * math.sin(swing) + py * math.cos(swing))
                   for px, py in shape]
            pg.draw.polygon(surf, color, rot)
            pg.draw.circle(surf, color, (int(x - math.sin(swing) * r * 0.9), int(y + r * 0.85)), int(6 * u))
        elif icon == "book":
            pg.draw.rect(surf, color, (x - r, y - r * 0.7, r * 0.95, r * 1.4), border_radius=int(4 * u))
            pg.draw.rect(surf, color, (x + r * 0.05, y - r * 0.7, r * 0.95, r * 1.4), border_radius=int(4 * u))
        else:  # reloj
            pg.draw.circle(surf, color, (x, y), int(r), max(2, int(5 * u)))
            pg.draw.line(surf, color, (x, y), (x, y - r * 0.6), max(2, int(4 * u)))
            pg.draw.line(surf, color, (x, y), (x + r * 0.45, y), max(2, int(4 * u)))

    def _draw_texts(self, surf: Any, w: int, h: int, color: tuple, now: float) -> None:
        label_font = self._font(int(self._tokens.typography.get("label_size", 18)))
        label = self._tokens.state_labels.get(self._to.value, self._to.value)
        surf.blit(label_font.render(label, True, color), (16, 12))
        if self._subtitle and self._to in (S.RESPUESTA, S.NOTIFICACION, S.ERROR, S.EJECUCION):
            self._draw_subtitle(surf, w, h, now)

    def _draw_subtitle(self, surf: Any, w: int, h: int, now: float) -> None:
        """Dibuja el subtitulo completo: nunca se queda solo con el final del texto.

        Primero reduce el tamano de letra para que quepan todas las lineas en la
        zona baja de la pantalla. Si aun asi no caben, muestra la primera pagina
        y va desplazando el texto para que el usuario pueda leerlo entero.
        """
        max_w = int(w * 0.9)
        bottom = h - max(16, int(h * 0.03))
        top_limit = int(h * 0.62)
        default_top = int(h * 0.79)
        base_size = max(12, int(self._tokens.typography.get("subtitle_size", 26)))
        min_size = max(10, base_size // 2)
        available = max(1, bottom - top_limit)

        font = self._font(base_size)
        lines = _wrap(self._subtitle, font, max_w)
        line_h = font.get_height() + 4
        for size in range(base_size - 1, min_size - 1, -1):
            if len(lines) * line_h <= available:
                break
            font = self._font(size)
            lines = _wrap(self._subtitle, font, max_w)
            line_h = font.get_height() + 4

        max_lines = max(1, available // line_h)
        if len(lines) > max_lines:
            # Pagina desplazandose poco a poco; empieza por el principio del texto.
            elapsed = max(0.0, now - self._subtitle_t0 - 1.5)
            first = min(len(lines) - max_lines, int(elapsed // 1.5))
            lines = lines[first:first + max_lines]

        block_h = len(lines) * line_h
        y = default_top if block_h <= bottom - default_top else bottom - block_h
        for i, line in enumerate(lines):
            img = font.render(line, True, self._tokens.subtitle)
            surf.blit(img, (w // 2 - img.get_width() // 2, y + i * line_h))

    # -- internos -----------------------------------------------------------
    def _progress(self) -> float:
        dur = self._tokens.animation_timings.get("transition_ms", 200) / 1000
        return min(1.0, (time.monotonic() - self._t0) / dur) if dur > 0 else 1.0

    def _blink_factor(self, now: float) -> float:
        if self._to not in (S.ESPERA, S.ESCUCHA, S.RESPUESTA):
            return 1.0
        dur = self._tokens.animation_timings["blink_duration_ms"] / 1000
        if now >= self._next_blink + dur:
            interval = self._tokens.animation_timings["blink_interval_ms"] / 1000
            if self._to == S.ESPERA:
                interval *= 1.5                 # parpadeo lento en reposo
            self._next_blink = now + interval
        if self._next_blink <= now < self._next_blink + dur:
            phase = (now - self._next_blink) / dur
            return abs(1 - 2 * phase)
        return 1.0

    def _set(self, attr: str, event: Event) -> None:
        try:
            setattr(self, attr, float(event.payload.get("level", 0.0)))
        except (TypeError, ValueError):
            pass

    def _on_text(self, event: Event) -> None:
        self._subtitle = str(event.payload.get("text", ""))
        self._subtitle_t0 = time.monotonic()

    def _on_intent(self, event: Event) -> None:
        intent = event.payload.get("intent", "")
        if intent == Intents.PREGUNTA_GENERAL:
            self._icon = "book"
        elif "recordatorio" in str(intent):
            self._icon = "bell"
        else:
            self._icon = "clock"

    def _ensure_pygame(self) -> Any:
        if self._pg is None:
            if self._headless or (os.name != "nt" and not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY")):
                os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            import pygame  # type: ignore
            pygame.display.init()   # sin pygame.init(): no abre el audio (lo usa P3)
            pygame.font.init()
            self._pg = pygame
        return self._pg

    def _init_display(self) -> None:
        pg = self._ensure_pygame()
        flags = pg.FULLSCREEN if self._fullscreen else 0
        self._screen = pg.display.set_mode(self._size, flags)
        pg.display.set_caption("Asistente")
        pg.mouse.set_visible(not self._fullscreen)

    def _font(self, size: int) -> Any:
        if size not in self._fonts:
            pg = self._ensure_pygame()
            family = self._tokens.typography.get("family", "DejaVu Sans")
            path: Optional[str] = pg.font.match_font(family.replace(" ", "").lower()) or None
            self._fonts[size] = pg.font.Font(path, size)
        return self._fonts[size]

    # Usado por la galeria y las pruebas
    def force_state(self, state: S) -> None:
        self._from = self._to = state
        self._t0 = time.monotonic() - 10


def _wrap(text: str, font: Any, max_w: int) -> list:
    words, lines, line = text.split(), [], ""
    for word in words:
        test = (line + " " + word).strip()
        if font.size(test)[0] <= max_w:
            line = test
        else:
            if line:
                lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines
