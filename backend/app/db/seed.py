import argparse
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from pydantic import BaseModel

from app.core.config import get_settings
from app.db.connection import connect_read_write
from app.db.schema import DROP_TABLES_SQL, SCHEMA_SQL, TABLE_NAMES

CUSTOMERS_SEED: tuple[tuple[int, str, str, str, str, str], ...] = (
    (1, "Nguyen Van A", "nguyenvana@example.com", "Ho Chi Minh City", "VIP", "2025-01-15"),
    (2, "Tran Thi Bich", "tranthibich@example.com", "Ho Chi Minh City", "VIP", "2025-02-03"),
    (3, "Le Quang Huy", "lequanghuy@example.com", "Ho Chi Minh City", "VIP", "2025-02-18"),
    (4, "Pham Ngoc Mai", "phamngocmai@example.com", "Ho Chi Minh City", "VIP", "2025-03-10"),
    (5, "Hoang Minh Tuan", "hoangminhtuan@example.com", "Hanoi", "Gold", "2025-03-22"),
    (6, "Vu Khanh Linh", "vukhanhlinh@example.com", "Hanoi", "VIP", "2025-04-05"),
    (7, "Do Thanh Son", "dothanhson@example.com", "Da Nang", "Gold", "2025-04-19"),
    (8, "Bui Thu Ha", "buithuha@example.com", "Ho Chi Minh City", "Gold", "2025-05-08"),
    (9, "Dang Quoc Bao", "dangquocbao@example.com", "Can Tho", "Standard", "2025-06-01"),
    (10, "Ngo Yen Nhi", "ngoyennhi@example.com", "Hanoi", "Standard", "2025-06-20"),
)

PRODUCTS_SEED: tuple[tuple[int, str, str, float, int], ...] = (
    (1, "MacBook Pro 14 M4", "Laptops", 1899.00, 14),
    (2, "Dell UltraSharp 27 4K", "Monitors", 649.00, 22),
    (3, "Keychron Q1 Pro Mechanical Keyboard", "Accessories", 199.00, 45),
    (4, "Logitech MX Master 3S", "Accessories", 99.00, 60),
    (5, "Sony WH-1000XM5", "Audio", 349.00, 30),
    (6, "CalDigit TS4 Thunderbolt Dock", "Accessories", 399.00, 18),
    (7, "Herman Miller Sayl Chair", "Workspace", 795.00, 9),
    (8, "Samsung 990 Pro 2TB NVMe", "Storage", 179.00, 50),
    (9, "iPad Air M2 256GB", "Tablets", 699.00, 25),
    (10, "Anker 737 Power Bank", "Power", 129.00, 40),
)

# Each entry: (ord_id, cust_id, ord_date, ord_st_cd, [(prod_id, quantity), ...])
ORDERS_BLUEPRINT: tuple[tuple[int, int, str, str, tuple[tuple[int, int], ...]], ...] = (
    (101, 1, "2026-10-02", "DELIVERED", ((1, 1), (4, 1))),
    (102, 1, "2026-11-18", "PENDING", ((3, 1), (10, 1))),
    (103, 2, "2026-10-05", "DELIVERED", ((1, 2), (2, 2), (7, 1))),
    (104, 2, "2026-11-10", "SHIPPED", ((5, 1), (6, 1))),
    (105, 3, "2026-10-12", "DELIVERED", ((2, 2), (6, 1), (8, 2))),
    (106, 3, "2026-11-01", "DELIVERED", ((9, 1), (3, 1))),
    (107, 5, "2026-10-15", "DELIVERED", ((4, 2), (8, 1))),
    (108, 5, "2026-11-12", "PENDING", ((5, 1), (10, 2))),
    (109, 4, "2026-10-20", "DELIVERED", ((7, 1), (2, 1))),
    (110, 6, "2026-10-24", "DELIVERED", ((1, 1), (6, 1))),
    (111, 7, "2026-10-28", "SHIPPED", ((9, 1), (4, 1))),
    (112, 8, "2026-11-03", "CANCELLED", ((5, 1),)),
    (113, 9, "2026-11-08", "DELIVERED", ((3, 1), (8, 1))),
    (114, 10, "2026-11-15", "CANCELLED", ((10, 2),)),
    (115, 4, "2026-11-20", "SHIPPED", ((3, 1), (4, 1))),
)


