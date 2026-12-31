import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph

from app.agent.graph import build_agent_graph
from app.agent.prompts import EDIT_REVIEW_SYSTEM_PROMPT
from app.agent.state import EditReviewDecision, RouteDecision, extract_text_content
from app.core.config import Settings
from app.db.guardrails import SqlGuardrailError, validate_write_sql

logger = logging.getLogger(__name__)
DEFAULT_INTERRUPT_SUMMARY = "Review and approve this database write operation before execution."


class _NoopChatModel(BaseChatModel):
    """Read-only placeholder model used solely to inspect persisted checkpoints without API keys."""

    @property
    def _llm_type(self) -> str:
        return "noop-checkpoint-inspector"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=""))])

    def bind_tools(self, tools: Any, **kwargs: Any) -> "_NoopChatModel":
        return self

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        return RunnableLambda(lambda _: RouteDecision(intent="database_task", reason="noop"))


class LlmNotConfiguredError(RuntimeError):
    """Raised when an operation requires an LLM but GOOGLE_API_KEY is not set."""


class ThreadBusyError(RuntimeError):
    """Raised when a thread already has an active stream or resume operation in flight."""


class InterruptNotFoundError(Exception):
    """Raised when a thread is not awaiting the expected HITL interrupt."""


class InvalidResumeEditError(ValueError):
    """Raised when edited SQL is missing or violates write guardrails."""


@dataclass(frozen=True)
class PendingEditReview:
    """Deferred business-rule review context streamed over SSE during edit_approve."""

    interrupt_id: str
    original_sql: str
    edited_sql: str
    messages: tuple[BaseMessage, ...]


@dataclass(frozen=True)
class PreparedResume:
    """Validated HITL resume state along with the thread's concurrency lease token."""

    graph: CompiledStateGraph
    config: dict[str, Any]
    lease_token: str
    pending_edit_review: PendingEditReview | None = None
    pending_write_sql: str | None = None


_STREAMABLE_ANSWER_NODES = frozenset({"sql_agent", "chitchat_respond"})


def _extract_stream_text_delta(chunk: Any) -> tuple[str, str] | None:
    if not isinstance(chunk, tuple) or len(chunk) != 2:
        return None
    msg_chunk, metadata = chunk
    if not isinstance(msg_chunk, AIMessage) or not isinstance(metadata, dict):
        return None
    node_name = metadata.get("langgraph_node")
    if node_name not in _STREAMABLE_ANSWER_NODES:
        return None
    if getattr(msg_chunk, "tool_calls", None) or getattr(msg_chunk, "tool_call_chunks", None):
        return None
    text = extract_text_content(msg_chunk.content)
    if not text:
        return None
    return str(node_name), text


def _now_ms() -> int:
    return int(time.time() * 1000)


def _extract_tool_sql(tool_call: dict[str, Any]) -> str:
    raw_args = tool_call.get("args")
    if not isinstance(raw_args, dict):
        return ""
    sql = raw_args.get("sql", "")
    return "" if sql is None else str(sql)


def _extract_tool_message_error(
    content: Any,
) -> tuple[str, Literal["warn", "error"]] | None:
    text = extract_text_content(content).strip()
    for prefix in (
        "TOOL_ROUTING_ERROR:",
        "TOOL_ARGS_ERROR:",
        "UNKNOWN_TOOL_ERROR:",
        "SQL_ERROR:",
    ):
        if text.startswith(prefix):
            detail = text[len(prefix) :].strip()
            if prefix == "SQL_ERROR:" and detail:
                detail = detail.splitlines()[0].strip()
            return (detail or text), "warn"
    if text.startswith("{"):
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return None
        if isinstance(parsed, dict) and parsed.get("status") == "error":
            return str(parsed.get("error") or "Tool execution failed."), "error"
    return None


