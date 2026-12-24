"""lastminute.com adapter: tools, arguments and parsing of the lastminute MCP.

Query -> lastminute tool -> Offer. Prices are converted to EUR per person (lastminute returns
the TOTAL for the party); ``search_id`` / ``hotel_internal_id`` / ``pricing_id`` / ``rate_id``
are the opaque ids that the checkout (app/agent/checkout.py) and the property page use.
"""
import asyncio
import json
import re
import unicodedata
from collections.abc import Mapping
from datetime import datetime

from app.agent.accommodation import ACCOMMODATION_FILTERS
from app.agent.currency import EUR, is_eur_offer
from app.agent.identity import extract_destination_code, extract_hotel_id, extract_search_id
from app.agent.media import first_image
from app.agent.price import parse_price
from app.agent.providers.base import Adapter, SearchQuery, safe_link
from app.agent.providers.flights_common import join_legs, leg_text

NAME = "lastminute"
SEARCH_FLIGHTS = "search_flights"
SEARCH_HOTELS = "search_only_hotel"
RESOLVE_DESTINATION = "resolve_destination_id"
SELECT_HOTEL = "select_hotel_options"
CREATE_CART = "create_cart"
CREATE_CHECKOUT_LINK = "create_checkout_link"

# --- flights

def _parse_flights(raw: str) -> tuple[object, list[dict]]:
    try:
        data = json.loads(raw)
    except Exception:
        return None, []
    if isinstance(data, dict):
        items = data.get("flights") or data.get("results") or []
        return data, (items if isinstance(items, list) else [])
    return data, (data if isinstance(data, list) else [])

def _total(item: dict) -> float | None:
    if item.get("total_price") is not None:  # current schema: EUR, total for the party
        return parse_price(item["total_price"])
    if item.get("price_amount") is not None:
        v = parse_price(item["price_amount"])
        return round(v / 100, 2) if v is not None else None
    if item.get("price_cents") is not None:
        v = parse_price(item["price_cents"])
        return round(v / 100, 2) if v is not None else None
    return parse_price(item.get("price"))

def normalize_flights(raw: str, adults: int = 1, departure_iata: str | None = None) -> list[dict]:
    """lastminute returns the flight price as the TOTAL for the party; divide by adults.

    ``departure_iata`` (when given) tags each offer with the origin it was searched from, so
    the optimizer can pick the cheapest origin and carry it onto the card.
    """
    adults = max(adults or 1, 1)
    data, items = _parse_flights(raw)
    out = []
    for it in items:
        if not is_eur_offer(it, data):
            continue
        total = _total(it)
        pp = round(total / adults, 2) if total is not None else None
        summary = it.get("summary") or it.get("outbound") or ""
        if it.get("return"):
            summary = f"{summary} | {it['return']}".strip(" |")
        legs = [leg for leg in it.get("legs") or [] if isinstance(leg, dict)]
        if not summary and legs:  # current schema: structured legs
            summary = join_legs(*(leg_text(leg.get("from"), leg.get("to"), leg.get("departure"),
                                           leg.get("arrival")) for leg in legs))
        airlines = it.get("airlines")
        airline = it.get("airline") or it.get("carrier") or (
            " / ".join(a for a in airlines if isinstance(a, str)) or None
            if isinstance(airlines, list) else None)
        out.append({"price_per_person": pp,
                    "currency": EUR,
                    "airline": airline,
                    "summary": summary,
                    "departure_iata": departure_iata,
                    "deeplink": it.get("deeplink") or safe_link(it.get("website_link"),
                                                                ("lastminute.com",)),
                    "pricing_id": it.get("pricing_id") or it.get("carrier_id")})
    return [f for f in out if f["price_per_person"] is not None]

# --- stays

# The tool returns 5 stays by default (max 20). Ask for the maximum so the optimizer can rank by
# quality, and so an area search (city search + validation against the property details) has
# enough candidates. AREA_DETAIL_LIMIT bounds the extra detail calls and the latency.
MAX_RESULTS = 20
AREA_DETAIL_LIMIT = 12

