import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.agent.graph import build_agent_graph
from app.agent.state import RouteDecision
from app.db.executor import execute_read_query
from app.db.seed import seed_database


class ScriptedChatModel(BaseChatModel):
    """Deterministic test chat model supporting structured output and bound tools."""

    route_fn: Callable[[list[BaseMessage]], RouteDecision]
    reply_fn: Callable[[list[BaseMessage]], AIMessage]

    @property
    def _llm_type(self) -> str:
        return "scripted-test-chat"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        ai_msg = self.reply_fn(messages)
        return ChatResult(generations=[ChatGeneration(message=ai_msg)])

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ScriptedChatModel":
        return self

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        return RunnableLambda(lambda msgs: self.route_fn(msgs))


@pytest.mark.anyio
async def test_chitchat_route_skips_database_tools(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    llm = ScriptedChatModel(
        route_fn=lambda _: RouteDecision(
            intent="chitchat_or_out_of_scope",
            reason="Greeting message.",
        ),
        reply_fn=lambda _: AIMessage(content="Hello! Ask me about orders or customers."),
    )

    async with AsyncSqliteSaver.from_conn_string(str(cp_path)) as cp:
        graph = build_agent_graph(llm, db_path, cp)
        config = {"configurable": {"thread_id": "thr_chat"}}
        result = await graph.ainvoke(
            {"messages": [{"role": "user", "content": "Hi there!"}]},
            config,
        )

    assert result["intent"] == "chitchat_or_out_of_scope"
    assert result["messages"][-1].content == "Hello! Ask me about orders or customers."
    assert result["last_sql"] is None


@pytest.mark.anyio
async def test_tc02_self_correction_recovers_and_enforces_max_retries(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    step_counter = {"n": 0}

    def scripted_reply(messages: list[BaseMessage]) -> AIMessage:
        step_counter["n"] += 1
        turn = step_counter["n"]
        if turn == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_read_1",
                        "name": "execute_read_sql",
                        "args": {
                            "sql": "SELECT status, SUM(total_amt) FROM orders GROUP BY status"
                        },
                    }
                ],
            )
        if turn == 2:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_schema_1",
                        "name": "get_table_schema",
                        "args": {"table_names": ["orders"]},
                    }
                ],
            )
        if turn == 3:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_read_2",
                        "name": "execute_read_sql",
                        "args": {
                            "sql": (
                                "SELECT ord_st_cd, COUNT(*) AS cnt, SUM(total_amt) AS revenue "
                                "FROM orders GROUP BY ord_st_cd ORDER BY revenue DESC;"
                            )
                        },
                    }
                ],
            )
        return AIMessage(content="Revenue grouped by ord_st_cd is ready.")

    llm = ScriptedChatModel(
        route_fn=lambda _: RouteDecision(intent="database_task", reason="Revenue query."),
        reply_fn=scripted_reply,
    )

    async with AsyncSqliteSaver.from_conn_string(str(cp_path)) as cp:
        graph = build_agent_graph(llm, db_path, cp, max_retries=3)
        config = {"configurable": {"thread_id": "thr_tc02"}}
        result = await graph.ainvoke(
            {"messages": [{"role": "user", "content": "Revenue by order status?"}]},
            config,
        )

    assert result["retry_count"] == 1
    assert result["last_sql_attempt"] == 2
    assert result["last_sql_status"] == "executed"
    assert result["last_result"]["rowCount"] == 4
    assert "Revenue grouped by ord_st_cd" in result["messages"][-1].content

    # Now verify hard stop at max_retries=3
    fail_counter = {"n": 0}

    def always_bad_sql(_: list[BaseMessage]) -> AIMessage:
        fail_counter["n"] += 1
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": f"call_bad_{fail_counter['n']}",
                    "name": "execute_read_sql",
                    "args": {"sql": "SELECT nonexistent_col FROM orders"},
                }
            ],
        )

    bad_llm = ScriptedChatModel(
        route_fn=lambda _: RouteDecision(intent="database_task", reason="Query."),
        reply_fn=always_bad_sql,
    )
    async with AsyncSqliteSaver.from_conn_string(str(cp_path)) as cp:
        bad_graph = build_agent_graph(bad_llm, db_path, cp, max_retries=3)
        exhausted = await bad_graph.ainvoke(
            {"messages": [{"role": "user", "content": "Show nonexistent column"}]},
            {"configurable": {"thread_id": "thr_cap"}},
        )

    assert exhausted["retry_count"] == 3
    assert exhausted["last_sql_attempt"] == 3
    assert fail_counter["n"] == 3
    assert "3 attempts" in exhausted["messages"][-1].content


