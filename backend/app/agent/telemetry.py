import contextvars

_acc: contextvars.ContextVar[dict | None] = contextvars.ContextVar("telemetry_acc", default=None)


def start_run():
    return _acc.set({"prompt_tokens": 0, "completion_tokens": 0})


def add_usage(prompt: int, completion: int) -> None:
    acc = _acc.get()
    if acc is not None:
        acc["prompt_tokens"] += int(prompt or 0)
        acc["completion_tokens"] += int(completion or 0)


def snapshot() -> dict:
    acc = _acc.get() or {"prompt_tokens": 0, "completion_tokens": 0}
    return {"prompt_tokens": acc["prompt_tokens"], "completion_tokens": acc["completion_tokens"],
            "total_tokens": acc["prompt_tokens"] + acc["completion_tokens"]}


def reset(token) -> None:
    try:
        _acc.reset(token)
    except Exception:
        pass


def mcp_result(ok: bool, error: str | None = None) -> None:
    """Record the outcome of one MCP search call in the current run."""
    acc = _acc.get()
    if acc is None:
        return
    if ok:
        acc["mcp_ok"] = acc.get("mcp_ok", 0) + 1
    else:
        acc["mcp_failed"] = acc.get("mcp_failed", 0) + 1
        acc["mcp_error"] = error


def mcp_unavailable() -> str | None:
    """The last MCP error when the run made MCP calls and none succeeded, else None."""
    acc = _acc.get() or {}
    if acc.get("mcp_failed") and not acc.get("mcp_ok"):
        return acc.get("mcp_error") or "mcp_unavailable"
    return None
