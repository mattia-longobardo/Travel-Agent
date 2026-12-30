# backend/tests/test_graph.py — flow tests: understand → ask/plan/choose (interrupt) → search.
import json

import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END
from langgraph.types import Command

from app.agent.graph import after_plan, after_understand, build_graph, search_fanout
from app.agent.nodes.understand import REPHRASE_MESSAGE, SYSTEM_PROMPT as UNDERSTAND
from app.agent.stream import pending_question

TFS = {"name": "Tenerife", "iata": "TFS", "reason": "Canarie", "description": "x"}
FULL = {"date_from": "2026-08-19", "date_to": "2026-08-26", "nights": 7, "adults": 2,
        "budget_per_person": 750, "min_stars": 4, "destination_hint": "Canarie"}


def understanding(intent="new_search", reply=None, **brief):
    keys = ("date_from", "date_to", "window_from", "window_to", "nights", "adults",
            "budget_per_person", "min_stars", "search_mode", "accommodation_type",
            "accommodation_area", "destination_hint")
    return {"intent": intent, "specific_destination": False, "destinations": [], "reply": reply,
            "brief": {**dict.fromkeys(keys), "dates_flexible": False, "children_ages": [],
                      "preferred_hotels": [], "no_flight": False, **brief}}


class StubLLM:
    """understand answers from ``turns`` (one per call, the last one repeats); the proposal
    prompt answers Tenerife."""

    def __init__(self, *turns):
        self.turns, self.understand_calls, self.calls = list(turns) or [understanding(**FULL)], 0, []

    async def complete_json(self, system, user, schema=None):
        self.calls.append(system)
        if system is UNDERSTAND:
            self.understand_calls += 1
            return self.turns.pop(0) if len(self.turns) > 1 else self.turns[0]
        return {"destinations": [TFS]}

    async def complete_text(self, system, user):
        return "Proposte pronte."


class StubMcp:
    async def list_tools(self): return []

    async def call_tool(self, name, args):
        if name.endswith("search_only_hotel"):
            return json.dumps({"products_summary": [
                {"internal_id_hotel": 1, "name": "H", "stars": 4, "rating": 80, "price_total": 1400.0}]})
        return "[]"


def _graph(llm, **kw):
    return build_graph(llm, StubMcp(), checkpointer=MemorySaver(), **kw)


async def _turn(g, thread, payload):
    cfg = {"configurable": {"thread_id": thread}}
    await g.ainvoke(payload, cfg)
    snap = await g.aget_state(cfg)
    return snap.values, pending_question(snap)


def _new(message):
    return {"chat_id": 1, "origin_coords": (45.46, 9.19), "last_message": message, "prefill": {}}


def test_routing():
    dests = [{"name": "Atene", "iata": "ATH"}]
    assert search_fanout({"no_flight": True}) == ["hotel"]
    assert search_fanout({"search_mode": "flight_only"}) == ["flight"]
    assert set(search_fanout({})) == {"flight", "hotel", "package"}
    assert after_understand({"intent": "chat"}) is END
    assert after_understand({"pending_question": {"id": "x"}}) == "ask"
    assert after_understand({}) == "plan"
    assert after_plan({"destinations": dests, "search_mode": "hotel_only"}) == ["hotel"]
    assert after_plan({"scout_candidates": dests}) == "choose"
    assert after_plan({}) is END


@pytest.mark.asyncio
async def test_a_vague_request_stops_on_the_destination_question_then_searches_the_pick():
    llm = StubLLM()
    g = _graph(llm)
    values, q = await _turn(g, "t1", _new("Canarie agosto 2 persone 750€ 4 stelle"))
    assert q["id"] == "selected_destination" and [o["value"] for o in q["options"]] == ["TFS"]
    assert llm.understand_calls == 1  # one LLM call reads the message
    # The answer resumes choose: understand does not run again, the search starts.
    values, q = await _turn(g, "t1", Command(resume={"id": "selected_destination", "value": "TFS"},
                                             update={"last_message": "TFS"}))
    assert q is None and llm.understand_calls == 1
    assert values["final_message"] == "Proposte pronte." and values["ranked"]
    assert values["flights"] == {} and values["packages"] == {}  # raw offers not checkpointed