@pytest.mark.anyio
async def test_hitl_interrupt_supports_approve_edit_and_reject_with_persistence(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    def write_reply(messages: list[BaseMessage]) -> AIMessage:
        last = messages[-1]
        if last.type == "tool":
            if "REJECTED_BY_USER" in str(last.content):
                return AIMessage(content="Understood. The write operation was aborted safely.")
            data = json.loads(str(last.content))
            return AIMessage(content=f"Done. Rows affected: {data['rows_affected']}.")
        user_text = str(messages[0].content)
        if "#103" in user_text:
            target_id = 103
        elif "#104" in user_text:
            target_id = 104
        else:
            target_id = 102
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": f"call_write_{target_id}",
                    "name": "execute_write_sql",
                    "args": {
                        "sql": (
                            f"UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = {target_id};"
                        )
                    },
                }
            ],
        )

    llm = ScriptedChatModel(
        route_fn=lambda _: RouteDecision(intent="database_task", reason="Update order."),
        reply_fn=write_reply,
    )

    async with AsyncSqliteSaver.from_conn_string(str(cp_path)) as cp:
        graph = build_agent_graph(llm, db_path, cp)

        # Branch A: Approve (TC-03)
        cfg_approve = {"configurable": {"thread_id": "thr_approve"}}
        await graph.ainvoke(
            {"messages": [{"role": "user", "content": "Cancel order #102"}]},
            cfg_approve,
        )
        snap = await graph.aget_state(cfg_approve)
        assert snap.next == ("write_tools",)

        resumed = await graph.ainvoke(None, cfg_approve)
        assert "Rows affected: 1" in resumed["messages"][-1].content
        row = execute_read_query(db_path, "SELECT ord_st_cd FROM orders WHERE ord_id = 102").rows[0]
        assert row["ord_st_cd"] == "CANCELLED"

        # Branch B: Reject (TC-04) leaves DB untouched
        cfg_reject = {"configurable": {"thread_id": "thr_reject"}}
        await graph.ainvoke(
            {"messages": [{"role": "user", "content": "Cancel order #103"}]},
            cfg_reject,
        )
        snap_rej = await graph.aget_state(cfg_reject)
        assert snap_rej.next == ("write_tools",)
        pending_ai = snap_rej.values["messages"][-1]
        tc_id = pending_ai.tool_calls[0]["id"]

        await graph.aupdate_state(
            cfg_reject,
            {
                "messages": [
                    ToolMessage(
                        tool_call_id=tc_id,
                        name="execute_write_sql",
                        content="REJECTED_BY_USER: Operator aborted write operation.",
                    )
                ],
                "last_sql_status": "aborted",
                "last_error": None,
            },
            as_node="write_tools",
        )
        aborted = await graph.ainvoke(None, cfg_reject)
        assert "aborted" in aborted["messages"][-1].content.lower()
        assert aborted["last_sql_status"] == "aborted"
        check_103 = execute_read_query(
            db_path, "SELECT ord_st_cd FROM orders WHERE ord_id = 103"
        ).rows[0]
        assert check_103["ord_st_cd"] == "DELIVERED"

        # Branch C: Edit & Approve updates tool call SQL before execution
        cfg_edit = {"configurable": {"thread_id": "thr_edit"}}
        await graph.ainvoke(
            {"messages": [{"role": "user", "content": "Update order #104"}]},
            cfg_edit,
        )
        snap_edit = await graph.aget_state(cfg_edit)
        assert snap_edit.next == ("write_tools",)
        pending_edit_ai = snap_edit.values["messages"][-1]
        edited_sql = "UPDATE orders SET ord_st_cd = 'DELIVERED' WHERE ord_id = 104;"
        updated_ai = pending_edit_ai.model_copy(
            update={
                "tool_calls": [
                    {
                        "id": pending_edit_ai.tool_calls[0]["id"],
                        "name": "execute_write_sql",
                        "args": {"sql": edited_sql},
                    }
                ]
            }
        )
        await graph.aupdate_state(
            cfg_edit,
            {
                "messages": [updated_ai],
                "last_sql": edited_sql,
                "last_sql_kind": "write",
                "last_sql_status": "pending",
            },
        )
        edited_res = await graph.ainvoke(None, cfg_edit)
        assert "Rows affected: 1" in edited_res["messages"][-1].content
        check_104 = execute_read_query(
            db_path, "SELECT ord_st_cd FROM orders WHERE ord_id = 104"
        ).rows[0]
        assert check_104["ord_st_cd"] == "DELIVERED"


