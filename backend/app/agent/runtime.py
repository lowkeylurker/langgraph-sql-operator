import logging
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Literal

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph

from app.agent.graph import build_agent_graph
from app.agent.state import RouteDecision, extract_text_content
from app.core.config import Settings
from app.db.guardrails import SqlGuardrailError, validate_write_sql

logger = logging.getLogger(__name__)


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


class InterruptNotFoundError(Exception):
    """Raised when a thread is not awaiting the expected HITL interrupt."""


class InvalidResumeEditError(ValueError):
    """Raised when edited SQL is missing or violates write guardrails."""


def _now_ms() -> int:
    return int(time.time() * 1000)


def _extract_tool_sql(tool_call: dict[str, Any]) -> str:
    raw_args = tool_call.get("args")
    if not isinstance(raw_args, dict):
        return ""
    sql = raw_args.get("sql", "")
    return "" if sql is None else str(sql)


def _step_event(
    node: str,
    label: str,
    status: Literal["running", "done", "warn", "error"],
    *,
    detail: str | None = None,
    sql: str | None = None,
    error_message: str | None = None,
) -> dict[str, Any]:
    step: dict[str, Any] = {
        "id": f"{node}_{uuid.uuid4().hex[:8]}",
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
        # Build graph with configured LLM or _NoopChatModel just to inspect checkpointer state.
        llm = self._resolve_llm() or _NoopChatModel()
        return build_agent_graph(
            llm,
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
                    "summary": "Review and approve this database write operation before execution.",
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
                "attempt": max(int(values.get("retry_count", 0)), 1),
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
    ) -> AsyncIterator[dict[str, Any]]:
        """Stream a user prompt through the LangGraph agent and yield UI SSE events."""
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
                "message": "Database file not found. Run 'make seed' to initialize business.db.",
            }
            return

        yield _step_event("intent_router", "Analyzing request intent", "running")

        config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 24}
        async for event in self._consume_graph_stream(
            graph,
            {"messages": [HumanMessage(content=message)]},
            config,
            is_disconnected,
        ):
            yield event

    async def prepare_resume(
        self,
        *,
        thread_id: str,
        interrupt_id: str,
        action: Literal["approve", "reject", "edit_approve"],
        reason: str | None = None,
        edited_sql: str | None = None,
    ) -> tuple[CompiledStateGraph, dict[str, Any]]:
        """Validate and apply an operator's HITL decision to the checkpointed graph state."""
        graph = self._get_graph()
        if graph is None:
            raise InvalidResumeEditError("GOOGLE_API_KEY is not configured on the backend server.")

        config: dict[str, Any] = {"configurable": {"thread_id": thread_id}, "recursion_limit": 24}
        snapshot = await graph.aget_state(config)
        pending = self._extract_pending_interrupt(snapshot)
        if pending is None or pending["interruptId"] != interrupt_id:
            raise InterruptNotFoundError(
                f"No active interrupt '{interrupt_id}' pending for thread '{thread_id}'."
            )

        last_ai_msg = snapshot.values["messages"][-1]
        if action == "approve":
            return graph, config

        if action == "edit_approve":
            if not edited_sql or not edited_sql.strip():
                raise InvalidResumeEditError("editedSql is required for edit_approve.")
            try:
                normalized_sql = validate_write_sql(edited_sql)
            except SqlGuardrailError as exc:
                raise InvalidResumeEditError(f"Invalid write SQL: {exc}") from exc

            updated_tool_calls = [
                {**tc, "args": {"sql": normalized_sql}} if tc["id"] == interrupt_id else tc
                for tc in last_ai_msg.tool_calls
            ]

            updated_ai = AIMessage(
                id=last_ai_msg.id,
                content=last_ai_msg.content,
                tool_calls=updated_tool_calls,
            )
            await graph.aupdate_state(
                config,
                {
                    "messages": [updated_ai],
                    "last_sql": normalized_sql,
                    "last_sql_kind": "write",
                    "last_sql_status": "pending",
                },
            )
            return graph, config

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
        return graph, config

    async def stream_resume(
        self,
        graph: CompiledStateGraph,
        config: dict[str, Any],
        action: Literal["approve", "reject", "edit_approve"],
        is_disconnected: Any,
    ) -> AsyncIterator[dict[str, Any]]:
        """Resume a paused graph after HITL approval/rejection and emit SSE events."""
        if action == "reject":
            snapshot = await graph.aget_state(config)
            aborted_sql = (snapshot.values or {}).get("last_sql")
            if aborted_sql:
                yield _sql_meta_event(
                    str(aborted_sql),
                    "write",
                    1,
                    self.settings.max_sql_retries,
                    "aborted",
                )

        yield _step_event(
            "hitl_gate",
            f"Operator decision received ({action})",
            "warn" if action == "reject" else "done",
        )
        async for event in self._consume_graph_stream(graph, None, config, is_disconnected):
            yield event

    async def _consume_graph_stream(
        self,
        graph: CompiledStateGraph,
        graph_input: dict[str, Any] | None,
        config: dict[str, Any],
        is_disconnected: Any,
    ) -> AsyncIterator[dict[str, Any]]:
        max_attempts = self.settings.max_sql_retries
        try:
            async for mode, chunk in graph.astream(
                graph_input,
                config,
                stream_mode=["updates", "messages"],
            ):
                if await is_disconnected():
                    return

                if mode != "updates" or not isinstance(chunk, dict):
                    continue

                for node_name, update in chunk.items():
                    if node_name == "__interrupt__" or not isinstance(update, dict):
                        continue
                    for sse_evt in self._translate_update(node_name, update, max_attempts):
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
    ) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []

        if node_name == "intent_router":
            intent = update.get("intent")
            events.append(
                _step_event(
                    "intent_router",
                    f"Classified intent as {intent}",
                    "done",
                )
            )
            return events

        if node_name in ("chitchat_respond", "retry_exhausted_respond"):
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
            if tool_calls:
                for tc in tool_calls:
                    name = tc.get("name")
                    if name == "execute_read_sql":
                        events.append(
                            _sql_meta_event(
                                _extract_tool_sql(tc), "read", 1, max_attempts, "pending"
                            )
                        )
                    elif name == "execute_write_sql":
                        events.append(
                            _sql_meta_event(
                                _extract_tool_sql(tc), "write", 1, max_attempts, "pending"
                            )
                        )
            else:
                text = extract_text_content(ai_msg.content)
                if text:
                    events.append({"type": "answer_delta", "delta": text})
            return events

        if node_name == "read_tools":
            for msg in update.get("messages") or []:
                tool_name = getattr(msg, "name", "read_tools")
                if tool_name == "list_tables":
                    events.append(_step_event("list_tables", "Listed database tables", "done"))
                elif tool_name == "get_table_schema":
                    events.append(
                        _step_event(
                            "get_table_schema", "Inspected table schema & sample rows", "done"
                        )
                    )
                elif tool_name == "execute_read_sql":
                    err = update.get("last_error")
                    sql_str = update.get("last_sql") or ""
                    retry_num = int(update.get("retry_count", 0))
                    if err is not None:
                        events.append(
                            _step_event(
                                "execute_read_sql",
                                f"SQL error detected (attempt {retry_num}/{max_attempts})",
                                "warn",
                                sql=sql_str,
                                error_message=err,
                            )
                        )
                        events.append(
                            _sql_meta_event(sql_str, "read", retry_num, max_attempts, "error")
                        )
                    else:
                        result = update.get("last_result")
                        attempt_num = max(retry_num + 1, 1)
                        events.append(
                            _step_event(
                                "execute_read_sql",
                                f"Executed read-only query ({result['rowCount']} rows)"
                                if result
                                else "Executed read-only query",
                                "done",
                                sql=sql_str,
                            )
                        )
                        events.append(
                            _sql_meta_event(sql_str, "read", attempt_num, max_attempts, "executed")
                        )
                        if result is not None:
                            events.append({"type": "sql_result", "result": result})
            return events

        if node_name == "write_tools":
            err = update.get("last_error")
            sql_str = update.get("last_sql") or ""
            if err is not None:
                events.append(
                    _step_event(
                        "execute_write_sql",
                        "Write query rejected or failed",
                        "error",
                        sql=sql_str,
                        error_message=err,
                    )
                )
                events.append(_sql_meta_event(sql_str, "write", 1, max_attempts, "error"))
            else:
                events.append(
                    _step_event(
                        "execute_write_sql",
                        "Executed approved write operation",
                        "done",
                        sql=sql_str,
                    )
                )
                events.append(_sql_meta_event(sql_str, "write", 1, max_attempts, "executed"))
            return events

        return events
