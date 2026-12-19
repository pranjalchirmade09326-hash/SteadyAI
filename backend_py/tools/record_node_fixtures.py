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
