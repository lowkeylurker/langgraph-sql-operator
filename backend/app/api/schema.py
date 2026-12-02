from contextlib import closing
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
)

from app.core.config import Settings, get_settings
from app.db.connection import connect_read_only
from app.db.schema import (
    ALLOWED_CUSTOMER_TIERS,
    ALLOWED_ORDER_STATUSES,
    inspect_table,
    list_table_names,
)

router = APIRouter(prefix="/api", tags=["schema"])

_COLUMN_NOTES: dict[tuple[str, str], str] = {
    ("customers", "tier_level"): " | ".join(ALLOWED_CUSTOMER_TIERS),
    ("orders", "ord_st_cd"): " | ".join(ALLOWED_ORDER_STATUSES),
}


class SchemaColumnPayload(BaseModel):
    """Column metadata serialized to match the frontend SchemaColumn contract."""

    model_config = ConfigDict(populate_by_name=True)

    name: str
    type: str
    notnull: bool
    pk: bool
    fk_target: str | None = Field(default=None, alias="fkTarget")
    note: str | None = None

    @model_serializer(mode="wrap")
    def _serialize_omit_none(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        serialized = handler(self)
        return {k: v for k, v in serialized.items() if v is not None}


class SchemaTablePayload(BaseModel):
    """Table schema, DDL, columns, and sample rows for the Schema Explorer."""

    model_config = ConfigDict(populate_by_name=True)

    table_name: str = Field(alias="tableName")
    ddl: str
    columns: list[SchemaColumnPayload]
    sample_rows: list[dict[str, Any]] = Field(alias="sampleRows")


def _foreign_key_map(db_path: Path, table_name: str) -> dict[str, str]:
    escaped_table = table_name.replace('"', '""')
    with closing(connect_read_only(db_path)) as conn:
        fk_rows = conn.execute(f'PRAGMA foreign_key_list("{escaped_table}")').fetchall()
    return {str(row["from"]): f"{row['table']}.{row['to']}" for row in fk_rows}


@router.get(
    "/schema",
    response_model=list[SchemaTablePayload],
    response_model_by_alias=True,
)
def get_schema_catalog(
    settings: Annotated[Settings, Depends(get_settings)],
) -> list[SchemaTablePayload]:
    """Return the live SQLite schema catalog with DDL, column notes, and 3 sample rows."""
    db_path = settings.resolved_database_path
    if not db_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database not initialized. Run 'make seed' first.",
        )

    tables: list[SchemaTablePayload] = []
    for table_name in list_table_names(db_path):
        info = inspect_table(db_path, table_name, sample_limit=3)
        fk_map = _foreign_key_map(db_path, table_name)
        columns = [
            SchemaColumnPayload(
                name=col.name,
                type=col.type,
                notnull=col.notnull,
                pk=col.pk,
                fk_target=fk_map.get(col.name),
                note=_COLUMN_NOTES.get((table_name, col.name)),
            )
            for col in info.columns
        ]
        tables.append(
            SchemaTablePayload(
                table_name=info.table_name,
                ddl=info.ddl,
                columns=columns,
                sample_rows=info.sample_rows,
            )
        )
    return tables
