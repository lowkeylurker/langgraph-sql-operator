import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.seed import seed_database
from app.main import create_app


def test_schema_endpoint_returns_camel_case_catalog_with_samples(tmp_path: Path):
    db_path = tmp_path / "business.db"
    seed_database(db_path)

    settings = Settings(_env_file=None, database_path=str(db_path))
    client = TestClient(create_app(settings=settings))

    response = client.get("/api/schema")

    assert response.status_code == 200
    payload = response.json()
    assert isinstance(payload, list)
    assert [t["tableName"] for t in payload] == [
        "customers",
        "order_items",
        "orders",
        "products",
    ]

    customers = next(t for t in payload if t["tableName"] == "customers")
    cust_cols = {c["name"]: c for c in customers["columns"]}
    assert cust_cols["tier_level"]["note"] == "Standard | Gold | VIP"
    assert "fkTarget" not in cust_cols["full_name"]
    assert "note" not in cust_cols["full_name"]

    order_items = next(t for t in payload if t["tableName"] == "order_items")
    oi_cols = {c["name"]: c for c in order_items["columns"]}
    assert oi_cols["ord_id"]["fkTarget"] == "orders.ord_id"
    assert oi_cols["prod_id"]["fkTarget"] == "products.prod_id"

    orders = next(t for t in payload if t["tableName"] == "orders")
    assert "CREATE TABLE orders" in orders["ddl"]
    assert len(orders["sampleRows"]) == 3

    cols_by_name = {c["name"]: c for c in orders["columns"]}
    assert cols_by_name["cust_id"]["fkTarget"] == "customers.cust_id"
    assert cols_by_name["ord_st_cd"]["note"] == "PENDING | SHIPPED | DELIVERED | CANCELLED"


def test_schema_endpoint_preserves_null_sample_row_values_and_escapes_table_names(tmp_path: Path):
    db_path = tmp_path / "custom.db"
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute('CREATE TABLE "odd""tbl" (id INTEGER PRIMARY KEY, optional_note TEXT);')
        conn.execute('INSERT INTO "odd""tbl" (id, optional_note) VALUES (1, NULL);')
        conn.commit()

    settings = Settings(_env_file=None, database_path=str(db_path))
    client = TestClient(create_app(settings=settings))

    response = client.get("/api/schema")

    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 1
    assert payload[0]["tableName"] == 'odd"tbl'
    assert payload[0]["sampleRows"] == [{"id": 1, "optional_note": None}]
    assert "fkTarget" not in payload[0]["columns"][0]
    assert "note" not in payload[0]["columns"][0]


def test_schema_endpoint_returns_503_when_database_missing(tmp_path: Path):
    missing_db = tmp_path / "missing.db"
    settings = Settings(_env_file=None, database_path=str(missing_db))
    client = TestClient(create_app(settings=settings))

    response = client.get("/api/schema")

    assert response.status_code == 503
    assert "Database not initialized" in response.json()["detail"]
