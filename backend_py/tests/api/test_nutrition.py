from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

import httpx
import pytest
import pytest_asyncio
import respx
from sqlalchemy import delete, select

from app.core.config import Settings, get_settings
from app.core.db import dispose_engine, get_session_factory
from app.core.security import sign_jwt
from app.core.timeutil import utc_now
from app.main import create_app
from app.models.enums import UserRole
from app.models.nutrition import (
    NutritionAiAnalysis,
    NutritionDailySummary,
    NutritionEntry,
    NutritionImage,
    NutritionItem,
)
from app.models.user import User

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
TEST_JWT_SECRET = "phase4-nutrition-secret-01234567890123"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def nutrition_db_env() -> AsyncIterator[None]:
    if not TEST_DB_URL:
        yield
        return

    old_app_env = os.environ.get("APP_ENV")
    old_db_url = os.environ.get("DATABASE_URL")
    old_jwt = os.environ.get("JWT_SECRET")
    os.environ["APP_ENV"] = "test"
    os.environ["DATABASE_URL"] = TEST_DB_URL
    os.environ["JWT_SECRET"] = TEST_JWT_SECRET
    get_settings.cache_clear()
    await dispose_engine()

    try:
        yield
    finally:
        await dispose_engine()
        for key, prev in (("APP_ENV", old_app_env), ("DATABASE_URL", old_db_url), ("JWT_SECRET", old_jwt)):
            if prev is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev
        get_settings.cache_clear()


def _make_app() -> Any:
    return create_app(
        Settings(
            _env_file=None,
            APP_ENV="test",
            DATABASE_URL=TEST_DB_URL,
            JWT_SECRET=TEST_JWT_SECRET,
            SUPABASE_URL="https://demo-proj.supabase.co",
            SUPABASE_SERVICE_ROLE_KEY="sb-service-role-test-key",
            SUPABASE_STORAGE_BUCKET="nutrition-images",
            ALLOW_DEV_AUTH=False,
        )
    )


