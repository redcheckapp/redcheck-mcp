"""Dates and times. The backend stores local Europe/Madrid times without an offset."""

from __future__ import annotations

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Madrid")

DATE_HINT = "Date as YYYY-MM-DD, in Europe/Madrid."
DATETIME_HINT = ("Local date and time in Europe/Madrid as YYYY-MM-DDTHH:MM, e.g. 2026-12-09T17:30. "
                 "A value with an offset (Z, +01:00) is converted to Europe/Madrid.")
TIME_HINT = "Time of day as HH:MM, in Europe/Madrid."


def _parse_datetime(value: str) -> datetime:
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    return datetime.fromisoformat(text)


def to_local_datetime(value: str) -> str:
    """'2026-12-09T17:30', '2026-12-09T16:30:00Z' -> '2026-12-09T17:30:00' (Europe/Madrid, no offset)."""
    try:
        moment = _parse_datetime(value)
    except ValueError:
        raise ValueError(f"'{value}' is not a valid date and time. {DATETIME_HINT}") from None
    if moment.tzinfo is not None:
        moment = moment.astimezone(TZ).replace(tzinfo=None)
    return moment.replace(microsecond=0).isoformat()


def to_local_date(value: str) -> str:
    text = value.strip()
    try:
        if "T" in text:
            return date.fromisoformat(to_local_datetime(text)[:10]).isoformat()
        return date.fromisoformat(text).isoformat()
    except ValueError:
        raise ValueError(f"'{value}' is not a valid date. {DATE_HINT}") from None


def to_local_time(value: str) -> str:
    try:
        return time.fromisoformat(value.strip()).replace(microsecond=0).isoformat()
    except ValueError:
        raise ValueError(f"'{value}' is not a valid time. {TIME_HINT}") from None


def today() -> date:
    return datetime.now(TZ).date()


def same_moment(a: str, b: str) -> bool:
    """Whether two timestamps from the API (or echoed back by an agent) name the same moment."""
    try:
        return _parse_datetime(a) == _parse_datetime(b)
    except ValueError:
        return a.strip() == b.strip()
