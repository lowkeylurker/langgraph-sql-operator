from pathlib import Path

from app.core.config import ROOT_DIR, Settings, get_settings


def test_settings_defaults_without_secrets():
    settings = Settings(_env_file=None)

    assert settings.app_env == "development"
    assert settings.backend_host == "0.0.0.0"
    assert settings.backend_port == 8000
    assert settings.cors_origins_list == ["http://localhost:5173"]
    assert settings.gemini_model == "gemini-2.5-flash"
    assert settings.llm_configured is False
    assert settings.langsmith_enabled is False
    assert settings.resolved_database_path == (ROOT_DIR / "data/business.db").resolve()
    assert (
        settings.resolved_checkpoint_database_path == (ROOT_DIR / "data/checkpoints.db").resolve()
    )
    assert settings.max_sql_retries == 3


def test_settings_parses_multiple_cors_origins_and_flags():
    settings = Settings(
        _env_file=None,
        cors_origins="http://localhost:5173, http://127.0.0.1:5173 , ",
        google_api_key="test-key",
        langsmith_tracing=True,
        langsmith_api_key="ls-key",
        database_path="/tmp/custom.db",
        checkpoint_database_path="/tmp/custom_cp.db",
        max_sql_retries=5,
    )

    assert settings.cors_origins_list == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
    assert settings.llm_configured is True
    assert settings.langsmith_enabled is True
    assert settings.resolved_database_path == Path("/tmp/custom.db")
    assert settings.resolved_checkpoint_database_path == Path("/tmp/custom_cp.db")
    assert settings.max_sql_retries == 5


def test_langsmith_disabled_when_tracing_true_but_key_missing():
    settings = Settings(
        _env_file=None,
        langsmith_tracing=True,
        langsmith_api_key="   ",
    )

    assert settings.langsmith_enabled is False


def test_get_settings_returns_cached_instance():
    get_settings.cache_clear()
    first = get_settings()
    second = get_settings()
    assert first is second
