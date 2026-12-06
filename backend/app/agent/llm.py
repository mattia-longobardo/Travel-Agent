import json


def json_schema(name: str, properties: dict) -> dict:
    """A strict structured-output schema: every property required, no extra keys.
    Optional values are expressed as nullable types."""
    return {"name": name, "schema": {"type": "object", "properties": properties,
                                     "required": list(properties), "additionalProperties": False}}


def _record_usage(resp, model: str):
    u = getattr(resp, "usage", None)
    if u is not None:
        from app.agent import telemetry
        # The configured name, not resp.model: the API returns a dated snapshot id that the
        # pricing table does not know.
        telemetry.add_usage(getattr(u, "prompt_tokens", 0), getattr(u, "completion_tokens", 0), model)


class OpenAILLM:
    def __init__(self, client, model):
        self.client = client
        self.model = model

    async def complete_json(self, system, user, schema: dict | None = None) -> dict:
        """JSON answer. With `schema` ({"name", "schema"}) the API enforces it (strict
        structured output); without it, any JSON object."""
        response_format = ({"type": "json_schema", "json_schema": {**schema, "strict": True}}
                           if schema else {"type": "json_object"})
        resp = await self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format=response_format)
        _record_usage(resp, self.model)
        try:
            return json.loads(resp.choices[0].message.content or "{}")
        except Exception:
            return {}

    async def complete_text(self, system, user) -> str:
        resp = await self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
        _record_usage(resp, self.model)
        return resp.choices[0].message.content or ""
