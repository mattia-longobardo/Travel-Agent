"""No option within the budget: apology first, the best options still shown, flag for the UI."""
from app.agent.nodes import presenter
from app.agent.nodes.optimizer import optimizer_node


class FakeLLM:
    def __init__(self): self.user = None

    async def complete_text(self, system, user):
        self.user = user
        return "Tenerife è la più conveniente."


def _state(budget, prices):
    return {"budget_per_person": budget, "adults": 1, "currency": "EUR",
            "destinations": [{"iata": "TFS", "name": "Tenerife"}], "flights": {}, "hotels": {},
            "packages": {"TFS": [{"price_per_person": p, "hotel_name": f"H{p}", "date_from":
                                  "2027-04-10", "date_to": "2027-04-17"} for p in prices]}}


async def test_optimizer_flags_cards_over_budget():
    out = await optimizer_node(_state(500, [400, 650]))
    assert [c["over_budget"] for c in out["ranked"]] == [False, True]
    out = await optimizer_node(_state(None, [650]))
    assert out["ranked"][0]["over_budget"] is False  # no budget, nothing to flag


async def test_presenter_apologizes_when_no_option_is_within_budget():
    ranked = (await optimizer_node(_state(300, [450, 600])))["ranked"]
    llm = FakeLLM()
    out = await presenter.presenter_node({"budget_per_person": 300, "ranked": ranked}, llm)
    assert out["final_message"].startswith(presenter.OVER_BUDGET_MESSAGE + "\n\n")
    assert "Tenerife è la più conveniente." in out["final_message"]
    assert len(out["ranked"]) == 2 and all(c["over_budget"] for c in out["ranked"])
    assert "Nessuna proposta rientra nel budget di 300€" in llm.user
    assert "sopra il tuo budget" in out["ranked"][0]["reason"]


async def test_presenter_no_apology_when_one_option_fits():
    ranked = (await optimizer_node(_state(500, [450, 600])))["ranked"]
    out = await presenter.presenter_node({"budget_per_person": 500, "ranked": ranked}, FakeLLM())
    assert presenter.OVER_BUDGET_MESSAGE not in out["final_message"]
