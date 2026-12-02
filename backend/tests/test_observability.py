import os

from app.core.config import Settings
from app.core.observability import configure_langsmith


def test_configure_langsmith_sets_env_when_enabled(monkeypatch):
    for key in (
        "LANGSMITH_TRACING",
        "LANGCHAIN_TRACING_V2",
        "LANGSMITH_API_KEY",
        "LANGSMITH_PROJECT",
    ):
        monkeypatch.delenv(key, raising=False)

    settings = Settings(
        _env_file=None,
        langsmith_tracing=True,
        langsmith_api_key="ls-secret-test",
        langsmith_project="queryguard-ci",
    )

    enabled = configure_langsmith(settings)

    assert enabled is True
    assert os.environ["LANGSMITH_TRACING"] == "true"
    assert os.environ["LANGCHAIN_TRACING_V2"] == "true"
    assert os.environ["LANGSMITH_API_KEY"] == "ls-secret-test"
    assert os.environ["LANGSMITH_PROJECT"] == "queryguard-ci"


def test_configure_langsmith_disables_tracing_when_key_missing(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")

    settings = Settings(_env_file=None, langsmith_tracing=False, langsmith_api_key="")

    enabled = configure_langsmith(settings)

    assert enabled is False
    assert os.environ["LANGSMITH_TRACING"] == "false"
    assert os.environ["LANGCHAIN_TRACING_V2"] == "false"


def test_configure_langsmith_disables_tracing_when_enabled_flag_has_blank_key(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")

    settings = Settings(_env_file=None, langsmith_tracing=True, langsmith_api_key="   ")

    enabled = configure_langsmith(settings)

    assert enabled is False
    assert os.environ["LANGSMITH_TRACING"] == "false"
    assert os.environ["LANGCHAIN_TRACING_V2"] == "false"
