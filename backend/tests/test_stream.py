import pytest
from app.agent.stream import run_graph_events


class FakeGraph:
    """Simula astream(stream_mode="tasks"): un evento di inizio e uno di fine per nodo."""
    def __init__(self, updates, final, custom=()):
        self._updates = updates
        self._final = final
        self._custom = custom

    async def astream(self, state, config, stream_mode="tasks"):
        assert stream_mode == ["tasks", "custom"]
        for i, u in enumerate(self._updates):
            for node, result in u.items():
                yield "tasks", {"id": f"t{i}", "name": node, "input": {}, "triggers": ()}
                if node == "presenter":
                    for ev in self._custom:
                        yield "custom", ev
                yield "tasks", {"id": f"t{i}", "name": node, "error": None, "result": result,
                                "interrupts": []}

    async def aget_state(self, config):
        # A pending_question in the final values stands for the interrupt of ask/choose.
        q = self._final.get("pending_question")
        interrupt = type("I", (), {"value": q})()
        tasks = (type("T", (), {"interrupts": (interrupt,)})(),) if q else ()
        return type("S", (), {"values": self._final, "tasks": tasks})()


@pytest.mark.asyncio
async def test_events_include_steps_packages_and_done():
    updates = [
        {"intake": {"pending_question": None}},
        {"scout": {"destinations": [{"iata": "TFS"}]}},
        {"optimizer": {"ranked": []}},
        {"presenter": {"final_message": "ok"}},
    ]
    final = {
        "pending_question": None,
        "final_message": "ok",
        "ranked": [{"id": "pkg-1", "destination": "Tenerife (TFS)", "price_per_person": 350}],
    }
    evs = [e async for e in run_graph_events(FakeGraph(updates, final), {}, "t1")]
    types = [e["type"] for e in evs]
    assert "agent_step" in types
    assert types.count("package") == 1
    assert types[-1] == "done"
    assert any(e["type"] == "message" and e["content"] == "ok" for e in evs)


@pytest.mark.asyncio
async def test_emits_brief_before_question():
    q = {"type": "question", "id": "adults", "text": "?", "options": [], "allow_free_text": True}
    final = {
        "pending_question": q, "final_message": "",
        "date_from": "2026-08-16", "date_to": None, "adults": 2,
        "children_ages": [], "budget_per_person": 800.0, "currency": "EUR",
        "min_stars": 4, "origin_iata": ["MXP"],
        "constraints": {"destination_hint": "mare"},
    }
    evs = [e async for e in run_graph_events(
        FakeGraph([{"intake": {"pending_question": q}}], final), {}, "t1")]
    briefs = [e for e in evs if e["type"] == "brief"]
    assert len(briefs) == 1
    data = briefs[0]["data"]
    assert data["destination_hint"] == "mare"
    assert data["budget_per_person"] == 800.0
    assert data["origin_iata"] == ["MXP"]
    idx = [e["type"] for e in evs]
    assert idx.index("brief") < idx.index("question")


@pytest.mark.asyncio
async def test_brief_includes_window_and_flexible_flag():
    final = {
        "pending_question": None, "final_message": "ok", "ranked": [],
        "dates_flexible": True,
        "window_from": "2026-08-18", "window_to": "2026-08-31", "trip_nights": 7,
        "date_from": "2026-08-18", "date_to": "2026-08-25",
        "constraints": {"destination_hint": "mare"},
    }
    evs = [e async for e in run_graph_events(
        FakeGraph([{"intake": {"pending_question": None}}], final), {}, "t1")]
    briefs = [e for e in evs if e["type"] == "brief"]
    assert len(briefs) == 1
    data = briefs[0]["data"]
    assert data["window_from"] == "2026-08-18"
    assert data["window_to"] == "2026-08-31"
    assert data["trip_nights"] == 7
    assert data["dates_flexible"] is True


@pytest.mark.asyncio
async def test_brief_includes_min_stars_and_no_board_pool():
    """min_stars (the only filterable hotel preference) is emitted; board/pool are gone."""
    final = {
        "pending_question": None, "final_message": "ok", "ranked": [],
        "min_stars": 4,
        "constraints": {"destination_hint": "mare"},
    }
    evs = [e async for e in run_graph_events(
        FakeGraph([{"intake": {"pending_question": None}}], final), {}, "t1")]
    data = [e for e in evs if e["type"] == "brief"][0]["data"]
    assert data["min_stars"] == 4
    assert "board" not in data


