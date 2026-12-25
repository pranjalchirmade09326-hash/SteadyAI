from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any
from unittest.mock import patch

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError

from app.core.config import Settings, get_settings
from app.core.db import dispose_engine, get_engine, get_session_factory
from app.core.rate_limit import limiter
from app.core.security import sign_jwt
from app.core.timeutil import utc_now
from app.main import create_app
from app.models.agent import AgentRun, AssistantConversation, AssistantMessage
from app.models.enums import AssistantMessageRole
from app.models.nutrition import NutritionEntry
from app.models.store import CoachFeedbackRequest
from app.services.llm import FakeLlmAdapter, LlmError
from tests.seed_loader import clear_domain_tables, reset_and_load_seed

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
API_JWT_SECRET = "assistant-api-test-jwt-secret-0123456789"
API_FERNET_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="

MEMBER_1_ID = "30000000-0000-4000-8000-000000000001"
MEMBER_2_ID = "30000000-0000-4000-8000-000000000002"
P6B_1_ID = "39000000-0000-4000-8000-000000000015"
P6B_CONV_1 = "6b000000-0000-4000-8000-000000000001"
P6B_CONV_2 = "6b000000-0000-4000-8000-000000000002"
FOREIGN_CONV_C2ADEL = "c2a60000-0000-4000-8000-000000000001"


