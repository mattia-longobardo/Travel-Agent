from app.agent import telemetry


def test_accumulates_usage():
    tok = telemetry.start_run()
    telemetry.add_usage(10, 5, "gpt-main")
    telemetry.add_usage(3, 2, "gpt-fast")
    telemetry.add_usage(1, 1)
    snap = telemetry.snapshot()
    assert snap == {"prompt_tokens": 14, "completion_tokens": 8, "total_tokens": 22,
                    "by_model": {"gpt-main": {"prompt_tokens": 10, "completion_tokens": 5},
                                 "gpt-fast": {"prompt_tokens": 3, "completion_tokens": 2}}}
    telemetry.reset(tok)


def test_snapshot_without_run_is_zero():
    snap = telemetry.snapshot()
    assert snap == {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "by_model": {}}


def test_add_usage_outside_run_is_noop():
    telemetry.add_usage(5, 5)
    assert telemetry.snapshot()["total_tokens"] == 0
