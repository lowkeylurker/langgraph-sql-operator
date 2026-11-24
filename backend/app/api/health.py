from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.config import Settings, get_settings

router = APIRouter(prefix="/api", tags=["health"])


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str = "queryguard-backend"
    environment: str
    llm_model: str
    llm_configured: bool
    langsmith_enabled: bool


@router.get("/health", response_model=HealthResponse)
def health_check(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    return HealthResponse(
        environment=settings.app_env,
        llm_model=settings.gemini_model,
        llm_configured=settings.llm_configured,
        langsmith_enabled=settings.langsmith_enabled,
    )
