"""Budget question: the last option is a minimum, brackets from a quick search, fixed fallback,
and a minimum answer ("1500+") stored as a filter without a ceiling."""
from app.agent import budget
from app.agent.budget import budget_minimum, budget_options, fixed_options, options_from_prices
from app.agent.nodes.optimizer import optimizer_node
from app.agent.nodes.understand import merge_brief
from app.routers.agent import _coerce_answer

_STATE = {"constraints": {"destination_hint": "Lisbona"}, "specific_destination": True,
          "search_mode": "flight_hotel", "date_from": "2027-05-01", "date_to": "2027-05-08",
          "trip_nights": 7, "adults": 2, "origin_iata": ["MXP"]}


class _Providers:
    def __init__(self, prices: dict[str, list[float]] | None = None, fail=False):
        self.prices, self.fail, self.calls = prices or {}, fail, []

    async def search(self, capability, queries, deadline=None):
        self.calls.append((capability, queries, deadline))
        if self.fail:
            raise RuntimeError("down")
        offers = [{"price_per_person": p, "currency": "EUR", "provider": "x"}
                  for p in self.prices.get(capability, [])]
        return [[offers]], []


async def _resolve(llm, hint):
    return [{"name": hint, "iata": "LIS"}]


def test_fixed_options_end_with_a_minimum():
    opts = fixed_options()
    assert [o["value"] for o in opts] == [500, 750, 1000, 1500, "1500+"]
    assert opts[-1]["label"] == "1500 € o più"
    assert all(o["label"].startswith("≤") for o in opts[:-1])


def test_options_from_prices_use_the_quartiles_and_end_with_a_minimum():
    opts = options_from_prices([300, 420, 480, 610, 700, 950, 1300])
    values = [o["value"] for o in opts]
    assert values[:-1] == sorted(values[:-1]) and all(isinstance(v, int) for v in values[:-1])
    assert values[-1] == f"{values[-2]}+"
    assert values[:-1] == [450, 650, 950]  # quartiles 420, 610, 950


def test_options_from_prices_need_enough_distinct_prices():
    assert options_from_prices([500, 510]) is None
    assert options_from_prices([500, 500, 500, 500]) is None


async def test_budget_options_from_a_quick_search(monkeypatch):
    monkeypatch.setattr("app.agent.nodes.plan._resolve_concrete", _resolve)
    providers = _Providers({"search_flights": [100, 120, 140],
                            "search_stays": [200, 400, 600, 800, 1000]})
    opts = await budget_options(_STATE, None, providers)
    # stays + median flight (120): 320..1120
    assert [o["value"] for o in opts] == [450, 750, 1100, "1100+"]
    caps = {c for c, _q, _d in providers.calls}
    assert caps == {"search_flights", "search_stays"}
    assert all(len(q[0].slots) == 1 and d == budget.QUICK_DEADLINE for _c, q, d in providers.calls)


async def test_budget_options_fall_back_to_the_fixed_brackets(monkeypatch):
    monkeypatch.setattr("app.agent.nodes.plan._resolve_concrete", _resolve)
    fixed = fixed_options()
    assert await budget_options(_STATE, None, _Providers(fail=True)) == fixed
    assert await budget_options(_STATE, None, _Providers({})) == fixed
    assert await budget_options(_STATE, None, None) == fixed
    vague = {**_STATE, "specific_destination": False, "constraints": {"destination_hint": "mare"}}
    assert await budget_options(vague, None, _Providers({"search_stays": [1, 2, 3]})) == fixed


def test_minimum_answer_is_a_filter_without_a_ceiling():
    assert budget_minimum("1500+") == 1500 and budget_minimum("1500") is None
    assert _coerce_answer("1500+", "budget_per_person") == "1500+"
    state = {"trip_nights": 7, "date_from": "2027-05-01", "budget_per_person": 800}
    out = merge_brief(state, {}, {"budget_per_person": "1500+"})
    assert out["budget_min_per_person"] == 1500 and out["budget_per_person"] is None
    assert out["pending_question"] is None or out["pending_question"]["id"] != "budget_per_person"
    # A new ceiling replaces the minimum.
    again = merge_brief({**state, **out}, {"budget_per_person": 900}, {})
    assert again["budget_per_person"] == 900 and again["budget_min_per_person"] is None


async def test_optimizer_with_a_minimum_flags_nothing_and_ranks_quality_first():
    hotels = [{"price_per_person": 400, "currency": "EUR", "provider": "x", "name": "A",
               "stars": 3, "date_from": "2027-05-01", "date_to": "2027-05-08"},
              {"price_per_person": 2500, "currency": "EUR", "provider": "x", "name": "B",
               "stars": 5, "date_from": "2027-05-01", "date_to": "2027-05-08"}]
    state = {"search_mode": "hotel_only", "budget_min_per_person": 1500,
             "destinations": [{"name": "Lisbona", "iata": "LIS"}], "hotels": {"LIS": hotels},
             "adults": 1, "trip_nights": 7}
    ranked = (await optimizer_node(state))["ranked"]
    assert ranked and not any(c["over_budget"] for c in ranked)
    assert ranked[0]["price_per_person"] == 2500


async def test_budget_question_gets_the_quick_search_options(monkeypatch):
    from app.agent.nodes.understand import with_budget_options
    monkeypatch.setattr("app.agent.nodes.plan._resolve_concrete", _resolve)
    out = merge_brief(_STATE, {}, {})
    assert out["pending_question"]["id"] == "budget_per_person"
    providers = _Providers({"search_flights": [100], "search_stays": [200, 400, 600, 800]})
    out = await with_budget_options(_STATE, out, None, providers)
    assert out["pending_question"]["options"][-1]["value"] == "850+"


async def test_quick_search_past_the_user_limit_uses_the_fixed_brackets(monkeypatch):
    import types
    import fakeredis.aioredis
    monkeypatch.setattr("app.agent.nodes.plan._resolve_concrete", _resolve)
    monkeypatch.setattr(budget, "get_redis", lambda r=fakeredis.aioredis.FakeRedis(): r)
    monkeypatch.setattr(budget, "get_settings", lambda: types.SimpleNamespace(
        budget_search_rate_limit=2, budget_search_rate_window_secs=60))
    prices = {"search_flights": [100, 120, 140], "search_stays": [200, 400, 600, 800, 1000]}
    tok = budget.run_user_id.set(1)
    try:
        providers = _Providers(prices)
        assert await budget_options(_STATE, None, providers) != fixed_options()
        assert await budget_options(_STATE, None, providers) != fixed_options()
        calls = len(providers.calls)
        assert await budget_options(_STATE, None, providers) == fixed_options()
        assert len(providers.calls) == calls  # no provider search past the limit
        budget.run_user_id.set(2)  # another user has its own limit
        assert await budget_options(_STATE, None, providers) != fixed_options()
    finally:
        budget.run_user_id.reset(tok)
