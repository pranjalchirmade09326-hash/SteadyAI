"""Compare PostgreSQL schema objects between TEST (Alembic) and VERIFY (Prisma).

Read-only inspection of ``information_schema`` and ``pg_catalog`` comparing:
tables, columns (type, nullability, default), enums & labels, primary keys,
unique constraints / unique indexes, non-unique indexes (name and columns), and
foreign keys (name, columns, referenced table/columns, ON DELETE / ON UPDATE).

Usage (from ``backend_py/``):
    uv run python -m tools.compare_schema
"""

from __future__ import annotations

import asyncio
import os
import urllib.parse
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import clean_database_url

_IGNORED_TABLES = frozenset({"_prisma_migrations", "alembic_version"})

_FK_ACTIONS = {
    "a": "NO ACTION",
    "r": "RESTRICT",
    "c": "CASCADE",
    "n": "SET NULL",
    "d": "SET DEFAULT",
}


@dataclass(frozen=True, slots=True)
class SchemaSnapshot:
    tables: set[str]
    columns: dict[tuple[str, str], tuple[str, str, int | None, str, str | None]]
    enums: dict[str, tuple[str, ...]]
    primary_keys: dict[str, tuple[str, str]]
    unique_indexes: dict[tuple[str, str], str]
    indexes: dict[tuple[str, str], str]
    foreign_keys: dict[tuple[str, str], tuple[str, str, str, str]]


def _require_env(env_name: str, token: str) -> str:
    raw = os.environ.get(env_name, "").strip()
    if not raw:
        raise RuntimeError(f"{env_name} must be set")
    parsed = urllib.parse.urlsplit(raw)
    if token not in parsed.path.lower():
        raise RuntimeError(f"Refusing to touch {env_name}: DB name must contain {token!r}")
    return raw


def _mask_db_name(raw_url: str) -> str:
    parsed = urllib.parse.urlsplit(raw_url)
    return parsed.path.lstrip("/") or "<unknown>"


async def _capture_snapshot(raw_url: str) -> SchemaSnapshot:
    async_url, connect_args = clean_database_url(raw_url)
    engine = create_async_engine(async_url, connect_args=connect_args)
    try:
        async with engine.connect() as conn:
            table_rows = (
                await conn.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename")
                )
            ).all()
            tables = {str(r[0]) for r in table_rows if str(r[0]) not in _IGNORED_TABLES}

            col_rows = (
                await conn.execute(
                    text(
                        """
                        SELECT table_name, column_name, data_type, udt_name,
                               character_maximum_length, is_nullable, column_default
                        FROM information_schema.columns
                        WHERE table_schema = 'public'
                        ORDER BY table_name, column_name
                        """
                    )
                )
            ).all()
            columns: dict[tuple[str, str], tuple[str, str, int | None, str, str | None]] = {}
            for tbl, col, dtype, udt, char_len, is_null, dflt in col_rows:
                if str(tbl) in _IGNORED_TABLES:
                    continue
                columns[(str(tbl), str(col))] = (
                    str(dtype),
                    str(udt),
                    int(char_len) if char_len is not None else None,
                    str(is_null),
                    str(dflt) if dflt is not None else None,
                )

            enum_rows = (
                await conn.execute(
                    text(
                        """
                        SELECT t.typname, e.enumlabel
                        FROM pg_type t
                        JOIN pg_enum e ON t.oid = e.enumtypid
                        JOIN pg_namespace n ON n.oid = t.typnamespace
                        WHERE n.nspname = 'public'
                        ORDER BY t.typname, e.enumsortorder
                        """
                    )
                )
            ).all()
            enum_map: dict[str, list[str]] = {}
            for ename, elabel in enum_rows:
                enum_map.setdefault(str(ename), []).append(str(elabel))
            enums = {k: tuple(v) for k, v in enum_map.items()}

            pk_rows = (
                await conn.execute(
                    text(
                        """
                        SELECT c.relname AS table_name, con.conname, pg_get_constraintdef(con.oid) AS defn
                        FROM pg_constraint con
                        JOIN pg_class c ON c.oid = con.conrelid
                        JOIN pg_namespace n ON n.oid = c.relnamespace
                        WHERE n.nspname = 'public' AND con.contype = 'p'
                        ORDER BY c.relname
                        """
                    )
                )
            ).all()
            primary_keys = {
                str(tbl): (str(conname), str(defn))
                for tbl, conname, defn in pk_rows
                if str(tbl) not in _IGNORED_TABLES
            }

            idx_rows = (
                await conn.execute(
                    text(
                        """
                        SELECT t.relname AS table_name, i.relname AS index_name,
                               ix.indisunique, ix.indisprimary, pg_get_indexdef(i.oid) AS defn
                        FROM pg_index ix
                        JOIN pg_class t ON t.oid = ix.indrelid
                        JOIN pg_class i ON i.oid = ix.indexrelid
                        JOIN pg_namespace n ON n.oid = t.relnamespace
                        WHERE n.nspname = 'public'
                        ORDER BY t.relname, i.relname
                        """
                    )
                )
            ).all()
            unique_indexes: dict[tuple[str, str], str] = {}
            indexes: dict[tuple[str, str], str] = {}
            for tbl, idx_name, is_uniq, is_pk, defn in idx_rows:
                if str(tbl) in _IGNORED_TABLES or bool(is_pk):
                    continue
                if bool(is_uniq):
                    unique_indexes[(str(tbl), str(idx_name))] = str(defn)
                else:
                    indexes[(str(tbl), str(idx_name))] = str(defn)

            fk_rows = (
                await conn.execute(
                    text(
                        """
                        SELECT c.relname AS table_name, con.conname,
                               pg_get_constraintdef(con.oid) AS defn,
                               refc.relname AS ref_table,
                               con.confdeltype, con.confupdtype
                        FROM pg_constraint con
                        JOIN pg_class c ON c.oid = con.conrelid
                        JOIN pg_class refc ON refc.oid = con.confrelid
                        JOIN pg_namespace n ON n.oid = c.relnamespace
                        WHERE n.nspname = 'public' AND con.contype = 'f'
                        ORDER BY c.relname, con.conname
                        """
                    )
                )
            ).all()
            foreign_keys: dict[tuple[str, str], tuple[str, str, str, str]] = {}
            for tbl, conname, defn, ref_tbl, del_t, upd_t in fk_rows:
                if str(tbl) in _IGNORED_TABLES:
                    continue
                foreign_keys[(str(tbl), str(conname))] = (
                    str(defn),
                    str(ref_tbl),
                    _FK_ACTIONS.get(str(del_t), str(del_t)),
                    _FK_ACTIONS.get(str(upd_t), str(upd_t)),
                )

        return SchemaSnapshot(
            tables=tables,
            columns=columns,
            enums=enums,
            primary_keys=primary_keys,
            unique_indexes=unique_indexes,
            indexes=indexes,
            foreign_keys=foreign_keys,
        )
    finally:
        await engine.dispose()


