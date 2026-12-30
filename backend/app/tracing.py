"""Chat traces to Phoenix (OpenInference over OTLP/HTTP).

One trace per chat turn: the turn (user message and final answer), the LangGraph nodes, every
LLM call (prompt, answer, tokens) and every MCP tool call. Traces of a chat share its
``session.id``, so Phoenix shows the whole conversation. The admin cost page stays in the app.

Off when ``PHOENIX_COLLECTOR_ENDPOINT`` is empty (tests, dev). ``phoenix.otel`` also reads
``PHOENIX_API_KEY`` and ``PHOENIX_PROJECT_NAME``. Spans leave through a BatchSpanProcessor in a
background thread: when Phoenix is down the export fails in the log, never in a chat.
"""
import json
import logging
import os
from contextlib import contextmanager

from openinference.instrumentation import using_attributes
from openinference.semconv.trace import OpenInferenceSpanKindValues as Kind
from openinference.semconv.trace import SpanAttributes as Attr
from opentelemetry import trace

log = logging.getLogger(__name__)

DEFAULT_PROJECT = "travel-agent"
# Full MCP answers (largest seen: trivago ~67 kB); the cap only guards against a runaway payload.
MAX_VALUE_CHARS = 500_000

# Proxy tracer: no-op until setup_tracing() sets the global provider.
_tracer = trace.get_tracer("travel-agent")


def setup_tracing() -> bool:
    """Register the Phoenix exporter and the OpenAI + LangChain instrumentors. Never raises:
    tracing must not stop the start-up."""
    if not os.environ.get("PHOENIX_COLLECTOR_ENDPOINT"):
        return False
    try:
        from phoenix.otel import register
        register(project_name=os.environ.get("PHOENIX_PROJECT_NAME") or DEFAULT_PROJECT,
                 batch=True, auto_instrument=True, verbose=False)
        _mute_mcp_sdk()
    except Exception:
        log.exception("Phoenix tracing not started")
        return False
    log.info("Phoenix tracing on")
    return True


def _mute_mcp_sdk() -> None:
    """The mcp SDK traces every JSON-RPC call ("MCP send initialize", "tools/list", ...), also
    as root traces without a session outside a chat. Our TOOL spans already cover the calls,
    so its tracer becomes a no-op.
    shortcut: patches the private mcp.shared._otel._tracer, check it on an mcp upgrade."""
    from mcp.shared import _otel
    _otel._tracer = trace.NoOpTracer()


def _clip(value) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text[:MAX_VALUE_CHARS]


def session(chat_id: int, user_id: int):
    """Adds session.id and user.id to the instrumented spans opened inside it."""
    return using_attributes(session_id=str(chat_id), user_id=str(user_id))


@contextmanager
def chat_turn(chat_id: int, user_id: int, content: str):
    """Root span of one agent run. session/user ids also reach the instrumented child spans."""
    attrs = {Attr.OPENINFERENCE_SPAN_KIND: Kind.CHAIN.value, Attr.INPUT_VALUE: _clip(content),
             Attr.SESSION_ID: str(chat_id), Attr.USER_ID: str(user_id)}
    with session(chat_id, user_id), _tracer.start_as_current_span("chat_turn", attributes=attrs) as span:
        yield span


def set_output(value, error: str | None = None) -> None:
    """Output of the current span (no-op outside a span); ``error`` marks it as failed."""
    span = trace.get_current_span()
    span.set_attribute(Attr.OUTPUT_VALUE, _clip(value))
    if error:
        span.set_status(trace.Status(trace.StatusCode.ERROR, error))


@contextmanager
def tool_span(tool: str, args: dict):
    """One MCP tool call; an exception marks the span as failed and propagates."""
    attrs = {Attr.OPENINFERENCE_SPAN_KIND: Kind.TOOL.value, Attr.TOOL_NAME: tool,
             Attr.TOOL_PARAMETERS: _clip(args), Attr.INPUT_VALUE: _clip(args)}
    with _tracer.start_as_current_span(tool, attributes=attrs) as span:
        yield span
