from contextlib import closing
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.db.connection import connect_read_only

ALLOWED_CUSTOMER_TIERS = ("Standard", "Gold", "VIP")
ALLOWED_ORDER_STATUSES = ("PENDING", "SHIPPED", "DELIVERED", "CANCELLED")
TABLE_NAMES = ("customers", "products", "orders", "order_items")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS customers (
    cust_id INTEGER PRIMARY KEY,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    city TEXT NOT NULL,
    tier_level TEXT NOT NULL CHECK (tier_level IN ('Standard', 'Gold', 'VIP')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    prod_id INTEGER PRIMARY KEY,
    prod_name TEXT NOT NULL,
    category TEXT NOT NULL,
    unit_price REAL NOT NULL CHECK (unit_price >= 0),
    stock_qty INTEGER NOT NULL CHECK (stock_qty >= 0)
);

CREATE TABLE IF NOT EXISTS orders (
    ord_id INTEGER PRIMARY KEY,
    cust_id INTEGER NOT NULL REFERENCES customers(cust_id) ON DELETE CASCADE,
    ord_date TEXT NOT NULL,
    ord_st_cd TEXT NOT NULL CHECK (
        ord_st_cd IN ('PENDING', 'SHIPPED', 'DELIVERED', 'CANCELLED')
    ),
    total_amt REAL NOT NULL CHECK (total_amt >= 0)
);

CREATE TABLE IF NOT EXISTS order_items (
    item_id INTEGER PRIMARY KEY,
    ord_id INTEGER NOT NULL REFERENCES orders(ord_id) ON DELETE CASCADE,
    prod_id INTEGER NOT NULL REFERENCES products(prod_id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    subtotal REAL NOT NULL CHECK (subtotal >= 0)
);
""".strip()

DROP_TABLES_SQL = """
DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS customers;
""".strip()


class ColumnInfo(BaseModel):
    name: str
    type: str
    notnull: bool
    pk: bool
    default_value: str | None = None


class TableSchemaInfo(BaseModel):
    table_name: str
    ddl: str
    columns: list[ColumnInfo]
    sample_rows: list[dict[str, Any]]


def list_table_names(db_path: Path) -> list[str]:
    """Return all user table names in alphabetical order."""
    with closing(connect_read_only(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
            ORDER BY name
            """
        ).fetchall()
    return [str(row["name"]) for row in rows]


def inspect_table(
    db_path: Path,
    table_name: str,
    *,
    sample_limit: int = 3,
) -> TableSchemaInfo:
    """Return DDL, column metadata, and sample rows for a validated table name."""
    available_tables = list_table_names(db_path)
    if table_name not in available_tables:
        raise ValueError(f"Unknown table: {table_name}")

    with closing(connect_read_only(db_path)) as conn:
        ddl_row = conn.execute(
            """
            SELECT sql
            FROM sqlite_master
            WHERE type = 'table' AND name = ?
            """,
            (table_name,),
        ).fetchone()
        ddl = str(ddl_row["sql"]) if ddl_row is not None and ddl_row["sql"] else ""

        escaped_table = table_name.replace('"', '""')
        pragma_rows = conn.execute(f'PRAGMA table_info("{escaped_table}")').fetchall()
        columns = [
            ColumnInfo(
                name=str(row["name"]),
                type=str(row["type"]),
                notnull=bool(row["notnull"]),
                pk=bool(row["pk"]),
                default_value=str(row["dflt_value"]) if row["dflt_value"] is not None else None,
            )
            for row in pragma_rows
        ]

        sample_cursor = conn.execute(
            f'SELECT * FROM "{escaped_table}" LIMIT ?',
            (sample_limit,),
        )
        sample_rows = [dict(row) for row in sample_cursor.fetchall()]

    return TableSchemaInfo(
        table_name=table_name,
        ddl=ddl,
        columns=columns,
        sample_rows=sample_rows,
    )
