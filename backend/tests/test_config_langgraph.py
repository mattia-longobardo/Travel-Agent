import pytest

def test_langgraph_importable():
    import langgraph  # noqa
    from langchain_openai import ChatOpenAI  # noqa
    from langgraph.checkpoint.memory import MemorySaver  # noqa


@pytest.mark.parametrize("missing", ["SESSION_SECRET", "ADMIN_PASSWORD"])
def test_settings_fail_fast_without_secrets(monkeypatch, missing):
    from pydantic import ValidationError
    from app.config import Settings
    monkeypatch.delenv(missing, raising=False)
    with pytest.raises(ValidationError, match=missing.lower()):
        Settings(_env_file=None)


def test_settings_reject_empty_secret(monkeypatch):
    from pydantic import ValidationError
    from app.config import Settings
    monkeypatch.setenv("SESSION_SECRET", "")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
