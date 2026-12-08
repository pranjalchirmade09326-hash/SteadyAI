from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from jwt import PyJWTError
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.core.config import Settings, get_settings
from app.core.security import verify_jwt


def resolve_rate_limit_storage_uri(settings: Settings) -> str:
    """Use Redis in production (and dev when configured), falling back to memory:// in tests/dev."""
    if settings.app_env == "test":
        return "memory://"
    if settings.app_env == "development" and not settings.redis_url:
        return "memory://"
    return settings.redis_url


def rate_limit_key(request: Request) -> str:
    """Rate-limit by verified JWT user id when valid, otherwise fall back to client IP."""
    auth_header = request.headers.get("authorization")
    if auth_header:
        scheme, sep, token = auth_header.partition(" ")
        if sep and scheme == "Bearer" and token.strip():
            app_obj = request.scope.get("app")
            app_state = getattr(app_obj, "state", None)
            settings_obj = getattr(app_state, "settings", None)
            secret = settings_obj.jwt_secret if isinstance(settings_obj, Settings) else get_settings().jwt_secret
            try:
                claims = verify_jwt(token.strip(), secret=secret)
                return f"user:{claims.sub}"
            except (PyJWTError, ValueError):
                pass

    return f"ip:{get_remote_address(request)}"


def ip_rate_limit_key(request: Request) -> str:
    """Rate-limit strictly by client IP for unauthenticated auth endpoints."""
    return f"ip:{get_remote_address(request)}"


def create_limiter(settings: Settings | None = None) -> Limiter:
    """Construct a slowapi Limiter bound to the resolved storage URI."""
    active_settings = settings if settings is not None else get_settings()
    return Limiter(
        key_func=rate_limit_key,
        storage_uri=resolve_rate_limit_storage_uri(active_settings),
    )


async def rate_limit_exceeded_handler(_request: Request, _exc: Exception) -> JSONResponse:
    """Return Node-compatible JSON error payload on HTTP 429."""
    return JSONResponse(status_code=429, content={"error": "Rate limit exceeded"})


def configure_rate_limiter(app: FastAPI, settings: Settings) -> Limiter:
    """Attach limiter and 429 exception handler to a FastAPI app."""
    if settings.app_env == "test":
        limiter.reset()
    app_limiter = create_limiter(settings)
    app.state.limiter = app_limiter
    app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
    return app_limiter


limiter = create_limiter()
