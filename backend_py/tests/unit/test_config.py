from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings, clean_database_url


def test_clean_database_url_plain() -> None:
    url, args = clean_database_url("postgresql://user:pass@localhost:5432/steadyai")
    assert url == "postgresql+asyncpg://user:pass@localhost:5432/steadyai"
    assert args == {}


def test_clean_database_url_postgres_scheme() -> None:
    url, args = clean_database_url("postgres://user:pass@db.example.com:5432/steadyai")
    assert url == "postgresql+asyncpg://user:pass@db.example.com:5432/steadyai"
    assert args == {}


def test_clean_database_url_neon_ssl_and_channel_binding() -> None:
    url, args = clean_database_url(
        "postgresql://user:pass@ep-cool-rain-123-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
    )
    assert url == "postgresql+asyncpg://user:pass@ep-cool-rain-123-pooler.us-east-2.aws.neon.tech/neondb"
    assert args == {
        "ssl": True,
        "statement_cache_size": 0,
        "prepared_statement_cache_size": 0,
    }


def test_clean_database_url_pooled_drops_pgbouncer_params() -> None:
    url, args = clean_database_url(
        "postgresql://user:pass@host.example.com:6543/db?pgbouncer=true&connection_limit=1&schema=public&connect_timeout=10&sslmode=verify-full&application_name=steady",
        db_pooler=True,
    )
    assert url == "postgresql+asyncpg://user:pass@host.example.com:6543/db?application_name=steady"
    assert args == {
        "ssl": True,
        "statement_cache_size": 0,
        "prepared_statement_cache_size": 0,
    }


def test_production_fail_fast_validation() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            JWT_SECRET="",
            DATABASE_URL="postgresql://u:p@localhost:5432/db",
            REDIS_URL="redis://localhost:6379/0",
        )

    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            JWT_SECRET="a" * 31,
            DATABASE_URL="postgresql://u:p@localhost:5432/db",
            REDIS_URL="redis://localhost:6379/0",
        )

    with pytest.raises(ValidationError, match="DATABASE_URL"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            JWT_SECRET="b" * 32,
            DATABASE_URL="",
            REDIS_URL="redis://localhost:6379/0",
        )

    with pytest.raises(ValidationError, match="REDIS_URL"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            JWT_SECRET="b" * 32,
            DATABASE_URL="postgresql://u:p@localhost:5432/db",
            REDIS_URL="",
        )

    with pytest.raises(ValidationError, match="API_KEY_ENCRYPTION_KEY"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            JWT_SECRET="b" * 32,
            DATABASE_URL="postgresql://u:p@localhost:5432/db",
            REDIS_URL="redis://localhost:6379/0",
            API_KEY_ENCRYPTION_KEY="",
        )

    with pytest.raises(ValidationError, match="API_KEY_ENCRYPTION_KEY"):
        Settings(
            _env_file=None,
            APP_ENV="development",
            API_KEY_ENCRYPTION_KEY="not-a-valid-fernet-key",
        )


def test_unknown_app_env_raises() -> None:
    with pytest.raises(ValidationError, match="Invalid APP_ENV"):
        Settings(_env_file=None, APP_ENV="staging")  # type: ignore[arg-type]


def test_development_defaults_and_cors_allowlist() -> None:
    dev = Settings(_env_file=None, APP_ENV="development", JWT_SECRET="")
    assert len(dev.jwt_secret) == 64
    assert dev.cors_origins_list == ["http://localhost:3001", "http://127.0.0.1:3001"]
    assert dev.llm_provider == "gemini"

    prod = Settings(
        _env_file=None,
        APP_ENV="production",
        JWT_SECRET="x" * 32,
        DATABASE_URL="postgresql://u:p@localhost:5432/db",
        REDIS_URL="redis://localhost:6379/0",
        API_KEY_ENCRYPTION_KEY="MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        PUBLIC_BASE_URL="https://api.steadyai.io",
        CORS_ORIGINS="*, https://app.steadyai.io/ , http://localhost:3001",
    )
    assert prod.cors_origins_list == ["https://app.steadyai.io", "http://localhost:3001"]

    prod_default_cors = Settings(
        _env_file=None,
        APP_ENV="production",
        JWT_SECRET="x" * 32,
        DATABASE_URL="postgresql://u:p@localhost:5432/db",
        REDIS_URL="redis://localhost:6379/0",
        API_KEY_ENCRYPTION_KEY="MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        PUBLIC_BASE_URL="https://api.steadyai.io",
    )
    assert prod_default_cors.cors_origins_list == []

    with pytest.raises(ValidationError, match="PUBLIC_BASE_URL"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            JWT_SECRET="x" * 32,
            DATABASE_URL="postgresql://u:p@localhost:5432/db",
            REDIS_URL="redis://localhost:6379/0",
            API_KEY_ENCRYPTION_KEY="MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        )


def test_llm_provider_fallback_order() -> None:
    s1 = Settings(_env_file=None, GEMINI_API_KEY="g", OPENAI_API_KEY="o", GROQ_API_KEY="q")
    assert s1.llm_provider_order == ["gemini", "openai", "groq"]

    s2 = Settings(_env_file=None, LLM_PROVIDER="openai", OPENAI_API_KEY="o", GROQ_API_KEY="q")
    assert s2.llm_provider_order == ["openai", "groq"]

    s3 = Settings(_env_file=None)
    assert s3.llm_provider_order == []


def test_env_loading_and_invalid_port_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("PORT", "4000")
    monkeypatch.setenv("LLM_TIMEOUT_MS", "-5")
    monkeypatch.setenv("ALLOW_DEV_AUTH", "true")
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@localhost:5432/testdb")

    loaded = Settings(_env_file=None)
    assert loaded.app_env == "test"
    assert loaded.port == 4000
    assert loaded.llm_timeout_ms == 15000
    assert loaded.allow_dev_auth is True
    assert loaded.database_url == "postgresql+asyncpg://u:p@localhost:5432/testdb"

    with pytest.raises(ValidationError, match="PORT"):
        Settings(_env_file=None, PORT=0)

