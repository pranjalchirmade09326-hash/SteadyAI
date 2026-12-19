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
        ("DailyWellnessCheckIn", "checkInDate"),
        ("DailyWellnessCheckIn", "entryDate"),
    }
)


def _parse_column_def(rest: str) -> tuple[str, bool, bool]:
    not_null = "NOT NULL" in rest
    has_default = " DEFAULT " in f" {rest} "
    sql_type = rest.split(" NOT NULL")[0].split(" DEFAULT ")[0].strip()
    return sql_type, not_null, has_default


def _parse_prisma_tables(migration_dir: Path) -> dict[str, dict[str, tuple[str, bool, bool]]]:
    """Replay Prisma migration SQL files -> {table: {col: (sql_type, not_null, has_default)}}."""
    tables: dict[str, dict[str, tuple[str, bool, bool]]] = {}
    create_pat = re.compile(r'CREATE TABLE (?:IF NOT EXISTS )?"([^"]+)" \((.*?)\n\);', re.DOTALL)
    alter_pat = re.compile(r'ALTER TABLE "([^"]+)"\s+(.*?);', re.DOTALL)

    for sql_file in sorted(migration_dir.glob("*/migration.sql")):
        sql_text = sql_file.read_text(encoding="utf-8")
        for match in create_pat.finditer(sql_text):
            table_name, body = match.group(1), match.group(2)
            cols: dict[str, tuple[str, bool, bool]] = {}
            for raw_line in body.splitlines():
                line = raw_line.strip().rstrip(",")
                if not line.startswith('"'):
                    continue
                col_match = re.match(r'^"([^"]+)"\s+(.+)$', line)
                if col_match:
                    cols[col_match.group(1)] = _parse_column_def(col_match.group(2))
            tables[table_name] = cols

        for match in alter_pat.finditer(sql_text):
            table_name, body = match.group(1), match.group(2)
            if table_name not in tables:
                continue
            for raw_clause in body.splitlines():
                clause = raw_clause.strip().rstrip(",")
                add_m = re.match(r'^ADD COLUMN (?:IF NOT EXISTS )?"([^"]+)"\s+(.+)$', clause)
                if add_m:
                    col_name = add_m.group(1)
                    if col_name not in tables[table_name]:
                        tables[table_name][col_name] = _parse_column_def(add_m.group(2))
                    continue
                alt_m = re.match(r'^ALTER COLUMN "([^"]+)"\s+(.+)$', clause)
                if alt_m and alt_m.group(1) in tables[table_name]:
                    col_name, action = alt_m.group(1), alt_m.group(2)
                    cur_type, cur_nn, cur_def = tables[table_name][col_name]
                    if "SET NOT NULL" in action:
                        cur_nn = True
                    if "SET DEFAULT" in action:
                        cur_def = True
                    type_m = re.match(r'^TYPE\s+(.+?)\s+USING\b', action)
                    if type_m:
                        cur_type = type_m.group(1).strip()
                    tables[table_name][col_name] = (cur_type, cur_nn, cur_def)
    return tables


def test_text_vs_uuid_primary_and_foreign_keys() -> None:
    assert len(Base.metadata.tables) == 39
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
                "deactivatedAt",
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


def test_all_columns_match_prisma_migrations_sql() -> None:
    migration_dir = Path(__file__).resolve().parents[3] / "prisma" / "migrations"
    prisma_tables = _parse_prisma_tables(migration_dir)
    assert set(Base.metadata.tables.keys()) == set(prisma_tables.keys())

    for table_name, expected_cols in prisma_tables.items():
        sa_table = Base.metadata.tables[table_name]
        assert set(sa_table.columns.keys()) == set(expected_cols.keys()), f"Column mismatch on {table_name}"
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
            elif sql_type == "VARCHAR(500)":
                assert isinstance(col.type, sa.String) and col.type.length == 500, f"{table_name}.{col_name}"
            elif sql_type == "INTEGER":
                assert isinstance(col.type, sa.Integer), f"{table_name}.{col_name}"
            elif sql_type == "DOUBLE PRECISION":
                assert isinstance(col.type, sa.Double), f"{table_name}.{col_name}"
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