def _parse_hotels(raw: str) -> tuple[object, list[dict]]:
    """Return (top-level object, product items). The top-level ``search_id`` is needed to
    later mint a booking link via select_hotel_options -> create_cart -> create_checkout_link."""
    try:
        data = json.loads(raw)
    except Exception:
        return None, []
    if isinstance(data, dict):
        items = data.get("products_summary") or data.get("results") or data.get("hotels") or []
        return data, (items if isinstance(items, list) else [])
    return data, (data if isinstance(data, list) else [])

def _name_matches(name: str | None, preferred: list[str]) -> bool:
    n = (name or "").lower()
    return any(p.lower().strip() in n for p in preferred if p.strip())


def _plain(value: str | None) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(ch for ch in value if not unicodedata.combining(ch)).casefold()
    return " ".join(re.findall(r"[a-z0-9]+", value))


def _resolved_destination_id(raw: str, requested_name: str | None = None) -> str | None:
    """Extract an exact lastminute destination id from resolve_destination_id output."""
    try:
        data = json.loads(raw)
    except Exception:
        return None
    if isinstance(data, list) and data:
        data = data[0]
    if not isinstance(data, dict):
        return None
    if data.get("success"):
        destination_id = data.get("id") or data.get("destination_id")
        return str(destination_id) if destination_id not in (None, "") else None

    # The provider often returns an exact textual match under ``suggestions`` while setting
    # success=false (for example Roma -> the first suggestion named Roma). Accept only a name
    # equal to the requested place; never silently turn "Trastevere, Roma" into all of Roma.
    requested = _plain(requested_name)
    requested_area = _plain((requested_name or "").split(",", 1)[0])
    targets = {value for value in (requested, requested_area) if value}
    for suggestion in data.get("suggestions") or []:
        if not isinstance(suggestion, dict) or _plain(suggestion.get("name")) not in targets:
            continue
        destination_id = suggestion.get("id") or suggestion.get("destination_id")
        if destination_id not in (None, ""):
            return str(destination_id)
    return None

async def _resolve_area(call, area: str, city: str | None) -> str | None:
    """Resolve a requested stay area, using the city to disambiguate repeated area names.

    lastminute's resolver accepts destination names rather than arbitrary coordinates. Many
    tourism areas (for example Costa Adeje) are destinations in their own right; a second
    area+city query covers ambiguous names when the source supports that form. If neither is
    resolved, the caller retains the original city/IATA search instead of failing the run.
    """
    queries = []
    if city and city.strip().lower() not in area.strip().lower():
        # Disambiguate repeated area names (for example "Centro storico") with the city first.
        queries.append(f"{area.strip()}, {city.strip()}")
    queries.append(area.strip())
    for query in queries:
        raw = await call(RESOLVE_DESTINATION, {"lang": "it", "city_name": query})
        resolved = _resolved_destination_id(raw, query)
        if resolved:
            return resolved
    return None

_AREA_STOPWORDS = {"zona", "quartiere", "rione", "district", "area", "centro", "city"}


def _area_terms(area: str, city: str | None) -> list[str]:
    city_terms = set(_plain(city).split())
    terms = [part for part in _plain(area).split()
             if part not in _AREA_STOPWORDS and part not in city_terms and len(part) > 2]
    # "centro storico" must still retain a useful token after dropping the generic "centro".
    return terms or [part for part in _plain(area).split() if len(part) > 2]


def _matches_area(text: str | None, area: str, city: str | None) -> bool:
    haystack = _plain(text)
    terms = _area_terms(area, city)
    return bool(haystack and terms and all(term in haystack for term in terms))


def _property_detail_text(raw: str) -> str:
    try:
        data = json.loads(raw)
    except Exception:
        return ""
    if isinstance(data, list) and data:
        data = data[0]
    if not isinstance(data, dict):
        return ""
    hotel = data.get("hotel") or {}
    if not isinstance(hotel, dict):
        return ""
    return " ".join(str(hotel.get(key) or "") for key in ("name", "address", "description"))