@pytest.mark.asyncio
async def test_missing_fields_are_asked_with_interrupt_and_answers_resume_ask():
    llm = StubLLM(understanding(date_from="2026-08-19", nights=7, adults=2,
                                destination_hint="Canarie"))
    g = _graph(llm)
    _, q = await _turn(g, "t2", _new("Canarie agosto"))
    assert q["id"] == "budget_per_person"
    _, q = await _turn(g, "t2", Command(resume={"id": "budget_per_person", "value": 900, "text": "900"}))
    assert q["id"] == "min_stars"  # the optional hotel category, asked once
    values, q = await _turn(g, "t2", Command(resume={"id": "min_stars", "value": 4, "text": "4★"}))
    assert q["id"] == "selected_destination"
    assert values["budget_per_person"] == 900 and values["min_stars"] == 4
    assert llm.understand_calls == 1  # chip answers need no LLM


@pytest.mark.asyncio
async def test_a_free_text_answer_is_read_by_understand():
    llm = StubLLM(understanding(date_from="2026-08-19", nights=7, adults=2, min_stars=4),
                  understanding(budget_per_person=1200))
    g = _graph(llm)
    _, q = await _turn(g, "t3", _new("agosto"))
    assert q["id"] == "budget_per_person"
    values, q = await _turn(g, "t3", Command(resume={"id": None, "text": "intorno ai 1200"}))
    assert values["budget_per_person"] == 1200 and q["id"] == "selected_destination"


@pytest.mark.asyncio
async def test_a_later_turn_keeps_the_brief_and_searches_the_same_destinations():
    """Regression (Test 08): a later message that says nothing about the duration keeps it."""
    llm = StubLLM(understanding(**FULL), understanding("keep", budget_per_person=900))
    g = _graph(llm)
    await _turn(g, "t4", _new("Canarie agosto"))
    await _turn(g, "t4", Command(resume={"id": "selected_destination", "value": "TFS"}))
    values, q = await _turn(g, "t4", {**_new("e con 900 a testa?")})
    assert q is None and values["trip_nights"] == 7 and values["budget_per_person"] == 900
    assert values["destinations"] == [TFS] and values["final_message"] == "Proposte pronte."


@pytest.mark.asyncio
async def test_chat_replies_without_searching():
    llm = StubLLM(understanding(**FULL), understanding("chat", reply="Prego!"))
    g = _graph(llm)
    await _turn(g, "t5", _new("Canarie agosto"))
    await _turn(g, "t5", Command(resume={"id": "selected_destination", "value": "TFS"}))
    values, q = await _turn(g, "t5", _new("grazie"))
    assert q is None and values["final_message"] == "Prego!" and values["ranked"] == []


@pytest.mark.asyncio
async def test_understand_and_plan_use_the_fast_model_presenter_the_main_one():
    log = []

    class Tagged(StubLLM):
        def __init__(self, tag):
            super().__init__()
            self.tag = tag

        async def complete_json(self, system, user, schema=None):
            log.append(("json", self.tag))
            return await super().complete_json(system, user, schema)

        async def complete_text(self, system, user):
            log.append(("text", self.tag))
            return await super().complete_text(system, user)

    g = build_graph(Tagged("main"), StubMcp(), checkpointer=MemorySaver(), llm_fast=Tagged("fast"))
    await _turn(g, "fast", _new("Canarie"))
    await _turn(g, "fast", Command(resume={"id": "selected_destination", "value": "TFS"}))
    assert {t for kind, t in log if kind == "json"} == {"fast"}
    assert ("text", "main") in log  # presenter summary


