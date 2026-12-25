"""Rate-limit strings such as ``20/minute``."""

from __future__ import annotations

from dataclasses import dataclass

_UNITS = {"second": 1, "minute": 60, "hour": 3600, "day": 86_400}


@dataclass(frozen=True, slots=True)
class Rate:
    """``limit`` requests per ``window_seconds``."""

    limit: int
    window_seconds: int


def parse_rate(text: str) -> Rate:
    """Parse ``<count>/<second|minute|hour|day>``.

    Raises:
        ValueError: malformed text, unknown unit or a non-positive count.
    """
    count, sep, unit = text.strip().partition("/")
    if not sep or not count.strip().isdigit() or unit.strip() not in _UNITS:
        raise ValueError(f"invalid rate {text!r}; use e.g. '20/minute' (second|minute|hour|day)")
    limit = int(count)
    if limit < 1:
        raise ValueError("a rate limit must allow at least one request")
    return Rate(limit, _UNITS[unit.strip()])
