from __future__ import annotations

import datetime as dt
import json
import os
import re
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio

from app.core import timeutil
from app.core.config import Settings, get_settings
from app.core.db import dispose_engine, get_engine, get_session_factory
from app.core.rate_limit import limiter
from app.core.security import sign_jwt, verify_jwt
from app.main import create_app
from tests.seed_loader import clear_domain_tables, reset_and_load_seed

GOLDEN_DIR = Path(__file__).resolve().parent
NODE_FIXTURES_DIR = GOLDEN_DIR / "node"
ALLOWED_DIFFS_PATH = GOLDEN_DIR / "allowed_diffs.json"
TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
CONTRACT_JWT_SECRET = "golden-contract-throwaway-jwt-secret-012345"
CONTRACT_FERNET_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
GLOBAL_IGNORED_KEYS = frozenset({"id", "createdAt", "updatedAt", "generatedAt"})

SEED_USERS: dict[str, dict[str, str]] = {
    "admin_1": {
        "sub": "10000000-0000-4000-8000-000000000001",
        "email": "admin@seed.steadyai.test",
        "role": "ADMIN",
        "workspace_id": "ws-admin-1",
    },
    "coach_1": {
        "sub": "20000000-0000-4000-8000-000000000001",
        "email": "coach1@seed.steadyai.test",
        "role": "COACH",
        "workspace_id": "ws-coach-1",
    },
    "coach_2": {
        "sub": "20000000-0000-4000-8000-000000000002",
        "email": "coach2@seed.steadyai.test",
        "role": "COACH",
        "workspace_id": "ws-coach-2",
    },
    "member_1": {
        "sub": "30000000-0000-4000-8000-000000000001",
        "email": "member1@seed.steadyai.test",
        "role": "MEMBER",
        "workspace_id": "ws-member-1",
    },
    "member_2": {
        "sub": "30000000-0000-4000-8000-000000000002",
        "email": "member2@seed.steadyai.test",
        "role": "MEMBER",
        "workspace_id": "ws-member-2",
    },
    "member_3": {
        "sub": "30000000-0000-4000-8000-000000000003",
        "email": "member3@seed.steadyai.test",
        "role": "MEMBER",
        "workspace_id": "ws-member-3",
    },
    "member_4": {
        "sub": "30000000-0000-4000-8000-000000000004",
        "email": "member4@seed.steadyai.test",
        "role": "MEMBER",
        "workspace_id": "ws-member-4",
    },
    "deactivated_1": {
        "sub": "39000000-0000-4000-8000-000000000009",
        "email": "deactivated@seed.steadyai.test",
        "role": "MEMBER",
        "workspace_id": "ws-deactivated-1",
    },
    "deleted_1": {
        "sub": "39000000-0000-4000-8000-000000000099",
        "email": "deleted@seed.steadyai.test",
        "role": "MEMBER",
        "workspace_id": "ws-deleted-1",
    },
    "c2a_pw_1": {
        "sub": "39000000-0000-4000-8000-000000000010",
        "email": "c2apw@seed.steadyai.test",
        "role": "MEMBER",
        "workspace_id": "ws-c2a-pw-1",
    },
    "c2a_nopw_1": {
        "sub": "39000000-0000-4000-8000-000000000011",
        "email": "c2anopw@seed.steadyai.test",
        "role": "MEMBER",
        "workspace_id": "ws-c2a-nopw-1",
    },
    "c2a_del_1": {
        "sub": "39000000-0000-4000-8000-000000000012",
        "email": "c2adel@seed.steadyai.test",
        "role": "MEMBER",
        "workspace_id": "ws-c2a-del-1",
    },
    "c2a_ci_1": {
        "sub": "39000000-0000-4000-8000-000000000013",
        "email": "c2aci@seed.steadyai.test",
        "role": "MEMBER",
        "workspace_id": "ws-c2a-ci-1",
    },
    "c2b_1": {
        "sub": "39000000-0000-4000-8000-000000000014",
        "email": "c2b@seed.steadyai.test",
        "role": "MEMBER",
        "workspace_id": "ws-c2b-1",
    },
    "p6b_1": {
        "sub": "39000000-0000-4000-8000-000000000015",
        "email": "p6b@seed.steadyai.test",
        "role": "MEMBER",
        "workspace_id": "ws-p6b-1",
    },
    "p7_1": {
        "sub": "39000000-0000-4000-8000-000000000016",
        "email": "p7_1@seed.steadyai.test",
        "role": "MEMBER",
        "workspace_id": "ws-p7-1",
    },
    "p7_optout": {
        "sub": "39000000-0000-4000-8000-000000000017",
        "email": "p7_optout@seed.steadyai.test",
        "role": "MEMBER",
        "workspace_id": "ws-p7-optout",
    },
}

