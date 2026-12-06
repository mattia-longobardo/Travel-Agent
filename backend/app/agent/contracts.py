"""Typed contracts between the LLM, the nodes and the providers.

- LLM outputs (``Understanding`` with its ``BriefDelta``, ``SearchPlan``) are Pydantic
  models: ``strict_schema`` turns each one into the OpenAI strict structured-output schema and
  ``OpenAILLM.complete_json(model=...)`` validates the answer against the same model.
- ``Offer`` is the canonical provider result; the registry drops what does not validate.
- ``ProviderError`` is one provider that did not answer a search: the turn reports it to the
  user ("pacchetti non disponibili, voli e hotel sì").
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SearchMode = Literal["flight_hotel", "hotel_only", "flight_only"]
AccommodationType = Literal["hotel", "home", "both"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BriefDelta(_Strict):
    """What the latest messages say about the trip. A null field means "not said": the value
    from earlier turns is kept."""

    date_from: str | None
    date_to: str | None
    dates_flexible: bool
    window_from: str | None
    window_to: str | None
    nights: int | None
    adults: int | None
    children_ages: list[int]
    budget_per_person: float | None
    min_stars: int | None
    preferred_hotels: list[str]
    no_flight: bool
    search_mode: SearchMode | None
    accommodation_type: AccommodationType | None
    accommodation_area: str | None
    destination_hint: str | None


class Understanding(_Strict):
    """One user message read against the saved brief (understand node).

    intent: new_search = a trip to plan or new destinations; keep = search the same
    destinations again with the updated brief; chat = no search, ``reply`` answers;
    confirm / proceed / refine = answer to the destination proposals (pick the places in
    ``destinations``, accept the proposals as they are, ask for other proposals)."""

    intent: Literal["new_search", "keep", "chat", "confirm", "proceed", "refine"]
    off_topic: bool  # not about travel: the node answers with a fixed refusal
    brief: BriefDelta
    specific_destination: bool
    destinations: list[str]
    reply: str | None


class Destination(_Strict):
    name: str
    iata: str
    reason: str
    description: str


class SearchPlan(_Strict):
    """The destinations to search (or to propose to the user)."""

    destinations: list[Destination]


class HotelDestination(_Strict):
    name: str
    iata: str


class HotelDestinations(_Strict):
    destinations: list[HotelDestination]


class Offer(BaseModel):
    """Canonical provider offer. Adapters add their own fields (kept as extras); these are the
    ones every node relies on."""

    model_config = ConfigDict(extra="allow")

    price_per_person: float = Field(gt=0)
    currency: Literal["EUR"]
    provider: str = Field(min_length=1)


Capability = Literal["search_flights", "search_stays", "search_packages", "enrich", "checkout"]


class ProviderError(_Strict):
    provider: str
    capability: str
    kind: Literal["error", "timeout", "disabled", "circuit_open"]
    message: str = ""


def strict_schema(model: type[BaseModel]) -> dict:
    """OpenAI strict ``json_schema`` of ``model``: every property required, no extra keys,
    ``$defs`` inlined, no titles or defaults."""
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def clean(node):
        if isinstance(node, list):
            return [clean(n) for n in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return clean(defs[node["$ref"].rsplit("/", 1)[-1]])
        out = {k: clean(v) for k, v in node.items() if k not in ("title", "default")}
        if out.get("type") == "object" and "properties" in out:
            out["required"] = list(out["properties"])
            out["additionalProperties"] = False
        return out

    return {"name": model.__name__, "schema": clean(raw)}