def hotel_stars_filter(min_stars) -> str | None:
    """The ``hotel_stars`` argument for a minimum category ("4" -> "4,5"), None for no filter."""
    try:
        low = int(min_stars or 0)
    except (TypeError, ValueError):
        return None
    return ",".join(str(n) for n in range(low, 6)) if 1 <= low <= 5 else None


def normalize_hotels(raw: str, adults: int = 1, min_stars: int | None = None,
                     preferred=None) -> list[dict]:
    """lastminute returns the hotel price as the TOTAL for the stay/room; divide by adults.

    When ``preferred`` names are given and at least one offer matches, keep ONLY the matches
    (the user named a specific hotel); otherwise keep the full list — never empty on a miss."""
    preferred = preferred or []
    adults = max(adults or 1, 1)
    data, items = _parse_hotels(raw)
    out = []
    for it in items:
        if not is_eur_offer(it, data):
            continue
        stars = it.get("stars") or it.get("category")
        if min_stars and (stars or 0) < min_stars:
            continue
        total = parse_price(it.get("price_total"))
        if total is None and it.get("price") is not None:
            total = parse_price(it.get("price"))  # legacy/per-person field
        pp = round(total / adults, 2) if total is not None else None
        out.append({"price_per_person": pp,
                    "currency": EUR,
                    "name": it.get("name"),
                    "stars": stars,
                    "rating": it.get("rating"),
                    "hotel_reviews": it.get("reviews"),
                    "hotel_distance_km": it.get("distance_km"),
                    "hotel_facilities": [value.strip() for value in (it.get("facilities") or [])
                                         if isinstance(value, str) and value.strip()],
                    # Preserve False: it means the displayed rate is explicitly non-cancellable.
                    "hotel_cancellable": it.get("cancellable"),
                    "image_url": first_image(it),
                    "search_id": extract_search_id(data, it),
                    "lm_dest_code": extract_destination_code(data, it),
                    "hotel_internal_id": extract_hotel_id(it, allow_item_id=True)})
    out = [h for h in out if h["price_per_person"] is not None]
    if preferred:
        matched = [h for h in out if _name_matches(h["name"], preferred)]
        if matched:        # only filter when it actually matches something
            return matched
    return out

# --- packages

_TIME = re.compile(r"\b(?:[01]?\d|2[0-3]):[0-5]\d\b")
_IATA = re.compile(r"\b[A-Z]{3}\b")
_ARROW = re.compile(r"→|->")
_SEGMENT_BREAK = re.compile(r"[|·;\n]")
_DURATION_WORD = re.compile(r"\b(?:durata|duration|durée|dauer)\b", re.I)
_DEPARTURE_WORD = re.compile(r"\b(?:partenza|departure|departing|decollo)\b", re.I)
_ARRIVAL_WORD = re.compile(r"\b(?:arrivo|arrival|arriving|atterraggio)\b", re.I)


def _segment_before(value: str, position: int) -> str:
    prefix = value[:position]
    breaks = list(_SEGMENT_BREAK.finditer(prefix))
    return prefix[breaks[-1].end():] if breaks else prefix


def _segment_after(value: str, position: int) -> str:
    suffix = value[position:]
    boundary = _SEGMENT_BREAK.search(suffix)
    return suffix[:boundary.start()] if boundary else suffix


def _time_is_duration(segment: str, match: re.Match) -> bool:
    return bool(_DURATION_WORD.search(segment[max(0, match.start() - 18):match.start()]))


