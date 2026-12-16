from __future__ import annotations

import os

import pytest
from sqlalchemy import text

from app.core.config import Settings, get_settings
from app.core.db import dispose_engine, get_session_factory

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()


@pytest.mark.asyncio
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping database smoke test")
async def test_database_connectivity_when_test_database_url_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", TEST_DB_URL)
    get_settings.cache_clear()
    await dispose_engine()

    assert Settings(_env_file=None).database_url.startswith("postgresql+asyncpg://")
    factory = get_session_factory()
    async with factory() as session:
        result = await session.execute(text("SELECT 1"))
        assert result.scalar_one() == 1

    await dispose_engine()
