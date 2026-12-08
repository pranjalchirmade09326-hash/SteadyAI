from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from typing import Any

import jwt
from jwt import PyJWTError

from app.core.config import get_settings

JWT_EXPIRY_SECONDS = 30 * 24 * 60 * 60
_SCRYPT_MAXMEM = 32 * 1024 * 1024
DUMMY_PASSWORD_HASH = f"{'0' * 32}:{'0' * 128}"


@dataclass(frozen=True, slots=True)
class JwtClaims:
    """Decoded claims from a SteadyAI HS256 JWT."""

    sub: str
    email: str | None = None
    role: str | None = None
    workspace_id: str | None = None
    iat: int | None = None
    exp: int | None = None


def hash_password(password: str) -> str:
    """Hash a password using scrypt compatible with Node's crypto.scryptSync."""
    salt = secrets.token_hex(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt.encode("utf-8"),
        n=16384,
        r=8,
        p=1,
        dklen=64,
        maxmem=_SCRYPT_MAXMEM,
    )
    return f"{salt}:{derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored 'salt:hexkey' scrypt hash."""
    salt, sep, key_hex = stored_hash.partition(":")
    if not sep or not salt or not key_hex:
        return False

    try:
        expected = bytes.fromhex(key_hex)
    except ValueError:
        return False

    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt.encode("utf-8"),
        n=16384,
        r=8,
        p=1,
        dklen=64,
        maxmem=_SCRYPT_MAXMEM,
    )
    if len(derived) != len(expected):
        return False
    return hmac.compare_digest(derived, expected)


def sign_jwt(
    sub: str,
    *,
    email: str | None = None,
    role: str | None = None,
    workspace_id: str | None = None,
    secret: str | None = None,
    expires_in_seconds: int = JWT_EXPIRY_SECONDS,
    issued_at: int | None = None,
) -> str:
    """Sign a SteadyAI HS256 JWT matching Node claims."""
    now = int(time.time()) if issued_at is None else issued_at
    payload: dict[str, Any] = {
        "sub": sub,
        "iat": now,
        "exp": now + expires_in_seconds,
    }
    if email is not None:
        payload["email"] = email
    if role is not None:
        payload["role"] = role
    if workspace_id is not None:
        payload["workspaceId"] = workspace_id

    signing_secret = secret if secret is not None else get_settings().jwt_secret
    if not signing_secret:
        raise ValueError("JWT signing secret is not configured")
    return jwt.encode(payload, signing_secret, algorithm="HS256")


def verify_jwt(token: str, *, secret: str | None = None) -> JwtClaims:
    """Verify an HS256 JWT and return structured claims. Rejects alg=none and expired tokens."""
    header = jwt.get_unverified_header(token)
    if header.get("alg") != "HS256":
        raise jwt.InvalidAlgorithmError("Unsupported JWT algorithm")

    signing_secret = secret if secret is not None else get_settings().jwt_secret
    if not signing_secret:
        raise ValueError("JWT signing secret is not configured")
    decoded = jwt.decode(
        token,
        signing_secret,
        algorithms=["HS256"],
        options={"require": ["sub"]},
    )
    if not isinstance(decoded, dict):
        raise PyJWTError("Invalid JWT payload")

    sub = decoded.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise jwt.InvalidTokenError("JWT missing sub claim")

    email = decoded.get("email")
    role = decoded.get("role")
    workspace_id = decoded.get("workspaceId")
    iat = decoded.get("iat")
    exp = decoded.get("exp")

    return JwtClaims(
        sub=sub,
        email=email if isinstance(email, str) else None,
        role=role if isinstance(role, str) else None,
        workspace_id=workspace_id if isinstance(workspace_id, str) else None,
        iat=iat if isinstance(iat, int) else None,
        exp=exp if isinstance(exp, int) else None,
    )
