import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda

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
