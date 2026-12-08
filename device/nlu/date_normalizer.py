"""P4 - DateNormalizer: fechas y horas relativas en espanol -> ISO 8601 con zona.

Resuelve sin internet expresiones como:
  "manana a las 5", "hoy a las 7 y media de la noche", "el viernes a las 10",
  "pasado manana", "en media hora", "en 10 minutos", "en una hora y media",
  "el 25 de diciembre a mediodia", "a las 6 menos cuarto", "a las 17:30".

Heuristica de hora sin "de la manana/tarde": 1-6 -> tarde (17 h para "a las 5"),
7-11 -> manana, 12 -> mediodia. Coincide con los ejemplos del documento de
arquitectura ("manana a las 5" = 17:00, "ir al gimnasio a las 7" = 7:00).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

WEEKDAYS = {"lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3, "viernes": 4, "sabado": 5, "domingo": 6}
MONTHS = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
          "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}
UNITS = {"cero": 0, "un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6,
         "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14,
         "quince": 15, "dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20,
         "veintiuno": 21, "veintiun": 21, "veintidos": 22, "veintitres": 23, "veinticuatro": 24,
         "veinticinco": 25, "veintiseis": 26, "veintisiete": 27, "veintiocho": 28, "veintinueve": 29,
         "treinta": 30, "cuarenta": 40, "cincuenta": 50}
NUM = r"(\d{1,2}|" + "|".join(sorted(UNITS, key=len, reverse=True)) + r")(?:\s+y\s+(uno|una|un|dos|tres|cuatro|cinco|seis|siete|ocho|nueve))?"


def strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFD", text)
    out = "".join(c for c in nfkd if unicodedata.category(c) != "Mn")
    return out.replace("ñ", "n")


def normalize_text(text: str) -> str:
    t = strip_accents(text.lower())
    t = re.sub(r"[¿?¡!.,;]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def word_to_int(token: str, extra: Optional[str] = None) -> Optional[int]:
    if token is None:
        return None
    token = token.strip()
    if token.isdigit():
        value = int(token)
    elif token in UNITS:
        value = UNITS[token]
    else:
        return None
    if extra:
        value += UNITS.get(extra, 0)
    return value


@dataclass
class ParsedDateTime:
    value: Optional[datetime] = None     # fecha y hora completas (si hay hora)
    day: Optional[date] = None           # solo fecha (si no hubo hora)
    has_date: bool = False
    has_time: bool = False
    spans: list = field(default_factory=list)   # (inicio, fin) en el texto normalizado


def parse_spanish_datetime(text: str, now: datetime) -> ParsedDateTime:
    """Analiza el texto (normalizado o no) relativo a `now` (aware)."""
    t = normalize_text(text)
    result = ParsedDateTime()
    tz = now.tzinfo

    # 1) Relativo: "en 10 minutos", "en media hora", "en una hora y media", "dentro de 2 horas"
    m = re.search(r"\b(?:en|dentro de)\s+(media hora|un cuarto de hora|" + NUM + r"\s+(minutos?|horas?)(\s+y\s+media)?)\b", t)
    if m:
        whole = m.group(1)
        if whole == "media hora":
            delta = timedelta(minutes=30)
        elif whole == "un cuarto de hora":
            delta = timedelta(minutes=15)
        else:
            n = word_to_int(m.group(2), m.group(3)) or 0
            unit = m.group(4)
            delta = timedelta(hours=n) if unit.startswith("hora") else timedelta(minutes=n)
            if m.group(5):
                delta += timedelta(minutes=30)
        result.value = (now + delta).replace(second=0, microsecond=0)
        result.has_date = result.has_time = True
        result.spans.append(m.span())
        return result

    # 2) Periodo del dia (se quita antes de buscar "manana" como fecha)
    period: Optional[str] = None
    pm = re.search(r"\b(?:de|por|en)\s+la\s+(manana|tarde|noche|madrugada)\b", t)
    if pm:
        period = pm.group(1)
        result.spans.append(pm.span())
    elif re.search(r"\b(\d{1,2})\s*(pm|p m)\b", t):
        period = "tarde"
    elif re.search(r"\b(\d{1,2})\s*(am|a m)\b", t):
        period = "manana"
    elif re.search(r"\besta\s+(tarde|noche)\b", t):
        period = re.search(r"\besta\s+(tarde|noche)\b", t).group(1)  # type: ignore[union-attr]
    t_dates = t[:pm.start()] + " " * (pm.end() - pm.start()) + t[pm.end():] if pm else t

    # 3) Fecha
    day: Optional[date] = None
    today = now.date()
    for pattern, offset in ((r"\bpasado\s+manana\b", 2), (r"\bmanana\b", 1), (r"\bhoy\b", 0),
                            (r"\besta\s+(?:tarde|noche)\b", 0), (r"\bayer\b", -1)):
        dm = re.search(pattern, t_dates)
        if dm:
            day = today + timedelta(days=offset)
            result.spans.append(dm.span())
            break
    if day is None:
        dm = re.search(r"\b(?:el|este|esta|proximo|el proximo|para el)?\s*(lunes|martes|miercoles|jueves|viernes|sabado|domingo)(?:\s+que\s+viene)?\b", t_dates)
        if dm:
            target = WEEKDAYS[dm.group(1)]
            ahead = (target - today.weekday()) % 7 or 7
            day = today + timedelta(days=ahead)
            result.spans.append(dm.span())
    if day is None:
        dm = re.search(r"\b(?:el\s+)?(\d{1,2})\s+de\s+(" + "|".join(MONTHS) + r")(?:\s+(?:de|del)\s+(\d{4}))?\b", t_dates)
        if dm:
            d, mo = int(dm.group(1)), MONTHS[dm.group(2)]
            year = int(dm.group(3)) if dm.group(3) else today.year
            try:
                day = date(year, mo, d)
                if not dm.group(3) and day < today:
                    day = date(year + 1, mo, d)
                result.spans.append(dm.span())
            except ValueError:
                day = None
    if day is None:
        dm = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", t_dates)
        if dm:
            try:
                year = int(dm.group(3)) if dm.group(3) else today.year
                year = year + 2000 if year < 100 else year
                day = date(year, int(dm.group(2)), int(dm.group(1)))
                result.spans.append(dm.span())
            except ValueError:
                day = None
    if day is None:
        dm = re.search(r"\b(?:el|para el)\s+(?:dia\s+)?(\d{1,2})\b(?!\s*(?::|minutos|horas|de la))", t_dates)
        if dm and not re.search(r"\ba\s+las?\s*$", t_dates[:dm.start()]):
            d = int(dm.group(1))
            try:
                candidate = today.replace(day=d)
                if candidate < today:
                    month = today.month % 12 + 1
                    candidate = date(today.year + (1 if month == 1 else 0), month, d)
                day = candidate
                result.spans.append(dm.span())
            except ValueError:
                pass

    # 4) Hora
    hh: Optional[int] = None
    mm = 0
    tm = re.search(r"\b(?:a\s+las?|las?|a\s+la|para\s+las?)\s+" + r"(\d{1,2})(?::(\d{2}))?", t_dates)
    word_tm = re.search(r"\b(?:a\s+las?|para\s+las?|a\s+la)\s+" + NUM, t_dates)
    if re.search(r"\b(?:al\s+)?medio\s*dia\b", t_dates):
        hh, mm, period = 12, 0, "mediodia"
        result.spans.append(re.search(r"\b(?:al\s+)?medio\s*dia\b", t_dates).span())  # type: ignore[union-attr]
    elif re.search(r"\b(?:a\s+)?media\s*noche\b", t_dates):
        hh, mm, period = 0, 0, "medianoche"
        result.spans.append(re.search(r"\b(?:a\s+)?media\s*noche\b", t_dates).span())  # type: ignore[union-attr]
    elif tm:
        hh = int(tm.group(1))
        mm = int(tm.group(2)) if tm.group(2) else 0
        end = tm.end()
        result.spans.append(tm.span())
        mm, end = _minute_suffix(t_dates, end, mm)
        end = _ampm_end(t_dates, end)
        if mm < 0:
            hh, mm = hh - 1, 60 + mm
        result.spans.append((tm.start(), end))
    elif word_tm:
        hh = word_to_int(word_tm.group(1), word_tm.group(2))
        end = word_tm.end()
        mm, end = _minute_suffix(t_dates, end, 0)
        end = _ampm_end(t_dates, end)
        if hh is not None and mm < 0:
            hh, mm = hh - 1, 60 + mm
        result.spans.append((word_tm.start(), end))
    else:
        bare = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(pm|am|p m|a m)\b", t_dates)
        if bare:
            hh = int(bare.group(1))
            mm = int(bare.group(2)) if bare.group(2) else 0
            result.spans.append(bare.span())
        elif period and period not in ("mediodia", "medianoche"):
            bare = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*$", t_dates[:pm.start()].rstrip()) if pm else None
            if bare:
                hh = int(bare.group(1))
                mm = int(bare.group(2)) if bare.group(2) else 0

    if hh is not None and 0 <= hh <= 23 and 0 <= mm <= 59:
        hh = _apply_period(hh, period)
        result.has_time = True
        base_day = day
        if base_day is None:
            candidate = datetime.combine(today, time(hh, mm), tzinfo=tz)
            base_day = today if candidate > now else today + timedelta(days=1)
        result.value = datetime.combine(base_day, time(hh, mm), tzinfo=tz)
        result.has_date = day is not None
    if day is not None:
        result.has_date = True
        result.day = day
    return result


def _minute_suffix(text: str, end: int, mm: int) -> tuple[int, int]:
    rest = text[end:]
    m = re.match(r"\s+y\s+(media|cuarto|" + NUM + r")(?:\s+minutos?)?\b", rest)
    if m:
        word = m.group(1)
        if word == "media":
            return 30, end + m.end()
        if word == "cuarto":
            return 15, end + m.end()
        value = word_to_int(m.group(2), m.group(3))
        if value is not None and value < 60:
            return value, end + m.end()
    m = re.match(r"\s+menos\s+(cuarto|" + NUM + r")\b", rest)
    if m:
        value = 15 if m.group(1) == "cuarto" else (word_to_int(m.group(2), m.group(3)) or 0)
        return -value, end + m.end()
    return mm, end


def _ampm_end(text: str, end: int) -> int:
    m = re.match(r"\s*(pm|am|p m|a m)\b", text[end:])
    return end + m.end() if m else end


def _apply_period(hh: int, period: Optional[str]) -> int:
    if hh >= 13:
        return hh
    if period in ("tarde", "noche"):
        return hh + 12 if hh < 12 else hh
    if period in ("manana", "madrugada"):
        return 0 if hh == 12 else hh
    if period in ("mediodia", "medianoche"):
        return hh
    # Sin periodo: 1-6 -> tarde, 7-12 -> tal cual
    return hh + 12 if 1 <= hh <= 6 else hh


def strip_datetime_expressions(text: str, now: datetime) -> str:
    """Quita del texto las partes que son fecha/hora (para extraer el contenido)."""
    t = normalize_text(text)
    parsed = parse_spanish_datetime(t, now)
    chars = list(t)
    for start, end in parsed.spans:
        for i in range(start, min(end, len(chars))):
            chars[i] = " "
    out = re.sub(r"\s+", " ", "".join(chars)).strip()
    out = re.sub(r"\b(para|a|el|de|que)$", "", out).strip()
    return out


class DateNormalizer:
    def __init__(self, timezone: str = "America/Mexico_City") -> None:
        self.__timezone = timezone
        self._tz = ZoneInfo(timezone)

    @property
    def tz(self) -> ZoneInfo:
        return self._tz

    def now(self) -> datetime:
        return datetime.now(self._tz)

    def normalize_slots(self, slots: dict) -> dict:
        """Convierte fecha_texto / fecha_hora / dia / minutos a valores normalizados.

        Salida (solo las llaves que apliquen):
          fecha_hora: ISO 8601 con zona   (fecha y hora conocidas)
          fecha:      "YYYY-MM-DD"        (se dijo el dia pero no la hora)
          hora:       "HH:MM"             (se dijo la hora pero no el dia)
          minutos:    int                 (para posponer)
        """
        out = dict(slots)
        now = self.now()
        raw = out.pop("fecha_texto", None)
        existing = out.get("fecha_hora")
        if isinstance(existing, str) and existing and not raw:
            iso = _try_iso(existing, self._tz)
            if iso is not None:
                out["fecha_hora"] = iso.isoformat()
            else:
                raw = existing
                out.pop("fecha_hora", None)
        if raw:
            parsed = parse_spanish_datetime(str(raw), now)
            if parsed.has_time and parsed.value is not None:
                out["fecha_hora"] = parsed.value.isoformat()
                if not parsed.has_date:
                    out["hora"] = parsed.value.strftime("%H:%M")
            elif parsed.day is not None:
                out["fecha"] = parsed.day.isoformat()
                out.pop("fecha_hora", None)
        dia = out.get("dia")
        if isinstance(dia, str) and dia and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", dia):
            parsed = parse_spanish_datetime(dia, now)
            out["dia"] = (parsed.day or now.date()).isoformat()
        minutos = out.get("minutos")
        if isinstance(minutos, str):
            value = word_to_int(normalize_text(minutos).split(" ")[0]) if minutos else None
            out["minutos"] = value if value else 10
        return out


def _try_iso(value: str, tz: ZoneInfo) -> Optional[datetime]:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=tz)
