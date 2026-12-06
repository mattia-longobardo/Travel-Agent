"""Deterministic redirects: allowlisted public lastminute property pages and click-time checkout."""
from fastapi import APIRouter, Depends, Query
from fastapi.responses import RedirectResponse

from app.agent.checkout import mint_link, safe_lastminute_url
from app.agent.links import HOTEL_FALLBACK_URL
from app.deps import get_current_user, get_mcp
from app.property_urls import safe_public_property_url

router = APIRouter(prefix="/api/go", tags=["go"])

_DEFAULT = HOTEL_FALLBACK_URL


def _safe_property_url(url: str | None) -> str | None:
    """Allow only public ``/hotel/..._hid-ID`` pages; ``/s/tsx`` is a sales funnel."""
    return safe_public_property_url(url)


@router.get("/hotel")
async def go_hotel(property_url: str = Query("")):
    # No checkout fallback: either the details page carries an exact public provider URL or the
    # user lands on the provider's safe hotel section.
    return RedirectResponse(_safe_property_url(property_url) or _DEFAULT, status_code=302)


@router.get("/checkout", dependencies=[Depends(get_current_user)])
async def go_checkout(
    pricing_id: str = Query(""), rate_id: str = Query(""),
    search_id: str = Query(""), hotel_id: str = Query(""),
    date_from: str = Query(""), date_to: str = Query(""),
    fallback: str = Query(""),
):
    """Create the lastminute cart only now, on the user's click (login required: each call
    creates a real cart). Any failure redirects to the card's fallback lastminute page."""
    ids = {"_pricing_id": pricing_id, "_rate_id": rate_id, "date_from": date_from,
           "date_to": date_to, "_search_id": search_id if search_id.isdigit() else None,
           "_hotel_internal_id": hotel_id if hotel_id.isdigit() else None}
    url = safe_lastminute_url(await mint_link(get_mcp(), ids))
    return RedirectResponse(url or safe_lastminute_url(fallback) or _DEFAULT, status_code=302)
