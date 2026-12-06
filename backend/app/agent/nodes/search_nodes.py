"""Shared body of the flight, hotel and package nodes: one SearchQuery per destination, sent to
every provider with the capability (app/agent/providers)."""
from app.agent.accommodation import requested_accommodation_kinds
from app.agent.providers.base import SearchQuery
from app.agent.slots import slots_for_state


def query_for(state, dest: dict) -> SearchQuery:
    return SearchQuery(
        dest=dest, slots=tuple(slots_for_state(state)),
        origins=tuple(state.get("origin_iata") or ["MXP"]),
        adults=state.get("adults", 1) or 1,
        kinds=tuple(requested_accommodation_kinds(state.get("accommodation_type"))),
        area=(state.get("accommodation_area") or "").strip(),
        min_stars=state.get("min_stars"),
        preferred=tuple(state.get("preferred_hotels") or ()))


async def run_search(state, providers, capability: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    if providers is None:
        return out
    destinations = state.get("destinations", [])
    results = await providers.search(capability, [query_for(state, d) for d in destinations])
    for dest, per_provider in zip(destinations, results):
        out[dest["iata"]] = [offer for offers in per_provider for offer in offers]
    return out
