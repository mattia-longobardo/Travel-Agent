import json, pytest
from app.agent.llm import OpenAILLM
from app.agent import telemetry

class FakeChat:
    def __init__(self, content, usage=None): self._content = content; self._usage = usage
    async def create(self, **kw):
        return type("R", (), {
            "choices": [type("C", (), {
                "message": type("M", (), {"content": self._content, "tool_calls": None})()})()],
            "usage": self._usage})()

class FakeClient:
    def __init__(self, content, usage=None):
        self.chat = type("X", (), {"completions": FakeChat(content, usage)})()

@pytest.mark.asyncio
async def test_complete_json_parses_object():
    llm = OpenAILLM(FakeClient('{"adults": 2}'), "gpt-5.4")
    out = await llm.complete_json("sys", "user")
    assert out["adults"] == 2

@pytest.mark.asyncio
async def test_complete_text_returns_string():
    llm = OpenAILLM(FakeClient("ciao"), "gpt-5.4")
    assert await llm.complete_text("s", "u") == "ciao"


@pytest.mark.asyncio
async def test_records_usage_into_telemetry():
    usage = type("U", (), {"prompt_tokens": 10, "completion_tokens": 4})()
    llm = OpenAILLM(FakeClient("ciao", usage), "gpt-5.4")
    tok = telemetry.start_run()
    await llm.complete_text("s", "u")
    assert telemetry.snapshot()["total_tokens"] == 14
    telemetry.reset(tok)


class SpyChat(FakeChat):
    async def create(self, **kw):
        self.kw = kw
        return await super().create(**kw)


@pytest.mark.asyncio
async def test_complete_json_with_schema_uses_strict_json_schema():
    from app.agent.llm import json_schema
    client = FakeClient('{"intent": "keep"}')
    client.chat.completions = SpyChat('{"intent": "keep"}')
    schema = json_schema("followup", {"intent": {"type": "string"}})
    out = await OpenAILLM(client, "m").complete_json("s", "u", schema=schema)
    rf = client.chat.completions.kw["response_format"]
    assert out == {"intent": "keep"}
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True
    assert rf["json_schema"]["schema"]["required"] == ["intent"]
    assert rf["json_schema"]["schema"]["additionalProperties"] is False


def _assert_strict(node, path="$"):
    """OpenAI strict mode: every object lists all its properties as required, no extras."""
    if isinstance(node, dict):
        if node.get("type") == "object":
            assert node["additionalProperties"] is False, path
            assert set(node["required"]) == set(node["properties"]), path
        for k, v in node.items():
            _assert_strict(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _assert_strict(v, f"{path}[{i}]")


def test_node_schemas_are_valid_strict_schemas():
    from app.agent.nodes import intake, scout
    for s in (intake.BRIEF_SCHEMA, scout.DESTINATIONS_SCHEMA, scout.HOTEL_DEST_SCHEMA,
              scout.INTENT_SCHEMA, scout.SPECIFIC_SCHEMA, scout.FOLLOWUP_SCHEMA):
        _assert_strict(s["schema"])


def test_openai_client_has_short_timeout_and_retries(monkeypatch):
    from app import deps
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    deps.get_settings.cache_clear(); deps.get_openai.cache_clear()
    try:
        client = deps.get_openai()
        assert client.timeout == 60 and client.max_retries == 2
    finally:
        deps.get_settings.cache_clear(); deps.get_openai.cache_clear()