def flight_summary_has_times(value: str | None) -> bool:
    """Return true only for a real leg with a departure time and an arrival time.

    Counting timestamps is unsafe: a departure plus a duration, or two departure times, would
    suppress the exact-package enrichment. Accept an explicit route arrow with a non-duration
    time on each side, or unambiguous departure/arrival wording.
    """
    if not isinstance(value, str) or not value.strip():
        return False
    for arrow in _ARROW.finditer(value):
        left = _segment_before(value, arrow.start())
        right = _segment_after(value, arrow.end())
        left_times = list(_TIME.finditer(left))
        right_time = _TIME.search(right)
        if not left_times or right_time is None:
            continue
        left_time = left_times[-1]
        if _time_is_duration(left, left_time) or _time_is_duration(right, right_time):
            continue
        left_prefix = left[max(0, left_time.start() - 28):left_time.start()]
        right_prefix = right[max(0, right_time.start() - 28):right_time.start()]
        # An arrow between two values both labelled as departures/arrivals is not a leg.
        if _ARRIVAL_WORD.search(left_prefix) and not _DEPARTURE_WORD.search(left_prefix):
            continue
        if _DEPARTURE_WORD.search(right_prefix) and not _ARRIVAL_WORD.search(right_prefix):
            continue
        # A bare time range is ambiguous (it may be a duration or opening interval). Require
        # actual route endpoints, or explicit departure/arrival semantics.
        has_route_endpoints = bool(_IATA.search(left) and _IATA.search(right))
        has_endpoint_words = bool(_DEPARTURE_WORD.search(left) and _ARRIVAL_WORD.search(right))
        if not (has_route_endpoints or has_endpoint_words):
            continue
        return True

    # Some providers spell the endpoints out instead of using an arrow.
    departure = _DEPARTURE_WORD.search(value)
    if departure:
        departure_time = _TIME.search(value, departure.end())
        arrival = _ARRIVAL_WORD.search(value, departure_time.end() if departure_time else departure.end())
        arrival_time = _TIME.search(value, arrival.end()) if arrival else None
        if departure_time and arrival and arrival_time:
            return not (_time_is_duration(value, departure_time) or _time_is_duration(value, arrival_time))
    return False


def _date_time(value) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value.strip()
    return parsed.strftime("%d/%m %H:%M")


def _leg_summary(value, label: str) -> str | None:
    if isinstance(value, str) and value.strip():
        return f"{label}: {value.strip()}"
    if not isinstance(value, Mapping):
        return None
    origin = value.get("from") or value.get("origin") or value.get("departure_airport")
    destination = value.get("to") or value.get("destination") or value.get("arrival_airport")
    departure = _date_time(value.get("departure_time") or value.get("departure"))
    arrival = _date_time(value.get("arrival_time") or value.get("arrival"))
    # A structured leg is complete only when both endpoints have a time. Otherwise an
    # outbound departure plus an inbound arrival could misleadingly look like one complete leg.
    if not (departure and arrival):
        return None
    departure_text = " ".join(str(part) for part in (origin, departure) if part)
    arrival_text = " ".join(str(part) for part in (destination, arrival) if part)
    return f"{label}: {departure_text} → {arrival_text}".strip()


def flight_details_summary(value) -> str | None:
    """Format only flight legs actually returned for this exact package selection."""
    if not isinstance(value, Mapping):
        return None
    outbound = _leg_summary(value.get("outbound") or value.get("outward"), "A")
    inbound = _leg_summary(value.get("inbound") or value.get("return"), "R")
    parts = [part for part in (outbound, inbound) if part]
    return " · ".join(parts) if parts else None


def package_flight_summary(item: dict) -> tuple[str, str | None]:
    """Return (display summary, carrier), never a bare carrier name."""
    hotel_flight = item.get("flight") if isinstance(item.get("flight"), Mapping) else {}
    carrier = item.get("carrier") or hotel_flight.get("carrier") or hotel_flight.get("airline")
    explicit = item.get("flight_summary") or item.get("summary") or hotel_flight.get("summary")
    if isinstance(explicit, str) and flight_summary_has_times(explicit):
        return explicit.strip(), str(carrier) if carrier else None
    for details in (item.get("flight_details"), hotel_flight.get("flight_details"), item, hotel_flight):
        summary = flight_details_summary(details)
        if summary and flight_summary_has_times(summary):
            return summary, str(carrier) if carrier else None
    if carrier:
        return f"Orari non disponibili · Compagnia {carrier}", str(carrier)
    if isinstance(explicit, str) and explicit.strip():
        return f"Orari non disponibili · {explicit.strip()}", None
    return "Orari del volo non disponibili", None