@pytest.mark.asyncio
async def test_brief_includes_preferred_hotels():
    """Bug A Task 4: the brief snapshot carries preferred_hotels (additive)."""
    final = {
        "pending_question": None, "final_message": "ok", "ranked": [],
        "preferred_hotels": ["Anantara Qasr Al Sareb"],
        "constraints": {"destination_hint": None},
    }
    evs = [e async for e in run_graph_events(
        FakeGraph([{"intake": {"pending_question": None}}], final), {}, "t1")]
    data = [e for e in evs if e["type"] == "brief"][0]["data"]
    assert data["preferred_hotels"] == ["Anantara Qasr Al Sareb"]
    assert "pool" not in data


@pytest.mark.asyncio
async def test_brief_includes_search_and_accommodation_modes():
    final = {
        "pending_question": None, "final_message": "ok", "ranked": [],
        "search_mode": "hotel_only", "accommodation_type": "home",
        "accommodation_area": "Trastevere",
        "constraints": {"destination_hint": "Roma"},
    }
    evs = [e async for e in run_graph_events(
        FakeGraph([{"intake": {"pending_question": None}}], final), {}, "t1")]
    data = [e for e in evs if e["type"] == "brief"][0]["data"]
    assert data["search_mode"] == "hotel_only"
    assert data["accommodation_type"] == "home"
    assert data["accommodation_area"] == "Trastevere"


@pytest.mark.asyncio
async def test_events_emit_question_and_stop():
    q = {
        "type": "question",
        "id": "budget_per_person",
        "text": "?",
        "options": [],
        "allow_free_text": True,
    }
    final = {"pending_question": q, "final_message": ""}
    evs = [
        e
        async for e in run_graph_events(
            FakeGraph([{"intake": {"pending_question": q}}], final), {}, "t1"
        )
    ]
    assert any(e["type"] == "question" for e in evs)
    assert evs[-1]["type"] == "done"
    assert not any(e["type"] == "package" for e in evs)


@pytest.mark.asyncio
async def test_running_before_done_and_node_spans_recorded():
    from app.agent import telemetry
    updates = [{"intake": {}}, {"scout": {}}]
    tok = telemetry.start_run()
    evs = [e async for e in run_graph_events(FakeGraph(updates, {}), {}, "t1")]
    spans = telemetry.snapshot()["spans"]
    telemetry.reset(tok)
    steps = [(e["agent"], e["status"]) for e in evs if e["type"] == "agent_step"]
    assert steps == [("intake", "running"), ("intake", "done"),
                     ("scout", "running"), ("scout", "done")]
    assert [(s["kind"], s["name"]) for s in spans] == [("node", "intake"), ("node", "scout")]


@pytest.mark.asyncio
async def test_streamed_cards_are_not_emitted_twice_and_failures_follow():
    card = {"id": "pkg-1", "destination": "Tenerife (TFS)", "price_per_person": 350}
    failures = [{"provider": "lastminute", "capability": "search_packages", "kind": "timeout",
                 "message": ""}]
    final = {"pending_question": None, "final_message": "ok", "ranked": [card],
             "failures": failures}
    graph = FakeGraph([{"presenter": {"final_message": "ok"}}], final,
                      custom=[{"type": "package", "data": card}])
    evs = [e async for e in run_graph_events(graph, {}, "t1")]
    types = [e["type"] for e in evs]
    assert types.count("package") == 1
    assert types.index("package") < types.index("failures") < types.index("message")


@pytest.mark.asyncio
async def test_cards_stream_before_the_summary_is_ready():
    """Real graph: the summary LLM call only returns after the consumer has received a card,
    so the run completes only if the cards are streamed before the summary."""
    import asyncio
    from langgraph.graph import END, StateGraph
    from app.agent.nodes.presenter import presenter_node
    from app.agent.state import TravelState

    got_card = asyncio.Event()

    class SlowSummary:
        async def complete_text(self, system, user):
            await got_card.wait()
            return "Riassunto."

    g = StateGraph(TravelState)
    async def presenter(s):
        return await presenter_node(s, SlowSummary())

    g.add_node("presenter", presenter)
    g.set_entry_point("presenter")
    g.add_edge("presenter", END)
    from langgraph.checkpoint.memory import MemorySaver
    graph = g.compile(checkpointer=MemorySaver())
    ranked = [{"kind": "flight_only", "destination": f"D{i}", "price_per_person": 100 + i}
              for i in range(3)]
    evs = []

    async def consume():
        async for ev in run_graph_events(graph, {"ranked": ranked}, "t-stream"):
            evs.append(ev)
            if ev["type"] == "package":
                got_card.set()

    await asyncio.wait_for(consume(), 5)
    types = [e["type"] for e in evs]
    assert types.count("package") == 3
    assert max(i for i, t in enumerate(types) if t == "package") < types.index("message")
    assert [e["data"]["destination"] for e in evs if e["type"] == "package"] == ["D0", "D1", "D2"]
