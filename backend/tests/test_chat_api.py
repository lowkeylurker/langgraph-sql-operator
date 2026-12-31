import asyncio
import json
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.runnables import RunnableLambda

import app.agent.runtime as runtime_module
from app.agent.state import RouteDecision
from app.core.config import Settings
from app.db.executor import execute_read_query
from app.db.seed import seed_database
from app.main import create_app


class ApiScriptedChatModel(BaseChatModel):
    route_fn: Callable[[list[BaseMessage]], RouteDecision]
    reply_fn: Callable[[list[BaseMessage]], AIMessage]

    @property
    def _llm_type(self) -> str:
        return "api-scripted-chat"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self.reply_fn(messages))])

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ApiScriptedChatModel":
        return self

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        return RunnableLambda(lambda msgs: self.route_fn(msgs))


def _parse_sse_events(body_text: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line in body_text.splitlines():
        if line.startswith("data:"):
            raw = line[len("data:") :].strip()
            if raw:
                events.append(json.loads(raw))
    return events


class StreamingScriptedChatModel(BaseChatModel):
    route_fn: Callable[[list[BaseMessage]], RouteDecision]
    chunks: list[str]

    @property
    def _llm_type(self) -> str:
        return "streaming-scripted-chat"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content="".join(self.chunks)))]
        )

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        for piece in self.chunks:
            yield ChatGenerationChunk(message=AIMessageChunk(content=piece))

    def bind_tools(self, tools: Any, **kwargs: Any) -> "StreamingScriptedChatModel":
        return self

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        return RunnableLambda(lambda msgs: self.route_fn(msgs))


