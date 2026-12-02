import json
from pathlib import Path

from app.agent.state import extract_text_content
from app.agent.tools import create_db_tools
from app.db.seed import seed_database


def test_extract_text_content_handles_strings_and_gemini_blocks():
    assert extract_text_content("hello") == "hello"
    assert extract_text_content([{"type": "text", "text": "part 1"}, " part 2"]) == "part 1 part 2"
    assert extract_text_content(None) == ""


def test_list_tables_and_get_table_schema_return_metadata_and_samples(tmp_path: Path):
    db_path = tmp_path / "business.db"
    seed_database(db_path)
    bundle = create_db_tools(db_path)

    tables_raw = bundle.list_tables.invoke({})
    tables_data = json.loads(tables_raw)
    assert tables_data["tables"] == ["customers", "order_items", "orders", "products"]

    schema_raw = bundle.get_table_schema.invoke({"table_names": ["orders", "missing_tbl"]})
    schema_data = json.loads(schema_raw)
    assert "orders" in schema_data["schemas"]
    assert "ord_st_cd" in schema_data["schemas"]["orders"]["ddl"]
    assert len(schema_data["schemas"]["orders"]["sample_rows"]) == 3
    assert "missing_tbl" in schema_data["errors"]


def test_execute_read_sql_returns_rows_and_blocks_mutations(tmp_path: Path):
    db_path = tmp_path / "business.db"
    seed_database(db_path)
    bundle = create_db_tools(db_path, max_ui_rows=10, max_llm_rows=2)

    ok_raw = bundle.execute_read_sql.invoke(
        {"sql": "SELECT cust_id, full_name FROM customers ORDER BY cust_id LIMIT 5;"}
    )
    ok_data = json.loads(ok_raw)
    assert ok_data["status"] == "ok"
    assert ok_data["row_count"] == 5
    assert len(ok_data["rows"]) == 2
    assert ok_data["truncated_for_llm"] is True

    err_raw = bundle.execute_read_sql.invoke({"sql": "DELETE FROM orders WHERE ord_id = 102;"})
    assert err_raw.startswith("SQL_ERROR:")

    sql_err_raw = bundle.execute_read_sql.invoke(
        {"sql": "SELECT status, SUM(total_amt) FROM orders GROUP BY status;"}
    )
    assert "SQL_ERROR:" in sql_err_raw
    assert "no such column: status" in sql_err_raw


def test_execute_write_sql_mutates_database_and_rejects_ddl(tmp_path: Path):
    db_path = tmp_path / "business.db"
    seed_database(db_path)
    bundle = create_db_tools(db_path)

    write_raw = bundle.execute_write_sql.invoke(
        {"sql": "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;"}
    )
    write_data = json.loads(write_raw)
    assert write_data["status"] == "ok"
    assert write_data["rows_affected"] == 1

    ddl_raw = bundle.execute_write_sql.invoke({"sql": "DROP TABLE orders;"})
    assert ddl_raw.startswith("SQL_WRITE_ERROR:")