_ISO_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")
_FULL_ISO_TS_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})$"
)
_DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_WALL_CLOCK_KEYS = frozenset({"savedAt", "lastSyncedAt"})
_WALL_CLOCK_PATHS = frozenset(
    {
        ("POST /api/community/daily-summary", "summary.window.from"),
        ("POST /api/community/daily-summary", "summary.window.to"),
        ("POST /api/nutrition/ingest", "consumedAt"),
        ("POST /api/member/water", "logged.loggedAt"),
        ("POST /api/coach/feedback", "updatedRequest.respondedAt"),
        ("POST /api/store/coach-feedback", "purchase.purchasedAt"),
        ("POST /api/assistant/message", "nutritionLog.consumedAt"),
        ("POST /api/notifications/daily-check-in/schedule", "dispatched.dispatchedAtUtc"),
        ("POST /api/notifications/replies/event", "job.scheduledAtUtc"),
        ("POST /api/notifications/replies/event", "dispatch.dispatchedAtUtc"),
    }
)
_DYNAMIC_UUID_KEYS = frozenset(
    {
        "recordId",
        "connectionId",
        "syncBatchId",
        "assignedCommunityGroupId",
        "assignedChallengeId",
        "purchaseId",
    }
)
_DYNAMIC_UUID_PATHS = frozenset(
    {
        ("POST /api/store/checkout", "orderId"),
        ("POST /api/store/checkout", "items[*].orderId"),
        ("POST /api/assistant/message", "agentRunId"),
        ("POST /api/assistant/message", "conversationId"),
        ("POST /api/assistant/message", "nutritionLog.entryId"),
    }
)
_DYNAMIC_PREFIXED_ID_PATTERNS: dict[tuple[str, str], re.Pattern[str]] = {
    ("POST /api/assistant/message", "workoutPlan.planId"): re.compile(r"^plan-[a-z0-9]{6,10}$"),
    ("POST /api/assistant/message", "mealPlan.planId"): re.compile(r"^meal-[a-z0-9]{6,10}$"),
    ("POST /api/notifications/replies/event", "job.jobId"): re.compile(
        r"^COMMUNITY_REPLIES:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:\d{14}$"
    ),
    ("POST /api/notifications/replies/event", "dispatch.jobId"): re.compile(
        r"^COMMUNITY_REPLIES:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:\d{14}$"
    ),
}
# Literal protocol version strings formatted like YYYY-MM-DD must never be day-shifted.
_STATIC_LITERAL_PATHS: frozenset[tuple[str, str]] = frozenset(
    {
        ("POST /mcp", "result.protocolVersion"),
        ("POST /apps/mcp", "result.protocolVersion"),
        ("POST /api/mcp", "result.protocolVersion"),
        ("POST /api/apps/mcp", "result.protocolVersion"),
    }
)
_SEED_USER_SUBS = frozenset(u["sub"] for u in SEED_USERS.values())


@dataclass(frozen=True, slots=True)
class FixtureSpec:
    path: Path
    order: int
    group: str
    name: str
    data: dict[str, Any]


def _load_fixtures() -> list[FixtureSpec]:
    items: list[FixtureSpec] = []
    for p in sorted(NODE_FIXTURES_DIR.glob("*.json")):
        raw = json.loads(p.read_text(encoding="utf-8"))
        items.append(
            FixtureSpec(
                path=p,
                order=int(raw["order"]),
                group=str(raw["group"]),
                name=str(raw["name"]),
                data=raw,
            )
        )
    return sorted(items, key=lambda item: item.order)


