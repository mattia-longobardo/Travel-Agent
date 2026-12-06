"""fli adapter: Google Flights through punitarani/fli v0.11.1 (commit f43a92d), self-hosted.

Security Gatekeeper conditions: stdio only (never ``fli-mcp-http``, which binds 0.0.0.0),
non-root process (the container runs as 1000:1000), egress only to *.google.com (the CONNECT
allowlist proxy in egress.py), ``booking_url`` is untrusted data (only https google.com links
are kept). Only ``search_flights`` is allowed.
"""
import asyncio
import json

from app.agent.currency import EUR
from app.agent.price import parse_price
from app.agent.providers.base import Adapter, SearchQuery, safe_link
from app.agent.providers.flights_common import join_legs, leg_text

NAME = "fli"
SEARCH = "search_flights"


def _legs(legs: list, date_to: str | None) -> tuple[list, list]:
    """Split the legs of a return itinerary: the inbound ones depart on or after date_to."""
    outbound, inbound = [], []
    for leg in legs:
        if not isinstance(leg, dict):
            continue
        is_return = bool(date_to) and str(leg.get("departure_time") or "")[:10] >= date_to
        (inbound if is_return else outbound).append(leg)
    return outbound, inbound


def normalize_flights(raw: str, adults: int, origin: str, destination: str,
                      date_to: str | None) -> list[dict]:
    """fli (Google) returns the price as the TOTAL for the party."""
    adults = max(adults or 1, 1)
    try:
        data = json.loads(raw)
    except Exception:
        return []
    if not isinstance(data, dict) or not data.get("success"):
        return []
    out = []
    for it in data.get("flights") or []:
        if not isinstance(it, dict) or str(it.get("currency") or "").upper() != EUR:
            continue
        total = parse_price(it.get("price"))
        if total is None:
            continue
        outbound, inbound = _legs(it.get("legs") or [], date_to)
        summary = join_legs(
            leg_text(origin, destination, outbound[0].get("departure_time"),
                     outbound[-1].get("arrival_time")) if outbound else None,
            leg_text(destination, origin, inbound[0].get("departure_time"),
                     inbound[-1].get("arrival_time")) if inbound else None)
        out.append({"price_per_person": round(total / adults, 2), "currency": EUR,
                    "airline": it.get("primary_airline_name") or it.get("primary_airline"),
                    "summary": summary, "departure_iata": origin,
                    "deeplink": safe_link(it.get("booking_url"), ("google.com",)),
                    "pricing_id": None, "provider": NAME})
    return out


class Fli(Adapter):
    name = NAME
    capabilities = frozenset({"search_flights"})
    tools = frozenset({SEARCH})
    concurrency = 2  # scraping: keep the request rate towards Google low
    # Scraping is slow: probe only the first origin and the first slots, so one destination
    # costs at most MAX_SLOTS calls and fits in PROVIDER_DEADLINE. Kiwi covers the rest.
    MAX_SLOTS = 2

    def server(self, settings) -> dict | None:
        if not settings.fli_mcp_command:
            return None
        return {"transport": "stdio", "command": settings.fli_mcp_command, "args": [],
                "egress_allow": ["google.com"],
                "env": {"FASTMCP_SHOW_SERVER_BANNER": "false", "FASTMCP_CHECK_FOR_UPDATES": "off",
                        "FLI_MCP_DEFAULT_CURRENCY": EUR}}

    async def search_flights(self, call, q: SearchQuery) -> list[dict]:
        jobs = []
        for date_from, date_to in q.slots[:self.MAX_SLOTS]:
            for origin in q.origins[:1]:
                args = {"origin": origin, "destination": q.dest["iata"],
                        "departure_date": date_from, "passengers": q.adults,
                        "sort_by": "CHEAPEST", "currency": EUR, "language": "it", "country": "IT"}
                if date_to:
                    args["return_date"] = date_to
                jobs.append((date_from, date_to, origin, call(SEARCH, args)))
        raws = await asyncio.gather(*(j[-1] for j in jobs))
        out = []
        for (date_from, date_to, origin, _), raw in zip(jobs, raws):
            for o in normalize_flights(raw, q.adults, origin, q.dest["iata"], date_to):
                o["date_from"], o["date_to"] = date_from, date_to
                out.append(o)
        return out
