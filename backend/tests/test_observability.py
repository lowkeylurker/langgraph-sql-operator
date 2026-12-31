import os

from app.core.config import Settings
from app.core.observability import configure_langsmith


def test_configure_langsmith_sets_project_when_no_agent_address(monkeypatch):
    for key in (
        "LANGSMITH_TRACING",
        "LANGCHAIN_TRACING_V2",
        "LANGSMITH_API_KEY",
        "LANGSMITH_PROJECT",
        "LANGSMITH_ENDPOINT",
        "LANGSMITH_AGENT_ID",
        "LANGSMITH_AGENT_ENVIRONMENT",
    ):
        monkeypatch.delenv(key, raising=False)

    settings = Settings(
        _env_file=None,
        langsmith_tracing=True,
        langsmith_api_key="ls-secret-test",
        langsmith_project="queryguard-ci",
        langsmith_endpoint="https://aws.api.smith.langchain.com",
    )

    enabled = configure_langsmith(settings)

    assert enabled is True
    assert os.environ["LANGSMITH_TRACING"] == "true"
    assert os.environ["LANGCHAIN_TRACING_V2"] == "true"
    assert os.environ["LANGSMITH_API_KEY"] == "ls-secret-test"
    assert os.environ["LANGSMITH_PROJECT"] == "queryguard-ci"
    assert os.environ["LANGSMITH_ENDPOINT"] == "https://aws.api.smith.langchain.com"
    assert "LANGSMITH_AGENT_ID" not in os.environ
    assert "LANGSMITH_AGENT_ENVIRONMENT" not in os.environ


def test_configure_langsmith_prefers_agent_address_over_project(monkeypatch):
    monkeypatch.setenv("LANGSMITH_PROJECT", "stale-project")
    for key in (
        "LANGSMITH_TRACING",
        "LANGCHAIN_TRACING_V2",
        "LANGSMITH_API_KEY",
        "LANGSMITH_ENDPOINT",
        "LANGSMITH_AGENT_ID",
        "LANGSMITH_AGENT_ENVIRONMENT",
    ):
        monkeypatch.delenv(key, raising=False)

    settings = Settings(
        _env_file=None,
        langsmith_tracing=True,
        langsmith_api_key="ls-secret-test",
        langsmith_project="queryguard-ci",
        langsmith_endpoint="https://aws.api.smith.langchain.com",
        langsmith_agent_id="queryguard",
        langsmith_agent_environment="local",
    )

    enabled = configure_langsmith(settings)

    assert enabled is True
    assert os.environ["LANGSMITH_TRACING"] == "true"
    assert os.environ["LANGCHAIN_TRACING_V2"] == "true"
    assert os.environ["LANGSMITH_API_KEY"] == "ls-secret-test"
    assert os.environ["LANGSMITH_ENDPOINT"] == "https://aws.api.smith.langchain.com"
    assert os.environ["LANGSMITH_AGENT_ID"] == "queryguard"
    assert os.environ["LANGSMITH_AGENT_ENVIRONMENT"] == "local"
    assert "LANGSMITH_PROJECT" not in os.environ


def test_configure_langsmith_omits_optional_env_when_blank(monkeypatch):
    for key in (
        "LANGSMITH_ENDPOINT",
        "LANGSMITH_AGENT_ID",
        "LANGSMITH_AGENT_ENVIRONMENT",
    ):
        monkeypatch.delenv(key, raising=False)

    settings = Settings(
        _env_file=None,
        langsmith_tracing=True,
        langsmith_api_key="ls-secret-test",
        langsmith_project="queryguard-ci",
        langsmith_endpoint="   ",
        langsmith_agent_id="",
        langsmith_agent_environment="",
    )

    enabled = configure_langsmith(settings)

    assert enabled is True
    assert "LANGSMITH_ENDPOINT" not in os.environ
    assert "LANGSMITH_AGENT_ID" not in os.environ
    assert "LANGSMITH_AGENT_ENVIRONMENT" not in os.environ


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
