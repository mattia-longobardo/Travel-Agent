"""lastminute checkout links, minted only when the user clicks.

``create_cart`` creates a real cart on lastminute, so the presenter no longer mints a link per
card: it emits an internal ``/api/go/checkout`` URL that carries the ids and a safe fallback,
and the go router mints the link on click (``mint_link``).

``call`` is ``ProviderRegistry.direct("lastminute")``: allowlisted tool names, the provider's
concurrency limit and circuit breaker, no cache (None when lastminute is off).
"""
import asyncio
import json
import logging
from urllib.parse import urlencode, urlparse

from app.agent.links import italian_storefront_url
from app.agent.providers.lastminute import (
    CREATE_CART, CREATE_CHECKOUT_LINK, SELECT_HOTEL, flight_details_summary,
)

log = logging.getLogger(__name__)

MINT_TIMEOUT = 12.0  # seconds; a slow/hung chain degrades to the fallback link

_LM_HOSTS = ("lastminute.com", "lastminute.ie")


def safe_lastminute_url(url: str | None) -> str | None:
    """Only an https lastminute URL may be a redirect target (no open redirect)."""
    if not isinstance(url, str):
        return None
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not any(host == h or host.endswith("." + h) for h in _LM_HOSTS):
        return None
    return url


def _first_dict(raw: str) -> dict:
    data = json.loads(raw)
    if isinstance(data, list) and data:
        data = data[0]
    return data if isinstance(data, dict) else {}


async def resolve_ids(call, card, needs_flight_details: bool = False
                      ) -> tuple[str | None, str | None, str | None]:
    """Resolve (pricing_id, rate_id) and, when asked, exact-package flight details.

    ``select_hotel_options`` is read-only (no cart). It runs when the ids are missing or the
    package needs flight details; no separate flight search is consulted, so unrelated
    itineraries can never be combined with the package.
    """
    pid, rid = card.get("_pricing_id"), card.get("_rate_id")
    if pid and rid and not needs_flight_details:
        return str(pid), str(rid), None
    sid, hid = card.get("_search_id"), card.get("_hotel_internal_id")
    if not (call and sid and hid and card.get("date_from") and card.get("date_to")):
        return (str(pid) if pid else None, str(rid) if rid else None, None)
    try:
        data = _first_dict(await call(SELECT_HOTEL, {
            "search_id": int(sid), "hotel_internal_id": int(hid),
            "date_from": card["date_from"], "date_to": card["date_to"]}))
        if not data:
            raise ValueError("invalid select_hotel_options payload")
        rooms = data.get("room_options") or []
        rid = rid or (rooms[0].get("rate_id") if rooms else None)
        pid = pid or data.get("pricing_id")
        enriched = None
        if needs_flight_details:
            enriched = flight_details_summary(data.get("flight_details")) or flight_details_summary(data)
        return (str(pid) if pid else None, str(rid) if rid else None, enriched)
    except Exception:
        log.warning("select_hotel_options failed", exc_info=True)
    return (str(pid) if pid else None, str(rid) if rid else None, None)


async def generate_link(call, pricing_id, rate_id) -> str | None:
    """Checkout URL for a room rate: create_cart, then create_checkout_link. None on failure."""
    try:
        cart = _first_dict(await call(CREATE_CART, {
            "pricing_id": pricing_id, "rate_id": rate_id, "lang": "it"}))
        if not cart.get("cart_id"):
            return None
        link = _first_dict(await call(CREATE_CHECKOUT_LINK,
                                      {"cart_id": str(cart["cart_id"])}))
        url = link.get("checkout_url")
        # Only an https link reaches the redirect.
        return italian_storefront_url(url) if isinstance(url, str) and url.startswith("https://") else None
    except Exception:
        log.warning("checkout link failed", exc_info=True)
        return None


async def mint_link(call, ids: dict) -> str | None:
    """resolve → create_cart → create_checkout_link within MINT_TIMEOUT; None on failure."""
    if not call:
        return None
    try:
        async with asyncio.timeout(MINT_TIMEOUT):
            pid, rid, _ = await resolve_ids(call, ids)
            return await generate_link(call, pid, rid) if pid and rid else None
    except Exception:  # incl. TimeoutError
        log.warning("checkout mint failed", exc_info=True)
        return None


def checkout_path(card, fallback: str, pricing_id=None, rate_id=None) -> str | None:
    """Internal click-time checkout URL, or None when the card has no ids to mint from."""
    params = {
        "pricing_id": pricing_id or card.get("_pricing_id"),
        "rate_id": rate_id or card.get("_rate_id"),
        "search_id": card.get("_search_id"),
        "hotel_id": card.get("_hotel_internal_id"),
        "date_from": card.get("date_from"),
        "date_to": card.get("date_to"),
    }
    has_rate = params["pricing_id"] and params["rate_id"]
    has_hotel = all(params[k] for k in ("search_id", "hotel_id", "date_from", "date_to"))
    if not (has_rate or has_hotel):
        return None
    query = {k: str(v) for k, v in params.items() if v not in (None, "")}
    query["fallback"] = fallback
    return f"/api/go/checkout?{urlencode(query)}"
