"""Shared body of the flight, hotel and package nodes: one SearchQuery per destination, sent to
every provider with the capability (app/agent/providers)."""
from app.agent.accommodation import requested_accommodation_kinds
from app.agent.price import parse_price
from app.agent.providers.base import SearchQuery
from app.agent.slots import slots_for_state


# From this category up, homes are not searched unless the user asked only for homes: they
# have no star classification, so they cannot meet the filter.
HOMES_MIN_STARS_CUTOFF = 4


def min_stars_of(state) -> int | None:
    value = parse_price(state.get("min_stars"))
    return int(value) if value else None


def query_for(state, dest: dict) -> SearchQuery:
    min_stars = min_stars_of(state)
    kinds = requested_accommodation_kinds(state.get("accommodation_type"))
    if len(kinds) > 1 and min_stars and min_stars >= HOMES_MIN_STARS_CUTOFF:
        kinds = ["hotel"]
    return SearchQuery(
        dest=dest, slots=tuple(slots_for_state(state)),
        origins=tuple(state.get("origin_iata") or ["MXP"]),
        adults=state.get("adults", 1) or 1,
        kinds=tuple(kinds),
        area=(state.get("accommodation_area") or "").strip(),
        min_stars=min_stars,
        preferred=tuple(state.get("preferred_hotels") or ()))


async def run_search(state, providers, capability: str) -> tuple[dict[str, list[dict]], list[dict]]:
    """Offers per destination iata, and the providers that failed (ProviderError dicts)."""
    out: dict[str, list[dict]] = {}
    if providers is None:
        return out, []
    destinations = state.get("destinations", [])
    results, failures = await providers.search(capability, [query_for(state, d) for d in destinations])
    for dest, per_provider in zip(destinations, results):
        out[dest["iata"]] = [offer for offers in per_provider for offer in offers]
    return out, failures