def _parse_packages(raw: str) -> tuple[object, list[dict]]:
    """Return (top-level object, product items). The top-level ``search_id`` + each item's
    ``internal_id_hotel`` let the presenter mint a real booking link via
    select_hotel_options -> create_cart -> create_checkout_link."""
    try:
        data = json.loads(raw)
    except Exception:
        return None, []
    if isinstance(data, dict):
        items = data.get("products_summary") or data.get("results") or data.get("packages") or []
        return data, (items if isinstance(items, list) else [])
    return data, (data if isinstance(data, list) else [])

def normalize_packages(raw: str, adults: int = 1,
                       accommodation_kind: str = "hotel") -> list[dict]:
    """lastminute returns the package price as the TOTAL for the party; divide by adults."""
    adults = max(adults or 1, 1)
    data, items = _parse_packages(raw)
    out = []
    for it in items:
        if not is_eur_offer(it, data):
            continue
        total = parse_price(it.get("price_total"))
        if total is None:
            total = parse_price(it.get("total_price"))
        if total is None and it.get("total_price_cents") is not None:
            cents = parse_price(it["total_price_cents"])
            total = cents / 100 if cents is not None else None
        hotel = it.get("hotel") or {}
        facilities = it.get("facilities")
        if not isinstance(facilities, list):
            facilities = hotel.get("facilities") or hotel.get("amenities") or []
        cancellable = it.get("cancellable")
        if cancellable is None:
            cancellable = hotel.get("cancellable")
        flight_summary, flight_carrier = package_flight_summary(it)
        out.append({
            "price_total": round(total, 2) if total is not None else None,
            "price_per_person": round(total / adults, 2) if total is not None else None,
            "currency": EUR,
            "hotel_name": it.get("name") or hotel.get("name"),
            "hotel_stars": it.get("stars") or hotel.get("stars"),
            "hotel_rating": it.get("rating") or hotel.get("rating"),
            "hotel_reviews": it.get("reviews") if it.get("reviews") is not None else hotel.get("reviews"),
            "hotel_distance_km": (it.get("distance_km") if it.get("distance_km") is not None
                                  else hotel.get("distance_km")),
            "hotel_facilities": [value.strip() for value in facilities
                                 if isinstance(value, str) and value.strip()],
            "hotel_cancellable": cancellable,
            "flight_summary": flight_summary,
            "flight_carrier": flight_carrier,
            "image_url": first_image(it),
            "search_id": extract_search_id(data, it),
            "lm_dest_code": extract_destination_code(data, it),
            "hotel_internal_id": extract_hotel_id(it),
            "accommodation_kind": accommodation_kind,
            "pricing_id": it.get("pricing_id"),
            "rate_id": it.get("rate_id"),
        })
    return [p for p in out if p["price_per_person"] is not None]


def _offer(o: dict) -> dict:
    o["provider"] = NAME
    return o


