from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.agent.runtime import AgentRuntime
from app.api.chat import router as chat_router
from app.api.health import router as health_router
from app.api.schema import router as schema_router
from app.core.config import Settings, get_settings
from app.core.observability import configure_langsmith


def create_app(
    settings: Settings | None = None,
    llm: BaseChatModel | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    active_settings = settings if settings is not None else get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        configure_langsmith(active_settings)
        cp_path = active_settings.resolved_checkpoint_database_path
        cp_path.parent.mkdir(parents=True, exist_ok=True)
        async with AsyncSqliteSaver.from_conn_string(str(cp_path)) as checkpointer:
            application.state.agent_runtime = AgentRuntime(
                settings=active_settings,
                checkpointer=checkpointer,
                override_llm=llm,
            )
            yield

    application = FastAPI(
        title="QueryGuard API",
        version="0.1.0",
        lifespan=lifespan,
    )

    if settings is not None:
        application.dependency_overrides[get_settings] = lambda: active_settings

    application.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(health_router)
    application.include_router(schema_router)
    application.include_router(chat_router)
    return application


app = create_app()