def _diff_mapping(label: str, left: dict[Any, Any], right: dict[Any, Any]) -> tuple[int, list[str]]:
    diffs: list[str] = []
    for k in sorted(set(left) - set(right)):
        diffs.append(f"  - [{label}] only in TEST: {k} = {left[k]!r}")
    for k in sorted(set(right) - set(left)):
        diffs.append(f"  - [{label}] only in VERIFY: {k} = {right[k]!r}")
    for k in sorted(set(left) & set(right)):
        if left[k] != right[k]:
            diffs.append(f"  - [{label}] mismatch {k}: TEST={left[k]!r} vs VERIFY={right[k]!r}")
    return len(diffs), diffs


async def compare_schemas() -> int:
    test_url = _require_env("TEST_DATABASE_URL", "test")
    verify_url = _require_env("VERIFY_DATABASE_URL", "verify")
    print(f"Comparing TEST ({_mask_db_name(test_url)}) vs VERIFY ({_mask_db_name(verify_url)})")

    test_snap, verify_snap = await asyncio.gather(
        _capture_snapshot(test_url),
        _capture_snapshot(verify_url),
    )

    table_only_test = sorted(test_snap.tables - verify_snap.tables)
    table_only_verify = sorted(verify_snap.tables - test_snap.tables)
    table_diffs = len(table_only_test) + len(table_only_verify)
    detail_lines: list[str] = []
    for t in table_only_test:
        detail_lines.append(f"  - [tables] only in TEST: {t}")
    for t in table_only_verify:
        detail_lines.append(f"  - [tables] only in VERIFY: {t}")

    checks = [
        ("Tables", len(test_snap.tables), len(verify_snap.tables), table_diffs),
    ]
    mappings: list[tuple[str, dict[Any, Any], dict[Any, Any]]] = [
        ("Columns", test_snap.columns, verify_snap.columns),
        ("Enums", test_snap.enums, verify_snap.enums),
        ("Primary keys", test_snap.primary_keys, verify_snap.primary_keys),
        ("Unique indexes", test_snap.unique_indexes, verify_snap.unique_indexes),
        ("Indexes", test_snap.indexes, verify_snap.indexes),
        ("Foreign keys", test_snap.foreign_keys, verify_snap.foreign_keys),
    ]
    for name, lmap, rmap in mappings:
        cnt, lines = _diff_mapping(name, lmap, rmap)
        checks.append((name, len(lmap), len(rmap), cnt))
        detail_lines.extend(lines)

    print("\n| Object | TEST (Alembic) | VERIFY (Prisma) | Differences |")
    print("|---|---:|---:|---:|")
    total_diffs = 0
    for name, lcnt, rcnt, dcnt in checks:
        total_diffs += dcnt
        print(f"| {name} | {lcnt} | {rcnt} | {dcnt} |")

    if detail_lines:
        print("\nDifferences:")
        for line in detail_lines:
            print(line)
    else:
        print("\nSCHEMA_MATCH: ZERO DIFFERENCES")
    return 1 if total_diffs > 0 else 0


def main() -> None:
    raise SystemExit(asyncio.run(compare_schemas()))


if __name__ == "__main__":
    main()
