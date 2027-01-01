from __future__ import annotations

import json
import uuid
from typing import Any

import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.models.user import UserApiKeys
from app.services.llm import (
    FakeLlmAdapter,
    GeminiAdapter,
    GroqAdapter,
    LlmClient,
    LlmError,
    OpenAiAdapter,
    clamp_temperature,
    create_llm_client_for_user,
    create_llm_client_from_settings,
    extract_json_object,
)

_TEST_FERNET_KEY = Fernet.generate_key().decode("utf-8")


class _SampleSchema(BaseModel):
    title: str
    score: int


def test_fake_provider_forbidden_outside_test() -> None:
    with pytest.raises(ValidationError, match="only allowed when APP_ENV='test'"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            JWT_SECRET="x" * 32,
            DATABASE_URL="postgresql://u:p@localhost:5432/db",
            REDIS_URL="redis://localhost:6379/0",
            API_KEY_ENCRYPTION_KEY=_TEST_FERNET_KEY,
            PUBLIC_BASE_URL="https://api.example.com",
            LLM_PROVIDER="fake",
        )

    with pytest.raises(ValidationError, match="only allowed when APP_ENV='test'"):
        Settings(_env_file=None, APP_ENV="development", LLM_PROVIDER="fake")

    ok = Settings(_env_file=None, APP_ENV="test", LLM_PROVIDER="fake")
    assert ok.llm_provider == "fake"
    assert ok.llm_provider_order == ["fake"]


def test_clamp_temperature_and_extract_json_object() -> None:
    assert clamp_temperature(None) == 0.2
    assert clamp_temperature(float("nan")) == 0.2
    assert clamp_temperature(-1.0) == 0.0
    assert clamp_temperature(2.5) == 1.0
    assert clamp_temperature(0.6) == 0.6

    assert extract_json_object('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json_object('prefix {"ok": true} suffix') == {"ok": True}
    with pytest.raises(LlmError, match="not valid JSON"):
        extract_json_object("no json here")


@pytest.mark.asyncio
async def test_adapters_send_keys_in_headers_and_map_timeouts_and_errors() -> None:
    seen: list[httpx.Request] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if "timeout" in request.content.decode("utf-8"):
            raise httpx.ReadTimeout("timed out", request=request)
        if "error502" in request.content.decode("utf-8"):
            return httpx.Response(502, text="bad gateway")
        if "generativelanguage.googleapis.com" in str(request.url):
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": '{"title":"g","score":1}'}]}}]},
            )
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"title":"o","score":2}'}}]},
        )

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        gemini = GeminiAdapter(
            api_key="gem-fake-key",
            default_model="gemini-2.0-flash",
            default_timeout_ms=1500,
            http_client=client,
        )
        out_g = await gemini.generate_text(
            prompt="hello",
            system_prompt="sys",
            temperature=5.0,
            json_mode=True,
        )
        assert out_g == '{"title":"g","score":1}'
        assert "key=" not in str(seen[-1].url)
        assert seen[-1].headers.get("x-goog-api-key") == "gem-fake-key"
        gem_body = json.loads(seen[-1].content)
        assert gem_body["generationConfig"]["temperature"] == 1.0
        assert gem_body["generationConfig"]["maxOutputTokens"] == 512
        assert gem_body["generationConfig"]["responseMimeType"] == "application/json"

        openai = OpenAiAdapter(
            api_key="oai-fake-key",
            default_model="gpt-4.1-mini",
            default_timeout_ms=1200,
            http_client=client,
        )
        out_o = await openai.generate_text(prompt="hello", system_prompt="sys", temperature=-2.0, json_mode=True)
        assert out_o == '{"title":"o","score":2}'
        assert seen[-1].headers.get("authorization") == "Bearer oai-fake-key"
        oai_body = json.loads(seen[-1].content)
        assert oai_body["temperature"] == 0.0
        assert oai_body["max_tokens"] == 512
        assert oai_body["response_format"] == {"type": "json_object"}

        groq = GroqAdapter(
            api_key="groq-fake-key",
            default_model="llama-3.3-70b-versatile",
            default_timeout_ms=800,
            http_client=client,
        )
        with pytest.raises(LlmError, match="Groq request timed out after 800ms"):
            await groq.generate_text(prompt="timeout")
        with pytest.raises(LlmError, match="OpenAI request failed: 502 bad gateway"):
            await openai.generate_text(prompt="error502")
        with pytest.raises(LlmError, match="Gemini request timed out after 500ms"):
            await gemini.generate_text(prompt="timeout", timeout_s=0.5)


