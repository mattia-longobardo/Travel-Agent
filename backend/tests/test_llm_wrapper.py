import pytest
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
    from app.agent.nodes import plan, understand
    for s in (understand.UNDERSTANDING_SCHEMA, plan.DESTINATIONS_SCHEMA, plan.HOTEL_DEST_SCHEMA):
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


class FailingChat:
    def __init__(self, fail_models, content="ok", usage=None):
        self.fail_models, self.content, self.usage, self.calls = fail_models, content, usage, []

    async def create(self, **kw):
        self.calls.append(kw)
        if kw["model"] in self.fail_models:
            raise RuntimeError("model unavailable")
        return await FakeChat(self.content, self.usage).create(**kw)


def _client(chat):
    c = FakeClient("")
    c.chat.completions = chat
    return c


@pytest.mark.asyncio
async def test_static_prompt_is_the_cached_prefix_and_effort_is_sent():
    chat = FailingChat(set())
    await OpenAILLM(_client(chat), "gpt-6-luna", reasoning_effort="none").complete_text("sys", "u")
    kw = chat.calls[0]
    assert kw["prompt_cache_options"] == {"mode": "explicit"}
    dev, user = kw["messages"]
    assert dev["role"] == "developer"
    assert dev["content"] == [{"type": "text", "text": "sys",
                               "prompt_cache_breakpoint": {"mode": "explicit"}}]
    assert user == {"role": "user", "content": "u"}  # after the breakpoint: never written
    assert kw["reasoning_effort"] == "none"


@pytest.mark.asyncio
async def test_empty_effort_is_not_sent():
    chat = FailingChat(set())
    await OpenAILLM(_client(chat), "gpt-4.1").complete_text("s", "u")
    assert "reasoning_effort" not in chat.calls[0]


@pytest.mark.asyncio
async def test_fallback_model_answers_when_primary_fails():
    usage = type("U", (), {"prompt_tokens": 10, "completion_tokens": 2})()
    chat = FailingChat({"gpt-6.1-terra"}, content="ciao", usage=usage)
    llm = OpenAILLM(_client(chat), "gpt-6.1-terra", fallback="gpt-6-luna")
    tok = telemetry.start_run()
    assert await llm.complete_text("s", "u") == "ciao"
    snap = telemetry.snapshot()
    telemetry.reset(tok)
    assert [c["model"] for c in chat.calls] == ["gpt-6.1-terra", "gpt-6-luna"]
    assert list(snap["by_model"]) == ["gpt-6-luna"]  # usage priced on the model that answered
    assert [(s["name"], s["ok"]) for s in snap["spans"]] == [("gpt-6.1-terra", False),
                                                            ("gpt-6-luna", True)]


@pytest.mark.asyncio
async def test_error_when_primary_and_fallback_fail():
    chat = FailingChat({"a", "b"})
    with pytest.raises(RuntimeError):
        await OpenAILLM(_client(chat), "a", fallback="b").complete_json("s", "u")
    assert len(chat.calls) == 2


@pytest.mark.asyncio
async def test_records_cached_and_cache_write_tokens():
    details = type("D", (), {"cached_tokens": 1024, "cache_write_tokens": 0})()
    usage = type("U", (), {"prompt_tokens": 1500, "completion_tokens": 20,
                           "prompt_tokens_details": details})()
    tok = telemetry.start_run()
    await OpenAILLM(_client(FailingChat(set(), usage=usage)), "gpt-6-luna").complete_text("s", "u")
    snap = telemetry.snapshot()
    telemetry.reset(tok)
    assert snap["cached_tokens"] == 1024
    assert snap["by_model"]["gpt-6-luna"]["cached_tokens"] == 1024


def test_graph_models_come_from_settings(monkeypatch):
    from app import deps
    from app.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "openai_model", "m-main")
    monkeypatch.setattr(s, "openai_model_fallback", "m-main-fb")
    monkeypatch.setattr(s, "openai_model_fast", "m-fast")
    monkeypatch.setattr(s, "openai_model_fast_fallback", "m-fast-fb")
    monkeypatch.setattr(s, "openai_reasoning_effort", "low")
    seen = {}
    monkeypatch.setattr(deps, "get_openai", lambda: object())
    monkeypatch.setattr(deps, "build_graph",
                        lambda llm, mcp, checkpointer=None, llm_fast=None, providers=None:
                        seen.update(llm=llm, fast=llm_fast))
    deps.get_graph.cache_clear()
    try:
        deps.get_graph()
    finally:
        deps.get_graph.cache_clear()
    assert (seen["llm"].model, seen["llm"].fallback) == ("m-main", "m-main-fb")
    assert (seen["fast"].model, seen["fast"].fallback) == ("m-fast", "m-fast-fb")
    assert seen["fast"].reasoning_effort == "low"


