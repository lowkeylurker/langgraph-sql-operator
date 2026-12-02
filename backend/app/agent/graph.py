from pathlib import Path

from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agent.nodes import create_graph_nodes
from app.agent.state import DEFAULT_MAX_RETRIES, AgentState
from app.agent.tools import create_db_tools


def build_agent_graph(
    llm: BaseChatModel,
    db_path: Path,
    checkpointer: BaseCheckpointSaver,
    *,
    max_retries: int = DEFAULT_MAX_RETRIES,
) -> CompiledStateGraph:
    """Compile the QueryGuard StateGraph with HITL breakpoint before write_tools."""
    tools = create_db_tools(db_path)
    nodes = create_graph_nodes(llm, db_path, tools, max_retries=max_retries)

    builder = StateGraph(AgentState)
    builder.add_node("intent_router", nodes["intent_router"])
    builder.add_node("chitchat_respond", nodes["chitchat_respond"])
    builder.add_node("sql_agent", nodes["sql_agent"])
    builder.add_node("read_tools", nodes["read_tools"])
    builder.add_node("write_tools", nodes["write_tools"])
    builder.add_node("retry_exhausted_respond", nodes["retry_exhausted_respond"])

    builder.add_edge(START, "intent_router")
    builder.add_conditional_edges(
        "intent_router",
        nodes["route_after_intent"],
        {"chitchat_respond": "chitchat_respond", "sql_agent": "sql_agent"},
    )
    builder.add_edge("chitchat_respond", END)

    builder.add_conditional_edges(
        "sql_agent",
        nodes["route_after_agent"],
        {END: END, "read_tools": "read_tools", "write_tools": "write_tools"},
    )
    builder.add_conditional_edges(
        "read_tools",
        nodes["route_after_read_tools"],
        {"sql_agent": "sql_agent", "retry_exhausted_respond": "retry_exhausted_respond"},
    )
    builder.add_edge("retry_exhausted_respond", END)
    builder.add_edge("write_tools", "sql_agent")

    return builder.compile(
        checkpointer=checkpointer,
        interrupt_before=["write_tools"],
    )
