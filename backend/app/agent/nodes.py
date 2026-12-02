import asyncio
from pathlib import Path
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool, ToolException
from langgraph.graph import END
from pydantic import ValidationError

from app.agent.prompts import (
    CHITCHAT_SYSTEM_PROMPT,
    INTENT_ROUTER_SYSTEM_PROMPT,
    SQL_AGENT_SYSTEM_PROMPT,
)
from app.agent.state import AgentState, RouteDecision, extract_text_content
from app.agent.tools import DbToolBundle, run_read_sql_detailed, run_write_sql_detailed


def _normalize_tool_args(raw_args: Any) -> dict[str, Any] | None:
    if raw_args is None:
        return {}
    if isinstance(raw_args, dict):
        return raw_args
    return None


def _extract_sql_arg(tool_call: dict[str, Any]) -> str:
    args = _normalize_tool_args(tool_call.get("args"))
    if args is None:
        return ""
    sql = args.get("sql", "")
    return "" if sql is None else str(sql)


def _invoke_tool_safely(tool: BaseTool, name: str, raw_args: Any) -> str:
    args = _normalize_tool_args(raw_args)
    if args is None:
        return (
            f"TOOL_ARGS_ERROR: Invalid arguments for '{name}': "
            f"expected an object, got {type(raw_args).__name__}."
        )
    try:
        return str(tool.invoke(args))
    except (ValidationError, ToolException, TypeError, ValueError) as exc:
        return f"TOOL_ARGS_ERROR: Invalid arguments for '{name}': {exc}"


def _recent_conversational_messages(
    messages: list[AnyMessage],
    limit: int,
) -> list[AnyMessage]:
    """Keep only user and plain assistant messages so slicing never orphans ToolMessages."""
    if limit <= 0:
        return []
    conversational = [
        msg
        for msg in messages
        if isinstance(msg, HumanMessage)
        or (isinstance(msg, AIMessage) and not getattr(msg, "tool_calls", None))
    ]
    return conversational[-limit:]