def _load_allowed_diffs() -> dict[str, list[dict[str, Any]]]:
    return json.loads(ALLOWED_DIFFS_PATH.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


ALL_FIXTURES = _load_fixtures()
FIXTURE_GROUPS: list[tuple[str, list[FixtureSpec]]] = [
    (group, list(items)) for group, items in groupby(ALL_FIXTURES, key=lambda item: item.group)
]


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def contract_app_env() -> AsyncIterator[Any]:
    if not TEST_DB_URL:
        yield None
        return

    old_env = {k: os.environ.get(k) for k in ("APP_ENV", "DATABASE_URL", "JWT_SECRET", "API_KEY_ENCRYPTION_KEY")}
    os.environ["APP_ENV"] = "test"
    os.environ["DATABASE_URL"] = TEST_DB_URL
    os.environ["JWT_SECRET"] = CONTRACT_JWT_SECRET
    os.environ["API_KEY_ENCRYPTION_KEY"] = CONTRACT_FERNET_KEY
    get_settings.cache_clear()
    await dispose_engine()

    app = create_app(
        Settings(
            _env_file=None,
            APP_ENV="test",
            DATABASE_URL=TEST_DB_URL,
            JWT_SECRET=CONTRACT_JWT_SECRET,
            API_KEY_ENCRYPTION_KEY=CONTRACT_FERNET_KEY,
            ALLOW_DEV_AUTH=False,
            ALLOW_ANON_ONBOARDING=False,
        )
    )
    try:
        yield app
    finally:
        engine = get_engine()
        async with engine.begin() as conn:
            await clear_domain_tables(conn)
        await dispose_engine()
        for key, prev in old_env.items():
            if prev is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev
        get_settings.cache_clear()


def _parse_full_iso_instant(value: str) -> dt.datetime | None:
    if not _FULL_ISO_TS_RE.match(value):
        return None
    try:
        parsed = dt.datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(dt.UTC)


def _extract_static_request_instants(
    request_body: Any,
    date_sensitive_fields: set[str],
) -> frozenset[dt.datetime]:
    """Collect full ISO timestamps from requestBody excluding dateSensitiveFields."""
    instants: set[dt.datetime] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key in date_sensitive_fields:
                    continue
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, str):
            parsed = _parse_full_iso_instant(node)
            if parsed is not None:
                instants.add(parsed)

    walk(request_body)
    return frozenset(instants)