def _tok(user_id: str, email: str, role: str = "MEMBER") -> str:
    return sign_jwt(user_id, email=email, role=role, workspace_id="ws-test", secret=API_JWT_SECRET)


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def assistant_app() -> AsyncIterator[Any]:
    if not TEST_DB_URL:
        yield None
        return

    old_env = {k: os.environ.get(k) for k in ("APP_ENV", "DATABASE_URL", "JWT_SECRET", "API_KEY_ENCRYPTION_KEY")}
    os.environ["APP_ENV"] = "test"
    os.environ["DATABASE_URL"] = TEST_DB_URL
    os.environ["JWT_SECRET"] = API_JWT_SECRET
    os.environ["API_KEY_ENCRYPTION_KEY"] = API_FERNET_KEY
    get_settings.cache_clear()
    await dispose_engine()

    app = create_app(
        Settings(
            _env_file=None,
            APP_ENV="test",
            DATABASE_URL=TEST_DB_URL,
            JWT_SECRET=API_JWT_SECRET,
            API_KEY_ENCRYPTION_KEY=API_FERNET_KEY,
            LLM_PROVIDER="fake",
            ALLOW_DEV_AUTH=False,
            ALLOW_ANON_ONBOARDING=False,
        )
    )
    def _raise_no_key(_call: Any) -> str:
        raise LlmError("no key fallback")

    app.state.fake_llm = FakeLlmAdapter(handler=_raise_no_key)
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


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set")
async def test_assistant_f22_q7_and_isolation(assistant_app: Any) -> None:
    assert assistant_app is not None
    get_session_factory()
    async with get_engine().begin() as conn:
        await reset_and_load_seed(conn)
    limiter.reset()

    m1 = {"Authorization": f"Bearer {_tok(MEMBER_1_ID, 'member1@seed.steadyai.test')}"}
    m2 = {"Authorization": f"Bearer {_tok(MEMBER_2_ID, 'member2@seed.steadyai.test')}"}
    p6b = {"Authorization": f"Bearer {_tok(P6B_1_ID, 'p6b@seed.steadyai.test')}"}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=assistant_app),
        base_url="http://testserver",
    ) as client:
        # F22: prompts with food keyword + track/save must route to MEAL_PLANNER, not NUTRITION_LOG.
        for prompt in ("track my protein progress", "save my calorie streak"):
            resp = await client.post("/api/assistant/message", headers=p6b, json={"message": prompt})
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["routedTo"] == "MEAL_PLANNER"
            assert "mealPlan" in body
            assert "nutritionLog" not in body

        # Q7: clinical prompt returns safe message, creates NO CoachFeedbackRequest and NO AgentRun.
        async with get_session_factory()() as session:
            before_cfr = int((await session.scalar(select(func.count(CoachFeedbackRequest.id)))) or 0)
            before_runs = int((await session.scalar(select(func.count(AgentRun.id)))) or 0)
        clin = await client.post(
            "/api/assistant/message",
            headers=p6b,
            json={"message": "I have chest pain when I run"},
        )
        assert clin.status_code == 200, clin.text
        cbody = clin.json()
        assert cbody["routedTo"] == "CLINICAL_SAFETY"
        assert cbody["intent"] == "GENERAL"
        assert cbody["agentRunId"] is None
        assert "workoutPlan" not in cbody
        assert "licensed" in cbody["reply"].lower()
        assert "911" in cbody["reply"]
        async with get_session_factory()() as session:
            after_cfr = int((await session.scalar(select(func.count(CoachFeedbackRequest.id)))) or 0)
            after_runs = int((await session.scalar(select(func.count(AgentRun.id)))) or 0)
        assert after_cfr == before_cfr
        assert after_runs == before_runs

        # D1 + strict per-user isolation on POST /api/assistant/message
        non_uuid_post = await client.post(
            "/api/assistant/message",
            headers=m2,
            json={"message": "habit check", "conversationId": "not-a-uuid"},
        )
        assert non_uuid_post.status_code == 400
        assert non_uuid_post.json() == {"error": "Invalid conversationId"}

        foreign_post = await client.post(
            "/api/assistant/message",
            headers=m2,
            json={"message": "habit check", "conversationId": FOREIGN_CONV_C2ADEL},
        )
        assert foreign_post.status_code == 404
        assert foreign_post.json() == {"error": "Conversation not found"}

        unknown_post = await client.post(
            "/api/assistant/message",
            headers=m2,
            json={"message": "habit check", "conversationId": "99999999-0000-4000-8000-000000000099"},
        )
        assert unknown_post.status_code == 404
        assert unknown_post.json() == {"error": "Conversation not found"}

        # D1 + strict per-user isolation + own filter on GET /api/assistant/history
        own_hist = await client.get(f"/api/assistant/history?conversationId={P6B_CONV_2}", headers=p6b)
        assert own_hist.status_code == 200
        assert own_hist.json()["conversation"]["id"] == P6B_CONV_2

        non_uuid_hist = await client.get("/api/assistant/history?conversationId=not-a-uuid", headers=m2)
        assert non_uuid_hist.status_code == 400
        assert non_uuid_hist.json() == {"error": "Invalid conversationId"}

        foreign_hist = await client.get(f"/api/assistant/history?conversationId={FOREIGN_CONV_C2ADEL}", headers=m2)
        assert foreign_hist.status_code == 404
        assert foreign_hist.json() == {"error": "Conversation not found"}

        # text/plain (raw and JSON-looking string) returns Node's exact 400 (not 415).
        for raw_payload in (b"hello", b'{"message":"hello"}'):
            tp = await client.post(
                "/api/assistant/message",
                headers={**m1, "Content-Type": "text/plain"},
                content=raw_payload,
            )
            assert tp.status_code == 400
            assert tp.json() == {"error": "message is required"}

        # Legacy AgentRun-only user gets {"conversation": null}
        m1_hist = await client.get("/api/assistant/history", headers=m1)
        assert m1_hist.status_code == 200
        assert m1_hist.json() == {"conversation": None}


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set")
async def test_assistant_nutrition_write_30_cap_telemetry_resilience_and_rate_limit(assistant_app: Any) -> None:
    assert assistant_app is not None
    get_session_factory()
    async with get_engine().begin() as conn:
        await reset_and_load_seed(conn)
    limiter.reset()

    m1 = {"Authorization": f"Bearer {_tok(MEMBER_1_ID, 'member1@seed.steadyai.test')}"}
    p6b = {"Authorization": f"Bearer {_tok(P6B_1_ID, 'p6b@seed.steadyai.test')}"}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=assistant_app),
        base_url="http://testserver",
    ) as client:
        # Nutrition log DB write persists NutritionEntry row.
        async with get_session_factory()() as session:
            before_entries = int(
                (
                    await session.scalar(
                        select(func.count(NutritionEntry.id)).where(
                            NutritionEntry.user_id == uuid.UUID(MEMBER_1_ID)
                        )
                    )
                )
                or 0
            )
        log_resp = await client.post(
            "/api/assistant/message",
            headers=m1,
            json={"message": "Log my lunch: lemon herb chicken salad"},
        )
        assert log_resp.status_code == 200, log_resp.text
        lbody = log_resp.json()
        assert lbody["routedTo"] == "NUTRITION_LOG"
        assert lbody["nutritionLog"]["totals"]["calories"] == 340
        assert lbody["nutritionLog"]["todaySummary"]["entries"] == 3
        async with get_session_factory()() as session:
            after_entries = int(
                (
                    await session.scalar(
                        select(func.count(NutritionEntry.id)).where(
                            NutritionEntry.user_id == uuid.UUID(MEMBER_1_ID)
                        )
                    )
                )
                or 0
            )
        assert after_entries == before_entries + 1

        # 30-message cap on GET /api/assistant/history (chronological order of latest 30)
        cap_conv_id = uuid.uuid4()
        base_ts = utc_now() - timedelta(minutes=60)
        async with get_session_factory()() as session:
            session.add(
                AssistantConversation(
                    id=cap_conv_id,
                    user_id=uuid.UUID(P6B_1_ID),
                    title="Long Chat",
                    created_at=base_ts,
                    updated_at=utc_now() + timedelta(minutes=5),
                )
            )
            await session.flush()
            for i in range(35):
                session.add(
                    AssistantMessage(
                        conversation_id=cap_conv_id,
                        role=AssistantMessageRole.USER if i % 2 == 0 else AssistantMessageRole.ASSISTANT,
                        content=f"msg-{i}",
                        created_at=base_ts + timedelta(seconds=i),
                    )
                )
            await session.commit()

        cap_hist = await client.get(f"/api/assistant/history?conversationId={cap_conv_id}", headers=p6b)
        assert cap_hist.status_code == 200
        msgs = cap_hist.json()["conversation"]["messages"]
        assert len(msgs) == 30
        assert msgs[0]["content"] == "msg-5"
        assert msgs[-1]["content"] == "msg-34"

        # R7/R8: AgentRun telemetry failure must NOT fail user reply.
        with patch(
            "app.agents.runtime.pg_insert",
            side_effect=OperationalError("stmt", {}, Exception("telemetry down")),
        ):
            telem_resp = await client.post(
                "/api/assistant/message",
                headers=p6b,
                json={"message": "quick habit tip"},
            )
        assert telem_resp.status_code == 200, telem_resp.text
        assert telem_resp.json()["routedTo"] == "HABIT_COACH"
        assert telem_resp.json()["agentRunId"] is None

        # D3: conversation save failure returns 200 with persistenceWarning.
        with patch(
            "app.services.assistant._save_assistant_conversation",
            side_effect=OperationalError("stmt", {}, Exception("conv write down")),
        ):
            warn_resp = await client.post(
                "/api/assistant/message",
                headers=p6b,
                json={"message": "another habit tip"},
            )
        assert warn_resp.status_code == 200, warn_resp.text
        wbody = warn_resp.json()
        assert wbody["persistenceWarning"] == "This response could not be saved to conversation history."
        assert wbody["conversationId"] == f"conv-{P6B_1_ID}"

        # Rate limit: 20/minute per user returns 429 on 21st call (mock DB auth/empty msg so window never expires on Neon latency).
        limiter.reset()
        rl_user = {"Authorization": f"Bearer {_tok(MEMBER_2_ID, 'member2@seed.steadyai.test')}"}
        other_user = {"Authorization": f"Bearer {_tok(P6B_1_ID, 'p6b@seed.steadyai.test')}"}
        with patch("app.core.deps._is_user_active", return_value=True):
            statuses: list[int] = []
            for _ in range(21):
                r = await client.post("/api/assistant/message", headers=rl_user, json={"message": ""})
                statuses.append(r.status_code)
                if r.status_code == 429:
                    assert r.json() == {"error": "Rate limit exceeded"}
            assert statuses[:20] == [400] * 20
            assert statuses[20] == 429
            other_resp = await client.post("/api/assistant/message", headers=other_user, json={"message": ""})
            assert other_resp.status_code == 400


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set")
async def test_assistant_concurrent_posts_same_conversation(assistant_app: Any) -> None:
    assert assistant_app is not None
    get_session_factory()
    async with get_engine().begin() as conn:
        await reset_and_load_seed(conn)
    limiter.reset()

    p6b = {"Authorization": f"Bearer {_tok(P6B_1_ID, 'p6b@seed.steadyai.test')}"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=assistant_app),
        base_url="http://testserver",
    ) as client:
        r1, r2 = await asyncio.gather(
            client.post(
                "/api/assistant/message",
                headers=p6b,
                json={"message": "concurrent alpha", "conversationId": P6B_CONV_1},
            ),
            client.post(
                "/api/assistant/message",
                headers=p6b,
                json={"message": "concurrent beta", "conversationId": P6B_CONV_1},
            ),
        )
        assert r1.status_code == 200, r1.text
        assert r2.status_code == 200, r2.text
        assert "persistenceWarning" not in r1.json()
        assert "persistenceWarning" not in r2.json()
        assert r1.json()["conversationId"] == P6B_CONV_1
        assert r2.json()["conversationId"] == P6B_CONV_1

        hist = await client.get(f"/api/assistant/history?conversationId={P6B_CONV_1}", headers=p6b)
        assert hist.status_code == 200
        msgs = hist.json()["conversation"]["messages"]
        # 4 seeded + 2 * (USER + ASSISTANT) = 8 messages, strictly paired USER->ASSISTANT per turn.
        # Filter out the 4 seeded IDs because seeded timestamps are anchored at 13:50-14:00 UTC.
        assert len(msgs) == 8
        seeded_ids = {f"6b100000-0000-4000-8000-00000000000{i}" for i in range(1, 5)}
        new_msgs = [m for m in msgs if m["id"] not in seeded_ids]
        assert len(new_msgs) == 4
        assert [m["role"] for m in new_msgs] == ["USER", "ASSISTANT", "USER", "ASSISTANT"]
        assert {new_msgs[0]["content"], new_msgs[2]["content"]} == {"concurrent alpha", "concurrent beta"}


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set")
async def test_assistant_educator_uses_fake_llm(assistant_app: Any) -> None:
    assert assistant_app is not None
    get_session_factory()
    async with get_engine().begin() as conn:
        await reset_and_load_seed(conn)
    limiter.reset()

    prev_adapter = assistant_app.state.fake_llm
    fake = FakeLlmAdapter(default_response="Protein timing supports consistent daily recovery goals.")
    assistant_app.state.fake_llm = fake
    p6b = {"Authorization": f"Bearer {_tok(P6B_1_ID, 'p6b@seed.steadyai.test')}"}
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=assistant_app),
            base_url="http://testserver",
        ) as client:
            resp = await client.post(
                "/api/assistant/message",
                headers=p6b,
                json={"message": "What does evidence say about protein timing?"},
            )
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["routedTo"] == "EDUCATOR"
            assert "Protein timing supports consistent daily recovery goals." in body["reply"]
            assert len(fake.calls) == 1
    finally:
        assistant_app.state.fake_llm = prev_adapter
