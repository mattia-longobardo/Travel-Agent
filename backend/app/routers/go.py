"""Deterministic redirects: allowlisted public lastminute property pages and click-time checkout."""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse

from app.agent.checkout import mint_link, safe_lastminute_url
from app.agent.links import HOTEL_FALLBACK_URL
from app.deps import get_current_user, get_providers
from app.models import User
from app.property_urls import safe_public_property_url
from app.redis_client import get_redis

router = APIRouter(prefix="/api/go", tags=["go"])

_DEFAULT = HOTEL_FALLBACK_URL
CHECKOUT_LIMIT = 10  # real carts per user per window
CHECKOUT_WINDOW = 60  # seconds


def _safe_property_url(url: str | None) -> str | None:
    """Allow only public ``/hotel/..._hid-ID`` pages; ``/s/tsx`` is a sales funnel."""
    return safe_public_property_url(url)


@router.get("/hotel")
async def go_hotel(property_url: str = Query("")):
    # No checkout fallback: either the details page carries an exact public provider URL or the
    # user lands on the provider's safe hotel section.
    return RedirectResponse(_safe_property_url(property_url) or _DEFAULT, status_code=302)


async def _check_checkout_rate(redis, user_id: int) -> None:
    key = f"travel:go_checkout:{user_id}"
    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, CHECKOUT_WINDOW)
    if count > CHECKOUT_LIMIT:
        raise HTTPException(429, "Too many checkout links, retry in a minute")


@router.get("/checkout")
async def go_checkout(
    request: Request,
    user: User = Depends(get_current_user),
    redis=Depends(get_redis),
    pricing_id: str = Query(""), rate_id: str = Query(""),
    search_id: str = Query(""), hotel_id: str = Query(""),
    date_from: str = Query(""), date_to: str = Query(""),
    fallback: str = Query(""),
):
    """Create the lastminute cart only now, on the user's click (login required: each call
    creates a real cart). Any failure redirects to the card's fallback lastminute page."""
    # A GET with side effects: refuse top-level navigations started by another site (CSRF).
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Cross-site request refused")
    await _check_checkout_rate(redis, user.id)
    ids = {"_pricing_id": pricing_id, "_rate_id": rate_id, "date_from": date_from,
           "date_to": date_to, "_search_id": search_id if search_id.isdigit() else None,
           "_hotel_internal_id": hotel_id if hotel_id.isdigit() else None}
    url = safe_lastminute_url(await mint_link(get_providers().direct("lastminute"), ids))
    return RedirectResponse(url or safe_lastminute_url(fallback) or _DEFAULT, status_code=302)
