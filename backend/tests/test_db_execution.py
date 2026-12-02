import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from app.db.connection import connect_read_only
from app.db.executor import execute_read_query, execute_write_query
from app.db.guardrails import SqlGuardrailError, validate_read_sql, validate_write_sql
from app.db.seed import seed_database


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM customers",
        "  SELECT cust_id, full_name FROM customers;  ",
        "WITH vip AS (SELECT cust_id FROM customers WHERE tier_level = 'VIP') SELECT * FROM vip;",
        "-- header comment\nSELECT * FROM orders /* inline */ WHERE ord_st_cd = 'DELIVERED'",
        "SELECT * FROM customers WHERE full_name = 'Delete; Drop -- safe literal'",
    ],
)
def test_validate_read_sql_accepts_safe_select_queries(sql: str) -> None:
    normalized = validate_read_sql(sql)
    assert normalized == sql.strip()


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "   -- only a comment",
        "INSERT INTO customers (cust_id, full_name) VALUES (99, 'X')",
        "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102",
        "DELETE FROM orders WHERE cust_id = 5",
        "DROP TABLE orders",
        "ALTER TABLE orders ADD COLUMN extra TEXT",
        "PRAGMA table_info(orders)",
        "ATTACH DATABASE '/tmp/pwn.db' AS pwn",
        "SELECT * FROM orders; DELETE FROM orders;",
        "WITH x AS (SELECT 1) DELETE FROM orders WHERE ord_id = 102",
        "SELECT * FROM orders WHERE full_name = 'unterminated",
        "/* unclosed comment SELECT 1",
    ],
)
def test_validate_read_sql_rejects_unsafe_or_malformed_sql(sql: str) -> None:
    with pytest.raises(SqlGuardrailError):
        validate_read_sql(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;",
        "DELETE FROM orders WHERE cust_id = 5",
        "INSERT INTO products (prod_id, prod_name, category, unit_price, stock_qty) "
        "VALUES (99, 'USB-C Hub', 'Accessories', 49.0, 10)",
        "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE cust_id IN "
        "(SELECT cust_id FROM customers WHERE full_name = 'Nguyen Van A')",
    ],
)
def test_validate_write_sql_accepts_single_dml_statements(sql: str) -> None:
    normalized = validate_write_sql(sql)
    assert normalized == sql.strip()


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "SELECT * FROM orders",
        "DROP TABLE orders",
        "ALTER TABLE orders ADD COLUMN x TEXT",
        "ATTACH DATABASE '/tmp/pwn.db' AS pwn",
        "PRAGMA foreign_keys = OFF",
        "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102; DROP TABLE orders;",
    ],
)
def test_validate_write_sql_rejects_non_dml_or_ddl_statements(sql: str) -> None:
    with pytest.raises(SqlGuardrailError):
        validate_write_sql(sql)


def test_execute_read_query_returns_columns_rows_and_truncation_flag(tmp_path: Path) -> None:
    db_path = tmp_path / "business.db"
    seed_database(db_path)

    full_result = execute_read_query(
        db_path,
        "SELECT ord_st_cd, COUNT(*) AS order_count "
        "FROM orders GROUP BY ord_st_cd ORDER BY ord_st_cd",
    )
    assert full_result.columns == ["ord_st_cd", "order_count"]
    assert full_result.row_count == 4
    assert full_result.truncated is False
    assert full_result.execution_ms >= 0

    capped_result = execute_read_query(
        db_path,
        "SELECT cust_id, full_name FROM customers ORDER BY cust_id",
        max_rows=3,
    )
    assert capped_result.row_count == 3
    assert capped_result.truncated is True
    assert [row["cust_id"] for row in capped_result.rows] == [1, 2, 3]


def test_execute_read_query_propagates_sqlite_error_for_reflection(tmp_path: Path) -> None:
    db_path = tmp_path / "business.db"
    seed_database(db_path)

    with pytest.raises(sqlite3.OperationalError, match="no such column"):
        execute_read_query(db_path, "SELECT status FROM orders")


def test_execute_read_query_rejects_write_sql_without_touching_db(tmp_path: Path) -> None:
    db_path = tmp_path / "business.db"
    seed_database(db_path)

    with pytest.raises(SqlGuardrailError):
        execute_read_query(db_path, "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102")

    with closing(connect_read_only(db_path)) as conn:
        row = conn.execute("SELECT ord_st_cd FROM orders WHERE ord_id = 102").fetchone()
        assert row is not None
        assert row["ord_st_cd"] == "PENDING"


def test_execute_write_query_updates_and_cascades_delete_atomically(tmp_path: Path) -> None:
    db_path = tmp_path / "business.db"
    seed_database(db_path)

    # TC-03: Update order #102 to CANCELLED
    update_res = execute_write_query(
        db_path,
        "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;",
    )
    assert update_res.rows_affected == 1
    assert update_res.execution_ms >= 0

    # TC-04 (if approved): Delete orders for customer ID 5 cascades to order_items
    delete_res = execute_write_query(db_path, "DELETE FROM orders WHERE cust_id = 5")
    assert delete_res.rows_affected == 2

    # Invalid CHECK constraint rolls back cleanly
    with pytest.raises(sqlite3.IntegrityError):
        execute_write_query(
            db_path,
            "UPDATE orders SET ord_st_cd = 'INVALID_STATUS' WHERE ord_id = 101",
        )

    with closing(connect_read_only(db_path)) as conn:
        row_102 = conn.execute("SELECT ord_st_cd FROM orders WHERE ord_id = 102").fetchone()
        row_101 = conn.execute("SELECT ord_st_cd FROM orders WHERE ord_id = 101").fetchone()
        assert row_102 is not None and row_102["ord_st_cd"] == "CANCELLED"
        assert row_101 is not None and row_101["ord_st_cd"] == "DELIVERED"
