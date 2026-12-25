# backend/app/agent/graph.py
from langgraph.graph import StateGraph, END
from app.agent.state import TravelState
from app.agent.nodes.understand import ask_node, understand_node
from app.agent.nodes.plan import choose_node, plan_node
from app.agent.nodes.flight import flight_node
from app.agent.nodes.hotel import hotel_node
from app.agent.nodes.package import package_node
from app.agent.nodes.optimizer import optimizer_node
from app.agent.nodes.presenter import presenter_node

# understand → (ask ↺) → plan → (choose ↺ plan) → flight/hotel/package → optimizer → presenter.
# ask and choose stop the run with interrupt(); the next message resumes them with the answer
# (app/routers/agent.py). A chat reply or a failed understand ends the turn.


def search_fanout(state):
    """The search nodes for the requested mode: hotel-only (incl. overland/no_flight trips)
    skips flight+package, flight-only skips hotel+package, the default compares all three."""
    mode = state.get("search_mode") or "flight_hotel"
    if state.get("no_flight") or mode == "hotel_only":
        return ["hotel"]
    if mode == "flight_only":
        return ["flight"]
    return ["flight", "hotel", "package"]


def after_understand(state):
    if state.get("intent") == "chat":
        return END
    return "ask" if state.get("pending_question") else "plan"


def after_ask(state):
    return "ask" if state.get("pending_question") else "plan"


def after_plan(state):
    if state.get("destinations"):
        return search_fanout(state)
    return "choose" if state.get("scout_candidates") else END


def after_choose(state):
    if state.get("destinations"):
        return search_fanout(state)
    return "choose" if len(state.get("selected_pool") or []) > 5 else "plan"


def build_graph(llm, mcp, checkpointer=None, llm_fast=None, providers=None):
    """``mcp`` serves the lastminute checkout; ``providers`` (ProviderRegistry) the searches
    and the enrichment. Without ``providers`` the searches use lastminute only."""
    llm_fast = llm_fast or llm
    if providers is None and mcp is not None:
        from app.agent.providers import ProviderRegistry
        providers = ProviderRegistry(mcp, only=("lastminute",))
    async def _understand(s): return await understand_node(s, llm_fast, providers)
    async def _ask(s): return await ask_node(s, llm_fast, providers)
    async def _plan(s): return await plan_node(s, llm_fast)
    async def _choose(s): return await choose_node(s, llm_fast)
    async def _flight(s): return await flight_node(s, providers)
    async def _hotel(s): return await hotel_node(s, providers)
    async def _package(s): return await package_node(s, providers)
    async def _optimizer(s): return await optimizer_node(s)

    async def _presenter(s):
        # The raw offers are not needed after ranking: keep them out of the checkpoint.
        out = await presenter_node(s, llm, mcp, providers)
        return {**out, "flights": None, "hotels": None, "packages": None}

    g = StateGraph(TravelState)
    for name, fn in (("understand", _understand), ("ask", _ask), ("plan", _plan),
                     ("choose", _choose), ("flight", _flight), ("hotel", _hotel),
                     ("package", _package), ("optimizer", _optimizer),
                     ("presenter", _presenter)):
        g.add_node(name, fn)
    g.set_entry_point("understand")
    search = {"flight": "flight", "hotel": "hotel", "package": "package"}
    g.add_conditional_edges("understand", after_understand, {END: END, "ask": "ask", "plan": "plan"})
    g.add_conditional_edges("ask", after_ask, {"ask": "ask", "plan": "plan"})
    g.add_conditional_edges("plan", after_plan, {END: END, "choose": "choose", **search})
    g.add_conditional_edges("choose", after_choose, {"choose": "choose", "plan": "plan", **search})
    for node in search:
        g.add_edge(node, "optimizer")
    g.add_edge("optimizer", "presenter")
    g.add_edge("presenter", END)
    return g.compile(checkpointer=checkpointer)