def test_chat_stream_emits_incremental_answer_deltas_without_duplication(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    llm = StreamingScriptedChatModel(
        route_fn=lambda _: RouteDecision(intent="chitchat_or_out_of_scope", reason="Greeting."),
        chunks=["Hello ", "from ", "QueryGuard!"],
    )
    settings = Settings(
        _env_file=None,
        google_api_key="test-key",
        database_path=str(db_path),
        checkpoint_database_path=str(cp_path),
    )

    with TestClient(create_app(settings=settings, llm=llm)) as client:
        response = client.post(
            "/api/chat/stream",
            json={"thread_id": "thr_stream_tokens", "message": "Hi there"},
        )

    assert response.status_code == 200
    events = _parse_sse_events(response.text)
    deltas = [e["delta"] for e in events if e["type"] == "answer_delta"]
    assert deltas == ["Hello ", "from ", "QueryGuard!"]
    assert "".join(deltas) == "Hello from QueryGuard!"


def test_chat_stream_emits_sse_error_when_api_key_missing(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    settings = Settings(
        _env_file=None,
        google_api_key="",
        database_path=str(db_path),
        checkpoint_database_path=str(cp_path),
    )
    with TestClient(create_app(settings=settings)) as client:
        response = client.post(
            "/api/chat/stream",
            json={"thread_id": "thr_nokey", "message": "Show tables"},
        )

    assert response.status_code == 200
    events = _parse_sse_events(response.text)
    assert events[0]["type"] == "error"
    assert "GOOGLE_API_KEY" in events[0]["message"]


def test_thread_snapshot_works_without_api_key_for_missing_thread(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    settings = Settings(
        _env_file=None,
        google_api_key="",
        database_path=str(db_path),
        checkpoint_database_path=str(cp_path),
    )
    with TestClient(create_app(settings=settings)) as client:
        snap_resp = client.get("/api/threads/thr_missing")

    assert snap_resp.status_code == 200
    assert snap_resp.json() == {
        "threadId": "thr_missing",
        "exists": False,
        "pendingInterrupt": None,
        "activeSql": None,
        "activeResult": None,
        "messageCount": 0,
    }


def test_chat_stream_streams_read_sql_events_and_persists_thread(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    calls = {"n": 0}

    def reply_fn(_: list[BaseMessage]) -> AIMessage:
        calls["n"] += 1
        if calls["n"] == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc_read_1",
                        "name": "execute_read_sql",
                        "args": {"sql": "SELECT cust_id, full_name FROM customers LIMIT 2;"},
                    }
                ],
            )
        return AIMessage(content="Returned 2 customers from business.db.")

    llm = ApiScriptedChatModel(
        route_fn=lambda _: RouteDecision(intent="database_task", reason="Customer query."),
        reply_fn=reply_fn,
    )
    settings = Settings(
        _env_file=None,
        google_api_key="test-key",
        database_path=str(db_path),
        checkpoint_database_path=str(cp_path),
    )

    with TestClient(create_app(settings=settings, llm=llm)) as client:
        response = client.post(
            "/api/chat/stream",
            json={"thread_id": "thr_read", "message": "Show 2 customers"},
        )
        assert response.status_code == 200
        events = _parse_sse_events(response.text)
        types = [e["type"] for e in events]
        assert "thinking_step" in types
        assert "sql_generated" in types
        assert "sql_result" in types
        assert "answer_delta" in types
        assert types[-1] == "done"

        result_evt = next(e for e in events if e["type"] == "sql_result")
        assert result_evt["result"]["rowCount"] == 2
        assert result_evt["result"]["columns"] == ["cust_id", "full_name"]

        router_steps = [
            e["step"]
            for e in events
            if e["type"] == "thinking_step" and e["step"]["node"] == "intent_router"
        ]
        assert len(router_steps) == 2
        assert router_steps[0]["status"] == "running"
        assert router_steps[1]["status"] == "done"
        assert router_steps[0]["id"] == router_steps[1]["id"]

        read_steps = [
            e["step"]
            for e in events
            if e["type"] == "thinking_step" and e["step"]["node"] == "execute_read_sql"
        ]
        assert len(read_steps) == 2
        assert read_steps[0]["status"] == "running"
        assert read_steps[1]["status"] == "done"
        assert read_steps[0]["id"] == read_steps[1]["id"]

        snap_resp = client.get("/api/threads/thr_read")
        assert snap_resp.status_code == 200
        snap_data = snap_resp.json()
        assert snap_data["exists"] is True
        assert snap_data["pendingInterrupt"] is None
        assert snap_data["activeResult"]["rowCount"] == 2


def test_chat_resume_handles_edit_approve_and_guardrail(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    def reply_fn(messages: list[BaseMessage]) -> AIMessage:
        last = messages[-1]
        if last.type == "tool":
            if "REJECTED_BY_USER" in str(last.content):
                return AIMessage(content="Operation aborted by operator.")
            return AIMessage(content="Order updated successfully.")
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "tc_write_102",
                    "name": "execute_write_sql",
                    "args": {
                        "sql": "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;",
                    },
                }
            ],
        )

    llm = ApiScriptedChatModel(
        route_fn=lambda _: RouteDecision(intent="database_task", reason="Cancel order."),
        reply_fn=reply_fn,
    )
    settings = Settings(
        _env_file=None,
        google_api_key="test-key",
        database_path=str(db_path),
        checkpoint_database_path=str(cp_path),
    )

    with TestClient(create_app(settings=settings, llm=llm)) as client:
        stream_resp = client.post(
            "/api/chat/stream",
            json={"thread_id": "thr_hitl", "message": "Cancel order 102"},
        )
        events = _parse_sse_events(stream_resp.text)
        interrupt_evt = next(e for e in events if e["type"] == "hitl_interrupt")
        interrupt_id = interrupt_evt["interrupt"]["interruptId"]

        # Thread snapshot reflects pending interrupt
        snap = client.get("/api/threads/thr_hitl").json()
        assert snap["pendingInterrupt"]["interruptId"] == interrupt_id

        # Unsafe edited SQL is blocked with 400 and leaves interrupt intact
        bad_edit = client.post(
            "/api/chat/resume",
            json={
                "thread_id": "thr_hitl",
                "interrupt_id": interrupt_id,
                "action": "edit_approve",
                "editedSql": "DROP TABLE orders;",
            },
        )
        assert bad_edit.status_code == 400

        # Mismatched interrupt_id returns 409 Conflict
        wrong_id = client.post(
            "/api/chat/resume",
            json={
                "thread_id": "thr_hitl",
                "interrupt_id": "tc_wrong",
                "action": "approve",
            },
        )
        assert wrong_id.status_code == 409

        # Safe edit_approve updates order 108 instead of 102
        ok_edit = client.post(
            "/api/chat/resume",
            json={
                "thread_id": "thr_hitl",
                "interrupt_id": interrupt_id,
                "action": "edit_approve",
                "editedSql": "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 108;",
            },
        )
        assert ok_edit.status_code == 200
        resume_events = _parse_sse_events(ok_edit.text)
        assert resume_events[-1]["type"] == "done"

        row_102 = execute_read_query(
            db_path, "SELECT ord_st_cd FROM orders WHERE ord_id = 102"
        ).rows[0]
        row_108 = execute_read_query(
            db_path, "SELECT ord_st_cd FROM orders WHERE ord_id = 108"
        ).rows[0]
        assert row_102["ord_st_cd"] == "PENDING"
        assert row_108["ord_st_cd"] == "CANCELLED"