async def _cleanup_users(user_ids: list[uuid.UUID]) -> None:
    if not user_ids:
        return
    factory = get_session_factory()
    async with factory() as session:
        entry_ids = list(
            (await session.scalars(select(NutritionEntry.id).where(NutritionEntry.user_id.in_(user_ids)))).all()
        )
        if entry_ids:
            await session.execute(delete(NutritionAiAnalysis).where(NutritionAiAnalysis.entry_id.in_(entry_ids)))
            await session.execute(delete(NutritionImage).where(NutritionImage.entry_id.in_(entry_ids)))
            await session.execute(delete(NutritionItem).where(NutritionItem.entry_id.in_(entry_ids)))
            await session.execute(delete(NutritionEntry).where(NutritionEntry.id.in_(entry_ids)))
        await session.execute(delete(NutritionDailySummary).where(NutritionDailySummary.user_id.in_(user_ids)))
        await session.execute(delete(User).where(User.id.in_(user_ids)))
        await session.commit()


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping nutrition DB tests")
async def test_concurrent_ingest_sums_daily_summary_and_persists_micronutrients(nutrition_db_env: None) -> None:
    del nutrition_db_env
    tag = uuid.uuid4().hex[:8]
    user_id = uuid.uuid4()
    summary_day = utc_now().date()
    consumed_iso = f"{summary_day.isoformat()}T12:00:00.000Z"

    factory = get_session_factory()
    async with factory() as session:
        session.add(
            User(id=user_id, email=f"nut-{tag}@example.com", username=f"nut_{tag}", display_name="Nut Tester")
        )
        await session.commit()

    token = sign_jwt(str(user_id), email=f"nut-{tag}@example.com", role=UserRole.MEMBER.value, secret=TEST_JWT_SECRET)
    app = _make_app()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            r1, r2 = await asyncio.gather(
                client.post(
                    "/api/nutrition/ingest",
                    json={
                        "inputType": "TEXT",
                        "rawText": "Meal 1",
                        "consumedAt": consumed_iso,
                        "items": [
                            {
                                "name": "Oatmeal",
                                "calories": 320,
                                "proteinG": 12.5,
                                "carbsG": 54.0,
                                "fatG": 6.0,
                                "fiberG": 8.0,
                                "sodiumMg": 15.0,
                                "sugarG": 2.5,
                                "saturatedFatG": 1.1,
                            }
                        ],
                    },
                    headers={"Authorization": f"Bearer {token}"},
                ),
                client.post(
                    "/api/nutrition/ingest",
                    json={
                        "inputType": "TEXT",
                        "rawText": "Meal 2",
                        "consumedAt": consumed_iso,
                        "items": [
                            {
                                "name": "Chicken Salad",
                                "calories": 480,
                                "proteinG": 42.0,
                                "carbsG": 14.0,
                                "fatG": 24.0,
                            }
                        ],
                    },
                    headers={"Authorization": f"Bearer {token}"},
                ),
            )
            assert r1.status_code == 201
            assert r2.status_code == 201

        async with factory() as session:
            summary = await session.scalar(
                select(NutritionDailySummary).where(
                    NutritionDailySummary.user_id == user_id,
                    NutritionDailySummary.date == summary_day,
                )
            )
            assert summary is not None
            assert summary.entry_count == 2
            assert summary.total_calories == 800
            assert summary.total_protein_g == Decimal("54.50")
            assert summary.total_carbs_g == Decimal("68.00")
            assert summary.total_fat_g == Decimal("30.00")

            # Verify Divergence #2 micronutrient persistence on Oatmeal
            oat_item = await session.scalar(
                select(NutritionItem)
                .join(NutritionEntry, NutritionItem.entry_id == NutritionEntry.id)
                .where(NutritionEntry.user_id == user_id, NutritionItem.name == "Oatmeal")
            )
            assert oat_item is not None
            assert oat_item.fiber_g == Decimal("8.00")
            assert oat_item.sodium_mg == Decimal("15.00")
            assert oat_item.sugar_g == Decimal("2.50")
            assert oat_item.saturated_fat_g == Decimal("1.10")
    finally:
        await _cleanup_users([user_id])


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping nutrition DB tests")
@respx.mock
async def test_ingest_ssrf_and_image_upload(nutrition_db_env: None) -> None:
    del nutrition_db_env
    tag = uuid.uuid4().hex[:8]
    user_id = uuid.uuid4()
    other_id = uuid.uuid4()
    factory = get_session_factory()
    async with factory() as session:
        session.add_all(
            [
                User(id=user_id, email=f"img1-{tag}@example.com", username=f"img1_{tag}", display_name="Img One"),
                User(id=other_id, email=f"img2-{tag}@example.com", username=f"img2_{tag}", display_name="Img Two"),
            ]
        )
        await session.commit()

    token = sign_jwt(str(user_id), email=f"img1-{tag}@example.com", role=UserRole.MEMBER.value, secret=TEST_JWT_SECRET)
    other_token = sign_jwt(
        str(other_id), email=f"img2-{tag}@example.com", role=UserRole.MEMBER.value, secret=TEST_JWT_SECRET
    )
    app = _make_app()
    storage_route = respx.post(
        url__regex=r"^https://demo-proj\.supabase\.co/storage/v1/object/nutrition-images/.*\.png$"
    ).mock(return_value=httpx.Response(200, json={"Key": "ok"}))

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            for bad in ("http://169.254.169.254/x", "https://evil.test/x"):
                bad_resp = await client.post(
                    "/api/nutrition/ingest",
                    json={"inputType": "IMAGE", "imageUrls": [bad]},
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert bad_resp.status_code == 400
            assert not storage_route.called

            created = await client.post(
                "/api/nutrition/ingest",
                json={"inputType": "TEXT", "rawText": "apple", "items": [{"name": "Apple", "calories": 95}]},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert created.status_code == 201
            entry_id = created.json()["id"]

            # Non-image rejected
            bad_mime = await client.post(
                f"/api/nutrition/{entry_id}/images",
                files={"file": ("note.txt", b"hello", "text/plain")},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert bad_mime.status_code == 400

            # Oversized upload bounded at read time (10 MB + 1 byte -> 400)
            oversized = await client.post(
                f"/api/nutrition/{entry_id}/images",
                files={"file": ("big.png", b"\x00" * (10 * 1024 * 1024 + 256), "image/png")},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert oversized.status_code == 400
            assert oversized.json() == {"error": "Image exceeds maximum allowed size of 10 MB"}

            # Other user cannot attach image to someone else's entry -> 404
            wrong_owner = await client.post(
                f"/api/nutrition/{entry_id}/images",
                files={"file": ("meal.png", b"pngbytes", "image/png")},
                headers={"Authorization": f"Bearer {other_token}"},
            )
            assert wrong_owner.status_code == 404

            # Valid PNG upload succeeds
            ok_upload = await client.post(
                f"/api/nutrition/{entry_id}/images",
                files={"file": ("meal.png", b"pngbytes", "image/png")},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert ok_upload.status_code == 201
            body = ok_upload.json()
            assert body["entryId"] == entry_id
            assert body["mimeType"] == "image/png"
            assert body["storageUrl"].startswith(
                f"https://demo-proj.supabase.co/storage/v1/object/public/nutrition-images/{user_id}/{entry_id}/"
            )
            assert storage_route.called
    finally:
        await _cleanup_users([user_id, other_id])
