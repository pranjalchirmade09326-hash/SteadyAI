from __future__ import annotations

import asyncio
import json
import time
from dataclasses import asdict, dataclass
from typing import Protocol
from urllib.parse import urlsplit

import redis.asyncio as aioredis

from app.core.config import Settings

FLOW_KEY_PREFIX = "steadyai:oauth:flow:"
SESSION_KEY_PREFIX = "steadyai:oauth:session:"
CODE_KEY_PREFIX = "steadyai:oauth:code:"


def _now_ms() -> int:
    return int(time.time() * 1000)


@dataclass(frozen=True, slots=True)
class PendingSupabaseFlow:
    id: str
    provider: str
    return_to: str
    code_verifier: str
    created_at: int
    expires_at: int

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, raw: str) -> PendingSupabaseFlow:
        data = json.loads(raw)
        return cls(
            id=str(data["id"]),
            provider=str(data["provider"]),
            return_to=str(data["return_to"]),
            code_verifier=str(data["code_verifier"]),
            created_at=int(data["created_at"]),
            expires_at=int(data["expires_at"]),
        )


@dataclass(frozen=True, slots=True)
class McpOAuthSession:
    id: str
    access_token: str
    refresh_token: str | None
    user_id: str
    user_email: str | None
    created_at: int
    expires_at: int

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, raw: str) -> McpOAuthSession:
        data = json.loads(raw)
        refresh = data.get("refresh_token")
        email = data.get("user_email")
        return cls(
            id=str(data["id"]),
            access_token=str(data["access_token"]),
            refresh_token=str(refresh) if isinstance(refresh, str) else None,
            user_id=str(data["user_id"]),
            user_email=str(email) if isinstance(email, str) else None,
            created_at=int(data["created_at"]),
            expires_at=int(data["expires_at"]),
        )


@dataclass(frozen=True, slots=True)
class McpAuthorizationCode:
    code: str
    session_id: str
    client_id: str
    redirect_uri: str
    scope: str
    code_challenge: str
    code_challenge_method: str
    created_at: int
    expires_at: int

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, raw: str) -> McpAuthorizationCode:
        data = json.loads(raw)
        return cls(
            code=str(data["code"]),
            session_id=str(data["session_id"]),
            client_id=str(data["client_id"]),
            redirect_uri=str(data["redirect_uri"]),
            scope=str(data["scope"]),
            code_challenge=str(data["code_challenge"]),
            code_challenge_method=str(data["code_challenge_method"]),
            created_at=int(data["created_at"]),
            expires_at=int(data["expires_at"]),
        )


class OAuthStateStore(Protocol):
    """State store backing OAuth flows, MCP sessions, and single-use authorization codes."""

    async def save_flow(self, flow: PendingSupabaseFlow, ttl_seconds: int) -> None: ...

    async def consume_flow(self, flow_id: str) -> PendingSupabaseFlow | None: ...

    async def save_session(self, session: McpOAuthSession, ttl_seconds: int) -> None: ...

    async def get_session(self, session_id: str) -> McpOAuthSession | None: ...

    async def delete_session(self, session_id: str) -> None: ...

    async def save_code(self, auth_code: McpAuthorizationCode, ttl_seconds: int) -> None: ...

    async def consume_code(self, code: str) -> McpAuthorizationCode | None: ...

    async def close(self) -> None: ...