def test_chat_resume_handles_approve_and_reject_paths(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    def reply_fn(messages: list[BaseMessage]) -> AIMessage:
        last = messages[-1]
        if last.type == "tool":
            if "REJECTED_BY_USER" in str(last.content):
                return AIMessage(content="Operation aborted by operator.")
            return AIMessage(content="Order updated successfully.")
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "tc_write_approve",
                    "name": "execute_write_sql",
                    "args": {
                        "sql": "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;",
                    },
                }
            ],
        )

    llm = ApiScriptedChatModel(
        route_fn=lambda _: RouteDecision(intent="database_task", reason="Cancel order."),
        reply_fn=reply_fn,
    )
    settings = Settings(
        _env_file=None,
        google_api_key="test-key",
        database_path=str(db_path),
        checkpoint_database_path=str(cp_path),
    )

    with TestClient(create_app(settings=settings, llm=llm)) as client:
        # Path 1: Reject leaves database untouched
        s1 = client.post(
            "/api/chat/stream",
            json={"thread_id": "thr_reject", "message": "Cancel order 102"},
        )
        i1 = next(e for e in _parse_sse_events(s1.text) if e["type"] == "hitl_interrupt")[
            "interrupt"
        ]["interruptId"]

        rej_resp = client.post(
            "/api/chat/resume",
            json={
                "thread_id": "thr_reject",
                "interrupt_id": i1,
                "action": "reject",
                "reason": "Keep order active",
            },
        )
        assert rej_resp.status_code == 200
        rej_events = _parse_sse_events(rej_resp.text)
        assert rej_events[-1]["type"] == "done"
        assert any(
            e["type"] == "sql_generated" and e["sqlMeta"]["status"] == "aborted" for e in rej_events
        )
        assert any(
            e["type"] == "answer_delta" and "aborted" in e["delta"].lower() for e in rej_events
        )
        row_102_before = execute_read_query(
            db_path, "SELECT ord_st_cd FROM orders WHERE ord_id = 102"
        ).rows[0]
        assert row_102_before["ord_st_cd"] == "PENDING"

        # Path 2: Approve executes original SQL
        s2 = client.post(
            "/api/chat/stream",
            json={"thread_id": "thr_approve", "message": "Cancel order 102"},
        )
        i2 = next(e for e in _parse_sse_events(s2.text) if e["type"] == "hitl_interrupt")[
            "interrupt"
        ]["interruptId"]

        app_resp = client.post(
            "/api/chat/resume",
            json={
                "thread_id": "thr_approve",
                "interrupt_id": i2,
                "action": "approve",
            },
        )
        assert app_resp.status_code == 200
        app_events = _parse_sse_events(app_resp.text)
        assert app_events[-1]["type"] == "done"
        assert any(
            e["type"] == "answer_delta" and "updated" in e["delta"].lower() for e in app_events
        )
        row_102_after = execute_read_query(
            db_path, "SELECT ord_st_cd FROM orders WHERE ord_id = 102"
        ).rows[0]
        assert row_102_after["ord_st_cd"] == "CANCELLED"