@pytest.mark.anyio
async def test_mixed_read_write_tool_batch_blocked_without_bypassing_hitl(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    turn_counter = {"n": 0}

    def mixed_then_solo_reply(_: list[BaseMessage]) -> AIMessage:
        turn_counter["n"] += 1
        if turn_counter["n"] == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {"id": "call_list", "name": "list_tables", "args": {}},
                    {
                        "id": "call_write",
                        "name": "execute_write_sql",
                        "args": {
                            "sql": "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;"
                        },
                    },
                ],
            )
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "call_write_solo",
                    "name": "execute_write_sql",
                    "args": {
                        "sql": "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;"
                    },
                }
            ],
        )

    llm = ScriptedChatModel(
        route_fn=lambda _: RouteDecision(intent="database_task", reason="Cancel order."),
        reply_fn=mixed_then_solo_reply,
    )

    async with AsyncSqliteSaver.from_conn_string(str(cp_path)) as cp:
        graph = build_agent_graph(llm, db_path, cp)
        cfg = {"configurable": {"thread_id": "thr_mixed"}}
        await graph.ainvoke(
            {"messages": [{"role": "user", "content": "Cancel order #102"}]},
            cfg,
        )
        snap = await graph.aget_state(cfg)
        assert snap.next == ("write_tools",)
        assert any("TOOL_ROUTING_ERROR" in str(msg.content) for msg in snap.values["messages"])

        history = [s async for s in graph.aget_state_history(cfg)]
        assert any(
            s.values.get("last_sql_status") == "error" and s.values.get("last_error") is not None
            for s in history
        )

    row = execute_read_query(db_path, "SELECT ord_st_cd FROM orders WHERE ord_id = 102").rows[0]
    assert row["ord_st_cd"] == "PENDING"


@pytest.mark.anyio
async def test_malformed_schema_tool_args_return_feedback_and_recover(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    turn = {"n": 0}

    def schema_retry_reply(_: list[BaseMessage]) -> AIMessage:
        turn["n"] += 1
        if turn["n"] == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_bad_type",
                        "name": "get_table_schema",
                        "args": {"table_names": "orders"},
                    }
                ],
            )
        if turn["n"] == 2:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_missing_key",
                        "name": "get_table_schema",
                        "args": {"tables": ["orders"]},
                    }
                ],
            )
        if turn["n"] == 3:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_good_schema",
                        "name": "get_table_schema",
                        "args": {"table_names": ["orders"]},
                    }
                ],
            )
        return AIMessage(content="Inspected orders schema successfully.")

    llm = ScriptedChatModel(
        route_fn=lambda _: RouteDecision(intent="database_task", reason="Inspect schema."),
        reply_fn=schema_retry_reply,
    )

    async with AsyncSqliteSaver.from_conn_string(str(cp_path)) as cp:
        graph = build_agent_graph(llm, db_path, cp)
        result = await graph.ainvoke(
            {"messages": [{"role": "user", "content": "Show orders schema"}]},
            {"configurable": {"thread_id": "thr_bad_args"}},
        )

    assert "Inspected orders schema" in result["messages"][-1].content
    tool_msgs = [m for m in result["messages"] if m.type == "tool"]
    assert len(tool_msgs) == 3
    assert "TOOL_ARGS_ERROR" in str(tool_msgs[0].content)
    assert "TOOL_ARGS_ERROR" in str(tool_msgs[1].content)
    assert "ord_st_cd" in str(tool_msgs[2].content)


