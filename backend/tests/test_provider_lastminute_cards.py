"""Golden cards: the search pipeline (flight, hotel, package, optimizer, presenter) on real
recorded lastminute responses gives the cards in cards.json, plus only the provider labels.
cards.json is the v0.2 output, updated when lastminute's package search was removed and the
cards within the budget were ranked by quality: change it only for an intended change."""
import json
from pathlib import Path

import pytest

from app.agent.nodes.flight import flight_node
from app.agent.nodes.hotel import hotel_node
from app.agent.nodes.optimizer import optimizer_node
from app.agent.nodes.package import package_node
from app.agent.nodes.presenter import presenter_node
from app.agent.providers import ProviderRegistry
from app.agent.search import set_search_cache
from app.agent.search_cache import SearchCache

FX = Path(__file__).parent / "fixtures" / "mcp" / "lastminute"
NEW_FIELDS = {"flight_provider", "hotel_provider", "hotel_advertiser", "over_budget"}
BASE = {"destinations": [{"name": "Barcellona", "iata": "BCN"}], "origin_iata": ["MXP"],
        "date_from": "2027-02-12", "date_to": "2027-02-15", "adults": 2, "budget_per_person": 400}
SCENARIOS = {"flight_hotel": {}, "flight_only": {"search_mode": "flight_only"},
             "hotel_area": {"search_mode": "hotel_only", "accommodation_area": "Eixample"},
             "home": {"accommodation_type": "both"}}


class FixtureMcp:
    async def call_tool(self, name, args):
        return (FX / f"{name.split('__', 1)[1]}.json").read_text()


class LLM:
    async def complete_text(self, system, user):
        return "riassunto"


@pytest.fixture(autouse=True)
def no_cache():
    set_search_cache(SearchCache(None, 0))
    yield
    set_search_cache(None)


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", SCENARIOS)
async def test_lastminute_cards_unchanged(scenario):
    expected = json.loads((FX / "cards.json").read_text())[scenario]
    mcp = FixtureMcp()
    reg = ProviderRegistry(mcp, only=("lastminute",))
    state = {**BASE, **SCENARIOS[scenario]}
    for node in (flight_node, hotel_node, package_node):
        state.update(await node(state, reg))
    state.update(await optimizer_node(state))
    cards = (await presenter_node(state, LLM(), mcp, reg))["ranked"]
    assert expected
    assert [{k: v for k, v in c.items() if k not in NEW_FIELDS} for c in cards] == expected
    for c in cards:
        assert {c.get(k) for k in ("flight_provider", "hotel_provider") if k in c} == {"lastminute"}