class SeedResult(BaseModel):
    database_path: str
    seeded: bool
    row_counts: dict[str, int]


def _build_order_rows() -> tuple[
    list[tuple[int, int, str, str, float]],
    list[tuple[int, int, int, int, float]],
]:
    unit_price_by_product = {prod[0]: prod[3] for prod in PRODUCTS_SEED}
    order_rows: list[tuple[int, int, str, str, float]] = []
    item_rows: list[tuple[int, int, int, int, float]] = []
    next_item_id = 1

    for ord_id, cust_id, ord_date, ord_st_cd, items in ORDERS_BLUEPRINT:
        order_total = 0.0
        for prod_id, quantity in items:
            subtotal = round(unit_price_by_product[prod_id] * quantity, 2)
            order_total = round(order_total + subtotal, 2)
            item_rows.append((next_item_id, ord_id, prod_id, quantity, subtotal))
            next_item_id += 1
        order_rows.append((ord_id, cust_id, ord_date, ord_st_cd, order_total))

    return order_rows, item_rows


def _collect_row_counts(conn: sqlite3.Connection) -> dict[str, int]:
    counts: dict[str, int] = {}
    for table_name in TABLE_NAMES:
        row = conn.execute(f'SELECT COUNT(*) AS cnt FROM "{table_name}"').fetchone()
        counts[table_name] = int(row["cnt"]) if row is not None else 0
    return counts


def seed_database(db_path: Path, *, reset: bool = False) -> SeedResult:
    """Create the 4-table e-commerce schema and seed deterministic data if empty."""
    resolved_path = db_path.resolve()

    with closing(connect_read_write(resolved_path)) as conn:
        with conn:
            if reset:
                conn.executescript(DROP_TABLES_SQL)
            conn.executescript(SCHEMA_SQL)

            existing_counts = _collect_row_counts(conn)
            if not reset and any(count > 0 for count in existing_counts.values()):
                return SeedResult(
                    database_path=str(resolved_path),
                    seeded=False,
                    row_counts=existing_counts,
                )

            order_rows, item_rows = _build_order_rows()
            conn.executemany(
                """
                INSERT INTO customers (cust_id, full_name, email, city, tier_level, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                CUSTOMERS_SEED,
            )
            conn.executemany(
                """
                INSERT INTO products (prod_id, prod_name, category, unit_price, stock_qty)
                VALUES (?, ?, ?, ?, ?)
                """,
                PRODUCTS_SEED,
            )
            conn.executemany(
                """
                INSERT INTO orders (ord_id, cust_id, ord_date, ord_st_cd, total_amt)
                VALUES (?, ?, ?, ?, ?)
                """,
                order_rows,
            )
            conn.executemany(
                """
                INSERT INTO order_items (item_id, ord_id, prod_id, quantity, subtotal)
                VALUES (?, ?, ?, ?, ?)
                """,
                item_rows,
            )

        final_counts = _collect_row_counts(conn)

    return SeedResult(
        database_path=str(resolved_path),
        seeded=True,
        row_counts=final_counts,
    )


def ensure_database_seeded(db_path: Path) -> SeedResult:
    """Ensure the SQLite database exists and has seed rows."""
    return seed_database(db_path, reset=False)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Initialize and seed the QueryGuard mock SQLite database.",
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=None,
        help="Target SQLite path (defaults to Settings.resolved_database_path).",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Drop existing tables and re-seed deterministic fixture data.",
    )
    args = parser.parse_args(argv)

    target_path = args.db_path or get_settings().resolved_database_path
    result = seed_database(target_path, reset=args.reset)
    action = "Seeded" if result.seeded else "Verified existing"
    print(f"{action} database at {result.database_path}: {result.row_counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
