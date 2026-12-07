from __future__ import annotations

import base64
import json

import jwt
import pytest

from app.core.security import DUMMY_PASSWORD_HASH, hash_password, sign_jwt, verify_jwt, verify_password

# Generated once with Node src/routes/auth.ts (hashPassword & signJwt)
NODE_FIXTURE_SECRET = "steadyai-cross-compat-test-secret-0123456789"
NODE_FIXTURE_PASSWORD = "SteadyPass123!"
NODE_FIXTURE_HASH = (
    "e2eb4749cbb0f5232d258f22a69fc781:"
    "393f6c29126edd2bf5f4708935577193dd5c6859634ea48b7737b391e0faba86"
    "a296c6ffe5c0c0c041a867128c4b3e3d7c3acb2091e8c24f4bda3564cbcd9140"
)
# Generated once with Python hash_password("SteadyPass123!") and verified with Node crypto.scryptSync
PY_NODE_VERIFIED_HASH = (
    "1cc7d7e14080ed46716f7414b57c0a36:"
    "d4a6c5e182489ff2e3ad7baf8b315cfff547a23d95d74bb6b7cf1aa4b9816f42"
    "cb8d84f80e07484af67763a2e12d578a934fe8a4fd0062b7f4d0381ef5ae27e1"
)
NODE_FIXTURE_JWT = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
    "eyJzdWIiOiIxMTExMTExMS0xMTExLTQxMTEtODExMS0xMTExMTExMTExMTEiLCJlbWFpbCI6ImZpeHR1cmVAc3RlYWR5YWkudGVzdCIs"
    "InJvbGUiOiJDT0FDSCIsIndvcmtzcGFjZUlkIjoid3MtZml4dHVyZS0xIiwiaWF0IjoxNzY1MDAwMDAwLCJleHAiOjQxMDI0NDQ4MDB9."
    "sZZZGEUHKnCeZOJL_PG0oeonbKV-9kDApJuWrEF-quc"
)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def test_python_verifies_node_scrypt_hash_and_roundtrip() -> None:
    assert verify_password(NODE_FIXTURE_PASSWORD, NODE_FIXTURE_HASH) is True
    assert verify_password(NODE_FIXTURE_PASSWORD, PY_NODE_VERIFIED_HASH) is True
    assert verify_password("WrongPass!", NODE_FIXTURE_HASH) is False
    assert verify_password(NODE_FIXTURE_PASSWORD, DUMMY_PASSWORD_HASH) is False
    assert verify_password(NODE_FIXTURE_PASSWORD, "malformed") is False
    assert verify_password(NODE_FIXTURE_PASSWORD, "abcd:nothex") is False

    py_hash = hash_password("AnotherStrongPass!9")
    salt, _, key_hex = py_hash.partition(":")
    assert len(salt) == 32
    assert len(key_hex) == 128
    assert verify_password("AnotherStrongPass!9", py_hash) is True
    assert verify_password("wrong", py_hash) is False

    utf8_hash = hash_password("Pässwörd!9")
    assert verify_password("Pässwörd!9", utf8_hash) is True


def test_python_verifies_node_jwt_fixture() -> None:
    claims = verify_jwt(NODE_FIXTURE_JWT, secret=NODE_FIXTURE_SECRET)
    assert claims.sub == "11111111-1111-4111-8111-111111111111"
    assert claims.email == "fixture@steadyai.test"
    assert claims.role == "COACH"
    assert claims.workspace_id == "ws-fixture-1"
    assert claims.iat == 1765000000
    assert claims.exp == 4102444800


def test_jwt_sign_and_negative_cases() -> None:
    import hashlib
    import hmac

    token = sign_jwt(
        "user-123",
        email="user@steadyai.test",
        role="MEMBER",
        workspace_id="ws-123",
        secret=NODE_FIXTURE_SECRET,
    )
    # Exact byte-level Node verifyAppJwt HMAC-SHA256 cross-check
    header_b64, body_b64, sig_b64 = token.split(".")
    expected_sig = _b64url(
        hmac.new(NODE_FIXTURE_SECRET.encode(), f"{header_b64}.{body_b64}".encode(), hashlib.sha256).digest()
    )
    assert hmac.compare_digest(sig_b64, expected_sig)

    claims = verify_jwt(token, secret=NODE_FIXTURE_SECRET)
    assert claims.sub == "user-123"
    assert claims.email == "user@steadyai.test"
    assert claims.role == "MEMBER"
    assert claims.workspace_id == "ws-123"
    assert claims.iat is not None and claims.exp is not None
    assert claims.exp - claims.iat == 30 * 24 * 60 * 60

    with pytest.raises(jwt.InvalidSignatureError):
        verify_jwt(token, secret="wrong-secret-0123456789012345678901")

    expired = sign_jwt("user-123", secret=NODE_FIXTURE_SECRET, expires_in_seconds=-10)
    with pytest.raises(jwt.ExpiredSignatureError):
        verify_jwt(expired, secret=NODE_FIXTURE_SECRET)

    alg_none_header = _b64url(json.dumps({"alg": "none", "typ": "JWT"}).encode("utf-8"))
    alg_none_body = _b64url(json.dumps({"sub": "user-123", "exp": 4102444800}).encode("utf-8"))
    alg_none_token = f"{alg_none_header}.{alg_none_body}."
    with pytest.raises(jwt.InvalidAlgorithmError):
        verify_jwt(alg_none_token, secret=NODE_FIXTURE_SECRET)

    hs384_token = jwt.encode({"sub": "user-123"}, NODE_FIXTURE_SECRET, algorithm="HS384")
    with pytest.raises(jwt.InvalidAlgorithmError):
        verify_jwt(hs384_token, secret=NODE_FIXTURE_SECRET)

    missing_sub = jwt.encode({"email": "x@y.test"}, NODE_FIXTURE_SECRET, algorithm="HS256")
    with pytest.raises(jwt.MissingRequiredClaimError):
        verify_jwt(missing_sub, secret=NODE_FIXTURE_SECRET)

    with pytest.raises(ValueError, match="JWT signing secret"):
        sign_jwt("user-123", secret="")

    with pytest.raises(ValueError, match="JWT signing secret"):
        verify_jwt(token, secret="")