@pytest.mark.anyio
async def test_multi_turn_conversational_slicing_strips_tool_history_and_preserves_metadata(
    tmp_path: Path,
):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    captured_router_msgs: list[list[BaseMessage]] = []
    captured_chitchat_msgs: list[list[BaseMessage]] = []
    turn_step = {"n": 0}

    def route_fn(messages: list[BaseMessage]) -> RouteDecision:
        captured_router_msgs.append(list(messages))
        last_human = [m for m in messages if m.type == "human"][-1]
        if "thanks" in str(last_human.content).lower():
            return RouteDecision(intent="chitchat_or_out_of_scope", reason="Polite thanks.")
        return RouteDecision(intent="database_task", reason="SQL task.")

    def reply_fn(messages: list[BaseMessage]) -> AIMessage:
        turn_step["n"] += 1
        step = turn_step["n"]
        # Turn 1 generates 4 tool calls + 4 tool responses + final answer = 9+ messages
        if step == 1:
            return AIMessage(
                content="",
                tool_calls=[{"id": "t1_list", "name": "list_tables", "args": {}}],
            )
        if step == 2:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "t1_schema",
                        "name": "get_table_schema",
                        "args": {"table_names": ["orders"]},
                    }
                ],
            )
        if step == 3:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "t1_bad_sql",
                        "name": "execute_read_sql",
                        "args": {"sql": "SELECT status FROM orders"},
                    }
                ],
            )
        if step == 4:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "t1_good_sql",
                        "name": "execute_read_sql",
                        "args": {"sql": "SELECT COUNT(*) AS cnt FROM orders"},
                    }
                ],
            )
        if step == 5:
            return AIMessage(
                content="There are 8 orders in the database.",
                additional_kwargs={"provider_tag": "sql_final"},
                response_metadata={"finish_reason": "STOP"},
            )
        captured_chitchat_msgs.append(list(messages))
        return AIMessage(
            content="You're welcome!",
            additional_kwargs={"provider_tag": "chitchat_final"},
            response_metadata={"finish_reason": "STOP"},
        )

    llm = ScriptedChatModel(route_fn=route_fn, reply_fn=reply_fn)

    async with AsyncSqliteSaver.from_conn_string(str(cp_path)) as cp:
        graph = build_agent_graph(llm, db_path, cp)
        cfg = {"configurable": {"thread_id": "thr_multiturn"}}

        res1 = await graph.ainvoke(
            {"messages": [{"role": "user", "content": "How many orders?"}]},
            cfg,
        )
        assert len(res1["messages"]) >= 10
        assert res1["messages"][-1].additional_kwargs.get("provider_tag") == "sql_final"
        assert res1["messages"][-1].response_metadata.get("finish_reason") == "STOP"

        res2 = await graph.ainvoke(
            {"messages": [{"role": "user", "content": "Thanks!"}]},
            cfg,
        )
        assert res2["messages"][-1].additional_kwargs.get("provider_tag") == "chitchat_final"

    assert len(captured_router_msgs) == 2
    assert len(captured_chitchat_msgs) == 1

    for msg_batch in (captured_router_msgs[1], captured_chitchat_msgs[0]):
        non_system = [m for m in msg_batch if m.type != "system"]
        assert all(m.type in ("human", "ai") for m in non_system)
        assert not any(isinstance(m, ToolMessage) for m in non_system)
        assert not any(getattr(m, "tool_calls", None) for m in non_system)
        assert [m.content for m in non_system] == [
            "How many orders?",
            "There are 8 orders in the database.",
            "Thanks!",
        ]
