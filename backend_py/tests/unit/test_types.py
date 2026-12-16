from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

from sqlalchemy.dialects.postgresql import TIMESTAMP, dialect

from app.models import Base
from app.models.types import UtcNaive


def test_utc_naive_type_decorator() -> None:
    td = UtcNaive()
    assert isinstance(td.impl, TIMESTAMP)
    assert td.impl.precision == 3
    assert td.impl.timezone is False
    assert td.cache_ok is True

    pg_dialect = dialect()
    plus_530 = timezone(timedelta(hours=5, minutes=30))
    aware_ist = datetime(2026, 12, 7, 18, 30, 0, tzinfo=plus_530)
    bound = td.process_bind_param(aware_ist, pg_dialect)
    assert bound == datetime(2026, 12, 7, 13, 0, 0)
    assert bound is not None and bound.tzinfo is None

    naive = datetime(2026, 12, 7, 13, 0, 0)
    assert td.process_bind_param(naive, pg_dialect) == naive
    assert td.process_bind_param(None, pg_dialect) is None

    loaded = td.process_result_value(naive, pg_dialect)
    assert loaded == datetime(2026, 12, 7, 13, 0, 0, tzinfo=UTC)
    assert td.process_result_value(None, pg_dialect) is None


def test_all_32_tables_registered_on_base() -> None:
    assert len(Base.metadata.tables) == 32
