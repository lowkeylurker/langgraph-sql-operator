import os

from app.core.config import Settings


def configure_langsmith(settings: Settings) -> bool:
    """Propagate LangSmith tracing flags into process environment for the SDK."""
    if not settings.langsmith_enabled:
        os.environ["LANGSMITH_TRACING"] = "false"
        os.environ["LANGCHAIN_TRACING_V2"] = "false"
        return False

    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key.strip()

    endpoint = settings.langsmith_endpoint.strip()
    if endpoint:
        os.environ["LANGSMITH_ENDPOINT"] = endpoint

    agent_id = settings.langsmith_agent_id.strip()
    agent_environment = settings.langsmith_agent_environment.strip()
    if agent_id or agent_environment:
        # LangSmith SDK forbids setting both a project and an agent address in os.environ.
        os.environ.pop("LANGSMITH_PROJECT", None)
        if agent_id:
            os.environ["LANGSMITH_AGENT_ID"] = agent_id
        if agent_environment:
            os.environ["LANGSMITH_AGENT_ENVIRONMENT"] = agent_environment
    else:
        os.environ.pop("LANGSMITH_AGENT_ID", None)
        os.environ.pop("LANGSMITH_AGENT_ENVIRONMENT", None)
        os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project.strip() or "queryguard-dev"

    return True