@pytest.mark.asyncio
async def test_fallback_chain_order_blank_keys_and_generate_object() -> None:
    calls: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        calls.append(host)
        if host == "generativelanguage.googleapis.com":
            return httpx.Response(503, text="gemini down")
        if host == "api.openai.com":
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": '{"title":"from-openai","score":7}'}}]},
            )
        return httpx.Response(200, json={"choices": [{"message": {"content": "unused"}}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as http_client:
        blank_settings = Settings(_env_file=None, APP_ENV="test")
        blank_client = create_llm_client_from_settings(blank_settings, http_client=http_client)
        with pytest.raises(LlmError, match="LLM provider is not configured: gemini"):
            await blank_client.generate_text(prompt="hi")

        settings = Settings(
            _env_file=None,
            APP_ENV="test",
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="g-key",
            OPENAI_API_KEY="o-key",
            GROQ_API_KEY="q-key",
        )
        llm = create_llm_client_from_settings(settings, http_client=http_client)
        assert llm.configured_providers == ["gemini", "openai", "groq"]
        obj = await llm.generate_object(prompt="json please", schema=_SampleSchema)
        assert obj == _SampleSchema(title="from-openai", score=7)
        assert calls == ["generativelanguage.googleapis.com", "api.openai.com"]

    fake_bad = FakeLlmAdapter(responses=['{"title": "missing-score"}'])
    bad_client = LlmClient(default_provider="fake", default_timeout_ms=1000, adapters=[fake_bad])
    with pytest.raises(LlmError, match="schema validation"):
        await bad_client.generate_object(prompt="x", schema=_SampleSchema)
    assert fake_bad.calls[0].json_mode is True


class _SingleRowSession:
    def __init__(self, row: UserApiKeys | None) -> None:
        self._row = row

    async def scalar(self, *_args: Any, **_kwargs: Any) -> UserApiKeys | None:
        return self._row


@pytest.mark.asyncio
async def test_user_api_keys_encrypted_and_legacy_plaintext_fallback(caplog: pytest.LogCaptureFixture) -> None:
    fernet = Fernet(_TEST_FERNET_KEY.encode("utf-8"))
    enc_gemini = fernet.encrypt(b"user-gemini-key-secret").decode("utf-8")
    seen_headers: list[str | None] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers.get("x-goog-api-key"))
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})

    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        API_KEY_ENCRYPTION_KEY=_TEST_FERNET_KEY,
        GEMINI_API_KEY="server-gemini-key",
    )
    uid = uuid.uuid4()
    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as http_client:
        # Encrypted user key takes precedence
        enc_row = UserApiKeys(id=uuid.uuid4(), user_id=uid, gemini_api_key=enc_gemini, groq_api_key=None)
        c1 = await create_llm_client_for_user(
            _SingleRowSession(enc_row),  # type: ignore[arg-type]
            user_id=str(uid),
            settings=settings,
            http_client=http_client,
        )
        assert await c1.generate_text(prompt="hi") == "ok"
        assert seen_headers[-1] == "user-gemini-key-secret"

        # Legacy plaintext key must not crash or leak key value; falls back to server key
        plain_marker = "legacy-plaintext-do-not-log-12345"
        plain_row = UserApiKeys(id=uuid.uuid4(), user_id=uid, gemini_api_key=plain_marker, groq_api_key=None)
        caplog.clear()
        with caplog.at_level("WARNING"):
            c2 = await create_llm_client_for_user(
                _SingleRowSession(plain_row),  # type: ignore[arg-type]
                user_id=str(uid),
                settings=settings,
                http_client=http_client,
            )
            assert await c2.generate_text(prompt="hi") == "ok"
        assert seen_headers[-1] == "server-gemini-key"
        assert plain_marker not in caplog.text


