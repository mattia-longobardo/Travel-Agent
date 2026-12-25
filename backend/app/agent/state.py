# backend/app/agent/state.py
from typing import TypedDict, Optional, Annotated

def _merge_or_reset(a: dict | None, b: dict | None) -> dict:
    """Offers per destination: the parallel search nodes merge, None clears."""
    return {} if b is None else {**(a or {}), **b}

def _add_or_reset(a: list | None, b: list | None) -> list:
    """Provider failures of the turn: the search nodes append, None (set by understand at the
    start of every turn) clears them."""
    return [] if b is None else [*(a or []), *b]

class TravelState(TypedDict, total=False):
    """Checkpointed agent state: the brief, the destination episode and this turn's results.
    The chat history lives in the database: a turn only sees its own ``last_message``. The
    raw provider offers are cleared by the presenter once ranked."""
    # Turn input (router).
    chat_id: int
    last_message: str
    origin_coords: Optional[tuple]
    prefill: Optional[dict]  # explicit request data: search_mode, accommodation_type
    # Brief.
    origin_iata: list
    search_mode: Optional[str]  # "flight_hotel" (default) | "hotel_only" | "flight_only"
    accommodation_type: Optional[str]  # "hotel" | "home" | "both" (default)
    accommodation_area: Optional[str]  # specific neighbourhood/area for the stay search
    date_from: Optional[str]
    date_to: Optional[str]
    window_from: Optional[str]
    window_to: Optional[str]
    trip_nights: Optional[int]
    dates_flexible: bool
    adults: int
    children_ages: list
    budget_per_person: Optional[float]
    budget_min_per_person: Optional[float]  # "1500 € o più": no ceiling
    currency: str
    min_stars: Optional[int]
    preferred_hotels: list
    no_flight: bool
    constraints: dict  # {"destination_hint": ...}
    preferences_asked: bool
    # understand.
    intent: str  # new_search | keep | chat
    specific_destination: bool
    pending_question: Optional[dict]  # next brief question, asked by the ask node
    # plan / choose.
    destinations: list
    scout_candidates: list
    shown_destinations: list
    selected_pool: list
    scout_rounds: int
    refine_text: Optional[str]
    # Search, rank, present.
    flights: Annotated[dict, _merge_or_reset]
    hotels: Annotated[dict, _merge_or_reset]
    packages: Annotated[dict, _merge_or_reset]
    failures: Annotated[list, _add_or_reset]  # ProviderError dicts of this turn's searches
    ranked: list
    final_message: str
