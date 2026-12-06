import asyncio
import json

import pytest

from app.agent import checkout
from app.agent.providers import ProviderRegistry


def _direct(mcp):
    """The lastminute caller the app passes to the checkout (registry allowlist and breaker)."""
    return ProviderRegistry(mcp, only=("lastminute",)).direct("lastminute")


class _CartMcp:
    def __init__(self, cart, link, select=None):
        self.cart, self.link, self.select, self.calls = cart, link, select, []

    async def call_tool(self, name, args):
        tool = name.split("__")[-1]
        self.calls.append(tool)
        if tool == "select_hotel_options":
            return json.dumps(self.select)
        if tool == "create_cart":
            if isinstance(self.cart, Exception):
                raise self.cart
            return json.dumps(self.cart)
        return json.dumps(self.link)


@pytest.mark.asyncio
async def test_generate_link_uses_cart_then_checkout():
    mcp = _CartMcp({"cart_id": "C"}, {"cart_id": "C2",
                   "checkout_url": "https://secure.lastminute.com/hdp/checkout/carts/C2"})
    assert await checkout.generate_link(_direct(mcp), "P", "R") == "https://secure.lastminute.com/hdp/checkout/carts/C2"
    assert mcp.calls == ["create_cart", "create_checkout_link"]


@pytest.mark.asyncio
@pytest.mark.parametrize("cart,link", [
    (RuntimeError("cart failed"), {}),                       # MCP error
    ({"success": False}, {}),                                # no cart id: no checkout call
    ({"cart_id": "C"}, {"checkout_url": "javascript:alert(1)"}),  # never a non-https href
    ({"cart_id": "C"}, {"success": False}),
])
async def test_generate_link_returns_none_for_fallback(cart, link):
    assert await checkout.generate_link(_direct(_CartMcp(cart, link)), "P", "R") is None


@pytest.mark.asyncio
async def test_mint_link_resolves_hotel_ids_then_creates_cart():
    mcp = _CartMcp({"cart_id": "C"}, {"checkout_url": "https://secure.lastminute.com/c/C"},
                   select={"pricing_id": "PID", "room_options": [{"rate_id": "RID"}]})
    ids = {"_search_id": "1", "_hotel_internal_id": "7", "date_from": "2026-08-18",
           "date_to": "2026-08-25"}
    assert await checkout.mint_link(_direct(mcp), ids) == "https://secure.lastminute.com/c/C"
    assert mcp.calls == ["select_hotel_options", "create_cart", "create_checkout_link"]


@pytest.mark.asyncio
async def test_mint_link_timeout_returns_none(monkeypatch):
    monkeypatch.setattr(checkout, "MINT_TIMEOUT", 0.05)

    class Hanging:
        async def call_tool(self, name, args):
            await asyncio.sleep(1)

    assert await checkout.mint_link(_direct(Hanging()), {"_pricing_id": "P", "_rate_id": "R"}) is None


def test_checkout_path_needs_ids():
    assert checkout.checkout_path({}, "https://www.it.lastminute.com/flights") is None
    path = checkout.checkout_path({"_pricing_id": "P", "_rate_id": "R"}, "https://x.lastminute.com/a")
    assert path == "/api/go/checkout?pricing_id=P&rate_id=R&fallback=https%3A%2F%2Fx.lastminute.com%2Fa"


@pytest.mark.parametrize("url,ok", [
    ("https://www.it.lastminute.com/s/tsx/7?x=1", True),
    ("https://secure.lastminute.com/hdp/checkout/carts/C", True),
    ("http://www.lastminute.com/hotels", False),
    ("https://lastminute.com.evil.example/", False),
    ("https://evil.example/?lastminute.com", False),
    ("javascript:alert(1)", False),
    ("/api/go/checkout", False),
    (None, False),
])
def test_safe_lastminute_url(url, ok):
    assert checkout.safe_lastminute_url(url) == (url if ok else None)
