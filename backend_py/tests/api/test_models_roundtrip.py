from __future__ import annotations

import datetime as dt
import os
import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import dispose_engine, get_session_factory
from app.core.deps import resolve_user_workspace
from app.models import (
    AgentDefinition,
    AgentEvent,
    AgentRun,
    AssistantConversation,
    AssistantMessage,
    Base,
    Challenge,
    ChallengeCheckIn,
    ChallengeParticipation,
    CoachAssignment,
    CoachFeedbackRequest,
    CommunityGroup,
    DailyWellnessCheckIn,
    ExerciseMedia,
    HealthRecord,
    HealthSyncBatch,
    MealTemplate,
    NotificationDispatchLog,
    NutritionAiAnalysis,
    NutritionDailySummary,
    NutritionEntry,
    NutritionHealthCorrelation,
    NutritionImage,
    NutritionItem,
    Post,
    Product,
    Purchase,
    Reaction,
    StoreCartItem,
    StoreOrder,
    StoreOrderItem,
    User,
    UserApiKeys,
    UserHealthConnection,
    UserNotificationSettings,
    UserNutritionGoal,
    WaterIntakeLog,
    WishlistItem,
    Workspace,
    WorkspaceMember,
)
from app.models.enums import (
    AgentEventType,
    AssistantMessageRole,
    DailyParticipationStatus,
    HealthRecordType,
    MealType,
    NotificationType,
    NutritionInputType,
    PostType,
    UserRole,
)

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()

ALL_MODEL_CLASSES: tuple[type[Base], ...] = (
    User,
    Workspace,
    WorkspaceMember,
    CoachAssignment,
    UserApiKeys,
    ExerciseMedia,
    CommunityGroup,
    Challenge,
    ChallengeParticipation,
    ChallengeCheckIn,
    DailyWellnessCheckIn,
    Post,
    Reaction,
    Product,
    Purchase,
    StoreCartItem,
    StoreOrder,
    StoreOrderItem,
    WishlistItem,
    CoachFeedbackRequest,
    UserNotificationSettings,
    NotificationDispatchLog,
    UserHealthConnection,
    HealthSyncBatch,
    HealthRecord,
    NutritionEntry,
    NutritionImage,
    NutritionItem,
    NutritionAiAnalysis,
    MealTemplate,
    UserNutritionGoal,
    NutritionDailySummary,
    NutritionHealthCorrelation,
    WaterIntakeLog,
    AgentDefinition,
    AgentRun,
    AgentEvent,
    AssistantConversation,
    AssistantMessage,
)

ALL_MODEL_NAMES: tuple[str, ...] = tuple(cls.__tablename__ for cls in ALL_MODEL_CLASSES)


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def db_module_session_factory() -> AsyncIterator[Any]:
    if not TEST_DB_URL:
        yield None
        return

    old_app_env = os.environ.get("APP_ENV")
    old_db_url = os.environ.get("DATABASE_URL")
    os.environ["APP_ENV"] = "test"
    os.environ["DATABASE_URL"] = TEST_DB_URL
    get_settings.cache_clear()
    await dispose_engine()

    try:
        yield get_session_factory()
    finally:
        await dispose_engine()
        if old_app_env is None:
            os.environ.pop("APP_ENV", None)
        else:
            os.environ["APP_ENV"] = old_app_env
        if old_db_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = old_db_url
        get_settings.cache_clear()


