from app.agent.nodes.search_nodes import run_search


async def flight_node(state, providers=None) -> dict:
    """Flights for every destination from every provider with search_flights."""
    offers, failures = await run_search(state, providers, "search_flights")
    return {"flights": offers, "failures": failures}