def test_chat_validation_and_error_masking(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    secret_token = "AIzaSySecretKeyNeverLeak"

    def crashing_route(_: list[BaseMessage]) -> RouteDecision:
        raise RuntimeError(f"upstream failed with {secret_token}")

    llm = ApiScriptedChatModel(
        route_fn=crashing_route,
        reply_fn=lambda _: AIMessage(content="unused"),
    )
    settings = Settings(
        _env_file=None,
        google_api_key="test-key",
        database_path=str(db_path),
        checkpoint_database_path=str(cp_path),
    )

    with TestClient(create_app(settings=settings, llm=llm)) as client:
        blank_msg = client.post(
            "/api/chat/stream",
            json={"thread_id": "thr_val", "message": "   "},
        )
        assert blank_msg.status_code == 422

        blank_stream_thread = client.post(
            "/api/chat/stream",
            json={"thread_id": "   ", "message": "Show tables"},
        )
        assert blank_stream_thread.status_code == 422

        blank_resume_thread = client.post(
            "/api/chat/resume",
            json={
                "thread_id": "   ",
                "interrupt_id": "tc_1",
                "action": "approve",
            },
        )
        assert blank_resume_thread.status_code == 422

        blank_resume_interrupt = client.post(
            "/api/chat/resume",
            json={
                "thread_id": "thr_val",
                "interrupt_id": "   ",
                "action": "approve",
            },
        )
        assert blank_resume_interrupt.status_code == 422

        blank_edit = client.post(
            "/api/chat/resume",
            json={
                "thread_id": "thr_val",
                "interrupt_id": "tc_1",
                "action": "edit_approve",
                "editedSql": "   ",
            },
        )
        assert blank_edit.status_code == 422

        err_stream = client.post(
            "/api/chat/stream",
            json={"thread_id": "thr_err", "message": "Show orders"},
        )
        assert err_stream.status_code == 200
        assert secret_token not in err_stream.text
        events = _parse_sse_events(err_stream.text)
        assert events[-1]["type"] == "error"


def test_chat_resume_returns_503_when_api_key_missing(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    settings_nokey = Settings(
        _env_file=None,
        google_api_key="",
        database_path=str(db_path),
        checkpoint_database_path=str(cp_path),
    )
    with TestClient(create_app(settings=settings_nokey)) as client:
        resp = client.post(
            "/api/chat/resume",
            json={
                "thread_id": "thr_nokey_resume",
                "interrupt_id": "tc_1",
                "action": "approve",
            },
        )

    assert resp.status_code == 503
    assert "GOOGLE_API_KEY" in resp.json()["detail"]


def test_thread_snapshot_never_instantiates_google_chat_model(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    def fail_create_chat_model(_settings: Settings):
        raise AssertionError("create_chat_model should not be called by get_thread_snapshot")

    monkeypatch.setattr(runtime_module, "create_chat_model", fail_create_chat_model)

    settings = Settings(
        _env_file=None,
        google_api_key="configured-key",
        database_path=str(db_path),
        checkpoint_database_path=str(cp_path),
    )
    with TestClient(create_app(settings=settings)) as client:
        resp = client.get("/api/threads/thr_noop_check")

    assert resp.status_code == 200
    assert resp.json()["exists"] is False


def test_stream_turn_blocks_new_message_when_write_interrupt_pending(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    def reply_fn(messages: list[BaseMessage]) -> AIMessage:
        last = messages[-1]
        if last.type == "tool":
            return AIMessage(content="Order updated successfully.")
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "tc_pending_guard",
                    "name": "execute_write_sql",
                    "args": {
                        "sql": "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;",
                    },
                }
            ],
        )

    llm = ApiScriptedChatModel(
        route_fn=lambda _: RouteDecision(intent="database_task", reason="Update order."),
        reply_fn=reply_fn,
    )
    settings = Settings(
        _env_file=None,
        google_api_key="test-key",
        database_path=str(db_path),
        checkpoint_database_path=str(cp_path),
    )

    with TestClient(create_app(settings=settings, llm=llm)) as client:
        s1 = client.post(
            "/api/chat/stream",
            json={"thread_id": "thr_pending_guard", "message": "Cancel order 102"},
        )
        interrupt_id = next(e for e in _parse_sse_events(s1.text) if e["type"] == "hitl_interrupt")[
            "interrupt"
        ]["interruptId"]
        snap_before = client.get("/api/threads/thr_pending_guard").json()

        blocked = client.post(
            "/api/chat/stream",
            json={"thread_id": "thr_pending_guard", "message": "Show all customers"},
        )
        assert blocked.status_code == 200
        blocked_events = _parse_sse_events(blocked.text)
        assert len(blocked_events) == 1
        assert blocked_events[0]["type"] == "error"
        assert "pending write approval" in blocked_events[0]["message"].lower()
        assert "/api/chat/resume" in blocked_events[0]["message"]

        snap_after = client.get("/api/threads/thr_pending_guard").json()
        assert snap_after["pendingInterrupt"]["interruptId"] == interrupt_id
        assert snap_after["messageCount"] == snap_before["messageCount"]

        resumed = client.post(
            "/api/chat/resume",
            json={
                "thread_id": "thr_pending_guard",
                "interrupt_id": interrupt_id,
                "action": "approve",
            },
        )
        assert resumed.status_code == 200
        assert _parse_sse_events(resumed.text)[-1]["type"] == "done"


@pytest.mark.anyio
async def test_concurrent_resume_on_same_thread_returns_409_and_runs_write_once(
    tmp_path: Path, monkeypatch
):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    import app.agent.nodes as nodes_module

    entered_write = threading.Event()
    allow_write_finish = threading.Event()
    orig_run_write = nodes_module.run_write_sql_detailed
    write_call_count = {"n": 0}

    def slow_run_write(db_p: Path, sql: str) -> tuple[str, str | None]:
        write_call_count["n"] += 1
        entered_write.set()
        assert allow_write_finish.wait(timeout=5.0)
        return orig_run_write(db_p, sql)

    monkeypatch.setattr(nodes_module, "run_write_sql_detailed", slow_run_write)

    def reply_fn(messages: list[BaseMessage]) -> AIMessage:
        last = messages[-1]
        if last.type == "tool":
            return AIMessage(content="Customer inserted once.")
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "tc_insert_once",
                    "name": "execute_write_sql",
                    "args": {
                        "sql": (
                            "INSERT INTO customers "
                            "(cust_id, full_name, email, city, tier_level, created_at) "
                            "VALUES (999, 'Concurrent Test', 'conc@example.com', "
                            "'Austin', 'Gold', '2026-12-02');"
                        ),
                    },
                }
            ],
        )

    llm = ApiScriptedChatModel(
        route_fn=lambda _: RouteDecision(intent="database_task", reason="Insert customer."),
        reply_fn=reply_fn,
    )
    settings = Settings(
        _env_file=None,
        google_api_key="test-key",
        database_path=str(db_path),
        checkpoint_database_path=str(cp_path),
    )
    application = create_app(settings=settings, llm=llm)

    async with application.router.lifespan_context(application):
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            start_resp = await client.post(
                "/api/chat/stream",
                json={"thread_id": "thr_conc", "message": "Add test customer"},
            )
            interrupt_id = next(
                e for e in _parse_sse_events(start_resp.text) if e["type"] == "hitl_interrupt"
            )["interrupt"]["interruptId"]

            first_task = asyncio.create_task(
                client.post(
                    "/api/chat/resume",
                    json={
                        "thread_id": "thr_conc",
                        "interrupt_id": interrupt_id,
                        "action": "approve",
                    },
                )
            )
            try:
                while not entered_write.is_set():
                    await asyncio.sleep(0.01)

                second_resp = await client.post(
                    "/api/chat/resume",
                    json={
                        "thread_id": "thr_conc",
                        "interrupt_id": interrupt_id,
                        "action": "approve",
                    },
                )
                assert second_resp.status_code == 409
                assert "active" in second_resp.json()["detail"].lower()

                concurrent_stream_resp = await client.post(
                    "/api/chat/stream",
                    json={"thread_id": "thr_conc", "message": "Hello"},
                )
                assert concurrent_stream_resp.status_code == 409
            finally:
                allow_write_finish.set()

            first_resp = await first_task
            assert first_resp.status_code == 200
            assert _parse_sse_events(first_resp.text)[-1]["type"] == "done"

            # Verify lock was released after stream completed
            snap = await client.get("/api/threads/thr_conc")
            assert snap.status_code == 200
            assert snap.json()["pendingInterrupt"] is None

    assert write_call_count["n"] == 1
    rows = execute_read_query(db_path, "SELECT cust_id FROM customers WHERE cust_id = 999").rows
    assert len(rows) == 1