class Lastminute(Adapter):
    name = NAME
    # No search_packages: lastminute removed search_flight_and_hotel_package. The
    # normalize_packages helpers stay for package cards already in checkpoints.
    capabilities = frozenset({"search_flights", "search_stays", "checkout"})
    # Tools Travel-Agent calls. The other lastminute tools are not indexed, so no code path
    # reaches them.
    tools = frozenset({SEARCH_FLIGHTS, SEARCH_HOTELS, RESOLVE_DESTINATION,
                       SELECT_HOTEL, CREATE_CART, CREATE_CHECKOUT_LINK})

    def server(self, settings) -> dict | None:
        if not settings.lastminute_mcp_url:
            return None
        return {"transport": "http", "url": settings.lastminute_mcp_url}

    async def search_flights(self, call, q: SearchQuery) -> list[dict]:
        jobs = []  # (date_from, date_to, origin, coroutine)
        for date_from, date_to in q.slots:
            for origin in q.origins:
                jobs.append((date_from, date_to, origin, call(SEARCH_FLIGHTS, {
                    "departure": origin, "arrival": q.dest["iata"],
                    "start_date": date_from, "end_date": date_to or "", "adults": q.adults,
                    # Force the Italian lastminute storefront. Without this the MCP defaults to
                    # English and emits lastminute.ie deeplinks, which can reopen the offer in
                    # GBP despite an EUR result.
                    "language": "it"})))
        raws = await asyncio.gather(*(j[-1] for j in jobs))
        out = []
        for (date_from, date_to, origin, _), raw in zip(jobs, raws):
            for o in normalize_flights(raw, q.adults, departure_iata=origin):
                o["date_from"], o["date_to"] = date_from, date_to
                out.append(_offer(o))
        return out

    async def search_stays(self, call, q: SearchQuery) -> list[dict]:
        area, dest = q.area, q.dest
        resolved_area = resolved_city = None
        if area:
            resolved_area = await _resolve_area(call, area, dest.get("name"))
            # When the neighbourhood is not a provider destination, resolve the parent city so
            # the broad availability search uses a real lastminute destination id rather than a
            # weak IATA fallback. Results are then validated against name/address/description.
            if not resolved_area:
                resolved_city = await _resolve_area(call, dest.get("name") or dest.get("iata", ""), None)
        # The offers stay keyed by the original IATA so flights and area-specific stays still
        # join in the optimizer. Only the MCP search argument changes to the area id.
        search_destination = resolved_area or resolved_city or dest["iata"]
        area_filter_required = bool(area and not resolved_area)
        city_name = dest.get("name")
        jobs = []  # (date_from, date_to, accommodation_kind, coroutine)
        for date_from, date_to in q.slots:
            for accommodation_kind in q.kinds:
                # lastminute hotel tools require `adults` as a STRING (flights: int).
                args = {"destination": search_destination, "date_from": date_from,
                        "date_to": date_to or "", "adults": str(q.adults), "lang": "it",
                        "accommodation_type": ACCOMMODATION_FILTERS[accommodation_kind],
                        "max_results": MAX_RESULTS}
                if accommodation_kind == "hotel" and (stars := hotel_stars_filter(q.min_stars)):
                    # Server-side filter: the 20 results are all at the requested category, and
                    # a different filter is a different cache key.
                    args["hotel_stars"] = stars
                jobs.append((date_from, date_to, accommodation_kind, call(SEARCH_HOTELS, args)))
        raws = await asyncio.gather(*(j[-1] for j in jobs))
        out: list[dict] = []
        detail_jobs = []  # (offer, coroutine)
        for (date_from, date_to, accommodation_kind, _), raw in zip(jobs, raws):
            # Star ratings apply to hotel/resort results only. Applying them to homes would
            # drop apartments and villas that legitimately have no hotel-star classification.
            min_stars = q.min_stars if accommodation_kind == "hotel" else None
            candidates = normalize_hotels(raw, q.adults, min_stars, list(q.preferred))
            detail_count = 0
            for o in candidates:
                o["date_from"], o["date_to"] = date_from, date_to
                o["accommodation_kind"] = accommodation_kind
                _offer(o)
                if not area_filter_required or _matches_area(o.get("name"), area, city_name):
                    out.append(o)
                    continue
                sid, hid = o.get("search_id"), o.get("hotel_internal_id")
                if sid and hid and detail_count < AREA_DETAIL_LIMIT:
                    try:
                        sid_arg, hid_arg = int(sid), int(hid)
                    except (TypeError, ValueError):
                        continue
                    detail_count += 1
                    detail_jobs.append((o, call(SELECT_HOTEL, {
                        "search_id": sid_arg, "hotel_internal_id": hid_arg,
                        "date_from": date_from, "date_to": date_to,
                    })))
        if detail_jobs:
            detail_raws = await asyncio.gather(*(job[-1] for job in detail_jobs))
            for (offer, _), detail_raw in zip(detail_jobs, detail_raws):
                if _matches_area(_property_detail_text(detail_raw), area, city_name):
                    out.append(offer)
        return out
