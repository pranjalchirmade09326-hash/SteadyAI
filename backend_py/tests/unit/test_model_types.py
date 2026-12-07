from __future__ import annotations

import re
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

from app.models import Base
from app.models.types import UtcNaive

TEXT_PK_TABLES = frozenset(
    {
        "Workspace",
        "WorkspaceMember",
        "AgentDefinition",
        "AgentRun",
        "AgentEvent",
    }
)

DATE_ONLY_COLUMNS = frozenset(
    {
        ("NutritionDailySummary", "date"),
        ("NutritionHealthCorrelation", "nutritionDate"),
    }
)


def _parse_prisma_tables(sql_text: str) -> dict[str, dict[str, tuple[str, bool, bool]]]:
    """Parse CREATE TABLE columns -> {table: {col: (sql_type, not_null, has_default)}}."""
    tables: dict[str, dict[str, tuple[str, bool, bool]]] = {}
    pattern = re.compile(r'CREATE TABLE "([^"]+)" \((.*?)\n\);', re.DOTALL)
    for match in pattern.finditer(sql_text):
        table_name = match.group(1)
        body = match.group(2)
        cols: dict[str, tuple[str, bool, bool]] = {}
        for raw_line in body.splitlines():
            line = raw_line.strip().rstrip(",")
            if not line.startswith('"'):
                continue
            col_match = re.match(r'^"([^"]+)"\s+(.+)$', line)
            if not col_match:
                continue
            col_name, rest = col_match.group(1), col_match.group(2)
            not_null = "NOT NULL" in rest
            has_default = " DEFAULT " in f" {rest} "
            sql_type = rest.split(" NOT NULL")[0].split(" DEFAULT ")[0].strip()
            cols[col_name] = (sql_type, not_null, has_default)
        tables[table_name] = cols
    return tables


def test_text_vs_uuid_primary_and_foreign_keys() -> None:
    assert len(Base.metadata.tables) == 32
    for table_name, table in Base.metadata.tables.items():
        id_col = table.c["id"]
        if table_name in TEXT_PK_TABLES:
            assert isinstance(id_col.type, sa.Text), f"{table_name}.id must be Text"
        else:
            assert isinstance(id_col.type, sa.Uuid), f"{table_name}.id must be Uuid"

    assert isinstance(Base.metadata.tables["WorkspaceMember"].c["workspaceId"].type, sa.Text)
    assert isinstance(Base.metadata.tables["CoachAssignment"].c["workspaceId"].type, sa.Text)
    assert isinstance(Base.metadata.tables["AgentRun"].c["agentDefinitionId"].type, sa.Text)
    assert isinstance(Base.metadata.tables["AgentEvent"].c["runId"].type, sa.Text)
    assert isinstance(Base.metadata.tables["AgentRun"].c["userId"].type, sa.Uuid)
    assert isinstance(Base.metadata.tables["NutritionHealthCorrelation"].c["healthRecordId"].type, sa.Uuid)


def test_date_vs_utc_naive_columns() -> None:
    for table_name, table in Base.metadata.tables.items():
        for col in table.columns:
            key = (table_name, col.name)
            if key in DATE_ONLY_COLUMNS:
                assert isinstance(col.type, sa.Date), f"{key} must use sa.Date"
                assert not isinstance(col.type, UtcNaive)
            elif col.name in {
                "createdAt",
                "updatedAt",
                "assignedAt",
                "startsAt",
                "endsAt",
                "checkInDate",
                "purchasedAt",
                "respondedAt",
                "scheduledAtUtc",
                "dispatchedAtUtc",
                "lastSyncedAt",
                "revokedAt",
                "startedAt",
                "completedAt",
                "startTime",
                "endTime",
                "sourceUpdatedAt",
                "consumedAt",
                "goalMetAt",
                "loggedAt",
                "endedAt",
            }:
                assert isinstance(col.type, UtcNaive), f"{key} must use UtcNaive"


def test_all_columns_match_prisma_baseline_sql() -> None:
    baseline_path = Path(__file__).resolve().parents[3] / "prisma" / "migrations" / "20261205000000_baseline" / "migration.sql"
    prisma_tables = _parse_prisma_tables(baseline_path.read_text(encoding="utf-8"))
    assert set(Base.metadata.tables.keys()) == set(prisma_tables.keys())

    for table_name, expected_cols in prisma_tables.items():
        sa_table = Base.metadata.tables[table_name]
        assert list(sa_table.columns.keys()) == list(expected_cols.keys()), f"Column mismatch on {table_name}"
        for col_name, (sql_type, not_null, has_default) in expected_cols.items():
            col = sa_table.c[col_name]
            assert (not col.nullable) is not_null, f"Nullability mismatch on {table_name}.{col_name}"
            if has_default:
                assert col.server_default is not None, f"Missing server_default on {table_name}.{col_name}"
            else:
                assert col.server_default is None, f"Unexpected server_default on {table_name}.{col_name}"

            if sql_type == "UUID":
                assert isinstance(col.type, sa.Uuid), f"{table_name}.{col_name}"
            elif sql_type == "TEXT":
                assert isinstance(col.type, sa.Text), f"{table_name}.{col_name}"
            elif sql_type == "INTEGER":
                assert isinstance(col.type, sa.Integer), f"{table_name}.{col_name}"
            elif sql_type == "BOOLEAN":
                assert isinstance(col.type, sa.Boolean), f"{table_name}.{col_name}"
            elif sql_type == "JSONB":
                assert isinstance(col.type, JSONB), f"{table_name}.{col_name}"
            elif sql_type == "TEXT[]":
                assert isinstance(col.type, ARRAY) and isinstance(col.type.item_type, sa.Text), f"{table_name}.{col_name}"
            elif sql_type == "DATE":
                assert isinstance(col.type, sa.Date), f"{table_name}.{col_name}"
            elif sql_type == "TIMESTAMP(3)":
                assert isinstance(col.type, UtcNaive), f"{table_name}.{col_name}"
            elif sql_type.startswith("DECIMAL("):
                prec, scale = (int(n) for n in sql_type[len("DECIMAL(") : -1].split(","))
                assert isinstance(col.type, sa.Numeric), f"{table_name}.{col_name}"
                assert col.type.precision == prec and col.type.scale == scale, f"{table_name}.{col_name}"
            elif sql_type.startswith('"') and sql_type.endswith('"'):
                assert isinstance(col.type, sa.Enum), f"{table_name}.{col_name}"
                assert col.type.name == sql_type.strip('"'), f"{table_name}.{col_name}"
            else:
                raise AssertionError(f"Unhandled Prisma SQL type {sql_type} on {table_name}.{col_name}")
