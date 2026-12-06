"""Trivago adapter (remote MCP v0.6.0, closed source): hotel and home prices across OTAs.

Security Gatekeeper conditions: only the 3 ``trivago-*`` tools; the ``ui://`` widget and the
"system_message" formatting instructions are ignored (only structuredContent.accommodations
is read, never shown to the LLM); ``country``/``language``/``currency`` are fixed to IT,
IT_IT, EUR, never the user's position; tools/list is pinned by hash.
"""
import asyncio
import json
import re

from app.agent.currency import EUR
from app.agent.price import parse_price
from app.agent.providers.base import Adapter, SearchQuery, safe_link

NAME = "trivago"
SEARCH = "trivago-accommodation-search"
MARKET = {"country": "IT", "language": "IT_IT", "currency": EUR}
_KM = re.compile(r"(\d+(?:[.,]\d+)?)\s*km")


def _kind(item: dict) -> str:
    # trivago gives hotel_rating 0 to apartments, holiday homes and other non-hotel stays.
    return "hotel" if (parse_price(item.get("hotel_rating")) or 0) > 0 else "home"


def _cheapest_deal(item: dict) -> tuple[float | None, dict]:
    best, best_deal = None, {}
    for deal in item.get("deals") or []:
        if not isinstance(deal, dict) or str(deal.get("currency") or EUR).upper() != EUR:
            continue
        price = parse_price(deal.get("price_per_stay"))
        if price is not None and (best is None or price < best):
            best, best_deal = price, deal
    return best, best_deal


def normalize_stays(raw: str, adults: int = 1, kinds=("hotel",), min_stars: int | None = None,
                    preferred=()) -> list[dict]:
    """trivago's ``price_per_stay`` is the TOTAL of the stay for the party; divide by adults.
    Ratings are on a 0-10 scale; lastminute uses 0-100, so they are multiplied by 10."""
    adults = max(adults or 1, 1)
    try:
        data = json.loads(raw)
    except Exception:
        return []
    items = data.get("accommodations") if isinstance(data, dict) else None
    out = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        kind = _kind(it)
        stars = int(parse_price(it.get("hotel_rating")) or 0) or None
        if kind not in kinds or (kind == "hotel" and min_stars and (stars or 0) < min_stars):
            continue
        total, deal = _cheapest_deal(it)
        if total is None:
            continue
        rating = parse_price(it.get("review_rating"))
        km = _KM.search(str(it.get("distance") or ""))
        attributes = {a.get("id") for a in deal.get("price_attributes") or [] if isinstance(a, dict)}
        out.append({"price_per_person": round(total / adults, 2), "currency": EUR,
                    "name": it.get("accommodation_name"), "stars": stars,
                    "rating": round(rating * 10) if rating is not None else None,
                    "hotel_reviews": int(parse_price(it.get("review_count")) or 0) or None,
                    "hotel_distance_km": parse_price(km.group(1)) if km else None,
                    "hotel_facilities": [f.strip() for f in str(it.get("top_amenities") or "").split(",")
                                         if f.strip()],
                    "hotel_cancellable": True if "freeCancellation" in attributes else None,
                    "image_url": safe_link(it.get("main_image"), ("trivago.com",)),
                    "accommodation_kind": kind,
                    "deeplink": safe_link(deal.get("deal_url"), ("trivago.it", "trivago.com")),
                    "advertiser": deal.get("advertiser"),
                    "search_id": None, "lm_dest_code": None, "hotel_internal_id": None,
                    "provider": NAME})
    if preferred:
        names = [p.lower().strip() for p in preferred if p.strip()]
        matched = [h for h in out if any(n in (h["name"] or "").lower() for n in names)]
        if matched:
            return matched
    return out


class Trivago(Adapter):
    name = NAME
    capabilities = frozenset({"search_stays"})
    tools = frozenset({SEARCH, "trivago-accommodation-radius-search",
                       "trivago-destination-price-trends"})
    # manifest_hash() of the tools/list approved by the Security Gatekeeper (2026-12-06; raw
    # response sha256 d25d9d439ba90ff5…, verified identical when this pin was computed).
    manifest_sha256 = "facce8fffe98e9757050dc5faca536cb84bfc7a31d10c8f2fd71c97c2ab8b59b"
    structured = True

    def server(self, settings) -> dict | None:
        return {"transport": "http", "url": "https://mcp.trivago.com/mcp",
                "user_agent": "travel-agent"}

    async def search_stays(self, call, q: SearchQuery) -> list[dict]:
        # shortcut: with a requested area the results are not validated against it (trivago has
        # no area id; the radius search needs coordinates we do not have), so the provider is
        # skipped; add it with a geocoded radius search if areas become common.
        if q.area:
            return []
        rooms = max(1, (q.adults + 1) // 2)
        jobs = []
        for date_from, date_to in q.slots:
            if not date_to:
                continue
            jobs.append((date_from, date_to, call(SEARCH, {
                "query": q.dest.get("name") or q.dest["iata"], "arrival": date_from,
                "departure": date_to, "adults": q.adults, "rooms": rooms, **MARKET})))
        raws = await asyncio.gather(*(j[-1] for j in jobs))
        out = []
        for (date_from, date_to, _), raw in zip(jobs, raws):
            for o in normalize_stays(raw, q.adults, q.kinds, q.min_stars, q.preferred):
                o["date_from"], o["date_to"] = date_from, date_to
                out.append(o)
        return out