def create_graph_nodes(
    llm: BaseChatModel,
    db_path: Path,
    tools: DbToolBundle,
    *,
    max_retries: int,
) -> dict[str, Any]:
    """Build node callables and conditional routers for QueryGuard's StateGraph."""
    structured_router = llm.with_structured_output(RouteDecision)
    llm_with_tools = llm.bind_tools(tools.all_tools)

    async def intent_router(state: AgentState) -> dict[str, Any]:
        recent_messages = _recent_conversational_messages(state["messages"], 6)
        decision = await structured_router.ainvoke(
            [SystemMessage(content=INTENT_ROUTER_SYSTEM_PROMPT), *recent_messages]
        )
        intent = decision.intent if isinstance(decision, RouteDecision) else "database_task"
        return {
            "intent": intent,
            "retry_count": 0,
            "last_sql": None,
            "last_sql_kind": None,
            "last_sql_status": None,
            "last_sql_attempt": None,
            "last_result": None,
            "last_error": None,
        }

    async def chitchat_respond(state: AgentState) -> dict[str, Any]:
        recent_messages = _recent_conversational_messages(state["messages"], 8)
        response = await llm.ainvoke(
            [SystemMessage(content=CHITCHAT_SYSTEM_PROMPT), *recent_messages]
        )
        ai_msg = response.model_copy(update={"content": extract_text_content(response.content)})
        return {"messages": [ai_msg]}

    async def sql_agent(state: AgentState) -> dict[str, Any]:
        response = await llm_with_tools.ainvoke(
            [SystemMessage(content=SQL_AGENT_SYSTEM_PROMPT), *state["messages"]]
        )
        tool_calls = getattr(response, "tool_calls", None) or []
        ai_msg = response.model_copy(
            update={
                "content": extract_text_content(response.content),
                "tool_calls": tool_calls,
            }
        )
        retry_count = state.get("retry_count", 0)
        updates: dict[str, Any] = {"messages": [ai_msg]}
        for tc in tool_calls:
            if tc["name"] == "execute_read_sql":
                updates["last_sql"] = _extract_sql_arg(tc)
                updates["last_sql_kind"] = "read"
                updates["last_sql_status"] = "pending"
                updates["last_sql_attempt"] = retry_count + 1
            elif tc["name"] == "execute_write_sql":
                updates["last_sql"] = _extract_sql_arg(tc)
                updates["last_sql_kind"] = "write"
                updates["last_sql_status"] = "pending"
                updates["last_sql_attempt"] = 1
        return updates

    async def read_tools_node(state: AgentState) -> dict[str, Any]:
        last_msg = state["messages"][-1]
        tool_calls = getattr(last_msg, "tool_calls", None) or []

        # Guard against mixed read+write tool batches bypassing write_tools interrupt.
        if any(tc["name"] == "execute_write_sql" for tc in tool_calls):
            err_msg = "execute_write_sql must be invoked alone without read tools in the same turn."
            error_msgs = [
                ToolMessage(
                    tool_call_id=tc["id"],
                    name=tc["name"],
                    content=f"TOOL_ROUTING_ERROR: {err_msg}",
                )
                for tc in tool_calls
            ]
            return {
                "messages": error_msgs,
                "last_sql_status": "error",
                "last_error": err_msg,
                "last_sql_attempt": state.get("last_sql_attempt"),
            }

        retry_count = state.get("retry_count", 0)
        last_sql = state.get("last_sql")
        last_sql_kind = state.get("last_sql_kind")
        last_sql_status = state.get("last_sql_status")
        last_sql_attempt = state.get("last_sql_attempt")
        last_result = state.get("last_result")
        last_error: str | None = None
        tool_messages: list[ToolMessage] = []

        for tc in tool_calls:
            name = tc["name"]
            raw_args = tc.get("args")
            tc_id = tc["id"]

            if name == "list_tables":
                obs = await asyncio.to_thread(
                    _invoke_tool_safely,
                    tools.list_tables,
                    name,
                    raw_args,
                )
            elif name == "get_table_schema":
                obs = await asyncio.to_thread(
                    _invoke_tool_safely,
                    tools.get_table_schema,
                    name,
                    raw_args,
                )
            elif name == "execute_read_sql":
                sql_text = _extract_sql_arg(tc)
                obs, ui_res, err = await asyncio.to_thread(
                    run_read_sql_detailed,
                    db_path,
                    sql_text,
                )
                last_sql = sql_text
                last_sql_kind = "read"
                last_sql_attempt = retry_count + 1
                if err is not None:
                    retry_count += 1
                    last_error = err
                    last_sql_status = "error"
                else:
                    last_error = None
                    last_sql_status = "executed"
                    last_result = ui_res
            else:
                obs = f"UNKNOWN_TOOL_ERROR: Tool '{name}' is not permitted in read_tools."

            tool_messages.append(ToolMessage(tool_call_id=tc_id, name=name, content=obs))

        return {
            "messages": tool_messages,
            "retry_count": retry_count,
            "last_sql": last_sql,
            "last_sql_kind": last_sql_kind,
            "last_sql_status": last_sql_status,
            "last_sql_attempt": last_sql_attempt,
            "last_result": last_result,
            "last_error": last_error,
        }

    async def write_tools_node(state: AgentState) -> dict[str, Any]:
        last_msg = state["messages"][-1]
        tool_calls = getattr(last_msg, "tool_calls", None) or []
        tool_messages: list[ToolMessage] = []
        last_sql = state.get("last_sql")
        last_sql_status = state.get("last_sql_status")
        last_error: str | None = None

        for tc in tool_calls:
            if tc["name"] != "execute_write_sql":
                tool_messages.append(
                    ToolMessage(
                        tool_call_id=tc["id"],
                        name=tc["name"],
                        content="TOOL_ROUTING_ERROR: Only execute_write_sql is allowed here.",
                    )
                )
                continue

            sql_text = _extract_sql_arg(tc)
            obs, err = await asyncio.to_thread(run_write_sql_detailed, db_path, sql_text)
            last_sql = sql_text
            if err is not None:
                last_sql_status = "error"
                last_error = err
            else:
                last_sql_status = "executed"
                last_error = None
            tool_messages.append(
                ToolMessage(tool_call_id=tc["id"], name="execute_write_sql", content=obs)
            )

        return {
            "messages": tool_messages,
            "last_sql": last_sql,
            "last_sql_kind": "write",
            "last_sql_status": last_sql_status,
            "last_sql_attempt": state.get("last_sql_attempt") or 1,
            "last_error": last_error,
        }

    async def retry_exhausted_respond(state: AgentState) -> dict[str, Any]:
        last_err = state.get("last_error") or "Unknown SQL execution error."
        message = (
            f"I could not complete this query after {max_retries} attempts due to repeated "
            f"SQL errors (`{last_err}`). Please check the table schema or rephrase your request."
        )
        return {"messages": [AIMessage(content=message)]}

    def route_after_intent(state: AgentState) -> str:
        if state.get("intent") == "chitchat_or_out_of_scope":
            return "chitchat_respond"
        return "sql_agent"

    def route_after_agent(state: AgentState) -> str:
        last_msg = state["messages"][-1]
        tool_calls = getattr(last_msg, "tool_calls", None) or []
        if not tool_calls:
            return END
        if len(tool_calls) == 1 and tool_calls[0]["name"] == "execute_write_sql":
            return "write_tools"
        return "read_tools"

    def route_after_read_tools(state: AgentState) -> str:
        if state.get("last_error") is not None and state.get("retry_count", 0) >= max_retries:
            return "retry_exhausted_respond"
        return "sql_agent"

    return {
        "intent_router": intent_router,
        "chitchat_respond": chitchat_respond,
        "sql_agent": sql_agent,
        "read_tools": read_tools_node,
        "write_tools": write_tools_node,
        "retry_exhausted_respond": retry_exhausted_respond,
        "route_after_intent": route_after_intent,
        "route_after_agent": route_after_agent,
        "route_after_read_tools": route_after_read_tools,
    }
