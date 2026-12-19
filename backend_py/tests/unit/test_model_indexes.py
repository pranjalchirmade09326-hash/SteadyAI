from __future__ import annotations

import re
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.orm import configure_mappers

from app.models import Base

_MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "prisma" / "migrations"


def _all_migration_sql() -> str:
    files = sorted(_MIGRATIONS_DIR.glob("*/migration.sql"))
    return "\n".join(p.read_text(encoding="utf-8") for p in files)


def _parse_prisma_indexes(sql_text: str) -> dict[tuple[str, str], tuple[list[str], bool]]:
    """Parse CREATE [UNIQUE] INDEX [IF NOT EXISTS] statements -> {(table, index_name): (columns, is_unique)}."""
    indexes: dict[tuple[str, str], tuple[list[str], bool]] = {}
    pattern = re.compile(
        r'CREATE\s+(UNIQUE\s+)?INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?"([^"]+)"\s+ON\s+"([^"]+)"\s*\(([^)]+)\)\s*;',
    )
    for match in pattern.finditer(sql_text):
        is_unique = bool(match.group(1))
        idx_name = match.group(2)
        table_name = match.group(3)
        cols = [c.strip().strip('"') for c in match.group(4).split(",")]
        indexes[(table_name, idx_name)] = (cols, is_unique)
    return indexes


def _parse_prisma_fks(sql_text: str) -> dict[tuple[str, str], tuple[str, str, str, str, str]]:
    """Parse ADD CONSTRAINT ... FOREIGN KEY -> {(table, fk_name): (col, ref_table, ref_col, on_delete, on_update)}."""
    fks: dict[tuple[str, str], tuple[str, str, str, str, str]] = {}
    pattern = re.compile(
        r'ALTER TABLE "([^"]+)"\s+ADD CONSTRAINT "([^"]+)"\s+FOREIGN KEY \("([^"]+)"\)\s+'
        r'REFERENCES "([^"]+)"\("([^"]+)"\)(?:\s+ON DELETE (RESTRICT|CASCADE|SET NULL))?\s+'
        r'ON UPDATE (CASCADE|RESTRICT|NO ACTION)\s*;',
    )
    for match in pattern.finditer(sql_text):
        table, fk_name, col, ref_table, ref_col, on_delete, on_update = match.groups()
        fks[(table, fk_name)] = (col, ref_table, ref_col, on_delete or "NO ACTION", on_update)
    return fks


def test_configure_mappers_succeeds() -> None:
    configure_mappers()


def test_no_unique_constraints_only_unique_indexes() -> None:
    for table_name, table in Base.metadata.tables.items():
        uniques = [c for c in table.constraints if isinstance(c, sa.UniqueConstraint)]
        assert not uniques, f"Table {table_name} must use unique Index, found UniqueConstraint: {uniques}"


def test_indexes_match_prisma_migrations_sql() -> None:
    expected = _parse_prisma_indexes(_all_migration_sql())
    assert len(expected) == 59

    actual: dict[tuple[str, str], tuple[list[str], bool]] = {}
    for table_name, table in Base.metadata.tables.items():
        for idx in table.indexes:
            assert idx.name is not None
            actual[(table_name, idx.name)] = ([col.name for col in idx.columns], bool(idx.unique))

    assert actual == expected


def test_foreign_keys_and_cascades_match_prisma_migrations_sql() -> None:
    expected = _parse_prisma_fks(_all_migration_sql())
    assert len(expected) == 54

    actual: dict[tuple[str, str], tuple[str, str, str, str, str]] = {}
    for table_name, table in Base.metadata.tables.items():
        for fk in table.foreign_key_constraints:
            assert fk.name is not None
            assert len(fk.elements) == 1
            elem = fk.elements[0]
            actual[(table_name, fk.name)] = (
                elem.parent.name,
                elem.column.table.name,
                elem.column.name,
                fk.ondelete or "NO ACTION",
                fk.onupdate or "NO ACTION",
            )

    assert actual == expected
