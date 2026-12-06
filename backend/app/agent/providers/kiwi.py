"""Kiwi.com adapter (remote MCP, closed source).

Security Gatekeeper conditions: only ``search-flight`` (never ``feedback-to-devs``); the
formatting instructions in the tool description ("fun fact") are ignored, because the result
is parsed as data and never reaches the LLM; only search parameters are sent; tools/list is
pinned by hash.
"""
import asyncio
import json
from datetime import date

from app.agent.currency import EUR
from app.agent.price import parse_price
from app.agent.providers.base import Adapter, SearchQuery, safe_link
from app.agent.providers.flights_common import join_legs, leg_text

NAME = "kiwi"
SEARCH = "search-flight"


def _ddmmyyyy(value: str | None) -> str | None:
    try:
        return date.fromisoformat(value).strftime("%d/%m/%Y") if value else None
    except ValueError:
        return None


def _leg(leg) -> str | None:
    if not isinstance(leg, dict):
        return None
    route = leg.get("route") or []
    origin = leg.get("from") or (route[0] if route else None)
    destination = leg.get("to") or (route[-1] if route else None)
    return leg_text(origin, destination, leg.get("departureTime"), leg.get("arrivalTime"))


def _airline(it: dict) -> str | None:
    names = []
    for leg in (it.get("outbound"), it.get("inbound")):
        for seg in (leg or {}).get("segments") or []:
            name = seg.get("carrierName") or seg.get("carrier")
            if name and name not in names:
                names.append(name)
    return " / ".join(names) or None


def normalize_flights(raw: str, adults: int = 1, departure_iata: str | None = None) -> list[dict]:
    """Kiwi returns the price as the TOTAL for the party, in the requested currency."""
    adults = max(adults or 1, 1)
    try:
        data = json.loads(raw)
    except Exception:
        return []
    if not isinstance(data, dict) or str(data.get("currency") or "").upper() != EUR:
        return []
    out = []
    for it in data.get("itineraries") or []:
        if not isinstance(it, dict):
            continue
        total = parse_price(it.get("price"))
        if total is None:
            continue
        outbound = it.get("outbound") or {}
        out.append({"price_per_person": round(total / adults, 2), "currency": EUR,
                    "airline": _airline(it),
                    "summary": join_legs(_leg(outbound), _leg(it.get("inbound"))),
                    "departure_iata": outbound.get("from") or departure_iata,
                    "deeplink": safe_link(it.get("bookingUrl"), ("kiwi.com",)),
                    "pricing_id": None, "provider": NAME})
    return out


class Kiwi(Adapter):
    name = NAME
    capabilities = frozenset({"search_flights"})
    tools = frozenset({SEARCH})
    # manifest_hash() of the tools/list approved by the Security Gatekeeper (2026-12-06; raw
    # response sha256 e1ee126118f82c60…, verified identical when this pin was computed).
    manifest_sha256 = "dfe683d4910ca4415b2dfe2a710c0031b6adb2d11466f5b8b97f06a5593b5679"

    def server(self, settings) -> dict | None:
        return {"transport": "http", "url": "https://mcp.kiwi.com", "user_agent": "travel-agent"}

    async def search_flights(self, call, q: SearchQuery) -> list[dict]:
        jobs = []
        for date_from, date_to in q.slots:
            if not (departure := _ddmmyyyy(date_from)):
                continue
            for origin in q.origins:
                args = {"flyFrom": origin, "flyTo": q.dest["iata"], "departureDate": departure,
                        "adults": q.adults, "currency": EUR, "locale": "it"}
                if ret := _ddmmyyyy(date_to):
                    args["returnDate"] = ret
                jobs.append((date_from, date_to, origin, call(SEARCH, args)))
        raws = await asyncio.gather(*(j[-1] for j in jobs))
        out = []
        for (date_from, date_to, origin, _), raw in zip(jobs, raws):
            for o in normalize_flights(raw, q.adults, origin):
                o["date_from"], o["date_to"] = date_from, date_to
                out.append(o)
        return out
