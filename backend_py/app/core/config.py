from __future__ import annotations

import ipaddress
import secrets
from functools import lru_cache
from typing import Annotated, Any, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from cryptography.fernet import Fernet
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

AppEnv = Literal["development", "test", "production"]
LlmProvider = Literal["gemini", "openai", "groq", "fake"]
NutritionAiProvider = Literal["gemini", "groq"]
NotificationDispatcherName = Literal["console", "in_app", "none"]

_PROCESS_DEV_JWT_SECRET: str = secrets.token_hex(32)

_UNSUPPORTED_ASYNCPG_QUERY_PARAMS = frozenset(
    {
        "sslmode",
        "channel_binding",
        "pgbouncer",
        "connection_limit",
        "schema",
        "connect_timeout",
    }
)
_SSL_TRUE_MODES = frozenset({"require", "verify-ca", "verify-full"})


def clean_database_url(raw_url: str, *, db_pooler: bool = False) -> tuple[str, dict[str, Any]]:
    """Convert a Postgres connection string to asyncpg format and extract connect_args."""
    trimmed = raw_url.strip()
    if not trimmed:
        return "", {}

    parts = urlsplit(trimmed)
    scheme = parts.scheme.lower()
    if scheme in {"postgresql", "postgres", "postgresql+asyncpg"}:
        scheme = "postgresql+asyncpg"
    else:
        raise ValueError(f"Unsupported database URL scheme: {parts.scheme}")

    connect_args: dict[str, Any] = {}
    kept_query: list[tuple[str, str]] = []

    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        lowered = key.lower()
        if lowered == "sslmode" and value.strip().lower() in _SSL_TRUE_MODES:
            connect_args["ssl"] = True
        if lowered in _UNSUPPORTED_ASYNCPG_QUERY_PARAMS:
            continue
        kept_query.append((key, value))

    hostname = (parts.hostname or "").lower()
    if db_pooler or "-pooler" in hostname:
        connect_args["statement_cache_size"] = 0
        connect_args["prepared_statement_cache_size"] = 0

    cleaned = urlunsplit((scheme, parts.netloc, parts.path, urlencode(kept_query), parts.fragment))
    return cleaned, connect_args


def _parse_comma_list(value: object, *, strip_trailing_slash: bool = False, drop_wildcard: bool = False) -> list[str]:
    if isinstance(value, str):
        items = [part.strip() for part in value.split(",")]
    elif isinstance(value, list):
        items = [str(part).strip() for part in value]
    else:
        raise TypeError("Expected comma-separated string or list of strings")

    normalized: list[str] = []
    for item in items:
        cleaned = item.rstrip("/") if strip_trailing_slash else item
        if not cleaned:
            continue
        if drop_wildcard and cleaned == "*":
            continue
        normalized.append(cleaned)
    return normalized