@pytest.mark.asyncio
async def test_model_without_cache_options_gets_a_plain_request():
    from app.agent import llm as llm_mod

    class Rejecting(FailingChat):
        async def create(self, **kw):
            self.calls.append(kw)
            if "prompt_cache_options" in kw:
                err = RuntimeError("Error code: 400 - prompt_cache_options is not supported")
                err.status_code = 400
                raise err
            return await FakeChat(self.content).create(**kw)

    chat = Rejecting(set(), content="ciao")
    llm_mod._NO_EXPLICIT_CACHE.discard("old-model")
    llm = OpenAILLM(_client(chat), "old-model", fallback="other")
    assert await llm.complete_text("sys", "u") == "ciao"
    assert await llm.complete_text("sys", "u") == "ciao"
    # One rejected call, then plain requests on the same model; the fallback is not used.
    assert [("prompt_cache_options" in c, c["model"]) for c in chat.calls] == [
        (True, "old-model"), (False, "old-model"), (False, "old-model")]
    assert chat.calls[1]["messages"][0] == {"role": "developer", "content": "sys"}
    llm_mod._NO_EXPLICIT_CACHE.discard("old-model")


@pytest.mark.asyncio
async def test_effort_none_rejected_sends_low_on_the_same_model():
    from app.agent import llm as llm_mod

    class Rejecting(FailingChat):
        async def create(self, **kw):
            self.calls.append(kw)
            if kw.get("reasoning_effort") == "none":
                err = RuntimeError("Error code: 400 - Unsupported value: 'reasoning_effort' does "
                                   "not support 'none' with this model.")
                err.status_code = 400
                raise err
            return await FakeChat(self.content).create(**kw)

    chat = Rejecting(set(), content="ciao")
    llm_mod._NO_EFFORT_NONE.discard("sol")
    llm = OpenAILLM(_client(chat), "sol", fallback="luna", reasoning_effort="none")
    assert await llm.complete_text("sys", "u") == "ciao"
    assert await llm.complete_text("sys", "u") == "ciao"
    # One rejected call, then "low" on the same model; the fallback is not used.
    assert [(c["reasoning_effort"], c["model"]) for c in chat.calls] == [
        ("none", "sol"), ("low", "sol"), ("low", "sol")]
    llm_mod._NO_EFFORT_NONE.discard("sol")


# --- M2: validated contracts --------------------------------------------------------------------

class SeqChat:
    """Answers in order; records the model of each request."""
    def __init__(self, answers): self.answers = list(answers); self.models = []
    async def create(self, **kw):
        self.models.append(kw["model"])
        content = self.answers.pop(0)
        return type("R", (), {"choices": [type("C", (), {
            "message": type("M", (), {"content": content})()})()], "usage": None})()


def _seq_client(*answers):
    client = FakeClient("")
    client.chat.completions = SeqChat(answers)
    return client


@pytest.mark.asyncio
async def test_off_contract_output_moves_to_the_fallback_model():
    from app.agent.contracts import SearchPlan
    client = _seq_client('{"destinations": [{"name": "Lisbona"}]}', '{"destinations": []}')
    tok = telemetry.start_run()
    try:
        out = await OpenAILLM(client, "main", "reserve").complete_json("s", "u", schema=SearchPlan)
        spans = telemetry.snapshot()["spans"]
    finally:
        telemetry.reset(tok)
    assert out == {"destinations": []}
    assert client.chat.completions.models == ["main", "reserve"]
    assert [(s["name"], s["ok"]) for s in spans] == [("main", False), ("reserve", True)]
    assert spans[0]["error"] == "invalid_output"


@pytest.mark.asyncio
async def test_invalid_output_on_every_model_raises_a_typed_error():
    from app.agent.contracts import BriefDelta
    from app.agent.llm import LLMOutputError
    client = _seq_client("not json", '{"adults": 2}')
    with pytest.raises(LLMOutputError):
        await OpenAILLM(client, "main", "reserve").complete_json("s", "u", schema=BriefDelta)


@pytest.mark.asyncio
async def test_invalid_json_without_contract_is_an_error_not_an_empty_dict():
    from app.agent.llm import LLMOutputError
    with pytest.raises(LLMOutputError):
        await OpenAILLM(_seq_client("{broken"), "main").complete_json("s", "u")


def test_contract_schemas_are_strict():
    from app.agent.contracts import BriefDelta, ProviderError, SearchPlan, strict_schema
    for model in (BriefDelta, SearchPlan, ProviderError):
        schema = strict_schema(model)["schema"]
        _assert_strict(schema)
        assert "$defs" not in schema and "$ref" not in str(schema)


@pytest.mark.asyncio
async def test_invalid_llm_output_in_understand_is_a_visible_error_not_a_crash():
    from app.agent.nodes.understand import REPHRASE_MESSAGE, understand_node
    llm = OpenAILLM(_seq_client("[]", "{}"), "main", "reserve")
    out = await understand_node({"last_message": "Lisbona a maggio"}, llm)
    assert out["intent"] == "chat" and out["final_message"] == REPHRASE_MESSAGE


@pytest.mark.asyncio
async def test_invalid_llm_output_in_plan_falls_back_without_crashing():
    from app.agent.nodes.plan import plan_node
    llm = OpenAILLM(_seq_client(*["{}"] * 8), "main")
    out = await plan_node({"constraints": {"destination_hint": "al mare"}, "origin_iata": ["MXP"]}, llm)
    assert out["destinations"] == [] and "riformularla" in out["final_message"]
