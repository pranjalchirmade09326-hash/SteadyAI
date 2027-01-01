"""Start the hardened Node server against VERIFY_DATABASE_URL and record golden HTTP fixtures."""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import create_async_engine

BACKEND_PY_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_PY_DIR.parent
if str(BACKEND_PY_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_PY_DIR))

from app.core.config import clean_database_url
from app.core.security import sign_jwt
from tests.seed_loader import clear_domain_tables, reset_and_load_seed

GOLDEN_NODE_DIR = BACKEND_PY_DIR / "tests" / "golden" / "node"
THROWAWAY_JWT_SECRET = "golden-contract-throwaway-jwt-secret-012345"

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


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _mint_seed_token(user_key: str) -> str:
    u = SEED_USERS[user_key]
    return sign_jwt(
        u["sub"],
        email=u["email"],
        role=u["role"],
        workspace_id=u["workspace_id"],
        secret=THROWAWAY_JWT_SECRET,
    )


def _start_node_server(verify_url: str, port: int) -> subprocess.Popen[str]:
    env = {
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
        "NODE_ENV": "test",
        "HOST": "127.0.0.1",
        "PORT": str(port),
        "DATABASE_URL": verify_url,
        "DIRECT_URL": verify_url,
        "JWT_SECRET": THROWAWAY_JWT_SECRET,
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
        "OPENAI_APPS_CHALLENGE_TOKEN": "",
    }
    tsx_cmd = REPO_ROOT / "node_modules" / ".bin" / ("tsx.cmd" if os.name == "nt" else "tsx")
    if not tsx_cmd.exists():
        raise RuntimeError(f"tsx executable not found at {tsx_cmd}")

    return subprocess.Popen(
        [str(tsx_cmd), "src/server.ts"],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


async def _wait_for_node(base_url: str, proc: subprocess.Popen[str]) -> None:
    deadline = time.monotonic() + 120.0
    async with httpx.AsyncClient(timeout=2.0) as client:
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                output = proc.stdout.read() if proc.stdout else ""
                raise RuntimeError(f"Node server exited early ({proc.returncode}): {output}")
            try:
                resp = await client.get(f"{base_url}/api/health")
                if resp.status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.25)
    raise RuntimeError("Timed out waiting for Node server startup on /api/health")


