from __future__ import annotations

import ipaddress

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from jwt import PyJWTError
from limits.storage import storage_from_string
from limits.strategies import STRATEGIES
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded

from app.core.config import Settings, get_settings
from app.core.security import verify_jwt


def _active_settings_for_request(request: Request) -> Settings:
    app_obj = request.scope.get("app")
    app_state = getattr(app_obj, "state", None)
    settings_obj = getattr(app_state, "settings", None)
    return settings_obj if isinstance(settings_obj, Settings) else get_settings()


def _parse_ip(raw: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    candidate = raw.strip()
    if not candidate:
        return None
    if candidate.startswith("[") and "]" in candidate:
        candidate = candidate[1 : candidate.index("]")]
    elif candidate.count(":") == 1 and "." in candidate:
        candidate = candidate.rsplit(":", 1)[0]
    try:
        return ipaddress.ip_address(candidate)
    except ValueError:
        return None


def _is_trusted_proxy(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
    networks: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...],
) -> bool:
    return any(ip in net for net in networks)


def get_client_ip(request: Request) -> str:
    """Resolve client IP, trusting forwarded headers strictly when peer is in TRUSTED_PROXY_IPS."""
    peer_raw = request.client.host if request.client and request.client.host else ""
    if not peer_raw:
        return "127.0.0.1"

    networks = _active_settings_for_request(request).trusted_proxy_networks
    if not networks:
        return peer_raw

    peer_ip = _parse_ip(peer_raw)
    if peer_ip is None or not _is_trusted_proxy(peer_ip, networks):
        return peer_raw

    xff_values = request.headers.getlist("x-forwarded-for")
    if xff_values:
        parsed_chain: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
        for header_val in xff_values:
            for part in header_val.split(","):
                parsed = _parse_ip(part)
                if parsed is not None:
                    parsed_chain.append(parsed)
        if parsed_chain:
            # Walk right-to-left past trusted proxies so attacker-prepended leftmost values are ignored.
            for candidate_ip in reversed(parsed_chain):
                if not _is_trusted_proxy(candidate_ip, networks):
                    return str(candidate_ip)
            return str(parsed_chain[0])

    real_ip_raw = request.headers.get("x-real-ip", "")
    real_ip = _parse_ip(real_ip_raw)
    if real_ip is not None:
        return str(real_ip)

    return peer_raw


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
            secret = _active_settings_for_request(request).jwt_secret
            try:
                claims = verify_jwt(token.strip(), secret=secret)
                return f"user:{claims.sub}"
            except (PyJWTError, ValueError):
                pass

    return f"ip:{get_client_ip(request)}"


def ip_rate_limit_key(request: Request) -> str:
    """Rate-limit strictly by client IP for unauthenticated auth endpoints."""
    return f"ip:{get_client_ip(request)}"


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


def _rebind_limiter_storage(target: Limiter, storage_uri: str) -> None:
    """Rebind a slowapi Limiter's underlying storage backend when resolved storage URI changes."""
    current_uri = getattr(target, "_storage_uri", None)
    if current_uri == storage_uri:
        return
    storage_options = getattr(target, "_storage_options", {})
    strategy = getattr(target, "_strategy", None) or "fixed-window"
    new_storage = storage_from_string(storage_uri, **storage_options)
    target._storage_uri = storage_uri
    target._storage = new_storage
    target._limiter = STRATEGIES[strategy](new_storage)
    target._storage_dead = False


def configure_rate_limiter(app: FastAPI, settings: Settings) -> Limiter:
    """Rebind the shared route limiter to the app's resolved storage URI and attach 429 handler."""
    storage_uri = resolve_rate_limit_storage_uri(settings)
    _rebind_limiter_storage(limiter, storage_uri)
    if settings.app_env == "test" and storage_uri == "memory://":
        limiter.reset()
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
    return limiter


limiter = create_limiter()
