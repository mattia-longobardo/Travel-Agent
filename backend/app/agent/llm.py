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


# Models that answered 400 to reasoning_effort "none" (e.g. gpt-6.1-sol: low..xhigh only):
# they get "low", the lowest effort they accept.
_NO_EFFORT_NONE: set[str] = set()


def _effort_none_rejected(exc: Exception, model: str, effort: str) -> bool:
    if effort != "none" or model in _NO_EFFORT_NONE or getattr(exc, "status_code", None) != 400 \
            or "reasoning_effort" not in str(exc):
        return False
    log.info("LLM %s does not support reasoning_effort none, sending low", model)
    _NO_EFFORT_NONE.add(model)
    return True


def _effort(model: str, effort: str) -> dict:
    if not effort:
        return {}
    return {"reasoning_effort": "low" if effort == "none" and model in _NO_EFFORT_NONE else effort}


class LLMOutputError(RuntimeError):
    """No model returned an answer that matches the requested contract."""


class OpenAILLM:
    def __init__(self, client, model, fallback: str | None = None, reasoning_effort: str = ""):
        self.client = client
        self.model = model
        self.fallback = fallback
        self.reasoning_effort = reasoning_effort

    async def _create(self, system: str, user: str, parse=None, **kwargs):
        """One chat completion on the primary model; on any failure (after the SDK retries)
        the same request goes to the fallback model. With ``parse``, an answer it rejects
        (invalid or off-schema output) also moves to the fallback model, and the result is
        ``parse(resp)``; when no model gives a valid answer it raises LLMOutputError."""
        from app.agent import telemetry
        models = [m for m in dict.fromkeys((self.model, self.fallback)) if m]
        for i, model in enumerate(models):
            t0 = time.monotonic()
            try:
                # Each rejected option is remembered and dropped once, so at most two retries.
                for attempt in range(3):
                    try:
                        resp = await self.client.chat.completions.create(
                            model=model, **_request(model, system, user),
                            **_effort(model, self.reasoning_effort), **kwargs)
                        break
                    except Exception as exc:
                        if attempt == 2 or not (_cache_options_rejected(exc, model) or
                                                _effort_none_rejected(exc, model,
                                                                      self.reasoning_effort)):
                            raise
            except Exception as exc:
                telemetry.span("llm", model, t0, ok=False)
                if i == len(models) - 1:
                    raise
                log.warning("LLM %s failed (%s), retrying on %s", model, type(exc).__name__,
                            models[i + 1])
                continue
            _record_usage(resp, model)
            if parse is None:
                telemetry.span("llm", model, t0)
                return resp
            try:
                out = parse(resp)
            except (ValueError, TypeError) as exc:  # pydantic.ValidationError is a ValueError
                telemetry.span("llm", model, t0, ok=False, error="invalid_output")
                log.warning("LLM %s returned invalid output (%s)", model, str(exc)[:200])
                if i == len(models) - 1:
                    raise LLMOutputError(f"{model}: invalid output") from exc
                continue
            telemetry.span("llm", model, t0)
            return out

    async def complete_json(self, system, user, schema=None) -> dict:
        """JSON object answer. ``schema`` is a contract model (Pydantic class, see
        app/agent/contracts.py): the API enforces its strict schema and the answer is validated
        against it; or a raw {"name", "schema"} that only the API enforces; or None for any
        JSON object. Invalid output from every model raises LLMOutputError, never a silent {}:
        the caller shows an error or uses its own fallback."""
        model = schema if isinstance(schema, type) else None
        if model is not None:
            from app.agent.contracts import strict_schema
            schema = strict_schema(model)
        response_format = ({"type": "json_schema", "json_schema": {**schema, "strict": True}}
                           if schema else {"type": "json_object"})

        def parse(resp):
            content = resp.choices[0].message.content or ""
            if model is not None:
                return model.model_validate_json(content).model_dump()
            data = json.loads(content)
            if not isinstance(data, dict):
                raise ValueError("not a JSON object")
            return data

        return await self._create(system, user, parse=parse, response_format=response_format)

    async def complete_text(self, system, user) -> str:
        resp = await self._create(system, user)
        return resp.choices[0].message.content or ""
