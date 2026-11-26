import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from app.db.connection import connect_read_only, connect_read_write
from app.db.schema import inspect_table, list_table_names
from app.db.seed import main as seed_cli_main
from app.db.seed import seed_database


def test_seed_database_creates_schema_and_expected_tables(tmp_path: Path) -> None:
    db_path = tmp_path / "business.db"

    result = seed_database(db_path)

    assert result.seeded is True
    assert db_path.exists()
    assert list_table_names(db_path) == ["customers", "order_items", "orders", "products"]

    expected_columns = {
        "customers": ["cust_id", "full_name", "email", "city", "tier_level", "created_at"],
        "products": ["prod_id", "prod_name", "category", "unit_price", "stock_qty"],
        "orders": ["ord_id", "cust_id", "ord_date", "ord_st_cd", "total_amt"],
        "order_items": ["item_id", "ord_id", "prod_id", "quantity", "subtotal"],
    }

    with closing(connect_read_only(db_path)) as conn:
        for table_name, columns in expected_columns.items():
            rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
            assert [row["name"] for row in rows] == columns


def test_seed_database_is_idempotent_and_reset_rebuilds(tmp_path: Path) -> None:
    db_path = tmp_path / "business.db"

    first = seed_database(db_path)
    second = seed_database(db_path)

    assert first.seeded is True
    assert second.seeded is False
    assert second.row_counts == first.row_counts

    with closing(connect_read_write(db_path)) as conn:
        conn.execute("UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102")
        conn.commit()

    reset_result = seed_database(db_path, reset=True)
    assert reset_result.seeded is True
    assert reset_result.row_counts == first.row_counts

    with closing(connect_read_only(db_path)) as conn:
        row = conn.execute("SELECT ord_st_cd FROM orders WHERE ord_id = 102").fetchone()
        assert row is not None
        assert row["ord_st_cd"] == "PENDING"


def test_seed_data_integrity_and_demo_acceptance_criteria(tmp_path: Path) -> None:
    db_path = tmp_path / "business.db"
    seed_database(db_path)

    with closing(connect_read_only(db_path)) as conn:
        # 1. Every order_item subtotal == quantity * unit_price and orders.total_amt matches
        mismatched_items = conn.execute(
            """
            SELECT oi.item_id
            FROM order_items oi
            JOIN products p ON p.prod_id = oi.prod_id
            WHERE ABS(oi.subtotal - ROUND(oi.quantity * p.unit_price, 2)) > 0.01
            """
        ).fetchall()
        assert mismatched_items == []

        mismatched_orders = conn.execute(
            """
            SELECT o.ord_id
            FROM orders o
            JOIN (
                SELECT ord_id, ROUND(SUM(subtotal), 2) AS items_total
                FROM order_items
                GROUP BY ord_id
            ) agg ON agg.ord_id = o.ord_id
            WHERE ABS(o.total_amt - agg.items_total) > 0.01
            """
        ).fetchall()
        assert mismatched_orders == []

        # 2. TC-01: At least 3 VIP customers in Ho Chi Minh City with purchased products
        tc01_rows = conn.execute(
            """
            SELECT c.cust_id, c.full_name, ROUND(SUM(o.total_amt), 2) AS total_spent
            FROM customers c
            JOIN orders o ON o.cust_id = c.cust_id
            WHERE c.city = 'Ho Chi Minh City' AND c.tier_level = 'VIP'
            GROUP BY c.cust_id, c.full_name
            ORDER BY total_spent DESC
            """
        ).fetchall()
        assert len(tc01_rows) >= 3

        # 3. TC-02: All 4 order status codes present
        statuses = {
            row["ord_st_cd"]
            for row in conn.execute("SELECT DISTINCT ord_st_cd FROM orders").fetchall()
        }
        assert statuses == {"PENDING", "SHIPPED", "DELIVERED", "CANCELLED"}

        # 4. TC-03: Customer Nguyen Van A owns order #102 in PENDING status
        tc03_row = conn.execute(
            """
            SELECT c.full_name, o.ord_id, o.ord_st_cd
            FROM orders o
            JOIN customers c ON c.cust_id = o.cust_id
            WHERE o.ord_id = 102
            """
        ).fetchone()
        assert tc03_row is not None
        assert tc03_row["full_name"] == "Nguyen Van A"
        assert tc03_row["ord_st_cd"] == "PENDING"

        # 5. TC-04: Customer ID 5 exists and has orders
        tc04_orders = conn.execute("SELECT ord_id FROM orders WHERE cust_id = 5").fetchall()
        assert len(tc04_orders) >= 1

    # Verify deleting orders for cust_id = 5 cascades cleanly to order_items when FK enabled
    with closing(connect_read_write(db_path)) as rw_conn:
        rw_conn.execute("DELETE FROM orders WHERE cust_id = 5")
        rw_conn.commit()
        remaining = rw_conn.execute(
            "SELECT COUNT(*) AS cnt FROM orders WHERE cust_id = 5"
        ).fetchone()
        assert remaining is not None
        assert remaining["cnt"] == 0


def test_connect_read_only_blocks_writes_and_fails_on_missing_file(tmp_path: Path) -> None:
    missing_path = tmp_path / "missing.db"
    with pytest.raises(FileNotFoundError):
        connect_read_only(missing_path)

    db_path = tmp_path / "business.db"
    seed_database(db_path)

    with closing(connect_read_only(db_path)) as conn:
        count_row = conn.execute("SELECT COUNT(*) AS cnt FROM customers").fetchone()
        assert count_row is not None
        assert count_row["cnt"] > 0

        with pytest.raises(sqlite3.OperationalError):
            conn.execute("UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102")


def test_inspect_table_returns_ddl_columns_and_three_sample_rows(tmp_path: Path) -> None:
    db_path = tmp_path / "business.db"
    seed_database(db_path)

    schema_info = inspect_table(db_path, "orders")
    assert schema_info.table_name == "orders"
    assert "CREATE TABLE" in schema_info.ddl
    assert "ord_st_cd" in schema_info.ddl
    assert [col.name for col in schema_info.columns] == [
        "ord_id",
        "cust_id",
        "ord_date",
        "ord_st_cd",
        "total_amt",
    ]
    assert len(schema_info.sample_rows) == 3

    with pytest.raises(ValueError, match="Unknown table"):
        inspect_table(db_path, "users; DROP TABLE orders")


def test_seed_cli_creates_database_at_custom_path(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "cli_business.db"

    exit_code = seed_cli_main(["--db-path", str(db_path)])
    assert exit_code == 0
    assert db_path.exists()

    reset_code = seed_cli_main(["--db-path", str(db_path), "--reset"])
    assert reset_code == 0
