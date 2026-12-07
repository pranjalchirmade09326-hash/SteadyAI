from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase


def utcnow() -> datetime:
    """Return current timezone-aware UTC datetime for Python-side column defaults."""
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Shared declarative base with Prisma-compatible PK and FK constraint names."""

    metadata = MetaData(
        naming_convention={
            "pk": "%(table_name)s_pkey",
            "fk": "%(table_name)s_%(column_0_name)s_fkey",
        }
    )