async def _insert_fixture_graph(session: AsyncSession, target_name: str) -> tuple[list[Base], Base]:
    """Insert target model plus required parent chain, flushing parents to generate PKs."""
    tag = uuid.uuid4().hex[:10]
    created: list[Base] = []
    cache: dict[str, Base] = {}

    async def add(key: str, obj: Base) -> Any:
        session.add(obj)
        await session.flush()
        created.append(obj)
        cache[key] = obj
        return obj

    async def ensure_user(slot: str = "user") -> User:
        if slot not in cache:
            return await add(
                slot,
                User(
                    email=f"rt_{slot}_{tag}@example.test",
                    username=f"rt_{slot}_{tag}",
                    display_name=f"Roundtrip {slot}",
                ),
            )
        return cache[slot]  # type: ignore[return-value]

    async def ensure_workspace() -> Workspace:
        if "Workspace" not in cache:
            u = await ensure_user()
            return await add("Workspace", Workspace(name=f"WS {tag}", owner_id=u.id))
        return cache["Workspace"]  # type: ignore[return-value]

    async def ensure_group() -> CommunityGroup:
        if "CommunityGroup" not in cache:
            u = await ensure_user()
            return await add("CommunityGroup", CommunityGroup(name=f"Group {tag}", owner_id=u.id))
        return cache["CommunityGroup"]  # type: ignore[return-value]

    async def ensure_challenge() -> Challenge:
        if "Challenge" not in cache:
            u = await ensure_user()
            g = await ensure_group()
            return await add("Challenge", Challenge(group_id=g.id, creator_id=u.id, title=f"Challenge {tag}"))
        return cache["Challenge"]  # type: ignore[return-value]

    async def ensure_participation() -> ChallengeParticipation:
        if "ChallengeParticipation" not in cache:
            u = await ensure_user()
            ch = await ensure_challenge()
            return await add("ChallengeParticipation", ChallengeParticipation(challenge_id=ch.id, user_id=u.id))
        return cache["ChallengeParticipation"]  # type: ignore[return-value]

    async def ensure_post() -> Post:
        if "Post" not in cache:
            u = await ensure_user()
            g = await ensure_group()
            return await add("Post", Post(author_id=u.id, group_id=g.id, type=PostType.WIN, content="rt post"))
        return cache["Post"]  # type: ignore[return-value]

    async def ensure_product() -> Product:
        if "Product" not in cache:
            u = await ensure_user()
            return await add("Product", Product(creator_id=u.id, name=f"Plan {tag}", price_cents=1900))
        return cache["Product"]  # type: ignore[return-value]

    async def ensure_purchase() -> Purchase:
        if "Purchase" not in cache:
            u = await ensure_user("buyer")
            p = await ensure_product()
            return await add("Purchase", Purchase(buyer_id=u.id, product_id=p.id, total_cents=1900))
        return cache["Purchase"]  # type: ignore[return-value]

    async def ensure_health_conn() -> UserHealthConnection:
        if "UserHealthConnection" not in cache:
            u = await ensure_user()
            return await add(
                "UserHealthConnection",
                UserHealthConnection(user_id=u.id, device_install_id=f"dev-{tag}"),
            )
        return cache["UserHealthConnection"]  # type: ignore[return-value]

    async def ensure_sync_batch() -> HealthSyncBatch:
        if "HealthSyncBatch" not in cache:
            c = await ensure_health_conn()
            return await add("HealthSyncBatch", HealthSyncBatch(connection_id=c.id))
        return cache["HealthSyncBatch"]  # type: ignore[return-value]

    async def ensure_nutrition_entry() -> NutritionEntry:
        if "NutritionEntry" not in cache:
            u = await ensure_user()
            return await add(
                "NutritionEntry",
                NutritionEntry(
                    user_id=u.id,
                    input_type=NutritionInputType.TEXT,
                    raw_text="2 eggs and toast",
                    consumed_at=dt.datetime(2026, 12, 8, 8, 30, tzinfo=dt.UTC),
                    total_calories=320,
                    total_protein_g=Decimal("18.50"),
                ),
            )
        return cache["NutritionEntry"]  # type: ignore[return-value]

    async def ensure_agent_def() -> AgentDefinition:
        if "AgentDefinition" not in cache:
            return await add("AgentDefinition", AgentDefinition(agent_id=f"agent-{tag}"))
        return cache["AgentDefinition"]  # type: ignore[return-value]

    async def ensure_agent_run() -> AgentRun:
        if "AgentRun" not in cache:
            ad = await ensure_agent_def()
            u = await ensure_user()
            return await add("AgentRun", AgentRun(agent_definition_id=ad.id, user_id=u.id, input={"q": "hi"}))
        return cache["AgentRun"]  # type: ignore[return-value]

    async def ensure_store_order() -> StoreOrder:
        if "StoreOrder" not in cache:
            u = await ensure_user()
            return await add(
                "StoreOrder",
                StoreOrder(
                    user_id=u.id,
                    order_number=f"ORD-{tag}",
                    subtotal_cents=1900,
                    total_cents=1900,
                    customer_name="Roundtrip User",
                    customer_email=f"rt_{tag}@example.test",
                    shipping_address="123 Main St",
                    city="Austin",
                    state="TX",
                    postal_code="78701",
                ),
            )
        return cache["StoreOrder"]  # type: ignore[return-value]

    async def ensure_assistant_conv() -> AssistantConversation:
        if "AssistantConversation" not in cache:
            u = await ensure_user()
            return await add("AssistantConversation", AssistantConversation(user_id=u.id))
        return cache["AssistantConversation"]  # type: ignore[return-value]

    sample_ts = dt.datetime(2026, 12, 8, 12, 0, tzinfo=dt.UTC)
    sample_date = dt.date(2026, 12, 8)

    if target_name == "User":
        target = await ensure_user()
    elif target_name == "Workspace":
        target = await ensure_workspace()
    elif target_name == "WorkspaceMember":
        ws = await ensure_workspace()
        u = await ensure_user()
        target = await add(
            "WorkspaceMember",
            WorkspaceMember(workspace_id=ws.id, user_id=u.id, role=UserRole.MEMBER),
        )
    elif target_name == "CoachAssignment":
        coach = await ensure_user("coach")
        member = await ensure_user("member")
        ws = await ensure_workspace()
        target = await add(
            "CoachAssignment",
            CoachAssignment(coach_id=coach.id, member_id=member.id, workspace_id=ws.id),
        )
    elif target_name == "UserApiKeys":
        u = await ensure_user()
        target = await add("UserApiKeys", UserApiKeys(user_id=u.id, gemini_api_key="enc-key"))
    elif target_name == "ExerciseMedia":
        target = await add(
            "ExerciseMedia",
            ExerciseMedia(normalized_name=f"push_up_{tag}", display_name="Push Up"),
        )
    elif target_name == "CommunityGroup":
        target = await ensure_group()
    elif target_name == "Challenge":
        target = await ensure_challenge()
    elif target_name == "ChallengeParticipation":
        target = await ensure_participation()
    elif target_name == "ChallengeCheckIn":
        ch = await ensure_challenge()
        part = await ensure_participation()
        target = await add(
            "ChallengeCheckIn",
            ChallengeCheckIn(
                challenge_id=ch.id,
                participation_id=part.id,
                check_in_date=sample_ts,
                participation_status=DailyParticipationStatus.COMPLETED,
            ),
        )
    elif target_name == "DailyWellnessCheckIn":
        u = await ensure_user()
        target = await add(
            "DailyWellnessCheckIn",
            DailyWellnessCheckIn(
                user_id=u.id,
                check_in_date=sample_date,
                entry_date=sample_date,
                mood="ENERGETIC",
                consistency=DailyParticipationStatus.COMPLETED,
            ),
        )
    elif target_name == "Post":
        target = await ensure_post()
    elif target_name == "Reaction":
        p = await ensure_post()
        u = await ensure_user()
        target = await add("Reaction", Reaction(post_id=p.id, user_id=u.id))
    elif target_name == "Product":
        target = await ensure_product()
    elif target_name == "Purchase":
        target = await ensure_purchase()
    elif target_name == "CartItem":
        u = await ensure_user()
        p = await ensure_product()
        target = await add("StoreCartItem", StoreCartItem(user_id=u.id, product_id=p.id, quantity=2))
    elif target_name == "StoreOrder":
        target = await ensure_store_order()
    elif target_name == "StoreOrderItem":
        ord_row = await ensure_store_order()
        p = await ensure_product()
        target = await add(
            "StoreOrderItem",
            StoreOrderItem(
                order_id=ord_row.id,
                product_id=p.id,
                product_name=p.name,
                unit_price_cents=1900,
                quantity=1,
                total_cents=1900,
            ),
        )
    elif target_name == "WishlistItem":
        u = await ensure_user()
        p = await ensure_product()
        target = await add("WishlistItem", WishlistItem(user_id=u.id, product_id=p.id))
    elif target_name == "CoachFeedbackRequest":
        u = await ensure_user()
        prod = await ensure_product()
        purch = await ensure_purchase()
        target = await add(
            "CoachFeedbackRequest",
            CoachFeedbackRequest(user_id=u.id, product_id=prod.id, purchase_id=purch.id, topic="Form check"),
        )
    elif target_name == "UserNotificationSettings":
        u = await ensure_user()
        target = await add("UserNotificationSettings", UserNotificationSettings(user_id=u.id))
    elif target_name == "NotificationDispatchLog":
        u = await ensure_user()
        target = await add(
            "NotificationDispatchLog",
            NotificationDispatchLog(
                user_id=u.id,
                type=NotificationType.DAILY_CHECK_IN_REMINDER,
                scheduled_at_utc=sample_ts,
                dedupe_key=f"dedupe-{tag}",
                payload={"ok": True},
            ),
        )
    elif target_name == "UserHealthConnection":
        target = await ensure_health_conn()
    elif target_name == "HealthSyncBatch":
        target = await ensure_sync_batch()
    elif target_name == "HealthRecord":
        u = await ensure_user()
        conn = await ensure_health_conn()
        batch = await ensure_sync_batch()
        target = await add(
            "HealthRecord",
            HealthRecord(
                user_id=u.id,
                connection_id=conn.id,
                sync_batch_id=batch.id,
                external_record_id=f"ext-{tag}",
                type=HealthRecordType.STEPS,
                start_time=sample_ts,
                value=Decimal("4200.5000"),
                unit="count",
                metadata_json={"source": "watch"},
            ),
        )
    elif target_name == "NutritionEntry":
        target = await ensure_nutrition_entry()
    elif target_name == "NutritionImage":
        entry = await ensure_nutrition_entry()
        target = await add(
            "NutritionImage",
            NutritionImage(entry_id=entry.id, storage_url=f"https://example.test/{tag}.jpg"),
        )
    elif target_name == "NutritionItem":
        entry = await ensure_nutrition_entry()
        target = await add("NutritionItem", NutritionItem(entry_id=entry.id, name="Egg", calories=155))
    elif target_name == "NutritionAiAnalysis":
        entry = await ensure_nutrition_entry()
        target = await add("NutritionAiAnalysis", NutritionAiAnalysis(entry_id=entry.id, model_name="gemini-2.0-flash"))
    elif target_name == "MealTemplate":
        target = await add(
            "MealTemplate",
            MealTemplate(
                slug=f"oats-{tag}",
                name="Protein Oats",
                meal_type=MealType.BREAKFAST,
                calories=420,
                prep_time_min=10,
                ingredients=[{"item": "oats"}],
                steps=["Cook oats"],
            ),
        )
    elif target_name == "UserNutritionGoal":
        u = await ensure_user()
        target = await add("UserNutritionGoal", UserNutritionGoal(user_id=u.id))
    elif target_name == "NutritionDailySummary":
        u = await ensure_user()
        target = await add(
            "NutritionDailySummary",
            NutritionDailySummary(user_id=u.id, date=sample_date, goal_met_at=sample_ts),
        )
    elif target_name == "NutritionHealthCorrelation":
        u = await ensure_user()
        target = await add(
            "NutritionHealthCorrelation",
            NutritionHealthCorrelation(user_id=u.id, nutrition_date=sample_date, protein_adequacy=Decimal("92.50")),
        )
    elif target_name == "WaterIntakeLog":
        u = await ensure_user()
        target = await add("WaterIntakeLog", WaterIntakeLog(user_id=u.id, amount_ml=500))
    elif target_name == "AgentDefinition":
        target = await ensure_agent_def()
    elif target_name == "AgentRun":
        target = await ensure_agent_run()
    elif target_name == "AgentEvent":
        run = await ensure_agent_run()
        target = await add("AgentEvent", AgentEvent(run_id=run.id, type=AgentEventType.INFO, payload={"step": 1}))
    elif target_name == "AssistantConversation":
        target = await ensure_assistant_conv()
    elif target_name == "AssistantMessage":
        conv = await ensure_assistant_conv()
        target = await add(
            "AssistantMessage",
            AssistantMessage(
                conversation_id=conv.id,
                role=AssistantMessageRole.USER,
                content="Hello assistant",
            ),
        )
    else:
        raise AssertionError(f"Unhandled model name: {target_name}")

    return created, target


