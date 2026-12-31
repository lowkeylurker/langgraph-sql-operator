from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field

DEFAULT_MAX_RETRIES = 3


class RouteDecision(BaseModel):
    intent: Literal["chitchat_or_out_of_scope", "database_task"] = Field(
        description=(
            "Choose 'database_task' when the user requests querying, inspecting, "
            "analyzing, inserting, updating, or deleting business data. Choose "
            "'chitchat_or_out_of_scope' for greetings or unrelated requests."
        )
    )
    reason: str = Field(description="Brief one-sentence explanation for observability.")


class EditReviewDecision(BaseModel):
    needs_confirmation: bool = Field(
        description=(
            "True when the operator-edited write SQL diverges from the original user request, "
            "uses suspicious or invalid business values, omits a targeted WHERE clause, or "
            "creates unintended broad mutation risk. False when the edit stays aligned and safe."
        )
    )
    reason: str = Field(
        description=(
            "Brief one-sentence explanation shown directly in the HITL approval card "
            "when confirmation is required."
        )
    )


class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    intent: Literal["chitchat_or_out_of_scope", "database_task"] | None
    retry_count: int
    last_sql: str | None
    last_sql_kind: Literal["read", "write"] | None
    last_sql_status: Literal["pending", "executed", "error", "aborted"] | None
    last_sql_attempt: int | None
    last_result: dict[str, Any] | None
    last_error: str | None


def extract_text_content(content: Any) -> str:
    """Normalize plain strings or Gemini multi-part content blocks into text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "".join(parts)
    return str(content)