def _shift_iso_or_date_str(value: str, delta_days: int) -> str:
    if delta_days == 0:
        return value
    if _ISO_TS_RE.match(value):
        parsed = dt.datetime.fromisoformat(value)
        shifted = parsed + dt.timedelta(days=delta_days)
        return shifted.astimezone(dt.UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    if _DATE_ONLY_RE.match(value):
        parsed_d = dt.date.fromisoformat(value)
        return (parsed_d + dt.timedelta(days=delta_days)).isoformat()
    return value


def _shift_embedded_dates(value: str, delta_days: int) -> str:
    if delta_days == 0:
        return value
    shifted = re.sub(
        r"\b(\d{4}-\d{2}-\d{2})\b",
        lambda match: (dt.date.fromisoformat(match.group(1)) + dt.timedelta(days=delta_days)).isoformat(),
        value,
    )
    if shifted == value:
        shifted = re.sub(
            r":(\d{8})(\d{6})$",
            lambda match: (
                ":"
                + (
                    dt.date(int(match.group(1)[:4]), int(match.group(1)[4:6]), int(match.group(1)[6:8]))
                    + dt.timedelta(days=delta_days)
                ).strftime("%Y%m%d")
                + match.group(2)
            ),
            value,
        )
    return shifted


def _normalize_date_sensitive_value(value: Any, delta_days: int, *, date_only_cmp: bool = False) -> Any:
    if isinstance(value, str):
        shifted = _shift_iso_or_date_str(value, delta_days)
        if shifted == value and delta_days != 0:
            shifted = _shift_embedded_dates(value, delta_days)
        if date_only_cmp and _ISO_TS_RE.match(shifted):
            return shifted[:10]
        return shifted
    if isinstance(value, dict):
        return {k: _normalize_date_sensitive_value(v, delta_days, date_only_cmp=date_only_cmp) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize_date_sensitive_value(item, delta_days, date_only_cmp=date_only_cmp) for item in value]
    return value


def _match_allowed_rule(
    rules: list[dict[str, Any]],
    *,
    path: str,
    status: int,
    node_val: Any,
    py_val: Any,
    fixture_order: int | None = None,
) -> bool:
    for rule in rules:
        if "divergences_item" not in rule:
            raise AssertionError(f"Allowlist entry missing divergences_item reference: {rule}")
        if "status" in rule and rule["status"] != status:
            continue
        if "fixture_order" in rule and rule["fixture_order"] != fixture_order:
            continue

        pattern = str(rule["path"])
        wildcard_path = re.sub(r"\[\d+\]", "[*]", path)
        if path != pattern and wildcard_path != pattern:
            continue

        if rule.get("match") == "masked_suffix":
            if (
                isinstance(node_val, str)
                and isinstance(py_val, str)
                and len(node_val) >= 4
                and py_val.endswith(node_val[-4:])
                and "•" in py_val
            ):
                return True
        elif rule.get("match") == "decimal_number":
            if (
                isinstance(node_val, str)
                and isinstance(py_val, (int, float))
                and not isinstance(py_val, bool)
            ):
                try:
                    return float(node_val) == float(py_val)
                except ValueError:
                    return False
        elif "expected_python" in rule and py_val == rule["expected_python"]:
            return True
    return False


def _is_valid_uuid(value: str | None) -> bool:
    if not value:
        return False
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def _collect_diffs(
    expected: Any,
    actual: Any,
    *,
    route_key: str,
    path: str,
    status: int,
    delta_days: int,
    date_sensitive_fields: set[str],
    allow_rules: list[dict[str, Any]],
    diffs: list[str],
    already_shifted: bool = False,
    static_request_instants: frozenset[dt.datetime] = frozenset(),
    fixture_order: int | None = None,
    request_conversation_id: str | None = None,
) -> None:
    if (
        path == ""
        and route_key == "POST /api/store/checkout"
        and status == 201
        and isinstance(actual, dict)
        and isinstance(actual.get("orderId"), str)
        and isinstance(actual.get("items"), list)
    ):
        parent_order_id = actual["orderId"]
        for idx, item in enumerate(actual["items"]):
            if isinstance(item, dict) and item.get("orderId") != parent_order_id:
                diffs.append(
                    f"items[{idx}].orderId: sibling orderId mismatch parent={parent_order_id!r} "
                    f"vs item={item.get('orderId')!r}"
                )

    leaf = path.rsplit(".", 1)[-1].split("[", 1)[0]
    if leaf in GLOBAL_IGNORED_KEYS:
        return

    if leaf == "token" and isinstance(expected, str) and isinstance(actual, str):
        exp_claims = verify_jwt(expected, secret=CONTRACT_JWT_SECRET)
        act_claims = verify_jwt(actual, secret=CONTRACT_JWT_SECRET)
        if exp_claims.sub in _SEED_USER_SUBS:
            if (exp_claims.sub, exp_claims.email, exp_claims.role) != (
                act_claims.sub,
                act_claims.email,
                act_claims.role,
            ):
                diffs.append(
                    f"{path}: JWT claims mismatch node=({exp_claims.sub}, {exp_claims.email}, {exp_claims.role}) "
                    f"vs py=({act_claims.sub}, {act_claims.email}, {act_claims.role})"
                )
        else:
            try:
                uuid.UUID(act_claims.sub)
            except ValueError:
                diffs.append(f"{path}: JWT sub is not a valid UUID: {act_claims.sub!r}")
            if (exp_claims.email, exp_claims.role) != (act_claims.email, act_claims.role):
                diffs.append(
                    f"{path}: JWT claims mismatch node=({exp_claims.email}, {exp_claims.role}) "
                    f"vs py=({act_claims.email}, {act_claims.role})"
                )
        return

    if leaf in _WALL_CLOCK_KEYS and isinstance(expected, str) and isinstance(actual, str):
        if not _ISO_TS_RE.match(actual):
            diffs.append(f"{path}: expected ISO timestamp matching .mmmZ, got {actual!r}")
        return

    if (route_key, path) in _WALL_CLOCK_PATHS and isinstance(expected, str) and isinstance(actual, str):
        if not _ISO_TS_RE.match(actual):
            diffs.append(f"{path}: expected ISO timestamp matching .mmmZ, got {actual!r}")
            return
        expected_date = _shift_iso_or_date_str(expected, delta_days)[:10]
        if actual[:10] != expected_date:
            diffs.append(f"{path}: wall-clock date mismatch node={expected_date!r} vs py={actual[:10]!r}")
        return

    if leaf in _DYNAMIC_UUID_KEYS and isinstance(expected, str) and isinstance(actual, str):
        return

    wildcard_path = re.sub(r"\[\d+\]", "[*]", path)
    if (route_key, wildcard_path) in _DYNAMIC_UUID_PATHS and isinstance(expected, str) and isinstance(actual, str):
        if route_key == "POST /api/assistant/message" and wildcard_path == "conversationId":
            if _is_valid_uuid(request_conversation_id):
                # Echoed existing UUID conversationId must match exactly.
                pass
            else:
                try:
                    if expected.startswith("guest-") and actual.startswith("guest-"):
                        uuid.UUID(expected.removeprefix("guest-"))
                        uuid.UUID(actual.removeprefix("guest-"))
                    else:
                        uuid.UUID(expected)
                        uuid.UUID(actual)
                    return
                except ValueError:
                    # Non-UUID guest echo (e.g. "guest-custom-id") falls through to exact equality.
                    pass
        else:
            uuid.UUID(expected)
            uuid.UUID(actual)
            return

    prefix_re = _DYNAMIC_PREFIXED_ID_PATTERNS.get((route_key, wildcard_path))
    if (
        prefix_re is not None
        and isinstance(expected, str)
        and isinstance(actual, str)
        and prefix_re.match(expected)
        and prefix_re.match(actual)
        and (
            route_key != "POST /api/notifications/replies/event"
            or expected[:-14] == actual[:-14]
        )
    ):
        return

    if not already_shifted and leaf in date_sensitive_fields:
        expected = _normalize_date_sensitive_value(expected, delta_days, date_only_cmp=True)
        actual = _normalize_date_sensitive_value(actual, 0, date_only_cmp=True)
        already_shifted = True
        if leaf == "trends" and isinstance(expected, dict) and isinstance(actual, dict) and delta_days != 0:
            for arr in expected.values():
                if isinstance(arr, list):
                    for pt in arr:
                        if isinstance(pt, dict) and isinstance(pt.get("date"), str) and _DATE_ONLY_RE.match(pt["date"]):
                            pt["label"] = pt["date"][5:]

    if isinstance(expected, dict) and isinstance(actual, dict):
        all_keys = set(expected.keys()) | set(actual.keys())
        for key in sorted(all_keys):
            sub_path = f"{path}.{key}" if path else key
            if key in GLOBAL_IGNORED_KEYS:
                continue
            if key not in expected:
                if _match_allowed_rule(
                    allow_rules,
                    path=sub_path,
                    status=status,
                    node_val=None,
                    py_val=actual[key],
                    fixture_order=fixture_order,
                ):
                    continue
                diffs.append(f"{sub_path}: unexpected key in Python response (value={actual[key]!r})")
                continue
            if key not in actual:
                if _match_allowed_rule(
                    allow_rules,
                    path=sub_path,
                    status=status,
                    node_val=expected[key],
                    py_val=None,
                    fixture_order=fixture_order,
                ):
                    continue
                diffs.append(f"{sub_path}: missing key in Python response (node={expected[key]!r})")
                continue
            _collect_diffs(
                expected[key],
                actual[key],
                route_key=route_key,
                path=sub_path,
                status=status,
                delta_days=delta_days,
                date_sensitive_fields=date_sensitive_fields,
                allow_rules=allow_rules,
                diffs=diffs,
                already_shifted=already_shifted,
                static_request_instants=static_request_instants,
                fixture_order=fixture_order,
                request_conversation_id=request_conversation_id,
            )
        return

    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            diffs.append(f"{path}: list length mismatch node={len(expected)} vs py={len(actual)}")
            return
        for idx, (e_item, a_item) in enumerate(zip(expected, actual, strict=True)):
            _collect_diffs(
                e_item,
                a_item,
                route_key=route_key,
                path=f"{path}[{idx}]",
                status=status,
                delta_days=delta_days,
                date_sensitive_fields=date_sensitive_fields,
                allow_rules=allow_rules,
                diffs=diffs,
                already_shifted=already_shifted,
                static_request_instants=static_request_instants,
                fixture_order=fixture_order,
                request_conversation_id=request_conversation_id,
            )
        return

    # Normalize float vs int equivalence only if same numeric value when Decimal casts
    if type(expected) is not type(actual) and not (
        isinstance(expected, (int, float))
        and isinstance(actual, (int, float))
        and not isinstance(expected, bool)
        and not isinstance(actual, bool)
        and float(expected) == float(actual)
    ):
        if _match_allowed_rule(
            allow_rules,
            path=path,
            status=status,
            node_val=expected,
            py_val=actual,
            fixture_order=fixture_order,
        ):
            return
        diffs.append(f"{path}: type/value mismatch node={expected!r} ({type(expected).__name__}) vs py={actual!r} ({type(actual).__name__})")
        return

    if already_shifted or not isinstance(expected, str) or (route_key, path) in _STATIC_LITERAL_PATHS:
        norm_expected = expected
    else:
        exp_instant = _parse_full_iso_instant(expected) if static_request_instants else None
        if exp_instant is not None and exp_instant in static_request_instants:
            norm_expected = expected
        else:
            norm_expected = _shift_iso_or_date_str(expected, delta_days)
    if norm_expected != actual:
        if _match_allowed_rule(
            allow_rules,
            path=path,
            status=status,
            node_val=expected,
            py_val=actual,
            fixture_order=fixture_order,
        ):
            return
        diffs.append(f"{path}: value mismatch node={norm_expected!r} vs py={actual!r}")


def _prepare_request(data: dict[str, Any], replay_date: dt.date) -> tuple[dict[str, str], Any, int]:
    recorded_date = dt.date.fromisoformat(str(data["recordedUtcDate"]))
    delta_days = (replay_date - recorded_date).days
    sensitive = set(data.get("dateSensitiveFields") or [])

    query: dict[str, str] = {}
    for k, v in (data.get("query") or {}).items():
        query[k] = _shift_iso_or_date_str(str(v), delta_days) if k in sensitive else str(v)

    body = data.get("requestBody")
    if isinstance(body, dict) and sensitive:
        body = {
            k: (_shift_iso_or_date_str(v, delta_days) if k in sensitive and isinstance(v, str) else v)
            for k, v in body.items()
        }
    return query, body, delta_days


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping golden contract suite")
@pytest.mark.parametrize(("group_name", "fixtures"), FIXTURE_GROUPS, ids=[g for g, _ in FIXTURE_GROUPS])
async def test_golden_contract_group(
    contract_app_env: Any,
    contract_day_offset: int,
    group_name: str,
    fixtures: list[FixtureSpec],
) -> None:
    del group_name
    assert contract_app_env is not None
    allowed_map = _load_allowed_diffs()

    # Ensure get_session_factory has initialized engine before seeding
    get_session_factory()
    engine = get_engine()
    target_date = timeutil.utc_now().date() + dt.timedelta(days=contract_day_offset)
    async with engine.begin() as conn:
        replay_date = await reset_and_load_seed(conn, target_utc_date=target_date)

    limiter.reset()
    pinned_now = dt.datetime.combine(replay_date, dt.time(23, 29, 10), tzinfo=dt.UTC)
    orig_utc_now = timeutil.utc_now
    timeutil.utc_now = lambda: pinned_now

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=contract_app_env),
            base_url="http://testserver",
        ) as client:
            for spec in fixtures:
                data = spec.data
                method = str(data["method"])
                route = str(data["route"])
                query, req_body, delta_days = _prepare_request(data, replay_date)

                headers = dict(data.get("requestHeaders") or {})
                user_key = data.get("userKey")
                if isinstance(user_key, str) and user_key in SEED_USERS:
                    u = SEED_USERS[user_key]
                    tok = sign_jwt(
                        u["sub"],
                        email=u["email"],
                        role=u["role"],
                        workspace_id=u["workspace_id"],
                        secret=CONTRACT_JWT_SECRET,
                    )
                    headers["Authorization"] = f"Bearer {tok}"

                resp = await client.request(method, route, params=query, headers=headers, json=req_body)
                assert resp.status_code == int(data["status"]), (
                    f"[{spec.path.name}] {method} {route} status mismatch: "
                    f"expected={data['status']} actual={resp.status_code} body={resp.text}"
                )

                try:
                    actual_body: Any = resp.json()
                except ValueError:
                    actual_body = resp.text

                route_key = f"{method} {route}"
                allow_rules = allowed_map.get(route_key, [])
                sensitive_fields = set(data.get("dateSensitiveFields") or [])
                static_instants = _extract_static_request_instants(
                    data.get("requestBody"),
                    sensitive_fields,
                )
                req_cid = (
                    req_body.get("conversationId")
                    if isinstance(req_body, dict) and isinstance(req_body.get("conversationId"), str)
                    else None
                )
                diffs: list[str] = []
                _collect_diffs(
                    data["responseBody"],
                    actual_body,
                    route_key=route_key,
                    path="",
                    status=resp.status_code,
                    delta_days=delta_days,
                    date_sensitive_fields=sensitive_fields,
                    allow_rules=allow_rules,
                    diffs=diffs,
                    static_request_instants=static_instants,
                    fixture_order=spec.order,
                    request_conversation_id=req_cid,
                )
                assert not diffs, (
                    f"[{spec.path.name}] {method} {route} unexpected contract diffs:\n  - " + "\n  - ".join(diffs)
                )
    finally:
        timeutil.utc_now = orig_utc_now
