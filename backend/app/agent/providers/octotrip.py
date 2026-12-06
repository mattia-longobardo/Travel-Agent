"""OctoTrip rental-cars adapter (remote MCP 1.30.0, closed source): the cheapest car at the
destination for the trip dates.

Security Gatekeeper conditions: only ``search``; only place, dates and times are sent (the
driver age is never sent, the server default 30 applies); the booking links are affiliate
links and the card marks them as such; tools/list is pinned by hash.
"""
import json

from app.agent.currency import EUR
from app.agent.price import parse_price
from app.agent.providers.base import Adapter, SearchQuery, safe_link

NAME = "octotrip"
SEARCH = "search"


def cheapest_car(raw: str) -> dict | None:
    try:
        data = json.loads(raw)
    except Exception:
        return None
    best = None
    for car in (data.get("results") if isinstance(data, dict) else None) or []:
        if not isinstance(car, dict) or str(car.get("currency") or "").upper() != EUR:
            continue
        total, url = parse_price(car.get("price")), safe_link(car.get("booking_url"), ("octotrip.app",))
        if total is None or url is None:
            continue
        if best is None or total < best["price_total"]:
            best = {"price_total": round(total, 2),
                    "price_per_day": parse_price(car.get("price_per_day")),
                    "name": car.get("name"), "vendor": car.get("vendor"),
                    "category": car.get("category"), "url": url,
                    # Shown as an affiliate link; OctoTrip may earn a commission.
                    "affiliate": True,
                    "provider": NAME}
    return best


class OctoTrip(Adapter):
    name = NAME
    capabilities = frozenset({"enrich"})
    tools = frozenset({SEARCH})
    # manifest_hash() of the tools/list approved by the Security Gatekeeper (2026-12-06; raw
    # response sha256 896bc4d9c2f43d68…, verified identical when this pin was computed).
    manifest_sha256 = "02ae3fcea1af7002275d5fde221da68e5ce8feae03b7d03dbe407f28a22cc3ff"

    def server(self, settings) -> dict | None:
        # The default python-httpx User-Agent is refused with 403 ("ua_blocked").
        return {"transport": "http", "url": "https://mcp.octotrip.app/rental-cars/mcp",
                "user_agent": "travel-agent"}

    async def enrich(self, call, q: SearchQuery) -> dict:
        date_from, date_to = q.slots[0]
        if not (date_from and date_to):
            return {}
        # Pick up at the arrival airport when the trip flies, else in the destination town.
        location = q.dest.get("iata") if q.origins else q.dest.get("name")
        if not location:
            return {}
        car = cheapest_car(await call(SEARCH, {
            "location": location, "pickup_date": date_from, "dropoff_date": date_to,
            "pickup_time": "12:00", "dropoff_time": "12:00", "currency": EUR, "language": "it"}))
        return {"car_rental": car} if car else {}
