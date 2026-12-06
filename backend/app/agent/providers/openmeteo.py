"""Open-Meteo adapter: weather for the trip dates (forecast within 16 days, otherwise the same
dates of last year as a climate hint). Self-hosted ``open-meteo-mcp-server@2.5.7`` over stdio.

Security Gatekeeper conditions: pinned to 2.5.7 (npm ci from backend/mcp/open-meteo); stdio, so
no HTTP port, API_KEY or ALLOWED_ORIGINS; no OPEN_METEO_*_API_URL variable is passed (the
subprocess gets only the SDK's minimal environment); egress only to *.open-meteo.com. Its log names the searched places, so its
stderr is discarded.
"""
import json
from datetime import date, timedelta

from app.agent.providers.base import Adapter, SearchQuery

NAME = "openmeteo"
GEOCODE, FORECAST, ARCHIVE = "geocoding", "weather_forecast", "weather_archive"
FORECAST_DAYS = 15
DAILY = ["temperature_2m_max", "temperature_2m_min", "precipitation_sum"]


def _json(raw: str):
    try:
        return json.loads(raw)
    except Exception:
        return None


def coordinates(raw: str) -> tuple[float, float] | None:
    data = _json(raw)
    results = data.get("results") if isinstance(data, dict) else None
    if not results or not isinstance(results[0], dict):
        return None
    lat, lon = results[0].get("latitude"), results[0].get("longitude")
    return (lat, lon) if isinstance(lat, (int, float)) and isinstance(lon, (int, float)) else None


def summarize(raw: str, kind: str) -> dict | None:
    data = _json(raw)
    daily = data.get("daily") if isinstance(data, dict) else None
    if not isinstance(daily, dict):
        return None
    def nums(key):
        return [v for v in daily.get(key) or [] if isinstance(v, (int, float))]
    t_max, t_min, rain = nums("temperature_2m_max"), nums("temperature_2m_min"), nums("precipitation_sum")
    if not (t_max and t_min):
        return None
    return {"kind": kind, "t_max": round(sum(t_max) / len(t_max)),
            "t_min": round(sum(t_min) / len(t_min)), "rain_mm": round(sum(rain), 1),
            "rain_days": sum(1 for v in rain if v >= 1), "provider": NAME}


def _period(date_from: str, date_to: str, today: date) -> tuple[str, str, str] | None:
    """(tool, start, end): the forecast when the trip starts within FORECAST_DAYS, otherwise
    the same dates one year earlier from the archive."""
    try:
        start, end = date.fromisoformat(date_from), date.fromisoformat(date_to)
    except (TypeError, ValueError):
        return None
    if start < today or end < start:
        return None
    if start <= today + timedelta(days=FORECAST_DAYS):
        return FORECAST, start.isoformat(), min(end, today + timedelta(days=FORECAST_DAYS)).isoformat()
    try:
        return ARCHIVE, start.replace(year=start.year - 1).isoformat(), end.replace(year=end.year - 1).isoformat()
    except ValueError:  # 29 February
        return ARCHIVE, (start - timedelta(days=365)).isoformat(), (end - timedelta(days=365)).isoformat()


class OpenMeteo(Adapter):
    name = NAME
    capabilities = frozenset({"enrich"})
    tools = frozenset({GEOCODE, FORECAST, ARCHIVE})

    def server(self, settings) -> dict | None:
        if not settings.open_meteo_mcp_command:
            return None
        command, *args = settings.open_meteo_mcp_command.split()
        # axios (and NODE_USE_ENV_PROXY for the built-in fetch) send HTTPS through the proxy.
        return {"transport": "stdio", "command": command, "args": args, "quiet": True,
                "egress_allow": ["open-meteo.com"], "env": {"NODE_USE_ENV_PROXY": "1"}}

    async def enrich(self, call, q: SearchQuery, today: date | None = None) -> dict:
        date_from, date_to = q.slots[0]
        period = _period(date_from, date_to, today or date.today())
        if period is None or not q.dest.get("name"):
            return {}
        coords = coordinates(await call(GEOCODE, {"name": q.dest["name"], "count": 1, "language": "it"}))
        if coords is None:
            return {}
        tool, start, end = period
        raw = await call(tool, {"latitude": coords[0], "longitude": coords[1], "daily": DAILY,
                                "start_date": start, "end_date": end, "timezone": "auto"})
        weather = summarize(raw, "forecast" if tool == FORECAST else "last_year")
        return {"weather": weather} if weather else {}