def _parse_read_sql_payload(content: Any) -> tuple[str | None, dict[str, Any] | None]:
    text = extract_text_content(content).strip()
    if not text.startswith("{"):
        return None, None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None, None
    if not isinstance(parsed, dict) or parsed.get("status") != "ok":
        return None, None
    sql_val = parsed.get("sql")
    sql_str = str(sql_val) if isinstance(sql_val, str) else None
    columns = parsed.get("columns")
    rows = parsed.get("rows")
    row_count = parsed.get("row_count")
    execution_ms = parsed.get("execution_ms")
    if (
        isinstance(columns, list)
        and isinstance(rows, list)
        and isinstance(row_count, int)
        and isinstance(execution_ms, (int, float))
    ):
        return sql_str, {
            "columns": columns,
            "rows": rows,
            "rowCount": row_count,
            "executionMs": float(execution_ms),
        }
    return sql_str, None


_READ_TOOL_RUNNING_LABELS = {
    "list_tables": "Listing database tables",
    "get_table_schema": "Inspecting table schema",
    "execute_read_sql": "Executing read-only query",
}


def _tool_step_id(tool_name: str, tc_id: str) -> str | None:
    return f"{tool_name}_{tc_id}" if tc_id else None


def _step_event(
    node: str,
    label: str,
    status: Literal["running", "done", "warn", "error"],
    *,
    step_id: str | None = None,
    detail: str | None = None,
    sql: str | None = None,
    error_message: str | None = None,
) -> dict[str, Any]:
    step: dict[str, Any] = {
        "id": step_id or f"{node}_{uuid.uuid4().hex[:8]}",
        "node": node,
        "label": label,
        "status": status,
        "timestamp": _now_ms(),
    }
    if detail is not None:
        step["detail"] = detail
    if sql is not None:
        step["sql"] = sql
    if error_message is not None:
        step["errorMessage"] = error_message
    return {"type": "thinking_step", "step": step}


def _sql_meta_event(
    sql: str,
    kind: Literal["read", "write"],
    attempt: int,
    max_attempts: int,
    status: Literal["pending", "executed", "error", "aborted"],
) -> dict[str, Any]:
    return {
        "type": "sql_generated",
        "sqlMeta": {
            "sql": sql,
            "kind": kind,
            "attempt": attempt,
            "maxAttempts": max_attempts,
            "status": status,
        },
    }


def create_chat_model(settings: Settings) -> BaseChatModel:
    """Create the server-side Gemini chat model from validated Settings."""
    return ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        google_api_key=settings.google_api_key,
        temperature=0,
    )


