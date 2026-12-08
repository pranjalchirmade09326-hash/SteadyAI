from __future__ import annotations

import json
import socket

import httpx
import pytest
import respx

from app.core.config import Settings
from app.core.errors import AppError
from app.services.nutrition_ai import (
    estimate_nutrition,
    extract_json_object,
    normalize_nutrition_items,
    validate_allowed_image_urls,
)
from app.services.prompts import NUTRITION_PROMPT_VERSION, build_nutrition_prompt


def _base_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "APP_ENV": "test",
        "SUPABASE_URL": "https://demo-proj.supabase.co",
        "SUPABASE_STORAGE_BUCKET": "nutrition-images",
        "NUTRITION_AI_PROVIDER": "gemini",
        "GEMINI_API_KEY": "",
        "GROQ_API_KEY": "",
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


def test_build_nutrition_prompt_contains_verbatim_rules() -> None:
    text_only = build_nutrition_prompt("2 eggs and toast", [])
    assert NUTRITION_PROMPT_VERSION == "nutrition-v2"
    assert "Text description only (no images)." in text_only
    assert '"saturatedFatG": number,' in text_only
    assert "User input: 2 eggs and toast" in text_only

    with_images = build_nutrition_prompt("", ["https://demo-proj.supabase.co/storage/v1/object/public/nutrition-images/a.jpg"])
    assert "1 food image(s) attached — analyze all visible items." in with_images
    assert "User input: N/A" in with_images


def test_ssrf_validate_image_urls_f27_and_dns_pinning(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _base_settings(IMAGE_URL_ALLOWED_HOSTS="cdn.trusted-meals.example")

    for bad_url in (
        "http://169.254.169.254/x",
        "https://169.254.169.254/latest/meta-data",
        "https://evil.test/x",
        "https://localhost/storage/v1/object/public/nutrition-images/x.jpg",
        "https://[::1]/storage/v1/object/public/nutrition-images/x.jpg",
        "https://user:pass@demo-proj.supabase.co/storage/v1/object/public/nutrition-images/a.jpg",
        "https://demo-proj.supabase.co/storage/v1/object/public/other-bucket/a.jpg",
        "https://demo-proj.supabase.co/storage/v1/object/public/nutrition-images/../secret.jpg",
        "https://demo-proj.supabase.co/storage/v1/object/public/nutrition-images/%2e%2e/secret.jpg",
    ):
        with pytest.raises(AppError) as exc_info:
            validate_allowed_image_urls([bad_url], settings)
        assert exc_info.value.status == 400

    valid_supabase = "https://demo-proj.supabase.co/storage/v1/object/public/nutrition-images/u1/e1/pic.jpg"
    targets = validate_allowed_image_urls([valid_supabase], settings)
    assert len(targets) == 1
    assert targets[0].url == valid_supabase
    assert targets[0].pinned_ip is None

    # Allowlisted third-party host resolves DNS & rejects private IPs
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 443))],
    )
    with pytest.raises(AppError) as private_dns_exc:
        validate_allowed_image_urls(["https://cdn.trusted-meals.example/meal.png"], settings)
    assert private_dns_exc.value.status == 400

    # Allowlisted host returning a global public IP succeeds and pins that IP
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
    )
    pinned_targets = validate_allowed_image_urls(["https://cdn.trusted-meals.example/meal.png"], settings)
    assert pinned_targets[0].pinned_ip == "93.184.216.34"
    assert pinned_targets[0].hostname == "cdn.trusted-meals.example"


def test_extract_json_and_normalize_micronutrients() -> None:
    wrapped = 'Sure! {"items": [{"name": " Oatmeal ", "calories": 154.6, "proteinG": 5.2, "fiberG": 4.0, "sodiumMg": 2.5, "sugarG": 1.1, "saturatedFatG": 0.5, "confidence": 1.5}], "overallConfidence": -0.2}'
    parsed = extract_json_object(wrapped)
    items = normalize_nutrition_items(parsed["items"])
    assert len(items) == 1
    assert items[0].name == "Oatmeal"
    assert items[0].calories == 155
    assert items[0].fiber_g == 4.0
    assert items[0].sodium_mg == 2.5
    assert items[0].sugar_g == 1.1
    assert items[0].saturated_fat_g == 0.5
    assert items[0].confidence == 1.0


@pytest.mark.asyncio
@respx.mock
async def test_gemini_sends_key_in_header_and_handles_inline_image() -> None:
    settings = _base_settings(NUTRITION_AI_PROVIDER="gemini", GEMINI_API_KEY="gem-secret-key")
    img_url = "https://demo-proj.supabase.co/storage/v1/object/public/nutrition-images/u1/e1/photo.png"
    targets = validate_allowed_image_urls([img_url], settings)

    img_route = respx.get(img_url).mock(
        return_value=httpx.Response(200, content=b"fake-png-bytes", headers={"Content-Type": "image/png"})
    )
    gemini_route = respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "items": [
                                                {
                                                    "name": "Salmon Bowl",
                                                    "quantity": 1,
                                                    "unit": "serving",
                                                    "calories": 520,
                                                    "proteinG": 38,
                                                    "carbsG": 44,
                                                    "fatG": 20,
                                                    "fiberG": 6,
                                                    "confidence": 0.88,
                                                }
                                            ],
                                            "overallConfidence": 0.88,
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )
    )

    async with httpx.AsyncClient() as client:
        res = await estimate_nutrition("salmon bowl", targets, settings=settings, http_client=client)

    assert img_route.called
    assert gemini_route.called
    sent_req = gemini_route.calls.last.request
    assert sent_req.url.query == b""
    assert sent_req.headers.get("x-goog-api-key") == "gem-secret-key"
    assert res.provider == "gemini"
    assert res.prompt_version == "nutrition-v2"
    assert res.items[0].name == "Salmon Bowl"
    assert res.items[0].fiber_g == 6.0


@pytest.mark.asyncio
@respx.mock
async def test_groq_chat_estimation_and_redirect_rejection_fallback() -> None:
    settings = _base_settings(NUTRITION_AI_PROVIDER="groq", GROQ_API_KEY="groq-secret-key")
    groq_route = respx.post("https://api.groq.com/openai/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "items": [{"name": "Avocado Toast", "calories": 310, "confidence": 0.8}],
                                    "overallConfidence": 0.8,
                                }
                            )
                        }
                    }
                ]
            },
        )
    )

    async with httpx.AsyncClient() as client:
        res = await estimate_nutrition("avocado toast", [], settings=settings, http_client=client)

    assert groq_route.called
    assert res.provider == "groq"
    assert res.items[0].name == "Avocado Toast"

    # Gemini image fetch redirect -> falls back cleanly to heuristics
    gem_settings = _base_settings(NUTRITION_AI_PROVIDER="gemini", GEMINI_API_KEY="gem-secret-key")
    img_url = "https://demo-proj.supabase.co/storage/v1/object/public/nutrition-images/u1/e1/redir.jpg"
    targets = validate_allowed_image_urls([img_url], gem_settings)
    respx.get(img_url).mock(return_value=httpx.Response(302, headers={"Location": "http://169.254.169.254/"}))

    async with httpx.AsyncClient() as client:
        fallback = await estimate_nutrition("chicken rice", targets, settings=gem_settings, http_client=client)

    assert fallback.provider == "heuristic"
    assert [i.name for i in fallback.items] == ["rice", "chicken"]
    assert "redirects are not allowed" in str(fallback.raw_response.get("providerError"))