@pytest.mark.asyncio
async def test_understand_failure_ends_the_turn_with_rephrase():
    class Down(StubLLM):
        async def complete_json(self, system, user, schema=None):
            raise TimeoutError("openai timeout")

    values, q = await _turn(_graph(Down()), "down", _new("x"))
    assert values["final_message"] == REPHRASE_MESSAGE and q is None
    assert not values.get("destinations")


@pytest.mark.asyncio
async def test_a_free_text_answer_to_choose_also_changes_the_brief():
    """Regression D1 (PERS-885): the brief in a free-text answer to the destination question
    is applied, and the next search uses it."""
    class Recording(StubMcp):
        def __init__(self):
            self.args = []

        async def call_tool(self, name, args):
            if not name.endswith("resolve_destination_id"):  # searches only
                self.args.append(args)
            return await super().call_tool(name, args)

    llm = StubLLM(understanding(**{**FULL, "destination_hint": "mare"}),
                  understanding("refine", date_from="2027-10-01", budget_per_person=1200))
    mcp = Recording()
    g = build_graph(llm, mcp, checkpointer=MemorySaver())
    _, q = await _turn(g, "d1", _new("mare ad agosto, 750"))
    assert q["id"] == "selected_destination"
    values, q = await _turn(g, "d1", Command(resume={"id": None,
                                                     "text": "Grecia, ma a ottobre e 1200 a testa"}))
    assert values["date_from"] == "2027-10-01" and values["budget_per_person"] == 1200
    assert q["id"] == "selected_destination"  # a new batch of proposals
    await _turn(g, "d1", Command(resume={"id": "selected_destination", "value": "TFS"}))
    assert mcp.args and all("2027-10-01" in json.dumps(a) for a in mcp.args)


@pytest.mark.asyncio
async def test_place_and_dates_corrected_mid_chat_resolve_and_search_again():
    """Chat 53 (PERS-1086): the correction "La Thuile in Italia" came back as 'keep', so the
    saved destination was searched again; the stays were searched by its airport (GVA), so
    the results were Geneva hotels."""
    from app.agent.nodes.plan import RESOLVE_SYSTEM
    thuile = {"name": "La Thuile", "iata": "GVA", "reason": "x", "description": "x"}
    first = understanding(date_from="2027-01-16", date_to="2027-01-17", nights=1, adults=5,
                          budget_per_person=100, min_stars=3, search_mode="hotel_only",
                          destination_hint="La Thuile")
    fix = understanding("keep", date_from="2027-01-23", date_to="2027-01-24",
                        destination_hint="La Thuile in Italia")
    for u in (first, fix):
        u["specific_destination"] = True

    class Llm(StubLLM):
        resolved = []

        async def complete_json(self, system, user, schema=None):
            if system is RESOLVE_SYSTEM:
                self.resolved.append(user)
                return {"destinations": [thuile]}
            return await super().complete_json(system, user, schema)

    class Mcp(StubMcp):
        searches = []

        async def call_tool(self, name, args):
            if name.endswith("resolve_destination_id"):
                ok = args["city_name"] == "La Thuile"
                return json.dumps({"success": ok, "id": "131729"} if ok else {"success": False})
            if name.endswith("search_only_hotel"):
                self.searches.append(args)
            return await super().call_tool(name, args)

    llm, mcp = Llm(first, fix), Mcp()
    g = build_graph(llm, mcp, checkpointer=MemorySaver())
    await _turn(g, "t53", _new("La Thuile il 16 e 17 gennaio, in 5"))
    assert mcp.searches and all(a["destination"] == "131729" for a in mcp.searches)
    mcp.searches.clear()
    values, q = await _turn(g, "t53", {"last_message": "La Thuile in Italia, dal 23 al 24"})
    assert q is None and llm.resolved == ["La Thuile", "La Thuile in Italia"]
    assert values["constraints"]["destination_hint"] == "La Thuile in Italia"
    assert (values["date_from"], values["date_to"]) == ("2027-01-23", "2027-01-24")
    assert mcp.searches and all(a["destination"] == "131729" and a["date_from"] == "2027-01-23"
                                for a in mcp.searches)
