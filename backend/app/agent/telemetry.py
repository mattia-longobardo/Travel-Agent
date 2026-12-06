import contextvars
import time

_acc: contextvars.ContextVar[dict | None] = contextvars.ContextVar("telemetry_acc", default=None)

# A run with flexible dates makes ~80 MCP calls; past this the spans are dropped, the
# counters still count.
MAX_SPANS = 500


def start_run():
    return _acc.set({"prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0,
                     "cache_write_tokens": 0, "t0": time.monotonic(), "spans": []})


def add_usage(prompt: int, completion: int, model: str | None = None,
              cached: int = 0, cache_write: int = 0) -> None:
    acc = _acc.get()
    if acc is not None:
        counts = {"prompt_tokens": int(prompt or 0), "completion_tokens": int(completion or 0),
                  "cached_tokens": int(cached or 0), "cache_write_tokens": int(cache_write or 0)}
        for k, v in counts.items():
            acc[k] = acc.get(k, 0) + v
        if model:
            m = acc.setdefault("by_model", {}).setdefault(model, dict.fromkeys(counts, 0))
            for k, v in counts.items():
                m[k] = m.get(k, 0) + v


def span(kind: str, name: str, t0: float, ok: bool = True, **extra) -> None:
    """Record one timed step of the run: kind is node, mcp or llm; t0 is its
    time.monotonic() start."""
    acc = _acc.get()
    if acc is None or len(acc.setdefault("spans", [])) >= MAX_SPANS:
        return
    now = time.monotonic()
    acc["spans"].append({"kind": kind, "name": name,
                         "start_ms": int((t0 - acc.get("t0", t0)) * 1000),
                         "ms": int((now - t0) * 1000), "ok": ok, **extra})


def cache_result(outcome: str) -> None:
    """Search cache outcome of one MCP call: hit (Redis), dedup (joined an identical call in
    flight) or miss."""
    acc = _acc.get()
    if acc is not None:
        key = "search_cache_misses" if outcome == "miss" else "search_cache_hits"
        acc[key] = acc.get(key, 0) + 1


def snapshot() -> dict:
    acc = _acc.get() or {}
    prompt, completion = acc.get("prompt_tokens", 0), acc.get("completion_tokens", 0)
    by_model = {k: dict(v) for k, v in (acc.get("by_model") or {}).items()}
    return {"prompt_tokens": prompt, "completion_tokens": completion,
            "total_tokens": prompt + completion,
            "cached_tokens": acc.get("cached_tokens", 0),
            "search_cache_hits": acc.get("search_cache_hits", 0),
            "search_cache_misses": acc.get("search_cache_misses", 0),
            "spans": list(acc.get("spans") or []) + [
                {"kind": "provider", "name": name, "ok": not p["calls_failed"], **p}
                for name, p in sorted((acc.get("providers") or {}).items())],
            "by_model": by_model}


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


def provider_result(provider: str, ok: bool, error: str | None = None) -> None:
    """Outcome of one call to a provider: per-provider counters and the last error, stored in
    run_telemetry.spans as one "provider" span per provider at the end of the run."""
    acc = _acc.get()
    if acc is None:
        return
    p = acc.setdefault("providers", {}).setdefault(provider, {"calls_ok": 0, "calls_failed": 0})
    p["calls_ok" if ok else "calls_failed"] += 1
    if error:
        p["error"] = error


def failed_providers() -> list[str]:
    """Providers that were called in this run and never answered."""
    acc = _acc.get() or {}
    return [name for name, p in (acc.get("providers") or {}).items() if p["calls_failed"] and not p["calls_ok"]]


def mcp_unavailable() -> str | None:
    """The last MCP error when the run made MCP calls and none succeeded, else None."""
    acc = _acc.get() or {}
    if acc.get("mcp_failed") and not acc.get("mcp_ok"):
        return acc.get("mcp_error") or "mcp_unavailable"
    return None
