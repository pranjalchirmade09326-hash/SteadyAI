"""Differential black-box verifier comparing hardened Node/Fastify against FastAPI.

Starts the hardened Node server (against ``VERIFY_DATABASE_URL``) and the
Python/FastAPI server (against ``TEST_DATABASE_URL``) with identical seed data,
blank third-party API keys, and a shared throwaway JWT secret, then sends an
identical suite of valid, malformed, boundary, and auth/RBAC probe requests to
both servers across every ported route.

Usage (from ``backend_py/``):
    uv run python -m tools.diff_servers
    uv run python -m tools.diff_servers --route /api/workouts --include-error-text
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import copy
import datetime as dt
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any, Literal, cast

import httpx
from fastapi.routing import APIRoute
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.config import Settings, clean_database_url
from app.core.security import sign_jwt
from app.main import create_app
from tests import seed_loader
from tests.golden import test_contract

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_PY_DIR = Path(__file__).resolve().parents[1]
SEED_PASSWORD = "SteadyPass123!"
THROWAWAY_JWT_SECRET = test_contract.CONTRACT_JWT_SECRET
CONTRACT_FERNET_KEY = test_contract.CONTRACT_FERNET_KEY

SEED_CHALLENGE_ID = "50000000-0000-4000-8000-000000000001"
SEED_POST_ID = "80000000-0000-4000-8000-000000000001"
SEED_ENTRY_ID = "61000000-0000-4000-8000-000000000001"
SEED_PRODUCT_ID = "90000000-0000-4000-8000-000000000001"
SEED_PRODUCT_2_ID = "90000000-0000-4000-8000-000000000002"
SEED_INACTIVE_PRODUCT_ID = "90000000-0000-4000-8000-000000000003"
SEED_FEEDBACK_REQ_ID = "92000000-0000-4000-8000-000000000002"
OTHER_MEMBER_ID = test_contract.SEED_USERS["member_2"]["sub"]
PRIMARY_MEMBER_ID = test_contract.SEED_USERS["member_1"]["sub"]
P7_USER_ID = test_contract.SEED_USERS["p7_1"]["sub"]
P7_OPTOUT_USER_ID = test_contract.SEED_USERS["p7_optout"]["sub"]
RANDOM_UUID = "99999999-0000-4000-8000-000000000099"

_ROLE_TO_SEED_KEY: dict[str, str] = {
    "admin": "admin_1",
    "coach": "coach_1",
    "coach2": "coach_2",
    "member": "member_1",
    "member2": "member_2",
    "member3": "member_3",
    "member4": "member_4",
    "deactivated": "deactivated_1",
    "deleted": "deleted_1",
    "c2a_pw": "c2a_pw_1",
    "c2a_nopw": "c2a_nopw_1",
    "c2a_del": "c2a_del_1",
    "c2a_ci": "c2a_ci_1",
    "c2b": "c2b_1",
    "p6b": "p6b_1",
    "p7_1": "p7_1",
    "p7_optout": "p7_optout",
}

PYTHON_ONLY_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("POST", "/api/admin/users/{user_id}/role"),
        ("POST", "/api/admin/coach-assignments"),
        ("DELETE", "/api/admin/coach-assignments"),
        ("DELETE", "/api/community/posts/{post_id}/reactions"),
    }
)

# Rate-limited routes on FastAPI (10/min auth, 20/min LLM, 5/min password change).
RATE_LIMITED_PATHS: dict[str, int] = {
    "/api/auth/register": 8,
    "/api/auth/login": 8,
    "/api/agents/respond": 8,
    "/api/educator": 8,
    "/api/assistant/message": 8,
    "/api/user/password": 4,
}

FieldKind = Literal["str", "num", "bool", "list", "dict", "rpe"]
RoleKind = Literal[
    "public",
    "optional",
    "member",
    "member2",
    "member4",
    "coach",
    "coach2",
    "admin",
    "deactivated",
    "deleted",
    "c2a_pw",
    "c2a_nopw",
    "c2a_del",
    "c2a_ci",
    "c2b",
    "p6b",
    "p7_1",
    "p7_optout",
]
DiffKind = Literal["STATUS_DIFF", "SHAPE_KEY_DIFF", "SHAPE_TYPE_DIFF", "VALUE_DIFF", "ERROR_TEXT_DIFF"]

_ISO_OR_UUID_DYNAMIC_VALUES = frozenset({"token", "id", "createdAt", "updatedAt", "generatedAt"})


@dataclass(frozen=True, slots=True)
class ProbeCase:
    """Single HTTP probe sent identically to both Node and FastAPI."""

    name: str
    method: str
    path: str
    role: RoleKind | None = None
    body: Any = None
    omit_body: bool = False
    raw_content: bytes | None = None
    content_type: str | None = None
    files: dict[str, tuple[str, bytes, str]] | None = None
    query: dict[str, str] | None = None
    mutating: bool = False
    empty_products: bool = False
    date_sensitive_fields: frozenset[str] = frozenset()
    auth_header: str | None = None


@dataclass(frozen=True, slots=True)
class RouteProbeSpec:
    """Declarative specification generating full adversarial probes for a route."""

    method: str
    path_template: str
    valid_path: str
    route_key: str
    default_role: RoleKind | None
    mutating: bool = False
    valid_body: dict[str, Any] | None = None
    required_fields: tuple[str, ...] = ()
    field_types: dict[str, FieldKind] = field(default_factory=dict)
    valid_query: dict[str, str] | None = None
    omit_body_supported: bool = False
    test_unauth: bool = True
    wrong_roles: tuple[RoleKind, ...] = ()
    test_other_user_id: bool = False
    date_sensitive_fields: frozenset[str] = frozenset()
    extra_probes: tuple[ProbeCase, ...] = ()


@dataclass(frozen=True, slots=True)
class DiffRecord:
    """Single recorded discrepancy between Node and Python for one probe."""

    route: str
    probe: str
    kind: DiffKind
    node_status: int
    py_status: int
    detail: str
    documented: bool
    citation: str


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return int(sock.getsockname()[1])


def _require_db_url(env_name: str, expected_token: str) -> str:
    raw = os.environ.get(env_name, "").strip()
    if not raw:
        raise RuntimeError(f"{env_name} must be set")
    parsed = urllib.parse.urlsplit(raw)
    if expected_token not in parsed.path.lower():
        raise RuntimeError(f"Refusing to touch {env_name}: DB name must contain {expected_token!r}")
    return raw


def _mint_token(seed_key: str) -> str:
    u = test_contract.SEED_USERS[seed_key]
    return sign_jwt(
        u["sub"],
        email=u["email"],
        role=u["role"],
        workspace_id=u["workspace_id"],
        secret=THROWAWAY_JWT_SECRET,
    )


def _shared_base_env() -> dict[str, str]:
    return {
        "PATH": os.environ.get("PATH", ""),
        "SystemRoot": os.environ.get("SystemRoot", "C:\\Windows"),
        "APPDATA": os.environ.get("APPDATA", ""),
        "LOCALAPPDATA": os.environ.get("LOCALAPPDATA", ""),
        "USERPROFILE": os.environ.get("USERPROFILE", ""),
        "HOMEDRIVE": os.environ.get("HOMEDRIVE", ""),
        "HOMEPATH": os.environ.get("HOMEPATH", ""),
        "HOME": os.environ.get("HOME", ""),
        "TEMP": os.environ.get("TEMP", ""),
        "TMP": os.environ.get("TMP", ""),
        "HOST": "127.0.0.1",
        "JWT_SECRET": THROWAWAY_JWT_SECRET,
        "ALLOW_DEV_AUTH": "false",
        "ALLOW_ANON_ONBOARDING": "false",
        "CORS_ORIGINS": "http://localhost:3001",
        "GOOGLE_CLIENT_ID": "",
        "GOOGLE_CLIENT_SECRET": "",
        "SUPABASE_URL": "",
        "SUPABASE_PUBLISHABLE_KEY": "",
        "SUPABASE_SERVICE_ROLE_KEY": "",
        "OPENAI_API_KEY": "",
        "GEMINI_API_KEY": "",
        "GROQ_API_KEY": "",
        "APPS_MCP_API_KEY": "",
        "PUBLIC_BASE_URL": "https://api.steadyai.test",
        "OPENAI_APPS_CHALLENGE_TOKEN": "",
        "PAYMENTS_ENABLED": "false",
        "IMAGE_URL_ALLOWED_HOSTS": "",
        "REDIS_URL": "",
    }


@contextlib.contextmanager
def _managed_node_server(verify_url: str, port: int) -> Iterator[tuple[subprocess.Popen[str], IO[str]]]:
    env = _shared_base_env()
    env.update(
        {
            "NODE_ENV": "test",
            "PORT": str(port),
            "DATABASE_URL": verify_url,
            "DIRECT_URL": verify_url,
        }
    )
    tsx_cmd = REPO_ROOT / "node_modules" / ".bin" / ("tsx.cmd" if os.name == "nt" else "tsx")
    if not tsx_cmd.exists():
        raise RuntimeError(f"tsx executable not found at {tsx_cmd}")
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as log_file:
        proc = subprocess.Popen(
            [str(tsx_cmd), "src/server.ts"],
            cwd=str(REPO_ROOT),
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            yield proc, log_file
        finally:
            _stop_server(proc)


@contextlib.contextmanager
def _managed_python_server(test_url: str, port: int) -> Iterator[tuple[subprocess.Popen[str], IO[str]]]:
    env = _shared_base_env()
    env.update(
        {
            "APP_ENV": "test",
            "PORT": str(port),
            "DATABASE_URL": test_url,
            "DIRECT_URL": test_url,
            "API_KEY_ENCRYPTION_KEY": CONTRACT_FERNET_KEY,
            "PYTHONPATH": str(BACKEND_PY_DIR),
        }
    )
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as log_file:
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "error",
            ],
            cwd=str(REPO_ROOT),
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            yield proc, log_file
        finally:
            _stop_server(proc)


async def _wait_for_server(
    client: httpx.AsyncClient,
    base_url: str,
    proc: subprocess.Popen[str],
    log_file: IO[str],
    name: str,
) -> None:
    deadline = time.monotonic() + 120.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            log_file.seek(0)
            output = log_file.read()
            raise RuntimeError(f"{name} server exited early with code {proc.returncode}:\n{output[-1500:]}")
        try:
            resp = await client.get(f"{base_url}/api/health", timeout=1.0)
            if resp.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        await asyncio.sleep(0.2)
    log_file.seek(0)
    output = log_file.read()
    raise RuntimeError(f"Timed out waiting for {name} server at {base_url}:\n{output[-1500:]}")


def _stop_server(proc: subprocess.Popen[str] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        pass


def _json_type_name(val: Any) -> str:
    if val is None:
        return "null"
    if isinstance(val, bool):
        return "bool"
    if isinstance(val, (int, float)):
        return "number"
    if isinstance(val, str):
        return "string"
    if isinstance(val, list):
        return "array"
    if isinstance(val, dict):
        return "object"
    return type(val).__name__


def _collect_shape_diffs(expected: Any, actual: Any, *, path: str = "") -> list[tuple[DiffKind, str, str]]:
    """Compare JSON keys and JSON types recursively; returns (kind, path, detail)."""
    diffs: list[tuple[DiffKind, str, str]] = []
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key in sorted(set(expected.keys()) | set(actual.keys())):
            sub = f"{path}.{key}" if path else key
            if key not in expected:
                diffs.append(("SHAPE_KEY_DIFF", sub, f"extra key in Python ({_json_type_name(actual[key])})"))
            elif key not in actual:
                diffs.append(("SHAPE_KEY_DIFF", sub, f"missing key in Python (Node has {_json_type_name(expected[key])})"))
            else:
                diffs.extend(_collect_shape_diffs(expected[key], actual[key], path=sub))
        return diffs

    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) == 0 or len(actual) == 0:
            if len(expected) != len(actual):
                diffs.append(("SHAPE_TYPE_DIFF", path or "$", f"array length node={len(expected)} vs py={len(actual)}"))
            return diffs
        for idx, (e_item, a_item) in enumerate(zip(expected, actual, strict=False)):
            diffs.extend(_collect_shape_diffs(e_item, a_item, path=f"{path}[{idx}]"))
        if len(expected) != len(actual):
            diffs.append(("SHAPE_TYPE_DIFF", path or "$", f"array length node={len(expected)} vs py={len(actual)}"))
        return diffs

    e_type = _json_type_name(expected)
    a_type = _json_type_name(actual)
    if e_type != a_type:
        diffs.append(("SHAPE_TYPE_DIFF", path or "$", f"type node={e_type} ({expected!r}) vs py={a_type} ({actual!r})"))
    return diffs


def _build_field_mutations(spec: RouteProbeSpec) -> list[ProbeCase]:
    cases: list[ProbeCase] = []
    if spec.valid_body is None:
        return cases

    for req_field in spec.required_fields:
        mutated = copy.deepcopy(spec.valid_body)
        mutated.pop(req_field, None)
        cases.append(
            ProbeCase(
                name=f"missing:{req_field}",
                method=spec.method,
                path=spec.valid_path,
                role=spec.default_role,
                body=mutated,
                mutating=spec.mutating,
            )
        )

    for fld, fkind in spec.field_types.items():
        if fkind == "str":
            mutations: list[tuple[str, Any]] = [
                ("number_for_str", 12345),
                ("null", None),
                ("array", ["bad"]),
                ("object", {"bad": 1}),
                ("empty_str", ""),
                ("str_10k", "a" * 10000),
            ]
        elif fkind == "num":
            mutations = [
                ("str_for_num", "not-a-number"),
                ("null", None),
                ("array", [1]),
                ("object", {"n": 1}),
            ]
        elif fkind == "bool":
            mutations = [
                ("str_for_bool", "true"),
                ("num_for_bool", 1),
                ("null", None),
                ("array", []),
                ("object", {}),
            ]
        elif fkind == "list":
            mutations = [
                ("str_for_list", "not-a-list"),
                ("num_for_list", 123),
                ("null", None),
                ("object", {"a": 1}),
            ]
        elif fkind == "dict":
            mutations = [
                ("str_for_dict", "not-an-object"),
                ("num_for_dict", 123),
                ("null", None),
                ("array", [1]),
            ]
        else:  # rpeRating accepts number | string | null
            mutations = [
                ("null", None),
                ("array", [7]),
                ("object", {"rpe": 7}),
                ("empty_str", ""),
            ]

        for label, bad_val in mutations:
            mutated = copy.deepcopy(spec.valid_body)
            mutated[fld] = bad_val
            # Avoid duplicate user emails inside register valid email collision unless intentional
            if spec.path_template == "/api/auth/register" and fld != "email":
                mutated["email"] = f"diff_{fld}_{label}@example.test"
            if spec.path_template in {"/api/workouts", "/api/workouts/session-summary"} and "sessionId" in mutated:
                mutated["sessionId"] = f"diff-{fld}-{label}"
            cases.append(
                ProbeCase(
                    name=f"field:{fld}:{label}",
                    method=spec.method,
                    path=spec.valid_path,
                    role=spec.default_role,
                    body=mutated,
                    mutating=spec.mutating,
                )
            )
    return cases


def _expand_spec(spec: RouteProbeSpec) -> list[ProbeCase]:
    cases: list[ProbeCase] = []
    if spec.method != "GET" or spec.default_role != "optional":
        cases.append(
            ProbeCase(
                name="valid",
                method=spec.method,
                path=spec.valid_path,
                role=spec.default_role,
                body=copy.deepcopy(spec.valid_body),
                omit_body=(spec.valid_body is None),
                query=spec.valid_query,
                mutating=spec.mutating,
                date_sensitive_fields=spec.date_sensitive_fields,
            )
        )
    if spec.omit_body_supported:
        cases.append(
            ProbeCase(
                name="omit_body",
                method=spec.method,
                path=spec.valid_path,
                role=spec.default_role,
                omit_body=True,
                mutating=spec.mutating,
            )
        )
    if spec.valid_body is not None:
        extra_body = copy.deepcopy(spec.valid_body)
        extra_body["__unknownExtraField"] = "audit-unknown-field"
        if spec.path_template == "/api/auth/register":
            extra_body["email"] = "diff_extra@example.test"
        cases.append(
            ProbeCase(
                name="unknown_extra_field",
                method=spec.method,
                path=spec.valid_path,
                role=spec.default_role,
                body=extra_body,
                query=spec.valid_query,
                mutating=spec.mutating,
                date_sensitive_fields=spec.date_sensitive_fields,
            )
        )
        cases.extend(_build_field_mutations(spec))

    if spec.test_unauth and spec.default_role is not None:
        unauth_body = copy.deepcopy(spec.valid_body)
        if spec.path_template == "/api/auth/register" and isinstance(unauth_body, dict):
            unauth_body["email"] = "diff_unauth@example.test"
        cases.append(
            ProbeCase(
                name="unauthenticated",
                method=spec.method,
                path=spec.valid_path,
                role=None,
                body=unauth_body,
                omit_body=(spec.valid_body is None),
                query=spec.valid_query,
                mutating=spec.mutating,
            )
        )
    for bad_role in spec.wrong_roles:
        cases.append(
            ProbeCase(
                name=f"wrong_role:{bad_role}",
                method=spec.method,
                path=spec.valid_path,
                role=bad_role,
                body=copy.deepcopy(spec.valid_body),
                omit_body=(spec.valid_body is None),
                query=spec.valid_query,
                mutating=spec.mutating,
            )
        )
    if spec.test_other_user_id:
        spoof_body = copy.deepcopy(spec.valid_body) if spec.valid_body is not None else {}
        if isinstance(spoof_body, dict):
            spoof_body["userId"] = OTHER_MEMBER_ID
        cases.append(
            ProbeCase(
                name="other_user_id_in_body",
                method=spec.method,
                path=spec.valid_path,
                role=spec.default_role,
                body=spoof_body,
                mutating=spec.mutating,
            )
        )

    cases.extend(spec.extra_probes)
    return cases


def _route_specs(today_iso: str) -> list[RouteProbeSpec]:
    return [
        RouteProbeSpec("GET", "/", "/", "GET /", None, test_unauth=False),
        RouteProbeSpec(
            "GET",
            "/.well-known/openai-apps-challenge",
            "/.well-known/openai-apps-challenge",
            "GET /.well-known/openai-apps-challenge",
            None,
            test_unauth=False,
        ),
        RouteProbeSpec(
            "GET",
            "/media/exercises/{asset}",
            "/media/exercises/nonexistent.gif",
            "GET /media/exercises/{asset}",
            None,
            test_unauth=False,
        ),
        RouteProbeSpec(
            "POST",
            "/mcp",
            "/mcp",
            "POST /mcp",
            None,
            valid_body={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            required_fields=("jsonrpc", "method"),
            field_types={"method": "str", "jsonrpc": "str"},
            test_unauth=False,
            extra_probes=(
                ProbeCase(
                    "invalid_json",
                    "POST",
                    "/mcp",
                    raw_content=b"not-json",
                    content_type="application/json",
                ),
                ProbeCase(
                    "initialize",
                    "POST",
                    "/mcp",
                    body={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
                ),
                ProbeCase(
                    "tools_list",
                    "POST",
                    "/mcp",
                    body={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                ),
                ProbeCase(
                    "resources_list",
                    "POST",
                    "/mcp",
                    body={"jsonrpc": "2.0", "id": 3, "method": "resources/list"},
                ),
                ProbeCase(
                    "resources_read_agent",
                    "POST",
                    "/mcp",
                    body={
                        "jsonrpc": "2.0",
                        "id": 4,
                        "method": "resources/read",
                        "params": {"uri": "ui://widget/steadyai-agent-card.html"},
                    },
                ),
                ProbeCase(
                    "resources_read_missing",
                    "POST",
                    "/mcp",
                    body={"jsonrpc": "2.0", "id": 5, "method": "resources/read", "params": {"uri": "ui://missing"}},
                ),
                ProbeCase(
                    "octet_stream_init",
                    "POST",
                    "/mcp",
                    raw_content=b'{"jsonrpc":"2.0","id":6,"method":"initialize"}',
                    content_type="application/octet-stream",
                ),
                ProbeCase(
                    "tools_call_unauth",
                    "POST",
                    "/mcp",
                    body={
                        "jsonrpc": "2.0",
                        "id": 7,
                        "method": "tools/call",
                        "params": {"name": "steadyai.generate_checkin_draft", "arguments": {}},
                    },
                ),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/apps/mcp",
            "/apps/mcp",
            "POST /apps/mcp",
            None,
            valid_body={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            test_unauth=False,
        ),
        RouteProbeSpec(
            "POST",
            "/api/mcp",
            "/api/mcp",
            "POST /api/mcp",
            None,
            valid_body={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            test_unauth=False,
        ),
        RouteProbeSpec(
            "POST",
            "/api/apps/mcp",
            "/api/apps/mcp",
            "POST /api/apps/mcp",
            None,
            valid_body={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            test_unauth=False,
        ),
        # Phase 8 discovery, metadata & OAuth routes (root + /api alias per Q10)
        *[
            RouteProbeSpec("GET", f"{pfx}{p}", f"{pfx}{p}", f"GET {pfx}{p}", None, test_unauth=False)
            for pfx in ("", "/api")
            for p in (
                "/apps/manifest",
                "/mcp",
                "/.well-known/oauth-protected-resource",
                "/.well-known/oauth-protected-resource/mcp",
                "/.well-known/oauth-authorization-server",
                "/.well-known/oauth-authorization-server/mcp",
                "/.well-known/openid-configuration",
                "/mcp/.well-known/openid-configuration",
                "/oauth/authorize",
                "/oauth/login",
                "/oauth/callback",
            )
        ],
        *[
            RouteProbeSpec(
                "POST",
                f"{pfx}/oauth/login/password",
                f"{pfx}/oauth/login/password",
                f"POST {pfx}/oauth/login/password",
                None,
                valid_body={
                    "email": "a@b.test",
                    "password": "pw",
                    "return_to": "https://api.steadyai.test/oauth/authorize",
                },
                test_unauth=False,
            )
            for pfx in ("", "/api")
        ],
        *[
            RouteProbeSpec(
                "POST",
                f"{pfx}/oauth/token",
                f"{pfx}/oauth/token",
                f"POST {pfx}/oauth/token",
                None,
                valid_body={"grant_type": "authorization_code", "code": "x"},
                test_unauth=False,
                extra_probes=(
                    ProbeCase(
                        "form_encoded_503",
                        "POST",
                        f"{pfx}/oauth/token",
                        raw_content=b"grant_type=authorization_code&code=x",
                        content_type="application/x-www-form-urlencoded",
                    ),
                ),
            )
            for pfx in ("", "/api")
        ],
        RouteProbeSpec("GET", "/api/health", "/api/health", "GET /api/health", None, test_unauth=False),
        RouteProbeSpec(
            "GET",
            "/api/health/connect/record-types",
            "/api/health/connect/record-types",
            "GET /api/health/connect/record-types",
            None,
            test_unauth=False,
        ),
        RouteProbeSpec(
            "POST",
            "/api/health/connect/summary",
            "/api/health/connect/summary",
            "POST /api/health/connect/summary",
            "member",
            mutating=True,
            valid_body={
                "date": today_iso,
                "steps": 6500,
                "activityMinutes": 45,
                "sourceApp": "diff-health-probe",
                "deviceInstallId": "device-diff-1",
            },
            required_fields=("date", "steps", "activityMinutes"),
            field_types={
                "date": "str",
                "steps": "num",
                "activityMinutes": "num",
                "sourceApp": "str",
                "deviceInstallId": "str",
            },
            test_other_user_id=True,
        ),
        RouteProbeSpec(
            "GET",
            "/api/health/vitals-summary",
            "/api/health/vitals-summary",
            "GET /api/health/vitals-summary",
            "member",
            date_sensitive_fields=frozenset({"date"}),
            extra_probes=(
                ProbeCase("days_invalid", "GET", "/api/health/vitals-summary", "member", query={"days": "abc"}),
                ProbeCase("days_30", "GET", "/api/health/vitals-summary", "member", query={"days": "30"}),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/auth/register",
            "/api/auth/register",
            "POST /api/auth/register",
            None,
            mutating=True,
            valid_body={
                "email": "diff_new_user@example.test",
                "password": "StrongPassword123!",
                "name": "Diff User",
            },
            required_fields=("email", "password"),
            field_types={"email": "str", "password": "str", "name": "str", "role": "str"},
            test_unauth=False,
            extra_probes=(
                ProbeCase(
                    "duplicate_email",
                    "POST",
                    "/api/auth/register",
                    body={"email": "member1@seed.steadyai.test", "password": "StrongPassword123!"},
                    mutating=True,
                ),
                ProbeCase(
                    "role_escalation_attempt",
                    "POST",
                    "/api/auth/register",
                    body={
                        "email": "diff_escalate@example.test",
                        "password": "StrongPassword123!",
                        "name": "Esc",
                        "role": "ADMIN",
                    },
                    mutating=True,
                ),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/auth/login",
            "/api/auth/login",
            "POST /api/auth/login",
            None,
            valid_body={"email": "member1@seed.steadyai.test", "password": SEED_PASSWORD},
            required_fields=("email", "password"),
            field_types={"email": "str", "password": "str"},
            test_unauth=False,
            extra_probes=(
                ProbeCase(
                    "wrong_password",
                    "POST",
                    "/api/auth/login",
                    body={"email": "member1@seed.steadyai.test", "password": "WrongPassword999!"},
                ),
                ProbeCase(
                    "unknown_email",
                    "POST",
                    "/api/auth/login",
                    body={"email": "missing@example.test", "password": SEED_PASSWORD},
                ),
            ),
        ),
        RouteProbeSpec(
            "GET",
            "/api/auth/me",
            "/api/auth/me",
            "GET /api/auth/me",
            "member",
            extra_probes=(
                ProbeCase("deactivated_user_bearer", "GET", "/api/auth/me", "deactivated"),
                ProbeCase("deleted_user_bearer", "GET", "/api/auth/me", "deleted"),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/auth/google/callback",
            "/api/auth/google/callback",
            "POST /api/auth/google/callback",
            None,
            valid_body={"code": "dummy-code", "redirectUri": "http://localhost:3001/auth/callback"},
            required_fields=("code", "redirectUri"),
            field_types={"code": "str", "redirectUri": "str"},
            test_unauth=False,
        ),
        RouteProbeSpec("GET", "/api/platform/context", "/api/platform/context", "GET /api/platform/context", "member"),
        RouteProbeSpec(
            "POST",
            "/api/onboarding",
            "/api/onboarding",
            "POST /api/onboarding",
            "member4",
            mutating=True,
            valid_body={
                "primaryGoal": "Consistency",
                "experienceLevel": "beginner",
                "dietaryPreferences": ["high-protein"],
                "timeAvailability": "30 min",
            },
            required_fields=("primaryGoal", "experienceLevel", "dietaryPreferences", "timeAvailability"),
            field_types={
                "primaryGoal": "str",
                "experienceLevel": "str",
                "dietaryPreferences": "list",
                "timeAvailability": "str",
            },
            test_other_user_id=True,
        ),
        RouteProbeSpec("GET", "/api/user/api-keys", "/api/user/api-keys", "GET /api/user/api-keys", "member"),
        RouteProbeSpec(
            "POST",
            "/api/user/api-keys",
            "/api/user/api-keys",
            "POST /api/user/api-keys",
            "member",
            mutating=True,
            valid_body={"geminiApiKey": "AIzaDiffAuditKey9988"},
            field_types={"geminiApiKey": "str", "groqApiKey": "str"},
            omit_body_supported=True,
        ),
        RouteProbeSpec(
            "GET",
            "/api/user/settings",
            "/api/user/settings",
            "GET /api/user/settings",
            "member4",
            extra_probes=(
                ProbeCase("with_notif_row", "GET", "/api/user/settings", "c2a_del"),
                ProbeCase("deactivated_user_bearer", "GET", "/api/user/settings", "deactivated"),
            ),
        ),
        RouteProbeSpec(
            "PATCH",
            "/api/user/settings",
            "/api/user/settings",
            "PATCH /api/user/settings",
            "member4",
            mutating=True,
            valid_body={
                "displayName": "Updated Name",
                "age": 30,
                "avatarUrl": "https://cdn.example.com/a.png",
                "primaryGoal": "Consistency",
                "dietaryPreferences": ["high-protein"],
                "wellnessInterests": ["sleep", "sleep"],
                "shareHealthData": True,
                "personalizedRecommendations": False,
                "notifications": {"pushNotifications": True},
            },
            field_types={
                "displayName": "str",
                "email": "str",
                "age": "num",
                "avatarUrl": "str",
                "primaryGoal": "str",
                "shareHealthData": "bool",
                "personalizedRecommendations": "bool",
                "notifications": "dict",
            },
            test_other_user_id=True,
            extra_probes=(
                ProbeCase("empty_body", "PATCH", "/api/user/settings", "member4", body={}, mutating=True),
                ProbeCase("duplicate_email", "PATCH", "/api/user/settings", "member4", body={"email": "member1@seed.steadyai.test"}, mutating=True),
                ProbeCase("avatar_http", "PATCH", "/api/user/settings", "member4", body={"avatarUrl": "http://example.com/a.png"}, mutating=True),
                ProbeCase("avatar_js", "PATCH", "/api/user/settings", "member4", body={"avatarUrl": "javascript:alert(1)"}, mutating=True),
                ProbeCase("age_float", "PATCH", "/api/user/settings", "member4", body={"age": 25.5}, mutating=True),
                ProbeCase("notif_unknown_key", "PATCH", "/api/user/settings", "member4", body={"notifications": {"bogus": True}}, mutating=True),
                ProbeCase("notif_empty_list", "PATCH", "/api/user/settings", "member4", body={"notifications": []}, mutating=True),
                ProbeCase("notif_str_list", "PATCH", "/api/user/settings", "member4", body={"notifications": ["x"]}, mutating=True),
                ProbeCase("text_plain_not_json", "PATCH", "/api/user/settings", "member4", raw_content=b"not json", content_type="text/plain"),
                ProbeCase("text_plain_json_str", "PATCH", "/api/user/settings", "member4", raw_content=b"{}", content_type="text/plain"),
                ProbeCase("deactivated_user_bearer", "PATCH", "/api/user/settings", "deactivated", body={}),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/user/password",
            "/api/user/password",
            "POST /api/user/password",
            "c2a_pw",
            mutating=True,
            valid_body={"currentPassword": SEED_PASSWORD, "newPassword": "NewStrongPassword99!"},
            required_fields=("currentPassword", "newPassword"),
            field_types={"currentPassword": "str", "newPassword": "str"},
            extra_probes=(
                ProbeCase("oauth_no_hash", "POST", "/api/user/password", "c2a_nopw", body={"currentPassword": "x", "newPassword": "NewStrongPassword99!"}, mutating=True),
                ProbeCase("wrong_current", "POST", "/api/user/password", "c2a_pw", body={"currentPassword": "wrong", "newPassword": "NewStrongPassword99!"}, mutating=True),
                ProbeCase("reuse_same_password", "POST", "/api/user/password", "c2a_pw", body={"currentPassword": SEED_PASSWORD, "newPassword": SEED_PASSWORD}, mutating=True),
                ProbeCase("new_7_chars", "POST", "/api/user/password", "c2a_pw", body={"currentPassword": SEED_PASSWORD, "newPassword": "1234567"}, mutating=True),
                ProbeCase("new_129_chars", "POST", "/api/user/password", "c2a_pw", body={"currentPassword": SEED_PASSWORD, "newPassword": "x" * 129}, mutating=True),
                ProbeCase("text_plain_not_json", "POST", "/api/user/password", "c2a_pw", raw_content=b"not json", content_type="text/plain"),
                ProbeCase("text_plain_json_str", "POST", "/api/user/password", "c2a_pw", raw_content=b'{"currentPassword":"x","newPassword":"12345678"}', content_type="text/plain"),
                ProbeCase("deactivated_user_bearer", "POST", "/api/user/password", "deactivated", body={"currentPassword": "x", "newPassword": "NewStrongPassword99!"}),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/user/account/delete",
            "/api/user/account/delete",
            "POST /api/user/account/delete",
            "c2a_del",
            mutating=True,
            valid_body={"confirmation": "DELETE MY ACCOUNT"},
            required_fields=("confirmation",),
            field_types={"confirmation": "str"},
            extra_probes=(
                ProbeCase("lowercase_confirm", "POST", "/api/user/account/delete", "c2a_del", body={"confirmation": "delete my account"}, mutating=True),
                ProbeCase("text_plain_not_json", "POST", "/api/user/account/delete", "c2a_del", raw_content=b"not json", content_type="text/plain"),
                ProbeCase("text_plain_json_str", "POST", "/api/user/account/delete", "c2a_del", raw_content=b'{"confirmation":"DELETE MY ACCOUNT"}', content_type="text/plain"),
                ProbeCase("deactivated_user_bearer", "POST", "/api/user/account/delete", "deactivated", body={"confirmation": "DELETE MY ACCOUNT"}),
            ),
        ),
        RouteProbeSpec(
            "GET",
            "/api/admin/agentops/runs",
            "/api/admin/agentops/runs",
            "GET /api/admin/agentops/runs",
            "admin",
            wrong_roles=("coach", "member"),
        ),
        RouteProbeSpec(
            "GET",
            "/api/challenges",
            "/api/challenges",
            "GET /api/challenges",
            "optional",
            extra_probes=(
                ProbeCase("authed", "GET", "/api/challenges", "member"),
                ProbeCase("unauth", "GET", "/api/challenges", None),
                ProbeCase("deactivated_user_bearer", "GET", "/api/challenges", "deactivated"),
                ProbeCase("deleted_user_bearer", "GET", "/api/challenges", "deleted"),
            ),
        ),
        RouteProbeSpec(
            "GET",
            "/api/challenges/{challenge_id}",
            f"/api/challenges/{SEED_CHALLENGE_ID}",
            f"GET /api/challenges/{SEED_CHALLENGE_ID}",
            "optional",
            extra_probes=(
                ProbeCase("authed", "GET", f"/api/challenges/{SEED_CHALLENGE_ID}", "member"),
                ProbeCase("unauth", "GET", f"/api/challenges/{SEED_CHALLENGE_ID}", None),
                ProbeCase("not_found_uuid", "GET", f"/api/challenges/{RANDOM_UUID}", "member"),
                ProbeCase("malformed_id", "GET", "/api/challenges/not-a-uuid", "member"),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/challenges/{challenge_id}/join",
            f"/api/challenges/{SEED_CHALLENGE_ID}/join",
            f"POST /api/challenges/{SEED_CHALLENGE_ID}/join",
            "member4",
            mutating=True,
            extra_probes=(
                ProbeCase("already_joined", "POST", f"/api/challenges/{SEED_CHALLENGE_ID}/join", "member", mutating=True),
                ProbeCase("inactive_challenge", "POST", "/api/challenges/50000000-0000-4000-8000-000000000002/join", "member4", mutating=True),
                ProbeCase("not_found_uuid", "POST", f"/api/challenges/{RANDOM_UUID}/join", "member4", mutating=True),
                ProbeCase("malformed_id", "POST", "/api/challenges/not-a-uuid/join", "member4", mutating=True),
                ProbeCase("deactivated_user_bearer", "POST", f"/api/challenges/{SEED_CHALLENGE_ID}/join", "deactivated"),
            ),
        ),
        RouteProbeSpec(
            "DELETE",
            "/api/challenges/{challenge_id}/join",
            f"/api/challenges/{SEED_CHALLENGE_ID}/join",
            f"DELETE /api/challenges/{SEED_CHALLENGE_ID}/join",
            "member",
            mutating=True,
            extra_probes=(
                ProbeCase("not_joined_member4", "DELETE", f"/api/challenges/{SEED_CHALLENGE_ID}/join", "member4", mutating=True),
                ProbeCase("not_found_uuid", "DELETE", f"/api/challenges/{RANDOM_UUID}/join", "member", mutating=True),
                ProbeCase("malformed_id", "DELETE", "/api/challenges/not-a-uuid/join", "member", mutating=True),
                ProbeCase("deactivated_user_bearer", "DELETE", f"/api/challenges/{SEED_CHALLENGE_ID}/join", "deactivated"),
            ),
        ),
        RouteProbeSpec(
            "GET",
            "/api/check-ins",
            "/api/check-ins",
            "GET /api/check-ins",
            "c2a_ci",
            extra_probes=(
                ProbeCase("empty_member4", "GET", "/api/check-ins", "member4"),
                ProbeCase("from_gt_to", "GET", "/api/check-ins", "c2a_ci", query={"from": today_iso, "to": "2020-01-01"}),
                ProbeCase("impossible_date", "GET", "/api/check-ins", "c2a_ci", query={"from": "2026-02-30"}),
                ProbeCase("span_367_days", "GET", "/api/check-ins", "c2a_ci", query={"from": "2025-12-01", "to": "2026-12-19"}),
                ProbeCase("deactivated_user_bearer", "GET", "/api/check-ins", "deactivated"),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/check-ins",
            "/api/check-ins",
            "POST /api/check-ins",
            "c2a_ci",
            mutating=True,
            valid_body={
                "mood": "HAPPY",
                "waterIntakeMl": 2000,
                "physicalActivity": True,
                "healthyEating": True,
                "sleepQuality": False,
                "mindfulness": True,
                "consistency": "COMPLETED",
                "reflection": "Consistent day",
            },
            required_fields=("mood", "waterIntakeMl", "physicalActivity", "healthyEating", "sleepQuality", "mindfulness", "consistency"),
            field_types={
                "mood": "str",
                "waterIntakeMl": "num",
                "physicalActivity": "bool",
                "healthyEating": "bool",
                "sleepQuality": "bool",
                "mindfulness": "bool",
                "consistency": "str",
                "reflection": "str",
            },
            test_other_user_id=True,
            extra_probes=(
                ProbeCase(
                    "lowercase_mood",
                    "POST",
                    "/api/check-ins",
                    "c2a_ci",
                    body={
                        "mood": "happy",
                        "waterIntakeMl": 1000,
                        "physicalActivity": True,
                        "healthyEating": True,
                        "sleepQuality": True,
                        "mindfulness": True,
                        "consistency": "COMPLETED",
                    },
                    mutating=True,
                ),
                ProbeCase(
                    "water_float",
                    "POST",
                    "/api/check-ins",
                    "c2a_ci",
                    body={
                        "mood": "HAPPY",
                        "waterIntakeMl": 1.5,
                        "physicalActivity": True,
                        "healthyEating": True,
                        "sleepQuality": True,
                        "mindfulness": True,
                        "consistency": "COMPLETED",
                    },
                    mutating=True,
                ),
                ProbeCase(
                    "reflection_null",
                    "POST",
                    "/api/check-ins",
                    "c2a_ci",
                    body={
                        "mood": "HAPPY",
                        "waterIntakeMl": 1000,
                        "physicalActivity": True,
                        "healthyEating": True,
                        "sleepQuality": True,
                        "mindfulness": True,
                        "consistency": "COMPLETED",
                        "reflection": None,
                    },
                    mutating=True,
                ),
                ProbeCase("text_plain_not_json", "POST", "/api/check-ins", "c2a_ci", raw_content=b"not json", content_type="text/plain"),
                ProbeCase("text_plain_json_str", "POST", "/api/check-ins", "c2a_ci", raw_content=b"{}", content_type="text/plain"),
                ProbeCase("deactivated_user_bearer", "POST", "/api/check-ins", "deactivated", body={}),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/challenges/check-in",
            "/api/challenges/check-in",
            "POST /api/challenges/check-in",
            "member",
            mutating=True,
            valid_body={"status": "COMPLETED"},
            required_fields=("status",),
            field_types={"status": "str", "challengeId": "str"},
            wrong_roles=("member4",),
            test_other_user_id=True,
            extra_probes=(
                ProbeCase(
                    "invalid_status_enum",
                    "POST",
                    "/api/challenges/check-in",
                    "member",
                    body={"status": "INVALID_ENUM"},
                    mutating=True,
                ),
                ProbeCase(
                    "valid_with_challenge_id",
                    "POST",
                    "/api/challenges/check-in",
                    "member2",
                    body={"status": "COMPLETED", "challengeId": SEED_CHALLENGE_ID},
                    mutating=True,
                ),
                ProbeCase(
                    "unknown_challenge_id",
                    "POST",
                    "/api/challenges/check-in",
                    "member2",
                    body={"status": "COMPLETED", "challengeId": RANDOM_UUID},
                    mutating=True,
                ),
                ProbeCase(
                    "malformed_challenge_id",
                    "POST",
                    "/api/challenges/check-in",
                    "member",
                    body={"status": "COMPLETED", "challengeId": "not-a-uuid"},
                    mutating=True,
                ),
                ProbeCase(
                    "null_challenge_id",
                    "POST",
                    "/api/challenges/check-in",
                    "member",
                    body={"status": "COMPLETED", "challengeId": None},
                    mutating=True,
                ),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/challenges/enroll",
            "/api/challenges/enroll",
            "POST /api/challenges/enroll",
            "member4",
            mutating=True,
            valid_body={},
            omit_body_supported=True,
            test_other_user_id=True,
        ),
        RouteProbeSpec(
            "POST",
            "/api/challenges/weekly-reflection",
            "/api/challenges/weekly-reflection",
            "POST /api/challenges/weekly-reflection",
            "member",
            valid_body={
                "challengeId": SEED_CHALLENGE_ID,
                "weekLabel": "Week 1",
                "totalCheckIns": 7,
                "completedCount": 5,
                "partialCount": 1,
                "skippedCount": 1,
            },
            required_fields=("totalCheckIns", "completedCount", "partialCount", "skippedCount"),
            field_types={
                "challengeId": "str",
                "weekLabel": "str",
                "totalCheckIns": "num",
                "completedCount": "num",
                "partialCount": "num",
                "skippedCount": "num",
            },
        ),
        RouteProbeSpec(
            "GET",
            "/api/community/feed",
            "/api/community/feed",
            "GET /api/community/feed",
            "member",
            extra_probes=(
                ProbeCase("limit_invalid", "GET", "/api/community/feed", "member", query={"limit": "abc"}),
                ProbeCase("wrong_role_unenrolled", "GET", "/api/community/feed", "member4"),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/community/posts",
            "/api/community/posts",
            "POST /api/community/posts",
            "member",
            mutating=True,
            valid_body={"type": "WIN", "content": "Differential audit post"},
            required_fields=("type", "content"),
            field_types={"type": "str", "content": "str"},
            wrong_roles=("member4",),
            test_other_user_id=True,
            extra_probes=(
                ProbeCase(
                    "invalid_type",
                    "POST",
                    "/api/community/posts",
                    "member",
                    body={"type": "INVALID", "content": "x"},
                    mutating=True,
                ),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/community/posts/{post_id}/reactions",
            f"/api/community/posts/{SEED_POST_ID}/reactions",
            f"POST /api/community/posts/{SEED_POST_ID}/reactions",
            "member",
            mutating=True,
            valid_body={"type": "CELEBRATE"},
            required_fields=("type",),
            field_types={"type": "str"},
            wrong_roles=("member4",),
            test_other_user_id=True,
            extra_probes=(
                ProbeCase(
                    "not_found_uuid",
                    "POST",
                    f"/api/community/posts/{RANDOM_UUID}/reactions",
                    "member",
                    body={"type": "LIKE"},
                    mutating=True,
                ),
                ProbeCase(
                    "malformed_id",
                    "POST",
                    "/api/community/posts/not-a-uuid/reactions",
                    "member",
                    body={"type": "LIKE"},
                    mutating=True,
                ),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/community/daily-summary",
            "/api/community/daily-summary",
            "POST /api/community/daily-summary",
            "member",
            mutating=True,
            valid_body={"sinceHours": 24},
            omit_body_supported=True,
            field_types={"sinceHours": "num"},
            extra_probes=(
                ProbeCase(
                    "save_dir_ignored",
                    "POST",
                    "/api/community/daily-summary",
                    "member",
                    body={"sinceHours": 24, "save": True, "saveDir": "/etc"},
                    mutating=True,
                ),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/nutrition/ingest",
            "/api/nutrition/ingest",
            "POST /api/nutrition/ingest",
            "member",
            mutating=True,
            valid_body={"inputType": "TEXT", "rawText": "2 eggs and toast"},
            required_fields=("inputType",),
            field_types={"inputType": "str", "rawText": "str", "consumedAt": "str", "items": "list", "imageUrls": "list"},
            test_other_user_id=True,
            extra_probes=(
                ProbeCase(
                    "manual_items_valid",
                    "POST",
                    "/api/nutrition/ingest",
                    "member",
                    body={
                        "inputType": "TEXT",
                        "rawText": "Oatmeal",
                        "items": [{"name": "Oatmeal", "calories": 300, "proteinG": 10}],
                    },
                    mutating=True,
                ),
                ProbeCase(
                    "invalid_input_type",
                    "POST",
                    "/api/nutrition/ingest",
                    "member",
                    body={"inputType": "BAD", "rawText": "apple"},
                    mutating=True,
                ),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/nutrition/{entry_id}/images",
            f"/api/nutrition/{SEED_ENTRY_ID}/images",
            f"POST /api/nutrition/{SEED_ENTRY_ID}/images",
            "member",
            mutating=True,
            test_unauth=True,
            extra_probes=(
                ProbeCase(
                    "multipart_blank_supabase",
                    "POST",
                    f"/api/nutrition/{SEED_ENTRY_ID}/images",
                    "member",
                    files={"file": ("meal.png", b"\x89PNG\r\n\x1a\n", "image/png")},
                    mutating=True,
                ),
                ProbeCase(
                    "missing_file_json_body",
                    "POST",
                    f"/api/nutrition/{SEED_ENTRY_ID}/images",
                    "member",
                    body={"invalid": True},
                    mutating=True,
                ),
            ),
        ),
        RouteProbeSpec("GET", "/api/nutrition/today", "/api/nutrition/today", "GET /api/nutrition/today", "member"),
        RouteProbeSpec(
            "GET",
            "/api/nutrition/entries",
            "/api/nutrition/entries",
            "GET /api/nutrition/entries",
            "member",
            extra_probes=(
                ProbeCase("limit_invalid", "GET", "/api/nutrition/entries", "member", query={"limit": "abc"}),
            ),
        ),
        RouteProbeSpec("GET", "/api/nutrition/goals", "/api/nutrition/goals", "GET /api/nutrition/goals", "member"),
        RouteProbeSpec(
            "POST",
            "/api/nutrition/goals",
            "/api/nutrition/goals",
            "POST /api/nutrition/goals",
            "member",
            mutating=True,
            valid_body={
                "dailyCalorieTarget": 2200,
                "dailyProteinG": 170,
                "dailyCarbsG": 230,
                "dailyFatG": 75,
                "dailyFiberG": 35,
                "dailyWaterMl": 2600,
                "trackingMode": "macros",
            },
            field_types={
                "dailyCalorieTarget": "num",
                "dailyProteinG": "num",
                "dailyCarbsG": "num",
                "dailyFatG": "num",
                "dailyFiberG": "num",
                "dailyWaterMl": "num",
                "trackingMode": "str",
            },
            test_other_user_id=True,
        ),
        RouteProbeSpec("GET", "/api/workouts/preferences", "/api/workouts/preferences", "GET /api/workouts/preferences", "member"),
        RouteProbeSpec(
            "POST",
            "/api/workouts/preferences",
            "/api/workouts/preferences",
            "POST /api/workouts/preferences",
            "member",
            mutating=True,
            valid_body={
                "preferredDurationMinutes": 45,
                "preferredImpact": "LOW",
                "equipment": "GYM",
                "autoPostCheckIn": False,
            },
            field_types={
                "preferredDurationMinutes": "num",
                "preferredImpact": "str",
                "equipment": "str",
                "autoPostCheckIn": "bool",
            },
            test_other_user_id=True,
        ),
        RouteProbeSpec("GET", "/api/workouts/today", "/api/workouts/today", "GET /api/workouts/today", "member"),
        RouteProbeSpec(
            "GET",
            "/api/workouts/history",
            "/api/workouts/history",
            "GET /api/workouts/history",
            "member",
            extra_probes=(
                ProbeCase("days_invalid", "GET", "/api/workouts/history", "member", query={"days": "abc"}),
            ),
        ),
        RouteProbeSpec("GET", "/api/workouts/exercise-media", "/api/workouts/exercise-media", "GET /api/workouts/exercise-media", "member"),
        RouteProbeSpec(
            "POST",
            "/api/workouts",
            "/api/workouts",
            "POST /api/workouts",
            "member",
            mutating=True,
            valid_body={
                "sessionId": "diff-workout-1",
                "totalDurationMinutes": 30,
                "completedExercises": 5,
                "totalExercises": 5,
                "feedback": "JUST_RIGHT",
                "rpeRating": 7,
            },
            field_types={
                "sessionId": "str",
                "totalDurationMinutes": "num",
                "durationMinutes": "num",
                "completedExercises": "num",
                "totalExercises": "num",
                "feedback": "str",
                "rpeRating": "rpe",
                "sourceApp": "str",
                "deviceInstallId": "str",
                "workoutPlan": "dict",
                "exercises": "list",
                "notes": "str",
            },
            test_other_user_id=True,
            extra_probes=(
                ProbeCase(
                    "rpe_string_arbitrary_feedback",
                    "POST",
                    "/api/workouts",
                    "member",
                    body={
                        "sessionId": "diff-workout-str-rpe",
                        "totalDurationMinutes": 25,
                        "completedExercises": 3,
                        "totalExercises": 4,
                        "feedback": "CUSTOM_NOTE",
                        "rpeRating": "Too Easy",
                    },
                    mutating=True,
                ),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/workouts/session-summary",
            "/api/workouts/session-summary",
            "POST /api/workouts/session-summary",
            "member",
            mutating=True,
            valid_body={
                "sessionId": "diff-summary-1",
                "totalDurationMinutes": 25,
                "completedExercises": 4,
                "totalExercises": 4,
                "feedback": "TOO_EASY",
                "rpeRating": "Just Right",
            },
            field_types={
                "sessionId": "str",
                "totalDurationMinutes": "num",
                "durationMinutes": "num",
                "completedExercises": "num",
                "totalExercises": "num",
                "feedback": "str",
                "rpeRating": "rpe",
                "sourceApp": "str",
                "workoutPlan": "dict",
                "exercises": "list",
            },
            test_other_user_id=True,
            extra_probes=(
                ProbeCase(
                    "duration_minutes_fallback",
                    "POST",
                    "/api/workouts/session-summary",
                    "member",
                    body={
                        "sessionId": "diff-summary-fallback",
                        "durationMinutes": 25,
                        "completedExercises": 4,
                        "totalExercises": 4,
                        "feedback": "JUST_RIGHT",
                    },
                    mutating=True,
                ),
            ),
        ),
        RouteProbeSpec("GET", "/api/member/dashboard", "/api/member/dashboard", "GET /api/member/dashboard", "member"),
        RouteProbeSpec(
            "POST",
            "/api/member/water",
            "/api/member/water",
            "POST /api/member/water",
            "member",
            mutating=True,
            valid_body={"amountMl": 250},
            required_fields=("amountMl",),
            field_types={"amountMl": "num"},
            test_other_user_id=True,
            extra_probes=(
                ProbeCase("zero_amount", "POST", "/api/member/water", "member", body={"amountMl": 0}, mutating=True),
                ProbeCase("negative_amount", "POST", "/api/member/water", "member", body={"amountMl": -50}, mutating=True),
            ),
        ),
        RouteProbeSpec("GET", "/api/member/coach-feedback", "/api/member/coach-feedback", "GET /api/member/coach-feedback", "member"),
        RouteProbeSpec(
            "GET",
            "/api/reports/overview",
            "/api/reports/overview",
            "GET /api/reports/overview",
            "member",
            date_sensitive_fields=frozenset({"period", "trends"}),
            extra_probes=(
                ProbeCase("days_invalid", "GET", "/api/reports/overview", "member", query={"days": "abc"}, date_sensitive_fields=frozenset({"period", "trends"})),
            ),
        ),
        RouteProbeSpec(
            "GET",
            "/api/coach/roster",
            "/api/coach/roster",
            "GET /api/coach/roster",
            "coach",
            wrong_roles=("member",),
            extra_probes=(
                ProbeCase("deactivated_user_bearer", "GET", "/api/coach/roster", "deactivated"),
            ),
        ),
        RouteProbeSpec("GET", "/api/coach/review-queue", "/api/coach/review-queue", "GET /api/coach/review-queue", "coach", wrong_roles=("member",)),
        RouteProbeSpec("GET", "/api/coach/feedback-queue", "/api/coach/feedback-queue", "GET /api/coach/feedback-queue", "coach", wrong_roles=("member",)),
        RouteProbeSpec(
            "POST",
            "/api/coach/feedback",
            "/api/coach/feedback",
            "POST /api/coach/feedback",
            "coach",
            mutating=True,
            valid_body={
                "memberId": PRIMARY_MEMBER_ID,
                "feedbackText": "Solid consistency this week!",
                "calorieAdjustmentKcal": 100,
                "category": "Weekly Check-in",
            },
            field_types={
                "feedbackRequestId": "str",
                "memberId": "str",
                "reply": "str",
                "feedbackText": "str",
                "calorieAdjustmentKcal": "num",
            },
            wrong_roles=("member",),
            extra_probes=(
                ProbeCase(
                    "float_calorie_adjustment",
                    "POST",
                    "/api/coach/feedback",
                    "coach",
                    body={
                        "memberId": PRIMARY_MEMBER_ID,
                        "feedbackText": "Adjust targets slightly.",
                        "calorieAdjustmentKcal": 125.5,
                    },
                    mutating=True,
                ),
                ProbeCase(
                    "feedback_request_id_valid",
                    "POST",
                    "/api/coach/feedback",
                    "coach",
                    body={"feedbackRequestId": SEED_FEEDBACK_REQ_ID, "reply": "Add 20g protein today."},
                    mutating=True,
                ),
                ProbeCase(
                    "unassigned_coach",
                    "POST",
                    "/api/coach/feedback",
                    "coach2",
                    body={"memberId": PRIMARY_MEMBER_ID, "feedbackText": "Hi!"},
                    mutating=True,
                ),
                ProbeCase(
                    "missing_target_ids",
                    "POST",
                    "/api/coach/feedback",
                    "coach",
                    body={"feedbackText": "No target specified"},
                    mutating=True,
                ),
            ),
        ),
        RouteProbeSpec("GET", "/api/coach/metrics", "/api/coach/metrics", "GET /api/coach/metrics", "coach", wrong_roles=("member",)),
        RouteProbeSpec(
            "GET",
            "/api/coach/members/{id}/reports",
            f"/api/coach/members/{PRIMARY_MEMBER_ID}/reports",
            f"GET /api/coach/members/{PRIMARY_MEMBER_ID}/reports",
            "coach",
            wrong_roles=("member", "coach2"),
            extra_probes=(
                ProbeCase("admin_access", "GET", f"/api/coach/members/{PRIMARY_MEMBER_ID}/reports", "admin"),
                ProbeCase("not_found_uuid", "GET", f"/api/coach/members/{RANDOM_UUID}/reports", "admin"),
                ProbeCase("malformed_id", "GET", "/api/coach/members/not-a-uuid/reports", "admin"),
            ),
        ),
        RouteProbeSpec(
            "GET",
            "/api/store/products",
            "/api/store/products",
            "GET /api/store/products",
            None,
            test_unauth=False,
            extra_probes=(
                ProbeCase(
                    "empty_catalog",
                    "GET",
                    "/api/store/products",
                    None,
                    mutating=True,
                    empty_products=True,
                ),
            ),
        ),
        RouteProbeSpec(
            "GET",
            "/api/store/products/{product_id}",
            f"/api/store/products/{SEED_PRODUCT_ID}",
            f"GET /api/store/products/{SEED_PRODUCT_ID}",
            None,
            test_unauth=False,
            extra_probes=(
                ProbeCase("p2_detail", "GET", f"/api/store/products/{SEED_PRODUCT_2_ID}", None),
                ProbeCase("inactive_404", "GET", f"/api/store/products/{SEED_INACTIVE_PRODUCT_ID}", None),
                ProbeCase("missing_uuid_404", "GET", f"/api/store/products/{RANDOM_UUID}", None),
                ProbeCase("malformed_id", "GET", "/api/store/products/not-a-uuid", None),
            ),
        ),
        RouteProbeSpec(
            "GET",
            "/api/store/cart",
            "/api/store/cart",
            "GET /api/store/cart",
            "c2b",
            extra_probes=(
                ProbeCase("empty_member4", "GET", "/api/store/cart", "member4"),
                ProbeCase("deactivated_user_bearer", "GET", "/api/store/cart", "deactivated"),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/store/cart",
            "/api/store/cart",
            "POST /api/store/cart",
            "member4",
            mutating=True,
            valid_body={"productId": SEED_PRODUCT_ID, "quantity": 1},
            required_fields=("productId",),
            field_types={"productId": "str", "quantity": "num"},
            test_other_user_id=True,
            extra_probes=(
                ProbeCase("default_qty", "POST", "/api/store/cart", "member4", body={"productId": SEED_PRODUCT_ID}, mutating=True),
                ProbeCase("null_qty", "POST", "/api/store/cart", "member4", body={"productId": SEED_PRODUCT_ID, "quantity": None}, mutating=True),
                ProbeCase("qty_20", "POST", "/api/store/cart", "member4", body={"productId": SEED_PRODUCT_2_ID, "quantity": 20}, mutating=True),
                ProbeCase("qty_0", "POST", "/api/store/cart", "member4", body={"productId": SEED_PRODUCT_ID, "quantity": 0}, mutating=True),
                ProbeCase("qty_21", "POST", "/api/store/cart", "member4", body={"productId": SEED_PRODUCT_ID, "quantity": 21}, mutating=True),
                ProbeCase("qty_neg", "POST", "/api/store/cart", "member4", body={"productId": SEED_PRODUCT_ID, "quantity": -1}, mutating=True),
                ProbeCase("qty_float", "POST", "/api/store/cart", "member4", body={"productId": SEED_PRODUCT_ID, "quantity": 1.5}, mutating=True),
                ProbeCase("cumulative_over_20", "POST", "/api/store/cart", "c2b", body={"productId": SEED_PRODUCT_ID, "quantity": 19}, mutating=True),
                ProbeCase("inactive_product", "POST", "/api/store/cart", "member4", body={"productId": SEED_INACTIVE_PRODUCT_ID, "quantity": 1}, mutating=True),
                ProbeCase("missing_product", "POST", "/api/store/cart", "member4", body={"productId": RANDOM_UUID, "quantity": 1}, mutating=True),
                ProbeCase("malformed_id", "POST", "/api/store/cart", "member4", body={"productId": "not-a-uuid", "quantity": 1}, mutating=True),
                ProbeCase("text_plain_not_json", "POST", "/api/store/cart", "member4", raw_content=b"not json", content_type="text/plain"),
                ProbeCase("text_plain_json_str", "POST", "/api/store/cart", "member4", raw_content=b"{}", content_type="text/plain"),
                ProbeCase("deactivated_user_bearer", "POST", "/api/store/cart", "deactivated", body={"productId": SEED_PRODUCT_ID}),
            ),
        ),
        RouteProbeSpec(
            "PATCH",
            "/api/store/cart/{product_id}",
            f"/api/store/cart/{SEED_PRODUCT_ID}",
            f"PATCH /api/store/cart/{SEED_PRODUCT_ID}",
            "c2b",
            mutating=True,
            valid_body={"quantity": 3},
            required_fields=("quantity",),
            field_types={"quantity": "num"},
            extra_probes=(
                ProbeCase("qty_1", "PATCH", f"/api/store/cart/{SEED_PRODUCT_ID}", "c2b", body={"quantity": 1}, mutating=True),
                ProbeCase("qty_20", "PATCH", f"/api/store/cart/{SEED_PRODUCT_ID}", "c2b", body={"quantity": 20}, mutating=True),
                ProbeCase("qty_0", "PATCH", f"/api/store/cart/{SEED_PRODUCT_ID}", "c2b", body={"quantity": 0}, mutating=True),
                ProbeCase("qty_21", "PATCH", f"/api/store/cart/{SEED_PRODUCT_ID}", "c2b", body={"quantity": 21}, mutating=True),
                ProbeCase("qty_neg", "PATCH", f"/api/store/cart/{SEED_PRODUCT_ID}", "c2b", body={"quantity": -1}, mutating=True),
                ProbeCase("qty_float", "PATCH", f"/api/store/cart/{SEED_PRODUCT_ID}", "c2b", body={"quantity": 1.5}, mutating=True),
                ProbeCase("not_in_cart_member4", "PATCH", f"/api/store/cart/{SEED_PRODUCT_ID}", "member4", body={"quantity": 2}, mutating=True),
                ProbeCase("malformed_id", "PATCH", "/api/store/cart/not-a-uuid", "c2b", body={"quantity": 2}, mutating=True),
                ProbeCase("text_plain_not_json", "PATCH", f"/api/store/cart/{SEED_PRODUCT_ID}", "c2b", raw_content=b"not json", content_type="text/plain"),
                ProbeCase("text_plain_json_str", "PATCH", f"/api/store/cart/{SEED_PRODUCT_ID}", "c2b", raw_content=b'{"quantity":2}', content_type="text/plain"),
                ProbeCase("deactivated_user_bearer", "PATCH", f"/api/store/cart/{SEED_PRODUCT_ID}", "deactivated", body={"quantity": 2}),
            ),
        ),
        RouteProbeSpec(
            "DELETE",
            "/api/store/cart/{product_id}",
            f"/api/store/cart/{SEED_PRODUCT_ID}",
            f"DELETE /api/store/cart/{SEED_PRODUCT_ID}",
            "c2b",
            mutating=True,
            extra_probes=(
                ProbeCase("not_in_cart_member4", "DELETE", f"/api/store/cart/{SEED_PRODUCT_ID}", "member4", mutating=True),
                ProbeCase("missing_uuid", "DELETE", f"/api/store/cart/{RANDOM_UUID}", "c2b", mutating=True),
                ProbeCase("malformed_id", "DELETE", "/api/store/cart/not-a-uuid", "c2b", mutating=True),
                ProbeCase("deactivated_user_bearer", "DELETE", f"/api/store/cart/{SEED_PRODUCT_ID}", "deactivated"),
            ),
        ),
        RouteProbeSpec(
            "GET",
            "/api/store/wishlist",
            "/api/store/wishlist",
            "GET /api/store/wishlist",
            "c2b",
            extra_probes=(
                ProbeCase("empty_member4", "GET", "/api/store/wishlist", "member4"),
                ProbeCase("deactivated_user_bearer", "GET", "/api/store/wishlist", "deactivated"),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/store/wishlist",
            "/api/store/wishlist",
            "POST /api/store/wishlist",
            "member4",
            mutating=True,
            valid_body={"productId": SEED_PRODUCT_ID},
            required_fields=("productId",),
            field_types={"productId": "str"},
            extra_probes=(
                ProbeCase("repeat_c2b", "POST", "/api/store/wishlist", "c2b", body={"productId": SEED_PRODUCT_ID}, mutating=True),
                ProbeCase("inactive_product", "POST", "/api/store/wishlist", "member4", body={"productId": SEED_INACTIVE_PRODUCT_ID}, mutating=True),
                ProbeCase("missing_product", "POST", "/api/store/wishlist", "member4", body={"productId": RANDOM_UUID}, mutating=True),
                ProbeCase("malformed_id", "POST", "/api/store/wishlist", "member4", body={"productId": "not-a-uuid"}, mutating=True),
                ProbeCase("text_plain_not_json", "POST", "/api/store/wishlist", "member4", raw_content=b"not json", content_type="text/plain"),
                ProbeCase("text_plain_json_str", "POST", "/api/store/wishlist", "member4", raw_content=f'{{"productId":"{SEED_PRODUCT_ID}"}}'.encode(), content_type="text/plain"),
                ProbeCase("deactivated_user_bearer", "POST", "/api/store/wishlist", "deactivated", body={"productId": SEED_PRODUCT_ID}),
            ),
        ),
        RouteProbeSpec(
            "DELETE",
            "/api/store/wishlist/{product_id}",
            f"/api/store/wishlist/{SEED_PRODUCT_ID}",
            f"DELETE /api/store/wishlist/{SEED_PRODUCT_ID}",
            "c2b",
            mutating=True,
            extra_probes=(
                ProbeCase("missing_uuid", "DELETE", f"/api/store/wishlist/{RANDOM_UUID}", "c2b", mutating=True),
                ProbeCase("malformed_id", "DELETE", "/api/store/wishlist/not-a-uuid", "c2b", mutating=True),
                ProbeCase("deactivated_user_bearer", "DELETE", f"/api/store/wishlist/{SEED_PRODUCT_ID}", "deactivated"),
            ),
        ),
        RouteProbeSpec(
            "GET",
            "/api/store/orders/my",
            "/api/store/orders/my",
            "GET /api/store/orders/my",
            "c2b",
            extra_probes=(
                ProbeCase("empty_member4", "GET", "/api/store/orders/my", "member4"),
                ProbeCase("single_member1", "GET", "/api/store/orders/my", "member"),
                ProbeCase("deactivated_user_bearer", "GET", "/api/store/orders/my", "deactivated"),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/store/checkout",
            "/api/store/checkout",
            "POST /api/store/checkout",
            "c2b",
            mutating=True,
            valid_body={
                "customerName": "Jane Doe",
                "customerEmail": "jane@example.com",
                "deliveryAddress": "100 Main St",
                "deliveryCity": "Austin",
                "deliveryPostalCode": "78701",
                "deliveryCountry": "US",
            },
            required_fields=(
                "customerName",
                "customerEmail",
                "deliveryAddress",
                "deliveryCity",
                "deliveryPostalCode",
                "deliveryCountry",
            ),
            field_types={
                "customerName": "str",
                "customerEmail": "str",
                "deliveryAddress": "str",
                "deliveryCity": "str",
                "deliveryPostalCode": "str",
                "deliveryCountry": "str",
            },
            date_sensitive_fields=frozenset({"purchasedAt"}),
            extra_probes=(
                ProbeCase(
                    "empty_cart_member4",
                    "POST",
                    "/api/store/checkout",
                    "member4",
                    body={
                        "customerName": "Jane Doe",
                        "customerEmail": "jane@example.com",
                        "deliveryAddress": "100 Main St",
                        "deliveryCity": "Austin",
                        "deliveryPostalCode": "78701",
                        "deliveryCountry": "US",
                    },
                    mutating=True,
                ),
                ProbeCase(
                    "whitespace_name",
                    "POST",
                    "/api/store/checkout",
                    "c2b",
                    body={
                        "customerName": "   ",
                        "customerEmail": "jane@example.com",
                        "deliveryAddress": "100 Main St",
                        "deliveryCity": "Austin",
                        "deliveryPostalCode": "78701",
                        "deliveryCountry": "US",
                    },
                    mutating=True,
                ),
                ProbeCase(
                    "field_161_chars",
                    "POST",
                    "/api/store/checkout",
                    "c2b",
                    body={
                        "customerName": "Jane Doe",
                        "customerEmail": "jane@example.com",
                        "deliveryAddress": "A" * 161,
                        "deliveryCity": "Austin",
                        "deliveryPostalCode": "78701",
                        "deliveryCountry": "US",
                    },
                    mutating=True,
                ),
                ProbeCase(
                    "bad_email",
                    "POST",
                    "/api/store/checkout",
                    "c2b",
                    body={
                        "customerName": "Jane Doe",
                        "customerEmail": "not-an-email",
                        "deliveryAddress": "100 Main St",
                        "deliveryCity": "Austin",
                        "deliveryPostalCode": "78701",
                        "deliveryCountry": "US",
                    },
                    mutating=True,
                ),
                ProbeCase(
                    "spoof_total_status",
                    "POST",
                    "/api/store/checkout",
                    "c2b",
                    body={
                        "customerName": "Jane Doe",
                        "customerEmail": "jane@example.com",
                        "deliveryAddress": "100 Main St",
                        "deliveryCity": "Austin",
                        "deliveryPostalCode": "78701",
                        "deliveryCountry": "US",
                        "totalCents": 1,
                        "status": "PAID",
                    },
                    mutating=True,
                    date_sensitive_fields=frozenset({"purchasedAt"}),
                ),
                ProbeCase("text_plain_not_json", "POST", "/api/store/checkout", "c2b", raw_content=b"not json", content_type="text/plain"),
                ProbeCase(
                    "text_plain_json_str",
                    "POST",
                    "/api/store/checkout",
                    "c2b",
                    raw_content=b'{"customerName":"A","customerEmail":"a@b.co","deliveryAddress":"x","deliveryCity":"y","deliveryPostalCode":"1","deliveryCountry":"US"}',
                    content_type="text/plain",
                ),
                ProbeCase("deactivated_user_bearer", "POST", "/api/store/checkout", "deactivated", body={}),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/store/recommendations",
            "/api/store/recommendations",
            "POST /api/store/recommendations",
            "member",
            valid_body={
                "userId": PRIMARY_MEMBER_ID,
                "profile": {
                    "primaryGoal": "Consistency",
                    "experienceLevel": "beginner",
                    "timeAvailability": "30 min",
                    "dietaryPreferences": ["high-protein"],
                },
            },
            required_fields=("userId", "profile"),
            field_types={"userId": "str", "profile": "dict"},
            test_other_user_id=True,
            extra_probes=(
                ProbeCase(
                    "empty_catalog_rec",
                    "POST",
                    "/api/store/recommendations",
                    "member",
                    body={
                        "userId": PRIMARY_MEMBER_ID,
                        "profile": {
                            "primaryGoal": "Consistency",
                            "experienceLevel": "beginner",
                            "timeAvailability": "30 min",
                            "dietaryPreferences": ["high-protein"],
                        },
                    },
                    mutating=True,
                    empty_products=True,
                ),
            ),
        ),
        RouteProbeSpec("GET", "/api/store/coach-feedback/my", "/api/store/coach-feedback/my", "GET /api/store/coach-feedback/my", "member"),
        RouteProbeSpec(
            "POST",
            "/api/store/coach-feedback",
            "/api/store/coach-feedback",
            "POST /api/store/coach-feedback",
            "member",
            mutating=True,
            valid_body={
                "productId": SEED_PRODUCT_ID,
                "topic": "Deadlift bar path review",
                "context": "Feeling lower back fatigue",
                "preferredOutcome": "Form cues",
            },
            required_fields=("productId", "topic"),
            field_types={"productId": "str", "topic": "str", "context": "str", "preferredOutcome": "str"},
            test_other_user_id=True,
            extra_probes=(
                ProbeCase(
                    "short_topic",
                    "POST",
                    "/api/store/coach-feedback",
                    "member",
                    body={"productId": SEED_PRODUCT_ID, "topic": "Hi"},
                    mutating=True,
                ),
                ProbeCase(
                    "not_found_product",
                    "POST",
                    "/api/store/coach-feedback",
                    "member",
                    body={"productId": RANDOM_UUID, "topic": "Valid feedback topic"},
                    mutating=True,
                ),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/agents/respond",
            "/api/agents/respond",
            "POST /api/agents/respond",
            "member",
            valid_body={"agentType": "HABIT_COACH", "prompt": "I keep skipping evening workouts when tired"},
            required_fields=("agentType", "prompt"),
            field_types={"agentType": "str", "prompt": "str"},
            test_other_user_id=True,
            extra_probes=(
                ProbeCase(
                    "meal_planner_valid",
                    "POST",
                    "/api/agents/respond",
                    "member",
                    body={"agentType": "MEAL_PLANNER", "prompt": "High protein vegan meals for 30 minute lunches"},
                ),
                ProbeCase(
                    "community_guide_valid",
                    "POST",
                    "/api/agents/respond",
                    "member",
                    body={"agentType": "COMMUNITY_GUIDE", "prompt": "How can I share small wins around sleep and mobility?"},
                ),
                ProbeCase(
                    "prompt_truncated_long",
                    "POST",
                    "/api/agents/respond",
                    "member",
                    body={"agentType": "HABIT_COACH", "prompt": "Build a realistic routine for busy weekdays " * 16},
                ),
                ProbeCase(
                    "prompt_unicode_emoji",
                    "POST",
                    "/api/agents/respond",
                    "member",
                    body={"agentType": "COMMUNITY_GUIDE", "prompt": "Consistency over perfection! \U0001f4aa\U0001f3fd\U0001f957\U0001f525 sleep & strength"},
                ),
                ProbeCase(
                    "prompt_emoji_boundary_500",
                    "POST",
                    "/api/agents/respond",
                    "member",
                    body={"agentType": "HABIT_COACH", "prompt": ("a" * 498) + "\U0001f4aa\U0001f3fd\U0001f957\U0001f525"},
                ),
                ProbeCase(
                    "history_bad_role",
                    "POST",
                    "/api/agents/respond",
                    "member",
                    body={
                        "agentType": "MEAL_PLANNER",
                        "prompt": "Quick breakfast ideas",
                        "userId": OTHER_MEMBER_ID,
                        "history": [{"role": "evil-role", "content": "ignored"}],
                    },
                ),
                ProbeCase(
                    "whitespace_prompt",
                    "POST",
                    "/api/agents/respond",
                    "member",
                    body={"agentType": "HABIT_COACH", "prompt": "   \t\n  "},
                ),
                ProbeCase(
                    "unknown_agent",
                    "POST",
                    "/api/agents/respond",
                    "member",
                    body={"agentType": "UNKNOWN_AGENT", "prompt": "Hello"},
                ),
                ProbeCase(
                    "bad_auth",
                    "POST",
                    "/api/agents/respond",
                    None,
                    body={"agentType": "HABIT_COACH", "prompt": "Hello"},
                    auth_header="Bearer invalid-token",
                ),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/educator",
            "/api/educator",
            "POST /api/educator",
            "member",
            valid_body={"userQuestion": "How much protein should I eat for muscle recovery and better sleep?"},
            field_types={"userQuestion": "str", "communityPostText": "str", "threadContext": "str"},
            extra_probes=(
                ProbeCase(
                    "lesson_with_context",
                    "POST",
                    "/api/educator",
                    "member",
                    body={
                        "userQuestion": "Why do rest days matter for habit consistency?",
                        "threadContext": "Member trained 6 days straight and feels sore",
                    },
                ),
                ProbeCase(
                    "lesson_long_over_250_words",
                    "POST",
                    "/api/educator",
                    "member",
                    body={"userQuestion": " ".join(f"word{i}" for i in range(1, 321))},
                ),
                ProbeCase(
                    "myth_correction_valid",
                    "POST",
                    "/api/educator",
                    "member",
                    body={
                        "communityPostText": "Eating carbs after 6pm guarantees fat gain, that is wrong for everyone.",
                        "threadContext": "Nutrition Q&A thread",
                    },
                ),
                ProbeCase(
                    "myth_precedence_and_emoji",
                    "POST",
                    "/api/educator",
                    "member",
                    body={
                        "communityPostText": "No sleep needed for strength \U0001f4aa\U0001f525 \u2014 myth or fact?",
                        "userQuestion": "Should I lift every day?",
                        "history": [{"role": "invalid", "content": "ignored"}],
                    },
                ),
                ProbeCase("missing_both", "POST", "/api/educator", "member", body={}),
                ProbeCase("empty_question", "POST", "/api/educator", "member", body={"userQuestion": ""}),
                ProbeCase("whitespace_question", "POST", "/api/educator", "member", body={"userQuestion": "   \t  "}),
                ProbeCase("whitespace_post", "POST", "/api/educator", "member", body={"communityPostText": "  \n "}),
                ProbeCase(
                    "bad_auth",
                    "POST",
                    "/api/educator",
                    None,
                    body={"userQuestion": "What is protein?"},
                    auth_header="Bearer invalid-token",
                ),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/mcp/user-summary",
            "/api/mcp/user-summary",
            "POST /api/mcp/user-summary",
            "member",
            valid_body={
                "profile": {
                    "userId": PRIMARY_MEMBER_ID,
                    "onboardingCompleted": True,
                    "primaryGoal": "  Build   consistency \U0001f4aa  ",
                    "experienceLevel": "beginner",
                    "dietaryPreferences": ["Vegan", "  ", "  High   Protein  ", *[f"Pref-{i:02d}" for i in range(25, 0, -1)]],
                    "timeAvailability": "30 min",
                },
                "challengeActivity": {
                    "activeChallengeId": SEED_CHALLENGE_ID,
                    "participationStatus": "JOINED",
                    "totalCheckIns": 7,
                    "completedCheckIns": 5,
                    "partialCheckIns": 1,
                    "skippedCheckIns": 1,
                    "lastCheckInAt": "2026-12-01T10:15:30Z",
                },
                "communityEngagement": {
                    "postsCount": 4,
                    "reactionsGivenCount": 10,
                    "reactionsReceivedCount": 6,
                    "lastPostAt": "not-a-date",
                },
                "purchaseHistory": {
                    "totalPurchases": 2,
                    "totalSpentCents": 1005,
                    "lastPurchaseAt": "2026-11-20T08:00:00.000Z",
                    "topProductIds": [f"p-{i}" for i in range(1, 14)],
                },
            },
            required_fields=("profile",),
            field_types={"profile": "dict"},
            test_other_user_id=True,
            extra_probes=(
                ProbeCase(
                    "valid_minimal_other_user_id",
                    "POST",
                    "/api/mcp/user-summary",
                    "member",
                    body={
                        "profile": {"userId": OTHER_MEMBER_ID},
                        "history": [{"role": "bad-role", "content": "ignored"}],
                    },
                ),
                ProbeCase(
                    "raw_health_data_blocked",
                    "POST",
                    "/api/mcp/user-summary",
                    "member",
                    body={
                        "profile": {"userId": PRIMARY_MEMBER_ID},
                        "communityEngagement": {"nested": [{"biometrics": {"hr": 65}}]},
                    },
                ),
                ProbeCase(
                    "empty_user_id",
                    "POST",
                    "/api/mcp/user-summary",
                    "member",
                    body={"profile": {"userId": "   "}},
                ),
                ProbeCase(
                    "wrong_type_user_id",
                    "POST",
                    "/api/mcp/user-summary",
                    "member",
                    body={"profile": {"userId": 123}},
                ),
                ProbeCase(
                    "bad_auth",
                    "POST",
                    "/api/mcp/user-summary",
                    None,
                    body={"profile": {"userId": PRIMARY_MEMBER_ID}},
                    auth_header="Bearer invalid-token",
                ),
            ),
        ),
        RouteProbeSpec(
            "GET",
            "/api/assistant/history",
            "/api/assistant/history",
            "GET /api/assistant/history",
            "p6b",
            extra_probes=(
                ProbeCase(
                    "legacy_agent_run_only_member1",
                    "GET",
                    "/api/assistant/history",
                    "member",
                    omit_body=True,
                ),
                ProbeCase("empty_member4", "GET", "/api/assistant/history", "member4", omit_body=True),
                ProbeCase(
                    "filter_own_conv",
                    "GET",
                    "/api/assistant/history",
                    "p6b",
                    query={"conversationId": "6b000000-0000-4000-8000-000000000002"},
                    omit_body=True,
                ),
                ProbeCase(
                    "filter_foreign_conv",
                    "GET",
                    "/api/assistant/history",
                    "member2",
                    query={"conversationId": "c2a60000-0000-4000-8000-000000000001"},
                    omit_body=True,
                ),
                ProbeCase(
                    "filter_unknown_uuid",
                    "GET",
                    "/api/assistant/history",
                    "member2",
                    query={"conversationId": RANDOM_UUID},
                    omit_body=True,
                ),
                ProbeCase(
                    "filter_non_uuid",
                    "GET",
                    "/api/assistant/history",
                    "member2",
                    query={"conversationId": "not-a-uuid"},
                    omit_body=True,
                ),
                ProbeCase("deactivated", "GET", "/api/assistant/history", "deactivated", omit_body=True),
                ProbeCase("deleted", "GET", "/api/assistant/history", "deleted", omit_body=True),
                ProbeCase(
                    "bad_auth",
                    "GET",
                    "/api/assistant/history",
                    None,
                    omit_body=True,
                    auth_header="Bearer invalid-token",
                ),
            ),
        ),
        RouteProbeSpec(
            "GET",
            "/api/assistant/conversations",
            "/api/assistant/conversations",
            "GET /api/assistant/conversations",
            "p6b",
            extra_probes=(
                ProbeCase("empty_member4", "GET", "/api/assistant/conversations", "member4", omit_body=True),
                ProbeCase("deactivated", "GET", "/api/assistant/conversations", "deactivated", omit_body=True),
                ProbeCase("deleted", "GET", "/api/assistant/conversations", "deleted", omit_body=True),
                ProbeCase(
                    "bad_auth",
                    "GET",
                    "/api/assistant/conversations",
                    None,
                    omit_body=True,
                    auth_header="Bearer invalid-token",
                ),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/assistant/message",
            "/api/assistant/message",
            "POST /api/assistant/message",
            None,
            valid_body={"message": "I missed a few check-ins and need consistency help"},
            required_fields=("message",),
            field_types={"message": "str", "conversationId": "str"},
            test_unauth=False,
            extra_probes=(
                ProbeCase(
                    "workout_member1_prefs_media",
                    "POST",
                    "/api/assistant/message",
                    "member",
                    body={"message": "Give me a 20 min low impact workout"},
                    mutating=True,
                ),
                ProbeCase(
                    "workout_yoga_guest",
                    "POST",
                    "/api/assistant/message",
                    None,
                    body={"message": "gentle yoga stretch routine"},
                ),
                ProbeCase(
                    "educator_lesson_p6b1",
                    "POST",
                    "/api/assistant/message",
                    "p6b",
                    body={"message": "What does evidence say about protein timing?"},
                    mutating=True,
                ),
                ProbeCase(
                    "educator_myth_p6b1",
                    "POST",
                    "/api/assistant/message",
                    "p6b",
                    body={"message": "Is it true or false that lifting makes you bulky?"},
                    mutating=True,
                ),
                ProbeCase(
                    "meal_catalog_p6b1",
                    "POST",
                    "/api/assistant/message",
                    "p6b",
                    body={"message": "low calorie chicken lunch"},
                    mutating=True,
                ),
                ProbeCase(
                    "meal_fallback_breakfast_p6b1",
                    "POST",
                    "/api/assistant/message",
                    "p6b",
                    body={"message": "healthy breakfast meal idea"},
                    mutating=True,
                ),
                ProbeCase(
                    "community_guide_p6b1",
                    "POST",
                    "/api/assistant/message",
                    "p6b",
                    body={"message": "How should I write a supportive community post?"},
                    mutating=True,
                ),
                ProbeCase(
                    "f22_track_progress_p6b1",
                    "POST",
                    "/api/assistant/message",
                    "p6b",
                    body={"message": "track my progress"},
                    mutating=True,
                ),
                ProbeCase(
                    "f22_save_streak_p6b1",
                    "POST",
                    "/api/assistant/message",
                    "p6b",
                    body={"message": "save my streak"},
                    mutating=True,
                ),
                ProbeCase(
                    "f22_track_protein_progress_p6b1",
                    "POST",
                    "/api/assistant/message",
                    "p6b",
                    body={"message": "track my protein progress"},
                    mutating=True,
                ),
                ProbeCase(
                    "f22_save_calorie_streak_p6b1",
                    "POST",
                    "/api/assistant/message",
                    "p6b",
                    body={"message": "save my calorie streak"},
                    mutating=True,
                ),
                ProbeCase(
                    "clinical_chest_pain_p6b1",
                    "POST",
                    "/api/assistant/message",
                    "p6b",
                    body={"message": "I have chest pain when I run"},
                    mutating=True,
                ),
                ProbeCase(
                    "nutrition_log_known_meal_member1",
                    "POST",
                    "/api/assistant/message",
                    "member",
                    body={"message": "Log my lunch: lemon herb chicken salad"},
                    mutating=True,
                    date_sensitive_fields=frozenset({"consumedAt"}),
                ),
                ProbeCase(
                    "nutrition_log_guest_401",
                    "POST",
                    "/api/assistant/message",
                    None,
                    body={"message": "Log my lunch: lemon herb chicken salad"},
                ),
                ProbeCase(
                    "continue_own_conv_p6b1",
                    "POST",
                    "/api/assistant/message",
                    "p6b",
                    body={"message": "quick habit tip", "conversationId": "6b000000-0000-4000-8000-000000000001"},
                    mutating=True,
                ),
                ProbeCase(
                    "foreign_conv_member2",
                    "POST",
                    "/api/assistant/message",
                    "member2",
                    body={"message": "habit check", "conversationId": "c2a60000-0000-4000-8000-000000000001"},
                    mutating=True,
                ),
                ProbeCase(
                    "unknown_uuid_conv_member2",
                    "POST",
                    "/api/assistant/message",
                    "member2",
                    body={"message": "habit check", "conversationId": RANDOM_UUID},
                    mutating=True,
                ),
                ProbeCase(
                    "non_uuid_conv_member2",
                    "POST",
                    "/api/assistant/message",
                    "member2",
                    body={"message": "habit check", "conversationId": "not-a-uuid"},
                    mutating=True,
                ),
                ProbeCase(
                    "guest_custom_conv_echo",
                    "POST",
                    "/api/assistant/message",
                    None,
                    body={"message": "simple habit check-in", "conversationId": "guest-custom-id"},
                ),
                ProbeCase(
                    "bad_auth_optional_guest",
                    "POST",
                    "/api/assistant/message",
                    None,
                    body={"message": "simple habit check-in"},
                    auth_header="Bearer invalid-token",
                ),
                ProbeCase(
                    "deactivated_optional_guest",
                    "POST",
                    "/api/assistant/message",
                    "deactivated",
                    body={"message": "simple habit check-in"},
                ),
                ProbeCase(
                    "text_plain_raw",
                    "POST",
                    "/api/assistant/message",
                    "member",
                    raw_content=b"hello",
                    content_type="text/plain",
                ),
                ProbeCase(
                    "text_plain_json_str",
                    "POST",
                    "/api/assistant/message",
                    "member",
                    raw_content=b'{"message":"hello"}',
                    content_type="text/plain",
                ),
                ProbeCase(
                    "empty_json_body",
                    "POST",
                    "/api/assistant/message",
                    "member",
                    raw_content=b"",
                    content_type="application/json",
                ),
                ProbeCase(
                    "whitespace_message",
                    "POST",
                    "/api/assistant/message",
                    "member2",
                    body={"message": "   \t\n  "},
                ),
                ProbeCase(
                    "overlong_message_p6b1",
                    "POST",
                    "/api/assistant/message",
                    "p6b",
                    body={"message": "habit " * 300},
                    mutating=True,
                ),
                ProbeCase(
                    "unknown_extra_keys_p6b1",
                    "POST",
                    "/api/assistant/message",
                    "p6b",
                    body={"message": "habit check", "extra": 123, "userId": PRIMARY_MEMBER_ID},
                    mutating=True,
                ),
            ),
        ),
        RouteProbeSpec(
            "GET",
            "/api/notifications",
            "/api/notifications",
            "GET /api/notifications",
            "member",
            omit_body_supported=True,
            extra_probes=(
                ProbeCase("p7_1_inbox", "GET", "/api/notifications", "p7_1", omit_body=True),
                ProbeCase("empty_member4", "GET", "/api/notifications", "member4", omit_body=True),
                ProbeCase("deactivated", "GET", "/api/notifications", "deactivated", omit_body=True),
                ProbeCase("deleted", "GET", "/api/notifications", "deleted", omit_body=True),
                ProbeCase(
                    "bad_auth",
                    "GET",
                    "/api/notifications",
                    None,
                    omit_body=True,
                    auth_header="Bearer invalid-token",
                ),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/notifications/daily-check-in/schedule",
            "/api/notifications/daily-check-in/schedule",
            "POST /api/notifications/daily-check-in/schedule",
            "p7_1",
            mutating=True,
            valid_body={
                "optIn": {
                    "dailyCheckInReminder": True,
                    "weeklyReflection": True,
                    "communityReplies": False,
                },
                "schedule": {
                    "timezone": "America/New_York",
                    "dailyReminderHourLocal": 9,
                    "weeklyReflectionDayLocal": 0,
                    "weeklyReflectionHourLocal": 18,
                },
                "dispatchNow": False,
            },
            required_fields=("optIn", "schedule"),
            field_types={"optIn": "dict", "schedule": "dict", "dispatchNow": "bool"},
            test_other_user_id=True,
            extra_probes=(
                ProbeCase(
                    "dispatch_now_true",
                    "POST",
                    "/api/notifications/daily-check-in/schedule",
                    "p7_1",
                    body={
                        "optIn": {
                            "dailyCheckInReminder": True,
                            "weeklyReflection": True,
                            "communityReplies": False,
                        },
                        "schedule": {
                            "timezone": "America/New_York",
                            "dailyReminderHourLocal": 9,
                            "weeklyReflectionDayLocal": 0,
                            "weeklyReflectionHourLocal": 18,
                        },
                        "dispatchNow": True,
                    },
                    mutating=True,
                ),
                ProbeCase(
                    "opt_out_false",
                    "POST",
                    "/api/notifications/daily-check-in/schedule",
                    "p7_1",
                    body={
                        "optIn": {
                            "dailyCheckInReminder": False,
                            "weeklyReflection": True,
                            "communityReplies": False,
                        },
                        "schedule": {
                            "timezone": "UTC",
                            "dailyReminderHourLocal": 9,
                            "weeklyReflectionDayLocal": 1,
                            "weeklyReflectionHourLocal": 18,
                        },
                    },
                    mutating=True,
                ),
                ProbeCase(
                    "opt_in_list_invalid",
                    "POST",
                    "/api/notifications/daily-check-in/schedule",
                    "p7_1",
                    body={
                        "optIn": [],
                        "schedule": {
                            "timezone": "UTC",
                            "dailyReminderHourLocal": 9,
                            "weeklyReflectionDayLocal": 1,
                            "weeklyReflectionHourLocal": 18,
                        },
                    },
                    mutating=True,
                ),
                ProbeCase(
                    "invalid_timezone_opted_out",
                    "POST",
                    "/api/notifications/daily-check-in/schedule",
                    "p7_1",
                    body={
                        "optIn": {
                            "dailyCheckInReminder": False,
                            "weeklyReflection": False,
                            "communityReplies": False,
                        },
                        "schedule": {
                            "timezone": "Invalid/Zone",
                            "dailyReminderHourLocal": 99,
                            "weeklyReflectionDayLocal": 9,
                            "weeklyReflectionHourLocal": -1,
                        },
                    },
                    mutating=True,
                ),
                ProbeCase(
                    "invalid_timezone_opted_in",
                    "POST",
                    "/api/notifications/daily-check-in/schedule",
                    "p7_1",
                    body={
                        "optIn": {
                            "dailyCheckInReminder": True,
                            "weeklyReflection": False,
                            "communityReplies": False,
                        },
                        "schedule": {
                            "timezone": "Invalid/Zone",
                            "dailyReminderHourLocal": 9,
                            "weeklyReflectionDayLocal": 1,
                            "weeklyReflectionHourLocal": 18,
                        },
                    },
                    mutating=True,
                ),
                ProbeCase(
                    "bad_hour_24",
                    "POST",
                    "/api/notifications/daily-check-in/schedule",
                    "p7_1",
                    body={
                        "optIn": {
                            "dailyCheckInReminder": True,
                            "weeklyReflection": False,
                            "communityReplies": False,
                        },
                        "schedule": {
                            "timezone": "UTC",
                            "dailyReminderHourLocal": 24,
                            "weeklyReflectionDayLocal": 1,
                            "weeklyReflectionHourLocal": 18,
                        },
                    },
                    mutating=True,
                ),
                ProbeCase(
                    "bad_weekly_day_7",
                    "POST",
                    "/api/notifications/daily-check-in/schedule",
                    "p7_1",
                    body={
                        "optIn": {
                            "dailyCheckInReminder": True,
                            "weeklyReflection": True,
                            "communityReplies": False,
                        },
                        "schedule": {
                            "timezone": "UTC",
                            "dailyReminderHourLocal": 9,
                            "weeklyReflectionDayLocal": 7,
                            "weeklyReflectionHourLocal": 18,
                        },
                    },
                    mutating=True,
                ),
                ProbeCase(
                    "text_plain_raw",
                    "POST",
                    "/api/notifications/daily-check-in/schedule",
                    "p7_1",
                    raw_content=b"hello",
                    content_type="text/plain",
                ),
                ProbeCase(
                    "empty_json_body",
                    "POST",
                    "/api/notifications/daily-check-in/schedule",
                    "p7_1",
                    raw_content=b"",
                    content_type="application/json",
                ),
                ProbeCase(
                    "deactivated",
                    "POST",
                    "/api/notifications/daily-check-in/schedule",
                    "deactivated",
                    body={
                        "optIn": {
                            "dailyCheckInReminder": True,
                            "weeklyReflection": False,
                            "communityReplies": False,
                        },
                        "schedule": {
                            "timezone": "UTC",
                            "dailyReminderHourLocal": 9,
                            "weeklyReflectionDayLocal": 1,
                            "weeklyReflectionHourLocal": 18,
                        },
                    },
                ),
                ProbeCase(
                    "bad_auth",
                    "POST",
                    "/api/notifications/daily-check-in/schedule",
                    None,
                    body={},
                    auth_header="Bearer invalid-token",
                ),
            ),
        ),
        RouteProbeSpec(
            "POST",
            "/api/notifications/replies/event",
            "/api/notifications/replies/event",
            "POST /api/notifications/replies/event",
            "member2",
            mutating=True,
            valid_body={
                "targetUserId": P7_USER_ID,
                "replyCount": 1,
                "occurredAtUtc": "2026-12-07T12:00:00.000Z",
            },
            required_fields=("targetUserId",),
            field_types={"targetUserId": "str", "replyCount": "num", "occurredAtUtc": "str"},
            extra_probes=(
                ProbeCase(
                    "optout_target",
                    "POST",
                    "/api/notifications/replies/event",
                    "member2",
                    body={
                        "targetUserId": P7_OPTOUT_USER_ID,
                        "replyCount": 1,
                        "occurredAtUtc": "2026-12-07T12:00:00.000Z",
                    },
                    mutating=True,
                ),
                ProbeCase(
                    "self_reply",
                    "POST",
                    "/api/notifications/replies/event",
                    "p7_1",
                    body={"targetUserId": P7_USER_ID, "replyCount": 1},
                ),
                ProbeCase(
                    "deactivated_target",
                    "POST",
                    "/api/notifications/replies/event",
                    "member2",
                    body={"targetUserId": test_contract.SEED_USERS["deactivated_1"]["sub"]},
                ),
                ProbeCase(
                    "other_actor_403",
                    "POST",
                    "/api/notifications/replies/event",
                    "member2",
                    body={"actorUserId": PRIMARY_MEMBER_ID, "targetUserId": P7_USER_ID},
                ),
                ProbeCase(
                    "malformed_id",
                    "POST",
                    "/api/notifications/replies/event",
                    "member2",
                    body={"targetUserId": "not-a-uuid"},
                ),
                ProbeCase(
                    "not_found_uuid",
                    "POST",
                    "/api/notifications/replies/event",
                    "member2",
                    body={"targetUserId": RANDOM_UUID},
                ),
                ProbeCase(
                    "text_plain_raw",
                    "POST",
                    "/api/notifications/replies/event",
                    "member2",
                    raw_content=b"hello",
                    content_type="text/plain",
                ),
                ProbeCase(
                    "empty_json_body",
                    "POST",
                    "/api/notifications/replies/event",
                    "member2",
                    raw_content=b"",
                    content_type="application/json",
                ),
                ProbeCase(
                    "deactivated",
                    "POST",
                    "/api/notifications/replies/event",
                    "deactivated",
                    body={"targetUserId": P7_USER_ID},
                ),
                ProbeCase(
                    "bad_auth",
                    "POST",
                    "/api/notifications/replies/event",
                    None,
                    body={"targetUserId": P7_USER_ID},
                    auth_header="Bearer invalid-token",
                ),
            ),
        ),
    ]


def _verify_all_ported_routes_covered(specs: list[RouteProbeSpec]) -> None:
    covered = {(s.method, s.path_template) for s in specs}
    app = create_app(
        Settings(APP_ENV="test", DATABASE_URL="postgresql://u:p@localhost:5432/d", JWT_SECRET="x" * 32)
    )
    app.openapi()

    def walk(routes: Any, prefix: str = "") -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for r in routes:
            if isinstance(r, APIRoute):
                path = prefix + r.path
                if path in {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}:
                    continue
                for m in sorted(r.methods or []):
                    if m != "HEAD":
                        out.append((m, path))
            elif hasattr(r, "original_router") and hasattr(r, "include_context"):
                out.extend(walk(r.original_router.routes, prefix + (r.include_context.prefix or "")))
        return out

    fastapi_routes = set(walk(app.routes))
    missing = sorted(fastapi_routes - PYTHON_ONLY_ROUTES - covered)
    if missing:
        raise RuntimeError(f"RouteProbeSpec list is missing ported FastAPI routes: {missing}")


def _value_at_path(root: Any, path: str) -> Any:
    """Resolve a dot/bracket diff path (e.g. ``[0].items[0].carbsG``) inside a JSON value."""
    if path in {"", "$"}:
        return root
    cur: Any = root
    idx = 0
    n = len(path)
    while idx < n:
        if path[idx] == ".":
            idx += 1
            continue
        if path[idx] == "[":
            end = path.find("]", idx + 1)
            if end == -1:
                return None
            try:
                arr_idx = int(path[idx + 1 : end])
            except ValueError:
                return None
            if not isinstance(cur, list) or arr_idx < 0 or arr_idx >= len(cur):
                return None
            cur = cur[arr_idx]
            idx = end + 1
        else:
            dot = path.find(".", idx)
            brk = path.find("[", idx)
            stops = [p for p in (dot, brk) if p != -1]
            end = min(stops) if stops else n
            key = path[idx:end]
            if not isinstance(cur, dict) or key not in cur:
                return None
            cur = cur[key]
            idx = end
    return cur


_DECIMAL_ROUTES: dict[str, str] = {
    f"GET /api/coach/members/{PRIMARY_MEMBER_ID}/reports": "DIVERGENCES #22 (decimal as JSON number)",
    "GET /api/member/dashboard": "DIVERGENCES #22 (decimal as JSON number)",
    "GET /api/nutrition/entries": "DIVERGENCES #22 (decimal as JSON number)",
    "GET /api/nutrition/goals": "DIVERGENCES #22 (decimal as JSON number)",
    "POST /api/nutrition/goals": "DIVERGENCES #22 (decimal as JSON number)",
}

_FASTIFY_400_KEY_ROUTES: frozenset[str] = frozenset(
    {
        "POST /api/auth/google/callback",
        "POST /api/auth/login",
        "POST /api/auth/register",
        "POST /api/coach/feedback",
    }
)

_VALIDATION_400_TEXT_ROUTES: dict[str, str] = {
    "GET /api/community/feed": "DIVERGENCES #24 (validation error envelope/wording)",
    "GET /api/nutrition/entries": "DIVERGENCES #24 (validation error envelope/wording)",
    "POST /api/auth/login": "DIVERGENCES #10 (auth validation error wording)",
    "POST /api/challenges/check-in": "DIVERGENCES #24 (validation error envelope/wording)",
    "POST /api/challenges/weekly-reflection": "DIVERGENCES #24 (validation error envelope/wording)",
    "POST /api/coach/feedback": "DIVERGENCES #24 (validation error envelope/wording)",
    "POST /api/community/daily-summary": "DIVERGENCES #24 (validation error envelope/wording)",
    "POST /api/community/posts": "DIVERGENCES #24 (validation error envelope/wording)",
    f"POST /api/community/posts/{SEED_POST_ID}/reactions": "DIVERGENCES #24 (validation error envelope/wording)",
    "POST /api/health/connect/summary": "DIVERGENCES #24 (validation error envelope/wording)",
    f"POST /api/nutrition/{SEED_ENTRY_ID}/images": "DIVERGENCES #24 (validation error envelope/wording)",
    "POST /api/nutrition/ingest": "DIVERGENCES #24 (validation error envelope/wording)",
    "POST /api/onboarding": "DIVERGENCES #24 (validation error envelope/wording)",
    "POST /api/store/coach-feedback": "DIVERGENCES #24 (validation error envelope/wording)",
    "POST /api/store/recommendations": "DIVERGENCES #24 (validation error envelope/wording)",
    "POST /api/workouts": "DIVERGENCES #24 (validation error envelope/wording)",
    "POST /api/workouts/session-summary": "DIVERGENCES #24 (validation error envelope/wording)",
}

_STRICT_400_STATUS_PAIRS: dict[tuple[str, int, int], str] = {
    ("GET /api/reports/overview", 200, 400): "DIVERGENCES #26 (strict Pydantic/runtime input validation)",
    ("POST /api/auth/google/callback", 503, 400): "DIVERGENCES #26 (strict Pydantic/runtime input validation)",
    ("POST /api/auth/login", 401, 400): "DIVERGENCES #26 (strict Pydantic/runtime input validation)",
    ("POST /api/auth/register", 201, 400): "DIVERGENCES #26 (strict Pydantic/runtime input validation)",
    ("POST /api/challenges/weekly-reflection", 200, 400): "DIVERGENCES #26 (strict Pydantic/runtime input validation)",
    ("POST /api/coach/feedback", 200, 400): "DIVERGENCES #26 (strict Pydantic/runtime input validation)",
    ("POST /api/coach/feedback", 500, 400): "DIVERGENCES #26 (strict Pydantic/runtime input validation)",
    ("POST /api/community/daily-summary", 200, 400): "DIVERGENCES #26 (strict Pydantic/runtime input validation)",
    ("POST /api/member/water", 201, 400): "DIVERGENCES #26 (strict Pydantic/runtime input validation)",
    ("POST /api/nutrition/goals", 200, 400): "DIVERGENCES #26 (strict Pydantic/runtime input validation)",
    ("POST /api/nutrition/ingest", 201, 400): "DIVERGENCES #26 (strict Pydantic/runtime input validation)",
    ("POST /api/store/recommendations", 200, 400): "DIVERGENCES #26 (strict Pydantic/runtime input validation)",
    ("POST /api/store/recommendations", 500, 400): "DIVERGENCES #26 (strict Pydantic/runtime input validation)",
    ("POST /api/user/api-keys", 500, 400): "DIVERGENCES #26 (strict Pydantic/runtime input validation)",
    ("POST /api/workouts", 200, 400): "DIVERGENCES #26 (strict Pydantic/runtime input validation)",
    ("POST /api/workouts/session-summary", 200, 400): "DIVERGENCES #26 (strict Pydantic/runtime input validation)",
}

_MALFORMED_UUID_404_PAIRS: dict[tuple[str, int, int], str] = {
    (f"GET /api/challenges/{SEED_CHALLENGE_ID}", 400, 404): "DIVERGENCES #26 (explicit 404 on invalid/missing UUID)",
    (f"GET /api/coach/members/{PRIMARY_MEMBER_ID}/reports", 500, 404): "DIVERGENCES #26 (explicit 404 on invalid/missing UUID)",
    ("POST /api/coach/feedback", 500, 404): "DIVERGENCES #26 (explicit 404 on invalid/missing UUID)",
    (f"POST /api/community/posts/{SEED_POST_ID}/reactions", 403, 404): "DIVERGENCES #26 (explicit 404 on invalid/missing UUID)",
    ("POST /api/store/coach-feedback", 500, 404): "DIVERGENCES #26 (explicit 404 on invalid/missing UUID)",
}

_MCP_PING_STUB_PAIRS: dict[tuple[str, int, int], str] = {
    ("POST /mcp", 400, 200): "DIVERGENCES #28 (invalid JSON returns JSON-RPC -32600 HTTP 200 vs Fastify 400)",
}


def _decimal_path_allowed(route_key: str, path: str) -> bool:
    if route_key == f"GET /api/coach/members/{PRIMARY_MEMBER_ID}/reports":
        return path.startswith("healthRecords[") and path.endswith(".value")
    if route_key == "GET /api/member/dashboard":
        return path.startswith("workouts.history[") and path.endswith(".value")
    if route_key in {"GET /api/nutrition/goals", "POST /api/nutrition/goals"}:
        return path in {"dailyProteinG", "dailyCarbsG", "dailyFatG", "dailyFiberG"}
    if route_key == "GET /api/nutrition/entries":
        return path.startswith("[")
    return False


def _classify_difference(
    route_key: str,
    kind: DiffKind,
    node_status: int,
    py_status: int,
    node_body: Any,
    py_body: Any,
    path: str,
    probe_name: str,
    allowed_rules: list[dict[str, Any]],
) -> tuple[bool, str]:
    """Return (is_documented, divergence_citation) using narrow route+status rules."""
    leaf_node = _value_at_path(node_body, path) if kind in {"VALUE_DIFF", "SHAPE_TYPE_DIFF"} else None
    leaf_py = _value_at_path(py_body, path) if kind in {"VALUE_DIFF", "SHAPE_TYPE_DIFF"} else None

    # Exact narrow route+status rules for legitimate client-facing differences:
    if route_key == "GET /api/admin/agentops/runs" and node_status == 200 and py_status == 200 and kind in {"SHAPE_TYPE_DIFF", "VALUE_DIFF"} and path == "[0].output":
        return True, "DIVERGENCES #19 (admin agentops null output)"
    if (
        route_key in _DECIMAL_ROUTES
        and node_status == 200
        and py_status == 200
        and kind in {"SHAPE_TYPE_DIFF", "VALUE_DIFF"}
        and _decimal_path_allowed(route_key, path)
        and isinstance(leaf_node, str)
        and isinstance(leaf_py, (int, float))
        and not isinstance(leaf_py, bool)
    ):
        try:
            if float(leaf_node) == float(leaf_py):
                return True, _DECIMAL_ROUTES[route_key]
        except ValueError:
            pass
    if route_key == "POST /api/workouts/preferences" and kind == "STATUS_DIFF" and node_status == 404 and py_status == 200:
        return True, "DIVERGENCES #25 (Python-only workouts/preferences route 404->200)"
    if route_key == "POST /api/workouts/preferences" and kind == "STATUS_DIFF" and node_status == 404 and py_status == 400:
        return True, "DIVERGENCES #25 (Python-only workouts/preferences route 404->400)"
    if route_key == "POST /api/workouts/preferences" and kind == "STATUS_DIFF" and node_status == 404 and py_status == 401:
        return True, "DIVERGENCES #25 (Python-only workouts/preferences route 404->401)"
    if route_key == "GET /api/health/vitals-summary" and node_status == 200 and py_status == 200 and kind == "VALUE_DIFF" and path == "periodDays":
        return True, "DIVERGENCES #25 (vitals-summary ?days= support)"
    if route_key == "GET /api/health/vitals-summary" and node_status == 200 and py_status == 400 and kind == "STATUS_DIFF" and probe_name == "days_invalid":
        return True, "DIVERGENCES #25 (vitals-summary ?days= validation)"
    if (route_key, node_status, py_status) in _MCP_PING_STUB_PAIRS and kind == "STATUS_DIFF":
        return True, _MCP_PING_STUB_PAIRS[(route_key, node_status, py_status)]
    if route_key == "POST /api/nutrition/ingest" and node_status == 400 and py_status == 201 and kind == "STATUS_DIFF" and probe_name == "field:imageUrls:null":
        return True, "DIVERGENCES #29 (imageUrls: null treated as omitted)"
    if route_key == "POST /api/user/api-keys" and node_status == 500 and py_status == 200 and kind == "STATUS_DIFF" and probe_name in {"field:geminiApiKey:null", "field:groqApiKey:null"}:
        return True, "DIVERGENCES #30 (null api-key field accepted safely)"
    if route_key == "POST /api/nutrition/goals" and node_status == 200 and py_status == 200 and kind == "VALUE_DIFF" and path == "trackingMode":
        return True, "DIVERGENCES #31 (persisted trackingMode)"
    if (
        route_key == "POST /api/workouts/session-summary"
        and node_status == 400
        and py_status == 200
        and kind == "STATUS_DIFF"
        and probe_name in {"duration_minutes_fallback", "field:completedExercises:null", "field:totalExercises:null"}
    ):
        return True, "DIVERGENCES #32 (session-summary defaults/aliases)"
    if (
        route_key == f"POST /api/community/posts/{SEED_POST_ID}/reactions"
        and node_status == 200
        and py_status == 200
        and kind == "VALUE_DIFF"
        and path.startswith("reactions[")
    ):
        return True, "DIVERGENCES #33 (deterministic reaction sort)"
    if (
        route_key == f"POST /api/nutrition/{SEED_ENTRY_ID}/images"
        and node_status == 400
        and py_status == 500
        and kind == "STATUS_DIFF"
        and probe_name == "multipart_blank_supabase"
    ):
        return True, "DIVERGENCES #34 (500 when Supabase config missing)"
    if (
        route_key == "POST /api/agents/respond"
        and node_status == 200
        and py_status == 200
        and kind == "VALUE_DIFF"
        and path == "reasoning[1].detail"
        and probe_name == "prompt_emoji_boundary_500"
    ):
        return True, "DIVERGENCES #36 (Unicode code-point vs UTF-16 slice)"
    if (
        route_key == "POST /api/educator"
        and node_status == 200
        and py_status == 200
        and kind == "VALUE_DIFF"
        and path == "lesson"
    ):
        return True, "DIVERGENCES #7 (fixed truncate_to_words condition)"
    if route_key == "POST /api/assistant/message":
        if node_status == 200 and py_status == 200:
            if probe_name in {"educator_lesson_p6b1", "educator_myth_p6b1"} and path in {"reply", "cards[0].body"}:
                return True, "DIVERGENCES #7 (fixed truncate_to_words condition)"
            if probe_name in {"f22_track_protein_progress_p6b1", "f22_save_calorie_streak_p6b1"}:
                return True, "DIVERGENCES #3 (F22 is_nutrition_log_request fix)"
            if probe_name == "clinical_chest_pain_p6b1":
                return True, "DIVERGENCES #43 (Q7 clinical safety guardrail)"
        if kind == "STATUS_DIFF" and probe_name == "non_uuid_conv_member2" and node_status == 200 and py_status == 400:
            return True, "DIVERGENCES #39 (non-UUID conversationId rejected as 400)"
        if (
            kind == "STATUS_DIFF"
            and probe_name in {"foreign_conv_member2", "unknown_uuid_conv_member2"}
            and node_status == 200
            and py_status == 404
        ):
            return True, "DIVERGENCES #44 (strict per-user conversationId validation)"
        if probe_name == "empty_json_body" and node_status == 400 and py_status == 400:
            if kind == "ERROR_TEXT_DIFF":
                return True, "DIVERGENCES #24 (Fastify empty JSON body envelope)"
            if kind == "SHAPE_KEY_DIFF" and path in {"code", "message", "statusCode"}:
                return True, "DIVERGENCES #24 (Fastify empty JSON body envelope)"
    if route_key == "GET /api/assistant/history":
        if kind == "STATUS_DIFF" and probe_name == "filter_non_uuid" and node_status == 200 and py_status == 400:
            return True, "DIVERGENCES #39 (non-UUID conversationId rejected as 400)"
        if (
            kind == "STATUS_DIFF"
            and probe_name in {"filter_foreign_conv", "filter_unknown_uuid"}
            and node_status == 200
            and py_status == 404
        ):
            return True, "DIVERGENCES #44 (strict per-user conversationId filtering)"
        if (
            probe_name == "filter_own_conv"
            and node_status == 200
            and py_status == 200
            and path.startswith("conversation.")
        ):
            return True, "DIVERGENCES #44 (honors ?conversationId= filter)"
    if route_key == "POST /api/notifications/daily-check-in/schedule":
        if (
            probe_name == "empty_json_body"
            and node_status == 400
            and py_status == 400
            and kind == "SHAPE_KEY_DIFF"
            and path in {"code", "message", "statusCode"}
        ):
            return True, "DIVERGENCES #24 (Fastify empty JSON body envelope)"
        if (
            kind == "ERROR_TEXT_DIFF"
            and node_status == 400
            and py_status == 400
            and probe_name in {"field:schedule:str_for_dict", "field:schedule:num_for_dict", "field:schedule:array"}
        ):
            return True, "DIVERGENCES #24 (strict schedule object check wording)"
        if kind == "STATUS_DIFF" and node_status == 200 and py_status == 400:
            if probe_name in {
                "field:optIn:str_for_dict",
                "field:optIn:num_for_dict",
                "field:optIn:array",
                "opt_in_list_invalid",
                "invalid_timezone_opted_out",
                "bad_weekly_day_7",
            }:
                return True, "DIVERGENCES #45 (pre-DB schedule & optIn validation)"
            if probe_name.startswith("field:dispatchNow:"):
                return True, "DIVERGENCES #26 (strict boolean dispatchNow validation)"
    if route_key == "POST /api/notifications/replies/event":
        if (
            probe_name == "empty_json_body"
            and node_status == 400
            and py_status == 400
            and kind == "SHAPE_KEY_DIFF"
            and path in {"code", "message", "statusCode"}
        ):
            return True, "DIVERGENCES #24 (Fastify empty JSON body envelope)"
        if (
            kind == "ERROR_TEXT_DIFF"
            and node_status == 400
            and py_status == 400
            and probe_name in {"malformed_id", "field:targetUserId:str_10k"}
        ):
            return True, "DIVERGENCES #39 (sanitized Invalid targetUserId vs Node Prisma error leak)"
        if kind == "STATUS_DIFF" and node_status == 400 and py_status == 404 and probe_name == "not_found_uuid":
            return True, "DIVERGENCES #39 (explicit 404 Target user not found vs Node FK error)"
        if (
            kind == "STATUS_DIFF"
            and node_status == 200
            and py_status == 400
            and probe_name.startswith(("field:replyCount:", "field:occurredAtUtc:"))
        ):
            return True, "DIVERGENCES #26 (strict replyCount/occurredAtUtc type validation)"
        if (
            kind == "VALUE_DIFF"
            and node_status == 200
            and py_status == 200
            and probe_name == "deactivated_target"
            and path == "reason"
        ):
            return True, "DIVERGENCES #46 (deactivated target check in replies/event)"

    # Known route+status security/feature intentional divergences (#2, #10, #11, #12, #18):
    if route_key == "POST /api/onboarding" and probe_name == "unauthenticated" and node_status == 200 and py_status == 401:
        return True, "DIVERGENCES #10 (auth required when ALLOW_ANON_ONBOARDING=false)"
    if route_key == "GET /api/admin/agentops/runs" and node_status == 403 and py_status == 403 and kind == "SHAPE_KEY_DIFF":
        return True, "DIVERGENCES #10 (require_role ADMIN 403 message)"
    if route_key == "POST /api/store/coach-feedback" and "purchase.status" in path:
        return True, "DIVERGENCES #12 (PurchaseStatus.PENDING when PAYMENTS_ENABLED=false)"
    if (
        route_key == f"GET /api/coach/members/{PRIMARY_MEMBER_ID}/reports"
        and probe_name == "not_found_uuid"
        and node_status == 200
        and py_status == 404
    ):
        return True, "DIVERGENCES #11 (explicit 404 for unknown member)"
    if route_key == "POST /api/nutrition/ingest" and any(
        k in path for k in ("fiberG", "sodiumMg", "sugarG", "saturatedFatG")
    ):
        return True, "DIVERGENCES #2 (extended micronutrients)"
    if (
        route_key == "PATCH /api/user/settings"
        and node_status == 500
        and py_status == 400
        and kind == "STATUS_DIFF"
        and probe_name == "notif_empty_list"
    ):
        return True, "DIVERGENCES #41 (empty list rejected cleanly as 400 vs Node Prisma 500)"
    if kind == "STATUS_DIFF" and (
        (route_key == f"GET /api/store/products/{SEED_PRODUCT_ID}" and node_status == 500 and py_status == 404 and probe_name == "malformed_id")
        or (route_key == f"PATCH /api/store/cart/{SEED_PRODUCT_ID}" and node_status == 500 and py_status == 404 and probe_name == "malformed_id")
        or (
            route_key == "POST /api/store/cart"
            and node_status == 500
            and py_status == 400
            and (probe_name in {"malformed_id", "field:productId:empty_str"} or probe_name == "field:productId:str_10k")
        )
        or (route_key == f"DELETE /api/store/cart/{SEED_PRODUCT_ID}" and node_status == 500 and py_status == 204 and probe_name == "malformed_id")
        or (route_key == f"DELETE /api/store/wishlist/{SEED_PRODUCT_ID}" and node_status == 500 and py_status == 204 and probe_name == "malformed_id")
    ):
        return True, "DIVERGENCES #39 (non-UUID store ID handled cleanly vs Node Prisma 500)"
    if route_key == "GET /api/user/api-keys" and "Masked" in path:
        return True, "DIVERGENCES #18 (masked suffix format)"

    # Narrow route+status validation envelope / error text rules (#10 / #24):
    if node_status == 400 and py_status == 400:
        if kind == "ERROR_TEXT_DIFF" and route_key in _VALIDATION_400_TEXT_ROUTES:
            return True, _VALIDATION_400_TEXT_ROUTES[route_key]
        if (
            kind == "SHAPE_KEY_DIFF"
            and route_key in _FASTIFY_400_KEY_ROUTES
            and isinstance(node_body, dict)
            and (
                node_body.get("code") == "FST_ERR_VALIDATION"
                or ("message" in node_body and "error" in node_body and path in {"code", "message", "statusCode"})
            )
        ):
            return True, "DIVERGENCES #24 (Fastify validation envelope keys)"

    # Narrow route+status malformed input & malformed UUID rules (#26):
    if (
        kind == "STATUS_DIFF"
        and (route_key, node_status, py_status) in _STRICT_400_STATUS_PAIRS
        and (probe_name.startswith(("field:", "missing:", "zero_", "negative_")) or probe_name == "days_invalid")
    ):
        return True, _STRICT_400_STATUS_PAIRS[(route_key, node_status, py_status)]
    if (
        kind == "STATUS_DIFF"
        and (route_key, node_status, py_status) in _MALFORMED_UUID_404_PAIRS
        and (probe_name == "malformed_id" or probe_name.endswith(":str_10k"))
    ):
        return True, _MALFORMED_UUID_404_PAIRS[(route_key, node_status, py_status)]

    # Remaining golden allowlist rules (e.g. response header/body entries matching exact path+status)
    for rule in allowed_rules:
        if test_contract._match_allowed_rule(
            [rule],
            path=path,
            status=node_status,
            node_val=leaf_node,
            py_val=leaf_py,
        ):
            return True, f"DIVERGENCES #{rule.get('divergences_item')} (allowed_diffs)"

    return False, "UNDOCUMENTED"


async def _send_probe(
    client: httpx.AsyncClient,
    base_url: str,
    case: ProbeCase,
    tokens: dict[str, str],
) -> tuple[int, Any, str]:
    headers: dict[str, str] = {}
    if case.auth_header is not None:
        headers["Authorization"] = case.auth_header
    elif case.role is not None:
        headers["Authorization"] = f"Bearer {tokens[case.role]}"
    kwargs: dict[str, Any] = {"headers": headers, "timeout": 60.0}
    if case.query:
        kwargs["params"] = case.query
    if case.files is not None:
        kwargs["files"] = case.files
    elif case.raw_content is not None:
        kwargs["content"] = case.raw_content
        if case.content_type:
            headers["Content-Type"] = case.content_type
    elif not case.omit_body:
        kwargs["json"] = case.body

    resp = await client.request(case.method, f"{base_url}{case.path}", **kwargs)
    text = resp.text
    try:
        parsed = resp.json()
    except ValueError:
        parsed = text
    return resp.status_code, parsed, text


def _compare_pair(
    spec: RouteProbeSpec,
    case: ProbeCase,
    node_status: int,
    node_body: Any,
    py_status: int,
    py_body: Any,
    allowed_rules: list[dict[str, Any]],
    *,
    include_error_text: bool,
) -> list[DiffRecord]:
    out: list[DiffRecord] = []
    if node_status != py_status:
        doc, cit = _classify_difference(
            spec.route_key, "STATUS_DIFF", node_status, py_status, node_body, py_body, "$", case.name, allowed_rules
        )
        out.append(
            DiffRecord(
                spec.route_key,
                case.name,
                "STATUS_DIFF",
                node_status,
                py_status,
                f"status node={node_status} vs py={py_status}",
                doc,
                cit,
            )
        )
        return out

    # Special case: both returned JSON or both returned text
    if isinstance(node_body, (dict, list)) and isinstance(py_body, (dict, list)):
        shape_diffs = _collect_shape_diffs(node_body, py_body)
        for skind, spath, sdetail in shape_diffs:
            doc, cit = _classify_difference(
                spec.route_key, skind, node_status, py_status, node_body, py_body, spath, case.name, allowed_rules
            )
            out.append(DiffRecord(spec.route_key, case.name, skind, node_status, py_status, f"{spath}: {sdetail}", doc, cit))

        if node_status < 400:
            raw_diffs: list[str] = []
            test_contract._collect_diffs(
                node_body,
                py_body,
                route_key=spec.route_key,
                path="",
                status=node_status,
                delta_days=0,
                date_sensitive_fields=set(case.date_sensitive_fields),
                allow_rules=[],
                diffs=raw_diffs,
            )
            allowed_only_diffs: list[str] = []
            test_contract._collect_diffs(
                node_body,
                py_body,
                route_key=spec.route_key,
                path="",
                status=node_status,
                delta_days=0,
                date_sensitive_fields=set(case.date_sensitive_fields),
                allow_rules=allowed_rules,
                diffs=allowed_only_diffs,
            )
            undoc_set = set(allowed_only_diffs)
            for msg in raw_diffs:
                # Skip shape key/type diffs already reported above unless purely numeric Decimal string diff
                leaf_path = msg.split(":", 1)[0]
                is_undoc = msg in undoc_set
                if is_undoc and any(leaf_path == d.detail.split(":", 1)[0] for d in out if d.kind in {"SHAPE_KEY_DIFF", "SHAPE_TYPE_DIFF"}):
                    continue
                if not is_undoc:
                    doc, cit = _classify_difference(
                        spec.route_key,
                        "VALUE_DIFF",
                        node_status,
                        py_status,
                        node_body,
                        py_body,
                        leaf_path,
                        case.name,
                        allowed_rules,
                    )
                    if not doc:
                        doc, cit = True, "allowed_diffs.json"
                        leaf_node = _value_at_path(node_body, leaf_path)
                        leaf_py = _value_at_path(py_body, leaf_path)
                        for r in allowed_rules:
                            if test_contract._match_allowed_rule(
                                [r],
                                path=leaf_path,
                                status=node_status,
                                node_val=leaf_node,
                                py_val=leaf_py,
                            ):
                                cit = f"DIVERGENCES #{r.get('divergences_item')}"
                                break
                else:
                    doc, cit = _classify_difference(
                        spec.route_key,
                        "VALUE_DIFF",
                        node_status,
                        py_status,
                        node_body,
                        py_body,
                        leaf_path,
                        case.name,
                        allowed_rules,
                    )
                out.append(DiffRecord(spec.route_key, case.name, "VALUE_DIFF", node_status, py_status, msg, doc, cit))
        elif include_error_text and not shape_diffs and node_body != py_body:
            doc, cit = _classify_difference(
                spec.route_key,
                "ERROR_TEXT_DIFF",
                node_status,
                py_status,
                node_body,
                py_body,
                "error",
                case.name,
                allowed_rules,
            )
            out.append(
                DiffRecord(
                    spec.route_key,
                    case.name,
                    "ERROR_TEXT_DIFF",
                    node_status,
                    py_status,
                    f"node={node_body!r} vs py={py_body!r}",
                    doc,
                    cit,
                )
            )
    elif node_body != py_body:
        kind: DiffKind = "ERROR_TEXT_DIFF" if node_status >= 400 else "VALUE_DIFF"
        if kind == "VALUE_DIFF" or include_error_text:
            doc, cit = _classify_difference(
                spec.route_key, kind, node_status, py_status, node_body, py_body, "$", case.name, allowed_rules
            )
            out.append(
                DiffRecord(
                    spec.route_key,
                    case.name,
                    kind,
                    node_status,
                    py_status,
                    f"body node={node_body!r} vs py={py_body!r}",
                    doc,
                    cit,
                )
            )
    return out


def _build_batch_seed_sql(target_utc_date: dt.date) -> str:
    quoted = ", ".join(f'"{t}"' for t in seed_loader.ALL_DOMAIN_TABLES)
    truncate_sql = f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE;"
    seed_sql = seed_loader.SEED_SQL_PATH.read_text(encoding="utf-8")
    delta_days = (target_utc_date - seed_loader.ANCHOR_UTC_DATE).days
    shifts: list[str] = []
    if delta_days != 0:
        for table, cols in seed_loader._TIMESTAMP_SHIFT_TABLES.items():
            assigns = ", ".join(f'"{c}" = "{c}" + INTERVAL \'{delta_days} days\'' for c in cols)
            shifts.append(f'UPDATE "{table}" SET {assigns};')
        for table, cols in seed_loader._DATE_SHIFT_TABLES.items():
            assigns = ", ".join(f'"{c}" = ("{c}" + {delta_days})' for c in cols)
            shifts.append(f'UPDATE "{table}" SET {assigns};')
    return "BEGIN;\n" + truncate_sql + "\n" + seed_sql + "\n" + "\n".join(shifts) + "\nCOMMIT;"


async def _exec_batch_sql(engine: AsyncEngine, batch_sql: str) -> None:
    transient_tokens = (
        "connection is closed",
        "closed",
        "timed out",
        "timeout",
        "connection reset",
        "getaddrinfo",
        "temporarily unavailable",
        "authentication",
    )
    for attempt in range(4):
        try:
            async with engine.connect() as conn:
                raw_conn = await conn.get_raw_connection()
                driver_conn = cast(Any, raw_conn.driver_connection)
                await driver_conn.execute(batch_sql)
            return
        except Exception as exc:
            msg = f"{type(exc).__name__}: {exc}".lower()
            if attempt < 3 and any(tok in msg for tok in transient_tokens):
                await engine.dispose()
                await asyncio.sleep(2**attempt)
                continue
            raise


async def _reset_both(
    verify_engine: AsyncEngine,
    test_engine: AsyncEngine,
    batch_sql: str,
) -> None:
    await asyncio.gather(
        _exec_batch_sql(verify_engine, batch_sql),
        _exec_batch_sql(test_engine, batch_sql),
    )


async def _clear_products_both(verify_engine: AsyncEngine, test_engine: AsyncEngine) -> None:
    truncate_sql = 'TRUNCATE TABLE "Product" RESTART IDENTITY CASCADE;'
    await asyncio.gather(
        _exec_batch_sql(verify_engine, truncate_sql),
        _exec_batch_sql(test_engine, truncate_sql),
    )


async def _clear_both(verify_engine: AsyncEngine, test_engine: AsyncEngine) -> None:
    quoted = ", ".join(f'"{t}"' for t in seed_loader.ALL_DOMAIN_TABLES)
    truncate_sql = f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE;"
    await asyncio.gather(
        _exec_batch_sql(verify_engine, truncate_sql),
        _exec_batch_sql(test_engine, truncate_sql),
    )


async def run_differential_audit(
    *,
    route_filter: str | None = None,
    batch: str | None = None,
    include_error_text: bool = False,
    verbose: bool = False,
    json_out: Path | None = None,
) -> int:
    verify_raw = _require_db_url("VERIFY_DATABASE_URL", "verify")
    test_raw = _require_db_url("TEST_DATABASE_URL", "test")
    v_async, v_args = clean_database_url(verify_raw)
    t_async, t_args = clean_database_url(test_raw)
    verify_engine = create_async_engine(
        v_async,
        connect_args=v_args,
        pool_pre_ping=True,
        pool_recycle=90,
    )
    test_engine = create_async_engine(
        t_async,
        connect_args=t_args,
        pool_pre_ping=True,
        pool_recycle=90,
    )

    today_utc = dt.datetime.now(dt.UTC).date()
    batch_sql = _build_batch_seed_sql(today_utc)
    specs = _route_specs(today_utc.isoformat())
    _verify_all_ported_routes_covered(specs)
    if route_filter:
        specs = [s for s in specs if route_filter in s.route_key]
    if batch:
        k_str, _, n_str = batch.partition("/")
        if not k_str or not n_str:
            raise ValueError(f"Invalid --batch format {batch!r}; expected K/N (e.g. 1/4)")
        k_idx, n_total = int(k_str), int(n_str)
        if n_total < 1 or k_idx < 1 or k_idx > n_total:
            raise ValueError(f"Invalid --batch range {batch!r}; must satisfy 1 <= K <= N")
        total_specs = len(specs)
        start = ((k_idx - 1) * total_specs) // n_total
        end = (k_idx * total_specs) // n_total
        specs = specs[start:end]

    allowed_diffs = test_contract._load_allowed_diffs()
    tokens: dict[str, str] = {
        role_name: _mint_token(seed_key) for role_name, seed_key in _ROLE_TO_SEED_KEY.items()
    }

    node_port = _find_free_port()
    py_port = _find_free_port()
    while py_port == node_port:
        py_port = _find_free_port()

    all_diffs: list[DiffRecord] = []
    total_probes = 0
    rl_counter: dict[str, int] = {}

    try:
        await _reset_both(verify_engine, test_engine, batch_sql)
        with (
            _managed_node_server(verify_raw, node_port) as (node_proc, node_log),
            contextlib.ExitStack() as py_stack,
        ):
            py_proc, py_log = py_stack.enter_context(_managed_python_server(test_raw, py_port))

            async with httpx.AsyncClient() as client:
                node_base = f"http://127.0.0.1:{node_port}"
                py_base = f"http://127.0.0.1:{py_port}"
                await _wait_for_server(client, node_base, node_proc, node_log, "Node")
                await _wait_for_server(client, py_base, py_proc, py_log, "FastAPI")

                for route_idx, spec in enumerate(specs, 1):
                    cases = _expand_spec(spec)
                    print(
                        f"[{route_idx}/{len(specs)}] Probing {spec.route_key} ({len(cases)} cases)...",
                        flush=True,
                    )
                    allow_rules = allowed_diffs.get(spec.route_key, [])
                    for case in cases:
                        if case.path in RATE_LIMITED_PATHS:
                            rl_counter[case.path] = rl_counter.get(case.path, 0) + 1
                            if rl_counter[case.path] >= RATE_LIMITED_PATHS[case.path]:
                                py_stack.close()
                                py_port = _find_free_port()
                                while py_port == node_port:
                                    py_port = _find_free_port()
                                py_base = f"http://127.0.0.1:{py_port}"
                                py_proc, py_log = py_stack.enter_context(
                                    _managed_python_server(test_raw, py_port)
                                )
                                await _wait_for_server(client, py_base, py_proc, py_log, "FastAPI")
                                rl_counter.clear()

                        if case.empty_products:
                            await _clear_products_both(verify_engine, test_engine)
                        if verbose:
                            print(f"    -> {case.name} (start)", flush=True)
                        total_probes += 1
                        (n_status, n_body, _), (p_status, p_body, _) = await asyncio.gather(
                            _send_probe(client, node_base, case, tokens),
                            _send_probe(client, py_base, case, tokens),
                        )
                        if verbose:
                            print(f"       done node={n_status} py={p_status}", flush=True)
                        diffs = _compare_pair(
                            spec,
                            case,
                            n_status,
                            n_body,
                            p_status,
                            p_body,
                            allow_rules,
                            include_error_text=include_error_text,
                        )
                        all_diffs.extend(diffs)

                        if case.empty_products or (
                            case.mutating
                            and (n_status < 400 or p_status < 400 or n_status >= 500 or p_status >= 500)
                        ):
                            await _reset_both(verify_engine, test_engine, batch_sql)

    finally:
        await _clear_both(verify_engine, test_engine)
        await verify_engine.dispose()
        await test_engine.dispose()

    print(f"\n=== DIFFERENTIAL SERVER AUDIT SUMMARY ({len(specs)} routes, {total_probes} probes) ===")
    if not all_diffs:
        print("ZERO DIFFERENCES FOUND.")
    else:
        print(f"Found {len(all_diffs)} discrepancy rows:\n")
        print(f"{'ROUTE':44s} | {'PROBE':30s} | {'KIND':15s} | {'N/P':7s} | {'CLASS':28s} | DETAIL")
        print("-" * 165)
        for d in all_diffs:
            cls = d.citation if d.documented else "UNDOCUMENTED"
            detail = d.detail.replace("\n", " ")[:120]
            print(f"{d.route:44s} | {d.probe:30s} | {d.kind:15s} | {d.node_status}/{d.py_status:<3d} | {cls:28s} | {detail}")

    undoc_count = sum(1 for d in all_diffs if not d.documented)
    print(f"\nTotal documented rows: {len(all_diffs) - undoc_count} | Total UNDOCUMENTED rows: {undoc_count}")

    if json_out is not None:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "routes": len(specs),
            "probes": total_probes,
            "undocumented_count": undoc_count,
            "diffs": [
                {
                    "route": d.route,
                    "probe": d.probe,
                    "kind": d.kind,
                    "node_status": d.node_status,
                    "py_status": d.py_status,
                    "documented": d.documented,
                    "citation": d.citation,
                    "detail": d.detail,
                }
                for d in all_diffs
            ],
        }
        json_out.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    return 1 if undoc_count > 0 else 0


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Differential audit comparing Node/Fastify and Python/FastAPI.")
    parser.add_argument("--route", type=str, default=None, help="Filter routes containing this substring.")
    parser.add_argument(
        "--batch",
        type=str,
        default=None,
        help="Optional K/N batch slice over all route specs (e.g. 1/4..4/4).",
    )
    parser.add_argument(
        "--include-error-text",
        action="store_true",
        help="Also report 4xx/5xx error text wording diffs when status and JSON shape match.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print per-probe execution progress.",
    )
    parser.add_argument("--json-out", type=Path, default=None, help="Optional path to write full JSON diff report.")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    code = asyncio.run(
        run_differential_audit(
            route_filter=args.route,
            batch=args.batch,
            include_error_text=args.include_error_text,
            verbose=args.verbose,
            json_out=args.json_out,
        )
    )
    raise SystemExit(code)


if __name__ == "__main__":
    main()