async def _record_all(
    only_groups: set[str] | None = None,
    out_dir: Path | None = None,
) -> dict[str, int]:
    raw_verify = os.environ.get("VERIFY_DATABASE_URL", "").strip()
    if not raw_verify:
        raise RuntimeError("VERIFY_DATABASE_URL must be set to record Node fixtures")

    target_dir = out_dir or GOLDEN_NODE_DIR
    clean_url, connect_args = clean_database_url(raw_verify)
    engine = create_async_engine(clean_url, connect_args=connect_args)

    target_dir.mkdir(parents=True, exist_ok=True)
    for old_file in target_dir.glob("*.json"):
        if only_groups is None:
            old_file.unlink()
        else:
            stem = old_file.stem
            group_part = stem.split("_", 1)[1].split("__", 1)[0] if "_" in stem and "__" in stem else ""
            if group_part in only_groups:
                old_file.unlink()

    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    proc = _start_node_server(raw_verify, port)
    counts: dict[str, int] = {}

    async def reset_db(group: str | None = None) -> dt.date:
        if only_groups is not None and (group is None or group not in only_groups):
            return dt.datetime.now(dt.UTC).date()
        async with engine.begin() as conn:
            return await reset_and_load_seed(conn)

    async def record_case(
        client: httpx.AsyncClient,
        *,
        order: int,
        group: str,
        name: str,
        method: str,
        route: str,
        user_key: str | None = None,
        query: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        body: Any = None,
        recorded_date: dt.date,
        date_sensitive_fields: list[str] | None = None,
    ) -> dict[str, Any]:
        req_headers = dict(headers or {})
        send_headers = dict(req_headers)
        if user_key is not None:
            send_headers["Authorization"] = f"Bearer {_mint_seed_token(user_key)}"

        response = await client.request(
            method,
            f"{base_url}{route}",
            params=query,
            headers=send_headers,
            json=body,
            timeout=15.0,
        )
        try:
            resp_body: Any = response.json()
        except ValueError:
            resp_body = response.text

        fixture = {
            "order": order,
            "group": group,
            "name": name,
            "method": method,
            "route": route,
            "query": query or {},
            "requestHeaders": {
                k: v
                for k, v in req_headers.items()
                if k.lower() != "authorization" or (user_key is None and v == "Bearer invalid-token")
            },
            "userKey": user_key,
            "requestBody": body,
            "status": response.status_code,
            "responseBody": resp_body,
            "recordedUtcDate": recorded_date.isoformat(),
            "dateSensitive": bool(date_sensitive_fields),
            "dateSensitiveFields": date_sensitive_fields or [],
        }
        filename = f"{order:02d}_{group}__{name}.json"
        (target_dir / filename).write_text(json.dumps(fixture, indent=2) + "\n", encoding="utf-8")
        counts[group] = counts.get(group, 0) + 1
        return fixture

    try:
        recorded_date = await reset_db()
        await _wait_for_node(base_url, proc)
        today_str = recorded_date.isoformat()

        async with httpx.AsyncClient() as client:
            seq = 1

            async def step(
                group: str,
                name: str,
                method: str,
                route: str,
                *,
                user_key: str | None = None,
                query: dict[str, str] | None = None,
                headers: dict[str, str] | None = None,
                body: Any = None,
                date_sensitive_fields: list[str] | None = None,
            ) -> dict[str, Any]:
                nonlocal seq
                if only_groups is not None and group not in only_groups:
                    seq += 1
                    return {}
                res = await record_case(
                    client,
                    order=seq,
                    group=group,
                    name=name,
                    method=method,
                    route=route,
                    user_key=user_key,
                    query=query,
                    headers=headers,
                    body=body,
                    recorded_date=recorded_date,
                    date_sensitive_fields=date_sensitive_fields,
                )
                seq += 1
                return res

            # Group: core
            await step("core", "root_status", "GET", "/")
            await step("core", "health_status", "GET", "/api/health")

            # Group: auth (reset before group)
            recorded_date = await reset_db()
            await step(
                "auth",
                "login_valid",
                "POST",
                "/api/auth/login",
                body={"email": "member1@seed.steadyai.test", "password": "SteadyPass123!"},
            )
            await step(
                "auth",
                "login_passwordless",
                "POST",
                "/api/auth/login",
                body={"email": "member1@seed.steadyai.test"},
            )
            await step(
                "auth",
                "login_invalid_password",
                "POST",
                "/api/auth/login",
                body={"email": "member1@seed.steadyai.test", "password": "WrongPassword!"},
            )
            await step(
                "auth",
                "register_role_escalation_forced_member",
                "POST",
                "/api/auth/register",
                body={
                    "email": "contract_reg@seed.steadyai.test",
                    "password": "Password123!",
                    "name": "Contract Reg",
                    "role": "COACH",
                },
            )
            await step("auth", "me_authenticated", "GET", "/api/auth/me", user_key="member_1")
            await step("auth", "me_unauthenticated", "GET", "/api/auth/me")

            # Group: platform_keys_admin
            recorded_date = await reset_db()
            await step("platform", "context", "GET", "/api/platform/context", user_key="member_1")
            await step(
                "onboarding",
                "member4_busy_momentum",
                "POST",
                "/api/onboarding",
                user_key="member_4",
                body={
                    "primaryGoal": "General consistency",
                    "experienceLevel": "intermediate",
                    "dietaryPreferences": [],
                    "timeAvailability": "20 minutes",
                },
                date_sensitive_fields=["startsAt", "endsAt"],
            )
            await step("user_api_keys", "get_empty", "GET", "/api/user/api-keys", user_key="member_1")
            await step(
                "user_api_keys",
                "post_gemini",
                "POST",
                "/api/user/api-keys",
                user_key="member_1",
                body={"geminiApiKey": "AIzaSeedGoldenKey123456"},
            )
            await step("user_api_keys", "get_masked", "GET", "/api/user/api-keys", user_key="member_1")
            await step("admin", "agentops_runs", "GET", "/api/admin/agentops/runs", user_key="admin_1")
            await step("admin", "agentops_forbidden", "GET", "/api/admin/agentops/runs", user_key="member_1")

            # Group: challenges (4.1)
            recorded_date = await reset_db()
            await step("challenges", "list_auth", "GET", "/api/challenges", user_key="member_1")
            await step("challenges", "list_anon", "GET", "/api/challenges")
            await step(
                "challenges",
                "get_one",
                "GET",
                "/api/challenges/50000000-0000-4000-8000-000000000001",
                user_key="member_1",
            )
            await step(
                "challenges",
                "get_not_found",
                "GET",
                "/api/challenges/99999999-0000-4000-8000-000000000099",
                user_key="member_1",
            )
            await step(
                "challenges",
                "checkin_create",
                "POST",
                "/api/challenges/check-in",
                user_key="member_2",
                body={"status": "COMPLETED"},
                date_sensitive_fields=["checkInDate"],
            )
            await step(
                "challenges",
                "checkin_duplicate_409",
                "POST",
                "/api/challenges/check-in",
                user_key="member_1",
                body={"status": "COMPLETED"},
            )
            await step(
                "challenges",
                "checkin_no_participation_403",
                "POST",
                "/api/challenges/check-in",
                user_key="member_4",
                body={"status": "COMPLETED"},
            )
            await step(
                "challenges",
                "enroll_member4",
                "POST",
                "/api/challenges/enroll",
                user_key="member_4",
                body={"userId": SEED_USERS["member_1"]["sub"]},
            )
            await step(
                "challenges",
                "weekly_reflection",
                "POST",
                "/api/challenges/weekly-reflection",
                user_key="member_1",
                body={
                    "challengeId": "50000000-0000-4000-8000-000000000001",
                    "weekLabel": "Week 1",
                    "totalCheckIns": 5,
                    "completedCount": 4,
                    "partialCount": 1,
                    "skippedCount": 0,
                },
            )

            # Group: community (4.2)
            recorded_date = await reset_db()
            feed_page1 = await step(
                "community",
                "feed_page1",
                "GET",
                "/api/community/feed",
                user_key="member_1",
                query={"limit": "2"},
            )
            feed_body = feed_page1.get("responseBody")
            next_cursor = feed_body.get("nextCursor") if isinstance(feed_body, dict) else None
            if isinstance(next_cursor, dict):
                await step(
                    "community",
                    "feed_cursor_page2",
                    "GET",
                    "/api/community/feed",
                    user_key="member_1",
                    query={
                        "limit": "2",
                        "cursorCreatedAt": str(next_cursor["createdAt"]),
                        "cursorId": str(next_cursor["id"]),
                    },
                    date_sensitive_fields=["cursorCreatedAt"],
                )
            elif only_groups is not None and "community" not in only_groups:
                seq += 1
            await step(
                "community",
                "post_create",
                "POST",
                "/api/community/posts",
                user_key="member_1",
                body={"type": "WIN", "content": "  Golden   contract   post! "},
            )
            await step(
                "community",
                "post_forbidden_403",
                "POST",
                "/api/community/posts",
                user_key="member_4",
                body={"type": "WIN", "content": "Not enrolled yet"},
            )
            await step(
                "community",
                "reaction_upsert",
                "POST",
                "/api/community/posts/80000000-0000-4000-8000-000000000001/reactions",
                user_key="member_1",
                body={"type": "SUPPORT"},
            )
            await step(
                "community",
                "reaction_not_found_404",
                "POST",
                "/api/community/posts/99999999-0000-4000-8000-000000000099/reactions",
                user_key="member_1",
                body={"type": "LIKE"},
            )
            await step(
                "community",
                "daily_summary",
                "POST",
                "/api/community/daily-summary",
                user_key="member_1",
                body={"sinceHours": 24, "save": True, "saveDir": "/etc"},
            )

            # Group: nutrition (4.3 / 4.4)
            recorded_date = await reset_db()
            await step("nutrition", "today", "GET", "/api/nutrition/today", user_key="member_1")
            await step(
                "nutrition",
                "entries",
                "GET",
                "/api/nutrition/entries",
                user_key="member_1",
                query={"limit": "5"},
            )
            await step("nutrition", "goals_get", "GET", "/api/nutrition/goals", user_key="member_1")
            await step("nutrition", "goals_default", "GET", "/api/nutrition/goals", user_key="member_2")
            await step(
                "nutrition",
                "goals_upsert",
                "POST",
                "/api/nutrition/goals",
                user_key="member_2",
                body={"dailyCalorieTarget": 1950, "dailyProteinG": 145, "dailyWaterMl": 2400},
            )
            await step(
                "nutrition",
                "ingest_items",
                "POST",
                "/api/nutrition/ingest",
                user_key="member_1",
                body={
                    "inputType": "TEXT",
                    "rawText": "Greek yogurt and banana",
                    "items": [
                        {"name": "Greek Yogurt", "calories": 150, "proteinG": 15, "carbsG": 8, "fatG": 4},
                        {"name": "Banana", "calories": 105, "proteinG": 1.3, "carbsG": 27, "fatG": 0.3},
                    ],
                },
            )
            await step(
                "nutrition",
                "ingest_heuristic_fallback",
                "POST",
                "/api/nutrition/ingest",
                user_key="member_1",
                body={"inputType": "TEXT", "rawText": "2 eggs with chicken salad"},
            )

            # Group: workouts (4.5 / 4.6)
            recorded_date = await reset_db()
            await step("workouts", "preferences_get", "GET", "/api/workouts/preferences", user_key="member_1")
            await step("workouts", "today", "GET", "/api/workouts/today", user_key="member_1")
            await step(
                "workouts",
                "history",
                "GET",
                "/api/workouts/history",
                user_key="member_1",
                query={"windowDays": "30"},
            )
            await step("workouts", "exercise_media", "GET", "/api/workouts/exercise-media", user_key="member_1")
            await step(
                "workouts",
                "post_ok",
                "POST",
                "/api/workouts",
                user_key="member_1",
                body={
                    "sessionId": "golden-workout-1",
                    "totalDurationMinutes": 25,
                    "completedExercises": 4,
                    "totalExercises": 5,
                    "feedback": "JUST_RIGHT",
                },
            )
            await step(
                "workouts",
                "post_forbidden_other_user",
                "POST",
                "/api/workouts",
                user_key="member_1",
                body={
                    "userId": SEED_USERS["member_2"]["sub"],
                    "totalDurationMinutes": 20,
                },
            )
            await step(
                "workouts",
                "session_summary_first",
                "POST",
                "/api/workouts/session-summary",
                user_key="member_1",
                body={
                    "sessionId": "golden-ss-1",
                    "totalDurationMinutes": 30,
                    "completedExercises": 6,
                    "totalExercises": 6,
                    "feedback": "JUST_RIGHT",
                    "userId": SEED_USERS["member_2"]["sub"],
                },
            )
            await step(
                "workouts",
                "session_summary_dedup",
                "POST",
                "/api/workouts/session-summary",
                user_key="member_1",
                body={
                    "sessionId": "golden-ss-1",
                    "totalDurationMinutes": 30,
                    "completedExercises": 6,
                    "totalExercises": 6,
                    "feedback": "JUST_RIGHT",
                },
            )

            # Group: health (4.7)
            recorded_date = await reset_db()
            await step("health", "record_types", "GET", "/api/health/connect/record-types")
            await step("health", "vitals_summary", "GET", "/api/health/vitals-summary", user_key="member_1")
            await step(
                "health",
                "connect_summary",
                "POST",
                "/api/health/connect/summary",
                user_key="member_1",
                body={
                    "userId": SEED_USERS["member_2"]["sub"],
                    "date": today_str,
                    "steps": 4200,
                    "activityMinutes": 25,
                },
                date_sensitive_fields=["date"],
            )

            # Group: member & reports (4.8)
            recorded_date = await reset_db("member")
            await step("member", "dashboard", "GET", "/api/member/dashboard", user_key="member_1")
            await step(
                "member",
                "water_post",
                "POST",
                "/api/member/water",
                user_key="member_1",
                body={"amountMl": 350},
            )
            await step("member", "coach_feedback", "GET", "/api/member/coach-feedback", user_key="member_1")
            await step(
                "reports",
                "overview_7d",
                "GET",
                "/api/reports/overview",
                user_key="member_1",
                query={"days": "7"},
                date_sensitive_fields=["trends", "period"],
            )

            # Group: coach (5.1-5.3)
            recorded_date = await reset_db("coach")
            await step("coach", "roster", "GET", "/api/coach/roster", user_key="coach_1")
            await step("coach", "roster_forbidden_member", "GET", "/api/coach/roster", user_key="member_1")
            await step("coach", "review_queue_coach1", "GET", "/api/coach/review-queue", user_key="coach_1")
            await step(
                "coach",
                "feedback_queue_coach2_alias",
                "GET",
                "/api/coach/feedback-queue",
                user_key="coach_2",
            )
            await step(
                "coach",
                "feedback_post_request_and_calorie",
                "POST",
                "/api/coach/feedback",
                user_key="coach_1",
                body={
                    "feedbackRequestId": "92000000-0000-4000-8000-000000000002",
                    "reply": "Try pre-logging protein at breakfast.",
                    "calorieAdjustmentKcal": 150,
                    "category": "MISSED_LOGS",
                },
            )
            await step(
                "coach",
                "feedback_post_inactivity",
                "POST",
                "/api/coach/feedback",
                user_key="coach_2",
                body={
                    "feedbackRequestId": "inactivity-risk-30000000-0000-4000-8000-000000000003",
                    "feedbackText": "Checking in on you this week!",
                },
            )
            await step(
                "coach",
                "feedback_post_unassigned_403",
                "POST",
                "/api/coach/feedback",
                user_key="coach_1",
                body={
                    "memberId": SEED_USERS["member_3"]["sub"],
                    "reply": "Not my member",
                },
            )
            await step("coach", "metrics_coach2", "GET", "/api/coach/metrics", user_key="coach_2")
            await step(
                "coach",
                "member_reports_ok",
                "GET",
                f"/api/coach/members/{SEED_USERS['member_1']['sub']}/reports",
                user_key="coach_1",
            )
            await step(
                "coach",
                "member_reports_unassigned_403",
                "GET",
                f"/api/coach/members/{SEED_USERS['member_3']['sub']}/reports",
                user_key="coach_1",
            )

            # Group: store (5.4)
            recorded_date = await reset_db("store")
            await step("store", "products_public", "GET", "/api/store/products")
            await step(
                "store",
                "recommendations",
                "POST",
                "/api/store/recommendations",
                user_key="member_1",
                body={
                    "userId": SEED_USERS["member_1"]["sub"],
                    "profile": {
                        "primaryGoal": "Improve nutrition and consistency",
                        "experienceLevel": "beginner",
                        "timeAvailability": "20 minutes",
                        "dietaryPreferences": ["high-protein"],
                    },
                },
            )
            await step(
                "store",
                "recommendations_unauth_401",
                "POST",
                "/api/store/recommendations",
                body={
                    "userId": SEED_USERS["member_1"]["sub"],
                    "profile": {"primaryGoal": "consistency"},
                },
            )
            await step("store", "coach_feedback_my", "GET", "/api/store/coach-feedback/my", user_key="member_1")
            await step(
                "store",
                "coach_feedback_post",
                "POST",
                "/api/store/coach-feedback",
                user_key="member_1",
                body={
                    "productId": "90000000-0000-4000-8000-000000000002",
                    "topic": "Deadlift macro recovery plan",
                    "context": "High fatigue after heavy lower days",
                    "preferredOutcome": "Protein and calorie guidance",
                },
            )
            await step(
                "store",
                "coach_feedback_non_coach_400",
                "POST",
                "/api/store/coach-feedback",
                user_key="member_1",
                body={
                    "productId": "90000000-0000-4000-8000-000000000001",
                    "topic": "Deadlift hip hinge check",
                },
            )
            await step(
                "store",
                "coach_feedback_short_topic_400",
                "POST",
                "/api/store/coach-feedback",
                user_key="member_1",
                body={
                    "productId": "90000000-0000-4000-8000-000000000002",
                    "topic": "hi",
                },
            )

            # Group: auth_401 (5.6 - unauthenticated 401 parity across every authenticated Node route group)
            recorded_date = await reset_db("auth_401")
            await step("auth_401", "auth_me_unauth_401", "GET", "/api/auth/me")
            await step("auth_401", "platform_context_unauth_401", "GET", "/api/platform/context")
            await step("auth_401", "user_api_keys_unauth_401", "GET", "/api/user/api-keys")
            await step("auth_401", "admin_agentops_unauth_401", "GET", "/api/admin/agentops/runs")
            await step(
                "auth_401",
                "challenges_checkin_unauth_401",
                "POST",
                "/api/challenges/check-in",
                body={"status": "COMPLETED"},
            )
            await step("auth_401", "community_feed_unauth_401", "GET", "/api/community/feed")
            await step("auth_401", "nutrition_today_unauth_401", "GET", "/api/nutrition/today")
            await step("auth_401", "workouts_exercise_media_unauth_401", "GET", "/api/workouts/exercise-media")
            await step("auth_401", "health_vitals_summary_unauth_401", "GET", "/api/health/vitals-summary")
            await step("auth_401", "member_dashboard_unauth_401", "GET", "/api/member/dashboard")
            await step("auth_401", "reports_overview_unauth_401", "GET", "/api/reports/overview")
            await step("auth_401", "coach_roster_unauth_401", "GET", "/api/coach/roster")
            await step("auth_401", "store_my_feedback_unauth_401", "GET", "/api/store/coach-feedback/my")

            # Group: workouts_rpe (5.7 - rpeRating string & numeric parity + unvalidated feedback parity)
            recorded_date = await reset_db("workouts_rpe")
            await step(
                "workouts_rpe",
                "post_rpe_string",
                "POST",
                "/api/workouts",
                user_key="member_1",
                date_sensitive_fields=["startedAt", "completedAt"],
                body={
                    "sessionId": "golden-rpe-string",
                    "startedAt": f"{today_str}T18:00:00.000Z",
                    "completedAt": f"{today_str}T18:22:00.000Z",
                    "totalDurationMinutes": 22,
                    "completedExercises": 4,
                    "totalExercises": 4,
                    "feedback": "TOO_HARD",
                    "rpeRating": "Too Hard",
                },
            )
            await step(
                "workouts_rpe",
                "post_rpe_numeric",
                "POST",
                "/api/workouts",
                user_key="member_1",
                date_sensitive_fields=["startedAt", "completedAt"],
                body={
                    "sessionId": "golden-rpe-numeric",
                    "startedAt": f"{today_str}T19:00:00.000Z",
                    "completedAt": f"{today_str}T19:28:00.000Z",
                    "totalDurationMinutes": 28,
                    "completedExercises": 5,
                    "totalExercises": 5,
                    "feedback": "CUSTOM_NOTE",
                    "rpeRating": 7,
                },
            )
            await step("workouts_rpe", "today_rpe_types", "GET", "/api/workouts/today", user_key="member_1")

            # Group: audit_coach (audit.1 - float calorieAdjustmentKcal parity)
            recorded_date = await reset_db("audit_coach")
            await step(
                "audit_coach",
                "feedback_float_calories",
                "POST",
                "/api/coach/feedback",
                user_key="coach_1",
                body={
                    "memberId": "30000000-0000-4000-8000-000000000001",
                    "feedbackText": "Smooth calorie adjustment check.",
                    "category": "Weekly Check-in",
                    "calorieAdjustmentKcal": 125.5,
                },
            )

            # Group: audit_auth (audit.2 - missing required OAuth params return 400 before 503)
            recorded_date = await reset_db("audit_auth")
            await step(
                "audit_auth",
                "google_callback_missing_400",
                "POST",
                "/api/auth/google/callback",
                body={},
            )

            # Group: 6a_agents (POST /api/agents/respond — blank LLM keys fallback + edges)
            recorded_date = await reset_db("6a_agents")
            long_prompt = "Build a realistic routine for busy weekdays " * 16  # 704 chars (> 500 cap)
            emoji_boundary_prompt = ("a" * 498) + "💪🏽🥗🔥"
            await step(
                "6a_agents",
                "meal_planner_valid",
                "POST",
                "/api/agents/respond",
                user_key="member_1",
                body={"agentType": "MEAL_PLANNER", "prompt": "High protein vegan meals for 30 minute lunches"},
            )
            await step(
                "6a_agents",
                "habit_coach_valid",
                "POST",
                "/api/agents/respond",
                user_key="member_1",
                body={"agentType": "HABIT_COACH", "prompt": "I keep skipping evening workouts when tired"},
            )
            await step(
                "6a_agents",
                "community_guide_valid",
                "POST",
                "/api/agents/respond",
                user_key="member_1",
                body={"agentType": "COMMUNITY_GUIDE", "prompt": "How can I share small wins around sleep and mobility?"},
            )
            await step(
                "6a_agents",
                "prompt_truncated_long",
                "POST",
                "/api/agents/respond",
                user_key="member_1",
                body={"agentType": "HABIT_COACH", "prompt": long_prompt},
            )
            await step(
                "6a_agents",
                "prompt_unicode_emoji",
                "POST",
                "/api/agents/respond",
                user_key="member_1",
                body={"agentType": "COMMUNITY_GUIDE", "prompt": "Consistency over perfection! 💪🏽🥗🔥 sleep & strength"},
            )
            await step(
                "6a_agents",
                "prompt_emoji_boundary_500",
                "POST",
                "/api/agents/respond",
                user_key="member_1",
                body={"agentType": "HABIT_COACH", "prompt": emoji_boundary_prompt},
            )
            await step(
                "6a_agents",
                "extra_user_id_and_bad_history",
                "POST",
                "/api/agents/respond",
                user_key="member_1",
                body={
                    "agentType": "MEAL_PLANNER",
                    "prompt": "Quick breakfast ideas",
                    "userId": "30000000-0000-4000-8000-000000000002",
                    "history": [{"role": "evil-role", "content": "ignored"}],
                },
            )
            await step(
                "6a_agents",
                "empty_prompt_400",
                "POST",
                "/api/agents/respond",
                user_key="member_1",
                body={"agentType": "HABIT_COACH", "prompt": ""},
            )
            await step(
                "6a_agents",
                "whitespace_prompt_400",
                "POST",
                "/api/agents/respond",
                user_key="member_1",
                body={"agentType": "HABIT_COACH", "prompt": "   \t\n  "},
            )
            await step(
                "6a_agents",
                "unknown_agent_400",
                "POST",
                "/api/agents/respond",
                user_key="member_1",
                body={"agentType": "UNKNOWN_AGENT", "prompt": "Hello"},
            )
            await step(
                "6a_agents",
                "missing_fields_400",
                "POST",
                "/api/agents/respond",
                user_key="member_1",
                body={},
            )
            await step(
                "6a_agents",
                "wrong_types_400",
                "POST",
                "/api/agents/respond",
                user_key="member_1",
                body={"agentType": "HABIT_COACH", "prompt": 12345},
            )
            await step(
                "6a_agents",
                "unauth_401",
                "POST",
                "/api/agents/respond",
                body={"agentType": "HABIT_COACH", "prompt": "Hello"},
            )
            await step(
                "6a_agents",
                "bad_auth_401",
                "POST",
                "/api/agents/respond",
                headers={"Authorization": "Bearer invalid-token"},
                body={"agentType": "HABIT_COACH", "prompt": "Hello"},
            )

            # Group: 6a_educator (POST /api/educator — blank LLM keys fallback + truncateToWords edges)
            recorded_date = await reset_db("6a_educator")
            long_question = " ".join(f"word{i}" for i in range(1, 321))  # 320 words (> 250 cap)
            await step(
                "6a_educator",
                "lesson_valid",
                "POST",
                "/api/educator",
                user_key="member_1",
                body={"userQuestion": "How much protein should I eat for muscle recovery and better sleep?"},
            )
            await step(
                "6a_educator",
                "lesson_with_context",
                "POST",
                "/api/educator",
                user_key="member_1",
                body={
                    "userQuestion": "Why do rest days matter for habit consistency?",
                    "threadContext": "Member trained 6 days straight and feels sore",
                },
            )
            await step(
                "6a_educator",
                "lesson_long_over_250_words",
                "POST",
                "/api/educator",
                user_key="member_1",
                body={"userQuestion": long_question},
            )
            await step(
                "6a_educator",
                "myth_correction_valid",
                "POST",
                "/api/educator",
                user_key="member_1",
                body={
                    "communityPostText": "Eating carbs after 6pm guarantees fat gain, that is wrong for everyone.",
                    "threadContext": "Nutrition Q&A thread",
                },
            )
            await step(
                "6a_educator",
                "myth_precedence_and_emoji",
                "POST",
                "/api/educator",
                user_key="member_1",
                body={
                    "communityPostText": "No sleep needed for strength 💪🔥 — myth or fact?",
                    "userQuestion": "Should I lift every day?",
                    "history": [{"role": "invalid", "content": "ignored"}],
                },
            )
            await step(
                "6a_educator",
                "missing_both_400",
                "POST",
                "/api/educator",
                user_key="member_1",
                body={},
            )
            await step(
                "6a_educator",
                "empty_question_400",
                "POST",
                "/api/educator",
                user_key="member_1",
                body={"userQuestion": ""},
            )
            await step(
                "6a_educator",
                "whitespace_question_400",
                "POST",
                "/api/educator",
                user_key="member_1",
                body={"userQuestion": "   \t  "},
            )
            await step(
                "6a_educator",
                "whitespace_post_400",
                "POST",
                "/api/educator",
                user_key="member_1",
                body={"communityPostText": "  \n "},
            )
            await step(
                "6a_educator",
                "wrong_type_context_400",
                "POST",
                "/api/educator",
                user_key="member_1",
                body={"userQuestion": "Valid question", "threadContext": 42},
            )
            await step(
                "6a_educator",
                "wrong_type_question_400",
                "POST",
                "/api/educator",
                user_key="member_1",
                body={"userQuestion": ["bad"]},
            )
            await step(
                "6a_educator",
                "unauth_401",
                "POST",
                "/api/educator",
                body={"userQuestion": "What is protein?"},
            )
            await step(
                "6a_educator",
                "bad_auth_401",
                "POST",
                "/api/educator",
                headers={"Authorization": "Bearer invalid-token"},
                body={"userQuestion": "What is protein?"},
            )

            # Group: 6a_mcp_summary (POST /api/mcp/user-summary)
            recorded_date = await reset_db("6a_mcp_summary")
            many_prefs = [f"Pref-{i:02d}" for i in range(25, 0, -1)]
            await step(
                "6a_mcp_summary",
                "valid_full",
                "POST",
                "/api/mcp/user-summary",
                user_key="member_1",
                body={
                    "profile": {
                        "userId": "30000000-0000-4000-8000-000000000001",
                        "onboardingCompleted": True,
                        "primaryGoal": "  Build   consistency 💪  ",
                        "experienceLevel": "beginner",
                        "dietaryPreferences": ["Vegan", "  ", "  High   Protein  ", *many_prefs],
                        "timeAvailability": "30 min",
                    },
                    "challengeActivity": {
                        "activeChallengeId": "50000000-0000-4000-8000-000000000001",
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
            )
            await step(
                "6a_mcp_summary",
                "valid_minimal_other_user_id",
                "POST",
                "/api/mcp/user-summary",
                user_key="member_1",
                body={
                    "profile": {"userId": "30000000-0000-4000-8000-000000000002"},
                    "history": [{"role": "bad-role", "content": "ignored"}],
                },
            )
            await step(
                "6a_mcp_summary",
                "raw_health_data_blocked_400",
                "POST",
                "/api/mcp/user-summary",
                user_key="member_1",
                body={
                    "profile": {"userId": "30000000-0000-4000-8000-000000000001"},
                    "communityEngagement": {"nested": [{"biometrics": {"hr": 65}}]},
                },
            )
            await step(
                "6a_mcp_summary",
                "missing_profile_400",
                "POST",
                "/api/mcp/user-summary",
                user_key="member_1",
                body={},
            )
            await step(
                "6a_mcp_summary",
                "empty_user_id_400",
                "POST",
                "/api/mcp/user-summary",
                user_key="member_1",
                body={"profile": {"userId": "   "}},
            )
            await step(
                "6a_mcp_summary",
                "wrong_type_profile_400",
                "POST",
                "/api/mcp/user-summary",
                user_key="member_1",
                body={"profile": "not-an-object"},
            )
            await step(
                "6a_mcp_summary",
                "wrong_type_user_id_400",
                "POST",
                "/api/mcp/user-summary",
                user_key="member_1",
                body={"profile": {"userId": 123}},
            )
            await step(
                "6a_mcp_summary",
                "unauth_401",
                "POST",
                "/api/mcp/user-summary",
                body={"profile": {"userId": "30000000-0000-4000-8000-000000000001"}},
            )
            await step(
                "6a_mcp_summary",
                "bad_auth_401",
                "POST",
                "/api/mcp/user-summary",
                headers={"Authorization": "Bearer invalid-token"},
                body={"profile": {"userId": "30000000-0000-4000-8000-000000000001"}},
            )

            # Group: auth_deactivated (C1.4 / C1.6 - deactivated and deleted user tokens)
            recorded_date = await reset_db("auth_deactivated")
            await step(
                "auth_deactivated",
                "deactivated_me_401",
                "GET",
                "/api/auth/me",
                user_key="deactivated_1",
            )
            await step(
                "auth_deactivated",
                "deleted_me_401",
                "GET",
                "/api/auth/me",
                user_key="deleted_1",
            )
            await step(
                "auth_deactivated",
                "deactivated_challenges_optional",
                "GET",
                "/api/challenges",
                user_key="deactivated_1",
            )
            await step(
                "auth_deactivated",
                "deleted_challenges_optional",
                "GET",
                "/api/challenges",
                user_key="deleted_1",
            )

            # Group: c2a_challenge_join (C2A.1 - challenge join & leave)
            recorded_date = await reset_db("c2a_challenge_join")
            active_challenge_id = "50000000-0000-4000-8000-000000000001"
            inactive_challenge_id = "50000000-0000-4000-8000-000000000002"
            missing_challenge_id = "99999999-0000-4000-8000-000000000099"
            await step("c2a_challenge_join", "join_new_member4", "POST", f"/api/challenges/{active_challenge_id}/join", user_key="member_4")
            await step("c2a_challenge_join", "join_twice_idempotent", "POST", f"/api/challenges/{active_challenge_id}/join", user_key="member_4")
            await step("c2a_challenge_join", "leave_member4_204", "DELETE", f"/api/challenges/{active_challenge_id}/join", user_key="member_4")
            await step("c2a_challenge_join", "leave_twice_204", "DELETE", f"/api/challenges/{active_challenge_id}/join", user_key="member_4")
            await step("c2a_challenge_join", "rejoin_after_dropped", "POST", f"/api/challenges/{active_challenge_id}/join", user_key="member_4")
            await step("c2a_challenge_join", "join_unknown_key_ignored", "POST", f"/api/challenges/{active_challenge_id}/join", user_key="member_4", body={"extra": True})
            await step("c2a_challenge_join", "join_invalid_uuid_400", "POST", "/api/challenges/not-a-uuid/join", user_key="member_4")
            await step("c2a_challenge_join", "join_not_found_404", "POST", f"/api/challenges/{missing_challenge_id}/join", user_key="member_4")
            await step("c2a_challenge_join", "join_inactive_404", "POST", f"/api/challenges/{inactive_challenge_id}/join", user_key="member_4")
            await step("c2a_challenge_join", "leave_invalid_uuid_400", "DELETE", "/api/challenges/not-a-uuid/join", user_key="member_4")
            await step("c2a_challenge_join", "leave_not_found_204", "DELETE", f"/api/challenges/{missing_challenge_id}/join", user_key="member_4")
            await step("c2a_challenge_join", "join_no_auth_401", "POST", f"/api/challenges/{active_challenge_id}/join")
            await step("c2a_challenge_join", "join_bad_auth_401", "POST", f"/api/challenges/{active_challenge_id}/join", headers={"Authorization": "Bearer invalid-token"})
            await step("c2a_challenge_join", "join_deactivated_401", "POST", f"/api/challenges/{active_challenge_id}/join", user_key="deactivated_1")
            await step("c2a_challenge_join", "leave_no_auth_401", "DELETE", f"/api/challenges/{active_challenge_id}/join")
            await step("c2a_challenge_join", "leave_bad_auth_401", "DELETE", f"/api/challenges/{active_challenge_id}/join", headers={"Authorization": "Bearer invalid-token"})
            await step("c2a_challenge_join", "leave_deactivated_401", "DELETE", f"/api/challenges/{active_challenge_id}/join", user_key="deactivated_1")

            # Group: c2a_checkins (C2A.1 - daily wellness check-ins)
            recorded_date = await reset_db("c2a_checkins")
            d_today = recorded_date
            d_m35 = (d_today - dt.timedelta(days=35)).isoformat()
            d_m10 = (d_today - dt.timedelta(days=10)).isoformat()
            d_m365 = (d_today - dt.timedelta(days=365)).isoformat()
            d_m366 = (d_today - dt.timedelta(days=366)).isoformat()
            d_m364 = (d_today - dt.timedelta(days=364)).isoformat()
            d_plus1 = (d_today + dt.timedelta(days=1)).isoformat()
            d_plus5 = (d_today + dt.timedelta(days=5)).isoformat()
            await step("c2a_checkins", "get_empty_member4", "GET", "/api/check-ins", user_key="member_4", date_sensitive_fields=["today"])
            await step("c2a_checkins", "get_seeded_default_ci1", "GET", "/api/check-ins", user_key="c2a_ci_1", date_sensitive_fields=["today", "entryDate", "checkInDate"])
            await step("c2a_checkins", "get_from_only", "GET", "/api/check-ins", user_key="c2a_ci_1", query={"from": d_m35}, date_sensitive_fields=["from", "today", "entryDate", "checkInDate"])
            await step("c2a_checkins", "get_to_only", "GET", "/api/check-ins", user_key="c2a_ci_1", query={"to": d_m10}, date_sensitive_fields=["to", "today", "entryDate", "checkInDate"])
            await step("c2a_checkins", "get_from_gt_to_400", "GET", "/api/check-ins", user_key="c2a_ci_1", query={"from": d_today.isoformat(), "to": d_m10}, date_sensitive_fields=["from", "to"])
            await step("c2a_checkins", "get_span_365_days_ok", "GET", "/api/check-ins", user_key="c2a_ci_1", query={"from": d_m364, "to": d_today.isoformat()}, date_sensitive_fields=["from", "to", "today", "entryDate", "checkInDate"])
            await step("c2a_checkins", "get_span_366_days_ok", "GET", "/api/check-ins", user_key="c2a_ci_1", query={"from": d_m365, "to": d_today.isoformat()}, date_sensitive_fields=["from", "to", "today", "entryDate", "checkInDate"])
            await step("c2a_checkins", "get_span_367_days_400", "GET", "/api/check-ins", user_key="c2a_ci_1", query={"from": d_m366, "to": d_today.isoformat()}, date_sensitive_fields=["from", "to"])
            await step("c2a_checkins", "get_malformed_date_400", "GET", "/api/check-ins", user_key="c2a_ci_1", query={"from": "not-a-date"})
            await step("c2a_checkins", "get_impossible_date_400", "GET", "/api/check-ins", user_key="c2a_ci_1", query={"from": "2026-02-30"})
            await step("c2a_checkins", "get_future_dates_ok", "GET", "/api/check-ins", user_key="c2a_ci_1", query={"from": d_plus1, "to": d_plus5}, date_sensitive_fields=["from", "to", "today"])
            await step("c2a_checkins", "get_no_auth_401", "GET", "/api/check-ins")
            await step("c2a_checkins", "get_bad_auth_401", "GET", "/api/check-ins", headers={"Authorization": "Bearer invalid-token"})
            await step("c2a_checkins", "get_deactivated_401", "GET", "/api/check-ins", user_key="deactivated_1")
            valid_ci = {
                "mood": "HAPPY",
                "waterIntakeMl": 2200,
                "physicalActivity": True,
                "healthyEating": True,
                "sleepQuality": False,
                "mindfulness": True,
                "consistency": "COMPLETED",
                "reflection": "  Strong focus today! \U0001f4aa  ",
            }
            await step("c2a_checkins", "post_valid_ci1_today", "POST", "/api/check-ins", user_key="c2a_ci_1", body=valid_ci, date_sensitive_fields=["checkInDate", "entryDate"])
            await step("c2a_checkins", "post_duplicate_today_409", "POST", "/api/check-ins", user_key="c2a_ci_1", body=valid_ci)
            await step("c2a_checkins", "get_after_post_ci1", "GET", "/api/check-ins", user_key="c2a_ci_1", date_sensitive_fields=["today", "entryDate", "checkInDate"])
            await step("c2a_checkins", "post_mood_energetic_water_0", "POST", "/api/check-ins", user_key="member_4", body={**valid_ci, "mood": "ENERGETIC", "waterIntakeMl": 0, "consistency": "PARTIAL", "reflection": "   "}, date_sensitive_fields=["checkInDate", "entryDate"])
            await step("c2a_checkins", "post_mood_neutral_water_20000", "POST", "/api/check-ins", user_key="member_3", body={**valid_ci, "mood": "NEUTRAL", "waterIntakeMl": 20000, "consistency": "SKIPPED", "reflection": "x" * 500}, date_sensitive_fields=["checkInDate", "entryDate"])
            await step("c2a_checkins", "post_mood_stressed", "POST", "/api/check-ins", user_key="member_2", body={**valid_ci, "mood": "STRESSED", "unknownKey": "ignored"}, date_sensitive_fields=["checkInDate", "entryDate"])
            await step("c2a_checkins", "post_mood_tired_no_reflection", "POST", "/api/check-ins", user_key="member_1", body={k: v for k, v in {**valid_ci, "mood": "TIRED"}.items() if k != "reflection"}, date_sensitive_fields=["checkInDate", "entryDate"])
            await step("c2a_checkins", "post_mood_low", "POST", "/api/check-ins", user_key="coach_1", body={**valid_ci, "mood": "LOW", "reflection": ""}, date_sensitive_fields=["checkInDate", "entryDate"])
            await step("c2a_checkins", "post_invalid_mood_400", "POST", "/api/check-ins", user_key="coach_2", body={**valid_ci, "mood": "AMAZING"})
            await step("c2a_checkins", "post_lowercase_mood_400", "POST", "/api/check-ins", user_key="coach_2", body={**valid_ci, "mood": "happy"})
            await step("c2a_checkins", "post_water_20001_400", "POST", "/api/check-ins", user_key="coach_2", body={**valid_ci, "waterIntakeMl": 20001})
            await step("c2a_checkins", "post_water_negative_400", "POST", "/api/check-ins", user_key="coach_2", body={**valid_ci, "waterIntakeMl": -1})
            await step("c2a_checkins", "post_water_float_400", "POST", "/api/check-ins", user_key="coach_2", body={**valid_ci, "waterIntakeMl": 1.5})
            await step("c2a_checkins", "post_water_string_400", "POST", "/api/check-ins", user_key="coach_2", body={**valid_ci, "waterIntakeMl": "100"})
            await step("c2a_checkins", "post_reflection_501_400", "POST", "/api/check-ins", user_key="coach_2", body={**valid_ci, "reflection": "x" * 501})
            await step("c2a_checkins", "post_reflection_null_400", "POST", "/api/check-ins", user_key="coach_2", body={**valid_ci, "reflection": None})
            await step("c2a_checkins", "post_missing_habits_400", "POST", "/api/check-ins", user_key="coach_2", body={"mood": "HAPPY", "waterIntakeMl": 500, "consistency": "COMPLETED"})
            await step("c2a_checkins", "post_empty_body_400", "POST", "/api/check-ins", user_key="coach_2", body={})
            await step("c2a_checkins", "post_no_auth_401", "POST", "/api/check-ins", body=valid_ci)
            await step("c2a_checkins", "post_bad_auth_401", "POST", "/api/check-ins", headers={"Authorization": "Bearer invalid-token"}, body=valid_ci)
            await step("c2a_checkins", "post_deactivated_401", "POST", "/api/check-ins", user_key="deactivated_1", body=valid_ci)

            # Group: c2a_user_settings (C2A.1 - GET & PATCH /api/user/settings)
            recorded_date = await reset_db("c2a_user_settings")
            await step("c2a_user_settings", "get_default_no_notif_row_member4", "GET", "/api/user/settings", user_key="member_4")
            await step("c2a_user_settings", "get_no_auth_401", "GET", "/api/user/settings")
            await step("c2a_user_settings", "get_bad_auth_401", "GET", "/api/user/settings", headers={"Authorization": "Bearer invalid-token"})
            await step("c2a_user_settings", "get_deactivated_401", "GET", "/api/user/settings", user_key="deactivated_1")
            await step("c2a_user_settings", "patch_empty_body_member4", "PATCH", "/api/user/settings", user_key="member_4", body={})
            await step("c2a_user_settings", "patch_display_name_80_emoji", "PATCH", "/api/user/settings", user_key="member_4", body={"displayName": "  " + ("A" * 77) + " \U0001f4aa  "})
            await step("c2a_user_settings", "patch_display_name_empty_400", "PATCH", "/api/user/settings", user_key="member_4", body={"displayName": "   "})
            await step("c2a_user_settings", "patch_display_name_81_400", "PATCH", "/api/user/settings", user_key="member_4", body={"displayName": "A" * 81})
            await step("c2a_user_settings", "patch_display_name_null_400", "PATCH", "/api/user/settings", user_key="member_4", body={"displayName": None})
            await step("c2a_user_settings", "patch_age_13", "PATCH", "/api/user/settings", user_key="member_4", body={"age": 13})
            await step("c2a_user_settings", "patch_age_120", "PATCH", "/api/user/settings", user_key="member_4", body={"age": 120})
            await step("c2a_user_settings", "patch_age_12_400", "PATCH", "/api/user/settings", user_key="member_4", body={"age": 12})
            await step("c2a_user_settings", "patch_age_121_400", "PATCH", "/api/user/settings", user_key="member_4", body={"age": 121})
            await step("c2a_user_settings", "patch_age_float_400", "PATCH", "/api/user/settings", user_key="member_4", body={"age": 25.5})
            await step("c2a_user_settings", "patch_age_str_400", "PATCH", "/api/user/settings", user_key="member_4", body={"age": "25"})
            await step("c2a_user_settings", "patch_age_null", "PATCH", "/api/user/settings", user_key="member_4", body={"age": None})
            await step("c2a_user_settings", "patch_avatar_https", "PATCH", "/api/user/settings", user_key="member_4", body={"avatarUrl": "https://cdn.example.com/avatar.png"})
            await step("c2a_user_settings", "patch_avatar_https_2050_chars", "PATCH", "/api/user/settings", user_key="member_4", body={"avatarUrl": "https://cdn.example.com/" + ("a" * 2030)})
            await step("c2a_user_settings", "patch_avatar_http_400", "PATCH", "/api/user/settings", user_key="member_4", body={"avatarUrl": "http://cdn.example.com/avatar.png"})
            await step("c2a_user_settings", "patch_avatar_js_400", "PATCH", "/api/user/settings", user_key="member_4", body={"avatarUrl": "javascript:alert(1)"})
            await step("c2a_user_settings", "patch_avatar_null", "PATCH", "/api/user/settings", user_key="member_4", body={"avatarUrl": None})
            await step("c2a_user_settings", "patch_text_fields_120", "PATCH", "/api/user/settings", user_key="member_4", body={"primaryGoal": "g" * 120, "experienceLevel": "e" * 120, "activityLevel": "a" * 120, "timeAvailability": "t" * 120})
            await step("c2a_user_settings", "patch_text_field_121_400", "PATCH", "/api/user/settings", user_key="member_4", body={"primaryGoal": "g" * 121})
            await step("c2a_user_settings", "patch_text_fields_null", "PATCH", "/api/user/settings", user_key="member_4", body={"primaryGoal": None, "experienceLevel": None, "activityLevel": None, "timeAvailability": None})
            await step("c2a_user_settings", "patch_lists_20_items", "PATCH", "/api/user/settings", user_key="member_4", body={"dietaryPreferences": [f"diet-{i}" for i in range(20)], "wellnessInterests": ["  sleep  ", "", "sleep", "x" * 50]})
            await step("c2a_user_settings", "patch_lists_21_items_400", "PATCH", "/api/user/settings", user_key="member_4", body={"dietaryPreferences": [f"d{i}" for i in range(21)]})
            await step("c2a_user_settings", "patch_lists_item_51_400", "PATCH", "/api/user/settings", user_key="member_4", body={"wellnessInterests": ["w" * 51]})
            await step("c2a_user_settings", "patch_bool_prefs", "PATCH", "/api/user/settings", user_key="member_4", body={"shareHealthData": True, "personalizedRecommendations": False})
            await step("c2a_user_settings", "patch_bool_pref_invalid_400", "PATCH", "/api/user/settings", user_key="member_4", body={"shareHealthData": "yes"})
            await step("c2a_user_settings", "patch_notifications_all_7", "PATCH", "/api/user/settings", user_key="member_4", body={"notifications": {"dailyCheckInReminder": True, "weeklyReflection": True, "communityReplies": False, "emailNotifications": False, "pushNotifications": True, "challengeUpdates": False, "aiRecommendations": False}})
            await step("c2a_user_settings", "patch_notifications_partial", "PATCH", "/api/user/settings", user_key="member_4", body={"notifications": {"pushNotifications": False}})
            await step("c2a_user_settings", "patch_notifications_unknown_key_400", "PATCH", "/api/user/settings", user_key="member_4", body={"notifications": {"bogusKey": True}})
            await step("c2a_user_settings", "patch_notifications_non_bool_400", "PATCH", "/api/user/settings", user_key="member_4", body={"notifications": {"pushNotifications": "true"}})
            await step("c2a_user_settings", "patch_email_duplicate_409", "PATCH", "/api/user/settings", user_key="member_4", body={"email": "member1@seed.steadyai.test"})
            await step("c2a_user_settings", "patch_email_same_case_ws", "PATCH", "/api/user/settings", user_key="member_4", body={"email": "  MEMBER4@seed.steadyai.test  "})
            await step("c2a_user_settings", "patch_email_invalid_400", "PATCH", "/api/user/settings", user_key="member_4", body={"email": "not-an-email"})
            await step("c2a_user_settings", "patch_unknown_top_key", "PATCH", "/api/user/settings", user_key="member_4", body={"unknownExtra": 123, "displayName": "Member Four Updated"})
            await step("c2a_user_settings", "patch_no_auth_401", "PATCH", "/api/user/settings", body={"displayName": "Anon"})
            await step("c2a_user_settings", "patch_bad_auth_401", "PATCH", "/api/user/settings", headers={"Authorization": "Bearer invalid-token"}, body={"displayName": "Bad"})
            await step("c2a_user_settings", "patch_deactivated_401", "PATCH", "/api/user/settings", user_key="deactivated_1", body={"displayName": "Ghost"})
            await step("c2a_user_settings", "get_after_patch_member4", "GET", "/api/user/settings", user_key="member_4")

            # Group: c2a_user_password (C2A.1 - keep <= 4 calls per user so 5/min limiter in Python passes)
            recorded_date = await reset_db("c2a_user_password")
            await step("c2a_user_password", "no_auth_401", "POST", "/api/user/password", body={"currentPassword": "SteadyPass123!", "newPassword": "NewStrongPass99!"})
            await step("c2a_user_password", "bad_auth_401", "POST", "/api/user/password", headers={"Authorization": "Bearer invalid-token"}, body={"currentPassword": "SteadyPass123!", "newPassword": "NewStrongPass99!"})
            await step("c2a_user_password", "deactivated_401", "POST", "/api/user/password", user_key="deactivated_1", body={"currentPassword": "SteadyPass123!", "newPassword": "NewStrongPass99!"})
            await step("c2a_user_password", "oauth_no_hash_409", "POST", "/api/user/password", user_key="c2a_nopw_1", body={"currentPassword": "SteadyPass123!", "newPassword": "NewStrongPass99!"})
            await step("c2a_user_password", "missing_fields_400", "POST", "/api/user/password", user_key="member_4", body={})
            await step("c2a_user_password", "wrong_current_400", "POST", "/api/user/password", user_key="member_4", body={"currentPassword": "WrongPassword!", "newPassword": "NewStrongPass99!"})
            await step("c2a_user_password", "new_7_chars_400", "POST", "/api/user/password", user_key="member_4", body={"currentPassword": "SteadyPass123!", "newPassword": "1234567"})
            await step("c2a_user_password", "new_129_chars_400", "POST", "/api/user/password", user_key="member_4", body={"currentPassword": "SteadyPass123!", "newPassword": "x" * 129})
            await step("c2a_user_password", "new_8_chars_200", "POST", "/api/user/password", user_key="c2a_pw_1", body={"currentPassword": "SteadyPass123!", "newPassword": "12345678"})
            await step("c2a_user_password", "new_128_chars_200", "POST", "/api/user/password", user_key="c2a_pw_1", body={"currentPassword": "12345678", "newPassword": "x" * 128})
            await step("c2a_user_password", "new_same_as_current_200", "POST", "/api/user/password", user_key="c2a_pw_1", body={"currentPassword": "x" * 128, "newPassword": "x" * 128})
            await step("c2a_user_password", "change_to_new_200", "POST", "/api/user/password", user_key="c2a_pw_1", body={"currentPassword": "x" * 128, "newPassword": "NewStrongPass99!"})
            await step("c2a_user_password", "login_old_401", "POST", "/api/auth/login", body={"email": "c2apw@seed.steadyai.test", "password": "SteadyPass123!"})
            await step("c2a_user_password", "login_new_200", "POST", "/api/auth/login", body={"email": "c2apw@seed.steadyai.test", "password": "NewStrongPass99!"})

            # Group: c2a_user_delete (C2A.1 - account deletion + follow-ups)
            recorded_date = await reset_db("c2a_user_delete")
            await step("c2a_user_delete", "no_auth_401", "POST", "/api/user/account/delete", body={"confirmation": "DELETE MY ACCOUNT"})
            await step("c2a_user_delete", "bad_auth_401", "POST", "/api/user/account/delete", headers={"Authorization": "Bearer invalid-token"}, body={"confirmation": "DELETE MY ACCOUNT"})
            await step("c2a_user_delete", "deactivated_401", "POST", "/api/user/account/delete", user_key="deactivated_1", body={"confirmation": "DELETE MY ACCOUNT"})
            await step("c2a_user_delete", "missing_confirm_400", "POST", "/api/user/account/delete", user_key="c2a_del_1", body={})
            await step("c2a_user_delete", "lowercase_confirm_400", "POST", "/api/user/account/delete", user_key="c2a_del_1", body={"confirmation": "delete my account"})
            await step("c2a_user_delete", "wrong_confirm_400", "POST", "/api/user/account/delete", user_key="c2a_del_1", body={"confirmation": "DELETE"})
            await step("c2a_user_delete", "correct_delete_200", "POST", "/api/user/account/delete", user_key="c2a_del_1", body={"confirmation": "DELETE MY ACCOUNT"})
            await step("c2a_user_delete", "me_after_delete_401", "GET", "/api/auth/me", user_key="c2a_del_1")
            await step("c2a_user_delete", "login_after_delete_401", "POST", "/api/auth/login", body={"email": "c2adel@seed.steadyai.test", "password": "SteadyPass123!"})

            # Group: c2b_store_product_detail (C2B.1 - public GET /api/store/products/:id)
            p1 = "90000000-0000-4000-8000-000000000001"
            p2 = "90000000-0000-4000-8000-000000000002"
            p_inactive = "90000000-0000-4000-8000-000000000003"
            p_missing = "99999999-0000-4000-8000-000000000099"
            recorded_date = await reset_db("c2b_store_product_detail")
            await step("c2b_store_product_detail", "get_p1_public", "GET", f"/api/store/products/{p1}")
            await step("c2b_store_product_detail", "get_p2_public", "GET", f"/api/store/products/{p2}")
            await step("c2b_store_product_detail", "get_inactive_404", "GET", f"/api/store/products/{p_inactive}")
            await step("c2b_store_product_detail", "get_missing_404", "GET", f"/api/store/products/{p_missing}")

            # Group: c2b_store_cart (C2B.1 - GET/POST/PATCH/DELETE /api/store/cart)
            recorded_date = await reset_db("c2b_store_cart")
            await step("c2b_store_cart", "get_empty_member4", "GET", "/api/store/cart", user_key="member_4")
            await step("c2b_store_cart", "get_seeded_c2b1_filters_inactive", "GET", "/api/store/cart", user_key="c2b_1")
            await step("c2b_store_cart", "get_no_auth_401", "GET", "/api/store/cart")
            await step("c2b_store_cart", "get_bad_auth_401", "GET", "/api/store/cart", headers={"Authorization": "Bearer invalid-token"})
            await step("c2b_store_cart", "get_deactivated_401", "GET", "/api/store/cart", user_key="deactivated_1")
            await step("c2b_store_cart", "post_default_qty_member4", "POST", "/api/store/cart", user_key="member_4", body={"productId": p1})
            await step("c2b_store_cart", "post_null_qty_defaults_1", "POST", "/api/store/cart", user_key="member_4", body={"productId": p1, "quantity": None})
            await step("c2b_store_cart", "post_qty_1_unknown_extra", "POST", "/api/store/cart", user_key="member_4", body={"productId": p1, "quantity": 1, "priceCents": 1, "extra": True})
            await step("c2b_store_cart", "post_qty_over_20_cumulative_400", "POST", "/api/store/cart", user_key="member_4", body={"productId": p1, "quantity": 18})
            await step("c2b_store_cart", "post_qty_20_exact_member4", "POST", "/api/store/cart", user_key="member_4", body={"productId": p2, "quantity": 20})
            await step("c2b_store_cart", "post_qty_0_400", "POST", "/api/store/cart", user_key="member_4", body={"productId": p1, "quantity": 0})
            await step("c2b_store_cart", "post_qty_21_400", "POST", "/api/store/cart", user_key="member_4", body={"productId": p1, "quantity": 21})
            await step("c2b_store_cart", "post_qty_neg_400", "POST", "/api/store/cart", user_key="member_4", body={"productId": p1, "quantity": -1})
            await step("c2b_store_cart", "post_qty_float_400", "POST", "/api/store/cart", user_key="member_4", body={"productId": p1, "quantity": 1.5})
            await step("c2b_store_cart", "post_qty_str_400", "POST", "/api/store/cart", user_key="member_4", body={"productId": p1, "quantity": "2"})
            await step("c2b_store_cart", "post_missing_product_id_400", "POST", "/api/store/cart", user_key="member_4", body={})
            await step("c2b_store_cart", "post_null_product_id_400", "POST", "/api/store/cart", user_key="member_4", body={"productId": None})
            await step("c2b_store_cart", "post_num_product_id_400", "POST", "/api/store/cart", user_key="member_4", body={"productId": 123})
            await step("c2b_store_cart", "post_inactive_product_404", "POST", "/api/store/cart", user_key="member_4", body={"productId": p_inactive, "quantity": 1})
            await step("c2b_store_cart", "post_missing_product_404", "POST", "/api/store/cart", user_key="member_4", body={"productId": p_missing, "quantity": 1})
            await step("c2b_store_cart", "post_no_auth_401", "POST", "/api/store/cart", body={"productId": p1})
            await step("c2b_store_cart", "post_bad_auth_401", "POST", "/api/store/cart", headers={"Authorization": "Bearer invalid-token"}, body={"productId": p1})
            await step("c2b_store_cart", "post_deactivated_401", "POST", "/api/store/cart", user_key="deactivated_1", body={"productId": p1})
            await step("c2b_store_cart", "patch_qty_1_member4", "PATCH", f"/api/store/cart/{p1}", user_key="member_4", body={"quantity": 1})
            await step("c2b_store_cart", "patch_qty_20_unknown_extra", "PATCH", f"/api/store/cart/{p1}", user_key="member_4", body={"quantity": 20, "extra": True})
            await step("c2b_store_cart", "patch_qty_0_400", "PATCH", f"/api/store/cart/{p1}", user_key="member_4", body={"quantity": 0})
            await step("c2b_store_cart", "patch_qty_21_400", "PATCH", f"/api/store/cart/{p1}", user_key="member_4", body={"quantity": 21})
            await step("c2b_store_cart", "patch_qty_neg_400", "PATCH", f"/api/store/cart/{p1}", user_key="member_4", body={"quantity": -1})
            await step("c2b_store_cart", "patch_qty_float_400", "PATCH", f"/api/store/cart/{p1}", user_key="member_4", body={"quantity": 1.5})
            await step("c2b_store_cart", "patch_qty_str_400", "PATCH", f"/api/store/cart/{p1}", user_key="member_4", body={"quantity": "2"})
            await step("c2b_store_cart", "patch_missing_qty_400", "PATCH", f"/api/store/cart/{p1}", user_key="member_4", body={})
            await step("c2b_store_cart", "patch_null_qty_400", "PATCH", f"/api/store/cart/{p1}", user_key="member_4", body={"quantity": None})
            await step("c2b_store_cart", "patch_not_in_cart_404", "PATCH", f"/api/store/cart/{p_missing}", user_key="member_4", body={"quantity": 1})
            await step("c2b_store_cart", "patch_no_auth_401", "PATCH", f"/api/store/cart/{p1}", body={"quantity": 1})
            await step("c2b_store_cart", "patch_bad_auth_401", "PATCH", f"/api/store/cart/{p1}", headers={"Authorization": "Bearer invalid-token"}, body={"quantity": 1})
            await step("c2b_store_cart", "patch_deactivated_401", "PATCH", f"/api/store/cart/{p1}", user_key="deactivated_1", body={"quantity": 1})
            await step("c2b_store_cart", "delete_existing_204", "DELETE", f"/api/store/cart/{p1}", user_key="member_4")
            await step("c2b_store_cart", "delete_twice_204", "DELETE", f"/api/store/cart/{p1}", user_key="member_4")
            await step("c2b_store_cart", "delete_missing_uuid_204", "DELETE", f"/api/store/cart/{p_missing}", user_key="member_4")
            await step("c2b_store_cart", "delete_no_auth_401", "DELETE", f"/api/store/cart/{p1}")
            await step("c2b_store_cart", "delete_bad_auth_401", "DELETE", f"/api/store/cart/{p1}", headers={"Authorization": "Bearer invalid-token"})
            await step("c2b_store_cart", "delete_deactivated_401", "DELETE", f"/api/store/cart/{p1}", user_key="deactivated_1")

            # Group: c2b_store_wishlist (C2B.1 - GET/POST/DELETE /api/store/wishlist)
            recorded_date = await reset_db("c2b_store_wishlist")
            await step("c2b_store_wishlist", "get_empty_member4", "GET", "/api/store/wishlist", user_key="member_4")
            await step("c2b_store_wishlist", "get_seeded_c2b1_keeps_inactive", "GET", "/api/store/wishlist", user_key="c2b_1")
            await step("c2b_store_wishlist", "get_no_auth_401", "GET", "/api/store/wishlist")
            await step("c2b_store_wishlist", "get_bad_auth_401", "GET", "/api/store/wishlist", headers={"Authorization": "Bearer invalid-token"})
            await step("c2b_store_wishlist", "get_deactivated_401", "GET", "/api/store/wishlist", user_key="deactivated_1")
            await step("c2b_store_wishlist", "post_add_member4", "POST", "/api/store/wishlist", user_key="member_4", body={"productId": p1})
            await step("c2b_store_wishlist", "post_add_repeat_idempotent", "POST", "/api/store/wishlist", user_key="member_4", body={"productId": p1, "extra": True})
            await step("c2b_store_wishlist", "post_inactive_404", "POST", "/api/store/wishlist", user_key="member_4", body={"productId": p_inactive})
            await step("c2b_store_wishlist", "post_missing_uuid_404", "POST", "/api/store/wishlist", user_key="member_4", body={"productId": p_missing})
            await step("c2b_store_wishlist", "post_invalid_uuid_400", "POST", "/api/store/wishlist", user_key="member_4", body={"productId": "not-a-uuid"})
            await step("c2b_store_wishlist", "post_missing_field_400", "POST", "/api/store/wishlist", user_key="member_4", body={})
            await step("c2b_store_wishlist", "post_null_field_400", "POST", "/api/store/wishlist", user_key="member_4", body={"productId": None})
            await step("c2b_store_wishlist", "post_num_field_400", "POST", "/api/store/wishlist", user_key="member_4", body={"productId": 123})
            await step("c2b_store_wishlist", "post_no_auth_401", "POST", "/api/store/wishlist", body={"productId": p1})
            await step("c2b_store_wishlist", "post_bad_auth_401", "POST", "/api/store/wishlist", headers={"Authorization": "Bearer invalid-token"}, body={"productId": p1})
            await step("c2b_store_wishlist", "post_deactivated_401", "POST", "/api/store/wishlist", user_key="deactivated_1", body={"productId": p1})
            await step("c2b_store_wishlist", "delete_existing_204", "DELETE", f"/api/store/wishlist/{p1}", user_key="member_4")
            await step("c2b_store_wishlist", "delete_twice_204", "DELETE", f"/api/store/wishlist/{p1}", user_key="member_4")
            await step("c2b_store_wishlist", "delete_missing_uuid_204", "DELETE", f"/api/store/wishlist/{p_missing}", user_key="member_4")
            await step("c2b_store_wishlist", "delete_no_auth_401", "DELETE", f"/api/store/wishlist/{p1}")
            await step("c2b_store_wishlist", "delete_bad_auth_401", "DELETE", f"/api/store/wishlist/{p1}", headers={"Authorization": "Bearer invalid-token"})
            await step("c2b_store_wishlist", "delete_deactivated_401", "DELETE", f"/api/store/wishlist/{p1}", user_key="deactivated_1")

            # Group: c2b_store_orders (C2B.1 - GET /api/store/orders/my)
            recorded_date = await reset_db("c2b_store_orders")
            await step("c2b_store_orders", "get_empty_member4", "GET", "/api/store/orders/my", user_key="member_4")
            await step("c2b_store_orders", "get_single_member1", "GET", "/api/store/orders/my", user_key="member_1")
            await step("c2b_store_orders", "get_grouped_and_legacy_c2b1", "GET", "/api/store/orders/my", user_key="c2b_1")
            await step("c2b_store_orders", "get_no_auth_401", "GET", "/api/store/orders/my")
            await step("c2b_store_orders", "get_bad_auth_401", "GET", "/api/store/orders/my", headers={"Authorization": "Bearer invalid-token"})
            await step("c2b_store_orders", "get_deactivated_401", "GET", "/api/store/orders/my", user_key="deactivated_1")

            # Group: c2b_store_checkout (C2B.1 - POST /api/store/checkout validation & flow)
            recorded_date = await reset_db("c2b_store_checkout")
            valid_checkout = {
                "customerName": "  Jane Doe  ",
                "customerEmail": "  JANE@Example.COM  ",
                "deliveryAddress": "  100 Main St  ",
                "deliveryCity": "  Austin  ",
                "deliveryPostalCode": "  78701  ",
                "deliveryCountry": "  US  ",
            }
            await step("c2b_store_checkout", "empty_cart_409_member4", "POST", "/api/store/checkout", user_key="member_4", body=valid_checkout)
            await step("c2b_store_checkout", "empty_body_400", "POST", "/api/store/checkout", user_key="c2b_1", body={})
            for missing_key in ("customerName", "customerEmail", "deliveryAddress", "deliveryCity", "deliveryPostalCode", "deliveryCountry"):
                await step(
                    "c2b_store_checkout",
                    f"missing_{missing_key}_400",
                    "POST",
                    "/api/store/checkout",
                    user_key="c2b_1",
                    body={k: v for k, v in valid_checkout.items() if k != missing_key},
                )
            await step("c2b_store_checkout", "whitespace_name_400", "POST", "/api/store/checkout", user_key="c2b_1", body={**valid_checkout, "customerName": "   "})
            await step("c2b_store_checkout", "null_city_400", "POST", "/api/store/checkout", user_key="c2b_1", body={**valid_checkout, "deliveryCity": None})
            await step("c2b_store_checkout", "num_country_400", "POST", "/api/store/checkout", user_key="c2b_1", body={**valid_checkout, "deliveryCountry": 123})
            await step("c2b_store_checkout", "field_161_chars_400", "POST", "/api/store/checkout", user_key="c2b_1", body={**valid_checkout, "deliveryAddress": "A" * 161})
            await step("c2b_store_checkout", "bad_email_400", "POST", "/api/store/checkout", user_key="c2b_1", body={**valid_checkout, "customerEmail": "not-an-email"})
            await step("c2b_store_checkout", "no_auth_401", "POST", "/api/store/checkout", body=valid_checkout)
            await step("c2b_store_checkout", "bad_auth_401", "POST", "/api/store/checkout", headers={"Authorization": "Bearer invalid-token"}, body=valid_checkout)
            await step("c2b_store_checkout", "deactivated_401", "POST", "/api/store/checkout", user_key="deactivated_1", body=valid_checkout)
            await step("c2b_store_checkout", "valid_c2b1_201", "POST", "/api/store/checkout", user_key="c2b_1", body={**valid_checkout, "totalCents": 1, "status": "PAID"}, date_sensitive_fields=["purchasedAt"])
            await step("c2b_store_checkout", "cart_empty_after_checkout_200", "GET", "/api/store/cart", user_key="c2b_1")
            await step("c2b_store_checkout", "second_checkout_409", "POST", "/api/store/checkout", user_key="c2b_1", body=valid_checkout)

            # Group: c2b_store_checkout_bounds (C2B.1 - 160-char delivery fields boundary)
            recorded_date = await reset_db("c2b_store_checkout_bounds")
            await step("c2b_store_checkout_bounds", "add_item_member4", "POST", "/api/store/cart", user_key="member_4", body={"productId": p1, "quantity": 1})
            max_160_checkout = {
                "customerName": "N" * 160,
                "customerEmail": ("a" * 148) + "@example.com",
                "deliveryAddress": "A" * 160,
                "deliveryCity": "C" * 160,
                "deliveryPostalCode": "P" * 160,
                "deliveryCountry": "U" * 160,
            }
            await step("c2b_store_checkout_bounds", "checkout_160_chars_201", "POST", "/api/store/checkout", user_key="member_4", body=max_160_checkout, date_sensitive_fields=["purchasedAt"])

            # Group: 6b_assistant_intents (Phase 6B.1 - intent branches, F22 non-food prompts, guest, validation)
            recorded_date = await reset_db("6b_assistant_intents")
            await step("6b_assistant_intents", "workout_member1_prefs_media", "POST", "/api/assistant/message", user_key="member_1", body={"message": "Give me a 20 min low impact workout"})
            await step("6b_assistant_intents", "workout_yoga_guest", "POST", "/api/assistant/message", body={"message": "gentle yoga stretch routine"})
            await step("6b_assistant_intents", "educator_lesson_p6b1", "POST", "/api/assistant/message", user_key="p6b_1", body={"message": "What does evidence say about protein timing?"})
            await step("6b_assistant_intents", "educator_myth_p6b1", "POST", "/api/assistant/message", user_key="p6b_1", body={"message": "Is it true or false that lifting makes you bulky?"})
            await step("6b_assistant_intents", "meal_catalog_p6b1", "POST", "/api/assistant/message", user_key="p6b_1", body={"message": "low calorie chicken lunch"})
            await step("6b_assistant_intents", "meal_fallback_breakfast_p6b1", "POST", "/api/assistant/message", user_key="p6b_1", body={"message": "healthy breakfast meal idea"})
            await step("6b_assistant_intents", "habit_coach_p6b1", "POST", "/api/assistant/message", user_key="p6b_1", body={"message": "I missed a few check-ins and need consistency help"})
            await step("6b_assistant_intents", "community_guide_p6b1", "POST", "/api/assistant/message", user_key="p6b_1", body={"message": "How should I write a supportive community post?"})
            await step("6b_assistant_intents", "f22_track_progress_p6b1", "POST", "/api/assistant/message", user_key="p6b_1", body={"message": "track my progress"})
            await step("6b_assistant_intents", "f22_save_streak_p6b1", "POST", "/api/assistant/message", user_key="p6b_1", body={"message": "save my streak"})
            await step("6b_assistant_intents", "guest_custom_conv_echo", "POST", "/api/assistant/message", body={"message": "simple habit check-in", "conversationId": "guest-custom-id"})
            await step("6b_assistant_intents", "bad_auth_optional_guest", "POST", "/api/assistant/message", headers={"Authorization": "Bearer invalid-token"}, body={"message": "simple habit check-in"})
            await step("6b_assistant_intents", "deactivated_optional_guest", "POST", "/api/assistant/message", user_key="deactivated_1", body={"message": "simple habit check-in"})
            await step("6b_assistant_intents", "overlong_message_p6b1", "POST", "/api/assistant/message", user_key="p6b_1", body={"message": "habit " * 300})
            await step("6b_assistant_intents", "unknown_extra_keys_p6b1", "POST", "/api/assistant/message", user_key="p6b_1", body={"message": "habit check", "extra": 123, "userId": "30000000-0000-4000-8000-000000000001"})
            await step("6b_assistant_intents", "empty_message_400", "POST", "/api/assistant/message", user_key="member_2", body={"message": ""})
            await step("6b_assistant_intents", "whitespace_message_400", "POST", "/api/assistant/message", user_key="member_2", body={"message": "   \t\n  "})
            await step("6b_assistant_intents", "missing_message_400", "POST", "/api/assistant/message", user_key="member_2", body={})
            await step("6b_assistant_intents", "wrong_type_num_400", "POST", "/api/assistant/message", user_key="member_2", body={"message": 123})
            await step("6b_assistant_intents", "null_message_400", "POST", "/api/assistant/message", user_key="member_2", body={"message": None})

            # Group: 6b_assistant_nutrition (Phase 6B.1 - nutrition log auth & guest)
            recorded_date = await reset_db("6b_assistant_nutrition")
            await step("6b_assistant_nutrition", "known_meal_member1", "POST", "/api/assistant/message", user_key="member_1", body={"message": "Log my lunch: lemon herb chicken salad"}, date_sensitive_fields=["consumedAt"])
            await step("6b_assistant_nutrition", "heuristic_meal_p6b1", "POST", "/api/assistant/message", user_key="p6b_1", body={"message": "I ate a turkey sandwich for lunch"}, date_sensitive_fields=["consumedAt"])
            await step("6b_assistant_nutrition", "guest_401", "POST", "/api/assistant/message", body={"message": "Log my lunch: lemon herb chicken salad"})

            # Group: 6b_assistant_continue (Phase 6B.1 - existing own conversationId continuation)
            recorded_date = await reset_db("6b_assistant_continue")
            await step("6b_assistant_continue", "continue_own_conv_p6b1", "POST", "/api/assistant/message", user_key="p6b_1", body={"message": "quick habit tip", "conversationId": "6b000000-0000-4000-8000-000000000001"})

            # Group: 6b_assistant_history (Phase 6B.1 - GET /api/assistant/history)
            recorded_date = await reset_db("6b_assistant_history")
            await step("6b_assistant_history", "populated_p6b1", "GET", "/api/assistant/history", user_key="p6b_1")
            await step("6b_assistant_history", "legacy_agent_run_only_member1", "GET", "/api/assistant/history", user_key="member_1")
            await step("6b_assistant_history", "empty_member4", "GET", "/api/assistant/history", user_key="member_4")
            await step("6b_assistant_history", "no_auth_401", "GET", "/api/assistant/history")
            await step("6b_assistant_history", "bad_auth_401", "GET", "/api/assistant/history", headers={"Authorization": "Bearer invalid-token"})
            await step("6b_assistant_history", "deactivated_401", "GET", "/api/assistant/history", user_key="deactivated_1")

            # Group: 6b_assistant_conversations (Phase 6B.1 - GET /api/assistant/conversations)
            recorded_date = await reset_db("6b_assistant_conversations")
            await step("6b_assistant_conversations", "populated_take5_p6b1", "GET", "/api/assistant/conversations", user_key="p6b_1")
            await step("6b_assistant_conversations", "empty_member4", "GET", "/api/assistant/conversations", user_key="member_4")
            await step("6b_assistant_conversations", "no_auth_401", "GET", "/api/assistant/conversations")
            await step("6b_assistant_conversations", "bad_auth_401", "GET", "/api/assistant/conversations", headers={"Authorization": "Bearer invalid-token"})
            await step("6b_assistant_conversations", "deactivated_401", "GET", "/api/assistant/conversations", user_key="deactivated_1")

            # Group: 7_notifications_inbox (7.1 - GET /api/notifications)
            recorded_date = await reset_db("7_notifications_inbox")
            await step("7_notifications_inbox", "populated_member1", "GET", "/api/notifications", user_key="member_1")
            await step("7_notifications_inbox", "populated_p7_1", "GET", "/api/notifications", user_key="p7_1")
            await step("7_notifications_inbox", "empty_member4", "GET", "/api/notifications", user_key="member_4")
            await step("7_notifications_inbox", "no_auth_401", "GET", "/api/notifications")
            await step("7_notifications_inbox", "bad_auth_401", "GET", "/api/notifications", headers={"Authorization": "Bearer invalid-token"})
            await step("7_notifications_inbox", "deactivated_401", "GET", "/api/notifications", user_key="deactivated_1")

            # Group: 7_notifications_schedule (7.1 - POST /api/notifications/daily-check-in/schedule)
            recorded_date = await reset_db("7_notifications_schedule")
            valid_opt_in = {
                "dailyCheckInReminder": True,
                "weeklyReflection": True,
                "communityReplies": True,
            }
            valid_sched = {
                "timezone": "UTC",
                "dailyReminderHourLocal": 1,
                "weeklyReflectionDayLocal": 1,
                "weeklyReflectionHourLocal": 1,
            }
            await step(
                "7_notifications_schedule",
                "valid_no_dispatch_p7_1",
                "POST",
                "/api/notifications/daily-check-in/schedule",
                user_key="p7_1",
                body={"optIn": valid_opt_in, "schedule": valid_sched, "dispatchNow": False},
                date_sensitive_fields=["jobId"],
            )
            await step(
                "7_notifications_schedule",
                "valid_dispatch_now_p7_1",
                "POST",
                "/api/notifications/daily-check-in/schedule",
                user_key="p7_1",
                body={"optIn": valid_opt_in, "schedule": valid_sched, "dispatchNow": True},
                date_sensitive_fields=["jobId"],
            )
            await step(
                "7_notifications_schedule",
                "optout_p7_optout",
                "POST",
                "/api/notifications/daily-check-in/schedule",
                user_key="p7_optout",
                body={
                    "optIn": {"dailyCheckInReminder": False, "weeklyReflection": False, "communityReplies": False},
                    "schedule": valid_sched,
                },
            )
            await step(
                "7_notifications_schedule",
                "foreign_userid_403",
                "POST",
                "/api/notifications/daily-check-in/schedule",
                user_key="p7_1",
                body={
                    "userId": SEED_USERS["member_2"]["sub"],
                    "optIn": valid_opt_in,
                    "schedule": valid_sched,
                },
            )
            await step(
                "7_notifications_schedule",
                "missing_optin_400",
                "POST",
                "/api/notifications/daily-check-in/schedule",
                user_key="p7_1",
                body={"schedule": valid_sched},
            )
            await step(
                "7_notifications_schedule",
                "missing_schedule_400",
                "POST",
                "/api/notifications/daily-check-in/schedule",
                user_key="p7_1",
                body={"optIn": valid_opt_in},
            )
            await step(
                "7_notifications_schedule",
                "empty_body_400",
                "POST",
                "/api/notifications/daily-check-in/schedule",
                user_key="p7_1",
                body={},
            )
            await step(
                "7_notifications_schedule",
                "invalid_timezone_400",
                "POST",
                "/api/notifications/daily-check-in/schedule",
                user_key="p7_1",
                body={"optIn": valid_opt_in, "schedule": {**valid_sched, "timezone": "Invalid/Zone"}},
            )
            await step(
                "7_notifications_schedule",
                "invalid_hour_24_400",
                "POST",
                "/api/notifications/daily-check-in/schedule",
                user_key="p7_1",
                body={"optIn": valid_opt_in, "schedule": {**valid_sched, "dailyReminderHourLocal": 24}},
            )
            await step(
                "7_notifications_schedule",
                "invalid_hour_neg_400",
                "POST",
                "/api/notifications/daily-check-in/schedule",
                user_key="p7_1",
                body={"optIn": valid_opt_in, "schedule": {**valid_sched, "dailyReminderHourLocal": -1}},
            )
            await step(
                "7_notifications_schedule",
                "no_auth_401",
                "POST",
                "/api/notifications/daily-check-in/schedule",
                body={"optIn": valid_opt_in, "schedule": valid_sched},
            )
            await step(
                "7_notifications_schedule",
                "bad_auth_401",
                "POST",
                "/api/notifications/daily-check-in/schedule",
                headers={"Authorization": "Bearer invalid-token"},
                body={"optIn": valid_opt_in, "schedule": valid_sched},
            )
            await step(
                "7_notifications_schedule",
                "deactivated_401",
                "POST",
                "/api/notifications/daily-check-in/schedule",
                user_key="deactivated_1",
                body={"optIn": valid_opt_in, "schedule": valid_sched},
            )

            # Group: 7_notifications_replies (7.1 - POST /api/notifications/replies/event)
            recorded_date = await reset_db("7_notifications_replies")
            p7_1_id = SEED_USERS["p7_1"]["sub"]
            p7_optout_id = SEED_USERS["p7_optout"]["sub"]
            await step(
                "7_notifications_replies",
                "valid_notified_p7_1",
                "POST",
                "/api/notifications/replies/event",
                user_key="member_2",
                body={
                    "targetUserId": p7_1_id,
                    "replyCount": 2,
                    "occurredAtUtc": "2026-12-07T10:00:00.000Z",
                },
            )
            await step(
                "7_notifications_replies",
                "cooldown_repeat_p7_1",
                "POST",
                "/api/notifications/replies/event",
                user_key="member_2",
                body={"targetUserId": p7_1_id, "replyCount": 1},
            )
            await step(
                "7_notifications_replies",
                "optout_p7_optout",
                "POST",
                "/api/notifications/replies/event",
                user_key="member_2",
                body={"targetUserId": p7_optout_id, "replyCount": 1},
            )
            await step(
                "7_notifications_replies",
                "optout_no_settings_member2",
                "POST",
                "/api/notifications/replies/event",
                user_key="member_1",
                body={"targetUserId": SEED_USERS["member_2"]["sub"], "replyCount": 1},
            )
            await step(
                "7_notifications_replies",
                "self_reply_p7_1",
                "POST",
                "/api/notifications/replies/event",
                user_key="p7_1",
                body={"targetUserId": p7_1_id, "replyCount": 1},
            )
            await step(
                "7_notifications_replies",
                "foreign_actor_403",
                "POST",
                "/api/notifications/replies/event",
                user_key="member_1",
                body={"actorUserId": SEED_USERS["member_2"]["sub"], "targetUserId": p7_1_id},
            )
            await step(
                "7_notifications_replies",
                "empty_actor_403",
                "POST",
                "/api/notifications/replies/event",
                user_key="member_1",
                body={"actorUserId": "", "targetUserId": p7_1_id},
            )
            await step(
                "7_notifications_replies",
                "missing_target_400",
                "POST",
                "/api/notifications/replies/event",
                user_key="member_1",
                body={},
            )
            await step(
                "7_notifications_replies",
                "num_target_400",
                "POST",
                "/api/notifications/replies/event",
                user_key="member_1",
                body={"targetUserId": 123},
            )
            await step(
                "7_notifications_replies",
                "null_target_400",
                "POST",
                "/api/notifications/replies/event",
                user_key="member_1",
                body={"targetUserId": None},
            )
            await step(
                "7_notifications_replies",
                "no_auth_401",
                "POST",
                "/api/notifications/replies/event",
                body={"targetUserId": p7_1_id},
            )
            await step(
                "7_notifications_replies",
                "bad_auth_401",
                "POST",
                "/api/notifications/replies/event",
                headers={"Authorization": "Bearer invalid-token"},
                body={"targetUserId": p7_1_id},
            )
            await step(
                "7_notifications_replies",
                "deactivated_401",
                "POST",
                "/api/notifications/replies/event",
                user_key="deactivated_1",
                body={"targetUserId": p7_1_id},
            )

            if only_groups is None or "8_apps_mcp_discovery" in only_groups:
                await reset_db("8_apps_mcp_discovery")
                await step("8_apps_mcp_discovery", "root_manifest", "GET", "/apps/manifest")
                await step("8_apps_mcp_discovery", "api_manifest", "GET", "/api/apps/manifest")
                await step("8_apps_mcp_discovery", "root_mcp_info", "GET", "/mcp")
                await step("8_apps_mcp_discovery", "api_mcp_info", "GET", "/api/mcp")

            if only_groups is None or "8_apps_mcp_oauth_unconfigured" in only_groups:
                await reset_db("8_apps_mcp_oauth_unconfigured")
                await step("8_apps_mcp_oauth_unconfigured", "authorize_503", "GET", "/oauth/authorize")
                await step("8_apps_mcp_oauth_unconfigured", "login_503", "GET", "/oauth/login")
                await step(
                    "8_apps_mcp_oauth_unconfigured",
                    "login_password_503",
                    "POST",
                    "/oauth/login/password",
                    body={"email": "a@b.test", "password": "pw", "return_to": "https://api.steadyai.test/oauth/authorize"},
                )
                await step("8_apps_mcp_oauth_unconfigured", "callback_503", "GET", "/oauth/callback")
                await step(
                    "8_apps_mcp_oauth_unconfigured",
                    "token_503",
                    "POST",
                    "/oauth/token",
                    body={"grant_type": "authorization_code", "code": "x"},
                )

            if only_groups is None or "8_apps_mcp_jsonrpc" in only_groups:
                await reset_db("8_apps_mcp_jsonrpc")
                await step(
                    "8_apps_mcp_jsonrpc",
                    "initialize",
                    "POST",
                    "/mcp",
                    body={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
                )
                await step(
                    "8_apps_mcp_jsonrpc",
                    "tools_list",
                    "POST",
                    "/mcp",
                    body={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                )
                await step(
                    "8_apps_mcp_jsonrpc",
                    "resources_list",
                    "POST",
                    "/mcp",
                    body={"jsonrpc": "2.0", "id": 3, "method": "resources/list"},
                )
                for uri_name, uri_val in (
                    ("agent_card", "ui://widget/steadyai-agent-card.html"),
                    ("educator_card", "ui://widget/steadyai-educator-card.html"),
                    ("summary_card", "ui://widget/steadyai-summary-card.html"),
                    ("workout_card", "ui://widget/steadyai-workout-card.html"),
                    ("nutrition_card", "ui://widget/steadyai-nutrition-card-v3.html"),
                ):
                    await step(
                        "8_apps_mcp_jsonrpc",
                        f"resources_read_{uri_name}",
                        "POST",
                        "/mcp",
                        body={"jsonrpc": "2.0", "id": 4, "method": "resources/read", "params": {"uri": uri_val}},
                    )
                await step(
                    "8_apps_mcp_jsonrpc",
                    "resources_read_missing",
                    "POST",
                    "/mcp",
                    body={"jsonrpc": "2.0", "id": 5, "method": "resources/read", "params": {"uri": "ui://missing"}},
                )
                await step(
                    "8_apps_mcp_jsonrpc",
                    "invalid_jsonrpc",
                    "POST",
                    "/mcp",
                    body={"hello": "world"},
                )
                await step(
                    "8_apps_mcp_jsonrpc",
                    "ping_no_auth_401",
                    "POST",
                    "/mcp",
                    body={"jsonrpc": "2.0", "id": 6, "method": "ping"},
                )
                await step(
                    "8_apps_mcp_jsonrpc",
                    "tools_call_no_auth_401",
                    "POST",
                    "/mcp",
                    body={
                        "jsonrpc": "2.0",
                        "id": 7,
                        "method": "tools/call",
                        "params": {"name": "steadyai.generate_checkin_draft", "arguments": {}},
                    },
                )
                await step(
                    "8_apps_mcp_jsonrpc",
                    "unknown_method_no_auth_401",
                    "POST",
                    "/mcp",
                    body={"jsonrpc": "2.0", "id": 8, "method": "foo/bar"},
                )
                await step(
                    "8_apps_mcp_jsonrpc",
                    "apps_mcp_initialize",
                    "POST",
                    "/apps/mcp",
                    body={"jsonrpc": "2.0", "id": 9, "method": "initialize"},
                )
                await step(
                    "8_apps_mcp_jsonrpc",
                    "api_mcp_initialize",
                    "POST",
                    "/api/mcp",
                    body={"jsonrpc": "2.0", "id": 10, "method": "initialize"},
                )
                await step(
                    "8_apps_mcp_jsonrpc",
                    "api_apps_mcp_ping_no_auth_401",
                    "POST",
                    "/api/apps/mcp",
                    body={"jsonrpc": "2.0", "id": 11, "method": "ping"},
                )

        return counts
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        async with engine.begin() as conn:
            await clear_domain_tables(conn)
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Record golden Node HTTP fixtures against VERIFY_DATABASE_URL.")
    parser.add_argument(
        "--only",
        help="Comma-separated fixture group names to re-record while preserving other existing fixtures.",
        default="",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Optional target directory instead of backend_py/tests/golden/node.",
    )
    args = parser.parse_args()
    only = {part.strip() for part in args.only.split(",") if part.strip()} or None
    counts = asyncio.run(_record_all(only_groups=only, out_dir=args.out_dir))
    total = sum(counts.values())
    print(f"Recorded {total} fixtures across {len(counts)} route groups:")
    for group, count in counts.items():
        print(f"  {group}: {count}")


if __name__ == "__main__":
    main()
