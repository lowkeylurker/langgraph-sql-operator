from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]


def _resolve_repo_path(raw_path: str) -> Path:
    """Resolve relative database paths against the repository root."""
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate
    return (ROOT_DIR / candidate).resolve()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", ROOT_DIR / "backend" / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    cors_origins: str = "http://localhost:5173"

    google_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    langsmith_tracing: bool = False
    langsmith_api_key: str = ""
    langsmith_project: str = "queryguard-dev"
    langsmith_endpoint: str = ""
    langsmith_agent_id: str = ""
    langsmith_agent_environment: str = ""

    database_path: str = "data/business.db"
    checkpoint_database_path: str = "data/checkpoints.db"
    max_sql_retries: int = Field(default=3, ge=1, le=10)

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def llm_configured(self) -> bool:
        return bool(self.google_api_key.strip())

    @property
    def langsmith_enabled(self) -> bool:
        return self.langsmith_tracing and bool(self.langsmith_api_key.strip())

    @property
    def resolved_database_path(self) -> Path:
        return _resolve_repo_path(self.database_path)

    @property
    def resolved_checkpoint_database_path(self) -> Path:
        return _resolve_repo_path(self.checkpoint_database_path)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