class RedisOAuthStateStore:
    """Production Redis-backed OAuth/MCP state store with atomic GETDEL single-use consumption."""

    def __init__(self, redis_url: str, *, client: aioredis.Redis | None = None) -> None:
        self._client: aioredis.Redis = (
            client if client is not None else aioredis.from_url(redis_url, decode_responses=True)
        )

    async def save_flow(self, flow: PendingSupabaseFlow, ttl_seconds: int) -> None:
        await self._client.set(f"{FLOW_KEY_PREFIX}{flow.id}", flow.to_json(), ex=max(1, ttl_seconds))

    async def consume_flow(self, flow_id: str) -> PendingSupabaseFlow | None:
        if not flow_id:
            return None
        raw = await self._client.getdel(f"{FLOW_KEY_PREFIX}{flow_id}")
        if not isinstance(raw, str):
            return None
        flow = PendingSupabaseFlow.from_json(raw)
        return None if flow.expires_at <= _now_ms() else flow

    async def save_session(self, session: McpOAuthSession, ttl_seconds: int) -> None:
        await self._client.set(f"{SESSION_KEY_PREFIX}{session.id}", session.to_json(), ex=max(1, ttl_seconds))

    async def get_session(self, session_id: str) -> McpOAuthSession | None:
        if not session_id:
            return None
        raw = await self._client.get(f"{SESSION_KEY_PREFIX}{session_id}")
        if not isinstance(raw, str):
            return None
        session = McpOAuthSession.from_json(raw)
        if session.expires_at <= _now_ms():
            await self._client.delete(f"{SESSION_KEY_PREFIX}{session_id}")
            return None
        return session

    async def delete_session(self, session_id: str) -> None:
        if session_id:
            await self._client.delete(f"{SESSION_KEY_PREFIX}{session_id}")

    async def save_code(self, auth_code: McpAuthorizationCode, ttl_seconds: int) -> None:
        await self._client.set(f"{CODE_KEY_PREFIX}{auth_code.code}", auth_code.to_json(), ex=max(1, ttl_seconds))

    async def consume_code(self, code: str) -> McpAuthorizationCode | None:
        if not code:
            return None
        raw = await self._client.getdel(f"{CODE_KEY_PREFIX}{code}")
        if not isinstance(raw, str):
            return None
        record = McpAuthorizationCode.from_json(raw)
        return record

    async def close(self) -> None:
        await self._client.aclose()


class InMemoryOAuthStateStore:
    """Single-process test/development OAuth state store (forbidden in production)."""

    def __init__(self, *, app_env: str = "test") -> None:
        if app_env == "production":
            raise RuntimeError("InMemoryOAuthStateStore cannot be used in production")
        self._lock = asyncio.Lock()
        self._flows: dict[str, PendingSupabaseFlow] = {}
        self._sessions: dict[str, McpOAuthSession] = {}
        self._codes: dict[str, McpAuthorizationCode] = {}

    def _prune_unlocked(self, now_ms: int) -> None:
        self._flows = {k: v for k, v in self._flows.items() if v.expires_at > now_ms}
        self._sessions = {k: v for k, v in self._sessions.items() if v.expires_at > now_ms}
        self._codes = {k: v for k, v in self._codes.items() if v.expires_at > now_ms}

    async def save_flow(self, flow: PendingSupabaseFlow, ttl_seconds: int) -> None:
        del ttl_seconds
        async with self._lock:
            self._prune_unlocked(_now_ms())
            self._flows[flow.id] = flow

    async def consume_flow(self, flow_id: str) -> PendingSupabaseFlow | None:
        if not flow_id:
            return None
        async with self._lock:
            now_ms = _now_ms()
            self._prune_unlocked(now_ms)
            return self._flows.pop(flow_id, None)

    async def save_session(self, session: McpOAuthSession, ttl_seconds: int) -> None:
        del ttl_seconds
        async with self._lock:
            self._prune_unlocked(_now_ms())
            self._sessions[session.id] = session

    async def get_session(self, session_id: str) -> McpOAuthSession | None:
        if not session_id:
            return None
        async with self._lock:
            now_ms = _now_ms()
            self._prune_unlocked(now_ms)
            return self._sessions.get(session_id)

    async def delete_session(self, session_id: str) -> None:
        async with self._lock:
            self._sessions.pop(session_id, None)

    async def save_code(self, auth_code: McpAuthorizationCode, ttl_seconds: int) -> None:
        del ttl_seconds
        async with self._lock:
            self._prune_unlocked(_now_ms())
            self._codes[auth_code.code] = auth_code

    async def consume_code(self, code: str) -> McpAuthorizationCode | None:
        if not code:
            return None
        async with self._lock:
            return self._codes.pop(code, None)

    async def close(self) -> None:
        return None


def build_oauth_store(settings: Settings) -> OAuthStateStore:
    """Create Redis store when configured (required in production) or in-memory store in test/dev."""
    redis_url = settings.redis_url.strip()
    if settings.app_env == "production":
        if not redis_url:
            raise RuntimeError("REDIS_URL is required in production for OAuth/MCP state")
        scheme = urlsplit(redis_url).scheme.lower()
        if scheme not in {"redis", "rediss"}:
            raise RuntimeError("REDIS_URL must use redis:// or rediss:// scheme in production")
        return RedisOAuthStateStore(redis_url)
    if redis_url:
        return RedisOAuthStateStore(redis_url)
    return InMemoryOAuthStateStore(app_env=settings.app_env)
