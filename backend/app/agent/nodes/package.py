from app.agent.nodes.search_nodes import run_search


async def package_node(state, providers=None) -> dict:
    """Flight + hotel packages for every destination from every provider with search_packages."""
    offers, failures = await run_search(state, providers, "search_packages")
    return {"packages": offers, "failures": failures}
