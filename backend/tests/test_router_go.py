import pytest

from app.agent.links import HOTEL_FALLBACK_URL
from app.routers import go


@pytest.mark.asyncio
async def test_go_hotel_redirects_only_to_public_provider_property_page():
    public = (
        "https://www.it.lastminute.com/hotel/portogallo/santa-cruz/"
        "dom-pedro-garajau_hid-20344"
    )
    response = await go.go_hotel(property_url=public)
    assert response.status_code == 302
    assert response.headers["location"] == public


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [
    "",
    "http://www.lastminute.com/hotel/italia/roma/example_hid-7",
    "https://evil.example/hotel/italia/roma/example_hid-7",
    "https://lastminute.com.evil.example/hotel/italia/roma/example_hid-7",
    "https://www.lastminute.com/s/tsx/7?pageType=review",
    "https://www.lastminute.com/s/tsx/7?pageType=review&pricingId=SECRET",
    "https://www.lastminute.com/hotel/italia/roma/example",
    "https://www.lastminute.com/hotel/example_hid-7",
    "https://www.lastminute.com/booking/checkout-123",
])
async def test_go_hotel_rejects_non_public_or_checkout_urls(url):
    response = await go.go_hotel(property_url=url)
    assert response.status_code == 302
    assert response.headers["location"] == HOTEL_FALLBACK_URL


def test_safe_property_url_accepts_only_italian_storefront_and_drops_query():
    url = "https://www.it.lastminute.com/hotel/italia/roma/example_hid-7/?tracking=x"
    assert go._safe_property_url(url) == (
        "https://www.it.lastminute.com/hotel/italia/roma/example_hid-7"
    )
    assert go._safe_property_url(
        "https://lastminute.com/hotel/italia/roma/example_hid-7"
    ) is None


@pytest.mark.asyncio
async def test_go_checkout_redirects_to_minted_link(monkeypatch):
    seen = {}

    async def fake_mint(mcp, ids):
        seen.update(ids)
        return "https://secure.lastminute.com/hdp/checkout/carts/C"

    monkeypatch.setattr(go, "mint_link", fake_mint)
    monkeypatch.setattr(go, "get_mcp", lambda: object())
    response = await go.go_checkout(pricing_id="P", rate_id="R", search_id="12", hotel_id="x",
                                    date_from="", date_to="", fallback="")
    assert response.headers["location"] == "https://secure.lastminute.com/hdp/checkout/carts/C"
    assert seen["_pricing_id"] == "P" and seen["_search_id"] == "12"
    assert seen["_hotel_internal_id"] is None  # non-numeric ids are dropped


@pytest.mark.asyncio
@pytest.mark.parametrize("minted,fallback,expected", [
    (None, "https://www.it.lastminute.com/s/tsx/7?a=1", "https://www.it.lastminute.com/s/tsx/7?a=1"),
    (None, "https://evil.example/", HOTEL_FALLBACK_URL),          # no open redirect
    ("https://evil.example/cart", "", HOTEL_FALLBACK_URL),        # minted host is checked too
])
async def test_go_checkout_falls_back_safely(monkeypatch, minted, fallback, expected):
    async def fake_mint(mcp, ids):
        return minted

    monkeypatch.setattr(go, "mint_link", fake_mint)
    monkeypatch.setattr(go, "get_mcp", lambda: object())
    response = await go.go_checkout(pricing_id="P", rate_id="R", search_id="", hotel_id="",
                                    date_from="", date_to="", fallback=fallback)
    assert response.status_code == 302
    assert response.headers["location"] == expected


@pytest.mark.asyncio
async def test_go_checkout_requires_login(app_client):
    response = await app_client.get("/api/go/checkout", params={"pricing_id": "P", "rate_id": "R"})
    assert response.status_code == 401