@dataclass
class AgentRuntime:
    """Runtime service bridging FastAPI SSE endpoints with the compiled LangGraph agent."""

    settings: Settings
    checkpointer: BaseCheckpointSaver
    override_llm: BaseChatModel | None = None
    _active_threads: dict[str, str] = field(default_factory=dict, init=False, repr=False)
    _threads_guard: asyncio.Lock = field(default_factory=asyncio.Lock, init=False, repr=False)

    async def acquire_thread(self, thread_id: str) -> str:
        """Reserve exclusive execution access for thread_id and return a lease token."""
        lease_token = uuid.uuid4().hex
        async with self._threads_guard:
            if thread_id in self._active_threads:
                raise ThreadBusyError(
                    f"Thread '{thread_id}' already has an active operation in progress."
                )
            self._active_threads[thread_id] = lease_token
        return lease_token

    async def release_thread(self, thread_id: str, lease_token: str | None = None) -> None:
        """Release the active reservation for thread_id if the lease token matches."""
        async with self._threads_guard:
            if lease_token is None or self._active_threads.get(thread_id) == lease_token:
                self._active_threads.pop(thread_id, None)

    def _resolve_llm(self) -> BaseChatModel | None:
        if self.override_llm is not None:
            return self.override_llm
        if self.settings.llm_configured:
            return create_chat_model(self.settings)
        return None

    def _get_graph(self) -> CompiledStateGraph | None:
        llm = self._resolve_llm()
        if llm is None:
            return None
        return build_agent_graph(
            llm,
            self.settings.resolved_database_path,
            self.checkpointer,
            max_retries=self.settings.max_sql_retries,
        )

    def _get_read_only_graph(self) -> CompiledStateGraph:
        # Never instantiate ChatGoogleGenerativeAI just to inspect persisted checkpoint state.
        return build_agent_graph(
            _NoopChatModel(),
            self.settings.resolved_database_path,
            self.checkpointer,
            max_retries=self.settings.max_sql_retries,
        )

    def _extract_pending_interrupt(self, snapshot: Any) -> dict[str, Any] | None:
        next_nodes = tuple(getattr(snapshot, "next", ()) or ())
        if "write_tools" not in next_nodes:
            return None
        messages = snapshot.values.get("messages", [])
        if not messages:
            return None
        last_msg = messages[-1]
        for tc in getattr(last_msg, "tool_calls", None) or []:
            if tc.get("name") == "execute_write_sql":
                return {
                    "interruptId": str(tc["id"]),
                    "toolName": "execute_write_sql",
                    "sql": _extract_tool_sql(tc),
                    "summary": DEFAULT_INTERRUPT_SUMMARY,
                }
        return None

    async def get_thread_snapshot(self, thread_id: str) -> dict[str, Any]:
        """Return persisted thread state, active SQL/result, and pending HITL interrupt."""
        graph = self._get_read_only_graph()
        config = {"configurable": {"thread_id": thread_id}}
        snapshot = await graph.aget_state(config)
        values = snapshot.values or {}
        messages = values.get("messages", [])
        pending = self._extract_pending_interrupt(snapshot)

        active_sql = None
        if values.get("last_sql"):
            active_sql = {
                "sql": values["last_sql"],
                "kind": values.get("last_sql_kind") or "read",
                "attempt": int(values.get("last_sql_attempt") or 1),
                "maxAttempts": self.settings.max_sql_retries,
                "status": values.get("last_sql_status") or "pending",
            }

        return {
            "threadId": thread_id,
            "exists": bool(messages or pending),
            "pendingInterrupt": pending,
            "activeSql": active_sql,
            "activeResult": values.get("last_result"),
            "messageCount": len(messages),
        }

    async def stream_turn(
        self,
        thread_id: str,
        message: str,
        is_disconnected: Any,
        *,
        lease_token: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Stream a user prompt through the LangGraph agent and yield UI SSE events."""
        own_lease: str | None = None
        if lease_token is None:
            try:
                own_lease = await self.acquire_thread(thread_id)
            except ThreadBusyError as exc:
                yield {"type": "error", "message": str(exc)}
                return

        try:
            graph = self._get_graph()
            if graph is None:
                yield {
                    "type": "error",
                    "message": "GOOGLE_API_KEY is not configured on the backend server.",
                }
                return

            if not self.settings.resolved_database_path.is_file():
                yield {
                    "type": "error",
                    "message": (
                        "Database file not found. Run 'make seed' to initialize business.db."
                    ),
                }
                return

            config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 24}
            snapshot = await graph.aget_state(config)
            pending = self._extract_pending_interrupt(snapshot)
            if pending is not None:
                yield {
                    "type": "error",
                    "message": (
                        "This thread has a pending write approval "
                        f"(interruptId: {pending['interruptId']}). "
                        "Resolve it via POST /api/chat/resume before sending a new message."
                    ),
                }
                return

            intent_step_id = f"intent_router_{uuid.uuid4().hex[:8]}"
            yield _step_event(
                "intent_router",
                "Analyzing request intent",
                "running",
                step_id=intent_step_id,
            )

            async for event in self._consume_graph_stream(
                graph,
                {"messages": [HumanMessage(content=message)], "last_sql_attempt": None},
                config,
                is_disconnected,
                intent_step_id=intent_step_id,
            ):
                yield event
        finally:
            if own_lease is not None:
                await self.release_thread(thread_id, own_lease)

    async def _review_edited_sql(
        self,
        messages: list[BaseMessage] | tuple[BaseMessage, ...],
        original_sql: str,
        edited_sql: str,
    ) -> EditReviewDecision | None:
        llm = self._resolve_llm()
        if llm is None:
            return None
        user_request = next(
            (
                extract_text_content(msg.content)
                for msg in reversed(messages)
                if isinstance(msg, HumanMessage)
            ),
            "",
        )
        reviewer = llm.with_structured_output(EditReviewDecision)
        review_prompt = (
            f"User request: {user_request or '(not available)'}\n"
            f"Original proposed SQL: {original_sql}\n"
            f"Operator edited SQL: {edited_sql}"
        )
        decision = await reviewer.ainvoke(
            [
                SystemMessage(content=EDIT_REVIEW_SYSTEM_PROMPT),
                HumanMessage(content=review_prompt),
            ]
        )
        if isinstance(decision, EditReviewDecision):
            return decision
        return None

    async def prepare_resume(
        self,
        *,
        thread_id: str,
        interrupt_id: str,
        action: Literal["approve", "reject", "edit_approve"],
        reason: str | None = None,
        edited_sql: str | None = None,
    ) -> PreparedResume:
        """Validate and apply an operator's HITL decision to the checkpointed graph state."""
        graph = self._get_graph()
        if graph is None:
            raise LlmNotConfiguredError("GOOGLE_API_KEY is not configured on the backend server.")

        lease_token = await self.acquire_thread(thread_id)
        try:
            config: dict[str, Any] = {
                "configurable": {"thread_id": thread_id},
                "recursion_limit": 24,
            }
            snapshot = await graph.aget_state(config)
            pending = self._extract_pending_interrupt(snapshot)
            if pending is None or pending["interruptId"] != interrupt_id:
                raise InterruptNotFoundError(
                    f"No active interrupt '{interrupt_id}' pending for thread '{thread_id}'."
                )

            last_ai_msg = snapshot.values["messages"][-1]
            if action == "approve":
                return PreparedResume(
                    graph=graph,
                    config=config,
                    lease_token=lease_token,
                    pending_write_sql=pending["sql"],
                )

            if action == "edit_approve":
                if not edited_sql or not edited_sql.strip():
                    raise InvalidResumeEditError("editedSql is required for edit_approve.")
                try:
                    normalized_sql = validate_write_sql(edited_sql)
                except SqlGuardrailError as exc:
                    raise InvalidResumeEditError(f"Invalid write SQL: {exc}") from exc

                original_sql = pending["sql"]
                updated_tool_calls = [
                    {**tc, "args": {"sql": normalized_sql}} if tc["id"] == interrupt_id else tc
                    for tc in last_ai_msg.tool_calls
                ]
                updated_ai = last_ai_msg.model_copy(update={"tool_calls": updated_tool_calls})
                await graph.aupdate_state(
                    config,
                    {
                        "messages": [updated_ai],
                        "last_sql": normalized_sql,
                        "last_sql_kind": "write",
                        "last_sql_status": "pending",
                        "last_sql_attempt": 1,
                    },
                )
                return PreparedResume(
                    graph=graph,
                    config=config,
                    lease_token=lease_token,
                    pending_edit_review=PendingEditReview(
                        interrupt_id=interrupt_id,
                        original_sql=original_sql,
                        edited_sql=normalized_sql,
                        messages=tuple(snapshot.values.get("messages", [])),
                    ),
                    pending_write_sql=normalized_sql,
                )

            # action == "reject"
            rejection_msg = ToolMessage(
                tool_call_id=interrupt_id,
                name="execute_write_sql",
                content=(
                    "REJECTED_BY_USER: The operator aborted this write operation. "
                    f"Reason: {reason or 'Cancelled by administrator.'} "
                    "The database was not modified."
                ),
            )
            await graph.aupdate_state(
                config,
                {
                    "messages": [rejection_msg],
                    "last_sql_status": "aborted",
                    "last_error": None,
                },
                as_node="write_tools",
            )
            return PreparedResume(graph=graph, config=config, lease_token=lease_token)
        except BaseException:
            await self.release_thread(thread_id, lease_token)
            raise

    async def stream_resume(
        self,
        prepared: PreparedResume,
        action: Literal["approve", "reject", "edit_approve"],
        is_disconnected: Any,
    ) -> AsyncIterator[dict[str, Any]]:
        """Resume a paused graph after HITL approval/rejection and emit SSE events."""
        thread_id = str(prepared.config["configurable"]["thread_id"])
        try:
            if action == "reject":
                snapshot = await prepared.graph.aget_state(prepared.config)
                values = snapshot.values or {}
                aborted_sql = values.get("last_sql")
                if aborted_sql:
                    yield _sql_meta_event(
                        str(aborted_sql),
                        "write",
                        int(values.get("last_sql_attempt") or 1),
                        self.settings.max_sql_retries,
                        "aborted",
                    )

            if action == "edit_approve" and prepared.pending_edit_review is not None:
                review_ctx = prepared.pending_edit_review
                review_step_id = f"review_edited_write_{uuid.uuid4().hex[:8]}"
                yield _step_event(
                    "review_edited_write",
                    "Reviewing edited SQL against request & business rules",
                    "running",
                    step_id=review_step_id,
                    sql=review_ctx.edited_sql,
                )
                review_decision = await self._review_edited_sql(
                    review_ctx.messages,
                    review_ctx.original_sql,
                    review_ctx.edited_sql,
                )
                if review_decision is not None and review_decision.needs_confirmation:
                    summary = review_decision.reason.strip() or DEFAULT_INTERRUPT_SUMMARY
                    yield _sql_meta_event(
                        review_ctx.edited_sql,
                        "write",
                        1,
                        self.settings.max_sql_retries,
                        "pending",
                    )
                    yield _step_event(
                        "review_edited_write",
                        "Edited SQL requires re-confirmation",
                        "warn",
                        step_id=review_step_id,
                        sql=review_ctx.edited_sql,
                    )
                    yield {
                        "type": "hitl_interrupt",
                        "interrupt": {
                            "interruptId": review_ctx.interrupt_id,
                            "toolName": "execute_write_sql",
                            "sql": review_ctx.edited_sql,
                            "summary": summary,
                        },
                    }
                    return
                if review_decision is not None:
                    yield _step_event(
                        "review_edited_write",
                        "Edited SQL passed intent & business-rule review",
                        "done",
                        step_id=review_step_id,
                        detail=review_decision.reason.strip() or None,
                    )
                else:
                    yield _step_event(
                        "review_edited_write",
                        "Edited SQL passed guardrail checks",
                        "done",
                        step_id=review_step_id,
                    )

            yield _step_event(
                "hitl_gate",
                f"Operator decision received ({action})",
                "warn" if action == "reject" else "done",
            )

            write_step_id: str | None = None
            if action in ("approve", "edit_approve") and prepared.pending_write_sql is not None:
                write_step_id = f"execute_write_sql_{uuid.uuid4().hex[:8]}"
                yield _step_event(
                    "execute_write_sql",
                    "Executing approved write operation",
                    "running",
                    step_id=write_step_id,
                    sql=prepared.pending_write_sql,
                )

            async for event in self._consume_graph_stream(
                prepared.graph,
                None,
                prepared.config,
                is_disconnected,
                write_step_id=write_step_id,
            ):
                yield event
        finally:
            await self.release_thread(thread_id, prepared.lease_token)

    async def _consume_graph_stream(
        self,
        graph: CompiledStateGraph,
        graph_input: dict[str, Any] | None,
        config: dict[str, Any],
        is_disconnected: Any,
        *,
        intent_step_id: str | None = None,
        write_step_id: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        max_attempts = self.settings.max_sql_retries
        tool_sql_by_id: dict[str, str] = {}
        streamed_answer_nodes: set[str] = set()
        try:
            async for stream_item in graph.astream(
                graph_input,
                config,
                stream_mode=["updates", "messages"],
            ):
                if not isinstance(stream_item, tuple) or len(stream_item) != 2:
                    continue

                mode, chunk = stream_item
                if mode == "messages":
                    delta_info = _extract_stream_text_delta(chunk)
                    if delta_info is not None:
                        node_name, text = delta_info
                        streamed_answer_nodes.add(node_name)
                        yield {"type": "answer_delta", "delta": text}
                    continue

                if mode != "updates" or not isinstance(chunk, dict):
                    continue

                if await is_disconnected():
                    return

                for node_name, update in chunk.items():
                    if node_name == "__interrupt__" or not isinstance(update, dict):
                        continue
                    skip_answer_delta = node_name in streamed_answer_nodes
                    streamed_answer_nodes.discard(node_name)
                    if node_name == "sql_agent":
                        for msg in update.get("messages") or []:
                            for tc in getattr(msg, "tool_calls", None) or []:
                                tc_id = tc.get("id")
                                if tc_id is not None and tc.get("name") in (
                                    "execute_read_sql",
                                    "execute_write_sql",
                                ):
                                    tool_sql_by_id[str(tc_id)] = _extract_tool_sql(tc)
                    for sse_evt in self._translate_update(
                        node_name,
                        update,
                        max_attempts,
                        tool_sql_by_id=tool_sql_by_id,
                        intent_step_id=intent_step_id,
                        write_step_id=write_step_id,
                        skip_answer_delta=skip_answer_delta,
                    ):
                        yield sse_evt

            if await is_disconnected():
                return

            snapshot = await graph.aget_state(config)
            pending = self._extract_pending_interrupt(snapshot)
            if pending is not None:
                yield _step_event(
                    "hitl_gate",
                    "Execution paused prior to execute_write_sql",
                    "warn",
                    sql=pending["sql"],
                )
                yield {"type": "hitl_interrupt", "interrupt": pending}
                return

            yield {"type": "done"}
        except Exception:
            logger.exception("Unhandled error during agent stream execution")
            yield {
                "type": "error",
                "message": "Agent execution failed unexpectedly. Check backend logs for details.",
            }

    def _translate_update(
        self,
        node_name: str,
        update: dict[str, Any],
        max_attempts: int,
        *,
        tool_sql_by_id: dict[str, str] | None = None,
        intent_step_id: str | None = None,
        write_step_id: str | None = None,
        skip_answer_delta: bool = False,
    ) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []

        if node_name == "intent_router":
            intent = update.get("intent")
            events.append(
                _step_event(
                    "intent_router",
                    f"Classified intent as {intent}",
                    "done",
                    step_id=intent_step_id,
                )
            )
            return events

        if node_name in ("chitchat_respond", "retry_exhausted_respond"):
            if skip_answer_delta:
                return events
            msgs = update.get("messages") or []
            if msgs:
                text = extract_text_content(msgs[-1].content)
                if text:
                    events.append({"type": "answer_delta", "delta": text})
            return events

        if node_name == "sql_agent":
            msgs = update.get("messages") or []
            if not msgs:
                return events
            ai_msg = msgs[-1]
            tool_calls = getattr(ai_msg, "tool_calls", None) or []
            attempt = int(update.get("last_sql_attempt") or 1)
            if tool_calls:
                for tc in tool_calls:
                    name = str(tc.get("name") or "")
                    tc_id = str(tc.get("id") or "")
                    running_label = _READ_TOOL_RUNNING_LABELS.get(name)
                    if running_label is not None:
                        events.append(
                            _step_event(
                                name,
                                running_label,
                                "running",
                                step_id=_tool_step_id(name, tc_id),
                                sql=_extract_tool_sql(tc) if name == "execute_read_sql" else None,
                            )
                        )
                    if name == "execute_read_sql":
                        events.append(
                            _sql_meta_event(
                                _extract_tool_sql(tc), "read", attempt, max_attempts, "pending"
                            )
                        )
                    elif name == "execute_write_sql":
                        events.append(
                            _sql_meta_event(
                                _extract_tool_sql(tc), "write", attempt, max_attempts, "pending"
                            )
                        )
            elif not skip_answer_delta:
                text = extract_text_content(ai_msg.content)
                if text:
                    events.append({"type": "answer_delta", "delta": text})
            return events

        if node_name == "read_tools":
            msgs = update.get("messages") or []
            read_sql_msgs = [m for m in msgs if getattr(m, "name", None) == "execute_read_sql"]
            is_multi_read = len(read_sql_msgs) > 1
            errors_in_batch = sum(
                1 for m in read_sql_msgs if _extract_tool_message_error(m.content) is not None
            )
            current_retry = max(int(update.get("retry_count", 0)) - errors_in_batch, 0)
            read_idx = 0

            for msg in msgs:
                tool_name = getattr(msg, "name", "read_tools")
                tc_id = str(getattr(msg, "tool_call_id", "") or "")
                msg_error = _extract_tool_message_error(msg.content)

                if tool_name == "list_tables":
                    step_id = _tool_step_id(tool_name, tc_id)
                    if msg_error is not None:
                        err_text, status_kind = msg_error
                        events.append(
                            _step_event(
                                "list_tables",
                                "Failed to list database tables",
                                status_kind,
                                step_id=step_id,
                                error_message=err_text,
                            )
                        )
                    else:
                        events.append(
                            _step_event(
                                "list_tables",
                                "Listed database tables",
                                "done",
                                step_id=step_id,
                            )
                        )
                elif tool_name == "get_table_schema":
                    step_id = _tool_step_id(tool_name, tc_id)
                    if msg_error is not None:
                        err_text, status_kind = msg_error
                        events.append(
                            _step_event(
                                "get_table_schema",
                                "Failed to inspect table schema",
                                status_kind,
                                step_id=step_id,
                                error_message=err_text,
                            )
                        )
                    else:
                        events.append(
                            _step_event(
                                "get_table_schema",
                                "Inspected table schema & sample rows",
                                "done",
                                step_id=step_id,
                            )
                        )
                elif tool_name == "execute_read_sql":
                    step_id = _tool_step_id(tool_name, tc_id)
                    read_idx += 1
                    is_last_read = read_idx == len(read_sql_msgs)
                    mapped_sql = (tool_sql_by_id or {}).get(tc_id)
                    if is_multi_read:
                        attempt_num = current_retry + 1
                    else:
                        attempt_num = int(update.get("last_sql_attempt") or 1)

                    if msg_error is not None:
                        err_text, status_kind = msg_error
                        sql_str = mapped_sql or (update.get("last_sql") or "")
                        is_routing_block = (
                            extract_text_content(msg.content)
                            .strip()
                            .startswith("TOOL_ROUTING_ERROR:")
                        )
                        if not is_routing_block:
                            current_retry += 1
                        label = (
                            "Blocked read query in mixed read/write batch"
                            if is_routing_block
                            else f"SQL error detected (attempt {attempt_num}/{max_attempts})"
                        )
                        events.append(
                            _step_event(
                                "execute_read_sql",
                                label,
                                status_kind,
                                step_id=step_id,
                                sql=sql_str,
                                error_message=err_text,
                            )
                        )
                        events.append(
                            _sql_meta_event(sql_str, "read", attempt_num, max_attempts, "error")
                        )
                    else:
                        parsed_sql, parsed_result = _parse_read_sql_payload(msg.content)
                        sql_str = parsed_sql or mapped_sql or (update.get("last_sql") or "")
                        result = (
                            update.get("last_result")
                            if (is_last_read and update.get("last_result") is not None)
                            else parsed_result
                        )
                        events.append(
                            _step_event(
                                "execute_read_sql",
                                f"Executed read-only query ({result['rowCount']} rows)"
                                if result
                                else "Executed read-only query",
                                "done",
                                step_id=step_id,
                                sql=sql_str,
                            )
                        )
                        events.append(
                            _sql_meta_event(sql_str, "read", attempt_num, max_attempts, "executed")
                        )
                        if result is not None:
                            events.append({"type": "sql_result", "result": result})
                else:
                    err_text = msg_error[0] if msg_error is not None else "Tool call rejected."
                    status_kind = msg_error[1] if msg_error is not None else "warn"
                    events.append(
                        _step_event(
                            tool_name,
                            f"Blocked {tool_name} in read_tools",
                            status_kind,
                            step_id=_tool_step_id(tool_name, tc_id),
                            sql=(tool_sql_by_id or {}).get(tc_id),
                            error_message=err_text,
                        )
                    )
            return events

        if node_name == "write_tools":
            err = update.get("last_error")
            sql_str = update.get("last_sql") or ""
            attempt = int(update.get("last_sql_attempt") or 1)
            if err is not None:
                events.append(
                    _step_event(
                        "execute_write_sql",
                        "Write query rejected or failed",
                        "error",
                        step_id=write_step_id,
                        sql=sql_str,
                        error_message=err,
                    )
                )
                events.append(_sql_meta_event(sql_str, "write", attempt, max_attempts, "error"))
            else:
                events.append(
                    _step_event(
                        "execute_write_sql",
                        "Executed approved write operation",
                        "done",
                        step_id=write_step_id,
                        sql=sql_str,
                    )
                )
                events.append(_sql_meta_event(sql_str, "write", attempt, max_attempts, "executed"))
            return events

        return events