def test_stream_reports_accurate_attempts_and_error_steps_for_tool_failures(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    step = {"n": 0}

    def reply_fn(_: list[BaseMessage]) -> AIMessage:
        step["n"] += 1
        n = step["n"]
        if n == 1:
            # Mixed batch: list_tables + execute_write_sql -> blocked with TOOL_ROUTING_ERROR
            return AIMessage(
                content="",
                tool_calls=[
                    {"id": "tc_mix_list", "name": "list_tables", "args": {}},
                    {
                        "id": "tc_mix_write",
                        "name": "execute_write_sql",
                        "args": {"sql": "DELETE FROM orders WHERE ord_id = 102;"},
                    },
                ],
            )
        if n == 2:
            # Malformed get_table_schema args -> TOOL_ARGS_ERROR
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc_bad_schema",
                        "name": "get_table_schema",
                        "args": {"table_names": "orders"},
                    }
                ],
            )
        if n == 3:
            # First failing execute_read_sql -> attempt 1
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc_retry_1",
                        "name": "execute_read_sql",
                        "args": {"sql": "SELECT status FROM orders"},
                    }
                ],
            )
        if n == 4:
            # Retry succeeding execute_read_sql -> attempt 2
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc_retry_2",
                        "name": "execute_read_sql",
                        "args": {
                            "sql": (
                                "SELECT ord_st_cd, COUNT(*) AS cnt FROM orders GROUP BY ord_st_cd"
                            )
                        },
                    }
                ],
            )
        return AIMessage(content="Completed query after recovery.")

    llm = ApiScriptedChatModel(
        route_fn=lambda _: RouteDecision(intent="database_task", reason="Query orders."),
        reply_fn=reply_fn,
    )
    settings = Settings(
        _env_file=None,
        google_api_key="test-key",
        database_path=str(db_path),
        checkpoint_database_path=str(cp_path),
    )

    with TestClient(create_app(settings=settings, llm=llm)) as client:
        resp = client.post(
            "/api/chat/stream",
            json={"thread_id": "thr_steps", "message": "Count orders by status"},
        )
        assert resp.status_code == 200
        events = _parse_sse_events(resp.text)

        steps = [e["step"] for e in events if e["type"] == "thinking_step"]
        final_by_id = {s["id"]: s for s in steps}
        list_steps = [s for s in final_by_id.values() if s["node"] == "list_tables"]
        schema_steps = [s for s in final_by_id.values() if s["node"] == "get_table_schema"]
        assert list_steps and all(s["status"] in ("warn", "error") for s in list_steps)
        assert schema_steps and all(s["status"] in ("warn", "error") for s in schema_steps)

        sql_metas = [e["sqlMeta"] for e in events if e["type"] == "sql_generated"]
        assert any(m["status"] == "pending" and m["attempt"] == 1 for m in sql_metas)
        assert any(m["status"] == "error" and m["attempt"] == 1 for m in sql_metas)
        assert any(m["status"] == "pending" and m["attempt"] == 2 for m in sql_metas)
        assert any(m["status"] == "executed" and m["attempt"] == 2 for m in sql_metas)

        snap = client.get("/api/threads/thr_steps").json()
        assert snap["activeSql"]["attempt"] == 2
        assert snap["activeSql"]["status"] == "executed"


