from app.agent import telemetry


def test_accumulates_usage():
    tok = telemetry.start_run()
    telemetry.add_usage(10, 5, "gpt-main")
    telemetry.add_usage(3, 2, "gpt-fast")
    telemetry.add_usage(1, 1)
    snap = telemetry.snapshot()
    z = {"cached_tokens": 0, "cache_write_tokens": 0}
    assert snap == {"prompt_tokens": 14, "completion_tokens": 8, "total_tokens": 22,
                    "cached_tokens": 0, "search_cache_hits": 0, "search_cache_misses": 0,
                    "spans": [],
                    "by_model": {"gpt-main": {"prompt_tokens": 10, "completion_tokens": 5, **z},
                                 "gpt-fast": {"prompt_tokens": 3, "completion_tokens": 2, **z}}}
    telemetry.reset(tok)


def test_snapshot_without_run_is_zero():
    snap = telemetry.snapshot()
    assert snap == {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
                    "cached_tokens": 0, "search_cache_hits": 0, "search_cache_misses": 0,
                    "spans": [], "by_model": {}}


def test_add_usage_outside_run_is_noop():
    telemetry.add_usage(5, 5)
    assert telemetry.snapshot()["total_tokens"] == 0


def test_cached_tokens_cache_outcomes_and_spans():
    import time
    tok = telemetry.start_run()
    telemetry.add_usage(2000, 10, "gpt-6-luna", cached=1500, cache_write=0)
    telemetry.add_usage(1200, 10, "gpt-6-luna", cache_write=1100)
    for outcome in ("hit", "dedup", "miss"):
        telemetry.cache_result(outcome)
    telemetry.span("mcp", "lastminute__search_flights", time.monotonic(), cache="hit")
    telemetry.span("node", "flight", time.monotonic(), ok=False)
    snap = telemetry.snapshot()
    telemetry.reset(tok)
    assert snap["cached_tokens"] == 1500
    assert snap["by_model"]["gpt-6-luna"]["cache_write_tokens"] == 1100
    assert (snap["search_cache_hits"], snap["search_cache_misses"]) == (2, 1)
    assert [(s["kind"], s["name"], s["ok"]) for s in snap["spans"]] == [
        ("mcp", "lastminute__search_flights", True), ("node", "flight", False)]
    assert snap["spans"][0]["cache"] == "hit" and snap["spans"][0]["ms"] >= 0


def test_spans_are_capped():
    import time
    tok = telemetry.start_run()
    for _ in range(telemetry.MAX_SPANS + 5):
        telemetry.span("mcp", "t", time.monotonic())
    assert len(telemetry.snapshot()["spans"]) == telemetry.MAX_SPANS
    telemetry.reset(tok)