class Settings(BaseSettings):
    """Application settings mirroring src/config/env.ts plus Python runtime config."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        populate_by_name=True,
        extra="ignore",
    )

    app_env: AppEnv = Field(default="development", alias="APP_ENV")
    port: int = Field(default=3000, alias="PORT")
    host: str = Field(default="0.0.0.0", alias="HOST")

    database_url: str = Field(default="", alias="DATABASE_URL")
    direct_url: str = Field(default="", alias="DIRECT_URL")
    db_pooler: bool = Field(default=False, alias="DB_POOLER")
    database_connect_args: dict[str, Any] = Field(default_factory=dict, exclude=True)

    redis_url: str = Field(default="", alias="REDIS_URL")

    google_client_id: str = Field(default="", alias="GOOGLE_CLIENT_ID")
    google_client_secret: str = Field(default="", alias="GOOGLE_CLIENT_SECRET")

    jwt_secret: str = Field(default="", alias="JWT_SECRET")
    allow_dev_auth: bool = Field(default=False, alias="ALLOW_DEV_AUTH")
    allow_anon_onboarding: bool = Field(default=False, alias="ALLOW_ANON_ONBOARDING")

    supabase_url: str = Field(default="", alias="SUPABASE_URL")
    supabase_publishable_key: str = Field(default="", alias="SUPABASE_PUBLISHABLE_KEY")
    supabase_service_role_key: str = Field(default="", alias="SUPABASE_SERVICE_ROLE_KEY")
    supabase_storage_bucket: str = Field(default="nutrition-images", alias="SUPABASE_STORAGE_BUCKET")
    image_url_allowed_hosts: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        alias="IMAGE_URL_ALLOWED_HOSTS",
    )

    nutrition_ai_provider: NutritionAiProvider = Field(default="gemini", alias="NUTRITION_AI_PROVIDER")
    llm_provider: LlmProvider = Field(default="gemini", alias="LLM_PROVIDER")
    llm_timeout_ms: int = Field(default=15000, alias="LLM_TIMEOUT_MS")

    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    openai_model: str = Field(default="gpt-4.1-mini", alias="OPENAI_MODEL")
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.0-flash", alias="GEMINI_MODEL")
    groq_api_key: str = Field(default="", alias="GROQ_API_KEY")
    groq_model: str = Field(default="llama-3.3-70b-versatile", alias="GROQ_MODEL")

    api_key_encryption_key: str = Field(default="", alias="API_KEY_ENCRYPTION_KEY")
    payments_enabled: bool = Field(default=False, alias="PAYMENTS_ENABLED")

    apps_mcp_api_key: str = Field(default="", alias="APPS_MCP_API_KEY")
    public_base_url: str = Field(default="", alias="PUBLIC_BASE_URL")
    openai_apps_challenge_token: str = Field(default="", alias="OPENAI_APPS_CHALLENGE_TOKEN")
    oauth_allowed_redirect_uris: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        alias="OAUTH_ALLOWED_REDIRECT_URIS",
    )

    cors_origins: Annotated[list[str], NoDecode] | None = Field(default=None, alias="CORS_ORIGINS")
    trusted_proxy_ips: Annotated[list[str], NoDecode] = Field(default_factory=list, alias="TRUSTED_PROXY_IPS")
    notification_dispatcher: NotificationDispatcherName = Field(default="console", alias="NOTIFICATION_DISPATCHER")

    @field_validator("app_env", mode="before")
    @classmethod
    def validate_app_env(cls, value: object) -> str:
        if value is None:
            return "development"
        if not isinstance(value, str):
            raise TypeError("APP_ENV must be one of development, test, production")
        cleaned = value.strip()
        if cleaned not in {"development", "test", "production"}:
            raise ValueError(f"Invalid APP_ENV: {value!r}")
        return cleaned

    @field_validator("port")
    @classmethod
    def validate_port(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("PORT must be a positive number")
        return value

    @field_validator("llm_timeout_ms", mode="before")
    @classmethod
    def validate_llm_timeout_ms(cls, value: object) -> int:
        if value is None or value == "" or isinstance(value, bool):
            return 15000
        if isinstance(value, int):
            return value if value > 0 else 15000
        if isinstance(value, str):
            try:
                parsed = int(value.strip())
            except ValueError:
                return 15000
            return parsed if parsed > 0 else 15000
        return 15000

    @field_validator("nutrition_ai_provider", mode="before")
    @classmethod
    def validate_nutrition_provider(cls, value: object) -> str:
        if value is None or str(value).strip() == "":
            return "gemini"
        return "groq" if str(value).strip().lower() == "groq" else "gemini"

    @field_validator("llm_provider", mode="before")
    @classmethod
    def validate_llm_provider(cls, value: object) -> str:
        if value is None or str(value).strip() == "":
            return "gemini"
        lowered = str(value).strip().lower()
        return lowered if lowered in {"gemini", "openai", "groq", "fake"} else "gemini"

    @field_validator("image_url_allowed_hosts", mode="before")
    @classmethod
    def parse_image_url_allowed_hosts(cls, value: object) -> list[str]:
        if value is None:
            return []
        return [host.lower() for host in _parse_comma_list(value)]

    @field_validator("oauth_allowed_redirect_uris", mode="before")
    @classmethod
    def parse_oauth_allowed_redirect_uris(cls, value: object) -> list[str]:
        if value is None:
            return []
        return _parse_comma_list(value, strip_trailing_slash=False, drop_wildcard=True)

    @field_validator("notification_dispatcher", mode="before")
    @classmethod
    def validate_notification_dispatcher(cls, value: object) -> str:
        if value is None or str(value).strip() == "":
            return "console"
        lowered = str(value).strip().lower()
        if lowered not in {"console", "in_app", "none"}:
            raise ValueError(f"Invalid NOTIFICATION_DISPATCHER: {value!r}")
        return lowered

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str] | None:
        if value is None:
            return None
        return _parse_comma_list(value, strip_trailing_slash=True, drop_wildcard=True)

    @field_validator("trusted_proxy_ips", mode="before")
    @classmethod
    def parse_trusted_proxy_ips(cls, value: object) -> list[str]:
        if value is None:
            return []
        entries = _parse_comma_list(value, strip_trailing_slash=False, drop_wildcard=False)
        for entry in entries:
            if entry == "*":
                raise ValueError("TRUSTED_PROXY_IPS must not contain wildcard '*'")
            try:
                ipaddress.ip_network(entry, strict=False)
            except ValueError as exc:
                raise ValueError(f"Invalid IP or CIDR in TRUSTED_PROXY_IPS: {entry!r}") from exc
        return entries

    @model_validator(mode="after")
    def finalize_settings(self) -> Settings:
        self.jwt_secret = self.jwt_secret.strip()
        self.database_url = self.database_url.strip()
        self.redis_url = self.redis_url.strip()
        self.api_key_encryption_key = self.api_key_encryption_key.strip()
        self.public_base_url = self.public_base_url.strip()
        self.apps_mcp_api_key = self.apps_mcp_api_key.strip()

        if self.apps_mcp_api_key and len(self.apps_mcp_api_key) < 32:
            raise ValueError("APPS_MCP_API_KEY must be at least 32 characters when set")

        if self.api_key_encryption_key:
            try:
                Fernet(self.api_key_encryption_key.encode("utf-8"))
            except (ValueError, TypeError) as exc:
                raise ValueError("API_KEY_ENCRYPTION_KEY must be a valid Fernet key") from exc

        if self.llm_provider == "fake" and self.app_env != "test":
            raise ValueError("LLM_PROVIDER='fake' is only allowed when APP_ENV='test'")

        if self.app_env == "production":
            if len(self.jwt_secret) < 32:
                raise ValueError("JWT_SECRET must be at least 32 characters in production")
            if not self.database_url:
                raise ValueError("DATABASE_URL must be non-empty in production")
            if not self.redis_url:
                raise ValueError("REDIS_URL must be non-empty in production")
            redis_scheme = urlsplit(self.redis_url).scheme.lower()
            if redis_scheme not in {"redis", "rediss"}:
                raise ValueError("REDIS_URL must use redis:// or rediss:// scheme in production")
            if not self.api_key_encryption_key:
                raise ValueError("API_KEY_ENCRYPTION_KEY must be non-empty in production")
            if self.public_base_url:
                pub_parts = urlsplit(self.public_base_url)
                if pub_parts.scheme.lower() != "https" or not pub_parts.hostname:
                    raise ValueError("PUBLIC_BASE_URL must use https:// in production")
            elif self.supabase_url.strip() and self.supabase_publishable_key.strip():
                raise ValueError(
                    "PUBLIC_BASE_URL must be set to an https:// URL in production when Supabase OAuth is configured"
                )
        elif not self.jwt_secret:
            self.jwt_secret = _PROCESS_DEV_JWT_SECRET

        if self.database_url:
            cleaned_url, connect_args = clean_database_url(self.database_url, db_pooler=self.db_pooler)
            self.database_url = cleaned_url
            self.database_connect_args = connect_args
        else:
            self.database_connect_args = {}

        if self.cors_origins is None:
            self.cors_origins = [] if self.app_env == "production" else ["http://localhost:3001", "http://127.0.0.1:3001"]

        return self

    @property
    def cors_origins_list(self) -> list[str]:
        return self.cors_origins if self.cors_origins is not None else []

    @property
    def trusted_proxy_networks(self) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
        return tuple(ipaddress.ip_network(entry, strict=False) for entry in self.trusted_proxy_ips)

    @property
    def llm_provider_order(self) -> list[LlmProvider]:
        """Configured primary provider first, then remaining providers in default order with a key."""
        if self.llm_provider == "fake":
            return ["fake"]
        keys: dict[Literal["gemini", "openai", "groq"], str] = {
            "gemini": self.gemini_api_key.strip(),
            "openai": self.openai_api_key.strip(),
            "groq": self.groq_api_key.strip(),
        }
        ordered: list[LlmProvider] = []
        primary = self.llm_provider
        for candidate in (primary, "gemini", "openai", "groq"):
            if candidate not in ordered and keys[candidate]:
                ordered.append(candidate)
        return ordered


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