@pytest.mark.anyio
async def test_multi_read_sql_batch_and_json_tool_error_translation(tmp_path: Path):
    from langchain_core.messages import ToolMessage
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    step = {"n": 0}

    def reply_fn(_: list[BaseMessage]) -> AIMessage:
        step["n"] += 1
        if step["n"] == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc_b1",
                        "name": "execute_read_sql",
                        "args": {"sql": "SELECT nonexistent FROM orders"},
                    },
                    {
                        "id": "tc_b2",
                        "name": "execute_read_sql",
                        "args": {"sql": "SELECT cust_id, full_name FROM customers LIMIT 2"},
                    },
                ],
            )
        return AIMessage(content="Done.")

    llm = ApiScriptedChatModel(
        route_fn=lambda _: RouteDecision(intent="database_task", reason="Batch read."),
        reply_fn=reply_fn,
    )
    settings = Settings(
        _env_file=None,
        google_api_key="test-key",
        database_path=str(db_path),
        checkpoint_database_path=str(cp_path),
    )

    with TestClient(create_app(settings=settings, llm=llm)) as client:
        resp = client.post(
            "/api/chat/stream",
            json={"thread_id": "thr_multi_read", "message": "Run batch"},
        )
        assert resp.status_code == 200
        events = _parse_sse_events(resp.text)
        sql_metas = [e["sqlMeta"] for e in events if e["type"] == "sql_generated"]
        assert any(
            m["status"] == "error"
            and m["attempt"] == 1
            and m["sql"] == "SELECT nonexistent FROM orders"
            for m in sql_metas
        )
        assert any(
            m["status"] == "executed" and m["attempt"] == 2 and "customers" in m["sql"]
            for m in sql_metas
        )
        assert any(e["type"] == "sql_result" and e["result"]["rowCount"] == 2 for e in events)

    async with AsyncSqliteSaver.from_conn_string(str(cp_path)) as cp:
        rt = runtime_module.AgentRuntime(settings=settings, checkpointer=cp)
        json_err_events = rt._translate_update(
            "read_tools",
            {
                "messages": [
                    ToolMessage(
                        tool_call_id="tc_lt",
                        name="list_tables",
                        content=json.dumps({"status": "error", "error": "DB unreadable"}),
                    ),
                    ToolMessage(
                        tool_call_id="tc_gs",
                        name="get_table_schema",
                        content=json.dumps({"status": "error", "error": "Schema error"}),
                    ),
                ]
            },
            3,
        )
        assert [e["step"]["status"] for e in json_err_events] == ["error", "error"]
        assert json_err_events[0]["step"]["errorMessage"] == "DB unreadable"
        assert json_err_events[1]["step"]["errorMessage"] == "Schema error"