def test_all_39_models_covered() -> None:
    assert len(ALL_MODEL_CLASSES) == 39
    assert set(ALL_MODEL_NAMES) == set(Base.metadata.tables.keys())


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping model round-trip tests")
@pytest.mark.parametrize("model_name", ALL_MODEL_NAMES)
async def test_model_insert_select_roundtrip(db_module_session_factory: Any, model_name: str) -> None:
    created: list[Base] = []
    try:
        async with db_module_session_factory() as session:
            created, target = await _insert_fixture_graph(session, model_name)
            target_cls = type(target)
            target_id = target.id
            await session.commit()

        async with db_module_session_factory() as read_session:
            loaded = await read_session.scalar(select(target_cls).where(target_cls.id == target_id))
            assert loaded is not None
            assert loaded.id == target_id

            if hasattr(loaded, "created_at"):
                assert loaded.created_at.tzinfo == dt.UTC

            if isinstance(loaded, NutritionDailySummary):
                assert type(loaded.date) is dt.date
                assert loaded.goal_met_at is not None
                assert loaded.goal_met_at.tzinfo == dt.UTC
            elif isinstance(loaded, NutritionHealthCorrelation):
                assert type(loaded.nutrition_date) is dt.date
            elif isinstance(loaded, DailyWellnessCheckIn):
                assert type(loaded.check_in_date) is dt.date
                assert type(loaded.entry_date) is dt.date
            elif isinstance(loaded, HealthRecord):
                assert loaded.start_time.tzinfo == dt.UTC
                assert loaded.metadata_json == {"source": "watch"}
            elif isinstance(loaded, ChallengeCheckIn):
                assert loaded.check_in_date.tzinfo == dt.UTC
            elif isinstance(loaded, NotificationDispatchLog):
                assert loaded.scheduled_at_utc.tzinfo == dt.UTC
    finally:
        if created:
            async with db_module_session_factory() as cleanup_session:
                for obj in reversed(created):
                    obj_cls = type(obj)
                    await cleanup_session.execute(delete(obj_cls).where(obj_cls.id == obj.id))
                await cleanup_session.commit()


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping ORM workspace test")
async def test_resolve_user_workspace_orm_roundtrip(db_module_session_factory: Any) -> None:
    tag = uuid.uuid4().hex[:10]
    user = User(email=f"ws_{tag}@example.test", username=f"ws_{tag}", display_name="Alex")
    created_ws_id: str | None = None

    try:
        async with db_module_session_factory() as session:
            session.add(user)
            await session.commit()

            ws_id, role = await resolve_user_workspace(session, str(user.id))
            created_ws_id = ws_id
            assert role == "MEMBER"

            ws_id_2, role_2 = await resolve_user_workspace(session, str(user.id))
            assert (ws_id_2, role_2) == (ws_id, "MEMBER")

            with pytest.raises(ValueError, match="User not found"):
                await resolve_user_workspace(session, str(uuid.uuid4()))
    finally:
        async with db_module_session_factory() as cleanup_session:
            if created_ws_id is not None:
                await cleanup_session.execute(
                    delete(WorkspaceMember).where(WorkspaceMember.workspace_id == created_ws_id)
                )
                await cleanup_session.execute(delete(Workspace).where(Workspace.id == created_ws_id))
            if user.id is not None:
                await cleanup_session.execute(delete(User).where(User.id == user.id))
            await cleanup_session.commit()
