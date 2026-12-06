from app.agent.nodes.search_nodes import run_search


async def hotel_node(state, providers=None) -> dict:
    """Stays (hotels and homes) for every destination from every provider with search_stays."""
    offers, failures = await run_search(state, providers, "search_stays")
    return {"hotels": offers, "failures": failures}
