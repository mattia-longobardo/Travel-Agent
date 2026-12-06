import json
import logging
import time

log = logging.getLogger(__name__)


def json_schema(name: str, properties: dict) -> dict:
    """A strict structured-output schema: every property required, no extra keys.
    Optional values are expressed as nullable types."""
    return {"name": name, "schema": {"type": "object", "properties": properties,
                                     "required": list(properties), "additionalProperties": False}}


def _record_usage(resp, model: str):
    u = getattr(resp, "usage", None)
    if u is not None:
        from app.agent import telemetry
        details = getattr(u, "prompt_tokens_details", None)
        # The configured name, not resp.model: the API returns a dated snapshot id that the
        # pricing table does not know.
        telemetry.add_usage(getattr(u, "prompt_tokens", 0), getattr(u, "completion_tokens", 0),
                            model, cached=getattr(details, "cached_tokens", 0) or 0,
                            cache_write=getattr(details, "cache_write_tokens", 0) or 0)


# Models that answered 400 to the explicit cache options (before GPT-5.6, e.g. gpt-4.1):
# they get a plain request and only the provider's implicit caching.
_NO_EXPLICIT_CACHE: set[str] = set()


def _request(model: str, system: str, user: str) -> dict:
    if model in _NO_EXPLICIT_CACHE:
        return {"messages": [{"role": "developer", "content": system},
                             {"role": "user", "content": user}]}
    # Prompt caching (GPT-5.6+): the static system prompt (with the response schema before it)
    # is the reusable prefix and ends at the only explicit breakpoint. In explicit mode the
    # variable user part after it is billed at the plain input rate, with no cache-write charge.
    return {"messages": [{"role": "developer",
                          "content": [{"type": "text", "text": system,
                                       "prompt_cache_breakpoint": {"mode": "explicit"}}]},
                         {"role": "user", "content": user}],
            "prompt_cache_options": {"mode": "explicit"}}


def _cache_options_rejected(exc: Exception, model: str) -> bool:
    if model in _NO_EXPLICIT_CACHE or getattr(exc, "status_code", None) != 400 \
            or "prompt_cache" not in str(exc):
        return False
    log.info("LLM %s does not support explicit prompt caching, sending plain requests", model)
    _NO_EXPLICIT_CACHE.add(model)
    return True


class OpenAILLM:
    def __init__(self, client, model, fallback: str | None = None, reasoning_effort: str = ""):
        self.client = client
        self.model = model
        self.fallback = fallback
        self.reasoning_effort = reasoning_effort

    async def _create(self, system: str, user: str, **kwargs):
        """One chat completion on the primary model; on any failure (after the SDK retries)
        the same request goes to the fallback model."""
        if self.reasoning_effort:
            kwargs["reasoning_effort"] = self.reasoning_effort
        from app.agent import telemetry
        models = [m for m in dict.fromkeys((self.model, self.fallback)) if m]
        for i, model in enumerate(models):
            t0 = time.monotonic()
            try:
                try:
                    resp = await self.client.chat.completions.create(
                        model=model, **_request(model, system, user), **kwargs)
                except Exception as exc:
                    if not _cache_options_rejected(exc, model):
                        raise
                    resp = await self.client.chat.completions.create(
                        model=model, **_request(model, system, user), **kwargs)
            except Exception as exc:
                telemetry.span("llm", model, t0, ok=False)
                if i == len(models) - 1:
                    raise
                log.warning("LLM %s failed (%s), retrying on %s", model, type(exc).__name__,
                            models[i + 1])
                continue
            telemetry.span("llm", model, t0)
            _record_usage(resp, model)
            return resp

    async def complete_json(self, system, user, schema: dict | None = None) -> dict:
        """JSON answer. With `schema` ({"name", "schema"}) the API enforces it (strict
        structured output); without it, any JSON object."""
        response_format = ({"type": "json_schema", "json_schema": {**schema, "strict": True}}
                           if schema else {"type": "json_object"})
        resp = await self._create(system, user, response_format=response_format)
        try:
            return json.loads(resp.choices[0].message.content or "{}")
        except Exception:
            return {}

    async def complete_text(self, system, user) -> str:
        resp = await self._create(system, user)
        return resp.choices[0].message.content or ""