@pytest.mark.anyio
async def test_edit_approve_preserves_ai_message_metadata(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    def edit_meta_reply(messages: list[BaseMessage]) -> AIMessage:
        if messages[-1].type == "tool":
            return AIMessage(content="Updated.")
        return AIMessage(
            content="Preparing write.",
            additional_kwargs={"thought_sig": "abc123"},
            response_metadata={"model": "gemini-test"},
            tool_calls=[
                {
                    "id": "tc_edit_meta",
                    "name": "execute_write_sql",
                    "args": {
                        "sql": "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;"
                    },
                }
            ],
        )

    settings = Settings(
        _env_file=None,
        google_api_key="test-key",
        database_path=str(db_path),
        checkpoint_database_path=str(cp_path),
    )
    edit_app = create_app(
        settings=settings,
        llm=ApiScriptedChatModel(
            route_fn=lambda _: RouteDecision(intent="database_task", reason="Write."),
            reply_fn=edit_meta_reply,
        ),
    )
    async with edit_app.router.lifespan_context(edit_app):
        transport = httpx.ASGITransport(app=edit_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as edit_client:
            s_edit = await edit_client.post(
                "/api/chat/stream",
                json={"thread_id": "thr_edit_meta", "message": "Cancel 102"},
            )
            int_id = next(
                e for e in _parse_sse_events(s_edit.text) if e["type"] == "hitl_interrupt"
            )["interrupt"]["interruptId"]
            res_edit = await edit_client.post(
                "/api/chat/resume",
                json={
                    "thread_id": "thr_edit_meta",
                    "interrupt_id": int_id,
                    "action": "edit_approve",
                    "editedSql": "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 108;",
                },
            )
            assert res_edit.status_code == 200

        state = await edit_app.state.agent_runtime._get_read_only_graph().aget_state(
            {"configurable": {"thread_id": "thr_edit_meta"}}
        )
        edited_ai_msgs = [
            m
            for m in state.values["messages"]
            if m.type == "ai" and getattr(m, "additional_kwargs", {}).get("thought_sig") == "abc123"
        ]
        assert edited_ai_msgs
        assert edited_ai_msgs[0].response_metadata.get("model") == "gemini-test"


def test_edit_approve_raises_hitl_with_reason_when_review_flags_divergence(tmp_path: Path):
    from app.agent.state import EditReviewDecision

    class ReviewAwareChatModel(BaseChatModel):
        @property
        def _llm_type(self) -> str:
            return "review-aware-chat"

        def _generate(
            self,
            messages: list[BaseMessage],
            stop: list[str] | None = None,
            run_manager: Any = None,
            **kwargs: Any,
        ) -> ChatResult:
            if any(m.type == "tool" for m in messages):
                return ChatResult(generations=[ChatGeneration(message=AIMessage(content="Done."))])
            return ChatResult(
                generations=[
                    ChatGeneration(
                        message=AIMessage(
                            content="",
                            tool_calls=[
                                {
                                    "id": "tc_review_1",
                                    "name": "execute_write_sql",
                                    "args": {
                                        "sql": (
                                            "UPDATE orders SET ord_st_cd = 'CANCELLED' "
                                            "WHERE ord_id = 102;"
                                        )
                                    },
                                }
                            ],
                        )
                    )
                ]
            )

        def bind_tools(self, tools: Any, **kwargs: Any) -> "ReviewAwareChatModel":
            return self

        def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
            if schema is EditReviewDecision:
                return RunnableLambda(
                    lambda _: EditReviewDecision(
                        needs_confirmation=True,
                        reason="Edited SQL removes WHERE clause and updates every order.",
                    )
                )
            return RunnableLambda(
                lambda _: RouteDecision(intent="database_task", reason="Write request.")
            )

    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    settings = Settings(
        _env_file=None,
        google_api_key="test-key",
        database_path=str(db_path),
        checkpoint_database_path=str(cp_path),
    )

    with TestClient(create_app(settings=settings, llm=ReviewAwareChatModel())) as client:
        stream_resp = client.post(
            "/api/chat/stream",
            json={"thread_id": "thr_edit_review", "message": "Cancel order #102"},
        )
        assert stream_resp.status_code == 200
        interrupt_id = next(
            e for e in _parse_sse_events(stream_resp.text) if e["type"] == "hitl_interrupt"
        )["interrupt"]["interruptId"]

        edit_resp = client.post(
            "/api/chat/resume",
            json={
                "thread_id": "thr_edit_review",
                "interrupt_id": interrupt_id,
                "action": "edit_approve",
                "editedSql": "UPDATE orders SET ord_st_cd = 'CANCELLED';",
            },
        )
        assert edit_resp.status_code == 200
        edit_events = _parse_sse_events(edit_resp.text)

        review_steps = [
            e["step"]
            for e in edit_events
            if e["type"] == "thinking_step" and e["step"]["node"] == "review_edited_write"
        ]
        assert len(review_steps) == 2
        assert review_steps[0]["status"] == "running"
        assert review_steps[1]["status"] == "warn"
        assert review_steps[0]["id"] == review_steps[1]["id"]
        reinterrupt = next(e for e in edit_events if e["type"] == "hitl_interrupt")["interrupt"]
        assert reinterrupt["sql"] == "UPDATE orders SET ord_st_cd = 'CANCELLED';"
        assert reinterrupt["summary"] == "Edited SQL removes WHERE clause and updates every order."

        # Database must remain untouched until operator explicitly approves.
        check_before = execute_read_query(
            db_path,
            "SELECT COUNT(*) AS cnt FROM orders WHERE ord_st_cd != 'CANCELLED'",
        )
        assert check_before.rows[0]["cnt"] > 0

        approve_resp = client.post(
            "/api/chat/resume",
            json={
                "thread_id": "thr_edit_review",
                "interrupt_id": reinterrupt["interruptId"],
                "action": "approve",
            },
        )
        assert approve_resp.status_code == 200
        approve_events = _parse_sse_events(approve_resp.text)
        assert approve_events[-1]["type"] == "done"

        write_steps = [
            e["step"]
            for e in approve_events
            if e["type"] == "thinking_step" and e["step"]["node"] == "execute_write_sql"
        ]
        assert len(write_steps) == 2
        assert write_steps[0]["status"] == "running"
        assert write_steps[1]["status"] == "done"
        assert write_steps[0]["id"] == write_steps[1]["id"]

        check_after = execute_read_query(
            db_path,
            "SELECT COUNT(*) AS cnt FROM orders WHERE ord_st_cd != 'CANCELLED'",
        )
        assert check_after.rows[0]["cnt"] == 0
