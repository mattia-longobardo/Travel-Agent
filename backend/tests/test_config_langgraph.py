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


@pytest.mark.parametrize("password,ok", [("x" * 11, False), ("x" * 12, True)])
def test_admin_password_min_length(monkeypatch, password, ok):
    from pydantic import ValidationError
    from app.config import Settings
    monkeypatch.setenv("ADMIN_PASSWORD", password)
    if ok:
        assert Settings(_env_file=None).admin_password == password
    else:
        with pytest.raises(ValidationError, match="admin_password"):
            Settings(_env_file=None)
