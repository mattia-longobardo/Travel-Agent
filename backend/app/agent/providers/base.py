"""Provider contracts: the query the nodes build and the adapter every MCP implements.

An adapter translates ``SearchQuery -> MCP tool(s) -> Offer``. An Offer is a plain dict (it is
stored in the LangGraph state) with at least:

- ``price_per_person``: float, EUR (adapters convert party totals and drop other currencies);
- ``currency``: ``"EUR"``;
- ``provider``: the adapter name;
- ``date_from`` / ``date_to``: the slot the offer was found for;
- opaque ids for the provider's own checkout (lastminute: ``search_id``,
  ``hotel_internal_id``, ``pricing_id``, ``rate_id``) or ``deeplink``, an https link on the
  provider's own domain.

Flights add ``airline``, ``summary``, ``departure_iata``; stays add ``name``, ``stars``,
``rating`` (0-100), ``accommodation_kind``, ``image_url`` and the ``hotel_*`` details.
Tool output is untrusted data: adapters read only the fields they need and never pass text
from the provider to the LLM.
"""
from dataclasses import dataclass, field
from urllib.parse import urlparse


@dataclass(frozen=True)
class SearchQuery:
    dest: dict  # {"name": ..., "iata": ...}
    slots: tuple[tuple[str, str | None], ...]
    origins: tuple[str, ...] = ("MXP",)
    adults: int = 1
    kinds: tuple[str, ...] = ("hotel",)
    area: str = ""
    min_stars: int | None = None
    preferred: tuple[str, ...] = field(default_factory=tuple)


class Adapter:
    """One MCP provider. ``tools`` is the allowlist: the registry refuses any other tool and
    McpManager does not even index it. ``manifest_sha256`` pins the tools/list for servers whose
    code cannot be reviewed (Security Gatekeeper condition)."""

    name: str = ""
    capabilities: frozenset[str] = frozenset()
    tools: frozenset[str] = frozenset()
    manifest_sha256: str | None = None
    structured: bool = False  # read structuredContent instead of the text parts
    concurrency: int = 6  # calls in flight to this provider, shared by all the nodes

    def server(self, settings) -> dict | None:
        """McpManager spec (transport, url or command); None disables the provider."""
        raise NotImplementedError

    def spec(self, settings) -> dict | None:
        base = self.server(settings)
        if base is None:
            return None
        return {**base, "allow": sorted(self.tools), "manifest_sha256": self.manifest_sha256,
                "structured": self.structured}


def safe_link(url, hosts: tuple[str, ...]) -> str | None:
    """An https URL on one of ``hosts`` (or a subdomain), else None: provider links are
    untrusted data and become clickable buttons."""
    if not isinstance(url, str):
        return None
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not any(host == h or host.endswith("." + h) for h in hosts):
        return None
    return url

