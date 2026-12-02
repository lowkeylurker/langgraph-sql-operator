import json
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sse_starlette.sse import EventSourceResponse

from app.agent.runtime import (
    AgentRuntime,
    InterruptNotFoundError,
    InvalidResumeEditError,
)

router = APIRouter(prefix="/api", tags=["chat"])


class ChatStreamRequest(BaseModel):
    """Payload to start or continue a conversational turn over SSE."""

    thread_id: str = Field(min_length=1)
    message: str = Field(min_length=1)


class ChatResumeRequest(BaseModel):
    """Operator decision payload to resume a paused HITL interrupt."""

    model_config = ConfigDict(populate_by_name=True)

    thread_id: str = Field(min_length=1)
    interrupt_id: str = Field(min_length=1)
    action: Literal["approve", "reject", "edit_approve"]
    reason: str | None = None
    edited_sql: str | None = Field(default=None, alias="editedSql")


class HitlInterruptPayload(BaseModel):
    """Pending write tool call awaiting human operator review."""

    model_config = ConfigDict(populate_by_name=True)

    interrupt_id: str = Field(alias="interruptId")
    tool_name: Literal["execute_write_sql"] = Field(alias="toolName")
    sql: str
    summary: str


class SqlMetaPayload(BaseModel):
    """Metadata describing the latest generated SQL statement in a thread."""

    model_config = ConfigDict(populate_by_name=True)

    sql: str
    kind: Literal["read", "write"]
    attempt: int
    max_attempts: int = Field(alias="maxAttempts")
    status: Literal["pending", "executed", "error", "aborted"]


class ThreadStateResponse(BaseModel):
    """Persisted checkpoint snapshot returned for thread inspection."""

    model_config = ConfigDict(populate_by_name=True)

    thread_id: str = Field(alias="threadId")
    exists: bool
    pending_interrupt: HitlInterruptPayload | None = Field(default=None, alias="pendingInterrupt")
    active_sql: SqlMetaPayload | None = Field(default=None, alias="activeSql")
    active_result: dict[str, Any] | None = Field(default=None, alias="activeResult")
    message_count: int = Field(alias="messageCount")


def get_agent_runtime(request: Request) -> AgentRuntime:
    """Resolve the lifespan-initialized AgentRuntime from FastAPI app state."""
    runtime = getattr(request.app.state, "agent_runtime", None)
    if runtime is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Agent runtime is not initialized.",
        )
    return runtime


@router.post("/chat/stream")
async def stream_chat(
    payload: ChatStreamRequest,
    request: Request,
    runtime: Annotated[AgentRuntime, Depends(get_agent_runtime)],
) -> EventSourceResponse:
    """Stream agent reasoning steps, SQL metadata/results, and answers over SSE."""
    prompt = payload.message.strip()
    if not prompt:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Message must not be blank.",
        )

    async def event_generator():
        async for event in runtime.stream_turn(
            payload.thread_id,
            prompt,
            request.is_disconnected,
        ):
            yield {"data": json.dumps(event, ensure_ascii=False)}

    return EventSourceResponse(event_generator())


@router.post("/chat/resume")
async def resume_chat(
    payload: ChatResumeRequest,
    request: Request,
    runtime: Annotated[AgentRuntime, Depends(get_agent_runtime)],
) -> EventSourceResponse:
    """Validate an operator HITL decision and stream resumed graph execution."""
    if payload.action == "edit_approve" and (
        payload.edited_sql is None or not payload.edited_sql.strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="editedSql is required when action is 'edit_approve'.",
        )

    try:
        graph, config = await runtime.prepare_resume(
            thread_id=payload.thread_id,
            interrupt_id=payload.interrupt_id,
            action=payload.action,
            reason=payload.reason,
            edited_sql=payload.edited_sql,
        )
    except InterruptNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except InvalidResumeEditError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    async def event_generator():
        async for event in runtime.stream_resume(
            graph,
            config,
            payload.action,
            request.is_disconnected,
        ):
            yield {"data": json.dumps(event, ensure_ascii=False)}

    return EventSourceResponse(event_generator())


@router.get(
    "/threads/{thread_id}",
    response_model=ThreadStateResponse,
    response_model_by_alias=True,
)
async def get_thread_state(
    thread_id: str,
    runtime: Annotated[AgentRuntime, Depends(get_agent_runtime)],
) -> ThreadStateResponse:
    """Inspect persisted checkpoint state for a thread without requiring LLM calls."""
    snapshot = await runtime.get_thread_snapshot(thread_id)
    return ThreadStateResponse.model_validate(snapshot)