@pytest.mark.asyncio
async def test_fallback_privacy_scenarios_a_b_c(caplog: pytest.LogCaptureFixture) -> None:
    fernet = Fernet(_TEST_FERNET_KEY.encode("utf-8"))
    enc_user_gemini = fernet.encrypt(b"user-only-gemini-key").decode("utf-8")
    enc_user_groq = fernet.encrypt(b"user-only-groq-key").decode("utf-8")
    uid = uuid.uuid4()
    gemini_only_row = UserApiKeys(id=uuid.uuid4(), user_id=uid, gemini_api_key=enc_user_gemini, groq_api_key=None)
    both_user_row = UserApiKeys(
        id=uuid.uuid4(), user_id=uid, gemini_api_key=enc_user_gemini, groq_api_key=enc_user_groq
    )

    def _make_handler(
        calls: list[tuple[str, str | None, str | None]],
        *,
        fail_hosts: frozenset[str] = frozenset(),
    ) -> Any:
        def _handler(request: httpx.Request) -> httpx.Response:
            calls.append(
                (
                    request.url.host,
                    request.headers.get("x-goog-api-key"),
                    request.headers.get("authorization"),
                )
            )
            if request.url.host in fail_hosts:
                return httpx.Response(500, text="provider error")
            if request.url.host == "generativelanguage.googleapis.com":
                return httpx.Response(
                    200,
                    json={"candidates": [{"content": {"parts": [{"text": "from-gemini"}]}}]},
                )
            if request.url.host == "api.openai.com":
                return httpx.Response(
                    200,
                    json={"choices": [{"message": {"content": "from-openai"}}]},
                )
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "from-groq"}}]},
            )

        return _handler

    # (a) User has only Gemini key, no server keys, Gemini returns 500 -> LlmError, only Gemini host contacted.
    calls_a: list[tuple[str, str | None, str | None]] = []
    settings_a = Settings(_env_file=None, APP_ENV="test", API_KEY_ENCRYPTION_KEY=_TEST_FERNET_KEY)
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            _make_handler(calls_a, fail_hosts=frozenset({"generativelanguage.googleapis.com"}))
        )
    ) as http_client:
        client_a = await create_llm_client_for_user(
            _SingleRowSession(gemini_only_row),  # type: ignore[arg-type]
            user_id=str(uid),
            settings=settings_a,
            http_client=http_client,
        )
        assert client_a.configured_providers == ["gemini"]
        with pytest.raises(LlmError, match="500"):
            await client_a.generate_text(prompt="private user prompt")
    assert [host for host, _, _ in calls_a] == ["generativelanguage.googleapis.com"]

    # (b) Strict BYOK: user has Gemini key, server has OpenAI & Groq keys, LLM_PROVIDER="openai", Gemini returns 500
    # -> LlmError; first request goes to Gemini; OpenAI and Groq hosts are NEVER contacted.
    calls_b: list[tuple[str, str | None, str | None]] = []
    settings_b = Settings(
        _env_file=None,
        APP_ENV="test",
        API_KEY_ENCRYPTION_KEY=_TEST_FERNET_KEY,
        LLM_PROVIDER="openai",
        OPENAI_API_KEY="server-openai-key",
        GROQ_API_KEY="server-groq-key",
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            _make_handler(calls_b, fail_hosts=frozenset({"generativelanguage.googleapis.com"}))
        )
    ) as http_client:
        client_b = await create_llm_client_for_user(
            _SingleRowSession(gemini_only_row),  # type: ignore[arg-type]
            user_id=str(uid),
            settings=settings_b,
            http_client=http_client,
        )
        assert client_b.configured_providers == ["gemini"]
        with pytest.raises(LlmError, match="500"):
            await client_b.generate_text(prompt="private user prompt")
    assert [host for host, _, _ in calls_b] == ["generativelanguage.googleapis.com"]
    assert calls_b[0][1] == "user-only-gemini-key"
    assert "api.openai.com" not in [host for host, _, _ in calls_b]
    assert "api.groq.com" not in [host for host, _, _ in calls_b]

    # (c) User has NO key -> blank server keys raise not-configured; configured server keys keep chain order.
    calls_c_blank: list[tuple[str, str | None, str | None]] = []
    settings_c_blank = Settings(_env_file=None, APP_ENV="test", API_KEY_ENCRYPTION_KEY=_TEST_FERNET_KEY)
    async with httpx.AsyncClient(transport=httpx.MockTransport(_make_handler(calls_c_blank))) as http_client:
        client_c_blank = await create_llm_client_for_user(
            _SingleRowSession(None),  # type: ignore[arg-type]
            user_id=str(uid),
            settings=settings_c_blank,
            http_client=http_client,
        )
        assert client_c_blank.configured_providers == []
        with pytest.raises(LlmError, match="LLM provider is not configured"):
            await client_c_blank.generate_text(prompt="no-key prompt")
    assert calls_c_blank == []

    calls_c_server: list[tuple[str, str | None, str | None]] = []
    settings_c_server = Settings(
        _env_file=None,
        APP_ENV="test",
        API_KEY_ENCRYPTION_KEY=_TEST_FERNET_KEY,
        LLM_PROVIDER="gemini",
        GEMINI_API_KEY="server-gemini-key",
        OPENAI_API_KEY="server-openai-key",
        GROQ_API_KEY="server-groq-key",
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            _make_handler(
                calls_c_server,
                fail_hosts=frozenset({"generativelanguage.googleapis.com", "api.openai.com"}),
            )
        )
    ) as http_client:
        client_c_server = await create_llm_client_for_user(
            _SingleRowSession(None),  # type: ignore[arg-type]
            user_id=str(uid),
            settings=settings_c_server,
            http_client=http_client,
        )
        assert client_c_server.configured_providers == ["gemini", "openai", "groq"]
        assert await client_c_server.generate_text(prompt="server-key prompt") == "from-groq"
    assert [host for host, _, _ in calls_c_server] == [
        "generativelanguage.googleapis.com",
        "api.openai.com",
        "api.groq.com",
    ]

    # (d) Stored key fails to decrypt -> server chain is used, warning logged, no stored key material leaked.
    calls_d: list[tuple[str, str | None, str | None]] = []
    bad_marker = "legacy-unencrypted-secret-998877"
    bad_row = UserApiKeys(id=uuid.uuid4(), user_id=uid, gemini_api_key=bad_marker, groq_api_key=None)
    caplog.clear()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(_make_handler(calls_d, fail_hosts=frozenset({"generativelanguage.googleapis.com"})))
    ) as http_client:
        with caplog.at_level("WARNING"):
            client_d = await create_llm_client_for_user(
                _SingleRowSession(bad_row),  # type: ignore[arg-type]
                user_id=str(uid),
                settings=settings_c_server,
                http_client=http_client,
            )
        assert client_d.configured_providers == ["gemini", "openai", "groq"]
        assert await client_d.generate_text(prompt="fallback after decrypt fail") == "from-openai"
    assert [host for host, _, _ in calls_d] == ["generativelanguage.googleapis.com", "api.openai.com"]
    assert any("could not be decrypted" in rec.message for rec in caplog.records)
    assert "legacy-unencrypted" not in caplog.text
    assert "998877" not in caplog.text
    assert bad_marker not in caplog.text

    # (e) User has both Gemini and Groq keys; server also has OpenAI; Gemini fails -> Groq succeeds, OpenAI never called.
    calls_e: list[tuple[str, str | None, str | None]] = []
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            _make_handler(calls_e, fail_hosts=frozenset({"generativelanguage.googleapis.com"}))
        )
    ) as http_client:
        client_e = await create_llm_client_for_user(
            _SingleRowSession(both_user_row),  # type: ignore[arg-type]
            user_id=str(uid),
            settings=settings_b,
            http_client=http_client,
        )
        assert client_e.configured_providers == ["gemini", "groq"]
        assert await client_e.generate_text(prompt="multi-byok prompt") == "from-groq"
    assert calls_e == [
        ("generativelanguage.googleapis.com", "user-only-gemini-key", None),
        ("api.groq.com", None, "Bearer user-only-groq-key"),
    ]
    assert "api.openai.com" not in [host for host, _, _ in calls_e]
