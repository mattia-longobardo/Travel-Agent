"""Options of the budget question. The last option is a minimum ("1500 € o più", value
"1500+"), the others are ceilings. When the destination is one named place, a quick search on
the destination and the period gives brackets that fit its prices; otherwise, or when the
search finds no price, the fixed brackets apply."""
import asyncio
import contextvars
import dataclasses
import logging
import math
import re
import statistics

from app.agent.nodes.search_nodes import query_for
from app.config import get_settings
from app.redis_client import get_redis, over_rate

log = logging.getLogger(__name__)

BUDGET_LIMITS = (1, 100_000)
FIXED_CEILINGS = (500, 750, 1000, 1500)
QUICK_DEADLINE = 20.0  # seconds per provider: the user waits for the question
MIN_PRICES = 3  # fewer prices than this cannot give brackets
_MIN_ANSWER = re.compile(r"^\s*(\d{1,6})\s*\+\s*$")
_CAPABILITIES = {"flight_only": ("search_flights",), "hotel_only": ("search_stays",),
                 "flight_hotel": ("search_flights", "search_stays")}
# User of the agent run (set by app/routers/agent.py): key of the quick search rate limit.
run_user_id: contextvars.ContextVar[int | None] = contextvars.ContextVar("budget_run_user", default=None)


async def _quick_search_allowed() -> bool:
    """False past the per-user limit of quick searches. A run without a user has no limit."""
    user_id = run_user_id.get()
    if user_id is None:
        return True
    s = get_settings()
    return not await over_rate(get_redis(), f"travel:budget_search:{user_id}",
                               s.budget_search_rate_limit, s.budget_search_rate_window_secs)


def budget_minimum(value) -> float | None:
    """The amount of a minimum answer ("1500+"), else None."""
    m = _MIN_ANSWER.match(value) if isinstance(value, str) else None
    if not m:
        return None
    amount = float(m.group(1))
    return amount if BUDGET_LIMITS[0] <= amount <= BUDGET_LIMITS[1] else None


def _options(ceilings) -> list[dict]:
    out = [{"label": f"≤ {c} €", "value": c} for c in ceilings]
    out.append({"label": f"{ceilings[-1]} € o più", "value": f"{ceilings[-1]}+"})
    return out


def fixed_options() -> list[dict]:
    return _options(FIXED_CEILINGS)


def _round_up(value: float) -> int:
    step = 50 if value < 1000 else 100
    return int(math.ceil(value / step) * step)


def options_from_prices(prices) -> list[dict] | None:
    """Ceilings at the quartiles of the prices per person (rounded up), then the last one as a
    minimum. None when the prices cannot give at least two distinct ceilings."""
    p = sorted(x for x in prices if isinstance(x, (int, float)) and x > 0)
    if len(p) < MIN_PRICES:
        return None
    ceilings = sorted({_round_up(c) for c in statistics.quantiles(p, n=4)})
    return _options(ceilings) if len(ceilings) >= 2 else None


def _prices(mode: str, results: dict[str, list[dict]]) -> list[float]:
    """Prices per person of the offers; flight + stay adds the median flight to each stay."""
    flights = [o["price_per_person"] for o in results.get("search_flights", [])]
    stays = [o["price_per_person"] for o in results.get("search_stays", [])]
    if mode == "flight_only":
        return flights
    if mode == "hotel_only":
        return stays
    if not flights or not stays:
        return []
    flight = statistics.median(flights)
    return [s + flight for s in stays]


async def budget_options(state: dict, llm, providers) -> list[dict]:
    """Options of the budget question for ``state`` (the merged brief). Never raises."""
    from app.agent.nodes.plan import _resolve_concrete  # plan imports understand: lazy

    hint = (state.get("constraints") or {}).get("destination_hint") or ""
    if providers is None or not hint or not state.get("specific_destination"):
        return fixed_options()
    mode = state.get("search_mode") or "flight_hotel"
    if state.get("no_flight"):
        mode = "hotel_only"
    try:
        if not await _quick_search_allowed():
            log.info("quick budget search rate limited, fixed brackets used")
            return fixed_options()
        dests = (await _resolve_concrete(llm, hint))[:1]
        if not dests:
            return fixed_options()
        query = query_for(state, dests[0])
        query = dataclasses.replace(query, slots=query.slots[:1])  # one period is enough
        capabilities = _CAPABILITIES.get(mode, _CAPABILITIES["flight_hotel"])
        answers = await asyncio.gather(*(
            providers.search(cap, [query], deadline=QUICK_DEADLINE) for cap in capabilities))
        results = {cap: [o for offers in per_query[0] for o in offers]
                   for cap, (per_query, _failures) in zip(capabilities, answers)}
        return options_from_prices(_prices(mode, results)) or fixed_options()
    except Exception:
        log.warning("quick budget search failed, fixed brackets used", exc_info=True)
        return fixed_options()
