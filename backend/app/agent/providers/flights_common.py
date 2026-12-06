"""Helpers shared by the flight adapters that return structured legs (Kiwi, fli)."""
from datetime import datetime


def _parse(value) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def leg_text(origin, destination, departure, arrival) -> str | None:
    """"MXP 22:30 → BCN 00:10+1", the format lastminute uses for its flight summaries."""
    dep, arr = _parse(departure), _parse(arrival)
    if not (origin and destination and dep and arr):
        return None
    days = (arr.date() - dep.date()).days
    plus = f"+{days}" if days > 0 else ""
    return f"{origin} {dep:%H:%M} → {destination} {arr:%H:%M}{plus}"


def join_legs(*legs) -> str:
    return " | ".join(leg for leg in legs if leg)
