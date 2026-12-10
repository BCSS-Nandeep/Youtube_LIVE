"""Time helpers. Everything is stored as naive UTC and serialised with a trailing Z."""
import re
from datetime import datetime, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def iso_z(value: datetime | None) -> str | None:
    return value.replace(microsecond=0).isoformat() + "Z" if value else None


def elapsed(start: datetime | None, now: datetime | None = None) -> str:
    """'25 min', '2 h 15 min' or '3 days' since ``start``."""
    if not start:
        return ""
    minutes = max(0, int(((now or utcnow()) - start).total_seconds() // 60))
    if minutes < 60:
        return f"{minutes} min"
    if minutes < 1440:
        return f"{minutes // 60} h {minutes % 60} min"
    days = minutes // 1440
    return f"{days:,} day" + ("" if days == 1 else "s")


_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800, "mo": 2592000, "y": 31536000}
_WORDS = {"second": "s", "minute": "m", "hour": "h", "day": "d", "week": "w", "month": "mo", "year": "y"}


def relative_age_seconds(label: str | None) -> int | None:
    """Approximate age from 'Streamed 2d ago' / 'Streamed 3 weeks ago'.

    Used only for ordering and the "last 7 days" count, never shown as a date.
    """
    if not label:
        return None
    match = re.search(r"(\d+)\s*(mo|second|minute|hour|day|week|month|year|[smhdwy])s?\b", label)
    if not match:
        return None
    unit = _WORDS.get(match.group(2), match.group(2))
    return int(match.group(1)) * _UNITS[unit]
