"""P5 - Redaccion de fechas y horas en espanol natural para voz.

human_datetime("2026-11-24T17:00-06:00") -> "mañana a las 5 de la tarde"
No depende del locale del sistema operativo (funciona igual en Windows y Linux).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional, Union

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]


def human_time(dt: datetime) -> str:
    h, m = dt.hour, dt.minute
    if h == 12 and m == 0:
        return "al mediodía"
    if h == 0 and m == 0:
        return "a la medianoche"
    if h < 12:
        period = "de la madrugada" if h < 6 else "de la mañana"
    elif h < 20:
        period = "de la tarde"
    else:
        period = "de la noche"
    h12 = h % 12 or 12
    article = "a la" if h12 == 1 else "a las"
    if m == 0:
        clock = f"{h12}"
    elif m == 30:
        clock = f"{h12} y media"
    elif m == 15:
        clock = f"{h12} y cuarto"
    else:
        clock = f"{h12}:{m:02d}"
    return f"{article} {clock} {period}"


def human_date(d: date, today: date) -> str:
    delta = (d - today).days
    if delta == 0:
        return "hoy"
    if delta == 1:
        return "mañana"
    if delta == 2:
        return "pasado mañana"
    if delta == -1:
        return "ayer"
    if 2 < delta < 7:
        return f"el {DIAS[d.weekday()]}"
    text = f"el {DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]}"
    if d.year != today.year:
        text += f" de {d.year}"
    return text


def human_datetime(value: Union[str, datetime, None], now: Optional[datetime] = None) -> str:
    if value is None or value == "":
        return ""
    dt = datetime.fromisoformat(value) if isinstance(value, str) else value
    now = now or datetime.now(dt.tzinfo)
    if dt.tzinfo is not None and now.tzinfo is not None:
        dt = dt.astimezone(now.tzinfo)
    return f"{human_date(dt.date(), now.date())} {human_time(dt)}"


def full_date(d: date) -> str:
    return f"{DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]} de {d.year}"
